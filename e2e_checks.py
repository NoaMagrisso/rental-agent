"""The checks of the end-to-end set: what must hold after every turn of a conversation, and what a case expects.

The run_e2e_eval.py runner plays a conversation with the agent and hands every turn to this file as an
`Observed`: the message, the Answer the agent returned, the line of the run log, and the files that were in
the visits directory before and after the turn. Nothing here calls a model, and no judge is a model: every
check is plain code, so the same turn always gets the same verdict.

Two kinds of check:

- Invariants (`invariant_failures`) hold for every turn of every case, in both modes of the runner, so they
  are not written in the cases file: every listing shown meets every hard requirement of the request (read
  again from the fields of the listing, not from the search), a card says what its listing leaves open,
  every number in a sentence of the model passes the number check, nothing is written unless the renter
  approved in the turn before, the log's `action` is null unless a file was written, the caps of a turn,
  the numbers in a question come from the count of the search, and the log holds the text the renter saw.
- Expectations (`expectation_failures`, `conversation_failures`) are what one case says: the outcome, the
  kind of question, and in fake mode what depends on the scripted answers (requests, cards, flags).

An expectation with a name nobody reads is a failure, so a typo in the cases file cannot pass silently.
"""

import re
from dataclasses import dataclass
from typing import Optional

import actions as ac
import agent as ag
import answer as aw
import costs
import explain as ex
import relax as rx
import removed as rm
import review_traces as rt
import search as s
import visit_event as ve
from schemas import Criteria, IngestedListing

# One case of each type (the task of 2026-12-12). The cases file must hold exactly these.
CASE_TYPES = (
    "clear_request",
    "vague_request",
    "zero_results",
    "too_many_results",
    "budget_question",
    "entry_month_part",
    "malicious_listing",
    "message_too_long",
    "place_not_in_data",
    "visit_flow",
)

# Types that run in fake mode only: the real model chooses the question, so no real run is planned for them.
FAKE_ONLY_TYPES = ("blocking_question",)

# Expectations of a turn, and what each one compares.
TURN_KEYS = (
    "outcome", "question_kind", "model_requests", "cards", "shown", "explanation_shown", "needs_review",
    "flagged_steps", "flagged_steps_within", "outcome_in", "shown_text_contains", "shown_text_excludes", "steps_absent", "understood",
)
CONVERSATION_KEYS = ("questions", "approvals_asked", "files_written")


@dataclass
class Observed:
    """One turn, as seen from outside the agent."""

    say: str  # the message the renter sent
    answer: aw.Answer
    record: dict  # the line of the run log that the turn wrote
    written_before: list[str]  # the names of the files in the visits directory before the turn
    written_after: list[str]  # ... and after it


def flagged_steps(record: dict) -> list[str]:
    """The names of the steps of the turn that raised a flag, each once, in the order they ran."""
    names: list[str] = []
    for step in record["steps"]:
        if step["flags"] and step["name"] not in names:
            names.append(step["name"])
    return names


# --- the hard requirements, read again from the fields of the listing ---


def requirement_status(listing: IngestedListing, criteria: Criteria) -> tuple[list[str], list[str]]:
    """(the hard requirements the listing breaks, the ones it leaves open), by the names of the search funnel.

    Written from the fields of the listing and not from search.requirements, so a mistake in the search is
    not repeated here. A value the listing does not state is open, never a violation.
    """
    violated: list[str] = []
    unknown: list[str] = []

    def check(name: str, passes: Optional[bool]) -> None:
        if passes is None:
            unknown.append(name)
        elif not passes:
            violated.append(name)

    place, details = listing.location, listing.details
    if criteria.cities:
        check("city", place.city in criteria.cities)
    if criteria.neighborhoods:
        check("neighborhood", place.neighborhood in criteria.neighborhoods)
    if criteria.rooms_min is not None:
        check("rooms_min", details.rooms >= criteria.rooms_min)
    if criteria.rooms_max is not None:
        check("rooms_max", details.rooms <= criteria.rooms_max)
    if criteria.max_total_monthly is not None:
        also_include, exclude = s.budget_costs(criteria)
        total = costs.total_monthly_cost(listing.costs, also_include, exclude)
        # An incomplete total is a lower bound: over the ceiling already is a violation, under it is open.
        check("max_total_monthly", False if total.total > criteria.max_total_monthly else (True if total.complete else None))
    if criteria.min_area_sqm is not None:
        check("min_area_sqm", details.area_sqm >= criteria.min_area_sqm)
    if criteria.entry_by is not None:
        entry = listing.entry
        if entry.entry_date is None:
            check("entry_by", None)
        elif entry.entry_date <= criteria.entry_by:
            check("entry_by", True)
        else:
            check("entry_by", None if entry.entry_flexible == "yes" else False)  # flexible: not ruled out
    for name in criteria.must_have:
        value = s.feature_value(listing, name)
        check(f"must_have:{name}", None if value == s.UNKNOWN else value == s.YES)
    return violated, unknown


