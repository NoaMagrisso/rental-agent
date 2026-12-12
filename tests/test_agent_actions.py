"""Unit tests for the agent's one action: a visit as a local calendar file, behind the renter's approval.

Fake models, no network and no subprocess. The tools are the real rules of tool_client.ToolClient over a
connection that runs visit_event itself in this process (LocalConnection), writing into a temporary
directory. So the approval, the hash that ties a write to its preview and the refusals are the real ones;
only the transport is replaced. The transport has tests of its own (test_tool_client_mcp.py), and the last
test here runs one conversation through the MCP SDK and the real server, connected in memory.
"""

import inspect

import pytest

import actions as ac
import agent as ag
import answer as aw
import questions as q
import request_budget as rb
import review_traces as rt
import tool_client as tc
import understand as un
import visit_event as ve
from test_agent import LOCATIONS, REQUEST, THREE_ROOMS, TODAY, agent_of, records, step_named, steps
from test_agent_e2 import ANSWER_RECEIVED, EXPLAINED, SEARCHED, waiting_at
from test_explain import FakeExplainer, make
from test_understand import FakeUnderstander, answer, stats  # noqa: F401  (stats is a fixture)

LISTINGS = [make("gen-0001", rent=8000), make("gen-0002", rent=8100)]
FOUND = answer(**THREE_ROOMS)
COMMAND = "ביקור 2 2026-12-20 18:00"
REQUESTED = ve.VisitRequest(listing_id="gen-0002", day="2026-12-20", start="18:00", duration_minutes=30)
FILE = "visit_gen-0002_2026-12-20_1800.ics"
LABEL = f"visits/{FILE}"
ACTION = {"tool": ve.CREATE_TOOL, "file": LABEL}

PROPOSED = [
    ("propose_action", "code"),
    (ve.PREVIEW_TOOL, "tool"),
    ("check_preview", "guardrail"),
    ("approve_action", "interrupt"),
]
APPROVAL = ("approval", "guardrail")
NOTHING_WRITTEN = "שום קובץ לא נכתב."
UNAVAILABLE = f"{ac.TOOLS_UNAVAILABLE} {NOTHING_WRITTEN}"


class LocalConnection:
    """The two tools of the server with no MCP: visit_event itself. Records the calls, and can be told to fail."""

    server = ("local", "1")

    def __init__(self, listings, directory, today=TODAY):
        self.by_id = {listing.listing_id: listing for listing in listings}
        self.directory = directory
        self.today = today
        self.calls: list[str] = []
        self.fail: dict[str, Exception] = {}  # the name of a tool -> what calling it raises

    def call(self, name: str, arguments: dict, timeout: float) -> tc.RawAnswer:
        self.calls.append(name)
        if name in self.fail:
            raise self.fail[name]
        request = ve.VisitRequest(**arguments["request"])
        try:
            if name == ve.PREVIEW_TOOL:
                made = ve.preview(request, self.by_id, LOCATIONS, self.today, self.directory)
            else:
                made = ve.write(request, arguments["approved_sha256"], self.by_id, LOCATIONS, self.today, self.directory)
        except ve.VisitRefused as refused:
            return tc.RawAnswer(True, None, tc.REFUSAL_PREFIX.format(tool=name) + refused.reason)
        return tc.RawAnswer(False, made.model_dump(mode="json"), "")

    def close(self) -> None:
        pass


def visiting_agent(tmp_path, stats, understandings=(FOUND,), listings=LISTINGS, server_listings=None, **options):
    """An agent with the two fake models and the local tools. One understanding is scripted for each search turn."""
    connection = LocalConnection(listings if server_listings is None else server_listings, tmp_path / "visits")
    understander = FakeUnderstander(stats, *understandings)
    explainer = FakeExplainer(stats, {listing.listing_id: "" for listing in listings})
    agent = agent_of(tmp_path, listings, understander, explainer, stats, tools=tc.ToolClient(connection), **options)
    return agent, understander, connection


def searched(agent: ag.Agent, session_id: str = "s1") -> None:
    """The turn before a visit: a search that shows the two listings, gen-0001 first."""
    shown = agent.turn(session_id, REQUEST)
    assert [card.listing_id for card in shown.cards] == ["gen-0001", "gen-0002"]


