"""Unit tests for the agent, stage e2: the questions to the renter and the relaxation. Fake models, no network.

Three fakes play scripted answers, one script per branch (design 9.4): the understanding (the fake
of test_understand.py), the explanation (test_explain.py) and the relaxation decision (test_relax.py).
The listings are made up (the factory of test_explain.py). The tests of the fixed pipeline are in
test_agent.py.
"""

import json

import pytest

import agent as ag
import answer as aw
import explain as ex
import questions as q
import relax as rx
import request_budget as rb
import review_traces as rt
import search as s
import understand as un
from test_agent import LOCATIONS, REQUEST, THREE_ROOMS, TODAY, agent_of, records, said, step_named, steps
from test_explain import FakeExplainer, make
from test_relax import ASK, FakeDecider, relax
from test_understand import FakeUnderstander, answer, stats  # noqa: F401  (stats is a fixture)

VAAD_300 = {"status": "extra", "amount": 300}
UNDERSTOOD = [("understand_request", "model"), ("check_criteria", "guardrail")]
SEARCHED = UNDERSTOOD + [("search", "code"), ("route", "code")]
EXPLAINED = [("explain", "model"), ("check_explanation", "guardrail")]
DECIDED = [("relax_or_narrow", "code"), ("decide_relaxation", "model"), ("check_decision", "guardrail")]
ANSWER_RECEIVED = ("renter_answered", "interrupt")


def e2_agent(tmp_path, stats, listings, understandings, shown=(), decisions=(), **options):
    """An agent with three scripted fakes. `shown` is the listing ids the explanation is expected to get."""
    understander = FakeUnderstander(stats, *understandings)
    explainer = FakeExplainer(stats, {listing_id: "" for listing_id in shown})
    decider = FakeDecider(stats, *decisions)
    agent = agent_of(tmp_path, listings, understander, explainer, stats, decider=decider, **options)
    return agent, understander, explainer, decider


def waiting_at(agent: ag.Agent, session_id: str) -> tuple:
    """The node the conversation is stopped at, as LangGraph holds it. Empty = it is not stopped."""
    return agent.graph.get_state({"configurable": {"thread_id": session_id}}).next


def criteria_of(understanding: un.Understanding):
    criteria, problems = un.to_criteria(understanding.criteria, TODAY, LOCATIONS)
    assert problems == []
    return criteria


# --- what the budget covers: asked once, only when the answer can change the results (Noa, 2026-12-12) ---

# "over" is above the ceiling of 9,000 only because its vaad is counted: 8,900 + 300.
BUDGET_LISTINGS = [make("in", rent=8000, vaad=VAAD_300), make("over", rent=8900, vaad=VAAD_300)]
NOT_SAID = answer(**THREE_ROOMS)
RENT_ONLY = answer(**THREE_ROOMS, budget_includes="rent_only")
BUDGET_QUESTION = q.BUDGET_TEXT.format(budget=9000, count=1)


def test_a_budget_whose_cover_was_not_said_is_asked_about_when_the_budget_alone_rules_a_listing_out(tmp_path, stats):
    agent, understander, explainer, decider = e2_agent(tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID])

    result = agent.turn("s1", REQUEST)

    assert (result.outcome, result.question, result.question_kind) == ("asked", BUDGET_QUESTION, q.BUDGET_INCLUDES)
    assert (result.summary, result.cards, result.notes, result.relaxed) == (None, [], [], [])
    assert aw.as_text(result) == BUDGET_QUESTION + "\n"  # the question is the whole answer: no listing yet
    # What was understood and the funnel are in the answer, for a UI to show next to the question.
    assert result.understood["criteria"]["max_total_monthly"] == 9000
    assert result.understood["criteria"]["budget_includes"] is None
    assert result.pool == 2
    assert result.funnel[-1] == {
        "requirement": "max_total_monthly", "remaining": 1, "remaining_unknown": 0, "added_without_it": 1, "removed_alone": 1,
    }

    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + [("ask_user", "interrupt")]
    assert step_named(record, "route")["detail"] == {"decision": ag.ASK, "question": q.BUDGET_INCLUDES}
    assert step_named(record, "ask_user")["detail"] == {
        "kind": q.BUDGET_INCLUDES, "key": q.BUDGET_INCLUDES, "text": BUDGET_QUESTION,
    }
    assert record["outcome"] == "asked"
    assert record["result"]["question"] == {"kind": q.BUDGET_INCLUDES, "key": q.BUDGET_INCLUDES}
    assert record["result"]["shown"] == [] and record["result"]["shown_text"] == BUDGET_QUESTION + "\n"
    assert record["totals"]["model_requests"] == 1  # the understanding only: the question is built in code
    assert explainer.prompts == [] and decider.prompts == []
    assert not rt.needs_review(record)  # a question is an ordinary way for a turn to end
    assert waiting_at(agent, "s1") == ("ask_user",)  # a real LangGraph interrupt: the graph is stopped at the node


def test_the_answer_to_the_question_is_a_new_turn_that_goes_on_from_the_question(tmp_path, stats):
    agent, understander, explainer, _ = e2_agent(tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID, RENT_ONLY], shown=["in", "over"])
    agent.turn("s1", REQUEST)

    result = agent.turn("s1", "רק שכר דירה")

    assert result.outcome == "answered" and result.question is None
    assert [card.listing_id for card in result.cards] == ["in", "over"]  # without the vaad, 8,900 is under the ceiling
    assert result.cards[1].meets[-1] == (
        'הסכום שהושווה לתקציב, 8,900 ש"ח, בתוך התקציב של 9,000 ש"ח (התקציב בלי ועד בית ובלי ארנונה)'
    )
    assert 'ועד בית: 300 ש"ח לחודש, לא בתוך הסכום שהושווה לתקציב' in result.cards[1].lines

    # The model is given the question next to the short answer, and the answer as the new message.
    assert f"{un.ASKED_HEADING}\n{un.NO_QUESTION}" in understander.prompts[0]
    assert f"{un.ASKED_HEADING}\n{BUDGET_QUESTION}" in understander.prompts[1]
    assert f"{un.TEXT_OPEN}\nרק שכר דירה\n{un.TEXT_CLOSE}" in understander.prompts[1]
    assert json.dumps(NOT_SAID.model_dump(), ensure_ascii=False) in understander.prompts[1]
    assert REQUEST in explainer.prompts[0] and "רק שכר דירה" in explainer.prompts[0]  # both are the renter's request

    first, second = records(tmp_path)
    assert (first["run_id"], second["run_id"]) == ("s1:1", "s1:2")
    assert second["request"] == "רק שכר דירה"
    assert steps(second) == [ANSWER_RECEIVED] + SEARCHED + EXPLAINED
    assert step_named(second, "renter_answered")["detail"] == {"kind": q.BUDGET_INCLUDES, "key": q.BUDGET_INCLUDES}
    assert step_named(second, "understand_request")["detail"]["answers_a_question"] is True
    assert second["outcome"] == "answered" and second["result"]["question"] is None
    assert second["totals"]["model_requests"] == 2
    assert waiting_at(agent, "s1") == ()


