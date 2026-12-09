"""Unit tests for the text stage, part 2b: the batch runs with retries (text_stage.write_texts) and
saving the text corpus (generate_text_corpus.py).

No model calls, no network: the writer is a fake that reads the listing ids from the prompt and
answers from a script. Every file is written to a temporary directory, never to corpus/ or results/.
"""

import json
import math
import re
from pathlib import Path

import pytest

from generate_corpus import DATA_FILES
from generate_text_corpus import main, write_text_corpus
from generator import GENERATOR_VERSION, TEXT_NOT_WRITTEN, build_corpus, load_sources
from test_generate_corpus import field_names, keys_in
from test_text_stage import following_text
from text_stage import (
    MAX_ATTEMPTS,
    NO_TEXT,
    WRITER_PROMPT_VERSION,
    TextAnswer,
    WrittenBatch,
    WrittenText,
    failure_warning,
    feedback,
    write_texts,
    writer_instruction,
)
from schemas import Listing

DATA = Path(__file__).parent.parent / "data"
SEED = 2126
COUNT = 12
MODEL = "fake-model"
BAD = "טקסט בלי שום פרט נכון, ועם המספר 99999."
ID = re.compile(r"gen-\d{4}")


def fake_point(city, neighborhood, street, rng):
    return 32.08, 34.78


@pytest.fixture(scope="module")
def sources():
    return load_sources()


@pytest.fixture(scope="module")
def records(sources):
    return [record for _, record in build_corpus(SEED, COUNT, sources, fake_point)]


class FakeWriter:
    """Answers each prompt with a text per listing id found in it.

    script maps a listing id to the texts of its attempts, in order: "good" is a text that follows
    the instruction, anything else is sent as it is, None leaves the listing out of the answer.
    A listing not in the script always gets "good".
    """

    def __init__(self, records, params, script=None, extra=()):
        self.by_id = {record.listing_id: record for record in records}
        self.params = params
        self.script = {key: list(value) for key, value in (script or {}).items()}
        self.extra = list(extra)  # WrittenText items added to every answer
        self.prompts = []

    def __call__(self, prompt, schema):
        assert schema is WrittenBatch
        self.prompts.append(prompt)
        texts = []
        for listing_id in dict.fromkeys(ID.findall(prompt)):
            planned = self.script.get(listing_id, [])
            text = planned.pop(0) if planned else "good"
            if text is None:
                continue
            if text == "good":
                text = following_text(self.by_id[listing_id], self.params)
            texts.append(WrittenText(listing_id=listing_id, text=text))
        return WrittenBatch(texts=texts + self.extra)


def ids_in(prompt):
    return list(dict.fromkeys(ID.findall(prompt)))


# --- the rounds ---


def test_when_every_text_passes_there_is_one_request_per_batch_of_five(records, sources):
    writer = FakeWriter(records, sources.plan)
    run = write_texts(records, sources.plan, writer)
    assert run.requests == len(writer.prompts) == math.ceil(COUNT / 5)
    assert set(run.texts) == {record.listing_id for record in records}
    assert run.failed == []
    assert all(attempts == [[]] for attempts in run.attempts.values())


def test_a_batch_holds_up_to_five_listings_in_order_with_their_instructions(records, sources):
    writer = FakeWriter(records, sources.plan)
    write_texts(records, sources.plan, writer)
    batches = [ids_in(prompt) for prompt in writer.prompts]
    assert batches == [[r.listing_id for r in records[i:i + 5]] for i in range(0, COUNT, 5)]
    for prompt, start in zip(writer.prompts, range(0, COUNT, 5)):
        for record in records[start:start + 5]:
            assert writer_instruction(record, sources.plan) in prompt


def test_only_a_failed_listing_is_sent_again_with_its_feedback(records, sources):
    failing = records[1].listing_id
    writer = FakeWriter(records, sources.plan, {failing: [BAD]})
    run = write_texts(records, sources.plan, writer)
    retry = writer.prompts[-1]
    assert ids_in(retry) == [failing]
    assert feedback(BAD, run.attempts[failing][0]) in retry
    assert run.attempts[failing][0] != [] and run.attempts[failing][1] == []
    assert failing in run.texts and run.failed == []


