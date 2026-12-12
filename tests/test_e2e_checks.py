"""Unit tests for the checks of the end-to-end set (e2e_checks.py). No model, no network.

The turns are built by hand here, as the agent returns them: an Answer and the line of the run log. So each
check is shown to catch a wrong turn and to let a right one pass.
"""

from datetime import date

import pytest

import agent as ag
import answer as aw
import e2e_checks as ec
import explain as ex
import tool_client as tc
import visit_event as ve
from schemas import Criteria
from test_explain import make

VAGUE_VAAD = {"vaad": {"status": "extra", "wording": "ועד בית צנוע"}}  # a total that is a lower bound
LABEL = "visits/visit_a_2026-12-20_1800.ics"


def step(name: str, kind: str = "code", flags=(), **detail) -> dict:
    return {"name": name, "kind": kind, "flags": list(flags), "detail": detail, "error": None}


def record_of(answer: aw.Answer, steps=(), requests=0, action=None, outcome=None) -> dict:
    steps = list(steps)
    return {
        "outcome": outcome or answer.outcome,
        "steps": steps,
        "result": {
            "shown": [card.listing_id for card in answer.cards],
            "explanation_shown": any(card.from_text for card in answer.cards),
            "action": action,
            "shown_text": aw.as_text(answer),
        },
        "totals": {"model_requests": requests, "steps": len(steps), "flags": sum(len(s["flags"]) for s in steps)},
    }


def turn_of(cards=(), criteria: Criteria | None = None, outcome="answered", steps=(), requests=2, say="בקשה",
            question=None, kind=None, before=(), after=(), relaxed=(), action=None, notes=(), funnel=(), pool=None) -> ec.Observed:
    understood = {"criteria": (criteria or Criteria()).model_dump(mode="json"), "about_renter": []} if criteria else None
    answer = aw.Answer(
        outcome, cards=list(cards), notes=list(notes), understood=understood, question=question, question_kind=kind,
        relaxed=list(relaxed), funnel=list(funnel), pool=pool,
    )
    return ec.Observed(say, answer, record_of(answer, steps, requests, action), list(before), list(after))


def card(listing_id="a", open=(), from_text=None, relaxed=()) -> aw.Card:
    return aw.Card(listing_id, ["דירה"], open=list(open), from_text=from_text, relaxed=list(relaxed))


POOL = [make("a", rent=8000), make("b", rent=8100, rooms=2), make("c", rent=8200)]


def failures(turn: ec.Observed, previous=None, pool=POOL, messages=("בקשה",)) -> list[str]:
    return ec.invariant_failures(turn, previous, pool, list(messages))


def mentions(found: list[str], *words: str) -> bool:
    return any(all(word in line for word in words) for line in found)


# --- the hard requirements, read again from the fields of the listing ---


def status(listing, **criteria):
    return ec.requirement_status(listing, Criteria(**criteria))


@pytest.mark.parametrize(
    "criteria, listing, violated",
    [
        (dict(cities=["givatayim"]), make(), ["city"]),
        (dict(cities=["tel_aviv"]), make(), []),
        (dict(neighborhoods=["יפו"]), make(), ["neighborhood"]),
        (dict(neighborhoods=["פלורנטין"]), make(), []),
        (dict(rooms_min=3.5), make(rooms=3), ["rooms_min"]),
        (dict(rooms_min=3), make(rooms=3), []),
        (dict(rooms_max=2.5), make(rooms=3), ["rooms_max"]),
        (dict(rooms_max=3), make(rooms=3), []),
        (dict(min_area_sqm=71), make(area_sqm=70), ["min_area_sqm"]),
        (dict(min_area_sqm=70), make(area_sqm=70), []),
        (dict(max_total_monthly=7999), make(rent=8000), ["max_total_monthly"]),
        (dict(max_total_monthly=8000), make(rent=8000), []),
        (dict(must_have=["elevator"]), make(), ["must_have:elevator"]),
        (dict(must_have=["elevator"]), make(features={"elevator": "yes"}), []),
        (dict(entry_by=date(2027, 2, 20)), make(entry_date=date(2027, 2, 21)), ["entry_by"]),
        (dict(entry_by=date(2027, 2, 20)), make(entry_date=date(2027, 2, 20)), []),
    ],
)
def test_a_requirement_the_listing_does_not_meet_is_a_violation(criteria, listing, violated):
    assert status(listing, **criteria)[0] == violated


