"""What is written where: the state of each cost in a listing, field against text (step 1, sub-step 1a).

Plain code, no model calls. This file reads data/text_plan.md; drawing the states for a listing
comes in the next part of the sub-step. Every value in the file is our own decision, with no
source, and is checked here when the file is read.
"""

import re
from dataclasses import dataclass
from fractions import Fraction

import md_tables

STATES = ("field_only", "text_only", "both_match", "both_conflict", "not_mentioned", "vague", "negation")
COSTS = ("vaad", "arnona", "parking", "broker_fee")

# The true statuses generator.py produces for each cost, and those that carry an amount.
TRUE_STATUSES = {
    ("vaad", "extra"), ("arnona", "extra"),
    ("parking", "extra"), ("parking", "included"), ("parking", "none"),
    ("broker_fee", "extra"), ("broker_fee", "none"),
}
AMOUNT_STATUSES = {("vaad", "extra"), ("arnona", "extra"), ("parking", "extra")}

CONFLICT_UP_SHARE = "conflict up, share"
CONFLICT_UP_FACTOR = "conflict up, factor"
CONFLICT_DOWN_FACTOR = "conflict down, factor"
CONFLICT_MIN_GAP = "conflict minimum gap, ILS"
CONFLICT_MIN_AMOUNT = "conflict minimum amount, ILS"

_SHARE = re.compile(r"^(\d+(?:\.\d+)?)%$")
_RANGE = re.compile(r"^(\d+(?:\.\d+)?)–(\d+(?:\.\d+)?)$")

CostStatus = tuple[str, str]


@dataclass(frozen=True)
class ConflictRule:
    up_share: Fraction
    up_factor: tuple[Fraction, Fraction]
    down_factor: tuple[Fraction, Fraction]
    min_gap: int
    min_amount: int


@dataclass(frozen=True)
class PlanParams:
    state_rates: dict[str, Fraction]
    allowed: dict[CostStatus, tuple[str, ...]]
    vague: dict[str, tuple[str, ...]]
    negation: dict[CostStatus, tuple[tuple[str, str], ...]]  # (wording, meaning)
    keywords: dict[str, tuple[str, ...]]
    conflict: ConflictRule


def load_plan_params(text: str) -> PlanParams:
    """Every value in the file, checked. Anything that cannot be read raises an error that names it."""
    allowed = _allowed(text)
    vague = _vague(text)
    negation = _negation(text)
    for (cost, status), states in allowed.items():
        if "vague" in states and not vague.get(cost):
            raise ValueError(f"state vague is allowed for {cost} / {status}, but {cost} has no vague wording")
        if "negation" in states and not negation.get((cost, status)):
            raise ValueError(f"state negation is allowed for {cost} / {status}, but it has no negation wording")

    return PlanParams(
        state_rates=_state_rates(text),
        allowed=allowed,
        vague=vague,
        negation=negation,
        keywords=_keywords(text),
        conflict=_conflict(text),
    )


def _state_rates(text: str) -> dict[str, Fraction]:
    rows = _rows(text, 1, ["State", "Rate"])
    rates: dict[str, Fraction] = {}
    for state, raw in rows:
        if state not in STATES:
            raise ValueError(f"section 1: state {state!r} is not one of {STATES}")
        if state in rates:
            raise ValueError(f"section 1: state {state!r} appears twice")
        rates[state] = _share(f"rate of {state}", raw)
    for state in STATES:
        if state not in rates:
            raise ValueError(f"section 1: state {state!r} is missing")
    if sum(rates.values()) != 1:
        raise ValueError(f"section 1: the rates sum to {float(sum(rates.values())) * 100:g}%, not 100%")
    return rates


def _allowed(text: str) -> dict[CostStatus, tuple[str, ...]]:
    allowed: dict[CostStatus, tuple[str, ...]] = {}
    for cost, status, raw in _rows(text, 2, ["Cost", "True status", "States"]):
        key = (cost, status)
        if key not in TRUE_STATUSES:
            raise ValueError(f"section 2: {cost} / {status} is not a true status the generator produces")
        if key in allowed:
            raise ValueError(f"section 2: {cost} / {status} appears twice")
        states = tuple(state.strip() for state in raw.split(","))
        for state in states:
            if state not in STATES:
                raise ValueError(f"section 2: {cost} / {status}: state {state!r} is not one of {STATES}")
        if len(set(states)) != len(states):
            raise ValueError(f"section 2: {cost} / {status}: a state is listed twice")
        if "both_conflict" in states and key not in AMOUNT_STATUSES:
            raise ValueError(f"section 2: both_conflict needs an amount, and {cost} / {status} has none")
        allowed[key] = states
    for cost, status in sorted(TRUE_STATUSES - set(allowed)):
        raise ValueError(f"section 2: no row for {cost} / {status}")
    return allowed


def _vague(text: str) -> dict[str, tuple[str, ...]]:
    vague: dict[str, list[str]] = {}
    for cost, wording in _rows(text, 3, ["Cost", "Wording"]):
        _cost(cost, 3)
        _wording(wording, vague.get(cost, []), 3)
        vague.setdefault(cost, []).append(wording)
    return {cost: tuple(words) for cost, words in vague.items()}


