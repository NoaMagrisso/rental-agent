"""Unit tests for the questions the agent asks the renter (questions.py). No model, no network.

Every question is built in code. The funnel rows are made up here, so each test says exactly which
numbers the question was decided from.
"""

import pytest

import questions as q
from schemas import Criteria
from search import FunnelRow


def row(requirement: str, added_without_it: int = 0, removed_alone: int = 0) -> FunnelRow:
    return FunnelRow(requirement, remaining=0, remaining_unknown=0, added_without_it=added_without_it, removed_alone=removed_alone)


BUDGET = Criteria(max_total_monthly=8000)


# --- the budget question (Noa, 2026-12-12, decision 10) ---


def test_a_budget_with_no_word_on_what_it_covers_is_asked_about_when_the_answer_changes_the_results():
    question = q.budget_question(BUDGET, [row("max_total_monthly", added_without_it=4)], asked=[])
    assert (question.kind, question.key) == (q.BUDGET_INCLUDES, "budget_includes")
    assert question.text == (
        'התקציב של 8,000 ש"ח כולל ועד בית, ארנונה, את שניהם, או שכר דירה בלבד? '
        "התשובה משנה את התוצאות. דירות שרק התקציב פוסל: 4."
    )


def test_the_budget_question_is_not_asked_when_no_listing_is_ruled_out_by_the_budget_alone():
    assert q.budget_question(BUDGET, [row("max_total_monthly", added_without_it=0, removed_alone=9)], asked=[]) is None


def test_the_budget_question_is_not_asked_when_the_renter_said_what_the_budget_covers():
    said = Criteria(max_total_monthly=8000, budget_includes="rent_only")
    assert q.budget_question(said, [row("max_total_monthly", added_without_it=4)], asked=[]) is None


def test_the_budget_question_is_not_asked_when_there_is_no_budget():
    assert q.budget_question(Criteria(rooms_min=3), [row("rooms_min", added_without_it=4)], asked=[]) is None


def test_the_budget_question_is_asked_once_in_a_conversation():
    rows = [row("max_total_monthly", added_without_it=4)]
    assert q.budget_question(BUDGET, rows, asked=["budget_includes"]) is None
    assert q.budget_question(BUDGET, rows, asked=["must_or_nice:elevator"]) is not None  # another question does not count


# --- required or preferred, for a feature that can be given up ---


def test_a_plainly_named_feature_that_can_be_given_up_is_asked_about_when_it_changes_the_results():
    criteria = Criteria(must_have=["elevator"])
    question = q.must_or_nice_question(criteria, ["elevator"], [row("must_have:elevator", added_without_it=7)], asked=[])
    assert (question.kind, question.key) == (q.MUST_OR_NICE, "must_or_nice:elevator")
    assert question.text == "מעלית: חובה או עדיף? דירות שרק הדרישה הזאת פוסלת: 7."


def test_a_feature_the_renter_called_required_is_not_asked_about():
    criteria = Criteria(must_have=["elevator"])
    assert q.must_or_nice_question(criteria, [], [row("must_have:elevator", added_without_it=7)], asked=[]) is None


def test_a_feature_that_changes_no_result_is_not_asked_about():
    criteria = Criteria(must_have=["elevator"])
    assert q.must_or_nice_question(criteria, ["elevator"], [row("must_have:elevator", removed_alone=30)], asked=[]) is None


@pytest.mark.parametrize("term", ["pets_allowed", "roommates_allowed", "long_term", "mamad"])
def test_only_a_feature_of_the_closed_list_is_asked_about(term):
    # Noa, 2026-12-12: parking, balcony, elevator, storage, air conditioning. No pets, roommates or long term.
    criteria = Criteria(must_have=[term])
    assert q.must_or_nice_question(criteria, [term], [row(f"must_have:{term}", added_without_it=7)], asked=[]) is None


def test_a_feature_is_asked_about_once_and_the_next_one_gets_its_turn():
    criteria = Criteria(must_have=["elevator", "parking"])
    rows = [row("must_have:elevator", added_without_it=7), row("must_have:parking", added_without_it=2)]
    first = q.must_or_nice_question(criteria, ["elevator", "parking"], rows, asked=[])
    second = q.must_or_nice_question(criteria, ["elevator", "parking"], rows, asked=[first.key])
    assert (first.key, second.key) == ("must_or_nice:elevator", "must_or_nice:parking")
    assert q.must_or_nice_question(criteria, ["elevator", "parking"], rows, asked=[first.key, second.key]) is None


def test_a_feature_reported_as_plainly_named_that_is_not_required_is_ignored():
    # The model may list a feature it did not put in must_have. Code reads only requirements.
    assert q.must_or_nice_question(Criteria(nice_to_have=["elevator"]), ["elevator"], [], asked=[]) is None


# --- nothing found: the requirement that blocks the most (FR-8) ---


