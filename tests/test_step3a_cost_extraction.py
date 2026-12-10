"""Unit tests for step3a_cost_extraction.py (step 3a: reading the costs from the listing text).

No model calls, no network. The extractor is replaced by a fake. Needs the Google SDK to import
llm_client and to check the schema locally; without it, the whole file is skipped.
"""

import json
import re

import pytest

pytest.importorskip("google.genai")

from google.genai import _transformers  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import step0_hebrew_test  # noqa: E402
import step3a_cost_extraction as s3a  # noqa: E402
from schemas import CostItem, TextCosts  # noqa: E402
from text_plan import STATES  # noqa: E402


def plan(state, **overrides):
    """A cost plan as stored in answers.json, with every key present."""
    record = {
        "state": state,
        "text_status": None,
        "text_amount": None,
        "text_period_months": None,
        "text_months_of_rent": None,
        "wording": None,
        "forbidden_keywords": [],
        "expected": {
            "status": "unknown",
            "amount": None,
            "period_months": None,
            "months_of_rent": None,
            "wording": None,
            "conflict_amounts": None,
        },
    }
    expected = overrides.pop("expected", {})
    record.update(overrides)
    record["expected"].update(expected)
    return record


def answer(status, amount=None, period_months=None, months_of_rent=None, wording=None):
    return {
        "status": status,
        "amount": amount,
        "period_months": period_months,
        "months_of_rent": months_of_rent,
        "wording": wording,
    }


# --- What the text alone says, for each of the seven states ---


@pytest.mark.parametrize("state", ["field_only", "not_mentioned"])
def test_a_silent_text_expects_unknown(state):
    # The field may hold the true value; the text says nothing, so the model must not invent it.
    p = plan(state, expected={"status": "extra", "amount": 900, "period_months": 1})
    assert s3a.expected_from_text(p) == answer("unknown")


@pytest.mark.parametrize("state", ["text_only", "both_match"])
def test_a_written_cost_expects_what_the_writer_was_told(state):
    p = plan(state, text_status="extra", text_amount=450, text_period_months=1)
    assert s3a.expected_from_text(p) == answer("extra", amount=450, period_months=1)


def test_a_broker_fee_in_months_of_rent():
    p = plan("text_only", text_status="extra", text_months_of_rent=1.0)
    assert s3a.expected_from_text(p) == answer("extra", months_of_rent=1.0)


def test_a_conflict_expects_the_amount_written_in_the_text():
    p = plan(
        "both_conflict",
        text_status="extra",
        text_amount=1260,
        text_period_months=1,
        expected={"status": "extra", "conflict_amounts": [900, 1260]},
    )
    assert s3a.expected_from_text(p) == answer("extra", amount=1260, period_months=1)


def test_a_vague_wording_expects_unknown_with_the_wording():
    p = plan("vague", wording="ועד סמלי", expected={"status": "unknown", "wording": "ועד סמלי"})
    assert s3a.expected_from_text(p) == answer("unknown", wording="ועד סמלי")


def test_a_negation_expects_its_meaning_and_no_amount():
    p = plan("negation", wording="הדירה בלי חניה", expected={"status": "none"})
    assert s3a.expected_from_text(p) == answer("none")


def test_every_state_has_a_rule():
    for state in STATES:
        s3a.expected_from_text(plan(state, text_status="extra", expected={"status": "extra"}))


def test_an_unknown_state_is_an_error():
    with pytest.raises(ValueError):
        s3a.expected_from_text(plan("something_else"))


# --- Comparing one cost ---


def test_an_exact_match_is_correct():
    parts = s3a.compare(answer("extra", amount=450, period_months=1), answer("extra", amount=450, period_months=1))
    assert parts["correct"] is True


@pytest.mark.parametrize("field, value", [("status", "included"), ("amount", 451), ("months_of_rent", 1.0)])
def test_any_exact_part_that_differs_makes_the_cost_wrong(field, value):
    got = answer("extra", amount=450)
    got[field] = value
    parts = s3a.compare(answer("extra", amount=450), got)
    assert parts[field] is False
    assert parts["correct"] is False


