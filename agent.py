"""The agent, stage e2: the fixed pipeline of e1 inside a small bounded loop, as a LangGraph graph (design 9.4).

    understand -> search -> route -> explain
        ^           ^         |
        |           |         +--> ask_user          (back to understand, with the renter's answer)
        |           |         +--> relax_or_narrow   (back to search, to ask_user, or on to explain)

- understand: one model request turns the renter's message into search criteria and a profile
  (understand.py). Code checks the answer before anything is searched.
- search: plain code (search.py): hard requirements, the rules score, and the similarity of the
  renter's free words to the listing texts. The model never ranks.
- route: plain code, no model request. It reads what the model reported and what the search
  counted, and decides: go on to the explanation, ask the renter what the budget covers
  (questions.py; the only question that may come before the first cards), or go to relax_or_narrow
  because nothing was found, or more than relax.TOO_MANY sure matches were.
- ask_user: a LangGraph interrupt. The graph stops, and the turn returns the question. The renter's
  next message resumes the graph from this node and is understood like any message, with the
  question next to it. That message is a new turn, with caps of its own (Noa, 2026-12-12).
- relax_or_narrow: nothing found: a feature the renter named with no word that makes it required
  is asked about first ("required or preferred?", in code); otherwise the model may relax one
  feature of a closed list for this answer only, or choose to ask (relax.py, one model request),
  and the search then runs again. Too many: the first listings are shown with a narrowing question,
  built in code, with no model request. Every question holds a count of the funnel.
- explain: code says why each of the top listings is in the list; one model request adds, for each,
  at most one sentence about what only its text says, and code checks every number (explain.py).

The model makes two decisions, and only these: what the renter said (understand), and whether to
relax a feature or ask (relax). Every question is worded in code, and code decides when one is
asked. A budget, a place, a number of rooms, a date or a term of the rental is never relaxed by
the agent: it changes only through a question to the renter. A relaxation is not saved: the next
turn starts from the request as the renter gave it.

A turn returns an Answer (answer.py): the cards, what was understood, the funnel, a question to the
renter and what was relaxed. The agent does not print. main() prints answer.as_text, and the run
log keeps the same text, so a reviewer reads exactly what the renter was shown.

Every step is written to the run log (run_log.py), one line per turn. Every line also holds the
run manifest of the run (run_manifest.py): the commit, the configuration, and the previous run.

Guardrail 4 (design 9.3), in request_budget.py: a cap on the steps of a turn (a step is one node
of the graph), a cap on the model requests of a turn, and a daily count. A model step starts only
if all its attempts fit under both request caps. When a cap stops the turn, the answer says so:
before the search nothing is shown; after it, what was found is shown without the model's sentences.
Nothing else bounds the loop: there is no rule of one relaxation per turn (Noa, 2026-12-12).

Two more rules of the conversation, in code here (Noa, 2026-12-12). At most MAX_QUESTIONS_IN_A_ROW
turns in a row end with a question and no result: after that the turn shows what the search found,
and when that is nothing it says so with the numbers of the funnel. A relaxation is not a question
and is not held back. And a message longer than MAX_MESSAGE_CHARS is not read: no step runs, the
renter is asked to shorten it, and a question that waits for an answer keeps waiting.

What is kept between the turns of a conversation is the graph state, held in memory by the
LangGraph checkpointer under the session id: the renter's messages, the last understanding, the
question the renter was asked last, which questions were already answered, and the messages that were not
understood (the next message is read together with them, Noa, 2026-12-12).
Only plain JSON goes there. The working objects of one turn (the run log, the budget, the search
result, what was relaxed) are in Turn, the context of one run of the graph, and are gone when the
turn ends. The Agent itself counts, per conversation, the turns and the questions asked in a row.

The three models and the similarity come in as functions, so this file imports neither the model SDK
nor the embedding model, and the tests use fakes. The real ones are built in main().

Run (calls the model, only with Noa's explicit approval):
    python agent.py                               an interactive conversation; an empty line ends it
    python agent.py --say "..." --say "..."       one conversation with these turns
    python agent.py --say "..." --fresh           a measurement run: every request goes to the model, no cached answer
    python agent.py --say "..." --log runs/<name>.jsonl        a run log of its own for this run

The run log is written under runs/, outside git; Noa picks what to commit (her decision, 2026-12-11).
"""

import argparse
import sys
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Optional, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

import explain as ex
import questions as q
import relax as rx
import understand as un
from answer import Answer, as_text
from locations import KnownLocations
from request_budget import DAILY_REQUEST_CAP, TURN_REQUEST_CAP, DailyCounter, TurnBudget
from run_log import DEFAULT_PATH, RunLog
from schemas import Criteria, IngestedListing
from search import SearchResult, Similarity, search
from text_common import REQUIREMENT_NAMES

ROOT = Path(__file__).parent
DAILY_PATH = ROOT / "cache" / "agent-daily-requests.json"