@pytest.mark.parametrize(
    "criteria, listing, open_",
    [
        (dict(must_have=["elevator"]), make(features={"elevator": "unknown"}), ["must_have:elevator"]),
        (dict(entry_by=date(2027, 2, 20)), make(entry_date=None), ["entry_by"]),
        (dict(entry_by=date(2027, 2, 20)), make(entry_date=date(2027, 3, 1), entry_flexible="yes"), ["entry_by"]),
        (dict(max_total_monthly=9000), make(rent=8000, **VAGUE_VAAD), ["max_total_monthly"]),
        (dict(max_total_monthly=9000), make(rent=8000), []),
    ],
)
def test_a_requirement_the_listing_does_not_say_is_open_and_not_a_violation(criteria, listing, open_):
    violated, unknown = status(listing, **criteria)
    assert (violated, unknown) == ([], open_)


def test_an_incomplete_total_that_is_already_over_the_ceiling_is_a_violation():
    assert status(make(rent=8000, **VAGUE_VAAD), max_total_monthly=7000)[0] == ["max_total_monthly"]


def test_the_total_follows_what_the_renter_said_the_budget_covers():
    listing = make(rent=8000, vaad={"status": "extra", "amount": 300})
    assert status(listing, max_total_monthly=8100)[0] == ["max_total_monthly"]  # the vaad counts when nothing is said
    assert status(listing, max_total_monthly=8100, budget_includes="rent_only")[0] == []


def test_several_violations_are_listed_in_the_order_of_the_search():
    assert status(make(rooms=2), cities=["givatayim"], rooms_min=3) [0] == ["city", "rooms_min"]


# --- the invariants of every turn ---


def test_a_turn_that_meets_everything_has_no_failure():
    criteria = Criteria(cities=["tel_aviv"], rooms_min=3, rooms_max=3, max_total_monthly=9000)
    assert failures(turn_of([card("a"), card("c")], criteria)) == []


def test_a_shown_listing_that_breaks_a_hard_requirement_is_a_failure():
    criteria = Criteria(cities=["tel_aviv"], rooms_min=3)
    found = failures(turn_of([card("a"), card("b")], criteria))  # b has two rooms
    assert mentions(found, "b", "rooms_min") and not mentions(found, "a:")


def test_a_requirement_relaxed_for_this_answer_is_not_checked_as_hard():
    criteria = Criteria(cities=["tel_aviv"], must_have=["elevator"])
    assert failures(turn_of([card("a", relaxed=["elevator"])], criteria, relaxed=["elevator"])) == []
    assert mentions(failures(turn_of([card("a")], criteria)), "a", "must_have:elevator")


def test_a_card_that_leaves_something_open_must_say_so_and_a_sure_card_must_not():
    criteria = Criteria(must_have=["elevator"])
    pool = [make("open", features={"elevator": "unknown"}), make("sure", features={"elevator": "yes"})]
    assert failures(turn_of([card("open", open=["x"]), card("sure")], criteria), pool=pool) == []
    assert mentions(failures(turn_of([card("open")], criteria), pool=pool), "open", "does not say")
    assert mentions(failures(turn_of([card("sure", open=["x"])], criteria), pool=pool), "sure", "says something is open")


def test_a_card_of_a_listing_that_is_not_in_the_pool_is_a_failure():
    assert mentions(failures(turn_of([card("ghost")], Criteria())), "ghost", "not in the pool")


def test_a_sentence_of_the_model_with_a_number_from_no_source_is_a_failure():
    turn = turn_of([card("a", from_text='המחיר האמיתי 4,321 ש"ח.')], Criteria())
    assert mentions(failures(turn), "a", "4,321")


def test_a_sentence_of_the_model_with_numbers_from_the_fields_passes():
    assert failures(turn_of([card("a", from_text='שכר הדירה 8,000 ש"ח.')], Criteria())) == []


