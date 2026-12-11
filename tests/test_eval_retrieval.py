"""Unit tests for the retrieval measurement, with a fake embedding model. No torch, no model, no network."""

import json
from datetime import datetime

import pytest

import embeddings as e
import eval_retrieval as ev
import run_manifest as rm
from fake_encoder import FakeEncoder
from text_plan import PLANTED, mentions

SAVED_CORPUS = ev.ROOT / "corpus" / "seed-2126-text-v1"

# --- the metrics, on fixed rankings ---


def test_precision_at_k_is_the_share_of_relevant_listings_in_the_first_k():
    relevant = {"a", "c"}
    assert ev.precision_at_k(["a", "b", "c", "d"], relevant, 2) == 0.5
    assert ev.precision_at_k(["a", "b", "c", "d"], relevant, 4) == 0.5
    assert ev.precision_at_k(["b", "d", "a", "c"], relevant, 2) == 0.0


def test_precision_at_k_divides_by_k_even_when_the_list_is_shorter():
    assert ev.precision_at_k(["a"], {"a"}, 5) == 0.2


def test_recall_at_k_is_the_share_of_all_relevant_listings_that_were_found():
    relevant = {"a", "c", "e", "f"}
    assert ev.recall_at_k(["a", "b", "c", "d"], relevant, 2) == 0.25
    assert ev.recall_at_k(["a", "b", "c", "d"], relevant, 4) == 0.5


def test_recall_at_k_has_a_ceiling_when_more_than_k_are_relevant():
    relevant = {str(i) for i in range(10)}
    assert ev.recall_at_k([str(i) for i in range(10)], relevant, 5) == 0.5  # a perfect ranking, and still 0.5


def test_reciprocal_rank_is_one_over_the_place_of_the_first_relevant_listing():
    assert ev.reciprocal_rank(["a", "b", "c"], {"a"}) == 1.0
    assert ev.reciprocal_rank(["a", "b", "c"], {"c"}) == pytest.approx(1 / 3)
    assert ev.reciprocal_rank(["a", "b", "c"], {"z"}) == 0.0


def test_ranking_is_by_score_and_ties_go_to_the_id():
    assert ev.ranked({"b": 0.5, "a": 0.5, "c": 0.9}) == ["c", "a", "b"]


# --- the whole measurement, on a tiny made-up corpus ---

WORDS = ["אור", "שקט", "מעלית", "מחסן", "חניה", "מרפסת"]
TEXTS = {
    "bright-short": "דירה עם אור.",
    "bright-long": "יש מעלית ומחסן. יש חניה ומרפסת. הרבה אור. יש מעלית.",
    "quiet": "רחוב שקט. יש מעלית.",
    "plain": "דירה נחמדה.",  # about nothing: close to every query through the common part only
}
RELEVANT = {"bright": {"bright-short", "bright-long"}, "quiet": {"quiet"}}
QUERIES = [
    {"feature": "bright", "kind": "paraphrase", "text": "אור"},
    {"feature": "quiet", "kind": "paraphrase", "text": "שקט"},
]


def tiny() -> tuple[e.SentenceIndex, FakeEncoder]:
    encoder = FakeEncoder(WORDS, common=1.0)
    return e.build_index(TEXTS, encoder, model="fake", listings_sha256="abc"), encoder


@pytest.fixture
def report() -> dict:
    index, encoder = tiny()
    return ev.evaluate(index, encoder, QUERIES, RELEVANT, k=2, ks=(1, 2))


def ids(row: dict) -> list[str]:
    """The listing ids of a query's returned listings, in order."""
    return [entry["listing_id"] for entry in row["top"]]


def test_every_variant_is_measured_on_every_query(report):
    assert set(report["by_variant"]) == set(e.VARIANTS)
    for variant in e.VARIANTS:
        assert [row["text"] for row in report["by_variant"][variant]["queries"]] == ["אור", "שקט"]


def test_the_sentence_level_finds_what_the_whole_text_misses(report):
    """With the whole text, the long bright listing falls behind a listing that is about nothing."""
    whole = report["by_variant"]["whole_text"]["queries"][0]
    best = report["by_variant"]["best_sentence"]["queries"][0]
    assert ids(whole)[:2] != ids(best)[:2]
    assert best["precision_at_2"] == 1.0
    assert whole["precision_at_2"] == 0.5


