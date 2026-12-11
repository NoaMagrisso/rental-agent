"""Deterministic cost rules. Everything here is plain code covered by unit tests.

Every cost has the same shape (schemas.CostItem). What differs between costs
lives in one table, COST_RULES, so adding a cost means adding a row, not new logic.
"""

from dataclasses import dataclass, field
from typing import Optional

from schemas import CostItem, Costs, MergedCosts

LEASE_MONTHS = 12  # a one-time cost is spread over a 12-month lease

# in_total:               counted against the renter's ceiling by default
# one_time:               paid once and spread over the lease, instead of every month
# default_period_months:  used when the listing gives an amount without a period (None = do not assume)
# default_months_of_rent: used when the listing gives neither an amount nor a multiple of the rent (None = do not assume)
COST_RULES = {
    "vaad":       {"in_total": True,  "one_time": False, "default_period_months": 1,    "default_months_of_rent": None},
    "arnona":     {"in_total": False, "one_time": False, "default_period_months": None, "default_months_of_rent": None},
    # Parking charged on top of the rent is counted like vaad (Noa, 2026-12-10).
    "parking":    {"in_total": True,  "one_time": False, "default_period_months": 1,    "default_months_of_rent": None},
    "broker_fee": {"in_total": True,  "one_time": True,  "default_period_months": None, "default_months_of_rent": 1},
}

# Costs, the frozen structure of the Hebrew test, was sent to the model without parking and stays so.
# For it, and only for it, these rules are skipped. Any other missing cost is a bug and raises.
NOT_IN_HEBREW_TEST = ("parking",)

# Notes attached to each cost line. The agent turns them into Hebrew sentences for the renter.
NOTE_INCLUDED = "included_in_rent"
NOTE_NONE = "no_such_cost"
NOTE_UNKNOWN = "unknown"
NOTE_ADDED = "added_to_total"
NOTE_ADDED_ESTIMATED = "added_to_total_estimated"
NOTE_AMOUNT_MISSING = "extra_but_amount_missing"
NOTE_SHOWN_SEPARATELY = "shown_separately"


@dataclass
class CostLine:
    """What happened with one cost."""

    status: str
    monthly: Optional[float]  # monthly figure when it is known, even if it is not part of the total
    added_to_total: float
    note: str
    wording: Optional[str]  # the listing's own words, e.g. "סמלי"


@dataclass
class MissingCost:
    """A charge the listing says exists, counted in the total, but with no amount.

    wording is the listing's own words about it (for example "ועד בית צנוע"). It is shown as
    the listing's claim and is never turned into a number.
    """

    name: str
    wording: Optional[str]


@dataclass
class CostBreakdown:
    """The monthly cost of a listing, split into its parts.

    When a cost in the total has no amount, total is a lower bound: complete is False and the
    cost is listed in missing (Noa, 2026-12-10). Nothing is assumed for it.
    """

    total: Optional[float]  # what is compared with the renter's ceiling; None if the rent is unknown
    rent: Optional[int]
    lines: dict[str, CostLine]
    missing: list[MissingCost] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not self.missing


def monthly_amount(amount: Optional[float], period_months: Optional[int]) -> Optional[float]:
    """Convert an amount that covers several months to a monthly figure.

    Returns None when the amount or its period is unknown: an unknown
    value stays unknown and is never guessed.
    """
    if amount is None or period_months is None:
        return None
    if period_months < 1:
        raise ValueError(f"period_months must be at least 1, got {period_months}")
    return amount / period_months


def _monthly_and_estimated(item: CostItem, rule: dict, rent: Optional[int]) -> tuple[Optional[float], bool]:
    """Monthly figure of an extra cost, and whether it rests on an assumption instead of what the listing says."""
    # Step 1: the amount. Written as a number, written as a multiple of the rent, or assumed.
    amount: Optional[float] = item.amount
    estimated = False
    if amount is None and rent is not None:
        if item.months_of_rent is not None:
            amount = rent * item.months_of_rent
        elif rule["default_months_of_rent"] is not None:
            amount = rent * rule["default_months_of_rent"]
            estimated = True
    if amount is None:
        return None, False

    # Step 2: spread it over months.
    if rule["one_time"]:
        return amount / LEASE_MONTHS, estimated
    period = item.period_months if item.period_months is not None else rule["default_period_months"]
    return monthly_amount(amount, period), estimated


