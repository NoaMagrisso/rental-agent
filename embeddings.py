"""Sentence-level embeddings of the listing texts: split, index, similarity. Knows nothing about apartments.

Every sentence of a text is encoded as its own vector, and a listing is scored by the mean of
its two best matching sentences for the query (Noa, 2026-12-10, after the measurement of step
2.2: 15 queries, one run, weak evidence). One vector for a whole text is an average of everything
it says, so one word barely moves it; that vector is kept here as the baseline ("whole_text").
The best single sentence is kept too: it was the first choice, and it measured no better than
the whole text.

The index is two NumPy matrices saved as .npy and a mapping from each sentence to its listing.
The search is exact: vectors have length 1, so a dot product is the cosine. No vector DB: with
200 listings and a few thousand sentences at most, an exact search is one small matrix product.
similarity() is the one function a vector DB would replace at scale.

The model is given from outside as a function (Encode), so unit tests run with a fake one and
never need torch. e5_encoder() is the real one: multilingual-e5-base on CPU, from the local
Hugging Face cache only. This file never goes to the network.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

E5_MODEL = "intfloat/multilingual-e5-base"

# multilingual-e5 was trained with these prefixes: a search query and a text to be found.
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "

# How a listing is scored from its vectors. whole_text is the baseline: one vector per listing.
VARIANTS = ("whole_text", "best_sentence", "top_two_mean")
DEFAULT_VARIANT = "top_two_mean"

# Texts in, one vector of length 1 per text out.
Encode = Callable[[list[str]], np.ndarray]

# A sentence ends at . ! or ? followed by a space, or at a new line. The dot in "2.5" is followed
# by a digit, not a space, so it does not end a sentence.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


def split_sentences(text: str) -> list[str]:
    """The sentences of a text, in order. A text always gives at least one."""
    pieces = [piece.strip() for piece in _SENTENCE_END.split(text)]
    return [piece for piece in pieces if piece] or [text.strip()]


@dataclass
class SentenceIndex:
    model: str  # the embedding model the vectors came from
    listings_sha256: str  # the listings file the index was built from
    listing_ids: list[str]
    text_vectors: np.ndarray  # one row per listing: its whole text (the baseline)
    sentences: list[str]
    sentence_listing: np.ndarray  # for every sentence, the position of its listing in listing_ids
    sentence_vectors: np.ndarray  # one row per sentence


def build_index(texts: dict[str, str], encode: Encode, model: str, listings_sha256: str) -> SentenceIndex:
    """Encode every text, whole and sentence by sentence. texts maps a listing id to its text."""
    listing_ids = list(texts)
    sentences: list[str] = []
    sentence_listing: list[int] = []
    for position, listing_id in enumerate(listing_ids):
        for sentence in split_sentences(texts[listing_id]):
            sentences.append(sentence)
            sentence_listing.append(position)
    return SentenceIndex(
        model=model,
        listings_sha256=listings_sha256,
        listing_ids=listing_ids,
        text_vectors=encode([PASSAGE_PREFIX + texts[listing_id] for listing_id in listing_ids]),
        sentences=sentences,
        sentence_listing=np.array(sentence_listing),
        sentence_vectors=encode([PASSAGE_PREFIX + sentence for sentence in sentences]),
    )


def similarity_with_sentences(
    index: SentenceIndex,
    query: str,
    encode: Encode,
    listing_ids: list[str],
    variant: str = DEFAULT_VARIANT,
    neutral_query: str | None = None,
) -> dict[str, tuple[float, list[tuple[int, float]]]]:
    """The similarity of the query to each listing asked for, and the sentences the score was made from.

    For each listing: its score, and its sentences that entered the score, best first, each as its
    position in index.sentences and its own score. One sentence for best_sentence, up to two for
    top_two_mean, none for whole_text (one vector for the whole text). similarity() is this
    without the sentences; the measurement keeps them, so a result can be read by eye.
    """
    if variant not in VARIANTS:
        raise ValueError(f"unknown variant: {variant}")
    position_of = {listing_id: position for position, listing_id in enumerate(index.listing_ids)}
    positions = [position_of[listing_id] for listing_id in listing_ids]  # KeyError: a listing not in the index
    if not positions:
        return {}

    query_vector = encode([QUERY_PREFIX + query])[0]
    if neutral_query is not None:
        # v @ query - v @ neutral is v @ (query - neutral): one subtraction here corrects every score below.
        query_vector = query_vector - encode([QUERY_PREFIX + neutral_query])[0]
    found = {}
    for listing_id, position in zip(listing_ids, positions):
        if variant == "whole_text":
            found[listing_id] = (float(index.text_vectors[position] @ query_vector), [])
            continue
        own_positions = np.flatnonzero(index.sentence_listing == position)
        own = index.sentence_vectors[own_positions] @ query_vector
        top = 1 if variant == "best_sentence" else 2  # a listing with one sentence has only that one
        best = np.argsort(-own, kind="stable")[:top]  # equal scores: the earlier sentence first
        found[listing_id] = (float(own[best].mean()), [(int(own_positions[i]), float(own[i])) for i in best])
    return found


def similarity(
    index: SentenceIndex,
    query: str,
    encode: Encode,
    listing_ids: list[str],
    variant: str = DEFAULT_VARIANT,
    neutral_query: str | None = None,
) -> dict[str, float]:
    """The cosine similarity of the query to each listing asked for, and only to those.

    The hard filters run first, in code; this is called with the listings that remain.
    This is the one function a vector DB would replace.

    neutral_query is an option of the experiment of 2026-12-11, off by default (Noa, 2026-12-11: it
    stays in the code as a documented experiment that did not work). A sentence can be close to
    every query (a short "הדירה X." is close to any query that opens with "דירה"). With a neutral
    query, a word that says nothing of what is asked, every sentence (and every whole text) loses
    its score for the neutral query before a listing's best sentences are picked. The result is
    then a difference of two cosines, not a cosine: it can be negative.
    """
    found = similarity_with_sentences(index, query, encode, listing_ids, variant, neutral_query)
    return {listing_id: score for listing_id, (score, _) in found.items()}


def save_index(index: SentenceIndex, index_dir: Path) -> None:
    index_dir = Path(index_dir)
    index_dir.mkdir(parents=True, exist_ok=True)
    np.save(index_dir / "text_vectors.npy", index.text_vectors)
    np.save(index_dir / "sentence_vectors.npy", index.sentence_vectors)
    about = {
        "model": index.model,
        "listings_sha256": index.listings_sha256,
        "listing_ids": index.listing_ids,
        "sentences": index.sentences,
        "sentence_listing": index.sentence_listing.tolist(),
    }
    (index_dir / "index.json").write_bytes((json.dumps(about, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))


def load_index(index_dir: Path, model: str, listings_sha256: str) -> SentenceIndex:
    """Read a saved index. Refuses one built from other listings or with another model."""
    index_dir = Path(index_dir)
    about = json.loads((index_dir / "index.json").read_text(encoding="utf-8"))
    if about["listings_sha256"] != listings_sha256:
        raise ValueError(f"{index_dir}: the index was built from other listings; build it again")
    if about["model"] != model:
        raise ValueError(f"{index_dir}: the index was built with another model ({about['model']}); build it again")
    return SentenceIndex(
        model=about["model"],
        listings_sha256=about["listings_sha256"],
        listing_ids=about["listing_ids"],
        text_vectors=np.load(index_dir / "text_vectors.npy"),
        sentences=about["sentences"],
        sentence_listing=np.array(about["sentence_listing"]),
        sentence_vectors=np.load(index_dir / "sentence_vectors.npy"),
    )


def e5_encoder() -> Encode:
    """The real model: multilingual-e5-base on CPU, read from the local Hugging Face cache only."""
    from sentence_transformers import SentenceTransformer  # imported here: tests and CI run without torch

    model = SentenceTransformer(E5_MODEL, device="cpu", local_files_only=True)

    def encode(texts: list[str]) -> np.ndarray:
        return model.encode(texts, normalize_embeddings=True, batch_size=16, show_progress_bar=False)

    return encode
