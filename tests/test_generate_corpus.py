"""Unit tests for generate_corpus.py: saving a corpus to listings.json, answers.json and manifest.json.

No model calls, no network. Every test writes to a temporary directory, never to corpus/.
A small corpus (20 listings) keeps the tests fast; the real point function is used, so the
saved points are the real ones.
"""

import hashlib
import json
import typing
from pathlib import Path

import pytest
from pydantic import BaseModel

from generate_corpus import DATA_FILES, main, normalized_sha256, write_corpus
from generator import GENERATOR_VERSION, AnswerRecord, build_corpus, load_sources, load_street_points
from schemas import Listing

DATA = Path(__file__).parent.parent / "data"
SEED = 2126
COUNT = 20
CORPUS_FILES = ["answers.json", "listings.json", "manifest.json"]


@pytest.fixture(scope="module")
def sources():
    return load_sources()


@pytest.fixture(scope="module")
def points():
    return load_street_points()


@pytest.fixture(scope="module")
def saved(tmp_path_factory, sources, points) -> Path:
    out = tmp_path_factory.mktemp("corpus") / f"seed-{SEED}"
    write_corpus(out, SEED, COUNT, sources, points)
    return out


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


# --- the files ---


def test_exactly_three_files_are_written(saved):
    assert sorted(path.name for path in saved.iterdir()) == CORPUS_FILES


def test_a_second_run_gives_byte_identical_files(saved, tmp_path, sources, points):
    again = tmp_path / "again"
    write_corpus(again, SEED, COUNT, sources, points)
    for name in CORPUS_FILES:
        assert (again / name).read_bytes() == (saved / name).read_bytes(), name


def test_another_seed_gives_other_listings(saved, tmp_path, sources, points):
    other = tmp_path / "other"
    write_corpus(other, SEED + 1, COUNT, sources, points)
    assert (other / "listings.json").read_bytes() != (saved / "listings.json").read_bytes()


def test_the_files_read_back_as_the_corpus_built_in_memory(saved, sources, points):
    listings = [Listing.model_validate(entry) for entry in read(saved / "listings.json")]
    answers = [AnswerRecord.model_validate(entry) for entry in read(saved / "answers.json")]
    in_memory = build_corpus(SEED, COUNT, sources, points)
    assert listings == [listing for listing, _ in in_memory]
    assert answers == [record for _, record in in_memory]
    expected_ids = [f"gen-{index:04d}" for index in range(1, COUNT + 1)]
    assert [listing.listing_id for listing in listings] == expected_ids
    assert [record.listing_id for record in answers] == expected_ids


@pytest.mark.parametrize("name", CORPUS_FILES)
def test_the_format_is_utf8_without_bom_lf_only_and_hebrew_not_escaped(saved, name):
    raw = (saved / name).read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw
    assert raw.endswith(b"\n")
    assert "\\u05" not in raw.decode("utf-8")


def test_hebrew_street_names_are_written_as_hebrew(saved):
    text = (saved / "listings.json").read_text(encoding="utf-8")
    street = read(saved / "listings.json")[0]["location"]["street"]
    assert f'"street": "{street}"' in text


# --- no leak from the answer sheet ---


def field_names(model: type[BaseModel]) -> set[str]:
    """Every field name of a model and of the models nested in it, at any depth."""
    names: set[str] = set()
    seen: set[type] = set()

    def walk(annotation) -> None:
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            if annotation in seen:
                return
            seen.add(annotation)
            for name, field in annotation.model_fields.items():
                names.add(name)
                walk(field.annotation)
        for arg in typing.get_args(annotation):
            walk(arg)

    walk(model)
    return names


def keys_in(value) -> set[str]:
    """Every key of every object in a JSON value, at any depth."""
    if isinstance(value, dict):
        return set(value) | {key for item in value.values() for key in keys_in(item)}
    if isinstance(value, list):
        return {key for item in value for key in keys_in(item)}
    return set()


def test_no_key_that_only_the_answer_sheet_has_appears_in_listings(saved):
    answer_only = field_names(AnswerRecord) - field_names(Listing)
    # The walk reaches nested models, including the text plan of step 1a.
    assert {
        "truth", "price", "price_row", "drawn", "text_plan", "expected", "conflict_amounts", "style", "tone", "length",
        "planted", "in_text",
    } <= answer_only
    leaked = keys_in(read(saved / "listings.json")) & answer_only
    assert not leaked, leaked


def test_every_key_in_listings_is_a_field_of_listing(saved):
    unknown = keys_in(read(saved / "listings.json")) - field_names(Listing)
    assert not unknown, unknown


# --- the manifest ---


def test_the_manifest_holds_seed_count_version_and_hashes_and_no_date(saved):
    manifest = read(saved / "manifest.json")
    assert set(manifest) == {"seed", "count", "generator_version", "data_files", "corpus_files"}
    assert (manifest["seed"], manifest["count"], manifest["generator_version"]) == (SEED, COUNT, GENERATOR_VERSION)


def test_the_manifest_hashes_the_data_files_after_line_ending_normalization(saved):
    manifest = read(saved / "manifest.json")
    assert set(manifest["data_files"]) == set(DATA_FILES)
    for name in DATA_FILES:
        normalized = (DATA / name).read_bytes().replace(b"\r\n", b"\n")
        assert manifest["data_files"][name] == hashlib.sha256(normalized).hexdigest(), name


def test_every_data_file_the_generator_reads_is_hashed():
    # text_plan.md joined in step 1a: it decides what the fields show.
    assert set(DATA_FILES) == {
        "locations.json", "price_source.md", "generator_assumptions.md", "street_geometry.json", "text_plan.md"
    }


def test_the_manifest_hashes_the_two_corpus_files(saved):
    manifest = read(saved / "manifest.json")
    assert set(manifest["corpus_files"]) == {"listings.json", "answers.json"}
    for name, digest in manifest["corpus_files"].items():
        assert digest == hashlib.sha256((saved / name).read_bytes()).hexdigest(), name


def test_crlf_and_lf_give_the_same_hash():
    assert normalized_sha256(b"a\r\nb\r\n") == normalized_sha256(b"a\nb\n")
    assert normalized_sha256(b"a\nb\n") != normalized_sha256(b"a\nc\n")


# --- overwriting ---


def test_a_directory_with_files_is_not_overwritten(saved, sources, points):
    before = {name: (saved / name).read_bytes() for name in CORPUS_FILES}
    with pytest.raises(FileExistsError, match=str(saved.name)):
        write_corpus(saved, SEED + 1, COUNT, sources, points)
    assert {name: (saved / name).read_bytes() for name in CORPUS_FILES} == before


def test_overwrite_writes_when_asked(tmp_path, sources, points):
    out = tmp_path / "seed-x"
    write_corpus(out, SEED, 3, sources, points)
    write_corpus(out, SEED + 1, 3, sources, points, overwrite=True)
    assert read(out / "manifest.json")["seed"] == SEED + 1


# --- the command line ---


def test_main_writes_to_seed_directory_under_the_root(tmp_path):
    main(["--seed", "7", "--count", "5"], root=tmp_path)
    assert sorted(path.name for path in (tmp_path / "seed-7").iterdir()) == CORPUS_FILES
    assert read(tmp_path / "seed-7" / "manifest.json")["count"] == 5


@pytest.mark.parametrize("argv", [["--count", "5"], ["--seed", "7"]])
def test_main_requires_seed_and_count(tmp_path, argv):
    with pytest.raises(SystemExit):
        main(argv, root=tmp_path)
    assert not any(tmp_path.iterdir())