def monthly_figure(name: str, item: CostItem, rent: Optional[int]) -> Optional[float]:
    """Monthly figure of one extra cost under its rule, or None when it cannot be computed.

    Used to compare what two sources say about the same cost (merge_costs.py).
    """
    return _monthly_and_estimated(item, COST_RULES[name], rent)[0]


def _cost_line(item: CostItem, rule: dict, rent: Optional[int], in_total: bool) -> CostLine:
    simple_notes = {"included": NOTE_INCLUDED, "none": NOTE_NONE, "unknown": NOTE_UNKNOWN}
    if item.status in simple_notes:
        return CostLine(item.status, None, 0.0, simple_notes[item.status], item.wording)

    monthly, estimated = _monthly_and_estimated(item, rule, rent)
    if monthly is None:
        return CostLine(item.status, None, 0.0, NOTE_AMOUNT_MISSING, item.wording)
    if not in_total:
        return CostLine(item.status, monthly, 0.0, NOTE_SHOWN_SEPARATELY, item.wording)
    note = NOTE_ADDED_ESTIMATED if estimated else NOTE_ADDED
    return CostLine(item.status, monthly, monthly, note, item.wording)


def total_monthly_cost(
    costs: Costs | MergedCosts, also_include: tuple[str, ...] = (), exclude: tuple[str, ...] = ()
) -> CostBreakdown:
    """Compute the monthly cost that is compared with the renter's ceiling.

    costs is either MergedCosts (a listing after ingest, all four costs) or Costs (the frozen
    Hebrew test, which has no parking and so gets no parking line).

    also_include names costs that are outside the total by default but that this
    renter's budget does cover, for example ("arnona",).

    exclude names costs that are in the total by default but that this renter's budget does not
    cover, for example ("vaad",) for a budget that is for the rent alone. Such a cost is still
    shown, apart from the total, and its missing amount does not make the total incomplete.
    """
    for name in (*also_include, *exclude):
        if name not in COST_RULES:
            raise ValueError(f"unknown cost name: {name}")
    in_both = sorted(set(also_include) & set(exclude))
    if in_both:
        raise ValueError(f"a cost cannot be both added to the total and left out of it: {', '.join(in_both)}")

    lines = {}
    missing = []
    for name, rule in COST_RULES.items():
        if isinstance(costs, Costs) and name in NOT_IN_HEBREW_TEST:
            continue
        in_total = (rule["in_total"] or name in also_include) and name not in exclude
        lines[name] = _cost_line(getattr(costs, name), rule, costs.rent_monthly, in_total)
        if in_total and lines[name].note == NOTE_AMOUNT_MISSING:
            missing.append(MissingCost(name=name, wording=lines[name].wording))

    if costs.rent_monthly is None:
        return CostBreakdown(total=None, rent=None, lines=lines, missing=missing)

    total = costs.rent_monthly + sum(line.added_to_total for line in lines.values())
    return CostBreakdown(total=total, rent=costs.rent_monthly, lines=lines, missing=missing)


# Hebrew names for the renter-facing display.
COST_NAMES_HE = {"vaad": "ועד בית", "arnona": "ארנונה", "parking": "חניה", "broker_fee": "דמי תיווך"}


def display_total(breakdown: CostBreakdown) -> str:
    """The total as the renter sees it, in Hebrew, rounded to whole shekels for display only.

    An incomplete total is shown as "at least", followed by each missing cost with the listing's
    own wording, quoted as the listing's claim.
    """
    if breakdown.total is None:
        return "לא ידוע: שכר הדירה לא צוין"
    amount = f'{round(breakdown.total):,} ש"ח לחודש'
    if breakdown.complete:
        return amount
    parts = []
    for cost in breakdown.missing:
        reason = f'לפי המודעה: "{cost.wording}"' if cost.wording else "הסכום לא צוין במודעה"
        parts.append(f"לא כולל {COST_NAMES_HE[cost.name]} ({reason})")
    return f"לפחות {amount}, " + ", ".join(parts)