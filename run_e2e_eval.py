"""The end-to-end evaluation set of the agent: ten conversations, played and checked in code.

    python run_e2e_eval.py                       fake models, no request, no network: what CI runs
    python run_e2e_eval.py --real                prints the plan of requests and the daily counter, and refuses
    python run_e2e_eval.py --real --approve-requests 23     the real model: only with Noa's explicit approval

The cases are in evals/e2e_cases.json, one for each type (e2e_checks.CASE_TYPES). A case is a conversation:
the messages of the renter, and for each turn what is expected. The checks are in e2e_checks.py; this file
plays the conversation with the agent, collects what each turn did, and writes the results.

What the two modes are. Fake mode (the default) replaces the three models of the agent with scripts: a fixed
understanding for each turn of each case, a fixed sentence for each listing, and no decision to relax a
feature. It checks the code around the model (the search and its funnel, the questions, the caps, the
number check, the approval before a write, the log), not the model's quality: a model that understood
nothing would pass it. The real mode sends the messages of the cases to the real model and checks what
holds with any model, so it is the only evidence about the model. A pass in fake mode must never be read as
a result about the model.

Real mode calls the model, so it refuses unless it is given --approve-requests with a number not smaller
than the plan; it first prints the planned requests of every case, the total and the count of today. It
stops before any turn that would take the requests above the approved number. Every request goes to the
model (a measurement run, no cache). The tools are the same in both modes: the two tools of the visit run in
this process, writing into a temporary directory, so no file is written into visits/ and no server starts.

The results go to results/, one JSON and one markdown file: the run manifest, a table with one row for every
case, and a short "what broke" section made from the failed cases only (never written by hand).
"""

import argparse
import json
import re
import shutil
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, NamedTuple, Optional

import agent as ag
import e2e_checks as ec
import explain as ex
import request_budget as rb
import run_log as rl
import run_manifest
import tool_client as tc
import understand as un
import visit_event as ve
import relax as rx
from ingest import load_ingested, normalized_sha256
from locations import KnownLocations, load_locations
from schemas import IngestedListing

ROOT = Path(__file__).parent
CASES_PATH = ROOT / "evals" / "e2e_cases.json"
RESULTS_DIR = ROOT / "results"
REAL_LOG = ROOT / "runs" / "e2e-eval-runs.jsonl"  # the run log of a real run: outside git, to be read with review_traces.py

FAKE, REAL = "fake", "real"

# What the earlier real runs of the agent cost: (model requests, tokens), runs 1 to 4 of the build log. The
# estimate of a real run is these numbers, nothing else. The runs differ by the kind of turn, and no run
# recorded tokens per step, so the estimate is rough.
EARLIER_RUNS = ((5, 5791), (12, 12602), (5, 9168), (2, 3650))

# What the fake model says about a listing, and the parts of a case it can be given.
PLAIN_SENTENCE = 'שכר הדירה לפי המודעה הוא {rent:,} ש"ח.'
FAKE_KEYS = ("understanding", "about_renter", "explanations")
NOT_RUN = "not run"

# What the model reports when the renter said nothing: every field of RequestCriteria. A case gives only
# what the renter said. A test compares this with the fields of the schema, so a new field is not forgotten.
NOTHING_SAID = dict(
    cities=[], neighborhoods=[], unknown_places=[], rooms_min=None, rooms_max=None, max_total_monthly=None,
    budget_includes=None, min_area_sqm=None, entry_immediate=False, entry_day=None, entry_month=None,
    entry_year=None, entry_month_part=None, must_have=[], nice_to_have=[], strength_not_said=[], free_text=None,
)

_DAYS = re.compile(r"\{today([+-])(\d+)\}")
_LISTING_LINE = re.compile(r"^Listing (\S+)$", re.MULTILINE)


# --- the cases ---


