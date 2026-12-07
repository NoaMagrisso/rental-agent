"""Unit tests for the deterministic cost rules. No model calls, no files, no network."""

import pytest

from costs import arnona_per_month


def test_bimonthly_arnona_is_halved():
    assert arnona_per_month(amount=400, period_months=2) == 200


def test_monthly_arnona_stays_the_same():
    assert arnona_per_month(amount=350, period_months=1) == 350


def test_yearly_arnona_is_divided_by_twelve():
    assert arnona_per_month(amount=4800, period_months=12) == 400


def test_no_arnona_in_listing_gives_none():
    assert arnona_per_month(amount=None, period_months=None) is None


def test_amount_without_period_is_not_guessed():
    # "ארנונה 400" with no period: we do not assume monthly or bi-monthly.
    assert arnona_per_month(amount=400, period_months=None) is None


def test_period_without_amount_gives_none():
    assert arnona_per_month(amount=None, period_months=2) is None


@pytest.mark.parametrize("bad_period", [0, -1])
def test_period_below_one_month_is_rejected(bad_period):
    with pytest.raises(ValueError):
        arnona_per_month(amount=400, period_months=bad_period)