def test_listings_that_failed_in_different_batches_are_retried_together(records, sources):
    first, second = records[0].listing_id, records[6].listing_id
    writer = FakeWriter(records, sources.plan, {first: [BAD], second: [BAD]})
    run = write_texts(records, sources.plan, writer)
    assert run.requests == math.ceil(COUNT / 5) + 1
    assert ids_in(writer.prompts[-1]) == [first, second]


def test_a_listing_that_fails_every_attempt_is_failed_without_another_attempt(records, sources):
    failing = records[2].listing_id
    writer = FakeWriter(records, sources.plan, {failing: [BAD] * (MAX_ATTEMPTS + 1)})
    run = write_texts(records, sources.plan, writer)
    assert MAX_ATTEMPTS == 3
    assert run.failed == [failing]
    assert len(run.attempts[failing]) == MAX_ATTEMPTS
    assert failing not in run.texts
    assert sum(failing in ids_in(prompt) for prompt in writer.prompts) == MAX_ATTEMPTS


@pytest.mark.parametrize("answer", [None, "", "  "])
def test_a_missing_or_empty_text_is_a_failed_attempt(records, sources, answer):
    failing = records[3].listing_id
    run = write_texts(records, sources.plan, FakeWriter(records, sources.plan, {failing: [answer]}))
    assert run.attempts[failing] == [[NO_TEXT], []]


def test_a_listing_id_given_twice_is_a_failed_attempt_and_a_foreign_id_is_ignored(records, sources):
    twice = records[4].listing_id
    extra = [
        WrittenText(listing_id=twice, text=following_text(records[4], sources.plan)),
        WrittenText(listing_id="gen-9999", text="טקסט של מודעה שלא נשאלה"),
    ]
    # The extra copy comes with every answer, so the listing is given twice every time and fails every attempt.
    run = write_texts(records, sources.plan, FakeWriter(records, sources.plan, extra=extra))
    assert run.failed == [twice]
    assert run.attempts[twice] == [[NO_TEXT]] * MAX_ATTEMPTS
    assert "gen-9999" not in run.texts and "gen-9999" not in run.attempts


def test_an_error_from_the_model_stops_the_whole_run(records, sources):
    def broken(prompt, schema):
        raise RuntimeError("daily quota exhausted")

    with pytest.raises(RuntimeError, match="quota"):
        write_texts(records, sources.plan, broken)


def test_the_same_answers_give_the_same_run(records, sources):
    script = {records[1].listing_id: [BAD]}
    first = write_texts(records, sources.plan, FakeWriter(records, sources.plan, script))
    again = write_texts(records, sources.plan, FakeWriter(records, sources.plan, script))
    assert first == again


def test_the_warning_is_raised_only_above_ten_percent():
    assert failure_warning(failed=2, total=20) is None
    assert failure_warning(failed=3, total=20) is not None
    assert "3" in failure_warning(failed=3, total=20)


# --- saving ---

FAILING = "gen-0003"


@pytest.fixture(scope="module")
def saved(tmp_path_factory, sources, records):
    out = tmp_path_factory.mktemp("corpus") / "seed-2126-text-test"
    writer = FakeWriter(records, sources.plan, {FAILING: [BAD] * MAX_ATTEMPTS, "gen-0005": [BAD]})
    write_text_corpus(out, SEED, COUNT, sources, fake_point, writer, MODEL)
    return out


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_three_files_with_the_texts_and_without_the_failed_listing(saved, records, sources):
    assert sorted(p.name for p in saved.iterdir()) == ["answers.json", "listings.json", "manifest.json"]
    listings = [Listing.model_validate(entry) for entry in read(saved / "listings.json")]
    answers = [TextAnswer.model_validate(entry) for entry in read(saved / "answers.json")]
    expected = [r.listing_id for r in records if r.listing_id != FAILING]
    assert [listing.listing_id for listing in listings] == expected
    assert [answer.listing_id for answer in answers] == expected
    by_id = {r.listing_id: r for r in records}
    for listing, answer in zip(listings, answers):
        assert listing.owner_description == following_text(by_id[listing.listing_id], sources.plan)
        assert answer.text_attempts[-1] == []
    assert len(answers[expected.index("gen-0005")].text_attempts) == 2