def test_the_period_is_reported_but_does_not_decide_the_cost():
    parts = s3a.compare(answer("extra", amount=450, period_months=1), answer("extra", amount=450, period_months=None))
    assert parts["period_months"] is False
    assert parts["correct"] is True


def test_the_wording_passes_when_it_contains_the_expected_wording():
    parts = s3a.compare(answer("unknown", wording="ועד סמלי"), answer("unknown", wording="ועד בית סמלי ועד סמלי"))
    assert parts["wording"] is True and parts["correct"] is True


def test_the_wording_fails_when_missing_or_different():
    for got in (None, "ועד נמוך"):
        parts = s3a.compare(answer("unknown", wording="ועד סמלי"), answer("unknown", wording=got))
        assert parts["wording"] is False and parts["correct"] is False


def test_the_wording_is_not_checked_when_none_is_expected():
    parts = s3a.compare(answer("extra"), answer("extra", wording="בנפרד"))
    assert parts["wording"] is None and parts["correct"] is True


# --- Scoring and the report ---


def answers_record(listing_id, **plans):
    return {"listing_id": listing_id, "text_plan": {"costs": plans}}


def output(**costs):
    """A model output (TextCosts.model_dump()) with the given costs, the rest unknown."""
    record = {cost: answer("unknown") for cost in s3a.COSTS}
    record.update(costs)
    record["evidence"] = ""
    return record


def scored_rows():
    silent = plan("field_only", expected={"status": "extra", "amount": 900})
    answers = [
        answers_record("a", vaad=plan("text_only", text_status="extra", text_amount=450), arnona=silent, parking=silent, broker_fee=silent),
        answers_record("b", vaad=plan("text_only", text_status="extra", text_amount=450), arnona=silent, parking=silent, broker_fee=silent),
    ]
    outputs = {
        "a": output(vaad=answer("extra", amount=450)),
        "b": output(vaad=answer("extra", amount=999), arnona=answer("extra", amount=900)),
    }
    return s3a.score(answers, outputs)


def test_score_gives_one_row_per_listing_and_cost():
    rows = scored_rows()
    assert len(rows) == 8
    assert {(row["listing_id"], row["cost"]) for row in rows} == {(i, c) for i in "ab" for c in s3a.COSTS}


def test_summary_counts_per_state_and_per_part():
    summary = s3a.summarize(scored_rows())
    assert summary["by_state"]["text_only"]["vaad"] == [1, 2]
    assert summary["by_state"]["field_only"]["arnona"] == [1, 2]  # b invented the arnona
    assert summary["by_state"]["field_only"]["parking"] == [2, 2]
    assert summary["by_part"]["amount"]["vaad"] == [1, 2]
    assert summary["by_part"]["status"]["vaad"] == [2, 2]
    assert summary["by_part"]["wording"]["vaad"] == [0, 0]  # no wording expected in these rows


def test_score_fails_when_a_listing_has_no_output():
    silent = plan("field_only")
    answers = [answers_record("a", vaad=silent, arnona=silent, parking=silent, broker_fee=silent)]
    with pytest.raises(KeyError):
        s3a.score(answers, {})


def test_the_report_marks_small_cells_and_lists_failures():
    rows = scored_rows()
    report = s3a.render_report(s3a.summarize(rows), rows, {"extractor_prompt_version": 1})
    assert "1/2 (50%)*" in report  # n = 2 is under SMALL_CELL
    assert "| b | vaad | text_only |" in report
    assert "| a | vaad |" not in report  # a correct cost is not a failure
    assert "Gemini" in report and "optimistic" in report


