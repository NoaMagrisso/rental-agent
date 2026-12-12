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


def test_the_numbers_of_the_most_blocking_requirement_can_be_said_without_a_question():
    # After two questions in a row the agent asks no third one (agent.py): it says the same numbers as a statement.
    alone = [row("city", 0, 50), row("max_total_monthly", 8, 120)]
    together = [row("city", 0, 50), row("max_total_monthly", 0, 120)]
    assert q.blocking_numbers(alone, pool=183) == "הדרישה שחוסמת הכי הרבה: התקציב. דירות שרק היא פוסלת: 8."
    assert q.blocking_numbers(together, pool=183) == (
        "ויתור על דרישה אחת בלבד לא מוסיף דירות. הדרישה שפוסלת לבדה הכי הרבה דירות: התקציב (120 מתוך 183)."
    )
    for rows in (alone, together):
        assert q.blocking_numbers(rows, pool=183) in q.blocking_question(rows, pool=183).text  # the same words
        assert "?" not in q.blocking_numbers(rows, pool=183)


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


def narrow(criteria: Criteria, rows: list[FunnelRow], sure: int = 40, pool: int = 183) -> str:
    return q.narrowing_question(criteria, sure=sure, shown=3, funnel=rows, pool=pool).text


def test_the_narrowing_question_names_what_the_renter_has_not_said_yet():
    rows = [row("city", removed_alone=120), row("rooms_min", removed_alone=64)]
    question = q.narrowing_question(Criteria(cities=["tel_aviv"], rooms_min=3), sure=27, shown=3, funnel=rows, pool=183)
    assert (question.kind, question.key) == (q.NARROW, "narrow")
    assert question.text == (
        "נמצאו 27 דירות שעומדות בכל הדרישות, ומוצגות 3 הראשונות. "
        "הדרישה שפוסלת לבדה הכי הרבה דירות עכשיו: העיר (120 מתוך 183 במאגר). "
        "כדי לצמצם אפשר להוסיף: שכונה, תקציב, תאריך כניסה, מאפיין שחובה שיהיה. מה חשוב לך?"
    )


def test_the_narrowing_question_names_the_requirement_that_rules_out_the_most_of_the_pool_and_a_tie_goes_to_the_first():
    criteria = Criteria(cities=["tel_aviv"], rooms_min=3)
    assert "מספר החדרים המינימלי (90 מתוך 183 במאגר)" in narrow(criteria, [row("city", 5, 50), row("rooms_min", 0, 90)])
    assert "העיר (50 מתוך 183 במאגר)" in narrow(criteria, [row("city", 0, 50), row("rooms_min", 9, 50)])


def test_the_narrowing_question_of_a_request_with_no_requirement_says_that_nothing_was_ruled_out():
    # No requirement, so the funnel has no row to take a count from. The question says so, with the size of the pool.
    assert narrow(Criteria(), [], sure=183) == (
        "נמצאו 183 דירות שעומדות בכל הדרישות, ומוצגות 3 הראשונות. "
        "עדיין לא ניתנה אף דרישה, ולכן אף דירה מתוך 183 במאגר לא נפסלה. "
        "כדי לצמצם אפשר להוסיף: שכונה, תקציב, מספר חדרים, תאריך כניסה, מאפיין שחובה שיהיה. מה חשוב לך?"
    )


def test_the_narrowing_question_offers_a_number_of_rooms_only_when_none_was_given():
    assert "מספר חדרים" in narrow(Criteria(cities=["tel_aviv"]), [row("city", removed_alone=120)])
    assert "מספר חדרים" not in narrow(Criteria(rooms_max=3), [row("rooms_max", removed_alone=120)])


def test_when_the_renter_gave_every_kind_of_requirement_the_narrowing_question_asks_to_tighten_one():
    full = Criteria(
        neighborhoods=["פלורנטין"], rooms_min=2, max_total_monthly=12000, entry_by="2027-01-10", must_have=["elevator"],
    )
    assert narrow(full, [row("neighborhood", removed_alone=150)], sure=11) == (
        "נמצאו 11 דירות שעומדות בכל הדרישות, ומוצגות 3 הראשונות. "
        "הדרישה שפוסלת לבדה הכי הרבה דירות עכשיו: השכונה (150 מתוך 183 במאגר). "
        "כדי לצמצם אפשר להדק אחת מהדרישות. מה חשוב לך?"
    )


# --- every question holds a number that code counted (Noa, 2026-12-12) ---


def test_every_relaxation_question_and_every_narrowing_question_holds_a_count_of_the_funnel():
    # The two counts are different numbers, so each question shows which field it was built from.
    criteria = Criteria(must_have=["elevator"])
    alone_adds = [row("must_have:elevator", added_without_it=37, removed_alone=91)]
    alone_adds_nothing = [row("must_have:elevator", added_without_it=0, removed_alone=91)]

    assert "דירות שרק הדרישה הזאת פוסלת: 37." in q.must_or_nice_question(criteria, ["elevator"], alone_adds, asked=[]).text
    assert "דירות שרק היא פוסלת: 37." in q.blocking_question(alone_adds, pool=183).text
    assert "(91 מתוך 183)" in q.blocking_question(alone_adds_nothing, pool=183).text
    assert "(91 מתוך 183 במאגר)" in narrow(criteria, alone_adds)


def test_the_count_of_every_question_is_a_slot_of_its_template_that_code_fills():
    # The model never writes a question, so a number in one can only come from the funnel.
    for template in (q.BUDGET_TEXT, q.MUST_OR_NICE_TEXT, q.BLOCKING_TEXT, q.BLOCKING_TOGETHER_TEXT, q.NARROW_CUT):
        assert "{count}" in template
    assert "{cut}" in q.NARROW_TEXT and "{pool}" in q.NARROW_NO_REQUIREMENT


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
