"""Unit tests for reading data/text_plan.md (step 1, sub-step 1a: costs in seven states).

No model calls, no network. Most tests read a small made-up file; the last group reads the real
data/text_plan.md and checks it against data/hebrew_test_listings.json.
"""

import json
from fractions import Fraction
from pathlib import Path

import pytest

from streets import normalize_name
from text_noise import MAX_PREFIX_LETTERS as NOISE_MAX_PREFIX_LETTERS
from text_noise import load_noise_params
from text_plan import (
    ALWAYS_FACTS,
    AMOUNT_STATUSES,
    COSTS,
    LENGTHS,
    OPTIONAL_FACTS,
    PLANTED,
    TONES,
    MAX_PREFIX_LETTERS,
    PREFIX_LETTERS,
    STATES,
    TRUE_STATUSES,
    load_plan_params,
    mentions,
)

DATA = Path(__file__).parent.parent / "data"

VALID = """# Text plan

## 1. State rates

| State | Rate |
|---|---|
| field_only | 52% |
| text_only | 15% |
| both_match | 9% |
| both_conflict | 6% |
| not_mentioned | 6% |
| vague | 6% |
| negation | 6% |

## 2. Allowed states

| Cost | True status | States |
|---|---|---|
| vaad | extra | field_only, text_only, both_match, both_conflict, not_mentioned, vague, negation |
| arnona | extra | field_only, text_only, both_match, both_conflict, not_mentioned, vague, negation |
| parking | extra | field_only, text_only, both_match, both_conflict, not_mentioned, vague, negation |
| parking | included | field_only, text_only, both_match, not_mentioned, vague, negation |
| parking | none | field_only, not_mentioned, negation |
| broker_fee | extra | field_only, text_only, both_match, not_mentioned, vague, negation |
| broker_fee | none | field_only, not_mentioned, negation |

## 3. Vague wordings

| Cost | Wording |
|---|---|
| vaad | ועד בית צנוע |
| arnona | ארנונה סבירה לאזור |
| parking | יש אפשרות לחניה |
| broker_fee | דמי תיווך כמקובל |

## 4. Negation or condition wordings

| Cost | True status | Wording | Meaning |
|---|---|---|---|
| vaad | extra | ועד הבית משולם בנפרד | extra |
| arnona | extra | ארנונה משולמת בנפרד | extra |
| parking | extra | חניה בעלות נוספת | extra |
| parking | included | החניה ללא תוספת תשלום | included |
| parking | none | אין חניה צמודה | none |
| broker_fee | extra | דמי תיווך על השוכר | extra |
| broker_fee | none | אין דמי תיווך | none |

## 5. Keywords

| Cost | Keyword |
|---|---|
| vaad | ועד בית |
| vaad | ועד הבית |
| arnona | ארנונה |
| parking | חניה |
| broker_fee | דמי תיווך |

## 6. Conflicting amount

| Item | Value |
|---|---|
| conflict up, share | 50% |
| conflict up, factor | 1.2–1.5 |
| conflict down, factor | 0.5–0.8 |
| conflict minimum gap, ILS | 50 |
| conflict minimum amount, ILS | 10 |

## 7. Length

| Length | Rate | Instruction | Minimum facts |
|---|---|---|---|
| very_short | 25% | קצר מאוד | 2 |
| medium | 50% | בינוני | 2 |
| long | 25% | ארוך | 4 |

## 8. Facts mentioned

| Fact | Rate |
|---|---|
| neighborhood | 60% |
| street | 50% |
| floor | 50% |
| area | 60% |
| features | 50% |
| furnished | 30% |

## 9. Tone

| Tone | Rate | Instruction |
|---|---|---|
| matter_of_fact | 30% | ענייני |
| warm | 20% | חם |
| enthusiastic | 20% | נלהב |
| terse | 15% | לקוני |
| broker | 15% | כמו משרד |

## 10. Planted features

| Planted | Word | Yes | Only when | In text |
|---|---|---|---|---|
| bright | מוארת | 40% | any | 50% |
| quiet | שקטה | 30% | any | 50% |
| renovated | משופצת | 100% | renovated | 50% |
"""


def replace(old: str, new: str) -> str:
    assert old in VALID, old
    return VALID.replace(old, new, 1)


# --- the constants ---


def test_the_seven_states_and_the_four_costs():
    assert STATES == (
        "field_only", "text_only", "both_match", "both_conflict", "not_mentioned", "vague", "negation",
    )
    assert COSTS == ("vaad", "arnona", "parking", "broker_fee")