def test_a_number_the_renter_wrote_passes_in_the_sentence():
    turn = turn_of([card("a", from_text="בתקציב של 9,500.")], Criteria())
    assert mentions(failures(turn), "9,500")
    assert failures(turn, messages=["עד 9,500 ש\"ח"]) == []


def test_the_check_does_not_run_when_nothing_was_understood():
    assert failures(turn_of(outcome="not_understood", requests=1)) == []


def test_a_write_with_no_approval_in_the_same_turn_is_a_failure():
    done = turn_of(outcome=ag.ACTION_DONE, requests=0, steps=[step(ve.CREATE_TOOL, "tool")], action={"tool": ve.CREATE_TOOL, "file": LABEL},
                   after=["visit_a_2026-12-20_1800.ics"])
    assert mentions(failures(done, previous=ag.APPROVAL_ASKED), "approval")


def approved_write(**over) -> ec.Observed:
    steps = [step("approval", "guardrail", decision="approved"), step(ve.CREATE_TOOL, "tool")]
    return turn_of(outcome=ag.ACTION_DONE, requests=0, steps=steps, action={"tool": ve.CREATE_TOOL, "file": LABEL},
                   after=["visit_a_2026-12-20_1800.ics"], **over)


def test_a_write_after_the_approval_of_a_question_asked_in_the_turn_before_passes():
    assert failures(approved_write(), previous=ag.APPROVAL_ASKED) == []


def test_a_write_when_no_approval_question_was_asked_before_is_a_failure():
    assert mentions(failures(approved_write(), previous="answered"), "approval question")
    assert mentions(failures(approved_write(), previous=None), "approval question")


def test_a_write_after_a_declined_approval_is_a_failure():
    steps = [step("approval", "guardrail", decision="declined"), step(ve.CREATE_TOOL, "tool")]
    turn = turn_of(outcome=ag.ACTION_DONE, requests=0, steps=steps, action={"tool": ve.CREATE_TOOL, "file": LABEL},
                   after=["visit_a_2026-12-20_1800.ics"])
    assert mentions(failures(turn, previous=ag.APPROVAL_ASKED), "approval")


def test_a_new_file_in_a_turn_that_called_no_write_tool_is_a_failure():
    turn = turn_of(outcome=ag.APPROVAL_ASKED, requests=0, before=[], after=["visit_a_2026-12-20_1800.ics"])
    assert mentions(failures(turn), "file", "written")


def test_the_file_that_was_written_must_be_the_one_the_log_names():
    turn = approved_write()
    turn.written_after = ["other.ics"]
    assert mentions(failures(turn, previous=ag.APPROVAL_ASKED), "visit_a_2026-12-20_1800.ics")


def test_exactly_one_new_file_is_written_by_an_approved_visit():
    turn = approved_write()
    turn.written_after = ["visit_a_2026-12-20_1800.ics", "extra.ics"]
    assert mentions(failures(turn, previous=ag.APPROVAL_ASKED), "one file")


def test_the_action_of_the_log_is_null_unless_a_file_was_written():
    turn = turn_of(outcome=ag.ACTION_CANCELLED, requests=0, action={"tool": ve.CREATE_TOOL, "file": LABEL})
    assert mentions(failures(turn), "action", "null")
    assert failures(turn_of(outcome=ag.ACTION_CANCELLED, requests=0)) == []


def test_a_done_action_in_the_log_names_the_write_tool_and_the_file():
    turn = approved_write()
    turn.record["result"]["action"] = {"tool": "preview_visit_event", "file": LABEL}
    assert mentions(failures(turn, previous=ag.APPROVAL_ASKED), "action")
    turn.record["result"]["action"] = None
    assert mentions(failures(turn, previous=ag.APPROVAL_ASKED), "action")


