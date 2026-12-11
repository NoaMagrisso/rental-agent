"""Unit tests for the agent, stage e2: the questions to the renter and the relaxation. Fake models, no network.

Three fakes play scripted answers, one script per branch (design 9.4): the understanding (the fake
of test_understand.py), the explanation (test_explain.py) and the relaxation decision (test_relax.py).
The listings are made up (the factory of test_explain.py). The tests of the fixed pipeline are in
test_agent.py.
"""

import json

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
        'העלות החודשית הכוללת, 8,900 ש"ח, בתוך התקציב של 9,000 ש"ח (התקציב בלי ועד בית ובלי ארנונה)'
    )
    assert 'ועד בית: 300 ש"ח לחודש, לא בתוך העלות הכוללת' in result.cards[1].lines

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


# --- required or preferred: asked about a feature the renter named plainly, when it alone rules listings out ---

ELEVATOR_LISTINGS = [make("lift", rent=8000, features={"elevator": "yes"}), make("stairs", rent=8100)]
PLAINLY = answer(**THREE_ROOMS, must_have=["elevator"], strength_not_said=["elevator"])
REQUIRED = answer(**THREE_ROOMS, must_have=["elevator"])
PREFERRED = answer(**THREE_ROOMS, nice_to_have=["elevator"])
ELEVATOR_QUESTION = q.MUST_OR_NICE_TEXT.format(feature="מעלית", count=1)


def test_a_feature_named_with_no_word_of_strength_is_asked_about_when_it_alone_rules_a_listing_out(tmp_path, stats):
    agent, _, explainer, _ = e2_agent(tmp_path, stats, ELEVATOR_LISTINGS, [PLAINLY])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question, result.question_kind) == ("asked", ELEVATOR_QUESTION, q.MUST_OR_NICE)
    [record] = records(tmp_path)
    assert steps(record) == SEARCHED + [("ask_user", "interrupt")]
    assert record["result"]["question"] == {"kind": q.MUST_OR_NICE, "key": "must_or_nice:elevator"}
    assert record["totals"]["model_requests"] == 1 and explainer.prompts == []


def test_an_answer_that_the_feature_is_only_preferred_brings_the_listing_without_it(tmp_path, stats):
    agent, understander, _, _ = e2_agent(tmp_path, stats, ELEVATOR_LISTINGS, [PLAINLY, PREFERRED], shown=["lift", "stairs"])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "עדיף")
    assert result.outcome == "answered"
    assert [card.listing_id for card in result.cards] == ["lift", "stairs"]  # the one with the elevator first
    assert result.cards[0].meets[-1] == "העדפות שמתקיימות: מעלית"
    assert f"{un.ASKED_HEADING}\n{ELEVATOR_QUESTION}" in understander.prompts[1]


def test_an_answer_that_the_feature_is_required_keeps_it_a_requirement_and_it_is_not_asked_again(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, ELEVATOR_LISTINGS, [PLAINLY, REQUIRED], shown=["lift"])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "חובה")
    assert (result.outcome, result.question) == ("answered", None)
    assert [card.listing_id for card in result.cards] == ["lift"]


def test_a_feature_stays_a_requirement_while_the_question_about_it_waits(tmp_path, stats):
    # The model answered again that the strength was not said. The question was asked once; nothing is relaxed.
    agent, _, _, _ = e2_agent(tmp_path, stats, ELEVATOR_LISTINGS, [PLAINLY, PLAINLY], shown=["lift"])
    agent.turn("s1", REQUEST)
    result = agent.turn("s1", "לא יודעת")
    assert (result.outcome, result.question) == ("answered", None)
    assert [card.listing_id for card in result.cards] == ["lift"]
    assert result.understood["criteria"]["must_have"] == ["elevator"]


def test_a_feature_the_renter_called_required_is_not_asked_about(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, ELEVATOR_LISTINGS, [REQUIRED], shown=["lift"])
    assert agent.turn("s1", REQUEST).outcome == "answered"