def test_the_true_statuses_are_the_ones_the_generator_produces():
    # generator.py: vaad and arnona are always extra with an amount; parking is none, included or
    # extra with an amount; broker_fee is none or extra (one month of rent, no amount).
    assert TRUE_STATUSES == {
        ("vaad", "extra"), ("arnona", "extra"),
        ("parking", "extra"), ("parking", "included"), ("parking", "none"),
        ("broker_fee", "extra"), ("broker_fee", "none"),
    }
    assert AMOUNT_STATUSES == {("vaad", "extra"), ("arnona", "extra"), ("parking", "extra")}


# --- reading a valid file ---


def test_a_valid_file_is_read():
    params = load_plan_params(VALID)
    assert params.state_rates["field_only"] == Fraction(52, 100)
    assert params.allowed[("parking", "none")] == ("field_only", "not_mentioned", "negation")
    assert params.vague["vaad"] == ("ועד בית צנוע",)
    assert params.negation[("parking", "none")] == (("אין חניה צמודה", "none"),)
    assert params.keywords["vaad"] == ("ועד בית", "ועד הבית")
    assert params.conflict.up_share == Fraction(1, 2)
    assert params.conflict.up_factor == (Fraction(12, 10), Fraction(15, 10))
    assert params.conflict.down_factor == (Fraction(5, 10), Fraction(8, 10))
    assert (params.conflict.min_gap, params.conflict.min_amount) == (50, 10)
    assert params.lengths["medium"] == (Fraction(1, 2), "בינוני")
    assert params.min_facts == {"very_short": 2, "medium": 2, "long": 4}
    assert params.fact_rates["street"] == Fraction(1, 2)
    assert params.tones["broker"] == (Fraction(15, 100), "כמו משרד")
    assert params.planted["bright"].word == "מוארת"
    assert params.planted["bright"].yes_rate == Fraction(40, 100)
    assert params.planted["bright"].only_when is None
    assert params.planted["renovated"].only_when == "renovated"
    assert params.planted["quiet"].in_text_rate == Fraction(1, 2)


# --- sections 7 to 9: style (length, facts mentioned, tone) ---


def test_the_style_names():
    assert LENGTHS == ("very_short", "medium", "long")
    assert TONES == ("matter_of_fact", "warm", "enthusiastic", "terse", "broker")
    assert ALWAYS_FACTS == ("city", "rooms")
    assert OPTIONAL_FACTS == ("neighborhood", "street", "floor", "area", "features", "furnished")


@pytest.mark.parametrize(
    ("old", "new", "match"),
    [
        ("| medium | 50% | בינוני |", "| medium | 40% | בינוני |", "100"),
        ("| warm | 20% | חם |", "| warm | 25% | חם |", "100"),
        ("| long | 25% | ארוך |", "| huge | 25% | ארוך |", "huge"),
        ("| terse | 15% | לקוני |", "| poetic | 15% | לקוני |", "poetic"),
        ("| broker | 15% | כמו משרד |\n", "", "broker"),
        ("| furnished | 30% |\n", "", "furnished"),
        ("| furnished | 30% |", "| furnished | 30% |\n| city | 100% |", "city"),
        ("| area | 60% |", "| area | 160% |", "area"),
        ("| medium | 50% | בינוני |", "| medium | 50% | שלושה עד 5 משפטים |", "digit"),
        ("| warm | 20% | חם |", "| warm | 20% | |", "empty"),
        ("| long | 25% | ארוך | 4 |", "| long | 25% | ארוך | 1 |", "minimum facts"),  # city and rooms are 2
        ("| long | 25% | ארוך | 4 |", "| long | 25% | ארוך | 9 |", "minimum facts"),  # only 8 facts exist
        ("| long | 25% | ארוך | 4 |", "| long | 25% | ארוך | many |", "minimum facts"),
    ],
)
def test_an_invalid_style_row_is_rejected(old, new, match):
    with pytest.raises(ValueError, match=match):
        load_plan_params(replace(old, new))


# --- section 10: planted features ---


def test_the_planted_names():
    assert PLANTED == ("bright", "quiet", "renovated")