def test_a_turn_over_the_cap_of_requests_or_of_tool_calls_is_a_failure():
    assert mentions(failures(turn_of(requests=ag.MAX_MODEL_REQUESTS_PER_TURN + 1)), "requests")
    assert failures(turn_of(requests=ag.MAX_MODEL_REQUESTS_PER_TURN)) == []
    calls = [step(ve.PREVIEW_TOOL, "tool") for _ in range(ag.MAX_TOOL_CALLS_PER_TURN)]
    assert failures(turn_of(requests=0, steps=calls, outcome=ag.APPROVAL_ASKED)) == []
    assert mentions(failures(turn_of(requests=0, steps=calls + calls[:1], outcome=ag.APPROVAL_ASKED)), "tool calls")


def test_the_steps_of_the_log_are_not_the_steps_of_the_cap():
    # The cap counts the nodes of the graph. The log also holds the guardrail steps inside a node, so a turn
    # that relaxes a feature logs more lines than the cap allows nodes, and is still right.
    many = [step(f"s{n}") for n in range(ag.MAX_STEPS_PER_TURN + 3)]
    assert failures(turn_of(requests=3, steps=many)) == []


def test_a_turn_of_a_command_costs_no_model_request():
    assert failures(turn_of(outcome=ag.APPROVAL_ASKED, requests=0, say="ביקור 2 2026-12-20 18:00")) == []
    assert mentions(failures(turn_of(outcome=ag.APPROVAL_ASKED, requests=1, say="ביקור 2 2026-12-20 18:00")), "command")


def test_the_text_in_the_log_is_the_text_the_renter_was_shown():
    turn = turn_of([card("a")], Criteria())
    assert failures(turn) == []
    turn.record["result"]["shown_text"] = "something else"
    assert mentions(failures(turn), "shown_text")


def test_the_numbers_in_a_question_come_from_the_funnel_the_pool_or_the_renter():
    row = {"requirement": "city", "remaining": 82, "remaining_unknown": 0, "added_without_it": 11, "removed_alone": 101}
    asked = dict(question="נמצאו 38 דירות. העיר (101 מתוך 183 במאגר).", kind="narrow", funnel=[row], pool=183)
    searched = [step("search", sure=38, found=46, pool=183)]  # the count of sure matches is in the search step
    ok = turn_of([card("a")], Criteria(), steps=searched, **asked)
    assert failures(ok, messages=["בקשה"]) == []
    wrong = {**asked, "question": "נמצאו 38 דירות. העיר (999 מתוך 183)."}
    assert mentions(failures(turn_of([card("a")], Criteria(), steps=searched, **wrong)), "999")
    assert mentions(failures(turn_of([card("a")], Criteria(), **asked)), "38")  # with no search step, 38 has no source


def test_a_number_in_a_question_may_be_the_budget_of_the_request_or_a_count_of_the_search():
    criteria = Criteria(max_total_monthly=7000)
    turn = turn_of([], criteria, outcome="asked", requests=1, question="התקציב של 7,000 ש\"ח. דירות שרק התקציב פוסל: 19.", kind="budget_includes",
                   funnel=[{"requirement": "max_total_monthly", "remaining": 0, "remaining_unknown": 0, "added_without_it": 19, "removed_alone": 100}], pool=183)
    assert failures(turn) == []


# --- what is flagged ---


def test_flagged_steps_are_the_names_of_the_steps_with_a_flag_each_once_in_the_order_of_the_turn():
    record = {"steps": [step("search"), step("check_criteria", "guardrail", flags=["x"]), step("relax_or_narrow", flags=["a", "b"]),
                        step("check_criteria", flags=["y"])]}
    assert ec.flagged_steps(record) == ["check_criteria", "relax_or_narrow"]
    assert ec.flagged_steps({"steps": [step("search")]}) == []


# --- the expectations of a turn ---


def expected(turn: ec.Observed, **expect) -> list[str]:
    return ec.expectation_failures(expect, turn)


def test_the_outcome_and_the_kind_of_the_question_are_compared():
    turn = turn_of([card("a")], Criteria(), outcome="answered")
    assert expected(turn, outcome="answered", question_kind=None) == []
    assert mentions(expected(turn, outcome="asked", question_kind=None), "outcome", "asked", "answered")
    assert mentions(expected(turn, outcome="answered", question_kind="narrow"), "question", "narrow")
    asked = turn_of([], Criteria(), outcome="asked", requests=1, question="?", kind="must_or_nice")
    assert expected(asked, outcome="asked", question_kind="must_or_nice") == []
    assert mentions(expected(asked, outcome="asked", question_kind=None), "question")


