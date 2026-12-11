"""Unit tests for the deterministic cost rules. No model calls, no files, no network."""

import pytest

import costs as c
from costs import monthly_amount, total_monthly_cost
from schemas import CostItem, Costs, MergedCosts


def item(status: str = "unknown", amount=None, period_months=None, months_of_rent=None, wording=None) -> CostItem:
    return CostItem(
        status=status, amount=amount, period_months=period_months, months_of_rent=months_of_rent, wording=wording
    )


def make_costs(**overrides) -> Costs:
    """A plain listing: rent 8,000, no broker fee, nothing else known. Each test changes only what it is about."""
    values = {
        "rent_monthly": 8000,
        "vaad": item("unknown"),
        "arnona": item("unknown"),
        "broker_fee": item("none"),
        "evidence": "",
    }
    values.update(overrides)
    return Costs(**values)


# --- monthly_amount ---


def test_bimonthly_amount_is_halved():
    assert monthly_amount(amount=400, period_months=2) == 200


def test_monthly_amount_stays_the_same():
    assert monthly_amount(amount=350, period_months=1) == 350


def test_yearly_amount_is_divided_by_twelve():
    assert monthly_amount(amount=4800, period_months=12) == 400


def test_no_amount_and_no_period_gives_none():
    assert monthly_amount(amount=None, period_months=None) is None


def test_amount_without_period_is_not_guessed():
    assert monthly_amount(amount=400, period_months=None) is None


def test_period_without_amount_gives_none():
    assert monthly_amount(amount=None, period_months=2) is None


@pytest.mark.parametrize("bad_period", [0, -1])
def test_period_below_one_month_is_rejected(bad_period):
    with pytest.raises(ValueError):
        monthly_amount(amount=400, period_months=bad_period)


# --- vaad ---


def test_vaad_included_adds_nothing():
    result = total_monthly_cost(make_costs(rent_monthly=8200, vaad=item("included")))
    assert result.total == 8200
    assert result.lines["vaad"].note == c.NOTE_INCLUDED


def test_vaad_extra_with_amount_is_added():
    result = total_monthly_cost(make_costs(rent_monthly=6900, vaad=item("extra", amount=250)))
    assert result.total == 7150
    assert result.lines["vaad"].added_to_total == 250
    assert result.lines["vaad"].note == c.NOTE_ADDED


def test_vaad_amount_without_period_is_treated_as_monthly():
    # A vaad amount with no period is monthly by convention; the assumption lives in COST_RULES.
    result = total_monthly_cost(make_costs(vaad=item("extra", amount=180)))
    assert result.lines["vaad"].monthly == 180


def test_vaad_with_a_written_period_uses_it():
    result = total_monthly_cost(make_costs(vaad=item("extra", amount=600, period_months=2)))
    assert result.lines["vaad"].monthly == 300
    assert result.total == 8300


def test_symbolic_vaad_adds_nothing_and_keeps_the_wording():
    # "ועד סמלי": there is a vaad on top of the rent, but no number to add.
    result = total_monthly_cost(make_costs(rent_monthly=11500, vaad=item("extra", wording="סמלי")))
    assert result.total == 11500
    assert result.lines["vaad"].note == c.NOTE_AMOUNT_MISSING
    assert result.lines["vaad"].wording == "סמלי"


def test_vaad_unknown_adds_nothing_but_is_noted():
    result = total_monthly_cost(make_costs(vaad=item("unknown")))
    assert result.total == 8000
    assert result.lines["vaad"].note == c.NOTE_UNKNOWN


# --- broker fee ---


def test_broker_fee_without_amount_is_one_month_rent_spread_over_twelve_months():
    result = total_monthly_cost(make_costs(rent_monthly=8400, broker_fee=item("extra")))
    assert result.lines["broker_fee"].monthly == 700
    assert result.total == 9100
    assert result.lines["broker_fee"].note == c.NOTE_ADDED_ESTIMATED


