"""Unit tests for the retrieval measurement, with a fake embedding model. No torch, no model, no network."""

import json

import pytest

import embeddings as e
import eval_retrieval as ev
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


@pytest.fixture
def report() -> dict:
    encoder = FakeEncoder(WORDS, common=1.0)
    index = e.build_index(TEXTS, encoder, model="fake", listings_sha256="abc")
    return ev.evaluate(index, encoder, QUERIES, RELEVANT, k=2)


def test_every_variant_is_measured_on_every_query(report):
    assert set(report["by_variant"]) == set(e.VARIANTS)
    for variant in e.VARIANTS:
        assert [row["text"] for row in report["by_variant"][variant]["queries"]] == ["אור", "שקט"]


def test_the_sentence_level_finds_what_the_whole_text_misses(report):
    """With the whole text, the long bright listing falls behind a listing that is about nothing."""
    whole = report["by_variant"]["whole_text"]["queries"][0]
    best = report["by_variant"]["best_sentence"]["queries"][0]
    assert whole["top"][:2] != best["top"][:2]
    assert best["precision_at_k"] == 1.0
    assert whole["precision_at_k"] == 0.5


def test_each_query_reports_its_metrics_and_the_chance_level(report):
    row = report["by_variant"]["best_sentence"]["queries"][1]
    assert row["feature"] == "quiet"
    assert row["relevant"] == 1
    assert row["chance"] == 0.25  # 1 relevant listing out of 4
    assert row["reciprocal_rank"] == 1.0
    assert row["recall_at_k"] == 1.0


def test_the_summary_is_the_mean_over_the_queries(report):
    summary = report["by_variant"]["best_sentence"]["mean"]
    rows = report["by_variant"]["best_sentence"]["queries"]
    assert summary["precision_at_k"] == pytest.approx(sum(row["precision_at_k"] for row in rows) / 2)
    assert summary["reciprocal_rank"] == 1.0
    assert report["k"] == 2
    assert report["listings"] == 4


def test_the_means_are_also_given_per_kind_of_query(report):
    assert set(report["by_variant"]["best_sentence"]["mean_by_kind"]) == {"paraphrase"}


def test_the_markdown_report_has_a_row_for_every_variant(report):
    text = ev.to_markdown(report)
    for variant in e.VARIANTS:
        assert f"| {variant} |" in text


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
