"""Unit tests for reading data/text_noise.md. No model calls, no network.

Most tests break one thing in a short valid sample. Some tests read the real file, and one
checks it against data/hebrew_test_listings.json: every protected word marked "test listings"
must really appear there.
"""

import dataclasses
import json
import random
import re
from fractions import Fraction
from pathlib import Path

import pytest

from text_noise import NoiseParams, add_noise, load_noise_params, read_protected_words

DATA = Path(__file__).parent.parent / "data"
NOISE_FILE = DATA / "text_noise.md"
TEST_LISTINGS = DATA / "hebrew_test_listings.json"

SAMPLE = """# Text noise

## 1. Rates

| Item | Value |
|---|---|
| typo rate, per eligible word | 3% |
| abbreviation rate, per occurrence of a listed word | 50% |
| minimum word length for a typo | 3 |
| prefix letters | ו ה ב |

## 2. Abbreviations

| Word | Short form |
|---|---|
| חדרים | חד' |
| ש"ח | שח |

## 3. Protected words

| Word | Source |
|---|---|
| ועד | test listings |
| כלולה | our decision |
"""


def broken(old: str, new: str) -> str:
    assert old in SAMPLE, "the test must change something that is in the sample"
    return SAMPLE.replace(old, new)


# --- the sample ---


def test_the_sample_is_read_into_noise_params():
    assert load_noise_params(SAMPLE) == NoiseParams(
        typo_rate=Fraction(3, 100),
        abbreviation_rate=Fraction(1, 2),
        min_word_length=3,
        abbreviations={"חדרים": "חד'", 'ש"ח': "שח"},
        protected=frozenset({"ועד", "כלולה"}),
        prefixes=frozenset("והב"),
    )


def test_protected_words_are_read_with_their_source():
    assert read_protected_words(SAMPLE) == {"ועד": "test listings", "כלולה": "our decision"}


# --- section 1: rates ---


@pytest.mark.parametrize("raw", ["3", "about 3%", "130%"])
def test_a_rate_that_cannot_be_read_is_rejected_with_its_row(raw):
    with pytest.raises(ValueError, match="typo rate"):
        load_noise_params(broken("| 3% |", f"| {raw} |"))


@pytest.mark.parametrize("raw", ["0", "2.5", "three"])
def test_a_minimum_length_that_is_not_a_positive_whole_number_is_rejected(raw):
    with pytest.raises(ValueError, match="minimum word length"):
        load_noise_params(broken("| 3 |", f"| {raw} |"))


@pytest.mark.parametrize("raw", ["ו ה ה", "וה ב", "ו a ב", ""])
def test_prefix_letters_that_are_not_distinct_single_hebrew_letters_are_rejected(raw):
    with pytest.raises(ValueError, match="prefix letters"):
        load_noise_params(broken("| ו ה ב |", f"| {raw} |"))


def test_a_missing_row_is_rejected_with_its_name():
    with pytest.raises(ValueError, match="minimum word length"):
        load_noise_params(broken("| minimum word length for a typo | 3 |\n", ""))


def test_an_unknown_row_is_rejected_with_its_name():
    with pytest.raises(ValueError, match="typo rate, per letter"):
        load_noise_params(broken("| prefix letters |", "| typo rate, per letter | 1% |\n| prefix letters |"))


# --- section 2: abbreviations ---


def test_an_abbreviated_word_listed_twice_is_rejected():
    with pytest.raises(ValueError, match="חדרים"):
        load_noise_params(broken("| חדרים | חד' |", "| חדרים | חד' |\n| חדרים | חדר' |"))


@pytest.mark.parametrize("word", ["חד רים", "3חדרים", "rooms"])
def test_an_abbreviated_word_that_is_not_one_hebrew_word_is_rejected(word):
    with pytest.raises(ValueError, match="abbreviation"):
        load_noise_params(broken("| חדרים | חד' |", f"| {word} | חד' |"))