# Guardrail 4. The cap of 4 requests is the one proposed in design 9.4. The others are our decisions, no source.
# All of them, and the two attempts with a retry only on 503 below, approved by Noa (2026-12-11).
MAX_MODEL_REQUESTS_PER_TURN = 4
MAX_STEPS_PER_TURN = 8  # an ordinary turn uses 4; with one relaxation 7, and 8 when the turn also answers a question
MAX_MODEL_REQUESTS_PER_DAY = 100  # the free tier allows 500 a day, shared with every other script
# At most this many turns in a row may end with a question and no result (Noa, 2026-12-12). After that the
# turn shows what the search found, also when it is nothing. A narrowing question comes with listings
# and is not counted. A relaxation is not a question: only the caps above limit it.
MAX_QUESTIONS_IN_A_ROW = 2
# A renter's message longer than this is not read: no step runs, and the renter is asked to shorten it
# (Noa, 2026-12-12). It bounds what one message costs, how much room hidden instructions have, and what
# the model is asked to read at once. Counted in characters. The number is our decision, no source.
MAX_MESSAGE_CHARS = 1000

# The quota policy of the three model steps: a second attempt only after a 503 (the provider is
# overloaded), never after an answer that fails the schema. The understanding and the explanation
# fit under the turn cap with every retry. A turn with a relaxation fits only when no step needed
# its retry: otherwise the explanation does not start, and the listings are shown without it.
UNDERSTAND_MAX_ATTEMPTS = 2
EXPLAIN_MAX_ATTEMPTS = 2
RELAX_MAX_ATTEMPTS = 2
RETRY_STATUS_CODES = frozenset({503})

# The decisions of the router, and the node each one leads to.
CONTINUE = "continue"
ASK = "ask"
RELAX_OR_NARROW = "relax_or_narrow"
ROUTES = {CONTINUE: "explain", ASK: "ask_user", RELAX_OR_NARROW: "relax_or_narrow"}
# The decisions of relax_or_narrow: search again with a feature relaxed, ask the renter, or go on.
RELAX = "relax"
RELAX_ROUTES = {RELAX: "search", ASK: "ask_user", CONTINUE: "explain"}
MODEL_DECIDES = "model_decides"  # in the run log only: relax_or_narrow hands the choice to the model

# Why a turn ended before the pipeline did: one of these three, or a request cap of request_budget.py.
UNDERSTANDING_FAILED = "understanding_failed"
# The request was understood, and it names a place the data does not have. An outcome of its own
# since the first real run (2026-12-11), where such a turn was logged as "not_understood".
PLACE_OUTSIDE_THE_DATA = "place_not_in_data"
STEP_CAP = "step_cap"

LOGGED_TOP = 5  # the search step records this many listings from the top (the k of the planned evaluation)

# Renter-facing Hebrew, impersonal. Written by Claude Code; Noa edits it.
NOT_UNDERSTOOD = "הבקשה לא הובנה הפעם, ולכן לא בוצע חיפוש. אפשר לנסות שוב, או לנסח אותה אחרת."
MESSAGE_TOO_LONG = "ההודעה ארוכה מדי: {chars:,} תווים, והמקסימום הוא {limit:,}. היא לא נקראה. אפשר לקצר אותה ולשלוח שוב."
PLACE_NOT_IN_DATA = "המקום שביקשת לא נמצא במאגר: {places}. לא בוצע חיפוש, כדי לא להציג דירות ממקום אחר."
NO_RESULTS = "לא נמצאו דירות שעומדות בכל הדרישות."
LIMIT_REACHED = {
    TURN_REQUEST_CAP: "הגענו למספר הבקשות למודל שמותר בתור אחד.",
    DAILY_REQUEST_CAP: "הגענו למספר הבקשות למודל שמותר ביום אחד.",
    STEP_CAP: "הגענו למספר הצעדים שמותר בתור אחד.",
}
NOT_SEARCHED = "לכן לא בוצע חיפוש."
# The reasons built in code are still shown; what is missing is the model's sentence about the text.
SHOWN_WITHOUT_EXPLANATION = "לכן התוצאות מוצגות בלי המשפט מהטקסט של המודעה."
# Nothing was found, and a cap stopped the turn before a feature could be relaxed or a question asked.
NOTHING_MORE_TRIED = "לכן לא נבדק אם ויתור על דרישה מוסיף דירות."
# Stage e2: above the cards when a feature was relaxed, and when nothing was found also without it.
RELAXED_FOR_THIS_ANSWER = (
    "לא נמצאו דירות שעומדות בכל הדרישות, ולכן בתשובה הזאת בלבד הוגמשו: {features}. "
    "הבקשה עצמה לא שונתה, ועל כל דירה מסומן מה הוגמש."
)
NO_RESULTS_ALSO_RELAXED = "לא נמצאו דירות שעומדות בכל הדרישות, גם כשהוגמשו: {features}."
# Nothing was found and a question was due, after MAX_QUESTIONS_IN_A_ROW questions in a row. Said after the
# numbers of the funnel (questions.blocking_numbers).
NO_MORE_QUESTIONS = "כדי לא לשאול עוד שאלה ברצף, התוצאה מוצגת כמו שהיא. אפשר לשנות דרישה ולשלוח שוב."


