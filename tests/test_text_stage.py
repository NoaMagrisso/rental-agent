"""Unit tests for the text stage, part 2a (text_stage.py): the writer's facts and instruction,
the fact check of a written text, and the feedback for a retry.

No model calls, no network. The records come from the real generator (seed 2126, 200 listings,
with a fake point); the texts are fixed sentences written for the tests.
"""

import json
import re
from fractions import Fraction
from pathlib import Path

import pytest

from generator import build_corpus, load_sources
from streets import normalize_name
from text_plan import load_plan_params
from text_stage import (
    COST_NAMES,
    FACT_LABELS,
    FEATURE_NAMES,
    GENERAL_RULES,
    INTRO,
    WRITER_PROMPT_VERSION,
    allowed_numbers,
    check_text,
    conflict_collisions,
    cost_line,
    feedback,
    numbers_in,
    writer_facts,
    writer_instruction,
)

DATA = Path(__file__).parent.parent / "data"
# The labels of each fact in the instruction. The floor comes with the number of floors.
LABELS = {
    "city": ["עיר"], "rooms": ["חדרים"], "neighborhood": ["שכונה"], "street": ["רחוב"],
    "floor": ["קומה", "קומות בבניין"], "area": ["שטח"], "features": ["מאפיינים"], "furnished": ["ריהוט"],
}
SILENT = ("field_only", "not_mentioned")
TOLD = ("text_only", "both_match", "both_conflict")


def fake_point(city, neighborhood, street, rng):
    return 32.08, 34.78