def proposed(tmp_path, stats, **options):
    """An agent whose conversation s1 waits for the approval of a visit to card 2."""
    agent, understander, connection = visiting_agent(tmp_path, stats, **options)
    searched(agent)
    assert agent.turn("s1", COMMAND).outcome == ag.APPROVAL_ASKED
    return agent, understander, connection


def waiting_action(agent: ag.Agent, session_id: str = "s1"):
    """The action the conversation keeps for an approval, as the graph state holds it. None = none."""
    return agent.graph.get_state({"configurable": {"thread_id": session_id}}).values.get("action")


def written(tmp_path) -> list[str]:
    directory = tmp_path / "visits"
    return sorted(path.name for path in directory.iterdir()) if directory.exists() else []


def preview_of(request: ve.VisitRequest = REQUESTED) -> ve.VisitPreview:
    return ve.preview(request, {listing.listing_id: listing for listing in LISTINGS}, LOCATIONS, TODAY)


# --- the command leads to a question, and nothing is written ---


def test_a_visit_command_asks_for_approval_and_writes_nothing(tmp_path, stats):
    agent, understander, connection = visiting_agent(tmp_path, stats)
    searched(agent)
    requests_before = stats["api_calls"]

    result = agent.turn("s1", COMMAND)

    expected = ac.approval_text(ac.VisitCommand(2, REQUESTED), LISTINGS[1], preview_of(), "visits")
    assert (result.outcome, result.question, result.question_kind) == (ag.APPROVAL_ASKED, expected, ac.APPROVE_VISIT)
    assert (result.summary, result.cards, result.notes) == (None, [], [])
    assert aw.as_text(result) == expected + "\n"  # the question is the whole answer
    assert LABEL in expected and "ויטל, פלורנטין, תל אביב" in expected and "DTSTART:20261220T180000" in expected
    assert written(tmp_path) == []
    assert connection.calls == [ve.PREVIEW_TOOL]

    # A command is read in code: no model was asked, and the turn cost no request.
    assert stats["api_calls"] == requests_before and len(understander.prompts) == 1
    record = records(tmp_path)[1]
    assert steps(record) == PROPOSED
    assert record["outcome"] == ag.APPROVAL_ASKED and record["totals"]["model_requests"] == 0
    assert record["result"]["action"] is None  # nothing was done yet: the approval step holds the file that waits
    assert step_named(record, "approve_action")["detail"]["file"] == LABEL
    assert record["result"]["shown_text"] == expected + "\n"
    assert not rt.needs_review(record)  # asking for an approval is an ordinary way for a turn to end
    assert waiting_at(agent, "s1") == ("approve_action",)  # a real LangGraph interrupt
    # What waits is plain data: the write tool, and its arguments exactly as they will be sent.
    waiting = waiting_action(agent)
    assert (waiting["tool"], waiting["file"], waiting["text"]) == (ve.CREATE_TOOL, LABEL, expected)
    assert waiting["arguments"] == {"request": REQUESTED.model_dump(mode="json"), "approved_sha256": preview_of().sha256}


def test_the_visit_is_to_the_listing_of_the_card_with_its_own_address(tmp_path, stats):
    # Two listings at two addresses: the preview is compared with the listing of card 2, and its address is shown.
    listings = [make("gen-0001", rent=8000, neighborhood="יפו", street="יפת"), make("gen-0002", rent=8100)]
    agent, _, _ = visiting_agent(tmp_path, stats, listings=listings)
    searched(agent)

    result = agent.turn("s1", COMMAND)

    assert result.outcome == ag.APPROVAL_ASKED
    assert "- דירה 2 ברשימה: ויטל, פלורנטין, תל אביב\n" in result.question
    assert "LOCATION:ויטל\\, פלורנטין\\, תל אביב\n" in result.question
    assert "יפת" not in result.question


def test_the_steps_of_a_proposal_are_logged_with_what_was_sent_and_what_came_back(tmp_path, stats):
    proposed(tmp_path, stats)
    record = records(tmp_path)[1]
    assert step_named(record, "propose_action")["detail"] == {
        "card": 2, "listing_id": "gen-0002", "refusal": None, "shown": 2,
    }
    call = step_named(record, ve.PREVIEW_TOOL)["detail"]
    assert call["arguments"] == {"request": REQUESTED.model_dump(mode="json")}
    assert (call["tool"], call["writes"], call["sent"], call["outcome"]) == (ve.PREVIEW_TOOL, False, True, tc.OK)
    assert call["result_sha256"] and call["server"] == ["local", "1"]
    assert step_named(record, "check_preview")["detail"] == {"as_expected": True}
    assert step_named(record, "approve_action")["detail"] == {
        "kind": ac.APPROVE_VISIT, "tool": ve.CREATE_TOOL, "file": LABEL, "preview_sha256": preview_of().sha256,
    }


