"""Merge the costs in the structured fields with the costs the extractor read from the text.

Plain code, covered by unit tests. Never calls the model. The model reported what the text says;
here the code sets it next to the fields, records where each value came from, and flags a conflict
instead of settling it silently.

The rules, for one cost:
- A source that says nothing (unknown) gives way to the one that says something.
- Both say the same thing: they agree.
- Both say the charge exists, with different amounts: a conflict. The higher monthly figure is the
  one the total uses, and both are kept for the renter (Noa, 2026-12-10).
- They disagree on whether it is charged at all: a conflict. The reading that costs more is used
  (proposed in code, approved by Noa, 2026-12-10).

The broker fee has one more rule, from who posted the listing (Noa, 2026-12-10):
- A private owner: no broker fee.
- A broker office: unless a source says otherwise, a fee is charged. With no amount stated,
  costs.COST_RULES estimates it as one month of rent and marks it as an estimate.
"""

from typing import Optional

from costs import monthly_figure
from schemas import CostConflict, CostItem, CostSource, FieldCosts, MergedCosts, TextCosts

# Bump by hand whenever a rule here changes: the same inputs would give a different merged file.
MERGE_RULES_VERSION = 1

COST_NAMES = ("vaad", "arnona", "parking", "broker_fee")

Merged = tuple[CostItem, CostSource, Optional[CostConflict]]


def _says_how_much(item: CostItem) -> bool:
    return item.amount is not None or item.months_of_rent is not None


def _how_much(item: CostItem) -> tuple:
    return (item.amount, item.period_months, item.months_of_rent)


def merge_cost(name: str, in_field: CostItem, in_text: CostItem, rent: int) -> Merged:
    """One cost from its two sources: the value to use, where it came from, and a conflict if there is one."""
    # A source that says nothing gives way. The text item is kept even when it is unknown too,
    # because it may hold the listing's own wording.
    if in_field.status == "unknown":
        return in_text, ("none" if in_text.status == "unknown" else "text"), None
    if in_text.status == "unknown":
        return in_field, "field", None

    if in_field.status != in_text.status:
        # Charged or not charged: use the reading that costs the renter more.
        conflict = CostConflict(kind="status", in_field=in_field, in_text=in_text)
        return (in_text, "text", conflict) if in_text.status == "extra" else (in_field, "field", conflict)

    if in_field.status != "extra":
        return in_field, "both", None  # both "included", or both "none"

    # Both say the charge exists. A source that gives no amount gives way to one that does.
    field_sized, text_sized = _says_how_much(in_field), _says_how_much(in_text)
    if not field_sized and not text_sized:
        # Neither gives an amount: keep the one that holds the listing's own words.
        return (in_text if in_text.wording else in_field), "both", None
    if not text_sized:
        return in_field, "field", None
    if not field_sized:
        return in_text, "text", None
    if _how_much(in_field) == _how_much(in_text):
        return in_field, "both", None

    # Both say how much. Compare monthly figures, so 700 a month and 1,400 for two months agree.
    field_monthly = monthly_figure(name, in_field, rent)
    text_monthly = monthly_figure(name, in_text, rent)
    if field_monthly is not None and text_monthly is not None:
        if field_monthly == text_monthly:
            return in_field, "both", None
        text_is_higher = text_monthly > field_monthly
    else:
        # No monthly figure (an amount with no period, for a cost with no default period):
        # compare the amounts as written.
        text_is_higher = (in_text.amount or 0) > (in_field.amount or 0)

    conflict = CostConflict(kind="amount", in_field=in_field, in_text=in_text)
    return (in_text, "text", conflict) if text_is_higher else (in_field, "field", conflict)


def broker_fee_by_advertiser(merged: Merged, in_field: CostItem, in_text: CostItem, advertiser_type: str) -> Merged:
    """Whether a broker fee exists is decided here, from who posted the listing, not by the model."""
    item, source, conflict = merged
    if advertiser_type == "private":
        if item.status == "none":
            return merged
        if item.status == "extra":
            # A source states a fee on a private owner's listing. The rule wins, and it is flagged.
            conflict = CostConflict(kind="advertiser", in_field=in_field, in_text=in_text)
        else:
            conflict = None
        return CostItem(status="none"), "advertiser_type", conflict

    # A broker office. A source that says there is no fee, or how much it is, stands.
    if item.status == "unknown":
        return CostItem(status="extra", wording=item.wording), "advertiser_type", conflict
    return merged


def merge_costs(field_costs: FieldCosts, text_costs: TextCosts, advertiser_type: str) -> MergedCosts:
    """All four costs of one listing. The rent comes from its field only: it is never in the text."""
    rent = field_costs.rent_monthly
    values: dict[str, CostItem] = {}
    sources: dict[str, CostSource] = {}
    conflicts: dict[str, CostConflict] = {}
    for name in COST_NAMES:
        in_field, in_text = getattr(field_costs, name), getattr(text_costs, name)
        merged = merge_cost(name, in_field, in_text, rent)
        if name == "broker_fee":
            merged = broker_fee_by_advertiser(merged, in_field, in_text, advertiser_type)
        values[name], sources[name], conflict = merged
        if conflict is not None:
            conflicts[name] = conflict
    return MergedCosts(rent_monthly=rent, **values, sources=sources, conflicts=conflicts)