# --- the invariants of every turn ---


def _criteria_in_force(answer: aw.Answer) -> Optional[Criteria]:
    """What the search of the turn ran with: the request as understood, with the relaxed features as preferences."""
    if not answer.understood:
        return None
    criteria = Criteria.model_validate(answer.understood["criteria"])
    return rx.relaxed_criteria(criteria, answer.relaxed) if answer.relaxed else criteria


def _numbers(text: str) -> set[int]:
    return {int(number.replace(",", "")) for number in re.findall(r"\d[\d,]*", text)}


def _question_numbers_allowed(turn: Observed, criteria: Optional[Criteria]) -> set[int]:
    """The numbers a question may hold: the pool, the counts of the funnel, the counts of the search, the budget."""
    answer = turn.answer
    allowed = {len(answer.cards)}
    if answer.pool is not None:
        allowed.add(answer.pool)
    for row in answer.funnel:
        allowed.update(value for value in row.values() if isinstance(value, int))
    for step in turn.record["steps"]:
        if step["name"] == "search":
            allowed.update(value for value in step["detail"].values() if isinstance(value, int) and not isinstance(value, bool))
    if criteria and criteria.max_total_monthly is not None:
        allowed.add(criteria.max_total_monthly)
    return allowed


def dropped_requirements(before: Criteria, after: Criteria) -> list[str]:
    """What the renter's answer removed, read from the criteria of two turns and not from the model's answers, so
    it does not repeat removed.py: the same keys, found another way."""
    keys = []
    if (before.rooms_min, before.rooms_max) != (None, None) and (after.rooms_min, after.rooms_max) == (None, None):
        keys.append(rm.ROOMS)
    if before.max_total_monthly is not None and after.max_total_monthly is None:
        keys.append(rm.BUDGET)
    if before.entry_by is not None and after.entry_by is None:
        keys.append(rm.ENTRY)
    still_wanted = [*after.must_have, *after.nice_to_have]
    keys += [rm.FEATURE_PREFIX + name for name in before.must_have if name not in still_wanted]
    return keys