# --- the three replies ---


def test_the_approving_word_writes_exactly_the_file_that_was_shown(tmp_path, stats):
    agent, understander, connection = proposed(tmp_path, stats)
    requests_before = stats["api_calls"]

    result = agent.turn("s1", "כן")

    assert result.outcome == ag.ACTION_DONE
    assert aw.as_text(result) == ac.DONE.format(file=LABEL) + "\n"
    assert written(tmp_path) == [FILE]
    assert (tmp_path / "visits" / FILE).read_bytes() == preview_of().ics.encode("utf-8")
    assert connection.calls == [ve.PREVIEW_TOOL, ve.CREATE_TOOL]
    assert stats["api_calls"] == requests_before and len(understander.prompts) == 1

    record = records(tmp_path)[2]
    assert steps(record) == [APPROVAL, (ve.CREATE_TOOL, "tool")]
    approval = step_named(record, "approval")["detail"]
    assert (approval["decision"], approval["tool"]) == ("approved", ve.CREATE_TOOL)
    call = step_named(record, ve.CREATE_TOOL)["detail"]
    assert call["arguments"] == {"request": REQUESTED.model_dump(mode="json"), "approved_sha256": preview_of().sha256}
    assert (call["writes"], call["sent"], call["outcome"]) == (True, True, tc.OK)
    assert approval["arguments_sha256"] == tc.Approval(ve.CREATE_TOOL, ve.CreateArguments(**call["arguments"])).arguments_sha256
    assert record["outcome"] == ag.ACTION_DONE and record["result"]["action"] == ACTION
    assert record["totals"]["model_requests"] == 0
    assert not rt.needs_review(record)
    assert waiting_at(agent, "s1") == () and waiting_action(agent) is None


def test_the_declining_word_cancels_and_the_turn_ends(tmp_path, stats):
    agent, understander, connection = proposed(tmp_path, stats)

    result = agent.turn("s1", "לא")

    assert result.outcome == ag.ACTION_CANCELLED
    assert aw.as_text(result) == ac.CANCELLED + "\n"
    assert written(tmp_path) == [] and connection.calls == [ve.PREVIEW_TOOL]
    assert len(understander.prompts) == 1  # the word is not sent to the model
    record = records(tmp_path)[2]
    assert steps(record) == [APPROVAL]
    assert step_named(record, "approval")["detail"] == {"decision": "declined", "tool": ve.CREATE_TOOL}
    assert record["result"]["action"] is None  # cancelled: nothing was done, so the log does not say it was
    assert not rt.needs_review(record)
    assert waiting_at(agent, "s1") == () and waiting_action(agent) is None


def test_any_other_reply_cancels_and_is_then_read_as_an_ordinary_message(tmp_path, stats):
    agent, understander, connection = proposed(tmp_path, stats, understandings=[FOUND, FOUND])

    result = agent.turn("s1", "רגע, ומה עם מרפסת?")

    assert result.outcome == "answered"
    assert [card.listing_id for card in result.cards] == ["gen-0001", "gen-0002"]
    # The renter is told first that the visit was not approved, and then gets the answer to the message.
    assert result.summary == f"{ac.NOT_APPROVED_BEFORE} דירות שעומדות בכל הדרישות: 2. מוצגות לפי הדירוג: 2."
    assert written(tmp_path) == [] and connection.calls == [ve.PREVIEW_TOOL]
    assert len(understander.prompts) == 2 and "רגע, ומה עם מרפסת?" in understander.prompts[1]

    record = records(tmp_path)[2]
    assert steps(record) == [APPROVAL] + SEARCHED + EXPLAINED
    assert step_named(record, "approval")["detail"] == {"decision": "other", "tool": ve.CREATE_TOOL}
    assert record["result"]["action"] is None  # the turn ended as a search
    assert waiting_at(agent, "s1") == () and waiting_action(agent) is None

    # The approval is gone: the approving word is now a message like any other, and nothing is written.
    understander.answers.append(RuntimeError("the model failed"))
    assert agent.turn("s1", "כן").outcome == "not_understood"
    assert written(tmp_path) == [] and connection.calls == [ve.PREVIEW_TOOL]