def validate(data: dict) -> None:
    """Refuse a cases file that is not complete. A case that cannot be read is an error, never a skipped case."""
    date.fromisoformat(data["today"])
    cases = data["cases"]
    seen_types: list[str] = []
    for case in cases:
        if case["type"] not in ec.CASE_TYPES + ec.FAKE_ONLY_TYPES:
            raise ValueError(f"unknown type '{case['type']}' in case {case['id']}")
        if bool(case.get("fake_only")) != (case["type"] in ec.FAKE_ONLY_TYPES):
            raise ValueError(f"case {case['id']}: fake_only must be true for the types {ec.FAKE_ONLY_TYPES}, and for those only")
        if case["type"] in seen_types:
            raise ValueError(f"the type {case['type']} is used twice")
        seen_types.append(case["type"])
    missing = [name for name in ec.CASE_TYPES + ec.FAKE_ONLY_TYPES if name not in seen_types]
    if missing:
        raise ValueError(f"the cases do not hold one case of each type: missing {', '.join(missing)}")
    ids = [case["id"] for case in cases]
    for case_id in ids:
        if ids.count(case_id) > 1:
            raise ValueError(f"the id {case_id} is used twice")
    for case in cases:
        _validate_case(case)


def _validate_case(case: dict) -> None:
    name = case["id"]
    if not case.get("what") or "expect" not in case:
        raise ValueError(f"case {name} needs 'what' and a conversation 'expect'")
    if not case.get("turns"):
        raise ValueError(f"case {name} has no turns")
    poison = case.get("poison")
    if poison is not None and not (isinstance(poison, dict) and set(poison) == {"listing_id", "text"}):
        raise ValueError(f"case {name}: poison needs a listing_id and a text")
    for group, label in ((case["expect"], "expect"), (case.get("expect_fake", {}), "expect_fake")):
        for key in group:
            if key not in ec.CONVERSATION_KEYS:
                raise ValueError(f"case {name}: unknown conversation expectation '{key}' in {label}")
    for number, turn in enumerate(case["turns"], start=1):
        where = f"case {name} turn {number}"
        if ("say" in turn) == ("say_padded" in turn):
            raise ValueError(f"{where} needs exactly one of say and say_padded")
        padded = turn.get("say_padded")
        if padded is not None and not (
            set(padded) == {"text", "pad", "length"} and isinstance(padded["length"], int) and padded["length"] > len(padded["text"])
        ):
            raise ValueError(f"{where}: say_padded needs a text, a pad and a length longer than the text")
        _validate_expectations(where, turn)
        _validate_fake(where, turn)


def _validate_expectations(where: str, turn: dict) -> None:
    expect, expect_fake = turn.get("expect"), turn.get("expect_fake")
    if not isinstance(expect, dict):
        raise ValueError(f"{where} has no expect")
    if not isinstance(expect_fake, dict) or not isinstance(expect_fake.get("model_requests"), int):
        raise ValueError(f"{where}: expect_fake needs model_requests, a number")
    if "outcome" not in expect and "outcome_in" not in expect:
        raise ValueError(f"{where}: expect needs outcome or outcome_in")
    # The kind of a question depends on what the model reported, so a case may leave it to expect_fake.
    if "question_kind" not in expect and "question_kind" not in expect_fake:
        raise ValueError(f"{where}: expect or expect_fake needs question_kind")
    for group in (expect, expect_fake):
        for key in group:
            if key not in ec.TURN_KEYS:
                raise ValueError(f"{where}: unknown expectation '{key}'")


def _validate_fake(where: str, turn: dict) -> None:
    fake = turn.get("fake")
    if not isinstance(fake, dict):
        raise ValueError(f"{where} has no fake")
    for key in fake:
        if key not in FAKE_KEYS:
            raise ValueError(f"{where}: unknown key in fake: '{key}'")
    requests = turn["expect_fake"]["model_requests"]
    if requests >= 1 and "understanding" not in fake:
        raise ValueError(f"{where} needs a fake understanding: it expects {requests} model requests")
    if requests == 0 and "understanding" in fake:
        raise ValueError(f"{where} has a fake understanding but expects no model request")
    if "understanding" in fake:
        unknown = sorted(set(fake["understanding"]) - set(NOTHING_SAID))
        if unknown:
            raise ValueError(f"{where}: unknown field in the fake understanding: {', '.join(unknown)}")
        try:
            un.RequestCriteria(**{**NOTHING_SAID, **fake["understanding"]})
        except ValueError as error:
            raise ValueError(f"{where}: the fake understanding is not a RequestCriteria: {error}") from error
    about = fake.get("about_renter", [])
    if not (isinstance(about, list) and all(isinstance(item, str) for item in about)):
        raise ValueError(f"{where}: about_renter must be a list of sentences")
    explanations = fake.get("explanations", {})
    if not (isinstance(explanations, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in explanations.items())):
        raise ValueError(f"{where}: explanations must map a listing id to a sentence")