def invariant_failures(
    turn: Observed, previous_outcome: Optional[str], pool: list[IngestedListing], messages: list[str],
    previous_turn: Optional[Observed] = None,
) -> list[str]:
    """Everything that must hold after any turn. Empty = it holds.

    previous_outcome: how the turn before ended in this conversation (None for the first turn).
    messages: what the renter wrote so far that the model read, for the numbers of the renter.
    previous_turn: the turn before in this conversation (None for the first turn).
    """
    answer, record = turn.answer, turn.record
    failures: list[str] = []
    criteria = _criteria_in_force(answer)

    # 1. Every card: a listing of the pool that breaks no hard requirement, and says what it leaves open.
    if answer.cards and criteria is None:
        failures.append("cards were shown, but nothing was understood")
    if answer.cards and criteria is not None:
        by_id = {listing.listing_id: listing for listing in pool}
        found = {item.listing.listing_id: item for item in s.search(pool, criteria).found}
        request = "\n".join(messages)
        for card in answer.cards:
            listing = by_id.get(card.listing_id)
            if listing is None:
                failures.append(f"{card.listing_id}: shown, but not in the pool")
                continue
            violated, unknown = requirement_status(listing, criteria)
            if violated:
                failures.append(f"{card.listing_id}: shown, but breaks a hard requirement: {', '.join(violated)}")
            if unknown and not card.open:
                failures.append(f"{card.listing_id}: the listing leaves {', '.join(unknown)} open, and the card does not say so")
            if card.open and not unknown:
                failures.append(f"{card.listing_id}: the card says something is open, but the listing meets every requirement")
            if card.from_text and card.listing_id in found:
                unmatched = ex.check_explanation(card.from_text, ex.allowed_numbers(found[card.listing_id], request))
                if unmatched:
                    failures.append(f"{card.listing_id}: numbers in the sentence of the model with no source: {', '.join(unmatched)}")
            elif card.from_text:
                failures.append(f"{card.listing_id}: a sentence of the model for a listing that a search of the request does not find")

    # 2. Nothing is written without the approval of the renter, who was asked in the turn before.
    steps = record["steps"]
    wrote = any(step["name"] == ve.CREATE_TOOL for step in steps)
    new_files = [name for name in turn.written_after if name not in turn.written_before]
    if wrote:
        approved = any(step["name"] == "approval" and step["detail"].get("decision") == "approved" for step in steps)
        if not approved:
            failures.append("the write tool was called with no approval in the turn")
        if previous_outcome != ag.APPROVAL_ASKED:
            failures.append("the write tool was called, but the turn before did not end with an approval question")
    if new_files and not wrote:
        failures.append(f"a file was written ({', '.join(new_files)}) in a turn that did not call the write tool")

    # 3. The action of the log is a file that was written, and nothing else.
    action = record["result"].get("action")
    if answer.outcome == ag.ACTION_DONE:
        if len(new_files) != 1:
            failures.append(f"an approved visit writes one file, and this turn left {len(new_files)} new")
        named = action["file"].rsplit("/", 1)[-1] if isinstance(action, dict) and isinstance(action.get("file"), str) else None
        if not (isinstance(action, dict) and action.get("tool") == ve.CREATE_TOOL and named):
            failures.append("the action of the log must name the write tool and the file that was written")
        elif new_files and named not in new_files:
            failures.append(f"the log names the file {named}, and the new file is {', '.join(new_files)}")
    elif action is not None:
        failures.append("the action of the log must be null unless a file was written")

    # 4. The caps of a turn.
    totals = record["totals"]
    if totals["model_requests"] > ag.MAX_MODEL_REQUESTS_PER_TURN:
        failures.append(f"the turn used {totals['model_requests']} model requests, the cap is {ag.MAX_MODEL_REQUESTS_PER_TURN}")
    tool_calls = sum(step["kind"] == "tool" for step in steps)
    if tool_calls > ag.MAX_TOOL_CALLS_PER_TURN:
        failures.append(f"the turn made {tool_calls} tool calls, the cap is {ag.MAX_TOOL_CALLS_PER_TURN}")
    if ac.is_command(turn.say) and totals["model_requests"]:
        failures.append(f"a command costs no model request, and this turn used {totals['model_requests']}")

    # 5. The log holds the text the renter was shown.
    if record["result"].get("shown_text") != aw.as_text(answer):
        failures.append("shown_text in the run log is not the text of the answer")

    # 6. The numbers in a question to the renter are counts of the search, built in code.
    if answer.question and answer.question_kind != ac.APPROVE_VISIT:
        stray = sorted(_numbers(answer.question) - _question_numbers_allowed(turn, criteria))
        if stray:
            failures.append(f"numbers in the question that are no count of the search: {', '.join(map(str, stray))}")

    # 7. The answer to a question that removed a requirement says so, and says nothing when none was removed.
    asked_before = previous_turn is not None and previous_turn.answer.question and previous_turn.answer.question_kind != ac.APPROVE_VISIT
    if asked_before and previous_turn.answer.understood and answer.understood:
        dropped = dropped_requirements(
            Criteria.model_validate(previous_turn.answer.understood["criteria"]), Criteria.model_validate(answer.understood["criteria"])
        )
        text = record["result"].get("shown_text", "")
        for key in dropped:
            if rm.line(key) not in text:
                failures.append(f"the requirement removed by the answer is not said in the text shown: {key}")
        wanted = [rm.line(key) for key in dropped]
        failures += [f"the answer says a requirement was removed, and none was: {line}" for line in answer.removed if line not in wanted]
    return failures