class ConversationState(TypedDict, total=False):
    """What the graph keeps, per conversation. Plain JSON only: the checkpointer stores it."""

    message: str  # in: what the renter wrote this turn
    route: str  # the last decision of the router or of relax_or_narrow; every turn starts from "continue"
    messages: list[str]  # the renter's messages that were understood, in order
    understanding: dict  # the model's last accepted answer: criteria and profile (understand.Understanding)
    # The question the renter was asked last (questions.Question as a dict), until a message is understood
    # after it. The understanding step is given its text, so a short answer can be read.
    question: Optional[dict]
    asked: list[str]  # the keys of the questions the renter answered in this conversation: none is asked twice
    # The renter's messages that were not understood (the model failed, or the code refused its answer), oldest
    # first. The next message is read together with them, and a turn that understood it empties the list
    # (Noa, 2026-12-12). They are not in "messages" until then: that list is what was understood.
    unread: list[str]


@dataclass
class Turn:
    """One turn while it runs: what its steps share. Never stored."""

    run: RunLog
    budget: TurnBudget
    today: date
    resuming: bool = False  # this turn is the renter's answer to a question: the graph goes on from ask_user
    asked_in_a_row: int = 0  # the turns just before this one that ended with a question and no result
    may_ask: bool = True  # False after MAX_QUESTIONS_IN_A_ROW such turns: this turn shows what the search found
    held_back: list[str] = field(default_factory=list)  # the keys of the questions this turn did not ask for that reason
    understood: Optional[un.Understood] = None
    as_asked: Optional[SearchResult] = None  # the search of the request as the renter gave it, nothing relaxed
    result: Optional[SearchResult] = None  # the last search of the turn: the same one, or the one after a relaxation
    relaxed: list[str] = field(default_factory=list)  # the features relaxed in this turn, in order. Never saved.
    question: Optional[dict] = None  # the question this turn asks the renter (questions.Question as a dict)
    explained: Optional[ex.Explained] = None
    stopped: Optional[str] = None  # why the turn ended early: one of the reasons above, or the cap that was reached


def sure_matches(result: SearchResult) -> int:
    """The listings found that meet every requirement for sure."""
    return sum(not item.unknown for item in result.found)


def criteria_in_force(turn: Turn) -> Criteria:
    """What the search of this turn runs with: the renter's criteria, with the features relaxed so far as preferences."""
    return rx.relaxed_criteria(turn.understood.criteria, turn.relaxed)


def _names(features: list[str]) -> str:
    return ", ".join(REQUIREMENT_NAMES[feature] for feature in features)


def search_detail(result: SearchResult, similarity_used: bool) -> dict:
    """What the search step writes to the run log: the counts, the funnel, and the top of the ranking (FR-10)."""
    sure = sure_matches(result)
    return {
        "pool": result.pool,
        "found": len(result.found),
        "sure": sure,
        "open": len(result.found) - sure,
        "similarity_used": similarity_used,
        "funnel": [asdict(row) for row in result.funnel],
        "top": [
            {
                "listing_id": item.listing.listing_id,
                "total": round(item.breakdown.total),
                "total_complete": item.breakdown.complete,
                "unknown": item.unknown,
                "met_preferences": item.met_preferences,
                "score": item.score,
                "similarity": item.similarity,
                "rank_score": item.rank_score,
            }
            for item in result.found[:LOGGED_TOP]
        ],
    }


def results_header(result: SearchResult, shown: int, relaxed: bool = False) -> str:
    """How many listings were found, counted in code: sure matches apart from those that leave a requirement open.

    After a relaxation the listings meet the other requirements, not all of them, and the header says so.
    """
    sure = sure_matches(result)
    parts = [f"דירות שעומדות ב{'שאר' if relaxed else 'כל'} הדרישות: {sure}."]
    if len(result.found) > sure:
        parts.append(f"דירות שלא כתוב במודעה שלהן אם הן עומדות בכולן: {len(result.found) - sure}.")
    parts.append(f"מוצגות לפי הדירוג: {shown}.")
    return " ".join(parts)


def outcome_of(turn: Turn) -> str:
    """How the turn ended, in the word the run log and the answer hold."""
    if turn.question and turn.question["kind"] != q.NARROW:
        return "asked"  # the turn stopped on a question. A narrowing question comes with listings and stops nothing.
    if turn.result is None:
        if turn.stopped in (UNDERSTANDING_FAILED, PLACE_OUTSIDE_THE_DATA):
            return "not_understood" if turn.stopped == UNDERSTANDING_FAILED else PLACE_OUTSIDE_THE_DATA
        return "limit_reached"
    return "answered" if turn.result.found else "no_results"