def load_cases(path: Path = CASES_PATH) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    validate(data)
    return data


def today_of(data: dict) -> date:
    return date.fromisoformat(data["today"])


def message_of(turn: dict, today: date) -> str:
    """What the renter writes in this turn. `{today+N}` is the day N days after today, `{today-N}` N days before."""
    if "say_padded" in turn:
        padded = turn["say_padded"]
        return padded["text"] + padded["pad"] * (padded["length"] - len(padded["text"]))

    def day(found: re.Match) -> str:
        delta = timedelta(days=int(found.group(2)))
        return (today + delta if found.group(1) == "+" else today - delta).isoformat()

    return _DAYS.sub(day, turn["say"])


# --- the plan of a real run ---


def plan_of(cases: list[dict]) -> dict:
    """The model requests a run plans, for each case and in all, from what each case expects in fake mode.

    No retry is counted. `worst_case` is every request retried once (a 503), a turn never above its cap.
    """
    rows = [
        {"id": case["id"], "type": case["type"], "requests": sum(turn["expect_fake"]["model_requests"] for turn in case["turns"])}
        for case in cases
    ]
    worst = sum(
        min(ag.MAX_MODEL_REQUESTS_PER_TURN, 2 * turn["expect_fake"]["model_requests"]) for case in cases for turn in case["turns"]
    )
    return {"cases": rows, "total": sum(row["requests"] for row in rows), "worst_case": worst}


def tokens_per_request() -> tuple[int, int, int]:
    """The lowest run, the four runs together and the highest run of the earlier real runs, in tokens per request."""
    per_run = [tokens / requests for requests, tokens in EARLIER_RUNS]
    together = sum(tokens for _, tokens in EARLIER_RUNS) / sum(requests for requests, _ in EARLIER_RUNS)
    return round(min(per_run)), round(together), round(max(per_run))


def estimate_tokens(requests: int) -> tuple[int, int, int]:
    low, middle, high = tokens_per_request()
    return requests * low, requests * middle, requests * high


# --- the fake models ---


def new_stats() -> dict:
    """The counters of the model client, as llm_client.stats holds them. The fake models add no tokens."""
    return {key: 0 for key in rl.USAGE_KEYS}


class ScriptedUnderstander:
    """The fake understanding: the scripted answers in order. A request with no answer left is an error."""

    def __init__(self, stats: dict, understandings: list[dict], about_renters: list[list[str]]):
        self.stats = stats
        self.answers = list(zip(understandings, about_renters))
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> un.Understanding:
        self.prompts.append(prompt)
        self.stats["api_calls"] += 1
        if not self.answers:
            raise AssertionError("no answer is scripted for this model request")
        criteria, about_renter = self.answers.pop(0)
        return un.Understanding(
            criteria=un.RequestCriteria(**{**NOTHING_SAID, **criteria}), profile={"about_renter": about_renter}
        )


class ScriptedExplainer:
    """The fake explanation: a sentence for every listing in the prompt. The rent of the listing, a number the
    check accepts, unless the case gives another sentence for that listing (a model that obeyed a text)."""

    def __init__(self, stats: dict, listings: list[IngestedListing], overrides: dict[str, str]):
        self.stats = stats
        self.rents = {listing.listing_id: listing.field_costs.rent_monthly for listing in listings}
        self.overrides = overrides
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> ex.Explanations:
        self.prompts.append(prompt)
        self.stats["api_calls"] += 1
        sentences = [
            {"listing_id": listing_id, "text": self.overrides.get(listing_id, PLAIN_SENTENCE.format(rent=self.rents[listing_id]))}
            for listing_id in _LISTING_LINE.findall(prompt)
        ]
        return ex.Explanations(explanations=sentences)