def test_a_second_run_with_the_same_answers_is_byte_identical(saved, tmp_path, sources, records):
    again = tmp_path / "again"
    writer = FakeWriter(records, sources.plan, {FAILING: [BAD] * MAX_ATTEMPTS, "gen-0005": [BAD]})
    write_text_corpus(again, SEED, COUNT, sources, fake_point, writer, MODEL)
    for name in ("listings.json", "answers.json", "manifest.json"):
        assert (again / name).read_bytes() == (saved / name).read_bytes(), name


def test_a_directory_with_files_is_refused_before_any_model_call(tmp_path, sources, records):
    (tmp_path / "old.json").write_text("{}", encoding="utf-8")
    writer = FakeWriter(records, sources.plan)
    with pytest.raises(FileExistsError):
        write_text_corpus(tmp_path, SEED, COUNT, sources, fake_point, writer, MODEL)
    assert writer.prompts == []


def test_a_run_that_stops_writes_nothing(tmp_path, sources, records):
    calls = []

    def stops_on_second_call(prompt, schema):
        calls.append(prompt)
        if len(calls) == 2:
            raise RuntimeError("daily quota exhausted")
        return FakeWriter(records, sources.plan)(prompt, schema)

    out = tmp_path / "stopped"
    with pytest.raises(RuntimeError):
        write_text_corpus(out, SEED, COUNT, sources, fake_point, stops_on_second_call, MODEL)
    assert not out.exists() or not any(out.iterdir())


def test_the_manifest(saved):
    manifest = read(saved / "manifest.json")
    assert set(manifest) == {
        "seed", "count", "generator_version", "writer_prompt_version", "model",
        "data_files", "code_files", "corpus_files", "written", "failed_listings", "requests", "ids",
    }
    assert manifest["ids"] is None  # every listing of the count was sent
    assert (manifest["seed"], manifest["count"], manifest["generator_version"]) == (SEED, COUNT, GENERATOR_VERSION)
    assert (manifest["writer_prompt_version"], manifest["model"]) == (WRITER_PROMPT_VERSION, MODEL)
    assert set(manifest["data_files"]) == set(DATA_FILES)
    assert set(manifest["code_files"]) == {"text_stage.py"}
    assert set(manifest["corpus_files"]) == {"listings.json", "answers.json"}
    assert manifest["written"] == COUNT - 1
    assert list(manifest["failed_listings"]) == [FAILING]
    assert len(manifest["failed_listings"][FAILING]) == MAX_ATTEMPTS
    assert manifest["requests"] == math.ceil(COUNT / 5) + 2  # round 2: two listings; round 3: one


def test_the_not_written_marker_is_in_no_file(saved):
    for name in ("listings.json", "answers.json", "manifest.json"):
        assert TEXT_NOT_WRITTEN not in (saved / name).read_text(encoding="utf-8"), name


def test_no_key_that_only_the_answer_sheet_has_appears_in_listings(saved):
    answer_only = field_names(TextAnswer) - field_names(Listing)
    assert {"truth", "text_plan", "text_attempts"} <= answer_only
    assert not keys_in(read(saved / "listings.json")) & answer_only


def test_the_truth_equals_the_saved_corpus_of_version_1_except_where_rule_b1_applies(sources):
    # The text plan has its own rng, so moving to version 2 did not move a true fact. Version 6
    # removes the elevator of a 2-floor building (rule b1); the elevator is drawn for every building,
    # so every other listing keeps all its true facts.
    saved = read(Path(__file__).parent.parent / "corpus" / "seed-2126" / "answers.json")
    from generator import load_street_points

    built = build_corpus(2126, len(saved), sources, load_street_points())
    changed = [
        entry["listing_id"] for entry in saved
        if entry["truth"]["details"]["total_floors"] == 2 and entry["truth"]["features"]["elevator"] == "yes"
    ]
    assert changed == ["gen-0007", "gen-0010", "gen-0057", "gen-0075", "gen-0088", "gen-0163"]
    for (_, record), entry in zip(built, saved):
        if entry["listing_id"] in changed:
            assert record.truth.features.elevator == "no"
        else:
            assert record.truth.model_dump(mode="json") == entry["truth"], entry["listing_id"]


# --- the command ---


