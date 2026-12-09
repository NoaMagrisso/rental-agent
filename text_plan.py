"""What is written where: the state of each cost in a listing, field against text (step 1, sub-step 1a).

Plain code, no model calls. This file reads data/text_plan.md, and draws for each listing the
state of each cost: what the field shows, what the writer of the text is told, and what the
extraction is expected to answer. Every value in the file is our own decision, with no source,
and is checked here when the file is read.
"""

import random
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal, Optional

from pydantic import BaseModel

import md_tables
from assumptions import CONDITIONS
from pricing import round_half_up
from schemas import CostItem, FieldCosts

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

# The style of the text (sections 7 to 9). The facts keep this order in the plan and the instruction.
LENGTHS = ("very_short", "medium", "long")
TONES = ("matter_of_fact", "warm", "enthusiastic", "terse", "broker")
ALWAYS_FACTS = ("city", "rooms")
OPTIONAL_FACTS = ("neighborhood", "street", "floor", "area", "features", "furnished")
FACTS = ALWAYS_FACTS + OPTIONAL_FACTS
BROKER_TONE = "broker"  # only for a listing of a broker office

# Planted features (section 10): single words the text states or must not state. The only words of
# this file that also appear in the test listings, by the author's decision (2026-12-08).
PLANTED = ("bright", "quiet", "renovated")
ANY_CONDITION = "any"

# Whole-word keyword matching: up to two prefix letters before the keyword, no Hebrew letter
# around it. The same letters as data/text_noise.md (a test checks that the two agree).
PREFIX_LETTERS = frozenset("ובהלמשכ")
MAX_PREFIX_LETTERS = 2

# States in which the field shows the true value; in all others the field is left empty (unknown).
FIELD_STATES = ("field_only", "both_match", "both_conflict")
# States in which the text must not name the cost at all.
SILENT_STATES = ("field_only", "not_mentioned")

UNKNOWN = CostItem(status="unknown")


def mentions(text: str, keyword: str) -> bool:
    """True when the keyword appears in the text as a whole word, possibly after prefix letters."""
    return mention_count(text, keyword) > 0


def mention_count(text: str, keyword: str) -> int:
    """How many times the keyword appears in the text as a whole word, possibly after prefix letters."""
    prefixes = "".join(sorted(PREFIX_LETTERS))
    pattern = rf"(?<![א-ת])[{prefixes}]{{0,{MAX_PREFIX_LETTERS}}}{re.escape(keyword)}(?![א-ת])"
    return len(re.findall(pattern, text))


class ExpectedCost(BaseModel):
    """The answer the extraction should give for one cost, from the field and the text together.

    conflict_amounts is set only in both_conflict: (field amount, text amount). The conflict is
    flagged, not decided, so amount stays empty.
    """

    status: Literal["included", "extra", "none", "unknown"]
    amount: Optional[int] = None
    period_months: Optional[int] = None
    months_of_rent: Optional[float] = None
    wording: Optional[str] = None
    conflict_amounts: Optional[tuple[int, int]] = None


class CostPlan(BaseModel):
    """One cost in one listing: its state, what the writer is told, and the expected answer."""

    state: Literal[STATES]
    text_status: Optional[str] = None  # what the text must say, None when the text says no value
    text_amount: Optional[int] = None
    text_period_months: Optional[int] = None
    text_months_of_rent: Optional[float] = None
    wording: Optional[str] = None  # a vague or negation wording the text must carry
    forbidden_keywords: list[str]  # keywords the text must not contain
    expected: ExpectedCost


class CostsPlan(BaseModel):
    vaad: CostPlan
    arnona: CostPlan
    parking: CostPlan
    broker_fee: CostPlan


class StylePlan(BaseModel):
    """How the text is written: its length, its tone, and the facts given to the writer, in FACTS order."""

    length: Literal[LENGTHS]
    tone: Literal[TONES]
    facts: list[Literal[FACTS]]


class PlantedFeature(BaseModel):
    """One planted feature of one listing (section 10).

    value is the truth. The word is in the text only when in_text, and is forbidden otherwise, so
    the extraction is expected to answer yes only when in_text.
    """

    word: str
    value: Literal["yes", "unknown"]
    in_text: bool
    expected: Literal["yes", "unknown"]


