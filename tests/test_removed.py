"""Unit tests for the line "a requirement was removed by the renter's answer" (removed.py, and its place in the agent).

The renter answers a question, and the model's new understanding no longer holds a requirement that the
understanding before it held. Code compares the two, and the answer says so in one line built from a template,
with no number in it. No model prompt changed. Fake models, no network.
"""

import re

import pytest

import agent as ag
import answer as aw
import questions as q
import removed as rm
import review_traces as rt
import understand as un
from test_agent import THREE_ROOMS, REQUEST, records, step_named, steps
from test_agent_e2 import (
    ANSWER_RECEIVED, ASK, EXPLAINED, NO_ELEVATOR, PLAINLY, PREFERRED, SEARCHED, UNDERSTOOD, e2_agent, relax, waiting_at,
)
from test_explain import make
from test_understand import answer, asked, stats  # noqa: F401  (stats is a fixture)

ROOMS_LINE = "בעקבות תשובתך הוסרה הדרישה למספר החדרים"
BUDGET_LINE = "בעקבות תשובתך הוסרה הדרישה לתקציב"
ENTRY_LINE = "בעקבות תשובתך הוסרה הדרישה לתאריך הכניסה"


def gone(before: dict, after: dict) -> list[str]:
    return rm.removed_requirements(asked(**before), asked(**after))


# --- the comparison of two understandings ---


def test_the_rooms_are_removed_when_the_answer_holds_no_rooms_at_all():
    assert gone({"rooms_min": 3, "rooms_max": 3}, {}) == [rm.ROOMS]
    assert gone({"rooms_min": 3}, {}) == [rm.ROOMS]  # one side was enough to be a requirement
    assert gone({"rooms_max": 4}, {}) == [rm.ROOMS]


def test_rooms_that_changed_or_loosened_are_not_removed():
    assert gone({"rooms_min": 3, "rooms_max": 3}, {"rooms_min": 2, "rooms_max": 3}) == []
    assert gone({"rooms_min": 3, "rooms_max": 3}, {"rooms_min": 4, "rooms_max": 4}) == []
    # A limit that is dropped while the other one stays is a change, not the removal of the requirement. Known limit.
    assert gone({"rooms_min": 3, "rooms_max": 3}, {"rooms_min": 3}) == []
    assert gone({"rooms_min": 3}, {"rooms_max": 5}) == []


def test_the_budget_is_removed_when_it_is_gone_and_not_when_it_changed():
    assert gone({"max_total_monthly": 9000}, {}) == [rm.BUDGET]
    assert gone({"max_total_monthly": 9000, "budget_includes": "rent_only"}, {"budget_includes": "rent_only"}) == [rm.BUDGET]
    assert gone({"max_total_monthly": 9000}, {"max_total_monthly": 12000}) == []
    # What the budget covers is not a requirement: losing it removes nothing.
    assert gone({"max_total_monthly": 9000, "budget_includes": "vaad"}, {"max_total_monthly": 9000}) == []


@pytest.mark.parametrize(
    "before",
    [
        {"entry_immediate": True},
        {"entry_month": 2},
        {"entry_month": 2, "entry_month_part": "mid"},
        {"entry_month": 2, "entry_day": 14, "entry_year": 2027},
        # Each part alone counts: the model may report any of them, and code refuses the mix later (to_criteria).
        {"entry_day": 14},
        {"entry_year": 2027},
        {"entry_month_part": "start"},
    ],
)
def test_the_entry_date_is_removed_when_every_part_of_it_is_gone(before):
    assert gone(before, {}) == [rm.ENTRY]


def test_an_entry_date_that_changed_is_not_removed():
    assert gone({"entry_month": 2}, {"entry_month": 3}) == []
    assert gone({"entry_month": 2}, {"entry_immediate": True}) == []
    assert gone({"entry_immediate": True}, {"entry_month": 2, "entry_month_part": "end"}) == []
    assert gone({"entry_month": 2, "entry_month_part": "mid"}, {"entry_month": 2}) == []  # the part went; the month stays


def test_a_must_have_feature_that_is_in_neither_list_afterwards_is_removed():
    assert gone({"must_have": ["elevator", "parking"]}, {"must_have": ["parking"]}) == ["must_have:elevator"]
    assert gone({"must_have": ["elevator"]}, {}) == ["must_have:elevator"]
    assert gone({"must_have": ["parking", "elevator"]}, {}) == ["must_have:parking", "must_have:elevator"]  # in the order they were


def test_a_feature_that_became_a_preference_is_not_removed():
    # The renter still wants it: it ranks, and the renter chose that ("preferred" is the answer to "required or preferred?").
    assert gone({"must_have": ["elevator"]}, {"nice_to_have": ["elevator"]}) == []
    assert gone({"must_have": ["elevator", "parking"]}, {"must_have": ["parking"], "nice_to_have": ["elevator"]}) == []