@pytest.mark.parametrize(
    ("old", "new", "match"),
    [
        ("| quiet | שקטה | 30% | any | 50% |\n", "", "quiet"),
        ("| quiet | שקטה |", "| loud | שקטה |", "loud"),
        ("| quiet | שקטה | 30% | any | 50% |", "| quiet | שקטה | 30% | any | 50% |\n| quiet | שקטה | 30% | any | 50% |", "twice"),
        ("| quiet | שקטה | 30% |", "| quiet | שקטה | 130% |", "quiet"),
        ("| quiet | שקטה | 30% | any | 50% |", "| quiet | שקטה | 30% | any | half |", "quiet"),
        ("| quiet | שקטה | 30% | any |", "| quiet | שקטה | 30% | sometimes |", "sometimes"),  # not a condition
        ("| quiet | שקטה |", "| quiet | רחוב שקט |", "one word"),
        ("| quiet | שקטה |", "| quiet | |", "one word"),
        ("| quiet | שקטה |", "| quiet | מוארת |", "twice"),
    ],
)
def test_an_invalid_planted_row_is_rejected(old, new, match):
    with pytest.raises(ValueError, match=match):
        load_plan_params(replace(old, new))


# --- section 1: rates ---


def test_rates_that_do_not_sum_to_100_are_rejected():
    with pytest.raises(ValueError, match="100"):
        load_plan_params(replace("| field_only | 52% |", "| field_only | 51% |"))


def test_an_unknown_state_is_rejected():
    with pytest.raises(ValueError, match="clean"):
        load_plan_params(replace("| field_only | 52% |", "| clean | 52% |"))


def test_a_missing_state_is_rejected():
    with pytest.raises(ValueError, match="negation"):
        load_plan_params(replace("| negation | 6% |\n", ""))


# --- section 2: allowed states ---


def test_a_true_status_without_a_row_is_rejected():
    with pytest.raises(ValueError, match="parking.*none"):
        load_plan_params(replace("| parking | none | field_only, not_mentioned, negation |\n", ""))


def test_a_conflict_is_allowed_only_where_the_true_status_has_an_amount():
    text = replace(
        "| broker_fee | extra | field_only, text_only,",
        "| broker_fee | extra | both_conflict, field_only, text_only,",
    )
    with pytest.raises(ValueError, match="both_conflict.*broker_fee"):
        load_plan_params(text)


def test_an_unknown_state_in_the_allowed_list_is_rejected():
    with pytest.raises(ValueError, match="maybe"):
        load_plan_params(replace("| parking | none | field_only, not_mentioned, negation |",
                                 "| parking | none | field_only, maybe, negation |"))


# --- sections 3 and 4: wordings ---


def test_vague_allowed_without_a_vague_wording_for_that_cost_is_rejected():
    with pytest.raises(ValueError, match="vague.*arnona"):
        load_plan_params(replace("| arnona | ארנונה סבירה לאזור |\n", ""))


def test_negation_allowed_without_a_wording_for_that_true_status_is_rejected():
    with pytest.raises(ValueError, match="negation.*parking.*included"):
        load_plan_params(replace("| parking | included | החניה ללא תוספת תשלום | included |\n", ""))


def test_a_negation_wording_whose_meaning_is_not_the_true_status_is_rejected():
    # The plan never lies outside the conflict state: a wording must say what is true.
    with pytest.raises(ValueError, match="אין חניה צמודה"):
        load_plan_params(replace("| parking | none | אין חניה צמודה | none |",
                                 "| parking | none | אין חניה צמודה | included |"))


def test_a_wording_with_a_digit_is_rejected():
    with pytest.raises(ValueError, match="digit"):
        load_plan_params(replace("| vaad | ועד בית צנוע |", "| vaad | ועד בית 100 |"))


def test_a_wording_listed_twice_is_rejected():
    with pytest.raises(ValueError, match="twice"):
        load_plan_params(replace("| vaad | ועד בית צנוע |", "| vaad | ועד בית צנוע |\n| vaad | ועד בית צנוע |"))


def test_an_unknown_cost_in_a_wording_table_is_rejected():
    with pytest.raises(ValueError, match="rent"):
        load_plan_params(replace("| vaad | ועד בית צנוע |", "| vaad | ועד בית צנוע |\n| rent | שכירות גמישה |"))


# --- section 5: keywords ---


def test_a_cost_without_a_keyword_is_rejected():
    with pytest.raises(ValueError, match="keyword.*arnona"):
        load_plan_params(replace("| arnona | ארנונה |\n", ""))


