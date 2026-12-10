"""Unit tests for the ingest, on temporary directories. No model calls, no network.

The made-up corpus is the first listings of the saved corpus, with made-up extractor answers.
"""

import json
from pathlib import Path

import pytest

import ingest as ing
from schemas import IngestedListing

ROOT = Path(__file__).parent.parent
SAVED_CORPUS = ROOT / "corpus" / "seed-2126-text-v1"

UNKNOWN = {"status": "unknown", "amount": None, "period_months": None, "months_of_rent": None, "wording": None}


def text_costs(**overrides) -> dict:
    answer = {"vaad": UNKNOWN, "arnona": UNKNOWN, "parking": UNKNOWN, "broker_fee": UNKNOWN, "evidence": ""}
    answer.update(overrides)
    return answer


@pytest.fixture
def corpus(tmp_path) -> tuple[Path, Path, list[dict]]:
    """A corpus of three listings and an extractor run of it, in a temporary directory."""
    listings = json.loads((SAVED_CORPUS / "listings.json").read_text(encoding="utf-8"))[:3]
    corpus_dir = tmp_path / "corpus" / "tiny"
    corpus_dir.mkdir(parents=True)
    listings_bytes = ing._json_bytes(listings)
    (corpus_dir / "listings.json").write_bytes(listings_bytes)
    run = {
        "model": "fake-model",
        "extractor_prompt_version": 7,
        "corpus_files": {"listings.json": ing.normalized_sha256(listings_bytes)},
        "outputs": {listing["listing_id"]: text_costs() for listing in listings},
    }
    run_path = tmp_path / "run.json"
    run_path.write_bytes(ing._json_bytes(run))
    return corpus_dir, run_path, listings


def rewrite_run(run_path: Path, change) -> None:
    run = json.loads(run_path.read_text(encoding="utf-8"))
    change(run)
    run_path.write_bytes(ing._json_bytes(run))


def test_every_listing_is_ingested_with_its_text_costs_and_merged_costs(corpus):
    corpus_dir, run_path, listings = corpus
    ingested, manifest = ing.ingest(corpus_dir, run_path)
    assert [l.listing_id for l in ingested] == [l["listing_id"] for l in listings]
    assert manifest["count"] == 3
    for listing, raw in zip(ingested, listings):
        assert listing.owner_description == raw["owner_description"]  # what the owner gave is untouched
        assert listing.costs.rent_monthly == raw["field_costs"]["rent_monthly"]
        assert set(listing.costs.sources) == {"vaad", "arnona", "parking", "broker_fee"}


def test_the_text_answer_reaches_the_merged_costs(corpus):
    corpus_dir, run_path, listings = corpus
    first = listings[0]
    assert first["field_costs"]["parking"]["status"] == "unknown"  # so the text is the only source
    stated = {**UNKNOWN, "status": "extra", "amount": 350, "period_months": 1}
    rewrite_run(run_path, lambda run: run["outputs"].__setitem__(first["listing_id"], text_costs(parking=stated)))
    ingested, _ = ing.ingest(corpus_dir, run_path)
    assert ingested[0].costs.parking.amount == 350
    assert ingested[0].costs.sources["parking"] == "text"
    assert ingested[0].text_costs.parking.amount == 350


def test_features_from_text_is_none_until_it_is_extracted(corpus):
    corpus_dir, run_path, _ = corpus
    ingested, manifest = ing.ingest(corpus_dir, run_path)
    assert all(listing.features_from_text is None for listing in ingested)
    assert manifest["features_from_text"] == "not extracted"


def test_the_manifest_says_what_the_ingest_was_built_from(corpus):
    corpus_dir, run_path, _ = corpus
    _, manifest = ing.ingest(corpus_dir, run_path)
    assert manifest["corpus"] == "tiny"
    assert manifest["extractor_run"] == "run.json"
    assert manifest["extractor_prompt_version"] == 7
    assert manifest["model"] == "fake-model"
    assert manifest["corpus_listings_sha256"] == ing.normalized_sha256((corpus_dir / "listings.json").read_bytes())
    assert sum(manifest["sources"]["vaad"].values()) == 3


def test_an_extractor_run_of_other_listings_is_refused(corpus):
    corpus_dir, run_path, _ = corpus
    rewrite_run(run_path, lambda run: run["corpus_files"].__setitem__("listings.json", "0" * 64))
    with pytest.raises(ValueError, match="other listings"):
        ing.ingest(corpus_dir, run_path)


def test_a_listing_with_no_output_is_refused(corpus):
    corpus_dir, run_path, listings = corpus
    rewrite_run(run_path, lambda run: run["outputs"].pop(listings[1]["listing_id"]))
    with pytest.raises(ValueError, match="no output"):
        ing.ingest(corpus_dir, run_path)


def test_the_files_are_byte_identical_on_a_rerun_and_use_lf_only(corpus, tmp_path):
    corpus_dir, run_path, _ = corpus
    first = [p.read_bytes() for p in ing.write_ingested(tmp_path / "a", *ing.ingest(corpus_dir, run_path))]
    second = [p.read_bytes() for p in ing.write_ingested(tmp_path / "b", *ing.ingest(corpus_dir, run_path))]
    assert first == second
    assert all(b"\r" not in content for content in first)
    assert "דירה".encode("utf-8") in first[0] or b"\\u05" not in first[0]  # Hebrew is not escaped


def test_main_writes_under_the_corpus_name_and_load_reads_it_back(corpus, tmp_path, capsys):
    corpus_dir, run_path, _ = corpus
    ing.main(["--corpus", str(corpus_dir), "--extractor-run", str(run_path)], root=tmp_path / "ingested")
    out_dir = tmp_path / "ingested" / "tiny"
    assert sorted(p.name for p in out_dir.iterdir()) == ["listings.json", "manifest.json"]
    loaded = ing.load_ingested(out_dir)
    assert len(loaded) == 3
    assert all(isinstance(listing, IngestedListing) for listing in loaded)
    assert "written:" in capsys.readouterr().out


def test_a_listings_file_changed_after_the_ingest_is_refused(corpus, tmp_path):
    corpus_dir, run_path, _ = corpus
    out_dir = tmp_path / "out"
    ing.write_ingested(out_dir, *ing.ingest(corpus_dir, run_path))
    path = out_dir / "listings.json"
    path.write_bytes(path.read_bytes().replace(b'"active"', b'"archived"', 1))
    with pytest.raises(ValueError, match="does not match its manifest"):
        ing.load_ingested(out_dir)


def test_the_saved_ingest_matches_the_saved_corpus():
    """The committed ingested files: they load, and they were built from the committed corpus."""
    saved = ing.INGESTED_ROOT / SAVED_CORPUS.name
    listings = ing.load_ingested(saved)
    manifest = json.loads((saved / "manifest.json").read_text(encoding="utf-8"))
    assert len(listings) == manifest["count"] == 200
    assert manifest["corpus_listings_sha256"] == ing.normalized_sha256((SAVED_CORPUS / "listings.json").read_bytes())
    assert manifest["merge_rules_version"] == ing.MERGE_RULES_VERSION