def test_with_nothing_found_the_renter_is_asked_about_the_requirement_that_alone_rules_out_the_most():
    rows = [row("city", 0, 50), row("rooms_min", 3, 90), row("max_total_monthly", 8, 120)]
    question = q.blocking_question(rows, pool=183)
    assert (question.kind, question.key) == (q.BLOCKING_REQUIREMENT, "blocking_requirement:max_total_monthly")
    assert question.text == (
        "לא נמצאו דירות שעומדות בכל הדרישות. הדרישה שחוסמת הכי הרבה: התקציב. "
        "דירות שרק היא פוסלת: 8. אפשר לשנות אותה, או דרישה אחרת?"
    )


def test_when_dropping_one_requirement_adds_nothing_the_question_says_so_and_names_the_one_that_rules_out_the_most():
    rows = [row("city", 0, 50), row("must_have:pets_allowed", 0, 101), row("max_total_monthly", 0, 120)]
    question = q.blocking_question(rows, pool=183)
    assert question.key == "blocking_requirement:max_total_monthly"
    assert question.text == (
        "לא נמצאו דירות שעומדות בכל הדרישות, וויתור על דרישה אחת בלבד לא מוסיף דירות. "
        "הדרישה שפוסלת לבדה הכי הרבה דירות: התקציב (120 מתוך 183). איזו דרישה אפשר לשנות?"
    )


def test_what_only_one_requirement_rules_out_counts_before_how_much_of_the_pool_it_rules_out():
    # The city rules out most of the pool, but dropping it alone adds less than dropping the budget.
    # (Found by a mutation check: in the tests above the same row led on both counts.)
    rows = [row("city", 2, 150), row("max_total_monthly", 5, 20)]
    assert q.blocking_question(rows, pool=183).key == "blocking_requirement:max_total_monthly"


def test_a_tie_between_two_blocking_requirements_goes_to_the_one_that_rules_out_more_of_the_pool_then_to_the_first():
    assert q.blocking_question([row("city", 2, 10), row("rooms_min", 2, 40)], pool=50).key == "blocking_requirement:rooms_min"
    assert q.blocking_question([row("city", 2, 10), row("rooms_min", 2, 10)], pool=50).key == "blocking_requirement:city"


def test_every_kind_of_hard_requirement_has_a_hebrew_name_in_the_blocking_question():
    from search import requirements

    everything = Criteria(
        cities=["tel_aviv"], neighborhoods=["פלורנטין"], rooms_min=3, rooms_max=4, max_total_monthly=8000,
        min_area_sqm=60, entry_by="2027-01-10", must_have=["elevator", "pets_allowed"],
    )
    for name, _ in requirements(everything):
        assert q.requirement_name(name)  # raises for a requirement with no words
    assert q.requirement_name("must_have:pets_allowed") == "חיות מחמד מותרות"
    with pytest.raises(ValueError, match="no words"):
        q.requirement_name("something_new")


# --- too many: a question that narrows, next to the first listings ---


def test_the_narrowing_question_names_what_the_renter_has_not_said_yet():
    question = q.narrowing_question(Criteria(cities=["tel_aviv"], rooms_min=3), sure=27, shown=3)
    assert (question.kind, question.key) == (q.NARROW, "narrow")
    assert question.text == (
        "נמצאו 27 דירות שעומדות בכל הדרישות, ומוצגות 3 הראשונות. "
        "כדי לצמצם אפשר להוסיף: שכונה, תקציב, תאריך כניסה, מאפיין שחובה שיהיה. מה חשוב לך?"
    )


def test_the_narrowing_question_offers_a_number_of_rooms_only_when_none_was_given():
    assert "מספר חדרים" in q.narrowing_question(Criteria(cities=["tel_aviv"]), sure=40, shown=3).text
    assert "מספר חדרים" not in q.narrowing_question(Criteria(rooms_max=3), sure=40, shown=3).text


def test_when_the_renter_gave_every_kind_of_requirement_the_narrowing_question_asks_to_tighten_one():
    full = Criteria(
        neighborhoods=["פלורנטין"], rooms_min=2, max_total_monthly=12000, entry_by="2027-01-10", must_have=["elevator"],
    )
    assert q.narrowing_question(full, sure=11, shown=3).text == (
        "נמצאו 11 דירות שעומדות בכל הדרישות, ומוצגות 3 הראשונות. "
        "כדי לצמצם אפשר להדק אחת מהדרישות. מה חשוב לך?"
    )


def test_the_questions_load_neither_a_model_nor_the_agent():
    import subprocess
    import sys
    from pathlib import Path

    heavy = "{'llm_client', 'google.genai', 'agent', 'langgraph', 'explain', 'understand'}"
    check = f"import sys, questions; print(sorted({heavy} & set(sys.modules)))"
    out = subprocess.run(
        [sys.executable, "-c", check], cwd=Path(__file__).parent.parent, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"