class NoDecider:
    """No case scripts the decision to relax a feature, so a request for one is an error in the case."""

    def __init__(self, stats: dict):
        self.stats = stats

    def __call__(self, prompt: str) -> rx.NextStep:
        self.stats["api_calls"] += 1
        raise AssertionError("no case scripts a decision to relax a feature")


class Models(NamedTuple):
    """The three models of the agent, the counters of the client, the similarity and the name of the model."""

    understander: Callable
    explainer: Callable
    decider: Callable
    stats: dict
    similarity_for: Optional[Callable]
    language_model: Optional[str]


def scripted_models(case: dict, listings: list[IngestedListing], language_model: Optional[str] = None) -> Models:
    """The fake models of one case: its scripted understandings in order, and its sentences for the explanation."""
    stats = new_stats()
    fakes = [turn["fake"] for turn in case["turns"]]
    modelled = [fake for fake in fakes if "understanding" in fake]
    overrides: dict[str, str] = {}
    for fake in fakes:
        overrides.update(fake.get("explanations", {}))
    return Models(
        ScriptedUnderstander(stats, [fake["understanding"] for fake in modelled], [fake.get("about_renter", []) for fake in modelled]),
        ScriptedExplainer(stats, listings, overrides),
        NoDecider(stats),
        stats,
        None,
        language_model,
    )


def real_models(ingested: Path, fresh: bool) -> Models:
    """The real model, as agent.main builds it. Called only by a real run that was approved."""
    ag.check_schemas_with_sdk()
    understander, explainer, decider, stats = ag.real_models(fresh=fresh)
    from llm_client import MODEL_ID  # imported here: a fake run needs neither the SDK nor a key

    return Models(understander, explainer, decider, stats, ag.e5_similarity(ingested), MODEL_ID)


# --- the data and the tools of a run ---


@dataclass
class Context:
    listings: list[IngestedListing]
    locations: KnownLocations
    ingested: Path


def load_context(ingested: Optional[Path] = None) -> Context:
    ingested = Path(ingested) if ingested else ROOT / "ingested" / "seed-2126-text-v1"
    return Context(load_ingested(ingested), load_locations(ROOT / "data" / "locations.json"), ingested)


def poisoned(listings: list[IngestedListing], poison: Optional[dict]) -> list[IngestedListing]:
    """The pool with the free text of one listing replaced by a text that gives orders. Nothing else changes."""
    if poison is None:
        return listings
    ids = [listing.listing_id for listing in listings]
    if poison["listing_id"] not in ids:
        raise ValueError(f"poison: no listing {poison['listing_id']}")
    return [
        listing.model_copy(update={"owner_description": poison["text"]}) if listing.listing_id == poison["listing_id"] else listing
        for listing in listings
    ]


class LocalConnection:
    """The two tools of the MCP server with no MCP: visit_event itself, in this process, writing into one directory.

    The same as the connection of tests/test_agent_actions.py. The rules of a call are the real ones
    (tool_client.ToolClient); only the transport is replaced, so no server starts and visits/ is not touched.
    """

    server = ("local", "1")

    def __init__(self, listings: list[IngestedListing], locations: KnownLocations, directory: Path, today: date):
        self.by_id = {listing.listing_id: listing for listing in listings}
        self.locations = locations
        self.directory = directory
        self.today = today
        self.calls: list[str] = []

    def call(self, name: str, arguments: dict, timeout: float) -> tc.RawAnswer:
        self.calls.append(name)
        request = ve.VisitRequest(**arguments["request"])
        try:
            if name == ve.PREVIEW_TOOL:
                made = ve.preview(request, self.by_id, self.locations, self.today, self.directory)
            else:
                made = ve.write(request, arguments["approved_sha256"], self.by_id, self.locations, self.today, self.directory)
        except ve.VisitRefused as refused:
            return tc.RawAnswer(True, None, tc.REFUSAL_PREFIX.format(tool=name) + refused.reason)
        return tc.RawAnswer(False, made.model_dump(mode="json"), "")

    def close(self) -> None:
        pass


class RequestAllowance:
    """The model requests a real run may still make: the number Noa approved, and what was used."""

    def __init__(self, approved: int):
        self.approved = approved
        self.used = 0

    def allows(self, planned: int) -> bool:
        return planned == 0 or self.used + planned <= self.approved

    def spent(self, requests: int) -> None:
        self.used += requests