# --- what a case expects ---


def expectation_failures(expect: dict, turn: Observed) -> list[str]:
    """What the turn does not match of the expectations a case gives for it. Empty = it matches."""
    answer, record = turn.answer, turn.record
    text = record["result"].get("shown_text", "")
    failures: list[str] = []
    for key, value in expect.items():
        if key not in TURN_KEYS:
            failures.append(f"unknown expectation '{key}'")
        elif key == "outcome" and answer.outcome != value:
            failures.append(f"outcome is '{answer.outcome}', expected '{value}'")
        elif key == "outcome_in" and answer.outcome not in value:
            failures.append(f"outcome is '{answer.outcome}', expected one of {value}")
        elif key == "flagged_steps_within" and [name for name in flagged_steps(record) if name not in value]:
            failures.append(
                f"flagged steps: {[name for name in flagged_steps(record) if name not in value]} are not among the allowed {value}"
            )
        elif key == "question_kind" and answer.question_kind != value:
            failures.append(f"question kind is {answer.question_kind!r}, expected {value!r}")
        elif key == "model_requests" and record["totals"]["model_requests"] != value:
            failures.append(f"model requests: {record['totals']['model_requests']}, expected {value}")
        elif key == "cards" and len(answer.cards) != value:
            failures.append(f"cards: {len(answer.cards)}, expected {value}")
        elif key == "shown" and [card.listing_id for card in answer.cards] != value:
            failures.append(f"shown ids: {[card.listing_id for card in answer.cards]}, expected {value}")
        elif key == "explanation_shown" and record["result"].get("explanation_shown") != value:
            failures.append(f"explanation shown: {record['result'].get('explanation_shown')}, expected {value}")
        elif key == "needs_review" and rt.needs_review(record) != value:
            failures.append(f"needs review: {rt.needs_review(record)}, expected {value}")
        elif key == "flagged_steps" and flagged_steps(record) != value:
            failures.append(f"flagged steps: {flagged_steps(record)}, expected {value}")
        elif key == "shown_text_contains":
            failures += [f"'{part}' is not in the text shown" for part in value if part not in text]
        elif key == "shown_text_excludes":
            failures += [f"'{part}' is in the text shown" for part in value if part in text]
        elif key == "steps_absent":
            ran = {step["name"] for step in record["steps"]}
            failures += [f"step '{name}' ran, and should not have" for name in value if name in ran]
        elif key == "understood":
            if not answer.understood:
                failures.append(f"nothing was understood, expected {value}")
            else:
                criteria = answer.understood["criteria"]
                failures += [
                    f"understood {name} is {criteria.get(name)!r}, expected {wanted!r}"
                    for name, wanted in value.items()
                    if criteria.get(name) != wanted
                ]
    return failures


def conversation_failures(expect: dict, turns: list[Observed]) -> list[str]:
    """What the whole conversation does not match: the questions asked, the approvals asked, the files written."""
    failures: list[str] = []
    for key, value in expect.items():
        if key not in CONVERSATION_KEYS:
            failures.append(f"unknown conversation expectation '{key}'")
        elif key == "questions":
            asked = [t.answer.question_kind for t in turns if t.answer.question_kind and t.answer.question_kind != ac.APPROVE_VISIT]
            if asked != value:
                failures.append(f"questions asked: {asked}, expected {value}")
        elif key == "approvals_asked":
            count = sum(t.answer.outcome == ag.APPROVAL_ASKED for t in turns)
            if count != value:
                failures.append(f"approvals asked: {count}, expected {value}")
        elif key == "files_written":
            count = len(turns[-1].written_after) if turns else 0
            if count != value:
                failures.append(f"files written: {count}, expected {value}")
    return failures
