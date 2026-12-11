"""The agent, stage e1: a fixed pipeline, built as a LangGraph graph (design 9.4).

    understand  ->  search  ->  route  ->  explain

- understand: one model request turns the renter's message into search criteria and a profile
  (understand.py). Code checks the answer before anything is searched.
- search: plain code (search.py): hard requirements, the rules score, and the similarity of the
  renter's free words to the listing texts. The model never ranks.
- route: the one decision point of the graph. In e1 it is empty: it always decides "continue",
  with no model request. In e2 a model decision replaces it (ask the renter, relax a requirement).
- explain: code says why each of the top listings is in the list; one model request adds, for each,
  at most one sentence about what only its text says, and code checks every number (explain.py).

A turn returns an Answer (answer.py): the cards, what was understood, the funnel, and a question to
the renter (always None in e1). The agent does not print. main() prints answer.as_text, and the run
log keeps the same text, so a reviewer reads exactly what the renter was shown.

Every step is written to the run log (run_log.py), one line per turn. Every line also holds the
run manifest of the run (run_manifest.py): the commit, the configuration, and the previous run.

Guardrail 4 (design 9.3), in request_budget.py: a cap on the steps of a turn (a step is one node
of the graph), a cap on the model requests of a turn, and a daily count. A model step starts only
if all its attempts fit under both request caps. When a cap stops the turn, the answer says so:
before the search nothing is shown; after it, what was found is shown without the model's sentences.

What is kept between the turns of a conversation is the graph state, held in memory by the
LangGraph checkpointer under the session id: the renter's messages and the last understanding.
Only plain JSON goes there. The working objects of one turn (the run log, the budget, the search
result) are in Turn, the context of one run of the graph, and are gone when the turn ends.

The two models and the similarity come in as functions, so this file imports neither the model SDK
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
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Optional, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime

import explain as ex
import understand as un
from answer import Answer, as_text
from locations import KnownLocations
from request_budget import DAILY_REQUEST_CAP, TURN_REQUEST_CAP, DailyCounter, TurnBudget
from run_log import DEFAULT_PATH, RunLog
from schemas import IngestedListing
from search import SearchResult, Similarity, search

ROOT = Path(__file__).parent
DAILY_PATH = ROOT / "cache" / "agent-daily-requests.json"

# Guardrail 4. The cap of 4 requests is the one proposed in design 9.4. The others are our decisions, no source.
# All of them, and the two attempts with a retry only on 503 below, approved by Noa (2026-12-11).
MAX_MODEL_REQUESTS_PER_TURN = 4
MAX_STEPS_PER_TURN = 8  # e1 uses 4: the nodes of the graph
MAX_MODEL_REQUESTS_PER_DAY = 100  # the free tier allows 500 a day, shared with every other script

# The quota policy of the two model steps: a second attempt only after a 503 (the provider is
# overloaded), never after an answer that fails the schema. Together they fit under the turn cap.
UNDERSTAND_MAX_ATTEMPTS = 2
EXPLAIN_MAX_ATTEMPTS = 2
RETRY_STATUS_CODES = frozenset({503})

# The router's decisions, and the node each one leads to. e1 has one.
CONTINUE = "continue"
ROUTES = {CONTINUE: "explain"}

# Why a turn ended before the pipeline did: one of these three, or a request cap of request_budget.py.
UNDERSTANDING_FAILED = "understanding_failed"
# The request was understood, and it names a place the data does not have. An outcome of its own
# since the first real run (2026-12-11), where such a turn was logged as "not_understood".
PLACE_OUTSIDE_THE_DATA = "place_not_in_data"
STEP_CAP = "step_cap"

LOGGED_TOP = 5  # the search step records this many listings from the top (the k of the planned evaluation)

# Renter-facing Hebrew, impersonal. Written by Claude Code; Noa edits it.
NOT_UNDERSTOOD = "הבקשה לא הובנה הפעם, ולכן לא בוצע חיפוש. אפשר לנסות שוב, או לנסח אותה אחרת."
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


class ConversationState(TypedDict, total=False):
    """What the graph keeps, per conversation. Plain JSON only: the checkpointer stores it."""

    message: str  # in: what the renter wrote this turn
    route: str  # the router's decision this turn; every turn starts from "continue"
    messages: list[str]  # the renter's messages that were understood, in order
    understanding: dict  # the model's last accepted answer: criteria and profile (understand.Understanding)


@dataclass
class Turn:
    """One turn while it runs: what its steps share. Never stored."""

    run: RunLog
    budget: TurnBudget
    today: date
    understood: Optional[un.Understood] = None
    result: Optional[SearchResult] = None
    explained: Optional[ex.Explained] = None
    stopped: Optional[str] = None  # why the turn ended early: one of the reasons above, or the cap that was reached


def search_detail(result: SearchResult, similarity_used: bool) -> dict:
    """What the search step writes to the run log: the counts, the funnel, and the top of the ranking (FR-10)."""
    return {
        "pool": result.pool,
        "found": len(result.found),
        "sure": sum(not item.unknown for item in result.found),
        "open": sum(bool(item.unknown) for item in result.found),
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


def results_header(result: SearchResult, shown: int) -> str:
    """How many listings were found, counted in code: sure matches apart from those that leave a requirement open."""
    sure = sum(not item.unknown for item in result.found)
    parts = [f"דירות שעומדות בכל הדרישות: {sure}."]
    if len(result.found) > sure:
        parts.append(f"דירות שלא כתוב במודעה שלהן אם הן עומדות בכולן: {len(result.found) - sure}.")
    parts.append(f"מוצגות לפי הדירוג: {shown}.")
    return " ".join(parts)


def outcome_of(turn: Turn) -> str:
    """How the turn ended, in the word the run log and the answer hold."""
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

    criteria = turn.understood.criteria
    about_renter = list(turn.understood.understanding.profile.about_renter)
    answer = Answer(
        outcome,
        understood={"criteria": criteria.model_dump(mode="json"), "about_renter": about_renter},
        pool=turn.result.pool,
        funnel=[asdict(row) for row in turn.result.funnel],
    )
    if not turn.result.found:
        answer.notes.append(NO_RESULTS)
    else:
        # A cap stopped the turn before the explanation: the listings found are shown with what code built.
        explained = turn.explained or ex.Explained(turn.result.found[: ex.MAX_LISTINGS], {}, [])
        answer.summary = results_header(turn.result, len(explained.listings))
        # The profile is read here only, for the notes on the cards (Noa, 2026-12-11). The search never gets it.
        answer.cards = ex.cards(explained, criteria, about_renter)
        if explained.problems:
            answer.notes.append(ex.NO_EXPLANATION)
    if turn.stopped:
        answer.notes.append(f"{LIMIT_REACHED[turn.stopped]} {SHOWN_WITHOUT_EXPLANATION}")
    return answer


class Agent:
    """The graph, and what a turn needs around it: the run log, the caps and the daily count."""

    def __init__(
        self,
        listings: list[IngestedListing],
        locations: KnownLocations,
        understander: un.Understander,
        explainer: ex.Explainer,
        stats: dict,  # the counters of the model client (llm_client.stats)
        similarity_for: Optional[Callable[[str], Similarity]] = None,  # the renter's free words in, a similarity function out
        log_path: Path = DEFAULT_PATH,
        daily_path: Path = DAILY_PATH,
        manifest: Optional[dict] = None,  # the run manifest of this run; written on every line of the run log
        today: Callable[[], date] = date.today,
        max_steps: int = MAX_STEPS_PER_TURN,
        max_requests: int = MAX_MODEL_REQUESTS_PER_TURN,
        daily_cap: int = MAX_MODEL_REQUESTS_PER_DAY,
    ):
        self.listings = listings
        self.locations = locations
        self.understander = understander
        self.explainer = explainer
        self.stats = stats
        self.similarity_for = similarity_for
        self.log_path = log_path
        self.manifest = manifest
        self.daily = DailyCounter(daily_path, today)
        self.daily_cap = daily_cap
        self._today = today
        self._max_steps = max_steps
        self._max_requests = max_requests
        self._turns: dict[str, int] = {}  # turns so far, per conversation
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(ConversationState, context_schema=Turn)
        for name, action in (
            ("understand", self._understand),
            ("search", self._search),
            ("route", self._route),
            ("explain", self._explain),
        ):
            graph.add_node(name, self._step(name, action))
        graph.add_edge(START, "understand")
        graph.add_edge("understand", "search")
        graph.add_edge("search", "route")
        graph.add_conditional_edges("route", lambda state: state["route"], ROUTES)
        graph.add_edge("explain", END)
        # In memory: a conversation lives as long as the process (NFR-6: nothing about the renter is kept after it).
        return graph.compile(checkpointer=InMemorySaver())

    def _step(self, name: str, action):
        """A node of the graph: the action, unless the turn already ended or the step cap is reached."""

        def node(state: ConversationState, runtime: Runtime[Turn]) -> dict:
            turn = runtime.context
            if turn.stopped:
                return {}  # an earlier step ended the turn; the rest of the pipeline does nothing
            if not turn.budget.take_step():
                self._stop_at_limit(turn, STEP_CAP, before=name)
                return {}
            return action(state, turn)

        return node

    def _stop_at_limit(self, turn: Turn, limit: str, before: str) -> None:
        with turn.run.step("limit", "guardrail") as step:
            step.record(limit=limit, before=before)
            step.flag(f"the turn stopped before {before}: {limit}")
        turn.stopped = limit

    # --- the four nodes ---

    def _understand(self, state: ConversationState, turn: Turn) -> dict:
        refusal = turn.budget.refusal(UNDERSTAND_MAX_ATTEMPTS)
        if refusal:
            self._stop_at_limit(turn, refusal, before="understand")
            return {}
        previous = un.Understanding.model_validate(state["understanding"]) if state.get("understanding") else None
        before = self.stats["api_calls"]
        turn.understood = un.understand(
            state["message"], previous, self.understander, turn.run, self.stats, turn.today, self.locations
        )
        turn.budget.spent(self.stats["api_calls"] - before)
        if turn.understood.criteria is None:
            answer = turn.understood.understanding
            outside = un.places_outside_the_data(answer.criteria, self.locations) if answer else []
            turn.stopped = PLACE_OUTSIDE_THE_DATA if outside else UNDERSTANDING_FAILED
            return {}  # the state keeps what was understood before this message
        return {
            "messages": state.get("messages", []) + [state["message"]],
            "understanding": turn.understood.understanding.model_dump(),
        }

    def _search(self, state: ConversationState, turn: Turn) -> dict:
        criteria = turn.understood.criteria
        # The similarity is asked only when the renter described something in free words.
        similarity = self.similarity_for(criteria.free_text) if self.similarity_for and criteria.free_text else None
        with turn.run.step("search", "code") as step:
            turn.result = search(self.listings, criteria, similarity)
            step.record(**search_detail(turn.result, similarity is not None))
        return {}

    def _route(self, state: ConversationState, turn: Turn) -> dict:
        with turn.run.step("route", "code") as step:
            decision = CONTINUE  # e1: always. In e2 a model decision takes this place.
            step.record(decision=decision)
        return {"route": decision}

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

    def turn(self, session_id: str, message: str) -> Answer:
        """Run one turn of a conversation and return the answer as data. Always writes one line to the run log.

        Nothing is printed here. The run log keeps the answer as the terminal renders it (as_text),
        so the line holds the exact text a renter at the terminal was shown.
        """
        number = self._turns[session_id] = self._turns.get(session_id, 0) + 1
        budget = TurnBudget(self.daily, self._max_steps, self._max_requests, self.daily_cap)
        with RunLog(self.log_path, session_id, number, message, manifest=self.manifest) as run:
            turn = Turn(run, budget, self._today())
            self.graph.invoke(
                {"message": message, "route": CONTINUE},
                {"configurable": {"thread_id": session_id}},
                context=turn,
            )
            answer = build_answer(turn, self.locations)
            run.finish(
                answer.outcome,
                shown=[item.listing.listing_id for item in turn.explained.listings] if turn.explained else [],
                explanation_shown=bool(turn.explained and turn.explained.explanations),
                requests_today=self.daily.used(),
                shown_text=as_text(answer),
            )
        return answer


# --- the real models and the command line ---


def real_models(fresh: bool = False):
    """The understander and the explainer on the real model, and the client's counters.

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

    return understander, explainer, stats


def check_schemas_with_sdk() -> None:
    """Convert the two schemas with the SDK's own converter, locally, before any model request (see step 3a)."""
    from google.genai import _transformers

    for schema in (un.Understanding, ex.Explanations):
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
    parser = argparse.ArgumentParser(description="Talk to the apartment-search agent (stage e1). Calls the model.")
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
    understander, explainer, stats = real_models(fresh=args.fresh)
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
        stats,
        similarity_for=similarity_for,
        log_path=args.log,
        manifest=manifest,
    )
    session_id = f"{datetime.now():%Y-%m-%d_%H%M%S}"
    for message in args.say or _typed():
        print(as_text(agent.turn(session_id, message)))
        print(f"[model requests today: {agent.daily.used()} of {agent.daily_cap}; run log: {args.log}]\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the answers are in Hebrew, also when the output is piped
    main()