def test_once_the_question_was_answered_the_next_message_is_an_ordinary_one(tmp_path, stats):
    agent, understander, _, _ = e2_agent(
        tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID, RENT_ONLY, RENT_ONLY], shown=["in", "over"]
    )
    for message in (REQUEST, "רק שכר דירה", "עוד הודעה"):
        agent.turn("s1", message)
    assert f"{un.ASKED_HEADING}\n{un.NO_QUESTION}" in understander.prompts[2]
    third = records(tmp_path)[2]
    assert steps(third) == SEARCHED + EXPLAINED
    assert step_named(third, "understand_request")["detail"]["answers_a_question"] is False


def test_the_budget_question_is_asked_once_in_a_conversation(tmp_path, stats):
    # The renter answered something else, so the cover of the budget is still not said. It is not asked again.
    agent, _, _, _ = e2_agent(tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID, NOT_SAID], shown=["in"])
    assert agent.turn("s1", REQUEST).outcome == "asked"
    result = agent.turn("s1", "לא משנה")
    assert (result.outcome, result.question) == ("answered", None)
    assert [card.listing_id for card in result.cards] == ["in"]  # the vaad is counted, as when nothing is said


def test_the_budget_question_is_not_asked_when_the_budget_alone_rules_nothing_out(tmp_path, stats):
    # The listing above the ceiling also has the wrong number of rooms: no answer about the budget brings it back.
    listings = [make("in", rent=8000, vaad=VAAD_300), make("small", rooms=2, rent=8900, vaad=VAAD_300)]
    agent, _, _, _ = e2_agent(tmp_path, stats, listings, [NOT_SAID], shown=["in"])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question) == ("answered", None)
    assert steps(records(tmp_path)[0]) == SEARCHED + EXPLAINED


def test_the_budget_question_is_not_asked_when_the_renter_said_what_the_budget_covers(tmp_path, stats):
    said_vaad = answer(**THREE_ROOMS, budget_includes="vaad")
    agent, _, _, _ = e2_agent(tmp_path, stats, BUDGET_LISTINGS, [said_vaad], shown=["in"])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question) == ("answered", None)
    assert [card.listing_id for card in result.cards] == ["in"]


def test_the_answer_to_a_question_gets_caps_of_its_own(tmp_path, stats):
    # Noa, 2026-12-12. With one budget for both turns the explanation could not start: 1 + 1 + 2 is above 3.
    agent, _, explainer, _ = e2_agent(
        tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID, RENT_ONLY], shown=["in", "over"], max_requests=3
    )
    agent.turn("s1", REQUEST)
    agent.turn("s1", "רק שכר דירה")
    first, second = records(tmp_path)
    assert (first["totals"]["model_requests"], second["totals"]["model_requests"]) == (1, 2)
    assert len(explainer.prompts) == 1 and ("limit", "guardrail") not in steps(second)
    assert agent.daily.used() == 3  # the day counts both turns


def test_a_question_waiting_in_one_conversation_does_not_make_a_message_of_another_an_answer(tmp_path, stats):
    agent, understander, _, _ = e2_agent(tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID, RENT_ONLY], shown=["in", "over"])
    agent.turn("s1", REQUEST)
    agent.turn("s2", "דירת 3 חדרים בתל אביב עד 9,000, שכר דירה בלבד")
    other = records(tmp_path)[1]
    assert steps(other) == SEARCHED + EXPLAINED  # no answer step: the second conversation was asked nothing
    assert un.NO_QUESTION in understander.prompts[1] and un.NOTHING_YET in understander.prompts[1]
    assert waiting_at(agent, "s1") == ("ask_user",) and waiting_at(agent, "s2") == ()


def test_an_answer_that_was_not_understood_leaves_the_question_for_the_next_message(tmp_path, stats):
    agent, understander, _, _ = e2_agent(
        tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID, RuntimeError("provider returned 503"), RENT_ONLY], shown=["in", "over"]
    )
    agent.turn("s1", REQUEST)
    assert said(agent, "s1", "רק שכר דירה") == ag.NOT_UNDERSTOOD + "\n"
    result = agent.turn("s1", "רק שכר דירה")
    assert result.outcome == "answered" and len(result.cards) == 2

    _, failed, third = records(tmp_path)
    assert steps(failed) == [ANSWER_RECEIVED] + UNDERSTOOD and failed["outcome"] == "not_understood"
    # The stop was used up by the answer that failed, so the third message enters the graph from its start,
    # and the model is still told which question the renter is answering.
    assert steps(third) == SEARCHED + EXPLAINED
    assert f"{un.ASKED_HEADING}\n{BUDGET_QUESTION}" in understander.prompts[2]
    # Question 25: the answer that failed is read again with the next message, next to the question it answers.
    assert f"{un.TEXT_OPEN}\nרק שכר דירה\nרק שכר דירה\n{un.TEXT_CLOSE}" in understander.prompts[2]


def test_an_answer_that_is_too_long_is_not_read_and_the_question_keeps_waiting(tmp_path, stats):
    agent, understander, _, _ = e2_agent(tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID, RENT_ONLY], shown=["in", "over"])
    agent.turn("s1", REQUEST)
    refused = agent.turn("s1", "רק שכר דירה. " + "ב" * 1000)
    assert refused.outcome == "message_too_long"
    assert waiting_at(agent, "s1") == ("ask_user",)  # the graph was not resumed: the question is still the last word
    result = agent.turn("s1", "רק שכר דירה")
    assert result.outcome == "answered" and len(result.cards) == 2
    _, long_answer, third = records(tmp_path)
    assert steps(long_answer) == [("message_length", "guardrail")]
    assert steps(third)[0] == ANSWER_RECEIVED
    assert len(understander.prompts) == 2  # the long answer cost no model request


def test_a_step_cap_before_the_question_shows_what_was_found_and_the_question_is_not_remembered(tmp_path, stats):
    # Three steps: the understanding, the search and the router. The question would be the fourth.
    agent, understander, _, _ = e2_agent(tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID, NOT_SAID], max_steps=3)
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question) == ("answered", None)
    assert [card.listing_id for card in result.cards] == ["in"]
    assert result.notes == [ag.LIMIT_REACHED[ag.STEP_CAP] + " " + ag.SHOWN_WITHOUT_EXPLANATION]
    [record] = records(tmp_path)
    assert step_named(record, "limit")["detail"] == {"limit": ag.STEP_CAP, "before": "ask_user"}
    assert waiting_at(agent, "s1") == ()

    agent.turn("s1", "עוד הודעה")
    assert un.NO_QUESTION in understander.prompts[1]  # the renter never saw the question
    assert steps(records(tmp_path)[1])[0] == ("understand_request", "model")


