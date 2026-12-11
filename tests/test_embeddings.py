"""Unit tests for the sentence index, with a fake embedding model. No torch, no download, no network."""

import numpy as np
import pytest

import embeddings as e
from fake_encoder import FakeEncoder

WORDS = ["אור", "שקט", "מעלית", "מחסן", "חניה", "מרפסת"]

# Three made-up listings. "long" says the bright thing in one sentence out of four.
TEXTS = {
    "short": "דירה עם אור.",
    "long": "יש מעלית ומחסן. יש חניה ומרפסת. הרבה אור. יש מעלית.",
    "other": "רחוב שקט. יש מעלית.",
}


@pytest.fixture
def encoder() -> FakeEncoder:
    return FakeEncoder(WORDS)


@pytest.fixture
def index(encoder) -> e.SentenceIndex:
    return e.build_index(TEXTS, encoder, model="fake", listings_sha256="abc")


# --- splitting a text into sentences ---


def test_a_text_is_split_at_sentence_ends():
    assert e.split_sentences("דירה מוארת. יש מעלית! מתאים לזוג? כן") == ["דירה מוארת.", "יש מעלית!", "מתאים לזוג?", "כן"]


def test_a_decimal_point_does_not_end_a_sentence():
    assert e.split_sentences("דירת 2.5 חדרים בשטח 60 מ\"ר. קומה 3.") == ["דירת 2.5 חדרים בשטח 60 מ\"ר.", "קומה 3."]


def test_repeated_marks_and_new_lines():
    assert e.split_sentences("דירה מדהימה!! חייבים לראות\nקומה 2") == ["דירה מדהימה!!", "חייבים לראות", "קומה 2"]


def test_a_text_with_no_sentence_end_is_one_sentence():
    assert e.split_sentences("דירת 3 חדרים בגבעתיים") == ["דירת 3 חדרים בגבעתיים"]


def test_empty_pieces_are_dropped_and_a_text_always_gives_a_sentence():
    assert e.split_sentences("  שקטה.   \n\n מוארת.  ") == ["שקטה.", "מוארת."]
    assert e.split_sentences("...") == ["..."]  # nothing to split: the text itself


# --- building the index ---


def test_every_sentence_gets_a_vector_and_points_to_its_listing(index):
    assert index.listing_ids == ["short", "long", "other"]
    assert index.sentences == [
        "דירה עם אור.",
        "יש מעלית ומחסן.", "יש חניה ומרפסת.", "הרבה אור.", "יש מעלית.",
        "רחוב שקט.", "יש מעלית.",
    ]
    assert index.sentence_listing.tolist() == [0, 1, 1, 1, 1, 2, 2]
    assert index.sentence_vectors.shape == (7, len(WORDS) + 1)
    assert index.text_vectors.shape == (3, len(WORDS) + 1)  # the whole-text baseline, one per listing


def test_listing_texts_are_encoded_with_the_passage_prefix(encoder, index):
    assert len(encoder.seen) == 7 + 3
    assert all(text.startswith("passage: ") for text in encoder.seen)
    assert "passage: הרבה אור." in encoder.seen
    assert "passage: " + TEXTS["long"] in encoder.seen


def test_vectors_have_length_one(index):
    assert np.allclose(np.linalg.norm(index.sentence_vectors, axis=1), 1.0)
    assert np.allclose(np.linalg.norm(index.text_vectors, axis=1), 1.0)


def test_the_index_records_what_it_was_built_from(index):
    assert (index.model, index.listings_sha256) == ("fake", "abc")


# --- similarity ---


def test_the_query_is_encoded_with_the_query_prefix(encoder, index):
    encoder.seen.clear()
    e.similarity(index, "אור", encoder, ["short"])
    assert encoder.seen == ["query: אור"]


def test_best_sentence_is_the_highest_sentence_of_each_listing(encoder, index):
    scores = e.similarity(index, "אור", encoder, ["short", "long", "other"], variant="best_sentence")
    sentence_scores = index.sentence_vectors @ encoder(["query: אור"])[0]
    assert scores["short"] == pytest.approx(sentence_scores[0])
    assert scores["long"] == pytest.approx(max(sentence_scores[1:5]))
    assert scores["other"] == pytest.approx(max(sentence_scores[5:7]))


def test_one_sentence_about_the_query_is_found_inside_a_long_text(encoder, index):
    """The reason for the sentence level: the whole text averages the one matching sentence away."""
    whole = e.similarity(index, "אור", encoder, ["short", "long"], variant="whole_text")
    best = e.similarity(index, "אור", encoder, ["short", "long"], variant="best_sentence")
    assert whole["long"] < 0.5 < whole["short"]
    assert best["long"] > 0.9 and best["short"] > 0.9


