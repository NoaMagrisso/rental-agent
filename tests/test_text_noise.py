"""Unit tests for add_noise in text_noise.py. No model calls, no files, no network.

Every test builds its own NoiseParams with small made-up lists, so a test does not depend on
data/text_noise.md (that file and its reader come in step 1.2d-2). The sentences are made up
for these tests; none is taken from the test listings.
"""

import math
import random
from fractions import Fraction

import pytest

from text_noise import NoiseChange, NoiseParams, add_noise

FINAL_LETTERS = set("ךםןףץ")
HEBREW_LETTERS = set("אבגדהוזחטיכלמנסעפצקרשתךםןףץ")

# Eleven words: ten of at least 3 letters and one short word ("עם"), with punctuation.
PLAIN = "דירה מוארת ושקטה עם מרפסת גדולה ומטבח משופץ, קרובה לפארק ולתחבורה."
PLAIN_ELIGIBLE = 10


def params(**overrides) -> NoiseParams:
    values = dict(
        typo_rate=Fraction(0),
        abbreviation_rate=Fraction(0),
        min_word_length=3,
        abbreviations={"חדרים": "חד'", "קומה": "ק'", 'ש"ח': "שח"},
        protected=frozenset({"ועד", "ארנונה", "תיווך", "כולל"}),
        prefixes=frozenset("והבלמשכ"),
    )
    values.update(overrides)
    return NoiseParams(**values)


def noise(text: str, seed: int = 1, **overrides):
    return add_noise(text, random.Random(seed), params(**overrides))


def restore(noisy: str, changes: list[NoiseChange]) -> str:
    """Undo the changes, last one first, so earlier positions stay valid."""
    for change in reversed(changes):
        end = change.position + len(change.result)
        noisy = noisy[: change.position] + change.original + noisy[end:]
    return noisy


def typos_over_many_seeds(text: str, seeds: int = 300) -> list[NoiseChange]:
    changes = []
    for seed in range(seeds):
        changes.extend(noise(text, seed=seed, typo_rate=Fraction(1))[1])
    return changes


# --- reproducibility and no-op ---


def test_the_same_seed_gives_the_same_text_and_changes():
    assert noise(PLAIN, seed=7, typo_rate=Fraction(1, 2)) == noise(PLAIN, seed=7, typo_rate=Fraction(1, 2))


def test_different_seeds_give_different_noise():
    results = {noise(PLAIN, seed=seed, typo_rate=Fraction(1, 2))[0] for seed in range(10)}
    assert len(results) > 1


def test_zero_rates_change_nothing():
    assert noise(PLAIN, typo_rate=Fraction(0), abbreviation_rate=Fraction(0)) == (PLAIN, [])


def test_a_text_without_hebrew_words_is_unchanged():
    text = "9.5K, 7,000 / 300!"
    assert noise(text, typo_rate=Fraction(1), abbreviation_rate=Fraction(1)) == (text, [])


# --- the change list describes the text exactly ---


def test_each_change_is_found_at_its_position_in_the_noisy_text():
    noisy, changes = noise(PLAIN, typo_rate=Fraction(1))
    assert changes
    for change in changes:
        assert noisy[change.position : change.position + len(change.result)] == change.result


def test_undoing_the_changes_gives_back_the_original_text():
    # Proves the list is complete: nothing changed in the text that is not in the list.
    text = PLAIN + "\n3 חדרים, קומה 2, 8,200 ש\"ח.  ועד בית!!"
    for seed in range(200):
        noisy, changes = noise(text, seed=seed, typo_rate=Fraction(1, 2), abbreviation_rate=Fraction(1, 2))
        assert restore(noisy, changes) == text


def test_changes_are_listed_in_text_order_one_per_word_at_most():
    noisy, changes = noise(PLAIN, typo_rate=Fraction(1))
    positions = [change.position for change in changes]
    assert positions == sorted(set(positions))


def test_a_change_survives_json():
    _, changes = noise(PLAIN, typo_rate=Fraction(1))
    for change in changes:
        assert NoiseChange.model_validate_json(change.model_dump_json()) == change


# --- typos ---


def test_at_typo_rate_one_every_eligible_word_gets_exactly_one_typo():
    _, changes = noise(PLAIN, typo_rate=Fraction(1))
    assert len(changes) == PLAIN_ELIGIBLE
    assert {change.kind for change in changes} <= {"substitute", "delete", "double"}


def test_all_three_typo_kinds_occur():
    kinds = {change.kind for change in typos_over_many_seeds(PLAIN, seeds=20)}
    assert kinds == {"substitute", "delete", "double"}


def test_a_typo_never_touches_the_last_letter():
    for change in typos_over_many_seeds(PLAIN):
        assert change.result[-1] == change.original[-1]