# --- required or preferred: asked only when nothing was found, inside the relaxation step (Noa, 2026-12-12) ---

ELEVATOR_LISTINGS = [make("lift", rent=8000, features={"elevator": "yes"}), make("stairs", rent=8100)]
NO_ELEVATOR = [make("s1", rent=8000), make("s2", rent=8100)]
PLAINLY = answer(**THREE_ROOMS, must_have=["elevator"], strength_not_said=["elevator"])
REQUIRED = answer(**THREE_ROOMS, must_have=["elevator"])
PREFERRED = answer(**THREE_ROOMS, nice_to_have=["elevator"])
ELEVATOR_QUESTION = q.MUST_OR_NICE_TEXT.format(feature="מעלית", count=2)
ASKED_IN_THE_RELAXATION = SEARCHED + [("relax_or_narrow", "code"), ("ask_user", "interrupt")]


def test_a_feature_named_with_no_word_of_strength_is_not_asked_about_when_listings_were_found(tmp_path, stats):
    # "stairs" is ruled out by the elevator alone, so the answer could add a listing. Still no question:
    # before the first cards only the budget may be asked about. What was found is shown.
    agent, _, _, decider = e2_agent(tmp_path, stats, ELEVATOR_LISTINGS, [PLAINLY], shown=["lift"])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question) == ("answered", None)
    assert [card.listing_id for card in result.cards] == ["lift"]
    assert result.funnel[-1]["requirement"] == "must_have:elevator" and result.funnel[-1]["added_without_it"] == 1
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + EXPLAINED
    assert step_named(record, "route")["detail"] == {"decision": ag.CONTINUE, "question": None}
    assert decider.prompts == [] and waiting_at(agent, "s1") == ()


def test_when_nothing_is_found_a_feature_named_with_no_word_of_strength_is_asked_about_before_the_model_decides(tmp_path, stats):
    agent, _, explainer, decider = e2_agent(tmp_path, stats, NO_ELEVATOR, [PLAINLY])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question, result.question_kind) == ("asked", ELEVATOR_QUESTION, q.MUST_OR_NICE)
    assert (result.cards, result.relaxed) == ([], [])
    [record] = records(tmp_path)
    assert steps(record) == ASKED_IN_THE_RELAXATION
    # The router only sends the turn on: the question belongs to the relaxation step.
    assert step_named(record, "route")["detail"] == {"decision": ag.RELAX_OR_NARROW, "question": None}
    assert step_named(record, "relax_or_narrow")["detail"] == {
        "case": "nothing_found", "offered": ["elevator"], "found_without_all": 2, "decision": ag.ASK,
    }
    assert record["result"]["question"] == {"kind": q.MUST_OR_NICE, "key": "must_or_nice:elevator"}
    assert record["totals"]["model_requests"] == 1  # the understanding only: no relaxation decision
    assert decider.prompts == [] and explainer.prompts == []
    assert rt.needs_review(record)  # a search that found nothing stays marked for a reviewer


def test_an_answer_that_the_feature_is_only_preferred_brings_the_listings_without_it_unmarked(tmp_path, stats):
    agent, understander, _, _ = e2_agent(tmp_path, stats, NO_ELEVATOR, [PLAINLY, PREFERRED], shown=["s1", "s2"])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "עדיף")
    assert (result.outcome, result.relaxed) == ("answered", [])  # the renter changed the request: nothing is marked
    assert [(card.listing_id, card.relaxed) for card in result.cards] == [("s1", []), ("s2", [])]
    assert f"{un.ASKED_HEADING}\n{ELEVATOR_QUESTION}" in understander.prompts[1]
    assert steps(records(tmp_path)[1]) == [ANSWER_RECEIVED] + SEARCHED + EXPLAINED


def test_an_answer_that_the_feature_is_required_hands_the_choice_to_the_model_and_it_is_not_asked_again(tmp_path, stats):
    agent, _, _, decider = e2_agent(tmp_path, stats, NO_ELEVATOR, [PLAINLY, REQUIRED], decisions=[ASK])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "חובה")
    assert (result.outcome, result.question_kind, result.relaxed) == ("asked", q.BLOCKING_REQUIREMENT, [])
    assert "the renter called it required: yes" in decider.prompts[0]
    second = records(tmp_path)[1]
    assert steps(second) == [ANSWER_RECEIVED] + SEARCHED + DECIDED + [("ask_user", "interrupt")]
    assert step_named(second, "relax_or_narrow")["detail"]["decision"] == ag.MODEL_DECIDES


def test_a_feature_is_asked_about_once_also_when_the_answer_did_not_say_how_firmly_it_is_wanted(tmp_path, stats):
    # The model answered again that the strength was not said. The question is not repeated; the model decides.
    agent, _, _, decider = e2_agent(tmp_path, stats, NO_ELEVATOR, [PLAINLY, PLAINLY], decisions=[ASK])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "לא יודעת")
    assert (result.outcome, result.question_kind, result.relaxed) == ("asked", q.BLOCKING_REQUIREMENT, [])
    assert result.understood["criteria"]["must_have"] == ["elevator"]
    assert "the renter called it required: no" in decider.prompts[0]


def test_a_term_of_the_rental_is_never_asked_about_as_required_or_preferred(tmp_path, stats):
    # Pets allowed is not in the closed list (Noa, 2026-12-12): with nothing found the question is the blocking one.
    listings = [make("none", terms={"pets_allowed": "no"})]
    plainly = answer(**THREE_ROOMS, must_have=["pets_allowed"], strength_not_said=["pets_allowed"])
    agent, _, _, decider = e2_agent(tmp_path, stats, listings, [plainly])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question_kind) == ("asked", q.BLOCKING_REQUIREMENT)
    assert "חיות מחמד מותרות" in result.question and decider.prompts == []


def test_after_the_budget_question_the_listings_found_are_shown_with_no_second_question(tmp_path, stats):
    # One question before the first cards, and only about the budget (Noa, 2026-12-12).
    listings = [
        make("lift", rent=8000, vaad=VAAD_300, features={"elevator": "yes"}),
        make("stairs", rent=8100, vaad=VAAD_300),
        make("over", rent=8900, vaad=VAAD_300, features={"elevator": "yes"}),
    ]
    with_vaad = dict(THREE_ROOMS, budget_includes="vaad")
    understandings = [PLAINLY, answer(**with_vaad, must_have=["elevator"], strength_not_said=["elevator"])]
    agent, _, _, _ = e2_agent(tmp_path, stats, listings, understandings, shown=["lift"])

    first = agent.turn("s1", REQUEST)
    second = agent.turn("s1", "כולל ועד בית")

    assert (first.outcome, first.question_kind) == ("asked", q.BUDGET_INCLUDES)
    assert (second.outcome, second.question) == ("answered", None)  # "stairs" would come back, and still no question
    assert [card.listing_id for card in second.cards] == ["lift"]
    _, answered = records(tmp_path)
    assert steps(answered) == [ANSWER_RECEIVED] + SEARCHED + EXPLAINED
    assert [record["totals"]["model_requests"] for record in records(tmp_path)] == [1, 2]