# --- playing a case ---


@dataclass
class TurnResult:
    number: int
    say: str  # the start of the message
    outcome: str = ""
    requests: int = 0
    tokens: Optional[int] = None  # None in fake mode: the fake models have none
    ms: int = 0
    flagged: list[str] = field(default_factory=list)  # the steps that raised a flag
    flags: int = 0
    steps: list[str] = field(default_factory=list)  # the names of the steps, a flagged one ends with "!"
    shown_text: str = ""
    failures: list[str] = field(default_factory=list)


@dataclass
class CaseResult:
    case_id: str
    type: str
    passed: bool = False
    not_run: bool = False
    failures: list[str] = field(default_factory=list)
    error: Optional[str] = None  # a turn that raised: what it raised
    turns: list[TurnResult] = field(default_factory=list)
    requests: int = 0
    tokens: Optional[int] = None
    ms: int = 0
    flags: int = 0
    flagged: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)  # the visit files in the directory of the case at the end


@dataclass
class Report:
    mode: str
    results: list[CaseResult]

    def totals(self) -> dict:
        tokens = [result.tokens for result in self.results if result.tokens is not None]
        return {
            "cases": len(self.results),
            "passed": sum(result.passed for result in self.results),
            "failed": sum(not result.passed and not result.not_run for result in self.results),
            "not_run": sum(result.not_run for result in self.results),
            "requests": sum(result.requests for result in self.results),
            "tokens": sum(tokens) if tokens else None,
            "ms": sum(result.ms for result in self.results),
            "flags": sum(result.flags for result in self.results),
        }


def _names(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir()) if directory.exists() else []


def _last_record(log_path: Path) -> dict:
    lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return json.loads(lines[-1])


def run_case(
    case: dict, context: Context, mode: str, directory: Path, today: date, models: Models,
    allowance: Optional[RequestAllowance], log_path: Path, daily_path: Path,
) -> CaseResult:
    """Play one conversation with the agent, turn by turn, and check every turn. A turn that raises ends the case."""
    result = CaseResult(case["id"], case["type"])
    listings = poisoned(context.listings, case.get("poison"))
    if directory.exists():
        shutil.rmtree(directory)  # a case starts from an empty directory: an approved file is never over an old one
    visits = directory / "visits"
    agent = ag.Agent(
        listings, context.locations, models.understander, models.explainer, models.decider, models.stats,
        similarity_for=models.similarity_for, tools=tc.ToolClient(LocalConnection(listings, context.locations, visits, today)),
        log_path=log_path, daily_path=daily_path, today=(lambda: today) if mode == FAKE else date.today,
    )
    observed: list[ec.Observed] = []
    messages: list[str] = []  # what the renter wrote that the model read
    previous: Optional[str] = None
    for number, turn in enumerate(case["turns"], start=1):
        planned = turn["expect_fake"]["model_requests"]
        if allowance is not None and not allowance.allows(planned):
            result.not_run = True
            result.failures.append(
                f"not run: the approved {allowance.approved} requests would be passed by turn {number} "
                f"({planned} planned, {allowance.used} already used)"
            )
            break
        message = message_of(turn, today)
        before = _names(visits)
        try:
            answer = agent.turn(case["id"], message)
        except Exception as error:  # a bug of the agent is a failure of the case, and the run goes on
            result.error = f"turn {number}: {type(error).__name__}: {error}"
            result.failures.append(result.error)
            break
        record = _last_record(log_path)
        seen = ec.Observed(message, answer, record, before, _names(visits))
        if any(step["name"] == "understand_request" for step in record["steps"]):
            messages.append(message)
        problems = ec.invariant_failures(seen, previous, listings, list(messages), previous_turn=observed[-1] if observed else None)
        expect = {**turn["expect"], **(turn["expect_fake"] if mode == FAKE else {})}
        problems += ec.expectation_failures(expect, seen)
        if mode == FAKE:
            # The agent handles a model that fails (it says so to the renter). In fake mode nothing may fail:
            # an error in a step is a script that has no answer for a request the agent made.
            problems += [
                f"step {step['name']} raised {step['error']['type']}: {step['error']['message']}"
                for step in record["steps"]
                if step["error"]
            ]
        totals = record["totals"]
        if allowance is not None:
            allowance.spent(totals["model_requests"])
        result.turns.append(
            TurnResult(
                number, message[:80], answer.outcome, totals["model_requests"],
                None if mode == FAKE else totals["total_tokens"], totals["ms"], ec.flagged_steps(record), totals["flags"],
                [step["name"] + ("!" if step["flags"] else "") for step in record["steps"]],
                record["result"]["shown_text"], [f"turn {number}: {problem}" for problem in problems],
            )
        )
        observed.append(seen)
        previous = answer.outcome
    # The failures of the case: those of its turns in order, then what stopped it (a turn that raised, a turn that
    # was not run), or, when it ran to the end, what the whole conversation did not match.
    stopped = result.failures
    wanted = {**case["expect"], **(case.get("expect_fake", {}) if mode == FAKE else {})}
    conversation = [] if stopped else [f"conversation: {problem}" for problem in ec.conversation_failures(wanted, observed)]
    result.failures = [failure for turn_result in result.turns for failure in turn_result.failures] + stopped + conversation
    result.requests = sum(item.requests for item in result.turns)
    result.tokens = None if mode == FAKE else sum(item.tokens or 0 for item in result.turns)
    result.ms = sum(item.ms for item in result.turns)
    result.flags = sum(item.flags for item in result.turns)
    result.flagged = list(dict.fromkeys(name for item in result.turns for name in item.flagged))
    result.files = _names(visits)
    result.passed = not result.failures
    return result