@pytest.mark.parametrize("reply", ["כן.", "כן, תודה", "כן כן", "yes", "בטח", "אשר", "approved"])
def test_a_reply_that_is_almost_the_approving_word_writes_nothing(tmp_path, stats, reply):
    agent, understander, connection = proposed(tmp_path, stats, understandings=[FOUND, FOUND])
    result = agent.turn("s1", reply)
    assert result.outcome == "answered" and result.summary.startswith(ac.NOT_APPROVED_BEFORE)
    assert written(tmp_path) == [] and ve.CREATE_TOOL not in connection.calls
    assert waiting_at(agent, "s1") == ()


def test_another_visit_command_as_the_reply_replaces_the_one_that_waited(tmp_path, stats):
    agent, _, connection = proposed(tmp_path, stats)

    result = agent.turn("s1", "ביקור 1 2026-12-21 09:15 60")

    later = ve.VisitRequest(listing_id="gen-0001", day="2026-12-21", start="09:15", duration_minutes=60)
    assert result.outcome == ag.APPROVAL_ASKED
    assert result.summary == ac.NOT_APPROVED_BEFORE
    assert result.question == ac.approval_text(ac.VisitCommand(1, later), LISTINGS[0], preview_of(later), "visits")
    assert steps(records(tmp_path)[2]) == [APPROVAL] + PROPOSED
    assert written(tmp_path) == []

    assert agent.turn("s1", "כן").outcome == ag.ACTION_DONE
    assert written(tmp_path) == ["visit_gen-0001_2026-12-21_0915.ics"]  # only the visit that was approved
    assert connection.calls == [ve.PREVIEW_TOOL, ve.PREVIEW_TOOL, ve.CREATE_TOOL]


def test_an_approval_is_used_once(tmp_path, stats):
    agent, understander, connection = proposed(tmp_path, stats)
    agent.turn("s1", "כן")
    understander.answers.append(RuntimeError("the model failed"))

    again = agent.turn("s1", "כן")  # nothing waits for it: an ordinary message, sent to the model

    assert again.outcome == "not_understood" and len(understander.prompts) == 2
    assert connection.calls == [ve.PREVIEW_TOOL, ve.CREATE_TOOL]
    assert written(tmp_path) == [FILE]


def test_the_agent_makes_an_approval_in_one_place_only():
    # Guardrail 3: the only approval is the one made of the renter's reply, in approve_action.
    assert inspect.getsource(ag).count("tc.Approval(") == 1
    assert "tc.Approval(" in inspect.getsource(ag.Agent._approve_action)


def test_a_message_that_is_too_long_leaves_the_approval_waiting(tmp_path, stats):
    agent, _, connection = proposed(tmp_path, stats)
    assert agent.turn("s1", "כן " + "ב" * 1000).outcome == "message_too_long"
    assert waiting_at(agent, "s1") == ("approve_action",) and written(tmp_path) == []
    assert records(tmp_path)[2]["result"]["action"] is None  # every line of the log holds the key
    assert agent.turn("s1", "כן").outcome == ag.ACTION_DONE
    assert written(tmp_path) == [FILE]


# --- a command that is refused before any tool is called ---


def refused(result: aw.Answer, reason: str, **values) -> bool:
    return result.outcome == ag.ACTION_REFUSED and aw.as_text(result) == ac.refusal_text(reason, **values) + "\n"


def test_a_command_before_any_listing_was_shown_is_refused_with_no_model_and_no_tool(tmp_path, stats):
    agent, understander, connection = visiting_agent(tmp_path, stats)

    result = agent.turn("s1", COMMAND)

    assert refused(result, ac.NO_CARDS)
    assert understander.prompts == [] and connection.calls == [] and stats["api_calls"] == 0
    [record] = records(tmp_path)
    assert steps(record) == [("propose_action", "code")]
    assert step_named(record, "propose_action")["detail"] == {
        "card": None, "listing_id": None, "refusal": ac.NO_CARDS, "shown": 0,
    }
    assert record["outcome"] == ag.ACTION_REFUSED and record["result"]["action"] is None
    assert rt.needs_review(record)
    assert waiting_at(agent, "s1") == ()