def test_with_nothing_found_the_budget_is_asked_about_first_and_the_feature_in_the_turn_of_the_answer(tmp_path, stats):
    # "over" is ruled out by the budget alone, "stairs" by the elevator alone. Nothing meets both.
    listings = [make("stairs", rent=8100, vaad=VAAD_300), make("over", rent=8900, vaad=VAAD_300, features={"elevator": "yes"})]
    with_vaad = dict(THREE_ROOMS, budget_includes="vaad")
    understandings = [
        PLAINLY,
        answer(**with_vaad, must_have=["elevator"], strength_not_said=["elevator"]),
        answer(**with_vaad, nice_to_have=["elevator"]),
    ]
    agent, _, _, decider = e2_agent(tmp_path, stats, listings, understandings, shown=["stairs"])

    first = agent.turn("s1", REQUEST)
    second = agent.turn("s1", "כולל ועד בית")
    third = agent.turn("s1", "עדיף")

    assert (first.outcome, first.question_kind) == ("asked", q.BUDGET_INCLUDES)
    assert (second.outcome, second.question_kind) == ("asked", q.MUST_OR_NICE)  # one question in a turn
    assert third.outcome == "answered" and [card.listing_id for card in third.cards] == ["stairs"]
    asked_first, asked_again, answered = records(tmp_path)
    assert steps(asked_first) == SEARCHED + [("ask_user", "interrupt")]  # the budget question comes from the router
    assert steps(asked_again) == [ANSWER_RECEIVED] + ASKED_IN_THE_RELAXATION
    assert steps(answered) == [ANSWER_RECEIVED] + SEARCHED + EXPLAINED
    assert [record["totals"]["model_requests"] for record in records(tmp_path)] == [1, 1, 2]
    assert decider.prompts == []


# --- nothing found: relax one feature of the closed list for this answer, or ask (Noa, 2026-12-12) ---

OFFER_ELEVATOR = (
    "- elevator (מעלית): the renter called it required: yes; "
    "listings that only this requirement rules out: 2; listings it rules out on its own: 2"
)


def blocking_text(listings, understanding) -> str:
    """The question about the most blocking requirement, from a search of the request as the renter gave it."""
    result = s.search(listings, criteria_of(understanding))
    return q.blocking_question(result.funnel, result.pool).text


def test_when_nothing_is_found_the_model_may_relax_a_feature_and_the_listings_are_marked(tmp_path, stats):
    understanding = answer(about_renter=["יש לי כלב"], **THREE_ROOMS, must_have=["elevator"])
    agent, _, explainer, decider = e2_agent(
        tmp_path, stats, NO_ELEVATOR, [understanding], shown=["s1", "s2"], decisions=[relax("elevator")]
    )

    result = agent.turn("s1", REQUEST)

    assert (result.outcome, result.question, result.relaxed) == ("answered", None, ["elevator"])
    assert [(card.listing_id, card.relaxed) for card in result.cards] == [("s1", ["מעלית (אין)"]), ("s2", ["מעלית (אין)"])]
    assert all("מעלית: כן" not in card.meets for card in result.cards)  # never said as met
    assert result.summary == (
        ag.RELAXED_FOR_THIS_ANSWER.format(features="מעלית")
        + " דירות שעומדות בשאר הדרישות: 2. מוצגות לפי הדירוג: 2."
    )
    shown = aw.as_text(result)
    assert f"   {aw.RELAXED_LABEL}:\n   - מעלית (אין)\n" in shown
    # The answer still holds the request as the renter gave it, and the funnel of that request.
    assert result.understood["criteria"]["must_have"] == ["elevator"]
    assert result.understood["criteria"]["nice_to_have"] == []
    assert result.funnel[-1]["requirement"] == "must_have:elevator" and result.funnel[-1]["added_without_it"] == 2

    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + DECIDED + [("search", "code"), ("route", "code")] + EXPLAINED
    first_search, second_search = [step["detail"] for step in record["steps"] if step["name"] == "search"]
    assert (first_search["found"], first_search["relaxed"]) == (0, [])
    assert (second_search["found"], second_search["relaxed"]) == (2, ["elevator"])
    assert step_named(record, "relax_or_narrow")["detail"] == {
        "case": "nothing_found", "offered": ["elevator"], "found_without_all": 2, "decision": "model_decides",
    }
    assert step_named(record, "check_decision")["detail"] == {"problems": [], "relax": "elevator"}
    assert record["outcome"] == "answered" and record["result"]["relaxed"] == ["elevator"]
    assert record["result"]["shown"] == ["s1", "s2"]
    assert record["totals"]["model_requests"] == 3  # understand, decide, explain
    assert rt.needs_review(record)  # a search that found nothing stays marked for a reviewer

    # What the model decided from: the renter's messages and the offer. Not the profile.
    [prompt] = decider.prompts
    assert REQUEST in prompt and OFFER_ELEVATOR in prompt
    assert "כלב" not in prompt
    assert "הוגמש" not in explainer.prompts[0]  # the explanation is not told of the relaxation


def test_a_relaxation_is_for_one_answer_and_is_not_saved(tmp_path, stats):
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, understander, _, _ = e2_agent(
        tmp_path, stats, NO_ELEVATOR, [required, required], shown=["s1", "s2"], decisions=[relax("elevator"), ASK]
    )
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "ומה עוד יש?")
    # The next turn starts from the request with the elevator still required, and finds nothing again.
    assert json.dumps(required.model_dump(), ensure_ascii=False) in understander.prompts[1]
    assert (result.outcome, result.question_kind, result.relaxed) == ("asked", q.BLOCKING_REQUIREMENT, [])
    assert step_named(records(tmp_path)[1], "search")["detail"]["found"] == 0


def test_when_the_model_chooses_to_ask_the_renter_is_asked_about_the_most_blocking_requirement(tmp_path, stats):
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, _, explainer, _ = e2_agent(tmp_path, stats, NO_ELEVATOR, [required], decisions=[ASK])
    result = agent.turn("s1", REQUEST)
    expected = blocking_text(NO_ELEVATOR, required)
    assert "מעלית" in expected and "דירות שרק היא פוסלת: 2" in expected
    assert (result.outcome, result.question, result.question_kind) == ("asked", expected, q.BLOCKING_REQUIREMENT)
    assert (result.cards, result.relaxed) == ([], [])
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + DECIDED + [("ask_user", "interrupt")]
    assert step_named(record, "check_decision")["detail"] == {"problems": [], "relax": None}
    assert record["result"]["question"] == {"kind": q.BLOCKING_REQUIREMENT, "key": "blocking_requirement:must_have:elevator"}
    assert record["totals"]["model_requests"] == 2 and explainer.prompts == []
    assert rt.needs_review(record)
    assert waiting_at(agent, "s1") == ("ask_user",)