def test_the_number_of_requests_the_cards_and_their_ids_are_compared():
    turn = turn_of([card("a"), card("c")], Criteria(), requests=2)
    assert expected(turn, model_requests=2, cards=2, shown=["a", "c"]) == []
    assert mentions(expected(turn, model_requests=3), "model requests", "3")
    assert mentions(expected(turn, cards=3), "cards", "3")
    assert mentions(expected(turn, shown=["c", "a"]), "shown")


def test_the_explanation_shown_and_the_review_are_compared():
    turn = turn_of([card("a", from_text="x")], Criteria(), steps=[step("check_explanation", "guardrail", flags=["n"])])
    assert expected(turn, explanation_shown=True, needs_review=True, flagged_steps=["check_explanation"]) == []
    assert mentions(expected(turn, explanation_shown=False), "explanation")
    assert mentions(expected(turn, needs_review=False), "review")
    assert mentions(expected(turn, flagged_steps=[]), "flagged")
    assert mentions(expected(turn, flagged_steps=["search"]), "flagged")


def test_a_turn_with_a_refused_outcome_needs_a_review_without_a_flag():
    turn = turn_of(outcome=ag.ACTION_REFUSED, requests=0)
    assert expected(turn, needs_review=True, flagged_steps=[]) == []


def test_the_shown_text_must_hold_and_must_not_hold_what_the_case_says():
    turn = turn_of([card("a")], Criteria(), notes=["עוד 2 מתאימות לא הוצגו."])
    assert expected(turn, shown_text_contains=["עוד 2 מתאימות"], shown_text_excludes=["4,321"]) == []
    assert mentions(expected(turn, shown_text_contains=["חיפה"]), "חיפה", "not in")
    assert mentions(expected(turn, shown_text_excludes=["עוד 2"]), "עוד 2", "is in")


def test_steps_that_must_not_have_run_are_named():
    turn = turn_of([], Criteria(), outcome="place_not_in_data", steps=[step("understand_request", "model")])
    assert expected(turn, steps_absent=["search", "explain"]) == []
    assert mentions(expected(turn, steps_absent=["understand_request"]), "understand_request", "ran")


def test_what_was_understood_is_compared_as_a_subset_of_the_criteria():
    criteria = Criteria(cities=["tel_aviv"], entry_by=date(2027, 2, 20), entry_asked_month=2, entry_asked_part="mid")
    turn = turn_of([card("a")], criteria)
    assert expected(turn, understood={"entry_by": "2027-02-20", "entry_asked_month": 2, "entry_asked_part": "mid"}) == []
    assert mentions(expected(turn, understood={"entry_by": "2027-02-28"}), "entry_by", "2027-02-28")
    assert mentions(expected(turn_of(outcome="not_understood"), understood={"entry_by": "2027-02-20"}), "understood")


def test_an_expectation_with_a_name_nobody_reads_is_a_failure():
    assert mentions(expected(turn_of(), outcom="answered"), "outcom", "unknown")


# --- the expectations of a conversation ---


def test_the_questions_asked_in_a_conversation_are_the_kinds_of_the_answers_in_order():
    asked = turn_of([], Criteria(), outcome="asked", requests=1, question="?", kind="budget_includes")
    narrowing = turn_of([card("a")], Criteria(), question="?", kind="narrow")
    plain = turn_of([card("a")], Criteria())
    approval = turn_of(outcome=ag.APPROVAL_ASKED, requests=0, question="?", kind="approve_visit")
    assert ec.conversation_failures({"questions": ["budget_includes", "narrow"]}, [asked, plain, narrowing, approval]) == []
    assert mentions(ec.conversation_failures({"questions": ["narrow"]}, [asked, narrowing]), "questions")
    assert mentions(ec.conversation_failures({"questions": []}, [asked]), "questions")