def test_broker_fee_with_a_written_amount_uses_it_instead_of_the_assumption():
    result = total_monthly_cost(make_costs(rent_monthly=8400, broker_fee=item("extra", amount=6000)))
    assert result.lines["broker_fee"].monthly == 500
    assert result.total == 8900
    assert result.lines["broker_fee"].note == c.NOTE_ADDED


def test_broker_fee_stated_as_one_month_of_rent_is_not_an_estimate():
    # "דמי תיווך חודש שכירות": the listing says it, so nothing is assumed.
    result = total_monthly_cost(make_costs(rent_monthly=8400, broker_fee=item("extra", months_of_rent=1)))
    assert result.lines["broker_fee"].monthly == 700
    assert result.total == 9100
    assert result.lines["broker_fee"].note == c.NOTE_ADDED


def test_broker_fee_of_half_a_month_of_rent():
    result = total_monthly_cost(make_costs(rent_monthly=8400, broker_fee=item("extra", months_of_rent=0.5)))
    assert result.lines["broker_fee"].monthly == 350
    assert result.total == 8750


def test_a_written_amount_wins_over_a_multiple_of_rent():
    listing = make_costs(rent_monthly=8400, broker_fee=item("extra", amount=6000, months_of_rent=1))
    assert total_monthly_cost(listing).lines["broker_fee"].monthly == 500


def test_no_broker_fee_adds_nothing():
    result = total_monthly_cost(make_costs(broker_fee=item("none")))
    assert result.total == 8000
    assert result.lines["broker_fee"].note == c.NOTE_NONE


def test_unknown_broker_fee_adds_nothing_but_is_noted():
    result = total_monthly_cost(make_costs(broker_fee=item("unknown")))
    assert result.total == 8000
    assert result.lines["broker_fee"].note == c.NOTE_UNKNOWN


# --- arnona ---


def test_arnona_is_reported_but_not_in_total_by_default():
    result = total_monthly_cost(make_costs(arnona=item("extra", amount=400, period_months=2)))
    assert result.total == 8000
    assert result.lines["arnona"].monthly == 200
    assert result.lines["arnona"].note == c.NOTE_SHOWN_SEPARATELY


def test_arnona_is_added_when_the_budget_includes_it():
    listing = make_costs(arnona=item("extra", amount=400, period_months=2))
    result = total_monthly_cost(listing, also_include=("arnona",))
    assert result.total == 8200
    assert result.lines["arnona"].note == c.NOTE_ADDED


def test_arnona_amount_without_period_is_not_guessed():
    # Arnona is often billed bi-monthly, so "ארנונה 400" alone is not assumed to be monthly.
    result = total_monthly_cost(make_costs(arnona=item("extra", amount=400)), also_include=("arnona",))
    assert result.total == 8000
    assert result.lines["arnona"].monthly is None
    assert result.lines["arnona"].note == c.NOTE_AMOUNT_MISSING


def test_vague_arnona_is_a_charge_with_no_amount_even_when_requested():
    # A vague arnona (Noa, 2026-12-10, as the L03 decision) is extra with no amount. It is never
    # added as zero or as a small fixed amount: the line is marked as missing its amount and keeps the words.
    result = total_monthly_cost(make_costs(arnona=item("extra", wording="ארנונה סבירה לאזור")), also_include=("arnona",))
    assert result.lines["arnona"].added_to_total == 0
    assert result.lines["arnona"].monthly is None
    assert result.lines["arnona"].note == c.NOTE_AMOUNT_MISSING
    assert result.lines["arnona"].wording == "ארנונה סבירה לאזור"


def test_unknown_arnona_is_never_added_even_when_requested():
    result = total_monthly_cost(make_costs(), also_include=("arnona",))
    assert result.total == 8000
    assert result.lines["arnona"].note == c.NOTE_UNKNOWN


# --- a cost the renter's budget does not cover (Noa, 2026-12-12: budget_includes) ---


def test_a_cost_the_budget_does_not_cover_is_shown_and_not_added():
    result = total_monthly_cost(make_costs(vaad=item("extra", amount=300)), exclude=("vaad",))
    assert result.total == 8000
    assert result.lines["vaad"].monthly == 300
    assert result.lines["vaad"].added_to_total == 0
    assert result.lines["vaad"].note == c.NOTE_SHOWN_SEPARATELY


