"""Unit tests for merging the field costs with the text costs. No model calls, no files, no network."""

import pytest

import costs as c
from merge_costs import COST_NAMES, broker_fee_by_advertiser, merge_cost, merge_costs
from schemas import CostItem, FieldCosts, TextCosts


def item(status: str = "unknown", amount=None, period_months=None, months_of_rent=None, wording=None) -> CostItem:
    return CostItem(
        status=status, amount=amount, period_months=period_months, months_of_rent=months_of_rent, wording=wording
    )


def merge(in_field: CostItem, in_text: CostItem, name: str = "vaad", rent: int = 8000):
    return merge_cost(name, in_field, in_text, rent)


# --- one source says nothing ---


def test_both_unknown_stays_unknown():
    merged, source, conflict = merge(item("unknown"), item("unknown"))
    assert merged.status == "unknown"
    assert source == "none"
    assert conflict is None


def test_an_unknown_text_with_a_wording_keeps_the_wording():
    merged, source, _ = merge(item("unknown"), item("unknown", wording="כמקובל"))
    assert merged.status == "unknown"
    assert merged.wording == "כמקובל"
    assert source == "none"


def test_only_the_field_says_something():
    field = item("extra", amount=400, period_months=1)
    assert merge(field, item("unknown")) == (field, "field", None)


def test_only_the_text_says_something():
    text = item("extra", amount=400, period_months=1)
    assert merge(item("unknown"), text) == (text, "text", None)


# --- both say something, and agree ---


@pytest.mark.parametrize("status", ["included", "none"])
def test_the_same_status_is_an_agreement(status):
    merged, source, conflict = merge(item(status), item(status))
    assert (merged.status, source, conflict) == (status, "both", None)


def test_the_same_amount_is_an_agreement():
    field = item("extra", amount=400, period_months=1)
    assert merge(field, item("extra", amount=400, period_months=1)) == (field, "both", None)


def test_the_same_monthly_figure_written_two_ways_is_an_agreement():
    field = item("extra", amount=700, period_months=1)
    text = item("extra", amount=1400, period_months=2)
    assert merge(field, text) == (field, "both", None)


def test_a_field_amount_stands_when_the_text_only_says_the_charge_exists():
    field = item("extra", amount=400, period_months=1)
    assert merge(field, item("extra", wording="ועד בית צנוע")) == (field, "field", None)


def test_a_text_amount_stands_when_the_field_only_says_the_charge_exists():
    text = item("extra", amount=400, period_months=1)
    assert merge(item("extra"), text) == (text, "text", None)


def test_with_no_amount_on_either_side_the_listing_wording_is_kept():
    text = item("extra", wording="ועד בית צנוע")
    assert merge(item("extra"), text) == (text, "both", None)


# --- both say something, and disagree ---


def test_two_amounts_give_a_conflict_and_the_higher_one_is_used():
    field = item("extra", amount=500, period_months=1)
    text = item("extra", amount=360, period_months=1)
    merged, source, conflict = merge(field, text, name="arnona")
    assert (merged, source) == (field, "field")
    assert conflict.kind == "amount"
    assert (conflict.in_field.amount, conflict.in_text.amount) == (500, 360)  # both are kept, to be shown


def test_the_higher_amount_can_be_the_one_in_the_text():
    field = item("extra", amount=300, period_months=1)
    text = item("extra", amount=450, period_months=1)
    merged, source, conflict = merge(field, text)
    assert (merged, source, conflict.kind) == (text, "text", "amount")


def test_higher_means_the_higher_monthly_figure_not_the_bigger_number():
    field = item("extra", amount=500, period_months=1)  # 500 a month
    text = item("extra", amount=800, period_months=2)  # 400 a month
    merged, source, conflict = merge(field, text)
    assert (merged, source, conflict.kind) == (field, "field", "amount")


def test_with_no_monthly_figure_the_written_amounts_are_compared():
    # Arnona has no default period, so an amount with no period has no monthly figure.
    field = item("extra", amount=500)
    text = item("extra", amount=900)
    assert c.monthly_figure("arnona", field, 8000) is None
    merged, source, conflict = merge(field, text, name="arnona")
    assert (merged, source, conflict.kind) == (text, "text", "amount")


def test_two_multiples_of_the_rent_are_compared_through_the_rent():
    field = item("extra", months_of_rent=1)
    text = item("extra", months_of_rent=0.5)
    merged, source, conflict = merge(field, text, name="broker_fee")
    assert (merged, source, conflict.kind) == (field, "field", "amount")


@pytest.mark.parametrize("free", ["included", "none"])
def test_charged_against_not_charged_is_a_conflict_and_the_charge_is_used(free):
    charge = item("extra", amount=400, period_months=1)
    merged, source, conflict = merge(item(free), charge)
    assert (merged, source, conflict.kind) == (charge, "text", "status")
    merged, source, conflict = merge(charge, item(free))
    assert (merged, source, conflict.kind) == (charge, "field", "status")