def build_answer(turn: Turn, locations: KnownLocations) -> Answer:
    """What the turn gives back, as data (answer.Answer). Built in code; only Card.from_text is model text."""
    outcome = outcome_of(turn)
    if turn.result is None:
        if turn.stopped == PLACE_OUTSIDE_THE_DATA:
            outside = un.places_outside_the_data(turn.understood.understanding.criteria, locations)
            return Answer(outcome, notes=[PLACE_NOT_IN_DATA.format(places=", ".join(outside))])
        if turn.stopped == UNDERSTANDING_FAILED:
            return Answer(outcome, notes=[NOT_UNDERSTOOD])
        return Answer(outcome, notes=[f"{LIMIT_REACHED[turn.stopped]} {NOT_SEARCHED}"])

    # What was understood, and the funnel, are of the request as the renter gave it, also after a relaxation.
    criteria = turn.understood.criteria
    about_renter = list(turn.understood.understanding.profile.about_renter)
    answer = Answer(
        outcome,
        understood={"criteria": criteria.model_dump(mode="json"), "about_renter": about_renter},
        pool=turn.as_asked.pool,
        funnel=[asdict(row) for row in turn.as_asked.funnel],
    )
    if turn.question:
        answer.question, answer.question_kind = turn.question["text"], turn.question["kind"]
    if outcome == "asked":
        return answer  # the question is the whole answer; the conversation waits for the reply

    if not turn.result.found:
        answer.notes.append(NO_RESULTS_ALSO_RELAXED.format(features=_names(turn.relaxed)) if turn.relaxed else NO_RESULTS)
        if turn.held_back:
            # A question was due and was not asked: the renter is told what the funnel counted, as a statement.
            answer.notes.append(q.blocking_numbers(turn.as_asked.funnel, turn.as_asked.pool))
            answer.notes.append(NO_MORE_QUESTIONS)
        if turn.stopped:
            answer.notes.append(f"{LIMIT_REACHED[turn.stopped]} {NOTHING_MORE_TRIED}")
        return answer

    # A cap stopped the turn before the explanation: the listings found are shown with what code built.
    explained = turn.explained or ex.Explained(turn.result.found[: ex.MAX_LISTINGS], {}, [])
    answer.summary = results_header(turn.result, len(explained.listings), relaxed=bool(turn.relaxed))
    if turn.relaxed:
        answer.relaxed = list(turn.relaxed)
        answer.summary = f"{RELAXED_FOR_THIS_ANSWER.format(features=_names(turn.relaxed))} {answer.summary}"
    # The profile is read here only, for the notes on the cards (Noa, 2026-12-11). The search never gets it.
    answer.cards = ex.cards(explained, criteria_in_force(turn), about_renter, turn.relaxed)
    if explained.problems:
        answer.notes.append(ex.NO_EXPLANATION)
    if turn.stopped:
        answer.notes.append(f"{LIMIT_REACHED[turn.stopped]} {SHOWN_WITHOUT_EXPLANATION}")
    return answer


def read_together(unread: list[str], message: str) -> tuple[list[str], int]:
    """The messages not understood that are read with this one, and how many were dropped.

    All of them, unless together with the message they pass MAX_MESSAGE_CHARS: then the oldest go first, so
    that what one request reads stays as bounded as one message is. A dropped message is flagged in the run log.
    """
    kept = list(unread)
    while kept and len("\n".join(kept + [message])) > MAX_MESSAGE_CHARS:
        kept.pop(0)
    return kept, len(unread) - len(kept)