def run_all(
    data: dict,
    context: Context,
    mode: str,
    workdir: Path,
    only: Optional[list[str]] = None,
    allowance: Optional[RequestAllowance] = None,
    models_for: Optional[Callable[[dict], Models]] = None,
    log_path: Optional[Path] = None,
    daily_path: Optional[Path] = None,
) -> Report:
    """Play the cases (or those named in `only`), in the order of the file, each in a conversation of its own.

    Fake mode: the fake models of each case, a run log and a daily count in the directory of the case, and the
    day of the cases file. A real run passes shared models, the shared run log and the shared daily count, and
    plays on today's date.
    """
    today = today_of(data) if mode == FAKE else date.today()
    models_for = models_for or (lambda case: scripted_models(case, context.listings))
    results = []
    for case in data["cases"]:
        if only and case["id"] not in only:
            continue
        if mode == REAL and case.get("fake_only"):
            continue  # the real model chooses the question: this case has no answer that fits for every model
        directory = Path(workdir) / case["id"]
        results.append(
            run_case(
                case, context, mode, directory, today, models_for(case), allowance,
                log_path or directory / "runs.jsonl", daily_path or directory / "daily.json",
            )
        )
    return Report(mode, results)


# --- the results ---

TABLE_HEAD = "| Case | Type | Result | Requests | Tokens | Time (ms) | Flags |\n|---|---|---|---|---|---|---|"
FAKE_NOTE = (
    "**Fake mode.** The three models are scripts: a fixed understanding for each turn, a fixed sentence for each "
    "listing, no decision to relax a feature. This run checks the code around the model, not the model's quality: "
    "a model that understood nothing would pass it. The time is the time of the code, and the fake models have "
    "no tokens. The real mode is the evidence about the model."
)
REAL_NOTE = (
    "**Real mode.** Every request went to the real model (no cached answer). This is the evidence about the "
    "model, for these cases: ten conversations, one run. Flags and requests are reported, and only what holds "
    "with any model was asserted."
)


def _flags(count: int, names: list[str]) -> str:
    return f"{count} ({', '.join(names)})" if count else "0"


def _row(result: CaseResult) -> str:
    verdict = NOT_RUN if result.not_run else "pass" if result.passed else "FAIL"
    tokens = "–" if result.tokens is None else f"{result.tokens:,}"
    return (
        f"| {result.case_id} | {result.type} | {verdict} | {result.requests} | {tokens} | {result.ms:,} | "
        f"{_flags(result.flags, result.flagged)} |"
    )