def test_a_term_of_the_rental_is_never_asked_about_as_required_or_preferred(tmp_path, stats):
    # Pets allowed is not in the closed list (Noa, 2026-12-12): it stays a requirement, with no question.
    listings = [make("pets", terms={"pets_allowed": "yes"}), make("none", rent=8100, terms={"pets_allowed": "no"})]
    plainly = answer(**THREE_ROOMS, must_have=["pets_allowed"], strength_not_said=["pets_allowed"])
    agent, _, _, _ = e2_agent(tmp_path, stats, listings, [plainly], shown=["pets"])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.question) == ("answered", None)
    assert [card.listing_id for card in result.cards] == ["pets"]


def test_the_budget_is_asked_about_first_and_the_feature_in_the_turn_of_the_answer(tmp_path, stats):
    listings = [
        make("lift", rent=8000, vaad=VAAD_300, features={"elevator": "yes"}),
        make("stairs", rent=8100, vaad=VAAD_300),
        make("over", rent=8900, vaad=VAAD_300, features={"elevator": "yes"}),
    ]
    with_vaad = dict(THREE_ROOMS, budget_includes="vaad")
    understandings = [
        PLAINLY,
        answer(**with_vaad, must_have=["elevator"], strength_not_said=["elevator"]),
        answer(**with_vaad, must_have=["elevator"]),
    ]
    agent, _, _, _ = e2_agent(tmp_path, stats, listings, understandings, shown=["lift"])

    first = agent.turn("s1", REQUEST)
    second = agent.turn("s1", "כולל ועד בית")
    third = agent.turn("s1", "חובה")

    assert (first.outcome, first.question_kind) == ("asked", q.BUDGET_INCLUDES)
    assert (second.outcome, second.question_kind) == ("asked", q.MUST_OR_NICE)  # one question in a turn
    assert third.outcome == "answered" and [card.listing_id for card in third.cards] == ["lift"]
    _, asked_again, answered = records(tmp_path)
    assert steps(asked_again) == [ANSWER_RECEIVED] + SEARCHED + [("ask_user", "interrupt")]
    assert steps(answered) == [ANSWER_RECEIVED] + SEARCHED + EXPLAINED
    assert [record["totals"]["model_requests"] for record in records(tmp_path)] == [1, 1, 2]


# --- nothing found: relax one feature of the closed list for this answer, or ask (Noa, 2026-12-12) ---

NO_ELEVATOR = [make("s1", rent=8000), make("s2", rent=8100)]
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


def test_more_than_ten_sure_matches_show_the_first_three_with_a_narrowing_question(tmp_path, stats):
    agent, _, explainer, decider = e2_agent(tmp_path, stats, many(11), [NOT_SAID], shown=TOP_THREE)

    result = agent.turn("s1", REQUEST)

    expected = q.narrowing_question(criteria_of(NOT_SAID), sure=11, shown=3).text
    assert "נמצאו 11 דירות" in expected and "שכונה" in expected and "תקציב" not in expected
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
    assert result.notes == [ag.LIMIT_REACHED[rb.TURN_REQUEST_CAP] + " " + ag.SHOWN_WITHOUT_EXPLANATION]


# --- the graph of e2 ---


def test_the_graph_is_the_pipeline_with_a_loop_through_the_question_and_through_the_relaxation(tmp_path, stats):
    agent, _, _, _ = e2_agent(tmp_path, stats, [], [])
    drawn = agent.graph.get_graph()
    assert set(drawn.nodes) == {
        "__start__", "understand", "search", "route", "ask_user", "relax_or_narrow", "explain", "__end__",
    }
    edges = {(edge.source, edge.target, edge.conditional) for edge in drawn.edges}
    assert edges == {
        ("__start__", "understand", False),
        ("understand", "search", False),
        ("search", "route", False),
        ("route", "explain", True),
        ("route", "ask_user", True),
        ("route", "relax_or_narrow", True),
        ("relax_or_narrow", "search", True),  # the loop: search again with one feature relaxed
        ("relax_or_narrow", "ask_user", True),
        ("relax_or_narrow", "explain", True),
        ("ask_user", "understand", False),  # the renter's answer is understood like any message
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