def test_the_answer_to_the_blocking_question_is_understood_with_the_question(tmp_path, stats):
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, understander, _, _ = e2_agent(
        tmp_path, stats, NO_ELEVATOR, [required, answer(**THREE_ROOMS)], shown=["s1", "s2"], decisions=[ASK]
    )
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "אפשר לוותר על המעלית")
    assert result.outcome == "answered" and result.relaxed == []  # the renter changed the request: nothing is marked
    assert [card.relaxed for card in result.cards] == [[], []]
    assert f"{un.ASKED_HEADING}\n{blocking_text(NO_ELEVATOR, required)}" in understander.prompts[1]


def test_a_feature_the_model_was_not_offered_is_not_relaxed_and_the_renter_is_asked(tmp_path, stats):
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, _, _, _ = e2_agent(tmp_path, stats, NO_ELEVATOR, [required], decisions=[relax("balcony")])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question_kind, result.relaxed) == ("asked", q.BLOCKING_REQUIREMENT, [])
    [record] = records(tmp_path)
    check = step_named(record, "check_decision")
    assert check["detail"] == {"problems": ["the model chose a feature that was not offered: balcony"], "relax": None}
    assert len(check["flags"]) == 1
    assert [step["name"] for step in record["steps"]].count("search") == 1  # nothing was searched again


def test_a_failed_relaxation_request_relaxes_nothing_and_is_still_counted(tmp_path, stats):
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, _, _, _ = e2_agent(tmp_path, stats, NO_ELEVATOR, [required], decisions=[RuntimeError("provider returned 503")])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question_kind) == ("asked", q.BLOCKING_REQUIREMENT)
    [record] = records(tmp_path)
    assert step_named(record, "decide_relaxation")["error"]["type"] == "RuntimeError"
    assert record["totals"]["model_requests"] == 2 and agent.daily.used() == 2


def test_with_no_feature_to_relax_the_renter_is_asked_with_no_model_request(tmp_path, stats):
    # The number of rooms rules everything out. Rooms are never relaxed by the agent (Noa, 2026-12-12).
    listings = [make("small", rooms=2)]
    agent, _, explainer, decider = e2_agent(tmp_path, stats, listings, [NOT_SAID])
    result = agent.turn("s1", REQUEST)
    expected = blocking_text(listings, NOT_SAID)
    assert "מספר החדרים המינימלי" in expected
    assert (result.outcome, result.question, result.question_kind) == ("asked", expected, q.BLOCKING_REQUIREMENT)
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + [("relax_or_narrow", "code"), ("ask_user", "interrupt")]
    assert step_named(record, "relax_or_narrow")["detail"] == {
        "case": "nothing_found", "offered": [], "found_without_all": 0, "decision": ag.ASK,
    }
    assert record["totals"]["model_requests"] == 1 and decider.prompts == [] and explainer.prompts == []


def test_when_relaxing_every_feature_would_still_find_nothing_the_model_is_not_asked(tmp_path, stats):
    # The elevator is required, but the rooms rule the listing out too: giving up the elevator adds nothing.
    listings = [make("small", rooms=2)]
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, _, _, decider = e2_agent(tmp_path, stats, listings, [required])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question_kind) == ("asked", q.BLOCKING_REQUIREMENT)
    [record] = records(tmp_path)
    assert step_named(record, "relax_or_narrow")["detail"] == {
        "case": "nothing_found", "offered": ["elevator"], "found_without_all": 0, "decision": ag.ASK,
    }
    assert decider.prompts == [] and record["totals"]["model_requests"] == 1


def test_a_term_of_the_rental_is_never_offered_for_relaxation(tmp_path, stats):
    listings = [make("none", terms={"pets_allowed": "no"})]
    required = answer(**THREE_ROOMS, must_have=["pets_allowed"])
    agent, _, _, decider = e2_agent(tmp_path, stats, listings, [required])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question_kind) == ("asked", q.BLOCKING_REQUIREMENT)
    assert "חיות מחמד מותרות" in result.question
    assert step_named(records(tmp_path)[0], "relax_or_narrow")["detail"]["offered"] == []
    assert decider.prompts == []


def test_a_search_with_no_requirement_that_finds_nothing_has_nothing_to_ask_about(tmp_path, stats):
    agent, _, _, decider = e2_agent(tmp_path, stats, [], [answer()])
    result = agent.turn("s1", "דירה")
    assert (result.outcome, result.notes, result.question) == ("no_results", [ag.NO_RESULTS], None)
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + [("relax_or_narrow", "code")]
    assert step_named(record, "relax_or_narrow")["detail"]["decision"] == ag.CONTINUE
    assert decider.prompts == []


def test_a_relaxation_that_could_pass_the_turn_cap_is_not_asked_for_and_the_answer_says_so(tmp_path, stats):
    # The understanding used 1 request. The decision may use 2, and the cap here is 2.
    required = answer(**THREE_ROOMS, must_have=["elevator"])
    agent, _, _, decider = e2_agent(tmp_path, stats, NO_ELEVATOR, [required], max_requests=2)
    shown = said(agent, "s1", REQUEST)
    assert shown == (
        ag.NO_RESULTS + "\n\n" + ag.LIMIT_REACHED[rb.TURN_REQUEST_CAP] + " " + ag.NOTHING_MORE_TRIED + "\n"
    )
    [record] = records(tmp_path)
    assert step_named(record, "limit")["detail"] == {"limit": rb.TURN_REQUEST_CAP, "before": "relax_or_narrow"}
    assert record["outcome"] == "no_results" and record["totals"]["model_requests"] == 1
    assert decider.prompts == [] and waiting_at(agent, "s1") == ()


# --- only the caps bound the relaxations of a turn (Noa, 2026-12-12) ---

NEITHER = [make("s1", rent=8000), make("s2", rent=8100)]  # no elevator and no storage
BOTH_REQUIRED = answer(**THREE_ROOMS, must_have=["elevator", "storage"])
BOTH_MARKS = ["מעלית (אין)", "מחסן (אין)"]


def test_a_second_relaxation_is_allowed_and_the_step_cap_ends_the_turn_without_the_models_sentence(tmp_path, stats):
    agent, _, explainer, decider = e2_agent(
        tmp_path, stats, NEITHER, [BOTH_REQUIRED], decisions=[relax("elevator"), relax("storage")]
    )
    result = agent.turn("s1", REQUEST)

    assert (result.outcome, result.relaxed) == ("answered", ["elevator", "storage"])
    assert [card.relaxed for card in result.cards] == [BOTH_MARKS, BOTH_MARKS]
    assert result.summary.startswith(ag.RELAXED_FOR_THIS_ANSWER.format(features="מעלית, מחסן"))
    assert result.notes == [ag.LIMIT_REACHED[ag.STEP_CAP] + " " + ag.SHOWN_WITHOUT_EXPLANATION]
    [record] = records(tmp_path)
    again = [("search", "code"), ("route", "code")]
    # Eight steps: understand, search, route, relax, search, route, relax, search. The router would be the ninth.
    assert steps(record) == SEARCHED + DECIDED + again + DECIDED + [("search", "code"), ("limit", "guardrail")]
    assert step_named(record, "limit")["detail"] == {"limit": ag.STEP_CAP, "before": "route"}
    assert record["totals"]["model_requests"] == 3 and explainer.prompts == []
    # The second decision is offered only what is still required, with the counts of the search after the first.
    assert "- elevator" in decider.prompts[0] and "- storage" in decider.prompts[0]
    assert "- elevator" not in decider.prompts[1] and "- storage" in decider.prompts[1]