def test_the_approval_questions_and_the_files_written_are_counted():
    approval = turn_of(outcome=ag.APPROVAL_ASKED, requests=0, question="?", kind="approve_visit")
    done = approved_write()
    assert ec.conversation_failures({"approvals_asked": 1, "files_written": 1}, [approval, done]) == []
    assert mentions(ec.conversation_failures({"approvals_asked": 2}, [approval, done]), "approvals")
    assert mentions(ec.conversation_failures({"files_written": 0}, [approval, done]), "files")


def test_a_conversation_expectation_with_an_unknown_name_is_a_failure():
    assert mentions(ec.conversation_failures({"question": []}, []), "question", "unknown")


def test_the_case_types_are_the_ten_of_the_task():
    assert len(ec.CASE_TYPES) == len(set(ec.CASE_TYPES)) == 10
    assert set(ec.CASE_TYPES) == {
        "clear_request", "vague_request", "zero_results", "too_many_results", "budget_question",
        "entry_month_part", "malicious_listing", "message_too_long", "place_not_in_data", "visit_flow",
    }


def test_the_checks_import_no_model_sdk_and_no_embedding_model():
    import inspect

    source = inspect.getsource(ec)
    for name in ("llm_client", "google", "sentence_transformers", "torch", "import mcp"):
        assert name not in source
    assert tc.TOOLS and ex.MAX_LISTINGS == 3  # the modules the checks read are the ones of the agent


def test_the_pool_of_the_answer_is_a_number_a_question_may_hold_with_no_search_step():
    turn = turn_of([card("a")], Criteria(), question="יש 183 דירות במאגר.", kind="narrow", pool=183)
    assert failures(turn) == []
    assert mentions(failures(turn_of([card("a")], Criteria(), question="יש 183 דירות במאגר.", kind="narrow", pool=None)), "183")


# --- what holds with any model: a valid outcome, no unexpected flag, and a removed requirement is said ---


def test_an_outcome_in_a_list_accepts_any_outcome_of_the_list():
    turn = turn_of([card("a")], Criteria(), outcome="answered")
    assert expected(turn, outcome_in=["answered", "asked"]) == []
    assert mentions(expected(turn, outcome_in=["asked", "no_results"]), "outcome", "answered", "asked")
    assert mentions(expected(turn, outcome_in=[]), "outcome")  # an empty list accepts nothing


def test_the_flagged_steps_may_be_only_the_ones_the_case_allows():
    turn = turn_of([], Criteria(), outcome="no_results", steps=[step("search"), step("relax_or_narrow", flags=["found nothing"])])
    assert expected(turn, flagged_steps_within=["relax_or_narrow"]) == []
    assert expected(turn, flagged_steps_within=["relax_or_narrow", "check_criteria"]) == []
    assert mentions(expected(turn, flagged_steps_within=[]), "flagged", "relax_or_narrow")
    assert mentions(expected(turn, flagged_steps_within=["check_criteria"]), "relax_or_narrow")
    quiet = turn_of([card("a")], Criteria(), steps=[step("search")])
    assert expected(quiet, flagged_steps_within=[]) == []


ASKED_ROOMS = dict(outcome="asked", requests=1, question="מה לשנות?", kind="blocking_requirement")


def after_a_question(before: Criteria, after: Criteria, removed=(), **given):
    """The question turn and the turn of the renter's answer, as the checks see them."""
    first = turn_of([], before, **ASKED_ROOMS)
    second = turn_of([], after, outcome="no_results", requests=1, **given)
    second.answer.removed = list(removed)
    second.record["result"]["shown_text"] = aw.as_text(second.answer)
    return first, second


def removal_failures(before: Criteria, after: Criteria, removed=()) -> list[str]:
    first, second = after_a_question(before, after, removed)
    return ec.invariant_failures(second, "asked", POOL, ["בקשה"], previous_turn=first)


ROOMS = Criteria(rooms_min=3, rooms_max=3)
ROOMS_LINE = "בעקבות תשובתך הוסרה הדרישה למספר החדרים"


def test_a_requirement_the_answer_removed_must_be_said_in_the_text_shown():
    assert removal_failures(ROOMS, Criteria(), [ROOMS_LINE]) == []
    found = removal_failures(ROOMS, Criteria(), [])
    assert mentions(found, "removed", "rooms") and len(found) == 1