class PlantedPlan(BaseModel):
    bright: PlantedFeature
    quiet: PlantedFeature
    renovated: PlantedFeature


class TextPlan(BaseModel):
    """What is written where, for one listing. Stored in the answer sheet only."""

    costs: CostsPlan
    style: StylePlan
    planted: PlantedPlan


def conflict_amount(true_amount: int, rng: random.Random, rule: "ConflictRule", rounding: int) -> int:
    """Another amount for the text, never equal to the true one (data/text_plan.md, section 6)."""
    up = rng.random() < rule.up_share
    low, high = rule.up_factor if up else rule.down_factor
    factor = low + (high - low) * Fraction(rng.random())
    amount = round_half_up(true_amount * factor, rounding)
    if up:
        amount = max(amount, true_amount + rule.min_gap)
    else:
        amount = max(min(amount, true_amount - rule.min_gap), rule.min_amount)
    if amount == true_amount:
        amount = true_amount + rule.min_gap
    return amount


def draw_state(cost: str, status: str, rng: random.Random, params: "PlanParams") -> str:
    """One state among those allowed for the true status, at the rates of section 1 scaled to them."""
    allowed = params.allowed[(cost, status)]
    total = sum(params.state_rates[state] for state in allowed)
    r = rng.random()
    cumulative = Fraction(0)
    for state in allowed:
        cumulative += params.state_rates[state] / total
        if r < cumulative:
            return state
    return allowed[-1]  # not reached: the scaled rates sum to 1 and r < 1


def plan_cost(
    cost: str, true: CostItem, state: str, rng: random.Random, params: "PlanParams", rounding: int
) -> tuple[CostItem, CostPlan]:
    """What the field shows for one cost in the given state, and its plan."""
    if state not in params.allowed[(cost, true.status)]:
        raise ValueError(f"{cost} / {true.status}: state {state!r} is not allowed, only {params.allowed[(cost, true.status)]}")

    told = dict(
        text_status=true.status,
        text_amount=true.amount,
        text_period_months=true.period_months,
        text_months_of_rent=true.months_of_rent,
    )
    expected_true = ExpectedCost(
        status=true.status, amount=true.amount, period_months=true.period_months, months_of_rent=true.months_of_rent
    )
    forbidden = list(params.keywords[cost]) if state in SILENT_STATES else []

    if state in ("field_only", "both_match", "text_only"):
        cost_plan = CostPlan(
            state=state, forbidden_keywords=forbidden, expected=expected_true, **({} if state == "field_only" else told)
        )
    elif state == "both_conflict":
        other = conflict_amount(true.amount, rng, params.conflict, rounding)
        cost_plan = CostPlan(
            state=state,
            **{**told, "text_amount": other},
            forbidden_keywords=forbidden,
            expected=ExpectedCost(status=true.status, conflict_amounts=(true.amount, other)),
        )
    elif state == "not_mentioned":
        cost_plan = CostPlan(state=state, forbidden_keywords=forbidden, expected=ExpectedCost(status="unknown"))
    elif state == "vague":
        wordings = params.vague[cost]
        wording = wordings[rng.randrange(len(wordings))]
        cost_plan = CostPlan(
            state=state,
            wording=wording,
            forbidden_keywords=forbidden,
            expected=ExpectedCost(status="unknown", wording=wording),
        )
    else:  # negation
        pairs = params.negation[(cost, true.status)]
        wording, meaning = pairs[rng.randrange(len(pairs))]
        cost_plan = CostPlan(
            state=state, wording=wording, forbidden_keywords=forbidden, expected=ExpectedCost(status=meaning)
        )

    shown = true if state in FIELD_STATES else UNKNOWN
    return shown, cost_plan