@pytest.fixture(scope="module")
def params():
    return load_plan_params((DATA / "text_plan.md").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def records():
    return [record for _, record in build_corpus(2126, 200, load_sources(), fake_point)]


def find(records, cost, state, **where):
    """The first record whose cost is in the given state (and matches the plan attributes given)."""
    for record in records:
        plan = getattr(record.text_plan.costs, cost)
        if plan.state == state and all(getattr(plan, key) == value for key, value in where.items()):
            return record
    raise LookupError(f"no {cost} in state {state} with {where} in the test corpus")


def following_text(record, params):
    """A text built in code that does what the instruction asks. A test tool only, not a listing."""
    parts = [f"{label}: {value}." for label, value in writer_facts(record).items()]
    for cost, plan in record.text_plan.costs:
        keyword = params.keywords[cost][0]
        if plan.state in ("vague", "negation"):
            parts.append(f"{plan.wording}.")
        elif plan.state in TOLD:
            if plan.text_amount is not None:
                parts.append(f'{keyword} {plan.text_amount} ש"ח לחודש.')
            elif plan.text_months_of_rent is not None:
                parts.append(f"{keyword} בגובה חודש שכירות.")
            else:
                parts.append(f"{keyword} כלולה במחיר.")
    return " ".join(parts)


def values(found):
    return [value for _, value in found]


# --- the facts the writer gets ---


def test_the_fact_labels_are_the_ones_of_the_instruction():
    assert FACT_LABELS == LABELS


def test_the_facts_are_the_ones_the_style_chose(records):
    for record in records:
        chosen = record.text_plan.style.facts
        expected = [label for fact in chosen for label in LABELS[fact]]
        has_features = any(value == "yes" for _, value in record.truth.features)
        if "features" in chosen and not has_features:
            expected.remove("מאפיינים")  # nothing to list
        assert list(writer_facts(record)) == expected, record.listing_id


def test_a_ground_floor_is_written_as_a_ground_floor(records):
    record = next(r for r in records if r.truth.details.floor == 0 and "floor" in r.text_plan.style.facts)
    assert writer_facts(record)["קומה"] == "קומת קרקע"


def test_the_facts_hold_no_rent_no_date_and_no_parking(records):
    for record in records:
        facts = writer_facts(record)
        text = " ".join(facts.values())
        assert Fraction(record.truth.field_costs.rent_monthly) not in values(numbers_in(text)), record.listing_id
        assert str(record.truth.entry.entry_date.year) not in text, record.listing_id
        assert "חני" not in text, record.listing_id


def test_the_facts_list_exactly_the_features_that_are_yes(records):
    for record in records:
        if "features" not in record.text_plan.style.facts:
            continue
        yes = [FEATURE_NAMES[name] for name, value in record.truth.features if value == "yes"]
        listed = writer_facts(record).get("מאפיינים")
        assert (listed.split(", ") if listed else []) == yes, record.listing_id


# --- the instruction ---


def test_the_instruction_is_deterministic_and_holds_every_fact_and_cost_line(records, params):
    record = records[0]
    instruction = writer_instruction(record, params)
    assert instruction == writer_instruction(record, params)
    for value in writer_facts(record).values():
        assert value in instruction
    for cost, plan in record.text_plan.costs:
        assert cost_line(cost, plan, params) in instruction
    for rule in GENERAL_RULES:
        assert rule in instruction
    style = record.text_plan.style
    assert params.lengths[style.length][1] in instruction
    assert params.tones[style.tone][1] in instruction


def test_a_fact_that_was_not_chosen_is_not_in_the_instruction(records, params):
    record = next(r for r in records if "area" not in r.text_plan.style.facts)
    assert "שטח" not in writer_instruction(record, params)


@pytest.mark.parametrize("state", SILENT)
def test_a_silent_cost_line_names_the_forbidden_words_and_no_number(records, params, state):
    plan = find(records, "vaad", state).text_plan.costs.vaad
    line = cost_line("vaad", plan, params)
    for keyword in plan.forbidden_keywords:
        assert keyword in line
    assert not re.search(r"\d", line)


@pytest.mark.parametrize("state", ["text_only", "both_match"])
def test_a_told_cost_line_holds_the_true_amount(records, params, state):
    plan = find(records, "vaad", state).text_plan.costs.vaad
    assert str(plan.text_amount) in cost_line("vaad", plan, params)


def test_a_conflict_line_holds_only_the_other_amount(records, params):
    plan = find(records, "vaad", "both_conflict").text_plan.costs.vaad
    field_amount, text_amount = plan.expected.conflict_amounts
    numbers = values(numbers_in(cost_line("vaad", plan, params)))
    assert Fraction(text_amount) in numbers and Fraction(field_amount) not in numbers


def test_an_included_cost_line_says_included_with_no_number(records, params):
    plan = find(records, "parking", "text_only", text_status="included").text_plan.costs.parking
    line = cost_line("parking", plan, params)
    assert "כלולה" in line and not re.search(r"\d", line)  # parking (חניה) is feminine


@pytest.mark.parametrize("state", ["vague", "negation"])
def test_a_wording_line_holds_the_wording_and_no_number(records, params, state):
    plan = find(records, "vaad", state).text_plan.costs.vaad
    line = cost_line("vaad", plan, params)
    assert plan.wording in line and not re.search(r"\d", line)


def test_the_rent_is_never_in_the_instruction(records, params):
    for record in records:
        found = values(numbers_in(writer_instruction(record, params)))
        assert Fraction(record.truth.field_costs.rent_monthly) not in found, record.listing_id


def test_no_fixed_sentence_of_the_template_is_copied_from_the_test_listings():
    # Exact copy only, after normalization, like the check of data/text_plan.md.
    listings = json.loads((DATA / "hebrew_test_listings.json").read_text(encoding="utf-8"))
    texts = [normalize_name(listing["text"]) for listing in listings]
    fixed = [INTRO, *GENERAL_RULES]
    assert len(GENERAL_RULES) == 5  # the check is not run on an empty list
    for sentence in fixed:
        assert not any(normalize_name(sentence) in text for text in texts), sentence


def test_the_tone_rule_is_one_of_the_general_rules():
    assert any("הטון" in rule for rule in GENERAL_RULES)


def test_the_prompt_version_is_2():
    # 1: the first trial (corpus/seed-2126-text-v1-trial). 2: style, fixed grammar.
    assert WRITER_PROMPT_VERSION == 2


# --- reading numbers ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('ועד בית 1,200 ש"ח', [("1,200", Fraction(1200))]),
        ("3.5 חדרים בקומה 2.", [("3.5", Fraction(7, 2)), ("2", Fraction(2))]),
        ("כניסה 1.3.2027", [("1.3.2027", None)]),
        ("12,34", [("12,34", Fraction(1234, 100))]),
        ("בלי מספרים", []),
    ],
)
def test_numbers_are_read_with_a_thousands_comma_and_a_decimal_point(text, expected):
    assert numbers_in(text) == expected


# --- the check ---


def test_a_text_that_follows_the_instruction_passes_for_every_listing(records, params):
    # The instruction and the check cannot contradict each other.
    for record in records:
        text = following_text(record, params)
        assert check_text(text, record, params) == [], (record.listing_id, text)


def test_a_told_amount_that_is_missing_fails(records, params):
    record = find(records, "vaad", "text_only")
    amount = record.text_plan.costs.vaad.text_amount
    good = following_text(record, params)
    failures = check_text(good.replace(f"{amount} ", ""), record, params)
    assert any(str(amount) in failure and COST_NAMES["vaad"] in failure for failure in failures), failures