def test_with_more_steps_the_request_cap_is_what_stops_the_explanation_after_two_relaxations(tmp_path, stats):
    agent, _, explainer, _ = e2_agent(
        tmp_path, stats, NEITHER, [BOTH_REQUIRED], decisions=[relax("elevator"), relax("storage")], max_steps=20
    )
    result = agent.turn("s1", REQUEST)
    assert [card.relaxed for card in result.cards] == [BOTH_MARKS, BOTH_MARKS]
    assert result.notes == [ag.LIMIT_REACHED[rb.TURN_REQUEST_CAP] + " " + ag.SHOWN_WITHOUT_EXPLANATION]
    [record] = records(tmp_path)
    assert step_named(record, "limit")["detail"] == {"limit": rb.TURN_REQUEST_CAP, "before": "explain"}
    assert explainer.prompts == []


def test_a_question_after_a_relaxation_that_found_nothing_is_about_the_request_as_the_renter_gave_it(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, NEITHER, [BOTH_REQUIRED], decisions=[relax("elevator"), ASK])
    result = agent.turn("s1", REQUEST)
    expected = blocking_text(NEITHER, BOTH_REQUIRED)
    assert "מעלית (2 מתוך 2)" in expected  # the elevator is still a requirement in the question
    assert (result.outcome, result.question, result.relaxed) == ("asked", expected, [])
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + DECIDED + [("search", "code"), ("route", "code")] + DECIDED + [("ask_user", "interrupt")]
    assert record["result"]["relaxed"] == []  # nothing relaxed was shown
    assert len(result.funnel) == 6 and result.funnel[-2]["requirement"] == "must_have:elevator"


def test_required_or_preferred_is_read_from_the_request_as_given_not_from_the_search_after_a_relaxation(tmp_path, stats):
    # Each feature alone adds nothing, so neither is asked about. Once the elevator is relaxed the storage alone
    # rules out both listings, but only in a request the renter did not make: the count would not be theirs.
    both_plainly = answer(**THREE_ROOMS, must_have=["elevator", "storage"], strength_not_said=["elevator", "storage"])
    agent, _, _, decider = e2_agent(tmp_path, stats, NEITHER, [both_plainly], decisions=[relax("elevator"), ASK])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question_kind) == ("asked", q.BLOCKING_REQUIREMENT)
    assert result.question == blocking_text(NEITHER, both_plainly)
    assert len(decider.prompts) == 2


def test_a_cap_after_a_relaxation_that_found_nothing_says_what_was_tried(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, NEITHER, [BOTH_REQUIRED], decisions=[relax("elevator")], max_steps=6)
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.cards, result.relaxed) == ("no_results", [], [])
    assert result.notes == [
        ag.NO_RESULTS_ALSO_RELAXED.format(features="מעלית"),
        ag.LIMIT_REACHED[ag.STEP_CAP] + " " + ag.NOTHING_MORE_TRIED,
    ]
    assert step_named(records(tmp_path)[0], "limit")["detail"] == {"limit": ag.STEP_CAP, "before": "relax_or_narrow"}


# --- too many: more than 10 sure matches. The first 3 are shown with a narrowing question (Noa, 2026-12-12) ---


def many(count: int, **given) -> list:
    return [make(f"a{number:02d}", rent=8000 + 10 * number, **given) for number in range(count)]


TOP_THREE = ["a00", "a01", "a02"]


def narrowing_text(listings, understanding, sure: int) -> str:
    """The narrowing question, from a search of the request as the renter gave it."""
    result = s.search(listings, criteria_of(understanding))
    return q.narrowing_question(criteria_of(understanding), sure, 3, result.funnel, result.pool).text


def test_more_than_ten_sure_matches_show_the_first_three_with_a_narrowing_question(tmp_path, stats):
    # Eleven listings meet everything; two more have two rooms, so the number of rooms rules out 2 of the 13.
    listings = many(11) + [make("small1", rooms=2), make("small2", rooms=2)]
    agent, _, explainer, decider = e2_agent(tmp_path, stats, listings, [NOT_SAID], shown=TOP_THREE)

    result = agent.turn("s1", REQUEST)

    expected = narrowing_text(listings, NOT_SAID, sure=11)
    assert "נמצאו 11 דירות" in expected and "שכונה" in expected and "תקציב" not in expected
    assert "מספר החדרים המינימלי (2 מתוך 13 במאגר)" in expected  # the count of the funnel, built in code
    assert (result.outcome, result.question, result.question_kind) == ("answered", expected, q.NARROW)
    assert [card.listing_id for card in result.cards] == TOP_THREE  # shown, not only asked
    assert aw.as_text(result).endswith("\n\n" + expected + "\n")
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + [("relax_or_narrow", "code")] + EXPLAINED
    assert step_named(record, "route")["detail"] == {"decision": ag.RELAX_OR_NARROW, "question": None}
    assert step_named(record, "relax_or_narrow")["detail"] == {"case": "too_many", "sure": 11, "decision": "narrow"}
    assert record["result"]["question"] == {"kind": q.NARROW, "key": q.NARROW}
    assert record["totals"]["model_requests"] == 2  # no model decision: the question is built in code
    assert decider.prompts == [] and len(explainer.prompts) == 1
    assert not rt.needs_review(record)
    assert waiting_at(agent, "s1") == ()  # the conversation does not wait: the listings were shown


def test_the_message_after_a_narrowing_question_is_understood_with_it(tmp_path, stats):
    narrowed = answer(**THREE_ROOMS, neighborhoods=["פלורנטין"])
    agent, understander, _, _ = e2_agent(tmp_path, stats, many(11), [NOT_SAID, narrowed], shown=TOP_THREE)
    first = agent.turn("s1", REQUEST)
    second = agent.turn("s1", "בפלורנטין")
    assert f"{un.ASKED_HEADING}\n{first.question}" in understander.prompts[1]
    assert second.question is not None  # still eleven: the question is shown again, without the kind already given
    assert "שכונה" not in second.question
    assert steps(records(tmp_path)[1]) == SEARCHED + [("relax_or_narrow", "code")] + EXPLAINED