def plan_costs(
    true_costs: FieldCosts, rng: random.Random, params: "PlanParams", rounding: int
) -> tuple[FieldCosts, CostsPlan]:
    """The shown field costs and the plan of each cost. The rent is always shown as it is.

    The costs are planned in a fixed order (COSTS), each drawing its state and then its details,
    so the same rng gives the same plan.
    """
    shown: dict[str, CostItem] = {}
    plans: dict[str, CostPlan] = {}
    for cost in COSTS:
        true = getattr(true_costs, cost)
        state = draw_state(cost, true.status, rng, params)
        shown[cost], plans[cost] = plan_cost(cost, true, state, rng, params, rounding)
    return FieldCosts(rent_monthly=true_costs.rent_monthly, **shown), CostsPlan(**plans)


def draw_style(rng: random.Random, params: "PlanParams", advertiser_type: str) -> StylePlan:
    """The length, the tone and the facts given to the writer. Drawn in this order, after the costs.

    The broker tone is left out for a private owner, and the other tone rates are scaled to sum to 1.
    A length with a minimum of facts (section 7) draws the facts again until it has enough.
    """
    length = _draw(rng, {name: rate for name, (rate, _) in params.lengths.items()})
    tones = {name: rate for name, (rate, _) in params.tones.items()}
    if advertiser_type != "broker_office":
        tones.pop(BROKER_TONE)
    tone = _draw(rng, tones)
    # Facts too few for the length are drawn again, from the same rng, until there are enough.
    while True:
        optional = [fact for fact in OPTIONAL_FACTS if rng.random() < params.fact_rates[fact]]
        if len(ALWAYS_FACTS) + len(optional) >= params.min_facts[length]:
            return StylePlan(length=length, tone=tone, facts=list(ALWAYS_FACTS) + optional)


def draw_planted(rng: random.Random, params: "PlanParams", condition: str) -> PlantedPlan:
    """Bright, quiet and renovated: each true or unknown, and, when true, in the text or not.

    Drawn after the style, two draws for each feature whatever its condition, so the condition of
    a listing never moves the draws after it. A feature with a condition is true only under it.
    """
    drawn = {}
    for name in PLANTED:
        rule = params.planted[name]
        yes_draw, text_draw = rng.random(), rng.random()
        yes = (rule.only_when is None or condition == rule.only_when) and yes_draw < rule.yes_rate
        in_text = yes and text_draw < rule.in_text_rate
        drawn[name] = PlantedFeature(
            word=rule.word,
            value="yes" if yes else "unknown",
            in_text=in_text,
            expected="yes" if in_text else "unknown",
        )
    return PlantedPlan(**drawn)


def _draw(rng: random.Random, rates: dict[str, Fraction]) -> str:
    """One name, by its rate; the rates are scaled to sum to 1."""
    total = sum(rates.values())
    r = rng.random()
    cumulative = Fraction(0)
    for name, rate in rates.items():
        cumulative += rate / total
        if r < cumulative:
            return name
    return name  # not reached: the scaled rates sum to 1 and r < 1


@dataclass(frozen=True)
class ConflictRule:
    up_share: Fraction
    up_factor: tuple[Fraction, Fraction]
    down_factor: tuple[Fraction, Fraction]
    min_gap: int
    min_amount: int


@dataclass(frozen=True)
class PlantedRule:
    word: str
    yes_rate: Fraction
    only_when: Optional[str]  # a condition; None means any condition
    in_text_rate: Fraction  # of a feature that is yes


@dataclass(frozen=True)
class PlanParams:
    state_rates: dict[str, Fraction]
    allowed: dict[CostStatus, tuple[str, ...]]
    vague: dict[str, tuple[str, ...]]
    negation: dict[CostStatus, tuple[tuple[str, str], ...]]  # (wording, meaning)
    keywords: dict[str, tuple[str, ...]]
    conflict: ConflictRule
    lengths: dict[str, tuple[Fraction, str]]  # (rate, instruction)
    min_facts: dict[str, int]  # per length: facts given at least, city and rooms included
    fact_rates: dict[str, Fraction]  # the optional facts only
    tones: dict[str, tuple[Fraction, str]]  # (rate, instruction)
    planted: dict[str, PlantedRule]