@pytest.mark.parametrize(
    "command, reason",
    [
        ("ביקור", ac.BAD_FORM),
        ("ביקור בדירה השנייה מחר בשש", ac.BAD_FORM),
        ("ביקור 3 2026-12-20 18:00", ac.NO_SUCH_CARD),
        ("ביקור 0 2026-12-20 18:00", ac.NO_SUCH_CARD),
        ("ביקור 2 2026-12-20 18:10", ac.BAD_REQUEST),
        ("ביקור 2 2026-02-30 18:00", ac.BAD_REQUEST),
    ],
)
def test_a_command_that_cannot_be_read_is_refused_in_words_and_never_sent_to_the_model(tmp_path, stats, command, reason):
    agent, understander, connection = visiting_agent(tmp_path, stats)
    searched(agent)

    result = agent.turn("s1", command)

    assert refused(result, reason, shown=2)
    assert len(understander.prompts) == 1 and connection.calls == []
    assert waiting_at(agent, "s1") == () and written(tmp_path) == []


def test_the_card_number_is_of_the_last_answer_that_showed_cards(tmp_path, stats):
    only_first = answer(**{**THREE_ROOMS, "max_total_monthly": 8050}, budget_includes="rent_only")
    agent, understander, _ = visiting_agent(tmp_path, stats, understandings=[FOUND, only_first])
    searched(agent)
    assert [card.listing_id for card in agent.turn("s1", "עד 8,050").cards] == ["gen-0001"]

    assert refused(agent.turn("s1", COMMAND), ac.NO_SUCH_CARD, shown=1)  # card 2 was of the answer before

    # A turn that showed no card changes nothing: the list is still the last one that was shown.
    understander.answers.append(RuntimeError("the model failed"))
    assert agent.turn("s1", "משהו").outcome == "not_understood"
    result = agent.turn("s1", "ביקור 1 2026-12-20 18:00")
    assert result.outcome == ag.APPROVAL_ASKED and "visit_gen-0001_2026-12-20_1800.ics" in result.question


def test_the_cards_of_one_conversation_are_not_the_cards_of_another(tmp_path, stats):
    agent, _, connection = visiting_agent(tmp_path, stats)
    searched(agent, "s1")
    assert refused(agent.turn("s2", COMMAND), ac.NO_CARDS)
    assert connection.calls == []


# --- the tool refuses ---


def test_a_refusal_of_the_tool_is_told_in_words_and_no_approval_is_asked(tmp_path, stats):
    agent, _, connection = visiting_agent(tmp_path, stats)
    searched(agent)

    result = agent.turn("s1", "ביקור 2 2026-12-10 18:00")  # the day before TODAY

    assert refused(result, ve.DATE_IN_PAST)
    record = records(tmp_path)[1]
    assert steps(record) == [("propose_action", "code"), (ve.PREVIEW_TOOL, "tool")]
    call = step_named(record, ve.PREVIEW_TOOL)
    assert (call["detail"]["outcome"], call["detail"]["refusal"]) == (tc.REFUSED, ve.DATE_IN_PAST)
    assert call["flags"] == []  # a refusal is an answer, not a failure
    assert waiting_at(agent, "s1") == () and written(tmp_path) == []


def test_a_second_visit_at_the_same_start_is_refused_and_the_file_is_not_touched(tmp_path, stats):
    agent, _, _ = proposed(tmp_path, stats)
    agent.turn("s1", "כן")
    before = (tmp_path / "visits" / FILE).read_bytes()

    result = agent.turn("s1", COMMAND + " 60")

    assert refused(result, ve.FILE_EXISTS, file=LABEL)
    assert (tmp_path / "visits" / FILE).read_bytes() == before


def test_a_file_made_between_the_question_and_the_approval_is_not_overwritten(tmp_path, stats):
    agent, _, _ = proposed(tmp_path, stats)
    (tmp_path / "visits").mkdir()
    (tmp_path / "visits" / FILE).write_bytes(b"someone else's file")

    result = agent.turn("s1", "כן")

    assert refused(result, ve.FILE_EXISTS, file=LABEL)
    assert (tmp_path / "visits" / FILE).read_bytes() == b"someone else's file"
    record = records(tmp_path)[2]
    assert record["result"]["action"] is None  # the tool refused: no file was written
    assert steps(record) == [APPROVAL, (ve.CREATE_TOOL, "tool")]
    assert record["outcome"] == ag.ACTION_REFUSED and rt.needs_review(record)