def test_top_two_mean_averages_the_two_best_sentences(encoder, index):
    scores = e.similarity(index, "אור", encoder, ["short", "long"], variant="top_two_mean")
    sentence_scores = np.sort(index.sentence_vectors[1:5] @ encoder(["query: אור"])[0])[::-1]
    assert scores["long"] == pytest.approx((sentence_scores[0] + sentence_scores[1]) / 2)
    # A listing with a single sentence: that sentence alone.
    best = e.similarity(index, "אור", encoder, ["short"], variant="best_sentence")
    assert scores["short"] == pytest.approx(best["short"])


def test_the_default_form_is_the_mean_of_the_top_two_sentences(encoder, index):
    """Noa's decision of 2026-12-10, after the measurement of step 2.2."""
    ids = ["short", "long", "other"]
    assert e.DEFAULT_VARIANT == "top_two_mean"
    assert e.similarity(index, "אור", encoder, ids) == e.similarity(index, "אור", encoder, ids, variant="top_two_mean")
    assert e.similarity(index, "אור", encoder, ids) != e.similarity(index, "אור", encoder, ids, variant="best_sentence")


def test_only_the_listings_asked_for_are_scored(encoder, index):
    assert set(e.similarity(index, "אור", encoder, ["long"])) == {"long"}
    assert e.similarity(index, "אור", encoder, []) == {}


def test_an_unknown_listing_or_variant_is_an_error(encoder, index):
    with pytest.raises(KeyError):
        e.similarity(index, "אור", encoder, ["not-in-the-index"])
    with pytest.raises(ValueError):
        e.similarity(index, "אור", encoder, ["short"], variant="median")


def test_the_same_query_twice_gives_the_same_scores(encoder, index):
    ids = ["short", "long", "other"]
    assert e.similarity(index, "שקט", encoder, ids) == e.similarity(index, "שקט", encoder, ids)


# --- the neutral-query subtraction: an option, off by default ---


def test_without_a_neutral_query_nothing_changes_and_only_the_query_is_encoded(encoder, index):
    ids = ["short", "long", "other"]
    for variant in e.VARIANTS:
        encoder.seen.clear()
        plain = e.similarity(index, "אור", encoder, ids, variant=variant)
        assert encoder.seen == ["query: אור"]
        assert plain == e.similarity(index, "אור", encoder, ids, variant=variant, neutral_query=None)


def test_the_neutral_query_is_encoded_with_the_query_prefix(encoder, index):
    encoder.seen.clear()
    e.similarity(index, "אור", encoder, ["short"], neutral_query="דירה")
    assert encoder.seen == ["query: אור", "query: דירה"]


def test_every_sentence_loses_its_score_for_the_neutral_query(encoder, index):
    """The subtraction is per sentence, before a listing's best sentences are picked."""
    ids = ["short", "long", "other"]
    for_query = index.sentence_vectors @ encoder(["query: אור"])[0]
    for_neutral = index.sentence_vectors @ encoder(["query: מעלית"])[0]
    corrected = for_query - for_neutral

    best = e.similarity(index, "אור", encoder, ids, variant="best_sentence", neutral_query="מעלית")
    assert best["short"] == pytest.approx(corrected[0])
    assert best["long"] == pytest.approx(max(corrected[1:5]))
    assert best["other"] == pytest.approx(max(corrected[5:7]))

    top_two = e.similarity(index, "אור", encoder, ids, variant="top_two_mean", neutral_query="מעלית")
    assert top_two["long"] == pytest.approx(np.sort(corrected[1:5])[::-1][:2].mean())
    # Not the same as correcting the listing's score afterwards: the best two are picked after the subtraction.
    plain_two = np.argsort(for_query[1:5])[::-1][:2]
    assert top_two["long"] != pytest.approx(corrected[1:5][plain_two].mean())


def test_the_whole_text_loses_its_score_for_the_neutral_query(encoder, index):
    for_query = index.text_vectors @ encoder(["query: אור"])[0]
    for_neutral = index.text_vectors @ encoder(["query: מעלית"])[0]
    scores = e.similarity(index, "אור", encoder, ["short", "long", "other"], variant="whole_text", neutral_query="מעלית")
    assert [scores[i] for i in ("short", "long", "other")] == pytest.approx((for_query - for_neutral).tolist())


