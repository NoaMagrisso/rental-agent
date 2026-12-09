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
from text_plan import load_plan_params, mentions
from text_stage import (
    COST_NAMES,
    FACT_LABELS,
    FEATURE_NAMES,
    AGENCY_VOICE_EXAMPLES,
    BROKER_VOICE_RULE,
    FORBIDDEN_EXAMPLES,
    GRAMMAR_PATTERNS,
    GENERAL_RULES,
    INTRO,
    PLANTED_LABEL,
    PRICE_CLAIM_WORDS,
    VOICE_EXAMPLES,
    WRITER_PROMPT_VERSION,
    allowed_numbers,
    check_text,
    conflict_collisions,
    cost_line,
    feedback,
    numbers_in,
    planted_rule,
    writer_facts,
    writer_instruction,
)

DATA = Path(__file__).parent.parent / "data"
# The labels of each fact in the instruction. The floor comes with the number of floors.
LABELS = {
    "city": ["עיר"], "rooms": ["חדרים"], "neighborhood": ["שכונה"], "street": ["רחוב"],
    "floor": ["קומה"], "area": ["שטח"], "features": ["מאפיינים"], "furnished": ["ריהוט"],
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
        location = record.truth.location
        if {"neighborhood", "street"} <= set(chosen) and location.neighborhood == location.street:
            expected.remove("שכונה")  # one name, given once (tested below)
        facts = [label for label in writer_facts(record) if label != PLANTED_LABEL]  # tested below
        assert facts == expected, record.listing_id


def test_a_ground_floor_is_written_as_a_ground_floor(records):
    record = next(r for r in records if r.truth.details.floor == 0 and "floor" in r.text_plan.style.facts)
    assert writer_facts(record)["קומה"] == f"קומת קרקע מתוך {record.truth.details.total_floors} קומות בבניין"


def test_the_floor_is_one_line_with_the_floors_of_the_building(records):
    # Two separate lines ("קומה: 7", "קומות בבניין: 7") gave "קומה 7 מתוך 7 בניינים" (run 2i).
    chosen = [r for r in records if r.truth.details.floor > 0 and "floor" in r.text_plan.style.facts]
    assert chosen
    for record in chosen:
        d = record.truth.details
        assert writer_facts(record)["קומה"] == f"{d.floor} מתוך {d.total_floors} קומות בבניין", record.listing_id


def test_one_room_is_written_in_words(records, params):
    # "דירת 1 חדרים" (run 2i): one room is given as "חדר אחד", other counts as a number.
    one = [r for r in records if r.truth.details.rooms == 1]
    assert one
    for record in one:
        assert writer_facts(record)["חדרים"] == "חדר אחד"
        assert "1 חדרים" not in writer_instruction(record, params)
    other = next(r for r in records if r.truth.details.rooms == 3.5)
    assert writer_facts(other)["חדרים"] == "3.5"


def test_a_neighborhood_named_like_its_street_is_given_once_as_the_street(records):
    # "בשכונת ארלוזורוב. הכתובת היא רחוב ארלוזורוב" (gen-0188, run 2i): two facts, one name.
    same = [
        r for r in records
        if r.truth.location.neighborhood == r.truth.location.street
        and {"neighborhood", "street"} <= set(r.text_plan.style.facts)
    ]
    assert same
    for record in same:
        facts = writer_facts(record)
        assert "שכונה" not in facts, record.listing_id
        assert facts["רחוב"] == record.truth.location.street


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
    fixed = [INTRO, *GENERAL_RULES, BROKER_VOICE_RULE]
    assert len(GENERAL_RULES) == 6  # the check is not run on an empty list
    for sentence in fixed:
        assert not any(normalize_name(sentence) in text for text in texts), sentence


def test_a_rule_forbids_a_checkable_description_and_names_every_example():
    [rule] = [rule for rule in GENERAL_RULES if "תיאור שאפשר לבדוק" in rule]
    assert len(FORBIDDEN_EXAMPLES) == 5
    for example in FORBIDDEN_EXAMPLES:
        assert example in rule


def test_a_rule_forbids_repeating_a_fact():
    assert any("פעמיים" in rule for rule in GENERAL_RULES)


def test_no_forbidden_example_appears_in_the_test_listings():
    # CLAUDE.md: no example from the test listings in a prompt. Word by word, as a whole word.
    # Words of two letters (עם) are function words, not examples: they are skipped.
    listings = json.loads((DATA / "hebrew_test_listings.json").read_text(encoding="utf-8"))
    for example in FORBIDDEN_EXAMPLES:
        for word in [word for word in example.split() if len(word) > 2]:
            found = [listing["id"] for listing in listings if mentions(listing["text"], word)]
            assert not found, (word, found)


def test_a_rule_forbids_price_claims_and_names_every_word():
    [rule] = [rule for rule in GENERAL_RULES if "טענות על המחיר" in rule]
    assert len(PRICE_CLAIM_WORDS) == 5
    for word in PRICE_CLAIM_WORDS:
        assert word in rule


@pytest.mark.parametrize("words", [PRICE_CLAIM_WORDS, VOICE_EXAMPLES, AGENCY_VOICE_EXAMPLES])
def test_no_word_of_the_new_rules_appears_in_the_test_listings(words):
    # CLAUDE.md: no example from the test listings in a prompt. Whole phrase, after prefix letters.
    listings = json.loads((DATA / "hebrew_test_listings.json").read_text(encoding="utf-8"))
    assert words
    for word in words:
        found = [listing["id"] for listing in listings if mentions(listing["text"], word)]
        assert not found, (word, found)


def test_a_broker_office_listing_gets_the_voice_rule_and_a_private_one_does_not(records, params):
    # "אני משכיר את הדירה שלי" next to a broker fee (gen-0081, run 2i). A private owner never
    # charges a broker fee (generator_assumptions.md, section 11), so the rule follows the advertiser.
    broker = [r for r in records if r.truth.publication.advertiser_type == "broker_office"]
    private = [r for r in records if r.truth.publication.advertiser_type == "private"]
    assert broker and private
    for record in broker:
        assert BROKER_VOICE_RULE in writer_instruction(record, params), record.listing_id
    for record in private:
        assert BROKER_VOICE_RULE not in writer_instruction(record, params), record.listing_id
    for example in VOICE_EXAMPLES:
        assert example in BROKER_VOICE_RULE


def test_the_voice_rule_asks_for_the_agency_voice_with_no_new_fact_and_no_price_claim():
    # Decision 1 (2026-12-10): warm stays for a broker office, written in the agency's voice.
    assert "בשם משרד התיווך" in BROKER_VOICE_RULE
    assert len(AGENCY_VOICE_EXAMPLES) == 3
    for example in AGENCY_VOICE_EXAMPLES:
        assert f'"{example}"' in BROKER_VOICE_RULE
    assert "עובדות" in BROKER_VOICE_RULE
    assert "טענות על המחיר" in BROKER_VOICE_RULE


def test_the_prompt_version_is_6():
    # 1: the first trial. 2: style, fixed grammar. 3: no checkable description, no repeated fact,
    # general praise allowed in the enthusiastic tone. 4: planted features, required or forbidden.
    # 5: one room in words ("חדר אחד"), the floor in one line with the floors of the building.
    # 6: after the review of corpus v1: no price claims, no owner voice for a broker office, the warm
    # tone with one personal touch, a neighborhood named like its street given once.
    assert WRITER_PROMPT_VERSION == 6


# --- planted features ---


def in_text_words(record):
    return [feature.word for _, feature in record.text_plan.planted if feature.in_text]


def forbidden_words(record):
    return [feature.word for _, feature in record.text_plan.planted if not feature.in_text]


def test_the_description_fact_holds_exactly_the_planted_words_in_the_text(records):
    assert any(in_text_words(r) for r in records) and any(not in_text_words(r) for r in records)
    for record in records:
        words = in_text_words(record)
        facts = writer_facts(record)
        if words:
            assert facts[PLANTED_LABEL] == ", ".join(words), record.listing_id
            assert list(facts)[-1] == PLANTED_LABEL  # after the facts of the style
        else:
            assert PLANTED_LABEL not in facts, record.listing_id


def test_the_instruction_forbids_every_planted_word_not_in_the_text_and_no_other(records, params):
    for record in records:
        line = planted_rule(record)
        if not forbidden_words(record):
            assert line is None, record.listing_id
            continue
        assert line in writer_instruction(record, params)
        for word in forbidden_words(record):
            assert f'"{word}"' in line, record.listing_id
        for word in in_text_words(record):
            assert word not in line, record.listing_id


def test_a_required_planted_word_that_is_missing_fails(records, params):
    record = next(r for r in records if in_text_words(r))
    word = in_text_words(record)[0]
    text = following_text(record, params).replace(word, "")
    assert any(word in failure for failure in check_text(text, record, params))


@pytest.mark.parametrize("form", ["{w}", "וה{w}", "ה{w}", "ו{w}!"])
def test_a_forbidden_planted_word_fails_as_a_whole_word_after_prefix_letters(records, params, form):
    record = next(r for r in records if forbidden_words(r))
    word = forbidden_words(record)[0]
    added = form.format(w=word)
    failures = check_text(following_text(record, params) + f" הדירה {added}", record, params)
    assert any(word in failure for failure in failures), failures


def test_another_form_of_a_forbidden_word_is_not_caught(records, params):
    # A limit, said out loud: the check reads the exact word. "שקט" (masculine) is not "שקטה".
    record = next(r for r in records if "שקטה" in forbidden_words(r))
    assert check_text(following_text(record, params) + " רחוב שקט.", record, params) == []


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


# --- defects found in the review of corpus v1 (docs/data-generation-rules.md) ---


def test_one_room_written_as_a_number_fails(records, params):
    # Rule a1: "דירת 1 חדרים" (gen-0187). One room is given in words; the check enforces it.
    record = next(r for r in records if r.truth.details.rooms == 1)
    failures = check_text(f"{following_text(record, params)} דירת 1 חדרים.", record, params)
    assert any("חדר אחד" in failure for failure in failures), failures


@pytest.mark.parametrize("text", ["1.5 חדרים", "11 חדרים", "חדר אחד"])
def test_other_room_counts_are_not_the_one_room_pattern(text):
    assert not any(pattern.search(text) for pattern, _ in GRAMMAR_PATTERNS)


def test_buildings_instead_of_floors_fails(records, params):
    # Rule a2: "קומה 7 מתוך 7 בניינים" (gen-0097).
    record = next(r for r in records if r.truth.details.floor > 0 and "floor" in r.text_plan.style.facts)
    d = record.truth.details
    failures = check_text(
        f"{following_text(record, params)} קומה {d.floor} מתוך {d.total_floors} בניינים.", record, params
    )
    assert any("בניינים" in failure for failure in failures), failures


@pytest.mark.parametrize("claim", ["מציאה אמיתית!", "ממש במציאה.", "דירה זולה.", "מחיר משתלם."])
def test_a_price_claim_fails(records, params, claim):
    # Rule d1: "מציאה" (gen-0026), a claim about the price that the listing cannot back.
    record = records[0]
    failures = check_text(f"{following_text(record, params)} {claim}", record, params)
    assert any("המחיר" in failure for failure in failures), failures


def test_the_filler_sentence_fails_and_an_invitation_passes(records, params):
    # Rule d2: "פרטים נוספים יינתנו לפי הצורך" (gen-0188) says nothing. An invitation to ask is realistic.
    record = records[0]
    text = following_text(record, params)
    failures = check_text(f"{text} פרטים נוספים יינתנו לפי הצורך.", record, params)
    assert any("פרטים נוספים יינתנו" in failure for failure in failures), failures
    assert check_text(f"{text} לפרטים נוספים פנו אליי.", record, params) == []


def test_a_given_place_name_written_twice_fails(records, params):
    # Rule d3: "בשכונת ארלוזורוב. הכתובת היא רחוב ארלוזורוב" (gen-0188).
    record = next(r for r in records if "neighborhood" in r.text_plan.style.facts)
    name = record.truth.location.neighborhood
    text = following_text(record, params)
    assert check_text(text, record, params) == []
    failures = check_text(f"{text} הדירה בשכונת {name}.", record, params)
    assert any(name in failure for failure in failures), failures