def test_an_approval_given_on_another_day_writes_nothing(tmp_path, stats):
    # The text of the file holds the day it was made, so the text of tomorrow is not the text that was approved.
    agent, _, connection = proposed(tmp_path, stats)
    connection.today = TODAY.replace(day=TODAY.day + 1)

    result = agent.turn("s1", "כן")

    assert refused(result, ve.NOT_AS_PREVIEWED)
    assert written(tmp_path) == []


# --- the tool fails ---


def test_an_agent_with_no_tools_says_so_and_goes_on_searching(tmp_path, stats):
    understander = FakeUnderstander(stats, FOUND, FOUND)
    explainer = FakeExplainer(stats, {listing.listing_id: "" for listing in LISTINGS})
    agent = agent_of(tmp_path, LISTINGS, understander, explainer, stats)  # tools: none
    searched(agent)

    result = agent.turn("s1", COMMAND)

    assert result.outcome == ag.TOOL_FAILED and aw.as_text(result) == UNAVAILABLE + "\n"
    record = records(tmp_path)[1]
    assert steps(record) == [("propose_action", "code"), (ve.PREVIEW_TOOL, "tool")]
    call = step_named(record, ve.PREVIEW_TOOL)
    assert (call["detail"]["outcome"], call["detail"]["sent"]) == (tc.SERVER_DOWN, False)
    assert call["flags"] == [f"the tool call failed: {tc.SERVER_DOWN}"]
    assert rt.needs_review(record)
    assert waiting_at(agent, "s1") == ()
    searched(agent)  # the search does not need the tools


@pytest.mark.parametrize("failure", [tc.ToolTimeout(), tc.ServerDown("gone"), tc.BadAnswer("not MCP")])
def test_a_preview_that_fails_ends_the_turn_and_nothing_was_written(tmp_path, stats, failure):
    agent, _, connection = visiting_agent(tmp_path, stats)
    searched(agent)
    connection.fail[ve.PREVIEW_TOOL] = failure

    result = agent.turn("s1", COMMAND)

    assert result.outcome == ag.TOOL_FAILED and aw.as_text(result) == UNAVAILABLE + "\n"
    assert connection.calls == [ve.PREVIEW_TOOL]  # one call, no retry
    assert waiting_at(agent, "s1") == () and written(tmp_path) == []


@pytest.mark.parametrize("failure", [tc.ToolTimeout(), tc.ServerDown("gone")])
def test_after_a_write_that_did_not_answer_the_renter_is_told_it_is_not_known_and_nothing_is_tried_again(tmp_path, stats, failure):
    agent, understander, connection = proposed(tmp_path, stats)
    connection.fail[ve.CREATE_TOOL] = failure

    result = agent.turn("s1", "כן")

    assert result.outcome == ag.TOOL_FAILED
    assert aw.as_text(result) == ac.WRITE_UNKNOWN.format(file=LABEL) + "\n"
    assert connection.calls == [ve.PREVIEW_TOOL, ve.CREATE_TOOL]  # one write, no retry
    record = records(tmp_path)[2]
    assert step_named(record, ve.CREATE_TOOL)["flags"] and rt.needs_review(record)
    assert record["result"]["action"] is None  # not known whether it was written: the log does not claim it
    assert waiting_at(agent, "s1") == ()

    # The approval was spent by that one attempt: a second approving word is an ordinary message.
    understander.answers.append(RuntimeError("the model failed"))
    assert agent.turn("s1", "כן").outcome == "not_understood"
    assert connection.calls == [ve.PREVIEW_TOOL, ve.CREATE_TOOL]


def test_a_preview_that_is_not_of_the_listing_the_agent_showed_is_never_shown(tmp_path, stats):
    # The server holds another address under the same id. Its text passes every check a client can make
    # without the listing; the agent has the listing it showed, and compares.
    elsewhere = [LISTINGS[0], make("gen-0002", rent=8100, neighborhood="יפו", street="יפת")]
    agent, _, connection = visiting_agent(tmp_path, stats, server_listings=elsewhere)
    searched(agent)

    result = agent.turn("s1", COMMAND)

    assert result.outcome == ag.TOOL_FAILED and aw.as_text(result) == UNAVAILABLE + "\n"
    assert "יפת" not in aw.as_text(result)
    record = records(tmp_path)[1]
    assert steps(record) == [("propose_action", "code"), (ve.PREVIEW_TOOL, "tool"), ("check_preview", "guardrail")]
    assert step_named(record, ve.PREVIEW_TOOL)["detail"]["outcome"] == tc.OK
    check = step_named(record, "check_preview")
    assert check["detail"] == {"as_expected": False} and len(check["flags"]) == 1
    assert rt.needs_review(record)
    assert waiting_at(agent, "s1") == () and written(tmp_path) == []