def load_plan_params(text: str) -> PlanParams:
    """Every value in the file, checked. Anything that cannot be read raises an error that names it."""
    allowed = _allowed(text)
    vague = _vague(text)
    length_rows = _rows(text, 7, ["Length", "Rate", "Instruction", "Minimum facts"])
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
        lengths=_named_rates([row[:3] for row in length_rows], 7, LENGTHS),
        min_facts=_min_facts(length_rows),
        fact_rates=_fact_rates(text),
        tones=_named_rates(_rows(text, 9, ["Tone", "Rate", "Instruction"]), 9, TONES),
        planted=_planted(text),
    )


def _planted(text: str) -> dict[str, PlantedRule]:
    """Each planted feature once, with one word (no space, no digit) used by no other feature."""
    found: dict[str, PlantedRule] = {}
    for name, word, yes, only_when, in_text in _rows(text, 10, ["Planted", "Word", "Yes", "Only when", "In text"]):
        if name not in PLANTED:
            raise ValueError(f"section 10: {name!r} is not one of {PLANTED}")
        if name in found:
            raise ValueError(f"section 10: {name!r} appears twice")
        if not word or " " in word or re.search(r"\d", word):
            raise ValueError(f"section 10: the word of {name!r} must be one word with no digit, got {word!r}")
        if word in [rule.word for rule in found.values()]:
            raise ValueError(f"section 10: the word {word!r} is listed twice")
        if only_when != ANY_CONDITION and only_when not in CONDITIONS:
            raise ValueError(f"section 10: {name!r}: {only_when!r} is not {ANY_CONDITION!r} or a condition {CONDITIONS}")
        found[name] = PlantedRule(
            word=word,
            yes_rate=_share(f"section 10: yes rate of {name}", yes),
            only_when=None if only_when == ANY_CONDITION else only_when,
            in_text_rate=_share(f"section 10: in-text rate of {name}", in_text),
        )
    for name in PLANTED:
        if name not in found:
            raise ValueError(f"section 10: {name!r} is missing")
    return {name: found[name] for name in PLANTED}


def _min_facts(rows: list[list[str]]) -> dict[str, int]:
    """The minimum facts of each length: at least city and rooms, at most every fact."""
    found = {}
    for name, _, _, raw in rows:
        if not raw.isdigit() or not len(ALWAYS_FACTS) <= int(raw) <= len(FACTS):
            raise ValueError(
                f"section 7: minimum facts of {name!r} must be a whole number from {len(ALWAYS_FACTS)} "
                f"to {len(FACTS)}, got {raw!r}"
            )
        found[name] = int(raw)
    return {name: found[name] for name in LENGTHS if name in found}


def _named_rates(rows: list[list[str]], number: int, names: tuple[str, ...]) -> dict[str, tuple[Fraction, str]]:
    """Rows of name, rate and instruction: every name exactly once, rates summing to 100%."""
    found: dict[str, tuple[Fraction, str]] = {}
    for name, raw, instruction in rows:
        if name not in names:
            raise ValueError(f"section {number}: {name!r} is not one of {names}")
        if name in found:
            raise ValueError(f"section {number}: {name!r} appears twice")
        _wording(instruction, [text for _, text in found.values()], number)
        found[name] = (_share(f"rate of {name}", raw), instruction)
    for name in names:
        if name not in found:
            raise ValueError(f"section {number}: {name!r} is missing")
    total = sum(rate for rate, _ in found.values())
    if total != 1:
        raise ValueError(f"section {number}: the rates sum to {float(total) * 100:g}%, not 100%")
    return {name: found[name] for name in names}


def _fact_rates(text: str) -> dict[str, Fraction]:
    """Each optional fact with the rate at which it is given to the writer."""
    rates: dict[str, Fraction] = {}
    for fact, raw in _rows(text, 8, ["Fact", "Rate"]):
        if fact not in OPTIONAL_FACTS:
            raise ValueError(f"section 8: {fact!r} is not an optional fact {OPTIONAL_FACTS} (city and rooms are always given)")
        if fact in rates:
            raise ValueError(f"section 8: {fact!r} appears twice")
        rates[fact] = _share(f"rate of {fact}", raw)
    for fact in OPTIONAL_FACTS:
        if fact not in rates:
            raise ValueError(f"section 8: {fact!r} is missing")
    return {fact: rates[fact] for fact in OPTIONAL_FACTS}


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