def test_a_cost_left_out_of_the_total_never_makes_it_incomplete():
    # A vague vaad makes the total a lower bound only when the vaad is counted in it.
    vague = make_costs(vaad=item("extra", wording="ועד בית צנוע"))
    assert total_monthly_cost(vague).complete is False
    left_out = total_monthly_cost(vague, exclude=("vaad",))
    assert left_out.complete is True and left_out.missing == []
    assert left_out.lines["vaad"].note == c.NOTE_AMOUNT_MISSING  # the line still says the amount is not written


def test_leaving_out_one_cost_leaves_the_others_in_the_total():
    listing = make_costs(rent_monthly=12000, vaad=item("extra", amount=180), broker_fee=item("extra"))
    assert total_monthly_cost(listing, exclude=("vaad",)).total == 13000  # the rent and the broker fee


def test_a_cost_cannot_be_both_added_and_left_out():
    with pytest.raises(ValueError, match="both"):
        total_monthly_cost(make_costs(), also_include=("arnona",), exclude=("arnona",))


def test_an_unknown_cost_name_to_leave_out_is_rejected():
    with pytest.raises(ValueError, match="unknown cost name"):
        total_monthly_cost(make_costs(), exclude=("electricity",))


# --- everything together, and edge cases ---


def test_all_parts_add_up():
    listing = make_costs(
        rent_monthly=12000,
        vaad=item("extra", amount=180),
        arnona=item("extra", amount=600, period_months=2),
        broker_fee=item("extra"),
    )
    result = total_monthly_cost(listing, also_include=("arnona",))
    # 12000 rent + 180 vaad + 1000 broker (12000 / 12) + 300 arnona (600 / 2)
    assert result.total == 13480


def test_missing_rent_gives_no_total():
    result = total_monthly_cost(make_costs(rent_monthly=None, broker_fee=item("extra")))
    assert result.total is None
    # Without rent there is nothing to compute the broker fee from.
    assert result.lines["broker_fee"].note == c.NOTE_AMOUNT_MISSING


def test_unknown_cost_name_is_rejected():
    with pytest.raises(ValueError):
        total_monthly_cost(make_costs(), also_include=("electricity",))


def test_every_cost_in_the_rules_exists_in_the_schema():
    # Guards the "two lines to add a cost" promise: a rule without a schema field would crash at runtime.
    for name in c.COST_RULES:
        assert name in MergedCosts.model_fields
        # Costs is the frozen Hebrew test structure. It may lack only the costs named on purpose.
        assert name in Costs.model_fields or name in c.NOT_IN_HEBREW_TEST


# --- an incomplete total: a charge with no amount (Noa, 2026-12-10) ---


def test_a_charge_with_no_amount_makes_the_total_incomplete():
    result = total_monthly_cost(make_costs(rent_monthly=7300, vaad=item("extra", wording="ועד בית צנוע")))
    assert result.total == 7300  # a lower bound: what is known, nothing assumed for the vaad
    assert result.complete is False
    assert result.missing == [c.MissingCost(name="vaad", wording="ועד בית צנוע")]


def test_a_total_with_every_amount_known_is_complete():
    result = total_monthly_cost(make_costs(vaad=item("extra", amount=300)))
    assert result.complete is True
    assert result.missing == []


def test_the_wording_is_never_turned_into_a_number():
    # Even a wording that holds a number stays words: it is the listing's claim, not an amount.
    result = total_monthly_cost(make_costs(rent_monthly=7300, vaad=item("extra", wording="בערך 300")))
    assert result.total == 7300
    assert result.complete is False


def test_a_cost_outside_the_total_does_not_make_it_incomplete():
    listing = make_costs(arnona=item("extra", wording="ארנונה סבירה לאזור"))
    assert total_monthly_cost(listing).complete is True
    requested = total_monthly_cost(listing, also_include=("arnona",))
    assert requested.complete is False
    assert requested.missing == [c.MissingCost(name="arnona", wording="ארנונה סבירה לאזור")]