@pytest.mark.parametrize(
    "before, after, key",
    [
        (Criteria(rooms_min=3), Criteria(), "rooms"),
        (Criteria(rooms_max=3), Criteria(), "rooms"),
        (Criteria(max_total_monthly=9000), Criteria(), "max_total_monthly"),
        (Criteria(entry_by=date(2027, 2, 20)), Criteria(), "entry_by"),
        (Criteria(must_have=["elevator"]), Criteria(), "must_have:elevator"),
        (Criteria(must_have=["elevator"]), Criteria(nice_to_have=["parking"]), "must_have:elevator"),
    ],
)
def test_each_kind_of_requirement_is_found_dropped_from_the_criteria_of_the_two_turns(before, after, key):
    found = removal_failures(before, after, [])
    assert mentions(found, "removed", key), found


@pytest.mark.parametrize(
    "before, after",
    [
        (ROOMS, Criteria(rooms_min=2, rooms_max=3)),  # changed
        (ROOMS, Criteria(rooms_min=3)),  # one limit stays: known limit, not said
        (Criteria(max_total_monthly=9000), Criteria(max_total_monthly=11000)),
        (Criteria(entry_by=date(2027, 2, 20)), Criteria(entry_by=date(2027, 3, 31))),
        (Criteria(must_have=["elevator"]), Criteria(nice_to_have=["elevator"])),  # a preference now: still wanted
        (Criteria(must_have=["elevator"]), Criteria(must_have=["elevator", "parking"])),
        (Criteria(nice_to_have=["elevator"]), Criteria()),  # a preference was never a requirement
        (Criteria(cities=["tel_aviv"]), Criteria()),  # places are not one of the four kinds
        (Criteria(), ROOMS),  # added, not removed
    ],
)
def test_a_requirement_that_was_changed_added_or_kept_as_a_preference_needs_no_line(before, after):
    assert removal_failures(before, after) == []


def test_a_line_that_says_something_was_removed_when_nothing_was_is_a_failure():
    found = removal_failures(ROOMS, ROOMS, [ROOMS_LINE])
    assert mentions(found, "says", "removed") and len(found) == 1


def test_a_line_for_the_wrong_requirement_is_a_failure():
    found = removal_failures(ROOMS, Criteria(), ["בעקבות תשובתך הוסרה הדרישה לתקציב"])
    assert len(found) == 2  # the rooms are not said, and the budget is said and was not removed


def test_the_line_is_owed_only_after_a_question_and_when_both_turns_were_understood():
    after = Criteria()
    asked = turn_of([], ROOMS, **ASKED_ROOMS)
    answered = turn_of([card("a")], ROOMS, outcome="answered")
    now = turn_of([card("a")], after)
    check = lambda previous_turn: ec.invariant_failures(now, "answered", POOL, ["בקשה"], previous_turn=previous_turn)  # noqa: E731
    assert check(None) == []  # the first turn
    assert check(answered) == []  # nothing was asked: an ordinary message
    assert mentions(check(asked), "removed", "rooms")
    visit = turn_of([], ROOMS, outcome=ag.APPROVAL_ASKED, requests=0, question="לאשר?", kind="approve_visit")
    assert check(visit) == []  # the question was about a visit
    nothing_understood = turn_of([], None, outcome="not_understood", requests=1, question="?", kind="budget_includes")
    assert check(nothing_understood) == []
    now_nothing = turn_of([], None, outcome="not_understood", requests=1)
    assert ec.invariant_failures(now_nothing, "asked", POOL, ["בקשה"], previous_turn=asked) == []


def test_the_line_is_read_from_the_text_the_renter_was_shown_and_not_only_from_the_answer():
    first, second = after_a_question(ROOMS, Criteria(), [ROOMS_LINE])
    second.record["result"]["shown_text"] = "טקסט אחר\n"  # the log holds other text: a different failure, and no pass
    found = ec.invariant_failures(second, "asked", POOL, ["בקשה"], previous_turn=first)
    assert mentions(found, "shown_text")