def test_each_query_reports_its_metrics_and_the_chance_level(report):
    row = report["by_variant"]["best_sentence"]["queries"][1]
    assert row["feature"] == "quiet"
    assert row["relevant"] == 1
    assert row["chance"] == 0.25  # 1 relevant listing out of 4
    assert row["reciprocal_rank"] == 1.0
    assert row["recall_at_2"] == 1.0


def test_the_summary_is_the_mean_over_the_queries(report):
    summary = report["by_variant"]["best_sentence"]["mean"]
    rows = report["by_variant"]["best_sentence"]["queries"]
    assert summary["precision_at_2"] == pytest.approx(sum(row["precision_at_2"] for row in rows) / 2)
    assert summary["reciprocal_rank"] == 1.0
    assert report["k"] == 2
    assert report["listings"] == 4


def test_the_means_are_also_given_per_kind_of_query(report):
    assert set(report["by_variant"]["best_sentence"]["mean_by_kind"]) == {"paraphrase"}


def test_the_markdown_report_has_a_row_for_every_variant(report):
    text = ev.to_markdown(report)
    for variant in e.VARIANTS:
        assert f"| {variant} |" in text


def test_each_variant_counts_the_different_listings_that_fill_the_top_places(report):
    """Few different listings over many queries: the same listings come up whatever is asked."""
    for variant in e.VARIANTS:
        data = report["by_variant"][variant]
        assert data["distinct_in_top"] == len({listing_id for row in data["queries"] for listing_id in ids(row)[:2]})
    # 2 queries, k = 2: four places. The whole text puts "plain" in both lists; the best sentence does not.
    assert report["by_variant"]["whole_text"]["distinct_in_top"] == 3
    assert report["by_variant"]["best_sentence"]["distinct_in_top"] == 4


# --- precision and recall at several k, and what is kept of every returned listing ---


def test_precision_and_recall_are_reported_at_every_k_next_to_the_mrr(report):
    row = report["by_variant"]["best_sentence"]["queries"][0]  # "אור": 2 relevant listings of 4, both first
    assert (row["precision_at_1"], row["precision_at_2"]) == (1.0, 1.0)
    assert (row["recall_at_1"], row["recall_at_2"]) == (0.5, 1.0)
    assert row["reciprocal_rank"] == 1.0
    assert row["relevant"] == 2
    names = {"precision_at_1", "recall_at_1", "precision_at_2", "recall_at_2", "reciprocal_rank"}
    assert set(report["by_variant"]["best_sentence"]["mean"]) == names
    assert set(report["by_variant"]["best_sentence"]["mean_by_kind"]["paraphrase"]) == names
    assert report["ks"] == [1, 2] and report["k"] == 2


def test_the_measurement_is_at_3_5_and_10_unless_told_otherwise():
    index, encoder = tiny()
    report = ev.evaluate(index, encoder, QUERIES, RELEVANT)
    assert ev.KS == (3, 5, 10)
    assert report["ks"] == [3, 5, 10] and report["k"] == 5
    row = report["by_variant"]["best_sentence"]["queries"][0]
    assert row["precision_at_3"] == pytest.approx(2 / 3)
    assert row["precision_at_10"] == 0.2  # 2 relevant listings in 10 places, also when only 4 listings exist
    assert row["recall_at_3"] == 1.0
    assert len(row["top"]) == 4  # up to the largest k, and no more than there are listings


def test_the_main_k_must_be_one_of_the_ks():
    index, encoder = tiny()
    with pytest.raises(ValueError):
        ev.evaluate(index, encoder, QUERIES, RELEVANT, k=2, ks=(3, 5))


def test_the_different_listings_are_counted_in_the_main_k_places_only():
    index, encoder = tiny()
    best = ev.evaluate(index, encoder, QUERIES, RELEVANT, k=1, ks=(1, 2))["by_variant"]["best_sentence"]
    assert all(len(row["top"]) == 2 for row in best["queries"])  # two listings are kept for each query
    assert best["distinct_in_top"] == 2  # and only the first of each is counted