def test_a_substitution_replaces_one_letter_with_a_different_non_final_letter():
    for change in typos_over_many_seeds(PLAIN):
        if change.kind != "substitute":
            continue
        assert len(change.result) == len(change.original)
        diffs = [i for i, (a, b) in enumerate(zip(change.original, change.result)) if a != b]
        assert len(diffs) == 1
        new_letter = change.result[diffs[0]]
        assert new_letter in HEBREW_LETTERS and new_letter not in FINAL_LETTERS


def test_a_deletion_removes_one_letter():
    for change in typos_over_many_seeds(PLAIN):
        if change.kind != "delete":
            continue
        removals = {change.original[:i] + change.original[i + 1 :] for i in range(len(change.original) - 1)}
        assert change.result in removals


def test_a_doubling_repeats_one_letter():
    for change in typos_over_many_seeds(PLAIN):
        if change.kind != "double":
            continue
        doublings = {change.original[: i + 1] + change.original[i:] for i in range(len(change.original) - 1)}
        assert change.result in doublings


def test_a_word_shorter_than_the_minimum_is_never_touched():
    for change in typos_over_many_seeds(PLAIN):
        assert change.original != "עם"


def test_a_word_with_a_geresh_or_gershayim_gets_no_typo():
    text = "דירה בר\"ג ברח' הרצל"
    for change in typos_over_many_seeds(text):
        assert change.original in {"דירה", "הרצל"}


def test_a_word_that_touches_a_digit_is_never_touched():
    text = "מחיר 7000שקל קומה2"
    _, changes = noise(text, typo_rate=Fraction(1), abbreviation_rate=Fraction(1))
    assert [change.original for change in changes] == ["מחיר"]


def test_the_typo_rate_is_kept_over_many_words():
    # Tolerance fixed before the run: four standard errors of a share over n words.
    rate = Fraction(1, 10)
    text = " ".join([PLAIN] * 250)
    _, changes = noise(text, seed=2126, typo_rate=rate)
    n = PLAIN_ELIGIBLE * 250
    tolerance = 4 * math.sqrt(rate * (1 - rate) / n)
    assert abs(len(changes) / n - rate) <= tolerance


# --- protected words ---


def test_a_protected_word_is_never_touched():
    text = "ועד ארנונה תיווך כולל"
    assert noise(text, typo_rate=Fraction(1)) == (text, [])


@pytest.mark.parametrize("word", ["וועד", "הארנונה", "בתיווך", "לתיווך", "שכולל", "והארנונה", "שבתיווך"])
def test_a_protected_word_with_up_to_two_prefix_letters_is_never_touched(word):
    assert noise(word, typo_rate=Fraction(1)) == (word, [])


def test_three_prefix_letters_do_not_protect():
    _, changes = noise("ושבתיווך", typo_rate=Fraction(1))
    assert [change.original for change in changes] == ["ושבתיווך"]


def test_a_prefix_letter_does_not_protect_an_ordinary_word():
    _, changes = noise("ומטבח", typo_rate=Fraction(1))
    assert [change.original for change in changes] == ["ומטבח"]


def test_a_word_is_protected_only_by_an_exact_match_after_the_prefix():
    # "ועדה" (committee) is not "ועד": protection is by whole word, not by substring.
    _, changes = noise("ועדה", typo_rate=Fraction(1))
    assert [change.original for change in changes] == ["ועדה"]


# --- abbreviations ---


@pytest.mark.parametrize(
    ("text", "expected", "original", "result"),
    [
        ("3 חדרים", "3 חד'", "חדרים", "חד'"),
        ("קומה 2", "ק' 2", "קומה", "ק'"),
        ('8,200 ש"ח', "8,200 שח", 'ש"ח', "שח"),
    ],
)
def test_at_abbreviation_rate_one_a_listed_word_is_abbreviated(text, expected, original, result):
    noisy, changes = noise(text, abbreviation_rate=Fraction(1))
    assert noisy == expected
    assert changes == [NoiseChange(kind="abbreviation", original=original, result=result, position=changes[0].position)]


def test_an_abbreviated_word_gets_no_typo():
    _, changes = noise("3 חדרים", typo_rate=Fraction(1), abbreviation_rate=Fraction(1))
    assert [change.kind for change in changes] == ["abbreviation"]


def test_a_listed_word_that_was_not_abbreviated_can_get_a_typo():
    _, changes = noise("3 חדרים", typo_rate=Fraction(1), abbreviation_rate=Fraction(0))
    assert [change.original for change in changes] == ["חדרים"]
    assert changes[0].kind != "abbreviation"


def test_only_the_exact_listed_word_is_abbreviated():
    text = "החדרים בקומה"
    assert noise(text, abbreviation_rate=Fraction(1)) == (text, [])


def test_the_abbreviation_rate_is_kept_over_many_words():
    rate = Fraction(1, 2)
    n = 1000
    _, changes = noise(" ".join(["חדרים"] * n), seed=2126, abbreviation_rate=rate)
    tolerance = 4 * math.sqrt(rate * (1 - rate) / n)
    assert abs(len(changes) / n - rate) <= tolerance