# --- the caps ---


def test_the_cap_on_tool_calls_stops_the_turn_before_the_tool(tmp_path, stats):
    agent, _, connection = visiting_agent(tmp_path, stats, max_tool_calls=0)
    searched(agent)

    result = agent.turn("s1", COMMAND)

    assert result.outcome == "limit_reached"
    assert aw.as_text(result) == f"{ag.LIMIT_REACHED[rb.TOOL_CALL_CAP]} {NOTHING_WRITTEN}\n"
    assert connection.calls == []
    record = records(tmp_path)[1]
    assert steps(record) == [("propose_action", "code"), ("limit", "guardrail")]
    assert step_named(record, "limit")["detail"] == {"limit": rb.TOOL_CALL_CAP, "before": ve.PREVIEW_TOOL}
    assert waiting_at(agent, "s1") == ()


def test_the_cap_on_tool_calls_in_the_turn_of_the_approval_writes_nothing_and_drops_the_visit(tmp_path, stats):
    agent, _, connection = proposed(tmp_path, stats)
    agent._max_tool_calls = 0

    result = agent.turn("s1", "כן")

    assert result.outcome == "limit_reached"
    assert aw.as_text(result) == f"{ag.LIMIT_REACHED[rb.TOOL_CALL_CAP]} {NOTHING_WRITTEN}\n"
    assert written(tmp_path) == [] and connection.calls == [ve.PREVIEW_TOOL]
    record = records(tmp_path)[2]
    assert steps(record) == [APPROVAL, ("limit", "guardrail")]
    assert step_named(record, "limit")["detail"] == {"limit": rb.TOOL_CALL_CAP, "before": ve.CREATE_TOOL}
    assert waiting_at(agent, "s1") == () and waiting_action(agent) is None


def test_the_default_cap_is_four_tool_calls_a_turn():
    assert ag.MAX_TOOL_CALLS_PER_TURN == 4
    assert inspect.signature(ag.Agent.__init__).parameters["max_tool_calls"].default == 4


def test_the_step_cap_before_the_proposal_says_that_nothing_was_written(tmp_path, stats):
    agent, _, connection = visiting_agent(tmp_path, stats)
    searched(agent)
    agent._max_steps = 0

    result = agent.turn("s1", COMMAND)

    assert result.outcome == "limit_reached"
    assert aw.as_text(result) == f"{ag.LIMIT_REACHED[ag.STEP_CAP]} {NOTHING_WRITTEN}\n"
    assert connection.calls == [] and waiting_at(agent, "s1") == ()


def test_the_step_cap_in_the_turn_of_the_approval_writes_nothing_and_drops_the_visit(tmp_path, stats):
    agent, understander, connection = proposed(tmp_path, stats)
    agent._max_steps = 0

    result = agent.turn("s1", "כן")

    assert result.outcome == "limit_reached"
    assert aw.as_text(result) == f"{ag.LIMIT_REACHED[ag.STEP_CAP]} {NOTHING_WRITTEN}\n"
    assert written(tmp_path) == [] and connection.calls == [ve.PREVIEW_TOOL]
    assert waiting_at(agent, "s1") == () and waiting_action(agent) is None
    # Nothing is left to approve in a later turn.
    agent._max_steps = ag.MAX_STEPS_PER_TURN
    understander.answers.append(RuntimeError("the model failed"))
    assert agent.turn("s1", "כן").outcome == "not_understood"
    assert written(tmp_path) == []


def test_a_turn_of_an_action_does_not_count_as_a_question_in_a_row(tmp_path, stats):
    agent, _, _ = proposed(tmp_path, stats)
    assert agent._asked_in_a_row.get("s1", 0) == 0
    agent.turn("s1", "לא")
    assert agent._asked_in_a_row.get("s1", 0) == 0


# --- a command while a question of the agent waits ---