class Agent:
    """The graph, and what a turn needs around it: the run log, the caps and the daily count."""

    def __init__(
        self,
        listings: list[IngestedListing],
        locations: KnownLocations,
        understander: un.Understander,
        explainer: ex.Explainer,
        decider: rx.Decider,
        stats: dict,  # the counters of the model client (llm_client.stats)
        similarity_for: Optional[Callable[[str], Similarity]] = None,  # the renter's free words in, a similarity function out
        log_path: Path = DEFAULT_PATH,
        daily_path: Path = DAILY_PATH,
        manifest: Optional[dict] = None,  # the run manifest of this run; written on every line of the run log
        today: Callable[[], date] = date.today,
        max_steps: int = MAX_STEPS_PER_TURN,
        max_requests: int = MAX_MODEL_REQUESTS_PER_TURN,
        daily_cap: int = MAX_MODEL_REQUESTS_PER_DAY,
        max_questions_in_a_row: int = MAX_QUESTIONS_IN_A_ROW,
    ):
        self.listings = listings
        self.locations = locations
        self.understander = understander
        self.explainer = explainer
        self.decider = decider
        self.stats = stats
        self.similarity_for = similarity_for
        self.log_path = log_path
        self.manifest = manifest
        self.daily = DailyCounter(daily_path, today)
        self.daily_cap = daily_cap
        self._today = today
        self._max_steps = max_steps
        self._max_requests = max_requests
        self._max_questions = max_questions_in_a_row
        self._turns: dict[str, int] = {}  # turns so far, per conversation
        self._asked_in_a_row: dict[str, int] = {}  # per conversation: the last turns that ended with a question
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(ConversationState, context_schema=Turn)
        for name, action in (
            ("understand", self._understand),
            ("search", self._search),
            ("route", self._route),
            ("ask_user", self._ask_user),
            ("relax_or_narrow", self._relax_or_narrow),
            ("explain", self._explain),
        ):
            graph.add_node(name, self._step(name, action))
        graph.add_edge(START, "understand")
        graph.add_edge("understand", "search")
        graph.add_edge("search", "route")
        graph.add_conditional_edges("route", lambda state: state["route"], ROUTES)
        graph.add_conditional_edges("relax_or_narrow", lambda state: state["route"], RELAX_ROUTES)
        graph.add_edge("ask_user", "understand")
        graph.add_edge("explain", END)
        # In memory: a conversation lives as long as the process (NFR-6: nothing about the renter is kept after it).
        # The interrupt of ask_user needs a checkpointer: the stopped graph is kept there until the renter answers.
        return graph.compile(checkpointer=InMemorySaver())

    def _step(self, name: str, action):
        """A node of the graph: the action, unless the turn already ended or the step cap is reached.

        A node that does nothing still answers "continue", so both decision points lead to the end
        of the graph and the loop cannot go round again. A question that was decided and could not
        be asked is dropped: the renter never saw it.
        """
        skipped = {"route": CONTINUE, "question": None} if name == "ask_user" else {"route": CONTINUE}

        def node(state: ConversationState, runtime: Runtime[Turn]) -> dict:
            turn = runtime.context
            if not turn.stopped and not turn.budget.take_step():
                self._stop_at_limit(turn, STEP_CAP, before=name)
            if turn.stopped:
                return dict(skipped)  # the turn ended here, or at an earlier step
            return action(state, turn)

        return node

    def _stop_at_limit(self, turn: Turn, limit: str, before: str) -> None:
        with turn.run.step("limit", "guardrail") as step:
            step.record(limit=limit, before=before)
            step.flag(f"the turn stopped before {before}: {limit}")
        turn.stopped = limit

    def _hold_back(self, turn: Turn, question: q.Question) -> None:
        """A question was due, after the most questions allowed in a row. It is not asked; the run log says which."""
        if question.key in turn.held_back:
            return
        with turn.run.step("question_cap", "guardrail") as step:
            step.record(question=question.key, in_a_row=turn.asked_in_a_row, limit=self._max_questions)
            step.flag(f"a question was not asked, after {turn.asked_in_a_row} in a row: {question.key}")
        turn.held_back.append(question.key)

    # --- the six nodes ---

    def _understand(self, state: ConversationState, turn: Turn) -> dict:
        refusal = turn.budget.refusal(UNDERSTAND_MAX_ATTEMPTS)
        if refusal:
            self._stop_at_limit(turn, refusal, before="understand")
            return {}
        previous = un.Understanding.model_validate(state["understanding"]) if state.get("understanding") else None
        question = state.get("question")  # what the renter was asked before this message, if anything
        # The messages that were not understood come first, on a line each: the new one may only add to them.
        unread, dropped = read_together(state.get("unread", []), state["message"])
        if dropped:
            with turn.run.step("unread_dropped", "guardrail") as step:
                step.record(dropped=dropped, limit=MAX_MESSAGE_CHARS)
                step.flag(f"{dropped} earlier message(s) that were not understood were left out: too long to read together")
        before = self.stats["api_calls"]
        turn.understood = un.understand(
            "\n".join(unread + [state["message"]]), previous, self.understander, turn.run, self.stats, turn.today,
            self.locations, asked=question["text"] if question else None, unread=len(unread),
        )
        turn.budget.spent(self.stats["api_calls"] - before)
        if turn.understood.criteria is None:
            answer = turn.understood.understanding
            outside = un.places_outside_the_data(answer.criteria, self.locations) if answer else []
            turn.stopped = PLACE_OUTSIDE_THE_DATA if outside else UNDERSTANDING_FAILED
            # The state keeps what was understood before this message, and the question it may answer. A message
            # that was not understood is kept to be read with the next one. A place outside the data was understood:
            # the renter's next message replaces that request, and what was waiting was read with it.
            return {"unread": [] if outside else unread + [state["message"]]}
        return {
            "messages": state.get("messages", []) + unread + [state["message"]],
            "unread": [],
            "understanding": turn.understood.understanding.model_dump(),
            "question": None,  # the message after a question was understood: the question is behind us
        }

    def _search(self, state: ConversationState, turn: Turn) -> dict:
        criteria = criteria_in_force(turn)
        # The similarity is asked only when the renter described something in free words.
        similarity = self.similarity_for(criteria.free_text) if self.similarity_for and criteria.free_text else None
        with turn.run.step("search", "code") as step:
            turn.result = search(self.listings, criteria, similarity)
            step.record(relaxed=list(turn.relaxed), **search_detail(turn.result, similarity is not None))
        if not turn.relaxed:
            turn.as_asked = turn.result
        return {}

    def _route(self, state: ConversationState, turn: Turn) -> dict:
        """Decide what comes after a search. Plain code: the model reported, the search counted."""
        with turn.run.step("route", "code") as step:
            decision, question, not_asked = self._after_search(state, turn)
            step.record(decision=decision, question=question.key if question else None)
        if not_asked:
            self._hold_back(turn, not_asked)
        return {"route": decision, "question": asdict(question)} if question else {"route": decision}

    def _after_search(
        self, state: ConversationState, turn: Turn
    ) -> tuple[str, Optional[q.Question], Optional[q.Question]]:
        """The decision, the question to ask, and the question that was due and may not be asked."""
        result = turn.result
        if turn.relaxed:
            # The search ran again with a feature relaxed. No question here: listings go on, nothing goes back.
            return (CONTINUE if result.found else RELAX_OR_NARROW), None, None
        # Before the first cards at most one question, and only about the budget, when its answer can add a
        # listing (Noa, 2026-12-12). "Required or preferred?" is never asked here: what was found is shown.
        question = q.budget_question(turn.understood.criteria, result.funnel, state.get("asked", []))
        if question and turn.may_ask:
            return ASK, question, None
        decision = RELAX_OR_NARROW if not result.found or sure_matches(result) > rx.TOO_MANY else CONTINUE
        return decision, None, question

    def _ask_user(self, state: ConversationState, turn: Turn) -> dict:
        """Stop the graph on a question to the renter (a LangGraph interrupt), and go on from here with the answer.

        LangGraph runs this node twice: in the turn that asks, where interrupt() stops the graph, and
        again from its first line in the turn that answers, where interrupt() returns the renter's
        message. interrupt() is called outside a step of the run log: the stop is not an error.
        """
        question = state["question"]
        if not turn.resuming:
            with turn.run.step("ask_user", "interrupt") as step:
                step.record(**question)
            turn.question = question
        message = interrupt(question)  # the turn that asks ends here
        turn.resuming = False  # a question asked later in this turn is a new stop
        with turn.run.step("renter_answered", "interrupt") as step:
            step.record(kind=question["kind"], key=question["key"])
        return {"message": message, "route": CONTINUE, "asked": state.get("asked", []) + [question["key"]]}

    def _relax_or_narrow(self, state: ConversationState, turn: Turn) -> dict:
        """The search found nothing, or too many. Decide what happens next."""
        result = turn.result
        if result.found:
            # Too many: the first listings are shown, with a question that names what the renter can add.
            sure = sure_matches(result)
            question = q.narrowing_question(
                turn.understood.criteria, sure, min(ex.MAX_LISTINGS, len(result.found)), result.funnel, result.pool
            )
            with turn.run.step("relax_or_narrow", "code") as step:
                step.record(case="too_many", sure=sure, decision="narrow")
            turn.question = asdict(question)
            return {"route": CONTINUE, "question": turn.question}

        # Nothing found. Code works out what the model may choose from, and whether choosing can help at all.
        criteria = criteria_in_force(turn)
        strength_not_said = turn.understood.understanding.criteria.strength_not_said
        offered = rx.options(criteria, result.funnel, strength_not_said)
        features = [option.feature for option in offered]
        found_without_all = rx.found_without(self.listings, criteria, features) if features else 0
        # "Required or preferred?" is asked here only, when nothing was found (Noa, 2026-12-12): about a feature
        # the renter named plainly, before the model is asked whether to relax it. Read from the request as given.
        must_or_nice = q.must_or_nice_question(
            turn.understood.criteria, strength_not_said, turn.as_asked.funnel, state.get("asked", [])
        )
        nothing_to_ask_about = not turn.as_asked.funnel  # the renter gave no requirement
        if nothing_to_ask_about:
            decision = CONTINUE  # there is nothing to relax either
        elif must_or_nice and turn.may_ask:
            decision = ASK  # a question the renter can settle
        elif found_without_all == 0:
            # No feature to relax, or relaxing all of them together finds nothing. Ask, or after the most
            # questions allowed in a row show the empty result.
            decision = ASK if turn.may_ask else CONTINUE
        else:
            decision = MODEL_DECIDES  # also when no question may be asked: a relaxation is not a question
        with turn.run.step("relax_or_narrow", "code") as step:
            step.record(case="nothing_found", offered=features, found_without_all=found_without_all, decision=decision)
            step.flag("the search found nothing")  # every such turn is marked for a reviewer (Noa, 2026-12-11)
        if must_or_nice and not turn.may_ask:
            self._hold_back(turn, must_or_nice)
            must_or_nice = None
        if decision == CONTINUE:
            if not nothing_to_ask_about:
                self._hold_back(turn, q.blocking_question(turn.as_asked.funnel, turn.as_asked.pool))
            return {"route": CONTINUE}
        if decision == MODEL_DECIDES:
            refusal = turn.budget.refusal(RELAX_MAX_ATTEMPTS)
            if refusal:
                self._stop_at_limit(turn, refusal, before="relax_or_narrow")
                return {"route": CONTINUE}
            before = self.stats["api_calls"]
            decided = rx.decide(state["messages"], offered, self.decider, turn.run, self.stats)
            turn.budget.spent(self.stats["api_calls"] - before)
            if decided.feature is not None:
                turn.relaxed.append(decided.feature)
                return {"route": RELAX}
        # Ask about the request as the renter gave it, also when a relaxation was tried first.
        question = must_or_nice or q.blocking_question(turn.as_asked.funnel, turn.as_asked.pool)
        if not turn.may_ask:
            self._hold_back(turn, question)
            return {"route": CONTINUE}  # the empty result is shown, with the numbers of the funnel
        return {"route": ASK, "question": asdict(question)}

    def _explain(self, state: ConversationState, turn: Turn) -> dict:
        if not turn.result.found:
            return {}  # nothing to explain: no request
        refusal = turn.budget.refusal(EXPLAIN_MAX_ATTEMPTS)
        if refusal:
            self._stop_at_limit(turn, refusal, before="explain")
            return {}
        # Every message of the renter: a number from an earlier turn is still a number of the request.
        request = "\n".join(state["messages"])
        before = self.stats["api_calls"]
        turn.explained = ex.explain(request, turn.result.found, self.explainer, turn.run, self.stats)
        turn.budget.spent(self.stats["api_calls"] - before)
        return {}

    # --- one turn ---

    def _refuse_long_message(self, run: RunLog, chars: int) -> Answer:
        """The message is longer than MAX_MESSAGE_CHARS: it is not read, and the renter is asked to shorten it."""
        with run.step("message_length", "guardrail") as step:
            step.record(chars=chars, limit=MAX_MESSAGE_CHARS)
            step.flag(f"the message was not read: {chars} characters, the limit is {MAX_MESSAGE_CHARS}")
        return Answer("message_too_long", notes=[MESSAGE_TOO_LONG.format(chars=chars, limit=MAX_MESSAGE_CHARS)])

    def turn(self, session_id: str, message: str) -> Answer:
        """Run one turn of a conversation and return the answer as data. Always writes one line to the run log.

        Nothing is printed here. The run log keeps the answer as the terminal renders it (as_text),
        so the line holds the exact text a renter at the terminal was shown.
        """
        number = self._turns[session_id] = self._turns.get(session_id, 0) + 1
        config = {"configurable": {"thread_id": session_id}}
        # The graph of this conversation is stopped on a question: this message is the renter's answer.
        resuming = self.graph.get_state(config).next == ("ask_user",)
        # A new budget and a new line of the run log either way: an answer is a new turn (Noa, 2026-12-12).
        budget = TurnBudget(self.daily, self._max_steps, self._max_requests, self.daily_cap)
        # The run log keeps at most the limit of a message too: a longer one is not read, and not stored whole.
        with RunLog(self.log_path, session_id, number, message[:MAX_MESSAGE_CHARS], manifest=self.manifest) as run:
            if len(message) > MAX_MESSAGE_CHARS:
                # Before the graph: nothing is understood, searched or resumed. A question that waits keeps waiting.
                answer = self._refuse_long_message(run, len(message))
                run.finish(
                    answer.outcome, shown=[], explanation_shown=False, question=None, relaxed=[],
                    requests_today=self.daily.used(), shown_text=as_text(answer),
                )
                return answer
            in_a_row = self._asked_in_a_row.get(session_id, 0)
            turn = Turn(
                run, budget, self._today(), resuming=resuming,
                asked_in_a_row=in_a_row, may_ask=in_a_row < self._max_questions,
            )
            start = Command(resume=message) if resuming else {"message": message, "route": CONTINUE}
            self.graph.invoke(start, config, context=turn)
            answer = build_answer(turn, self.locations)
            # A question with no result adds one to the row; a result that was shown, also an empty one,
            # starts it again. A turn that showed neither (not understood, a cap before the search) changes nothing.
            if answer.outcome == "asked":
                self._asked_in_a_row[session_id] = in_a_row + 1
            elif answer.outcome in ("answered", "no_results"):
                self._asked_in_a_row[session_id] = 0
            run.finish(
                answer.outcome,
                shown=[item.listing.listing_id for item in turn.explained.listings] if turn.explained else [],
                explanation_shown=bool(turn.explained and turn.explained.explanations),
                question={"kind": turn.question["kind"], "key": turn.question["key"]} if turn.question else None,
                relaxed=answer.relaxed,
                requests_today=self.daily.used(),
                shown_text=as_text(answer),
            )
        return answer