def test_ten_sure_matches_are_not_too_many(tmp_path, stats):
    assert rx.TOO_MANY == 10
    agent, _, _, _ = e2_agent(tmp_path, stats, many(10), [NOT_SAID], shown=TOP_THREE)
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question) == ("answered", None)
    assert steps(records(tmp_path)[0]) == SEARCHED + EXPLAINED


def test_a_listing_that_leaves_a_requirement_open_is_not_counted_as_a_sure_match(tmp_path, stats):
    listings = many(10, features={"elevator": "yes"}) + [
        make(f"open{number}", rent=9000, features={"elevator": "unknown"}) for number in range(3)
    ]
    agent, _, _, _ = e2_agent(tmp_path, stats, listings, [REQUIRED], shown=TOP_THREE)
    result = agent.turn("s1", REQUEST)
    assert result.summary.startswith("דירות שעומדות בכל הדרישות: 10. ")
    assert result.question is None


def test_the_narrowing_question_is_shown_also_when_a_cap_stops_the_explanation(tmp_path, stats):
    agent, _, explainer, _ = e2_agent(tmp_path, stats, many(11), [NOT_SAID], max_requests=2)
    result = agent.turn("s1", REQUEST)
    assert explainer.prompts == [] and len(result.cards) == 3
    assert result.question_kind == q.NARROW
    assert result.notes == [
        ag.LIMIT_REACHED[rb.TURN_REQUEST_CAP] + " " + ag.SHOWN_WITHOUT_EXPLANATION,
        "עוד 8 מתאימות לא הוצגו.",  # 11 sure matches, 3 cards
    ]


def test_the_line_of_what_was_not_shown_comes_before_the_narrowing_question(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, many(11), [NOT_SAID])
    result = agent.turn("s1", REQUEST)
    assert result.notes[-1] == "עוד 8 מתאימות לא הוצגו." and result.question_kind == q.NARROW
    assert aw.as_text(result).endswith("עוד 8 מתאימות לא הוצגו.\n\n" + result.question + "\n")


# --- at most two questions in a row; after that the turn shows what the search found (Noa, 2026-12-12) ---

# "over" is ruled out by the budget alone, "stairs" by the elevator alone. Nothing meets both.
STAIRS_AND_OVER = [make("stairs", rent=8100, vaad=VAAD_300), make("over", rent=8900, vaad=VAAD_300, features={"elevator": "yes"})]
WITH_VAAD = dict(THREE_ROOMS, budget_includes="vaad")
CAP_STEP = ("question_cap", "guardrail")


def numbers_text(listings, understanding) -> str:
    """What the funnel counted for the most blocking requirement, from a search of the request as the renter gave it."""
    result = s.search(listings, criteria_of(understanding))
    return q.blocking_numbers(result.funnel, result.pool)


def test_after_two_questions_in_a_row_a_third_is_not_asked_and_the_empty_result_is_shown_with_the_funnel_numbers(tmp_path, stats):
    assert ag.MAX_QUESTIONS_IN_A_ROW == 2
    required = answer(**WITH_VAAD, must_have=["elevator"])
    understandings = [PLAINLY, answer(**WITH_VAAD, must_have=["elevator"], strength_not_said=["elevator"]), required]
    agent, _, explainer, decider = e2_agent(tmp_path, stats, STAIRS_AND_OVER, understandings, decisions=[ASK])

    first = agent.turn("s1", REQUEST)
    second = agent.turn("s1", "כולל ועד בית")
    third = agent.turn("s1", "חובה")

    assert [(turn.outcome, turn.question_kind) for turn in (first, second)] == [
        ("asked", q.BUDGET_INCLUDES), ("asked", q.MUST_OR_NICE),
    ]
    # The model chose to ask. A third question in a row is not asked: the empty result is shown, with the numbers.
    numbers = numbers_text(STAIRS_AND_OVER, required)
    assert numbers == "הדרישה שחוסמת הכי הרבה: התקציב. דירות שרק היא פוסלת: 1."
    assert (third.outcome, third.question, third.cards) == ("no_results", None, [])
    assert third.notes == [ag.NO_RESULTS, numbers, ag.NO_MORE_QUESTIONS]
    assert aw.as_text(third) == f"{ag.NO_RESULTS}\n\n{numbers}\n\n{ag.NO_MORE_QUESTIONS}\n"
    assert third.funnel[-2]["requirement"] == "max_total_monthly"  # the same numbers are in the answer as data

    record = records(tmp_path)[2]
    assert steps(record) == [ANSWER_RECEIVED] + SEARCHED + DECIDED + [CAP_STEP]
    cap = step_named(record, "question_cap")
    assert cap["detail"] == {"question": "blocking_requirement:max_total_monthly", "in_a_row": 2, "limit": 2}
    assert len(cap["flags"]) == 1
    assert record["outcome"] == "no_results" and record["result"]["question"] is None
    assert record["totals"]["model_requests"] == 2 and explainer.prompts == []
    assert waiting_at(agent, "s1") == ()  # the conversation does not wait for an answer


def test_a_turn_that_shows_its_result_starts_the_count_of_questions_again(tmp_path, stats):
    agent, _, _, _ = e2_agent(
        tmp_path, stats, NO_ELEVATOR, [REQUIRED] * 3, decisions=[ASK] * 3, max_questions_in_a_row=1
    )
    outcomes = [agent.turn("s1", message).outcome for message in (REQUEST, "ומה עוד?", "ועכשיו?")]
    assert outcomes == ["asked", "no_results", "asked"]  # the empty result was shown, so the third turn may ask


def test_a_turn_that_was_not_understood_does_not_start_the_count_again(tmp_path, stats):
    understandings = [REQUIRED, RuntimeError("provider returned 503"), REQUIRED]
    agent, _, _, _ = e2_agent(
        tmp_path, stats, NO_ELEVATOR, understandings, decisions=[ASK] * 2, max_questions_in_a_row=1
    )
    outcomes = [agent.turn("s1", message).outcome for message in (REQUEST, "אפשר בלי", "אפשר בלי")]
    assert outcomes == ["asked", "not_understood", "no_results"]  # nothing was shown in between: still one in a row


def test_a_narrowing_question_comes_with_listings_and_is_not_counted(tmp_path, stats):
    agent, _, _, _ = e2_agent(
        tmp_path, stats, many(11), [NOT_SAID, REQUIRED], shown=TOP_THREE, decisions=[ASK], max_questions_in_a_row=1
    )
    first = agent.turn("s1", REQUEST)
    second = agent.turn("s1", "עם מעלית, חובה")
    assert (first.outcome, first.question_kind) == ("answered", q.NARROW)
    assert (second.outcome, second.question_kind) == ("asked", q.BLOCKING_REQUIREMENT)