def _negation(text: str) -> dict[CostStatus, tuple[tuple[str, str], ...]]:
    negation: dict[CostStatus, list[tuple[str, str]]] = {}
    for cost, status, wording, meaning in _rows(text, 4, ["Cost", "True status", "Wording", "Meaning"]):
        _cost(cost, 4)
        if (cost, status) not in TRUE_STATUSES:
            raise ValueError(f"section 4: {cost} / {status} is not a true status the generator produces")
        if meaning != status:
            raise ValueError(f"section 4: {wording!r} means {meaning!r}, but the true status is {status!r}")
        _wording(wording, [w for w, _ in negation.get((cost, status), [])], 4)
        negation.setdefault((cost, status), []).append((wording, meaning))
    return {key: tuple(pairs) for key, pairs in negation.items()}


def _keywords(text: str) -> dict[str, tuple[str, ...]]:
    keywords: dict[str, list[str]] = {}
    for cost, keyword in _rows(text, 5, ["Cost", "Keyword"]):
        _cost(cost, 5)
        _wording(keyword, keywords.get(cost, []), 5)
        keywords.setdefault(cost, []).append(keyword)
    for cost in COSTS:
        if not keywords.get(cost):
            raise ValueError(f"section 5: no keyword for {cost}")
    return {cost: tuple(words) for cost, words in keywords.items()}


def _conflict(text: str) -> ConflictRule:
    rows = dict(_rows(text, 6, ["Item", "Value"]))
    names = [CONFLICT_UP_SHARE, CONFLICT_UP_FACTOR, CONFLICT_DOWN_FACTOR, CONFLICT_MIN_GAP, CONFLICT_MIN_AMOUNT]
    for name in rows:
        if name not in names:
            raise ValueError(f"section 6: row {name!r} is not a known conflict parameter")
    for name in names:
        if name not in rows:
            raise ValueError(f"section 6: conflict parameter {name!r} is missing")

    up = _range(CONFLICT_UP_FACTOR, rows[CONFLICT_UP_FACTOR])
    down = _range(CONFLICT_DOWN_FACTOR, rows[CONFLICT_DOWN_FACTOR])
    if up[0] <= 1:
        raise ValueError(f"section 6: {CONFLICT_UP_FACTOR!r} must be above 1, got {rows[CONFLICT_UP_FACTOR]!r}")
    if down[1] >= 1 or down[0] <= 0:
        raise ValueError(f"section 6: {CONFLICT_DOWN_FACTOR!r} must be between 0 and 1, got {rows[CONFLICT_DOWN_FACTOR]!r}")
    return ConflictRule(
        up_share=_share(CONFLICT_UP_SHARE, rows[CONFLICT_UP_SHARE]),
        up_factor=up,
        down_factor=down,
        min_gap=_positive_int(CONFLICT_MIN_GAP, rows[CONFLICT_MIN_GAP]),
        min_amount=_positive_int(CONFLICT_MIN_AMOUNT, rows[CONFLICT_MIN_AMOUNT]),
    )


# --- helpers ---


def _rows(text: str, number: int, header: list[str]) -> list[list[str]]:
    """The rows of the table of a section, under the expected header, each with as many cells."""
    rows = [md_tables.cells(line) for line in md_tables.section(text, number) if line.startswith("|")]
    rows = [row for row in rows if not md_tables.is_separator(row)]
    if not rows or rows[0] != header:
        raise ValueError(f"section {number}: expected the header {header}, found {rows[0] if rows else None}")
    for row in rows[1:]:
        if len(row) != len(header):
            raise ValueError(f"section {number}: row {row} does not have {len(header)} cells")
    return rows[1:]


def _cost(cost: str, number: int) -> None:
    if cost not in COSTS:
        raise ValueError(f"section {number}: cost {cost!r} is not one of {COSTS}")


def _wording(wording: str, earlier: list[str], number: int) -> None:
    if not wording:
        raise ValueError(f"section {number}: an empty wording")
    if re.search(r"\d", wording):
        raise ValueError(f"section {number}: {wording!r} has a digit; a wording carries no number")
    if wording in earlier:
        raise ValueError(f"section {number}: {wording!r} is listed twice")


def _share(name: str, raw: str) -> Fraction:
    match = _SHARE.match(raw)
    if match is None or Fraction(match.group(1)) > 100:
        raise ValueError(f"{name!r}: cannot read {raw!r} as a share between 0% and 100% (conflict or rate)")
    return Fraction(match.group(1)) / 100


def _range(name: str, raw: str) -> tuple[Fraction, Fraction]:
    match = _RANGE.match(raw)
    if match is None:
        raise ValueError(f"section 6: {name!r}: cannot read {raw!r} as a range low–high (conflict)")
    low, high = Fraction(match.group(1)), Fraction(match.group(2))
    if low >= high:
        raise ValueError(f"section 6: {name!r}: the low end of {raw!r} is not below the high end (conflict)")
    return low, high


def _positive_int(name: str, raw: str) -> int:
    if not raw.isdigit() or int(raw) < 1:
        raise ValueError(f"section 6: {name!r}: cannot read {raw!r} as a positive whole number (conflict)")
    return int(raw)