def test_each_returned_listing_is_kept_with_its_score_and_whether_it_is_relevant(report):
    index, encoder = tiny()
    scores = e.similarity(index, "אור", encoder, list(TEXTS), "best_sentence")
    row = report["by_variant"]["best_sentence"]["queries"][0]
    assert ids(row) == ev.ranked(scores)[:2]
    for entry in row["top"]:
        assert entry["score"] == round(scores[entry["listing_id"]], 6)
        assert entry["relevant"] is True
    quiet = report["by_variant"]["best_sentence"]["queries"][1]  # "שקט": only the listing "quiet" is relevant
    assert [(entry["listing_id"], entry["relevant"]) for entry in quiet["top"]][0] == ("quiet", True)
    assert quiet["top"][1]["relevant"] is False


def test_each_returned_listing_names_the_sentences_that_carried_it(report):
    def entry_of(variant: str, listing_id: str) -> dict:
        [entry] = [entry for entry in report["by_variant"][variant]["queries"][0]["top"] if entry["listing_id"] == listing_id]
        return entry

    best = entry_of("best_sentence", "bright-long")
    assert [(sentence["number"], sentence["text"]) for sentence in best["sentences"]] == [(3, "הרבה אור.")]
    assert best["sentences"][0]["score"] == best["score"]
    two = entry_of("top_two_mean", "bright-long")
    assert len(two["sentences"]) == 2 and two["sentences"][0]["text"] == "הרבה אור."
    assert entry_of("top_two_mean", "bright-short")["sentences"] == [
        {"number": 1, "score": entry_of("top_two_mean", "bright-short")["score"], "text": "דירה עם אור."}
    ]
    assert entry_of("whole_text", "bright-short")["sentences"] == []  # one vector for the whole text: no sentence


def test_the_result_keeps_ids_and_matched_sentences_and_never_a_whole_listing_text(report):
    saved = json.dumps(report, ensure_ascii=False)
    assert "הרבה אור." in saved
    assert TEXTS["bright-long"] not in saved
    assert TEXTS["quiet"] not in saved


# --- the readable report ---

NOW = datetime(2026, 12, 11, 18, 0, 0)
GIT = {"commit": "a" * 40, "uncommitted_changes": False, "uncommitted_files": []}


def test_the_markdown_report_shows_precision_and_recall_at_every_k(report):
    text = ev.to_markdown(report)
    assert "| variant | precision at 1 | recall at 1 | precision at 2 | recall at 2 | MRR |" in text
    assert "| best_sentence | 1.00 | 0.75 | 0.75 | 1.00 | 1.00 |" in text  # the mean of the two queries


def test_the_markdown_report_gives_the_number_of_relevant_listings_of_every_query(report):
    text = ev.to_markdown(report)
    assert "| feature | kind | query | relevant listings | chance |" in text
    assert "| bright | paraphrase | אור | 2 | 0.50 |" in text
    assert "| quiet | paraphrase | שקט | 1 | 0.25 |" in text


def test_the_markdown_report_opens_with_the_run_manifest_when_the_report_has_one(report):
    manifest = rm.build("retrieval-eval", NOW, GIT, {"neutral_query": None}, None)
    text = ev.to_markdown({"run_manifest": manifest, **report})
    assert text.index("## Run manifest") < text.index("### All queries")
    for line in rm.in_words(manifest):
        assert f"- {line}" in text
    assert "## Run manifest" not in ev.to_markdown(report)


def test_the_sample_takes_one_query_of_each_kind_each_of_another_feature():
    queries = [
        {"feature": feature, "kind": kind, "text": f"{feature} {kind} {n}"}
        for feature in ("bright", "quiet", "renovated")
        for kind, n in (("exact", 1), ("same_root", 1), ("same_root", 2), ("paraphrase", 1), ("paraphrase", 2))
    ]
    assert [query["text"] for query in ev.sample_queries(queries)] == ["bright exact 1", "quiet same_root 1", "renovated paraphrase 1"]


def test_a_sample_of_fewer_kinds_than_three_is_shorter_and_never_repeats_a_query():
    assert [query["text"] for query in ev.sample_queries(QUERIES)] == ["אור"]


def test_the_sample_shows_the_whole_text_of_the_first_listings_with_the_sentences_that_carried_them(report):
    text = ev.to_markdown(report, texts=TEXTS)
    sample = text[text.index("## A sample to review by eye") :]
    assert '"אור"' in sample and "top_two_mean" in sample
    assert TEXTS["bright-short"] in sample and TEXTS["bright-long"] in sample  # the two listings kept for this query
    assert TEXTS["quiet"] not in sample
    assert sample.index("bright-short") < sample.index("bright-long")  # in the order of the ranking
    assert "relevant: yes" in sample
    assert "sentence 3" in sample and "הרבה אור." in sample