def test_main_writes_the_corpus_and_a_run_log(tmp_path, sources, records, monkeypatch):
    import generate_text_corpus

    monkeypatch.setattr(generate_text_corpus, "load_street_points", lambda: fake_point)
    writer = FakeWriter(records, sources.plan)
    stats = {"api_calls": 3, "cache_hits": 0, "prompt_tokens": 10, "output_tokens": 5, "total_tokens": 15,
             "calls_without_usage": 0}
    main(["--seed", str(SEED), "--count", str(COUNT), "--tag", "text-test"],
         root=tmp_path / "corpus", results_root=tmp_path / "results", generate=writer, model=MODEL, stats=stats)
    assert (tmp_path / "corpus" / "seed-2126-text-test" / "listings.json").exists()
    [log] = list((tmp_path / "results").iterdir())
    run = read(log)
    assert run["out_dir"].endswith("seed-2126-text-test")
    # A run log is committed: no absolute path, so no user name of the machine.
    assert not Path(run["out_dir"]).is_absolute() and str(tmp_path) not in json.dumps(run)
    assert (run["requests"], run["written"], run["failed"]) == (math.ceil(COUNT / 5), COUNT, 0)
    assert {key: run[key] for key in stats} == stats
    assert run["model"] == MODEL and run["writer_prompt_version"] == WRITER_PROMPT_VERSION


def test_the_run_log_path_is_relative_to_the_repo():
    from generate_text_corpus import CODE, log_path_of

    assert log_path_of(CODE / "corpus" / "seed-2126-text-v2") == "corpus/seed-2126-text-v2"
    assert log_path_of(Path("/somewhere/else/seed-1-x")) == "seed-1-x"


# --- chosen listings (--ids) ---

CHOSEN = ["gen-0007", "gen-0002", "gen-0011"]


def test_only_the_chosen_listings_are_sent_and_saved_in_listing_order(tmp_path, sources, records):
    writer = FakeWriter(records, sources.plan)
    write_text_corpus(tmp_path / "focus", SEED, COUNT, sources, fake_point, writer, MODEL, ids=CHOSEN)
    sent = [listing_id for prompt in writer.prompts for listing_id in ids_in(prompt)]
    assert sent == ["gen-0002", "gen-0007", "gen-0011"]
    saved = [entry["listing_id"] for entry in read(tmp_path / "focus" / "listings.json")]
    assert saved == ["gen-0002", "gen-0007", "gen-0011"]
    manifest = read(tmp_path / "focus" / "manifest.json")
    assert manifest["ids"] == ["gen-0002", "gen-0007", "gen-0011"]
    assert (manifest["count"], manifest["written"], manifest["requests"]) == (COUNT, 3, 1)


def test_a_chosen_listing_has_the_same_answer_record_as_in_the_whole_corpus(tmp_path, sources, records):
    write_text_corpus(tmp_path / "focus", SEED, COUNT, sources, fake_point,
                      FakeWriter(records, sources.plan), MODEL, ids=["gen-0007"])
    [answer] = read(tmp_path / "focus" / "answers.json")
    whole = {r.listing_id: r for r in records}["gen-0007"]
    assert {key: value for key, value in answer.items() if key != "text_attempts"} == whole.model_dump(mode="json")


@pytest.mark.parametrize("ids", [["gen-0099"], ["gen-0002", "gen-0002"], []])
def test_an_unknown_repeated_or_empty_choice_is_refused_before_any_model_call(tmp_path, sources, records, ids):
    writer = FakeWriter(records, sources.plan)
    with pytest.raises(ValueError):
        write_text_corpus(tmp_path / "focus", SEED, COUNT, sources, fake_point, writer, MODEL, ids=ids)
    assert writer.prompts == []


def test_main_passes_the_chosen_ids(tmp_path, sources, records, monkeypatch):
    import generate_text_corpus

    monkeypatch.setattr(generate_text_corpus, "load_street_points", lambda: fake_point)
    writer = FakeWriter(records, sources.plan)
    main(["--seed", str(SEED), "--count", str(COUNT), "--tag", "focus", "--ids", "gen-0011,gen-0002"],
         root=tmp_path / "corpus", results_root=tmp_path / "results", generate=writer, model=MODEL, stats={})
    manifest = read(tmp_path / "corpus" / "seed-2126-focus" / "manifest.json")
    assert manifest["ids"] == ["gen-0002", "gen-0011"]
    [log] = list((tmp_path / "results").iterdir())
    assert read(log)["ids"] == ["gen-0002", "gen-0011"]