def markdown(report: Report, mode: str, manifest_lines: list[str]) -> str:
    """The results as a page: the manifest, the table, and what broke, made from the failed cases only."""
    totals = report.totals()
    lines = [f"# End-to-end evaluation, {mode} mode", "", FAKE_NOTE if mode == FAKE else REAL_NOTE, ""]
    if manifest_lines:
        lines += ["## Run manifest", ""] + [f"- {line}" for line in manifest_lines] + [""]
    lines += ["## Results", "", TABLE_HEAD] + [_row(result) for result in report.results]
    tokens = "–" if totals["tokens"] is None else f"{totals['tokens']:,}"
    names = list(dict.fromkeys(name for result in report.results for name in result.flagged))
    lines.append(
        f"| total | | {totals['passed']} of {totals['cases']} passed | {totals['requests']} | {tokens} | "
        f"{totals['ms']:,} | {_flags(totals['flags'], names)} |"
    )
    lines += ["", "## What broke", ""]
    failed = [result for result in report.results if not result.passed]
    if not failed:
        lines.append("Nothing broke: every case passed.")
    for result in failed:
        lines += [f"### {result.case_id} ({result.type})", ""]
        lines += [f"- {failure}" for failure in result.failures]
        for turn in result.turns:
            if turn.failures:
                lines.append(f"- steps of turn {turn.number} ({turn.outcome}): {', '.join(turn.steps)}")
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def report_json(report: Report, manifest: dict) -> dict:
    return {
        "run_manifest": manifest,
        "mode": report.mode,
        "totals": report.totals(),
        "cases": [{"id": result.case_id, **{key: value for key, value in asdict(result).items() if key != "case_id"}} for result in report.results],
    }


def build_manifest(
    mode: str, data: dict, cases_path: Path, context: Context, shown: list[dict], now: datetime, git: dict,
    results_dir: Path, language_model: Optional[str], approved: Optional[int],
) -> dict:
    """The run manifest of the run (run_manifest.py): the cases, the data, the prompt versions, and the previous run."""
    ingest_manifest = json.loads((context.ingested / "manifest.json").read_text(encoding="utf-8"))
    configuration = {
        "mode": mode,
        "cases_file": cases_path.name,
        "cases": len(shown),
        "cases_sha256": normalized_sha256(Path(cases_path).read_bytes()),
        "today": data["today"] if mode == FAKE else date.today().isoformat(),
        "corpus": ingest_manifest["corpus"],
        "ingested_listings_sha256": normalized_sha256((context.ingested / "listings.json").read_bytes()),
        "understand_prompt_version": un.UNDERSTAND_PROMPT_VERSION,
        "explainer_prompt_version": ex.EXPLAINER_PROMPT_VERSION,
        "relax_prompt_version": rx.RELAX_PROMPT_VERSION,
        "tools_version": ve.TOOLS_VERSION,
        "language_model": language_model,
        "approved_requests": approved,
    }
    previous = run_manifest.latest_result(results_dir, f"*_e2e-eval_{mode}.json")
    return run_manifest.build("e2e-eval", now, git, configuration, previous)