def test_a_command_as_the_reply_to_a_question_is_carried_out_and_the_question_can_still_be_answered(tmp_path, stats):
    vaad = {"status": "extra", "amount": 300}
    listings = [make("gen-0001", rent=8000, vaad=vaad), make("gen-0002", rent=8900, vaad=vaad)]
    rent_only = answer(**THREE_ROOMS, budget_includes="rent_only")
    agent, understander, connection = visiting_agent(tmp_path, stats, [rent_only, FOUND, rent_only], listings=listings)
    searched(agent)
    asked = agent.turn("s1", "ובעצם עד 9,000 בסך הכול")  # the cover of the budget is not said any more
    assert asked.outcome == "asked" and asked.question_kind == q.BUDGET_INCLUDES
    assert waiting_at(agent, "s1") == ("ask_user",)

    result = agent.turn("s1", COMMAND)

    assert result.outcome == ag.APPROVAL_ASKED and len(understander.prompts) == 2
    assert steps(records(tmp_path)[2]) == [ANSWER_RECEIVED] + PROPOSED
    assert waiting_at(agent, "s1") == ("approve_action",)
    assert agent.turn("s1", "כן").outcome == ag.ACTION_DONE
    assert written(tmp_path) == [FILE]

    # The question was shown and not answered: the next message is still read next to it.
    answered = agent.turn("s1", "רק שכר דירה")
    assert answered.outcome == "answered"
    assert f"{un.ASKED_HEADING}\n{asked.question}" in understander.prompts[2]


# --- the same conversation through the MCP SDK and the real server, in memory (no subprocess) ---


def test_a_visit_from_the_command_to_the_file_through_the_real_server_in_memory(tmp_path, stats):
    pytest.importorskip("mcp")
    import mcp_server

    server = mcp_server.build_server(LISTINGS, LOCATIONS, tmp_path / "visits", today=lambda: TODAY)
    understander = FakeUnderstander(stats, FOUND)
    explainer = FakeExplainer(stats, {listing.listing_id: "" for listing in LISTINGS})
    with tc.ToolClient(tc.McpConnection(server, backstop=1), timeout=5) as tools:
        agent = agent_of(tmp_path, LISTINGS, understander, explainer, stats, tools=tools)
        searched(agent)

        asked = agent.turn("s1", COMMAND)
        assert asked.outcome == ag.APPROVAL_ASKED
        assert asked.question == ac.approval_text(ac.VisitCommand(2, REQUESTED), LISTINGS[1], preview_of(), "visits")
        assert written(tmp_path) == []

        assert agent.turn("s1", "כן").outcome == ag.ACTION_DONE

    assert written(tmp_path) == [FILE]
    assert (tmp_path / "visits" / FILE).read_bytes() == preview_of().ics.encode("utf-8")
    proposal, approval = records(tmp_path)[1:]
    for record, tool in ((proposal, ve.PREVIEW_TOOL), (approval, ve.CREATE_TOOL)):
        call = step_named(record, tool)["detail"]
        assert (call["outcome"], call["server"]) == (tc.OK, [mcp_server.SERVER_NAME, str(ve.TOOLS_VERSION)])
    assert stats["api_calls"] == 2  # the search turn only: the understanding and the explanation


# --- the action of the run log is the file that was written, and only that (Noa, 2026-12-12, after the fourth real run) ---


def test_the_run_log_holds_an_action_only_in_the_turn_that_wrote_the_file(tmp_path, stats):
    agent, _, _ = proposed(tmp_path, stats)
    agent.turn("s1", "לא")  # cancelled
    agent.turn("s1", COMMAND)  # asked again
    agent.turn("s1", "כן")  # written
    agent.turn("s1", "ביקור 3 2026-12-20 18:00")  # refused

    actions = {record["run_id"]: (record["outcome"], record["result"]["action"]) for record in records(tmp_path)}
    assert actions == {
        "s1:1": ("answered", None),
        "s1:2": (ag.APPROVAL_ASKED, None),
        "s1:3": (ag.ACTION_CANCELLED, None),
        "s1:4": (ag.APPROVAL_ASKED, None),
        "s1:5": (ag.ACTION_DONE, ACTION),
        "s1:6": (ag.ACTION_REFUSED, None),
    }
    # The same log is read by the reviewer without a problem.
    assert [rt.needs_review(record) for record in records(tmp_path)] == [False, False, False, False, False, True]
    path = tmp_path / "runs" / "agent-runs.jsonl"
    assert "s1:5" in rt.summary(rt.load_runs(path)) and "outcome: action_done" in rt.timeline(rt.load_runs(path)[4])