# --- the real models and the command line ---


def real_models(fresh: bool = False):
    """The understander, the explainer and the decider on the real model, and the client's counters.

    llm_client is imported here, so importing this file needs neither the SDK nor the API key.
    fresh: no saved answer is used, so every request goes to the model. For a measurement run:
    an answer from the cache costs no request and is not a measurement of the model.
    """
    from llm_client import generate_structured, stats

    policy = {"retry_status_codes": RETRY_STATUS_CODES, "retry_invalid_output": False, "use_cache": not fresh}

    def understander(prompt: str) -> un.Understanding:
        return generate_structured(prompt, un.Understanding, max_attempts=UNDERSTAND_MAX_ATTEMPTS, **policy)

    def explainer(prompt: str) -> ex.Explanations:
        return generate_structured(prompt, ex.Explanations, max_attempts=EXPLAIN_MAX_ATTEMPTS, **policy)

    def decider(prompt: str) -> rx.NextStep:
        return generate_structured(prompt, rx.NextStep, max_attempts=RELAX_MAX_ATTEMPTS, **policy)

    return understander, explainer, decider, stats


# The schemas sent to the model, one for each model step.
MODEL_SCHEMAS = (un.Understanding, ex.Explanations, rx.NextStep)


def check_schemas_with_sdk() -> None:
    """Convert the schemas with the SDK's own converter, locally, before any model request (see step 3a)."""
    from google.genai import _transformers

    for schema in MODEL_SCHEMAS:
        _transformers.t_schema(None, schema)