def test_the_report_separates_the_costs_the_text_speaks_about():
    # A model that answers unknown everywhere is right on every silent cost, so the overall
    # number alone would flatter it. Rows: a and b vaad are text_only (1 of 2 right); the rest are silent.
    rows = scored_rows()
    report = s3a.render_report(s3a.summarize(rows), rows, {"extractor_prompt_version": 1})
    assert "Overall: 6/8 (75%)" in report
    assert "Costs the text speaks about: 1/2 (50%)" in report
    assert "Costs the text is silent about: 5/6 (83%)" in report


def test_a_cell_with_no_listings_is_shown_as_a_dash():
    rows = scored_rows()
    report = s3a.render_report(s3a.summarize(rows), rows, {"extractor_prompt_version": 1})
    vague_line = next(line for line in report.splitlines() if line.startswith("| vague |"))
    assert vague_line.count("—") == len(s3a.COSTS)


# --- The prompt: the text only, nothing from the answer sheet ---


def listing(listing_id="gen-0001", text="דירה יפה, ועד בית 450"):
    return {
        "listing_id": listing_id,
        "owner_description": text,
        "field_costs": {"rent_monthly": 98765, "vaad": {"status": "extra", "amount": 87654}},
        "publication": {"advertiser_type": "private"},
    }


def test_the_prompt_holds_the_text_and_none_of_the_fields():
    prompt = s3a.build_prompt(listing())
    assert "דירה יפה, ועד בית 450" in prompt
    for leaked in ("98765", "87654", "private", "field_costs", "expected", "text_plan", "conflict_amounts"):
        assert leaked not in prompt


def test_version_1_is_the_frozen_v2_prompt():
    # Version 1 is a baseline: the rules of prompt v2 as they are, not tuned (Noa, 2026-12-10).
    assert s3a.EXTRACTOR_PROMPT_VERSION == 1
    assert s3a.PROMPT_TEMPLATE == step0_hebrew_test.PROMPT_TEMPLATE


def test_the_prompt_holds_no_wording_from_the_test_listings():
    test_listings = json.loads(open("data/hebrew_test_listings.json", encoding="utf-8").read())
    for item in test_listings:
        words = re.findall(r"[א-ת\"']+", item["text"])
        for i in range(len(words) - 1):
            assert " ".join(words[i : i + 2]) not in s3a.PROMPT_TEMPLATE


# --- The schema is accepted by the SDK, checked locally ---


def test_the_sdk_accepts_the_schema_locally():
    assert _transformers.t_schema(None, TextCosts) is not None
    s3a.check_schema_with_sdk()


def test_the_local_check_can_fail():
    class Bad(BaseModel):
        x: float = Field(gt=0)  # the SDK does not translate gt (build log, step 4.3)

    with pytest.raises(Exception):
        _transformers.t_schema(None, Bad)


# --- Running over the listings: stop on error, resume, the request cap ---


def fake_stats():
    return {"api_calls": 0, "cache_hits": 0, "prompt_tokens": 0, "output_tokens": 0, "total_tokens": 0, "calls_without_usage": 0}


class FakeExtractor:
    """Calls the "model" for a prompt it has not answered yet; an answered prompt is a cache hit."""

    def __init__(self, stats, fail_on=None, attempts_per_call=1):
        self.stats = stats
        self.fail_on = fail_on
        self.attempts_per_call = attempts_per_call
        self.cache = {}

    def __call__(self, prompt):
        if prompt in self.cache:
            self.stats["cache_hits"] += 1
            return self.cache[prompt]
        self.stats["api_calls"] += self.attempts_per_call
        if self.fail_on and self.fail_on in prompt:
            raise RuntimeError("provider error")
        result = TextCosts(
            vaad=CostItem(status="unknown"),
            arnona=CostItem(status="unknown"),
            parking=CostItem(status="unknown"),
            broker_fee=CostItem(status="unknown"),
            evidence="",
        )
        self.cache[prompt] = result
        return result


LISTINGS = [listing(f"gen-000{i}", f"טקסט {i}") for i in range(1, 5)]