@pytest.mark.parametrize("short", ["", "חדרים"])
def test_a_short_form_that_is_empty_or_the_same_word_is_rejected(short):
    with pytest.raises(ValueError, match="חדרים"):
        load_noise_params(broken("| חדרים | חד' |", f"| חדרים | {short} |"))


# --- section 3: protected words ---


def test_a_protected_word_listed_twice_is_rejected():
    with pytest.raises(ValueError, match="ועד"):
        load_noise_params(broken("| ועד | test listings |", "| ועד | test listings |\n| ועד | our decision |"))


@pytest.mark.parametrize("word", ["ועד בית", "ועד!", "vaad"])
def test_a_protected_word_that_is_not_one_hebrew_word_is_rejected(word):
    with pytest.raises(ValueError, match="protected"):
        load_noise_params(broken("| ועד | test listings |", f"| {word} | test listings |"))


def test_an_unknown_source_is_rejected():
    with pytest.raises(ValueError, match="ועד"):
        load_noise_params(broken("| ועד | test listings |", "| ועד | a guess |"))


def test_a_word_that_is_both_abbreviated_and_protected_is_rejected():
    with pytest.raises(ValueError, match="חדרים"):
        load_noise_params(broken("| ועד | test listings |", "| ועד | test listings |\n| חדרים | our decision |"))


# --- structure ---


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("| Item | Value |", "| Item | Share |"),
        ("| Word | Short form |", "| Word | Abbreviation |"),
        ("| Word | Source |", "| Word | Origin |"),
    ],
)
def test_an_unexpected_table_header_is_rejected(old, new):
    with pytest.raises(ValueError, match="header"):
        load_noise_params(broken(old, new))


def test_a_missing_section_is_rejected():
    with pytest.raises(ValueError, match="section 3"):
        load_noise_params(SAMPLE.split("## 3.")[0])


# --- the real file ---


def real_params() -> NoiseParams:
    return load_noise_params(NOISE_FILE.read_text(encoding="utf-8"))


def test_the_real_file_holds_the_approved_values():
    params = real_params()
    assert params.typo_rate == Fraction(3, 100)
    assert params.abbreviation_rate == Fraction(1, 2)
    assert params.min_word_length == 3
    assert params.prefixes == frozenset("והבלמשכ")
    assert params.abbreviations == {"חדרים": "חד'", "קומה": "ק'", 'ש"ח': "שח"}


def test_the_real_file_protects_cost_negation_and_inclusion_words():
    assert {"ועד", "ארנונה", "תיווך", "לא", "ללא", "בלי", "כולל"} <= real_params().protected


def test_in_the_real_file_only_the_three_approved_words_are_our_decision():
    words = read_protected_words(NOISE_FILE.read_text(encoding="utf-8"))
    assert {word for word, source in words.items() if source == "our decision"} == {"כלולה", "הכול", "חודשים"}


def test_every_word_marked_test_listings_appears_in_the_test_listings():
    # A word counts if it appears alone or after up to two prefix letters, as the noise reads it.
    params = real_params()
    listings = json.loads(TEST_LISTINGS.read_text(encoding="utf-8"))
    tokens = {token for listing in listings for token in re.findall("[א-ת]+(?:['\"][א-ת]*)*", listing["text"])}

    def appears(word: str) -> bool:
        return any(
            token[cut:] == word and all(letter in params.prefixes for letter in token[:cut])
            for token in tokens
            for cut in range(3)
        )

    words = read_protected_words(NOISE_FILE.read_text(encoding="utf-8"))
    missing = [word for word, source in words.items() if source == "test listings" and not appears(word)]
    assert missing == []


def test_with_the_real_file_a_cost_sentence_survives_typo_rate_one():
    params = dataclasses.replace(real_params(), typo_rate=Fraction(1), abbreviation_rate=Fraction(0))
    text = "לא כולל ועד בית והארנונה, ללא עמלת תיווך. חשבונות כלולים בערך"
    assert add_noise(text, random.Random(1), params) == (text, [])