def test_a_told_amount_with_a_thousands_comma_passes(records, params):
    record = find(records, "vaad", "text_only")
    amount = record.text_plan.costs.vaad.text_amount
    assert check_text(following_text(record, params).replace(str(amount), f"{amount:,}"), record, params) == []


def test_a_told_cost_without_its_keyword_fails(records, params):
    record = find(records, "vaad", "text_only")
    text = following_text(record, params).replace(params.keywords["vaad"][0], "תשלום")
    failures = check_text(text, record, params)
    assert any(COST_NAMES["vaad"] in failure for failure in failures), failures


def test_a_conflict_with_the_field_amount_instead_fails(records, params):
    record = find(records, "vaad", "both_conflict")
    field_amount, text_amount = record.text_plan.costs.vaad.expected.conflict_amounts
    text = following_text(record, params).replace(str(text_amount), str(field_amount))
    failures = check_text(text, record, params)
    assert any(str(field_amount) in failure for failure in failures), failures


@pytest.mark.parametrize(("added", "fails"), [("בוועד הבית יש סדר.", True), ("הוועדה אישרה את הבנייה.", False)])
def test_a_silent_cost_fails_only_on_a_whole_word_keyword(records, params, added, fails):
    record = find(records, "vaad", "field_only")
    failures = check_text(f"{following_text(record, params)} {added}", record, params)
    assert bool(failures) == fails, failures
    if fails:
        assert any(COST_NAMES["vaad"] in failure for failure in failures)


def test_a_wording_changed_by_one_word_fails(records, params):
    record = find(records, "vaad", "vague")
    wording = record.text_plan.costs.vaad.wording
    first, rest = wording.split(" ", 1)
    text = following_text(record, params).replace(wording, f"{first} נוסף {rest}")
    failures = check_text(text, record, params)
    assert any(wording in failure for failure in failures), failures


def test_a_number_not_in_the_facts_fails(records, params):
    record = records[0]
    foreign = next(n for n in range(2, 100) if Fraction(n) not in allowed_numbers(record))
    failures = check_text(f"{following_text(record, params)} {foreign} כיווני אוויר.", record, params)
    assert any(str(foreign) in failure for failure in failures), failures


def test_the_rent_in_the_text_fails_and_is_named(records, params):
    record = records[0]
    rent = record.truth.field_costs.rent_monthly
    failures = check_text(f'{following_text(record, params)} {rent} ש"ח לחודש.', record, params)
    assert any(str(rent) in failure and "שכר הדירה" in failure for failure in failures), failures


def test_a_conflict_amount_that_equals_another_fact_is_reported_and_not_checked(records, params):
    record = find(records, "vaad", "both_conflict").model_copy(deep=True)
    field_amount, _ = record.text_plan.costs.vaad.expected.conflict_amounts
    record.truth.details.area_sqm = field_amount
    if "area" not in record.text_plan.style.facts:
        record.text_plan.style.facts.append("area")
    assert conflict_collisions(record) == ["vaad"]
    assert Fraction(field_amount) in allowed_numbers(record)
    assert check_text(following_text(record, params), record, params) == []


def test_a_listing_without_a_conflict_reports_no_collision(records):
    assert all(conflict_collisions(r) == [] for r in records if not any(
        p.state == "both_conflict" for _, p in r.text_plan.costs
    ))


# --- the feedback ---


def test_the_feedback_holds_the_text_and_every_failure(records, params):
    record = find(records, "vaad", "text_only")
    text = following_text(record, params).replace(params.keywords["vaad"][0], "תשלום")
    failures = check_text(text, record, params)
    message = feedback(text, failures)
    assert text in message
    for failure in failures:
        assert failure in message


def test_the_feedback_adds_no_fact_of_its_own(records, params):
    # Without the text and the failures, what is left is fixed wording: no number, no street.
    record = find(records, "vaad", "text_only")
    text = following_text(record, params).replace(params.keywords["vaad"][0], "תשלום")
    failures = check_text(text, record, params)
    rest = feedback(text, failures).replace(text, "")
    for failure in failures:
        rest = rest.replace(failure, "")
    assert not re.search(r"\d", rest)
    streets = {r.truth.location.street for r in records}
    assert not [street for street in streets if street in rest]


def test_a_number_of_a_fact_that_was_not_chosen_fails(records, params):
    # Only the chosen facts are allowed numbers: an area the writer was not given is a foreign number.
    record = next(
        r for r in records
        if "area" not in r.text_plan.style.facts
        and Fraction(r.truth.details.area_sqm) not in allowed_numbers(r)
    )
    area = record.truth.details.area_sqm
    failures = check_text(f'{following_text(record, params)} {area} מ"ר.', record, params)
    assert any(str(area) in failure for failure in failures), failures