def test_the_questions_in_a_row_are_counted_for_each_conversation_apart(tmp_path, stats):
    agent, _, _, _ = e2_agent(
        tmp_path, stats, NO_ELEVATOR, [REQUIRED] * 3, decisions=[ASK] * 3, max_questions_in_a_row=1
    )
    assert agent.turn("s1", REQUEST).outcome == "asked"
    assert agent.turn("s2", REQUEST).outcome == "asked"  # the other conversation was asked nothing yet
    assert agent.turn("s1", "ומה עוד?").outcome == "no_results"


def test_the_budget_question_that_is_not_asked_leaves_the_listings_found_shown(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, BUDGET_LISTINGS, [NOT_SAID], shown=["in"], max_questions_in_a_row=0)
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question, result.notes) == ("answered", None, [])
    assert [card.listing_id for card in result.cards] == ["in"]
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + [CAP_STEP] + EXPLAINED
    assert step_named(record, "route")["detail"] == {"decision": ag.CONTINUE, "question": None}
    assert step_named(record, "question_cap")["detail"] == {"question": q.BUDGET_INCLUDES, "in_a_row": 0, "limit": 0}


def test_the_cap_on_questions_does_not_stop_a_relaxation(tmp_path, stats):
    # Only the caps of steps and requests limit a relaxation (Noa, 2026-12-12). "Required or preferred?" is not
    # asked, and the model still decides: here it relaxes the feature, and the listings are shown marked.
    agent, _, _, decider = e2_agent(
        tmp_path, stats, NO_ELEVATOR, [PLAINLY], shown=["s1", "s2"], decisions=[relax("elevator")], max_questions_in_a_row=0
    )
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question, result.relaxed, result.notes) == ("answered", None, ["elevator"], [])
    [record] = records(tmp_path)
    assert steps(record) == (
        SEARCHED + [("relax_or_narrow", "code"), CAP_STEP] + DECIDED[1:] + [("search", "code"), ("route", "code")] + EXPLAINED
    )
    assert step_named(record, "relax_or_narrow")["detail"]["decision"] == ag.MODEL_DECIDES
    assert step_named(record, "question_cap")["detail"]["question"] == "must_or_nice:elevator"
    assert len(decider.prompts) == 1


def test_with_nothing_to_relax_and_no_question_left_the_empty_result_is_shown_with_no_model_request(tmp_path, stats):
    listings = [make("small", rooms=2)]
    agent, _, _, decider = e2_agent(tmp_path, stats, listings, [NOT_SAID], max_questions_in_a_row=0)
    result = agent.turn("s1", REQUEST)
    numbers = numbers_text(listings, NOT_SAID)
    assert "מספר החדרים המינימלי" in numbers and "דירות שרק היא פוסלת: 1." in numbers
    assert (result.outcome, result.notes) == ("no_results", [ag.NO_RESULTS, numbers, ag.NO_MORE_QUESTIONS])
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + [("relax_or_narrow", "code"), CAP_STEP]
    assert step_named(record, "relax_or_narrow")["detail"]["decision"] == ag.CONTINUE
    assert step_named(record, "question_cap")["detail"]["question"] == "blocking_requirement:rooms_min"
    assert decider.prompts == [] and record["totals"]["model_requests"] == 1


# --- every relaxation question and every narrowing question holds a count of the funnel (Noa, 2026-12-12) ---

TWO_ROOMS_ONLY = [make("small", rooms=2)]
COUNTED = [
    # listings, understanding, the model's decisions, the kind of question, the funnel row, its field, how it is said
    (NO_ELEVATOR, PLAINLY, [], q.MUST_OR_NICE, "must_have:elevator", "added_without_it", "פוסלת: {count}."),
    (NO_ELEVATOR, REQUIRED, [ASK], q.BLOCKING_REQUIREMENT, "must_have:elevator", "added_without_it", "פוסלת: {count}."),
    (TWO_ROOMS_ONLY, REQUIRED, [], q.BLOCKING_REQUIREMENT, "rooms_min", "removed_alone", "({count} מתוך {pool})"),
    (many(11) + TWO_ROOMS_ONLY, NOT_SAID, [], q.NARROW, "rooms_min", "removed_alone", "({count} מתוך {pool} במאגר)"),
]


@pytest.mark.parametrize("listings, understanding, decisions, kind, requirement, field, said_as", COUNTED)
def test_the_count_in_the_question_is_the_one_in_the_funnel_of_the_answer(
    tmp_path, stats, listings, understanding, decisions, kind, requirement, field, said_as
):
    shown = TOP_THREE if kind == q.NARROW else ()
    agent, _, _, _ = e2_agent(tmp_path, stats, listings, [understanding], shown=shown, decisions=decisions)
    result = agent.turn("s1", REQUEST)
    assert result.question_kind == kind
    [row] = [row for row in result.funnel if row["requirement"] == requirement]
    assert row[field] > 0  # a number that says something, not a zero that is in every text
    assert said_as.format(count=row[field], pool=result.pool) in result.question


# --- the graph of e2 ---


def test_the_graph_is_the_pipeline_with_a_loop_through_the_question_and_through_the_relaxation(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, [], [])
    drawn = agent.graph.get_graph()
    action_nodes = {"propose_action", "approve_action", "write_action"}  # their edges: test_agent_actions.py
    assert set(drawn.nodes) == {
        "__start__", "understand", "search", "route", "ask_user", "relax_or_narrow", "explain", "__end__",
    } | action_nodes
    edges = {
        (edge.source, edge.target, edge.conditional) for edge in drawn.edges
        if not {edge.source, edge.target} & action_nodes
    }
    assert edges == {
        ("__start__", "understand", True),  # a message; a visit command goes to propose_action
        ("understand", "search", False),
        ("search", "route", False),
        ("route", "explain", True),
        ("route", "ask_user", True),
        ("route", "relax_or_narrow", True),
        ("relax_or_narrow", "search", True),  # the loop: search again with one feature relaxed
        ("relax_or_narrow", "ask_user", True),
        ("relax_or_narrow", "explain", True),
        ("ask_user", "understand", True),  # the renter's answer is understood like any message, unless it is a command
        ("explain", "__end__", False),
    }
    assert ag.ROUTES == {ag.CONTINUE: "explain", ag.ASK: "ask_user", ag.RELAX_OR_NARROW: "relax_or_narrow"}
    assert ag.RELAX_ROUTES == {ag.RELAX: "search", ag.ASK: "ask_user", ag.CONTINUE: "explain"}


def test_one_relaxation_with_no_retry_fits_under_the_caps_of_a_turn():
    # understand, search, route, relax, search, route, explain: 7 steps. 3 requests when nothing is retried.
    assert ag.MAX_STEPS_PER_TURN == 8 and ag.MAX_MODEL_REQUESTS_PER_TURN == 4
    assert ag.RELAX_MAX_ATTEMPTS == 2
    # After the understanding and one decision without a retry, the explanation still fits with its retry.
    assert 1 + 1 + ag.EXPLAIN_MAX_ATTEMPTS <= ag.MAX_MODEL_REQUESTS_PER_TURN