# --- section 6: the conflicting amount ---


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("| conflict up, factor | 1.2–1.5 |", "| conflict up, factor | 0.9–1.5 |"),  # "up" must be above 1
        ("| conflict down, factor | 0.5–0.8 |", "| conflict down, factor | 0.5–1.1 |"),  # "down" must be below 1
        ("| conflict up, factor | 1.2–1.5 |", "| conflict up, factor | 1.5–1.2 |"),  # low above high
        ("| conflict minimum gap, ILS | 50 |", "| conflict minimum gap, ILS | 0 |"),
        ("| conflict up, share | 50% |", "| conflict up, share | 150% |"),
    ],
)
def test_an_invalid_conflict_rule_is_rejected(old, new):
    with pytest.raises(ValueError, match="conflict"):
        load_plan_params(replace(old, new))


# --- the real file ---


@pytest.fixture(scope="module")
def real_text() -> str:
    return (DATA / "text_plan.md").read_text(encoding="utf-8")


def test_the_real_file_is_read(real_text):
    params = load_plan_params(real_text)
    assert sum(params.state_rates.values()) == 1


def test_the_real_rates_are_the_approved_ones(real_text):
    # Approved 2026-12-08, our decision, no source.
    assert load_plan_params(real_text).state_rates == {
        "field_only": Fraction(52, 100), "text_only": Fraction(15, 100), "both_match": Fraction(9, 100),
        "both_conflict": Fraction(6, 100), "not_mentioned": Fraction(6, 100), "vague": Fraction(6, 100),
        "negation": Fraction(6, 100),
    }


def test_the_real_file_says_its_values_are_our_decision_with_no_source(real_text):
    assert "Our own decisions" in real_text and "no source" in real_text


def test_the_vaad_keywords_are_the_approved_forms(real_text):
    # "ועד" alone is also "ו" + "עד" (until), as in "מהסלון ועד הגג": not a keyword.
    assert load_plan_params(real_text).keywords["vaad"] == ("ועד בית", "ועד הבית", "הוועד", "וועד")


@pytest.mark.parametrize("sentence", ["הוועד", "בוועד הבית", "וועד בית גבוה", "ועד הבית משולם בנפרד", "תשלום לוועד"])
def test_a_vaad_keyword_is_found_as_a_whole_word(real_text, sentence):
    keywords = load_plan_params(real_text).keywords["vaad"]
    assert any(mentions(sentence, keyword) for keyword in keywords), sentence


@pytest.mark.parametrize(
    "sentence",
    ["אושר בוועדה המקומית", "ועדת תכנון", "תמ\"א שאושרה בוועדה", "מהסלון ועד הגג", "פנויה מעכשיו ועד הקיץ"],
)
def test_the_vaad_keywords_are_not_ambiguous(real_text, sentence):
    # A planning committee (ועדה, ועדת) or "and until" (ו + עד) is not a vaad.
    keywords = load_plan_params(real_text).keywords["vaad"]
    found = [keyword for keyword in keywords if mentions(sentence, keyword)]
    assert not found, (sentence, found)


@pytest.mark.parametrize(
    ("sentence", "keyword", "found"),
    [
        ("החניה צמודה", "חניה", True),  # one prefix letter
        ("ולחניה יש כניסה", "חניה", True),  # two prefix letters
        ("ושלבחניה", "חניה", False),  # three letters before it: not a prefix
        ("חניון ציבורי", "חניה", False),  # another word
        ("ארנונה: לפי העירייה", "ארנונה", True),  # punctuation after the word
        ("דמי תיווך על השוכר", "דמי תיווך", True),
        ("משרד תיווך", "דמי תיווך", False),
    ],
)
def test_a_keyword_is_matched_as_a_whole_word_after_up_to_two_prefix_letters(sentence, keyword, found):
    assert mentions(sentence, keyword) is found


def test_the_prefix_letters_are_the_ones_of_the_noise_file():
    noise = load_noise_params((DATA / "text_noise.md").read_text(encoding="utf-8"))
    assert PREFIX_LETTERS == noise.prefixes
    assert MAX_PREFIX_LETTERS == NOISE_MAX_PREFIX_LETTERS