def test_a_sentence_that_only_shares_the_neutral_word_with_the_query_loses_its_lead():
    """What the option is for: "הדירה מרוהטת." is close to any query that says "דירה"."""
    encoder = FakeEncoder(["דירה", "אור", "מעלית", "מחסן"])
    texts = {"generic": "הדירה מרוהטת.", "bright": "יש הרבה אור וגם מעלית ומחסן."}
    index = e.build_index(texts, encoder, model="fake", listings_sha256="abc")
    for variant in e.VARIANTS:
        plain = e.similarity(index, "דירה עם אור", encoder, list(texts), variant=variant)
        corrected = e.similarity(index, "דירה עם אור", encoder, list(texts), variant=variant, neutral_query="דירה")
        assert plain["generic"] > plain["bright"]
        assert corrected["bright"] > corrected["generic"]


# --- the sentences behind a score ---


def test_the_sentences_behind_a_score_are_named_best_first(encoder, index):
    score, sentences = e.similarity_with_sentences(index, "אור", encoder, ["long"], variant="top_two_mean")["long"]
    assert len(sentences) == 2
    assert index.sentences[sentences[0][0]] == "הרבה אור."  # a position in index.sentences, and its score
    assert sentences[0][1] > sentences[1][1]
    assert score == pytest.approx((sentences[0][1] + sentences[1][1]) / 2)


def test_the_best_sentence_form_names_one_sentence_and_the_whole_text_names_none(encoder, index):
    score, sentences = e.similarity_with_sentences(index, "אור", encoder, ["long"], variant="best_sentence")["long"]
    assert [index.sentences[position] for position, _ in sentences] == ["הרבה אור."]
    assert score == pytest.approx(sentences[0][1])
    _, none = e.similarity_with_sentences(index, "אור", encoder, ["long"], variant="whole_text")["long"]
    assert none == []


def test_a_listing_with_one_sentence_names_only_that_one(encoder, index):
    _, sentences = e.similarity_with_sentences(index, "אור", encoder, ["short"])["short"]
    assert [index.sentences[position] for position, _ in sentences] == ["דירה עם אור."]


@pytest.mark.parametrize("neutral_query", [None, "מעלית"])
def test_the_scores_with_sentences_are_exactly_the_scores_of_similarity(encoder, index, neutral_query):
    for variant in e.VARIANTS:
        scores = e.similarity(index, "אור", encoder, list(TEXTS), variant, neutral_query)
        detailed = e.similarity_with_sentences(index, "אור", encoder, list(TEXTS), variant, neutral_query)
        assert {listing_id: score for listing_id, (score, _) in detailed.items()} == scores


def test_with_a_neutral_query_the_sentence_scores_are_the_ones_after_the_subtraction(encoder, index):
    _, plain = e.similarity_with_sentences(index, "אור", encoder, ["long"], "top_two_mean")["long"]
    _, corrected = e.similarity_with_sentences(index, "אור", encoder, ["long"], "top_two_mean", neutral_query="מעלית")["long"]
    assert index.sentences[plain[0][0]] == index.sentences[corrected[0][0]] == "הרבה אור."
    assert corrected[0][1] < plain[0][1]
    # Without the subtraction the second sentence is one about an elevator; with it, that sentence falls behind.
    assert "מעלית" in index.sentences[plain[1][0]]
    assert "מעלית" not in index.sentences[corrected[1][0]]


# --- saving and loading ---


def test_a_saved_index_loads_back_the_same(index, tmp_path):
    e.save_index(index, tmp_path / "index")
    assert sorted(p.name for p in (tmp_path / "index").iterdir()) == ["index.json", "sentence_vectors.npy", "text_vectors.npy"]
    loaded = e.load_index(tmp_path / "index", model="fake", listings_sha256="abc")
    assert loaded.listing_ids == index.listing_ids
    assert loaded.sentences == index.sentences
    assert loaded.sentence_listing.tolist() == index.sentence_listing.tolist()
    assert np.array_equal(loaded.sentence_vectors, index.sentence_vectors)
    assert np.array_equal(loaded.text_vectors, index.text_vectors)


def test_an_index_of_other_listings_or_another_model_is_refused(index, tmp_path):
    e.save_index(index, tmp_path)
    with pytest.raises(ValueError, match="other listings"):
        e.load_index(tmp_path, model="fake", listings_sha256="something-else")
    with pytest.raises(ValueError, match="another model"):
        e.load_index(tmp_path, model="real", listings_sha256="abc")