def test_all_listings_are_extracted_and_every_attempt_is_counted(tmp_path):
    stats = fake_stats()
    outputs, progress = s3a.extract_all(LISTINGS, FakeExtractor(stats), tmp_path / "progress.json", stats)
    assert set(outputs) == {item["listing_id"] for item in LISTINGS}
    assert progress["totals"]["api_calls"] == 4
    assert progress["attempts_by_listing"] == {item["listing_id"]: 1 for item in LISTINGS}


def test_an_error_stops_the_run_and_the_attempts_are_saved(tmp_path):
    stats = fake_stats()
    extractor = FakeExtractor(stats, fail_on="טקסט 3", attempts_per_call=3)
    path = tmp_path / "progress.json"
    with pytest.raises(RuntimeError):
        s3a.extract_all(LISTINGS, extractor, path, stats)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["totals"]["api_calls"] == 9  # two listings and the failed one, 3 attempts each
    assert saved["attempts_by_listing"]["gen-0003"] == 3


def test_a_resume_continues_from_the_cache_and_adds_to_the_totals(tmp_path):
    path = tmp_path / "progress.json"
    stats = fake_stats()
    extractor = FakeExtractor(stats, fail_on="טקסט 3")
    with pytest.raises(RuntimeError):
        s3a.extract_all(LISTINGS, extractor, path, stats)

    # A new process: fresh counters, the same disk cache.
    stats2 = fake_stats()
    extractor.stats, extractor.fail_on = stats2, None
    outputs, progress = s3a.extract_all(LISTINGS, extractor, path, stats2)
    assert len(outputs) == 4
    assert stats2["api_calls"] == 2 and stats2["cache_hits"] == 2  # 3 and 4 called, 1 and 2 cached
    assert progress["totals"]["api_calls"] == 5  # 3 in the first process, 2 in the second
    assert progress["attempts_by_listing"]["gen-0003"] == 2


def test_the_run_stops_before_it_could_pass_the_request_cap(tmp_path):
    path = tmp_path / "progress.json"
    stats = fake_stats()
    extractor = FakeExtractor(stats)
    with pytest.raises(s3a.RequestCapReached):
        s3a.extract_all(LISTINGS, extractor, path, stats, cap=2 + s3a.MAX_ATTEMPTS)
    # After three listings (3 requests), a fourth could need MAX_ATTEMPTS more and pass the cap: stop before calling it.
    assert stats["api_calls"] == 3
    assert json.loads(path.read_text(encoding="utf-8"))["totals"]["api_calls"] == 3


def test_the_retry_policy_is_the_approved_one():
    assert s3a.MAX_ATTEMPTS == 3
    assert s3a.RETRY_STATUS_CODES == frozenset({503})
    assert s3a.REQUEST_CAP == 350


# --- The frozen corpus ---


def test_the_frozen_corpus_gives_800_costs_in_known_states():
    answers = json.loads((s3a.CORPUS_DIR / "answers.json").read_text(encoding="utf-8"))
    listings = json.loads((s3a.CORPUS_DIR / "listings.json").read_text(encoding="utf-8"))
    assert len(answers) == len(listings) == 200
    cells = [(r["listing_id"], cost, p["state"]) for r in answers for cost, p in r["text_plan"]["costs"].items()]
    assert len(cells) == 800
    assert {state for _, _, state in cells} <= set(STATES)
    for record in answers:
        for cost in s3a.COSTS:
            s3a.expected_from_text(record["text_plan"]["costs"][cost])


def test_the_run_record_names_the_version_and_counts_every_attempt():
    rows = scored_rows()
    progress = {"totals": {**fake_stats(), "api_calls": 205}, "attempts_by_listing": {"a": 3, "b": 1}}
    record = s3a.build_run_record(rows, {"a": {}, "b": {}}, progress, "2026-12-10T12:00:00")
    assert record["extractor_prompt_version"] == 1
    assert record["requests"]["api_calls"] == 205
    assert record["requests"]["listings_with_retries"] == {"a": 3}
    assert record["schema"] == TextCosts.model_json_schema()