def e5_similarity(ingested_dir: Path) -> Callable[[str], Similarity]:
    """The real similarity: the local embedding model and the sentence index of these listings. No network."""
    import embeddings
    from eval_retrieval import INDEX_ROOT, load_or_build_index

    index, encode, _ = load_or_build_index(ingested_dir, INDEX_ROOT / ingested_dir.name)
    return lambda text: lambda listing_ids: embeddings.similarity(index, text, encode, listing_ids)


def build_run_manifest(
    ingested_dir: Path, index_dir: Path, log_path: Path, language_model: str, fresh: bool, now: datetime, git: dict
) -> dict:
    """The run manifest of one run of the agent (run_manifest.py). Built once, before the first turn.

    The previous run is the last turn already in the run log, so the list of changes is against it.
    """
    import run_manifest

    configuration = run_manifest.configuration(ingested_dir, index_dir, language_model=language_model)
    configuration["fresh"] = fresh
    return run_manifest.build("agent-run", now, git, configuration, run_manifest.last_logged(log_path))


def _typed():
    """The renter's messages as they are typed. An empty line, or the end of the input, ends the conversation."""
    while True:
        try:
            message = input("> ").strip()
        except EOFError:
            return
        if not message:
            return
        yield message


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Talk to the apartment-search agent (stage e2). Calls the model.")
    parser.add_argument("--say", action="append", help="a message of the renter; repeat it for the turns of one conversation")
    parser.add_argument("--fresh", action="store_true", help="a measurement run: send every request to the model, also one answered before")
    parser.add_argument("--log", type=Path, default=DEFAULT_PATH, help="the run log; the default is under runs/, outside git")
    parser.add_argument("--ingested", type=Path, default=ROOT / "ingested" / "seed-2126-text-v1")
    return parser