def test_what_was_never_a_requirement_is_never_removed():
    assert gone({}, {}) == []
    assert gone({"nice_to_have": ["elevator"]}, {}) == []  # a preference that went is no requirement that went
    assert gone({}, THREE_ROOMS) == []  # a requirement that was added
    assert gone({"cities": ["tel_aviv"], "free_text": "שקטה"}, {}) == []  # places and free words are not covered here
    assert gone({"min_area_sqm": 60}, {}) == []  # known limit: the list holds only four kinds of requirement


def test_several_requirements_removed_at_once_come_in_a_fixed_order():
    before = {"rooms_min": 3, "rooms_max": 3, "max_total_monthly": 9000, "entry_month": 2, "must_have": ["elevator", "parking"]}
    assert gone(before, {}) == [rm.ROOMS, rm.BUDGET, rm.ENTRY, "must_have:elevator", "must_have:parking"]


# --- the lines ---


def test_each_requirement_has_its_own_template_and_no_line_holds_a_number():
    assert rm.line(rm.ROOMS) == ROOMS_LINE
    assert rm.line(rm.BUDGET) == BUDGET_LINE
    assert rm.line(rm.ENTRY) == ENTRY_LINE
    assert rm.line("must_have:elevator") == "בעקבות תשובתך הוסרה הדרישה לתכונה: מעלית"
    assert rm.line("must_have:parking") == "בעקבות תשובתך הוסרה הדרישה לתכונה: חניה"
    every = [rm.line(rm.ROOMS), rm.line(rm.BUDGET), rm.line(rm.ENTRY)] + [rm.line(f"must_have:{name}") for name in un.REQUIREMENT_NAMES]
    assert len(set(every)) == len(every)
    assert not [text for text in every if re.search(r"\d", text)]


def test_a_key_with_no_template_is_an_error_and_never_a_guess():
    with pytest.raises(ValueError):
        rm.line("min_area_sqm")
    with pytest.raises(ValueError):
        rm.line("must_have:not_a_feature")


def test_the_module_imports_neither_a_model_nor_the_agent():
    source = open(rm.__file__, encoding="utf-8").read()
    for name in ("agent", "llm_client", "google", "answer", "explain"):
        assert not re.search(rf"^\s*(import|from) {name}\b", source, re.MULTILINE), name


# --- in the agent ---

SMALL = [make("small", rooms=2)]
BUDGET_ASKED = answer(**THREE_ROOMS)  # nothing found, rooms are the blocking requirement
WITHOUT_ROOMS = answer(cities=["tel_aviv"], max_total_monthly=9000)


def blocked_on_rooms(tmp_path, stats, second):
    """A conversation whose first turn found nothing and asked about the rooms; `second` is the model's next answer."""
    agent, _, _, _ = e2_agent(tmp_path, stats, SMALL, [BUDGET_ASKED, second], shown=["small"])
    first = agent.turn("s1", REQUEST)
    assert (first.outcome, first.question_kind) == ("asked", q.BLOCKING_REQUIREMENT) and first.removed == []
    return agent


def test_an_answer_that_removes_the_rooms_says_so_above_the_cards(tmp_path, stats):
    agent = blocked_on_rooms(tmp_path, stats, WITHOUT_ROOMS)

    result = agent.turn("s1", "לא משנה לי כמה חדרים")

    assert result.outcome == "answered" and result.removed == [ROOMS_LINE]
    assert [card.listing_id for card in result.cards] == ["small"]  # the search ran with what the renter now said
    assert aw.as_text(result).startswith(ROOMS_LINE + "\n\n" + result.summary)
    [_, record] = records(tmp_path)
    assert steps(record) == [ANSWER_RECEIVED] + UNDERSTOOD + [("removed_by_answer", "code")] + SEARCHED[2:] + EXPLAINED
    step = step_named(record, "removed_by_answer")
    assert step["detail"] == {"removed": [rm.ROOMS]} and step["flags"] == []
    assert record["result"]["shown_text"] == aw.as_text(result)  # the log holds the line the renter read
    assert not rt.needs_review(record)
    assert record["totals"]["model_requests"] == 2  # the line costs no request


def test_the_line_changes_neither_what_is_searched_nor_what_is_saved(tmp_path, stats):
    agent = blocked_on_rooms(tmp_path, stats, WITHOUT_ROOMS)
    result = agent.turn("s1", "לא משנה לי כמה חדרים")

    assert result.understood["criteria"]["rooms_min"] is None and result.understood["criteria"]["rooms_max"] is None
    saved = agent.graph.get_state({"configurable": {"thread_id": "s1"}}).values
    assert saved["understanding"] == WITHOUT_ROOMS.model_dump()  # saved as the model reported it, nothing added
    assert saved["messages"] == [REQUEST, "לא משנה לי כמה חדרים"]
    assert "removed" not in saved and "removed" not in str(saved["understanding"])


def test_the_line_is_for_one_answer_and_the_next_message_does_not_repeat_it(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, SMALL, [BUDGET_ASKED, WITHOUT_ROOMS, WITHOUT_ROOMS], shown=["small"])
    agent.turn("s1", REQUEST)
    assert agent.turn("s1", "לא משנה").removed == [ROOMS_LINE]
    third = agent.turn("s1", "עוד הודעה")
    assert third.removed == [] and ROOMS_LINE not in aw.as_text(third)