def test_included_against_none_is_flagged_and_the_field_is_used():
    merged, source, conflict = merge(item("included"), item("none"))
    assert (merged.status, source, conflict.kind) == ("included", "field", "status")


# --- the broker fee, by who posted the listing ---


def by_advertiser(in_field: CostItem, in_text: CostItem, advertiser_type: str):
    merged = merge_cost("broker_fee", in_field, in_text, 8000)
    return broker_fee_by_advertiser(merged, in_field, in_text, advertiser_type)


def test_a_private_owner_means_no_broker_fee_when_nothing_is_said():
    merged, source, conflict = by_advertiser(item("unknown"), item("unknown"), "private")
    assert (merged.status, source, conflict) == ("none", "advertiser_type", None)


def test_a_private_listing_that_already_says_no_fee_keeps_its_source():
    merged, source, conflict = by_advertiser(item("none"), item("unknown"), "private")
    assert (merged.status, source, conflict) == ("none", "field", None)


def test_a_private_listing_read_as_included_becomes_none_without_a_conflict():
    # "The renter pays no commission" read as "included": either way the renter pays nothing.
    merged, source, conflict = by_advertiser(item("unknown"), item("included"), "private")
    assert (merged.status, source, conflict) == ("none", "advertiser_type", None)


def test_a_fee_stated_on_a_private_listing_is_flagged_and_the_rule_wins():
    text = item("extra", months_of_rent=1)
    merged, source, conflict = by_advertiser(item("unknown"), text, "private")
    assert (merged.status, source) == ("none", "advertiser_type")
    assert conflict.kind == "advertiser"
    assert conflict.in_text == text


def test_a_broker_office_that_says_nothing_charges_a_fee_with_no_amount():
    merged, source, conflict = by_advertiser(item("unknown"), item("unknown"), "broker_office")
    assert (merged.status, source, conflict) == ("extra", "advertiser_type", None)
    assert merged.amount is None and merged.months_of_rent is None  # the estimate is made in costs.py, not here


def test_a_broker_office_keeps_what_a_source_states():
    stated = item("extra", months_of_rent=0.5)
    assert by_advertiser(stated, item("unknown"), "broker_office") == (stated, "field", None)
    no_fee = item("none")
    assert by_advertiser(item("unknown"), no_fee, "broker_office") == (no_fee, "text", None)


# --- the whole listing ---


def make_field(**overrides) -> FieldCosts:
    values = {name: item("unknown") for name in COST_NAMES}
    values["rent_monthly"] = 8000
    values.update(overrides)
    return FieldCosts(**values)


def make_text(**overrides) -> TextCosts:
    values = {name: item("unknown") for name in COST_NAMES}
    values.update(evidence="", **overrides)
    return TextCosts(**values)


def test_merge_costs_gives_a_value_and_a_source_for_every_cost():
    merged = merge_costs(make_field(), make_text(), "private")
    assert set(merged.sources) == set(COST_NAMES)
    assert merged.rent_monthly == 8000
    assert merged.conflicts == {}
    assert merged.sources == {"vaad": "none", "arnona": "none", "parking": "none", "broker_fee": "advertiser_type"}


def test_merge_costs_lists_only_the_costs_in_conflict():
    merged = merge_costs(
        make_field(vaad=item("extra", amount=300, period_months=1), parking=item("included")),
        make_text(vaad=item("extra", amount=450, period_months=1), parking=item("included")),
        "private",
    )
    assert set(merged.conflicts) == {"vaad"}
    assert merged.vaad.amount == 450
    assert merged.sources["parking"] == "both"


def test_the_total_of_a_conflict_uses_the_higher_amount():
    merged = merge_costs(
        make_field(vaad=item("extra", amount=300, period_months=1)),
        make_text(vaad=item("extra", amount=450, period_months=1)),
        "private",
    )
    assert c.total_monthly_cost(merged).total == 8450


def test_a_broker_office_with_no_stated_fee_is_estimated_as_one_month_of_rent():
    merged = merge_costs(make_field(rent_monthly=8400), make_text(), "broker_office")
    breakdown = c.total_monthly_cost(merged)
    assert breakdown.lines["broker_fee"].note == c.NOTE_ADDED_ESTIMATED
    assert breakdown.total == 8400 + 700  # one month of rent spread over 12 months
    assert breakdown.complete is True


def test_a_private_listing_adds_no_broker_fee():
    breakdown = c.total_monthly_cost(merge_costs(make_field(), make_text(), "private"))
    assert breakdown.lines["broker_fee"].note == c.NOTE_NONE
    assert breakdown.total == 8000