def main(argv: list[str] | None = None) -> None:
    from ingest import load_ingested
    from locations import load_locations

    import run_manifest
    from eval_retrieval import INDEX_ROOT
    from llm_client import MODEL_ID

    args = build_parser().parse_args(argv)

    check_schemas_with_sdk()
    understander, explainer, decider, stats = real_models(fresh=args.fresh)
    similarity_for = e5_similarity(args.ingested)  # loads the index, or builds it: the manifest hashes it afterwards
    manifest = build_run_manifest(
        args.ingested, INDEX_ROOT / args.ingested.name, args.log, MODEL_ID, args.fresh,
        datetime.now(), run_manifest.git_state(ROOT),
    )
    agent = Agent(
        load_ingested(args.ingested),
        load_locations(ROOT / "data" / "locations.json"),
        understander,
        explainer,
        decider,
        stats,
        similarity_for=similarity_for,
        log_path=args.log,
        manifest=manifest,
    )
    session_id = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    # A message after a question of the agent is the renter's answer: Agent.turn resumes the stopped graph.
    for message in args.say or _typed():
        print(as_text(agent.turn(session_id, message)))
        print(f"[model requests today: {agent.daily.used()} of {agent.daily_cap}; run log: {args.log}]\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the answers are in Hebrew, also when the output is piped
    main()