def test_an_unknown_cost_does_not_make_the_total_incomplete():
    # Only a charge the listing says exists, with no amount. Whether "unknown" should also count
    # is an open question for Noa (2026-12-10).
    assert total_monthly_cost(make_costs(vaad=item("unknown"))).complete is True


def test_an_assumed_broker_fee_has_an_amount_and_keeps_the_total_complete():
    assert total_monthly_cost(make_costs(broker_fee=item("extra"))).complete is True


def test_the_display_of_an_incomplete_total_shows_the_listing_wording():
    result = total_monthly_cost(make_costs(rent_monthly=7300, vaad=item("extra", wording="ועד בית צנוע")))
    assert c.display_total(result) == 'לפחות 7,300 ש"ח לחודש, לא כולל ועד בית (לפי המודעה: "ועד בית צנוע")'


def test_the_display_without_a_wording_says_the_amount_was_not_given():
    result = total_monthly_cost(make_costs(rent_monthly=7300, vaad=item("extra")))
    assert c.display_total(result) == 'לפחות 7,300 ש"ח לחודש, לא כולל ועד בית (הסכום לא צוין במודעה)'


def test_the_display_of_a_complete_total():
    result = total_monthly_cost(make_costs(rent_monthly=7300, vaad=item("extra", amount=300)))
    assert c.display_total(result) == '7,600 ש"ח לחודש'


def test_the_display_rounds_to_whole_shekels():
    result = total_monthly_cost(make_costs(rent_monthly=7300, broker_fee=item("extra", amount=1000)))
    assert c.display_total(result) == '7,383 ש"ח לחודש'  # 7300 + 1000 / 12 = 7383.33


def test_the_display_without_a_rent():
    assert c.display_total(total_monthly_cost(make_costs(rent_monthly=None))) == "לא ידוע: שכר הדירה לא צוין"


# --- parking, counted like vaad (Noa, 2026-12-10) ---


def make_merged(**overrides) -> MergedCosts:
    """A listing after ingest: rent 8,000, no broker fee, nothing else known."""
    values = {
        "rent_monthly": 8000,
        "vaad": item("unknown"),
        "arnona": item("unknown"),
        "parking": item("unknown"),
        "broker_fee": item("none"),
        "sources": {},
        "conflicts": {},
    }
    values.update(overrides)
    return MergedCosts(**values)


def test_parking_with_an_amount_is_added_to_the_total():
    result = total_monthly_cost(make_merged(parking=item("extra", amount=400, period_months=1)))
    assert result.total == 8400
    assert result.lines["parking"].note == c.NOTE_ADDED
    assert result.complete is True


def test_parking_charged_with_no_amount_makes_the_total_incomplete():
    result = total_monthly_cost(make_merged(parking=item("extra", wording="החניה בתשלום נפרד")))
    assert result.total == 8000
    assert result.missing == [c.MissingCost(name="parking", wording="החניה בתשלום נפרד")]
    assert c.display_total(result) == 'לפחות 8,000 ש"ח לחודש, לא כולל חניה (לפי המודעה: "החניה בתשלום נפרד")'


@pytest.mark.parametrize("status", ["included", "none", "unknown"])
def test_parking_that_is_not_charged_changes_nothing(status):
    result = total_monthly_cost(make_merged(parking=item(status)))
    assert result.total == 8000
    assert result.complete is True


def test_the_hebrew_test_structure_gets_no_parking_line():
    assert "parking" not in total_monthly_cost(make_costs()).lines
    assert "parking" in total_monthly_cost(make_merged()).lines


def test_monthly_figure_follows_the_rule_of_the_cost():
    assert c.monthly_figure("vaad", item("extra", amount=400, period_months=2), rent=8000) == 200
    assert c.monthly_figure("broker_fee", item("extra", months_of_rent=1), rent=8400) == 700
    # Arnona has no default period: an amount with no period gives no monthly figure.
    assert c.monthly_figure("arnona", item("extra", amount=500), rent=8000) is None