def test_without_the_listing_texts_the_report_has_no_sample(report):
    assert "A sample to review by eye" not in ev.to_markdown(report)


# --- with and without the neutral-query subtraction ---

NEUTRAL_WORDS = ["דירה", "אור", "שקט", "מעלית", "מחסן"]
NEUTRAL_TEXTS = {
    "generic": "הדירה מרוהטת.",  # shares only the word "דירה" with the queries
    "bright": "יש הרבה אור וגם מעלית ומחסן.",
    "quiet": "רחוב שקט עם מעלית ומחסן.",
}
NEUTRAL_RELEVANT = {"bright": {"bright"}, "quiet": {"quiet"}}
NEUTRAL_QUERIES = [
    {"feature": "bright", "kind": "paraphrase", "text": "דירה עם אור"},
    {"feature": "quiet", "kind": "paraphrase", "text": "דירה עם שקט"},
]


@pytest.fixture
def two_reports() -> tuple[dict, dict]:
    encoder = FakeEncoder(NEUTRAL_WORDS)
    index = e.build_index(NEUTRAL_TEXTS, encoder, model="fake", listings_sha256="abc")
    plain = ev.evaluate(index, encoder, NEUTRAL_QUERIES, NEUTRAL_RELEVANT, k=1, ks=(1,))
    corrected = ev.evaluate(index, encoder, NEUTRAL_QUERIES, NEUTRAL_RELEVANT, k=1, ks=(1,), neutral_query="דירה")
    return plain, corrected


def test_the_report_names_the_neutral_query_it_was_measured_with(two_reports):
    plain, corrected = two_reports
    assert plain["neutral_query"] is None
    assert corrected["neutral_query"] == "דירה"


def test_the_measurement_passes_the_neutral_query_to_the_similarity(two_reports):
    """Without it the generic listing is first for both queries; with it each query finds its own listing."""
    plain, corrected = two_reports
    for variant in e.VARIANTS:
        assert [ids(row) for row in plain["by_variant"][variant]["queries"]] == [["generic"], ["generic"]]
        assert [ids(row) for row in corrected["by_variant"][variant]["queries"]] == [["bright"], ["quiet"]]
        assert plain["by_variant"][variant]["distinct_in_top"] == 1
        assert corrected["by_variant"][variant]["distinct_in_top"] == 2


def test_the_comparison_has_a_row_for_every_variant_without_and_with_the_subtraction(two_reports):
    text = ev.comparison_markdown(*two_reports)
    assert '"דירה"' in text
    for variant in e.VARIANTS:
        assert f"| {variant} | no | 0.00 | 0.50 | 1 |" in text  # the relevant listing is second, behind "generic"
        assert f"| {variant} | yes | 1.00 | 1.00 | 2 |" in text
    assert "| bright | paraphrase | דירה עם אור | 0.00 → 1.00 | 0.00 → 1.00 | 0.00 → 1.00 |" in text


def test_a_comparison_needs_one_report_without_the_subtraction_and_one_with(two_reports):
    plain, corrected = two_reports
    with pytest.raises(ValueError):
        ev.comparison_markdown(corrected, corrected)
    with pytest.raises(ValueError):
        ev.comparison_markdown(plain, plain)


# --- the queries file ---


def load_queries() -> list[dict]:
    return json.loads(ev.QUERIES_PATH.read_text(encoding="utf-8"))["queries"]


def test_every_planted_feature_has_queries_of_every_kind():
    queries = load_queries()
    for feature in PLANTED:
        kinds = {query["kind"] for query in queries if query["feature"] == feature}
        assert kinds == {"exact", "same_root", "paraphrase"}
    assert {query["feature"] for query in queries} == set(PLANTED)


def test_only_an_exact_query_contains_the_planted_word():
    words = ev.planted_words(SAVED_CORPUS)
    assert set(words) == set(PLANTED)
    for query in load_queries():
        word = words[query["feature"]]
        assert mentions(query["text"], word) == (query["kind"] == "exact"), query["text"]


def test_no_query_is_repeated():
    texts = [query["text"] for query in load_queries()]
    assert len(texts) == len(set(texts))