def test_a_message_that_is_not_an_answer_to_a_question_says_nothing_even_when_the_model_drops_a_requirement(tmp_path, stats):
    # The renter was not asked anything. The line is only for the answer to a question (Noa, 2026-12-12).
    agent, _, _, _ = e2_agent(tmp_path, stats, [make("three")], [answer(**THREE_ROOMS), WITHOUT_ROOMS], shown=["three"])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "בעצם לא משנה לי כמה חדרים")
    assert result.removed == [] and "הוסרה" not in aw.as_text(result)
    assert "removed_by_answer" not in [step["name"] for step in records(tmp_path)[1]["steps"]]


def test_the_first_message_says_nothing_because_nothing_was_set_before(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, [make("three")], [answer()], shown=["three"])
    assert agent.turn("s1", "דירה").removed == []


def test_an_answer_that_removes_nothing_says_nothing(tmp_path, stats):
    # The budget question, answered: what the budget covers was added, no requirement was removed.
    listings = [make("in", rent=8000, vaad={"status": "extra", "amount": 300}), make("over", rent=8900, vaad={"status": "extra", "amount": 300})]
    agent, _, _, _ = e2_agent(
        tmp_path, stats, listings, [answer(**THREE_ROOMS), answer(**THREE_ROOMS, budget_includes="rent_only")], shown=["in", "over"]
    )
    first = agent.turn("s1", REQUEST)
    assert first.question_kind == q.BUDGET_INCLUDES
    result = agent.turn("s1", "רק שכר דירה")
    assert result.outcome == "answered" and result.removed == [] and "הוסרה" not in aw.as_text(result)
    assert "removed_by_answer" not in [step["name"] for step in records(tmp_path)[1]["steps"]]


def test_a_feature_the_renter_made_a_preference_is_not_reported_as_removed(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, NO_ELEVATOR, [PLAINLY, PREFERRED], shown=["s1", "s2"])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "עדיף")
    assert result.outcome == "answered" and result.removed == []


def test_a_feature_dropped_in_the_answer_is_said_with_its_name(tmp_path, stats):
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, _, _, _ = e2_agent(tmp_path, stats, NO_ELEVATOR, [required, answer(**THREE_ROOMS)], shown=["s1", "s2"], decisions=[ASK])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "אפשר לוותר על המעלית")
    assert result.removed == ["בעקבות תשובתך הוסרה הדרישה לתכונה: מעלית"]
    assert aw.as_text(result).startswith(result.removed[0] + "\n\n")


def test_a_relaxation_done_by_the_agent_is_not_a_removal(tmp_path, stats):
    # The agent relaxed the elevator for this answer. That is marked on the card, and the line is not shown.
    understanding = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, _, _, _ = e2_agent(tmp_path, stats, NO_ELEVATOR, [understanding], shown=["s1", "s2"], decisions=[relax("elevator")])
    result = agent.turn("s1", REQUEST)
    assert result.relaxed == ["elevator"] and result.removed == []
    assert "הוסרה" not in aw.as_text(result)


def test_a_relaxation_in_the_turn_of_an_answer_is_not_a_removal_either(tmp_path, stats):
    # The renter answers "required" (nothing removed), the model then relaxes the feature for this answer.
    plainly = answer(**THREE_ROOMS, must_have=["elevator"], strength_not_said=["elevator"])
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, _, _, _ = e2_agent(
        tmp_path, stats, NO_ELEVATOR, [plainly, required], shown=["s1", "s2"], decisions=[relax("elevator")]
    )
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "חובה")
    assert result.relaxed == ["elevator"] and result.removed == []


def test_an_answer_that_removes_a_requirement_and_is_followed_by_a_question_says_the_line_before_the_question(tmp_path, stats):
    # Rooms removed by the answer, and the next question is still due: the line comes first, then the question.
    listings = [make("small", rooms=2, rent=8000)]
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    after = answer(cities=["tel_aviv"], max_total_monthly=9000, must_have=["elevator"])
    agent, _, _, _ = e2_agent(tmp_path, stats, listings, [required, after], decisions=[ASK])  # the first turn asks with no model
    first = agent.turn("s1", REQUEST)
    assert first.outcome == "asked"
    result = agent.turn("s1", "לא משנה לי כמה חדרים")
    assert result.outcome == "asked" and result.removed == [ROOMS_LINE]
    text = aw.as_text(result)
    assert text.startswith(ROOMS_LINE + "\n\n") and text.endswith(result.question + "\n")
    assert waiting_at(agent, "s1") == ("ask_user",)
    assert rt.needs_review(records(tmp_path)[1])  # nothing was found: that is flagged as before, not because of the line


def test_an_answer_that_was_not_understood_says_nothing_and_the_question_keeps_waiting(tmp_path, stats):
    agent = blocked_on_rooms(tmp_path, stats, RuntimeError("provider returned 503"))
    result = agent.turn("s1", "לא משנה לי כמה חדרים")
    assert (result.outcome, result.removed) == ("not_understood", [])


def test_the_answer_has_a_field_for_the_lines_and_an_old_answer_has_none():
    assert aw.Answer("answered").removed == []