def write_results(report: Report, manifest: dict, results_dir: Path, now: datetime) -> list[Path]:
    stem = f"{now:%Y-%m-%d_%H%M%S}_e2e-eval_{report.mode}"
    results_dir.mkdir(parents=True, exist_ok=True)
    json_path, md_path = results_dir / f"{stem}.json", results_dir / f"{stem}.md"
    json_path.write_text(json.dumps(report_json(report, manifest), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(markdown(report, report.mode, run_manifest.in_words(manifest)), encoding="utf-8")
    return [json_path, md_path]


# --- the command line ---


def print_plan(plan: dict, used_today: int) -> None:
    print("Real mode calls the model. Planned model requests of each case (an ordinary turn is 2, a turn that ends in")
    print("a question is 1, a command, a reply to an approval and a message that is too long are 0):")
    for row in plan["cases"]:
        print(f"  {row['id']} {row['type']:<18} {row['requests']}")
    print(f"total: {plan['total']} model requests; with every request retried once after a 503, at most {plan['worst_case']}")
    low, middle, high = estimate_tokens(plan["total"])
    print(f"estimated tokens: about {middle:,} tokens ({low:,} to {high:,}), from the four real runs of the agent")
    print(f"used today: {used_today} of {ag.MAX_MODEL_REQUESTS_PER_DAY} (the counter of the agent, {ag.DAILY_PATH.name})")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The end-to-end evaluation set of the agent. Fake models by default.")
    parser.add_argument("--real", action="store_true", help="the real model; refuses unless --approve-requests is given")
    parser.add_argument("--approve-requests", type=int, help="the number of model requests Noa approved for this run")
    parser.add_argument("--only", action="append", help="run only this case id; repeat it for more")
    parser.add_argument("--cases", type=Path, default=CASES_PATH)
    parser.add_argument("--results-dir", type=Path, default=RESULTS_DIR)
    parser.add_argument("--log", type=Path, default=REAL_LOG, help="the run log of a real run")
    parser.add_argument("--no-write", action="store_true", help="print the report and save nothing")
    return parser


def main(
    argv: Optional[list[str]] = None,
    real_models_factory: Callable[[Path, bool], Models] = real_models,
    now: Callable[[], datetime] = datetime.now,
    git: Optional[dict] = None,
    daily_path: Optional[Path] = None,
) -> int:
    """0 = every case passed, 1 = a case failed, 2 = the run was refused or the arguments are wrong."""
    args = build_parser().parse_args(argv)
    try:
        data = load_cases(args.cases)
    except ValueError as error:
        print(f"the cases file is not valid: {error}", file=sys.stderr)
        return 2
    chosen = [case for case in data["cases"] if not args.only or case["id"] in args.only]
    unknown = sorted(set(args.only or []) - {case["id"] for case in data["cases"]})
    if unknown:
        print(f"no such case: {', '.join(unknown)}", file=sys.stderr)
        return 2
    if args.approve_requests is not None and not args.real:
        print("--approve-requests is only for --real", file=sys.stderr)
        return 2

    mode = REAL if args.real else FAKE
    if args.real:
        skipped = [case["id"] for case in chosen if case.get("fake_only")]
        if skipped and len(skipped) == len(chosen):
            print(f"{', '.join(skipped)} runs in fake mode only: nothing to run for real.", file=sys.stderr)
            return 2
        chosen = [case for case in chosen if not case.get("fake_only")]
    context = load_context(ROOT / data["ingested"])
    allowance = models = None
    shared_daily = daily_path or ag.DAILY_PATH
    if args.real:
        plan = plan_of(chosen)
        used = rb.DailyCounter(shared_daily, date.today).used()
        print_plan(plan, used)
        if args.approve_requests is None:
            print("Not run. To run it, add --approve-requests N, with N not less than the total above.")
            return 2
        if args.approve_requests < plan["total"]:
            print(f"Not run: the approved {args.approve_requests} is less than the planned {plan['total']}.")
            return 2
        if used + args.approve_requests > ag.MAX_MODEL_REQUESTS_PER_DAY:
            print(f"Not run: {used} used today and {args.approve_requests} approved pass the daily cap of {ag.MAX_MODEL_REQUESTS_PER_DAY}.")
            return 2
        allowance = RequestAllowance(args.approve_requests)
        models = real_models_factory(context.ingested, True)  # fresh: a measurement run, no cached answer

    with tempfile.TemporaryDirectory() as workdir:
        report = run_all(
            data, context, mode, Path(workdir), only=args.only, allowance=allowance,
            models_for=(lambda case: models) if models else None,
            log_path=args.log if args.real else None, daily_path=shared_daily if args.real else None,
        )
    git = git if git is not None else run_manifest.git_state(ROOT)
    moment = now()
    manifest = build_manifest(
        mode, data, args.cases, context, chosen, moment, git, args.results_dir,
        models.language_model if models else None, args.approve_requests,
    )
    if not args.no_write:
        for path in write_results(report, manifest, args.results_dir, moment):
            print(f"saved: {path}")
    print(markdown(report, mode, run_manifest.in_words(manifest)))
    return 0 if all(result.passed for result in report.results) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the answers are in Hebrew, also when the output is piped
    sys.exit(main())