def test_no_wording_is_copied_from_the_test_listings(real_text):
    # Exact copy only, after normalization; a close paraphrase is not caught.
    params = load_plan_params(real_text)
    listings = json.loads((DATA / "hebrew_test_listings.json").read_text(encoding="utf-8"))
    texts = [normalize_name(listing["text"]) for listing in listings]
    wordings = [w for words in params.vague.values() for w in words]
    wordings += [w for pairs in params.negation.values() for w, _ in pairs]
    assert len(wordings) == 24  # 10 vague and 14 negation wordings: the check is not run on an empty list
    for wording in wordings:
        copied = [listing["id"] for listing, text in zip(listings, texts) if normalize_name(wording) in text]
        assert not copied, (wording, copied)


def test_no_style_instruction_is_copied_from_the_test_listings(real_text):
    # Exact copy only, after normalization, like the wordings above.
    params = load_plan_params(real_text)
    listings = json.loads((DATA / "hebrew_test_listings.json").read_text(encoding="utf-8"))
    texts = [normalize_name(listing["text"]) for listing in listings]
    instructions = [text for _, text in params.lengths.values()] + [text for _, text in params.tones.values()]
    assert len(instructions) == 8  # 3 lengths and 5 tones: the check is not run on an empty list
    for instruction in instructions:
        copied = [listing["id"] for listing, text in zip(listings, texts) if normalize_name(instruction) in text]
        assert not copied, (instruction, copied)


def test_the_real_style_rates_are_the_proposed_ones(real_text):
    # Proposed 2026-12-08 for the text stage, our decision, no source.
    params = load_plan_params(real_text)
    assert {name: rate for name, (rate, _) in params.lengths.items()} == {
        "very_short": Fraction(25, 100), "medium": Fraction(50, 100), "long": Fraction(25, 100),
    }
    assert params.fact_rates == {
        "neighborhood": Fraction(60, 100), "street": Fraction(50, 100), "floor": Fraction(50, 100),
        "area": Fraction(60, 100), "features": Fraction(50, 100), "furnished": Fraction(30, 100),
    }
    assert {name: rate for name, (rate, _) in params.tones.items()} == {
        "matter_of_fact": Fraction(30, 100), "warm": Fraction(20, 100), "enthusiastic": Fraction(20, 100),
        "terse": Fraction(15, 100), "broker": Fraction(15, 100),
    }



def test_a_long_text_needs_at_least_four_facts_and_the_others_need_none_beyond_city_and_rooms(real_text):
    assert load_plan_params(real_text).min_facts == {"very_short": 2, "medium": 2, "long": 4}


def test_the_real_planted_rates_are_the_proposed_ones(real_text):
    # Proposed 2026-12-08, our decision, no source. "משופצת" only where the condition field says renovated.
    planted = load_plan_params(real_text).planted
    assert {name: (p.word, p.yes_rate, p.only_when, p.in_text_rate) for name, p in planted.items()} == {
        "bright": ("מוארת", Fraction(40, 100), None, Fraction(50, 100)),
        "quiet": ("שקטה", Fraction(30, 100), None, Fraction(50, 100)),
        "renovated": ("משופצת", Fraction(100, 100), "renovated", Fraction(50, 100)),
    }


# The one exception to "no wording copied from the test listings" (CLAUDE.md), decided by the author
# on 2026-12-08: these three single words, and no other, may appear in the test listings.
PLANTED_EXCEPTION = {"מוארת", "שקטה", "משופצת"}


def test_the_planted_words_are_exactly_the_three_excepted_words(real_text):
    words = {p.word for p in load_plan_params(real_text).planted.values()}
    assert words == PLANTED_EXCEPTION


def test_the_exception_is_needed_for_each_of_the_three_words_and_for_nothing_else(real_text):
    # Each excepted word is in the test listings (so the exception is not wider than needed), and
    # every other wording of the file is still checked by the tests above.
    listings = json.loads((DATA / "hebrew_test_listings.json").read_text(encoding="utf-8"))
    for word in PLANTED_EXCEPTION:
        assert any(mentions(listing["text"], word) for listing in listings), word


def test_the_enthusiastic_tone_allows_general_praise(real_text):
    assert "מדהימה" in load_plan_params(real_text).tones["enthusiastic"][1]


def test_the_warm_tone_asks_for_one_personal_touch_and_no_price_claim(real_text):
    # Rule g1 (docs/data-generation-rules.md): the warm texts of corpus v1 were only first person
    # (gen-0081, gen-0097, gen-0108, gen-0137).
    _, instruction = load_plan_params(real_text).tones["warm"]
    for part in ("בגוף ראשון", "נגיעה אישית", "טענות על המחיר", "עובדה שאפשר לבדוק"):
        assert part in instruction, part
