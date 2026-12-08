"""Unit tests for drawing the state of each cost (text_plan.py, step 1a): what the field shows,
what the writer is told, and the expected answer of the extraction.

No model calls, no network. The parameters are the real data/text_plan.md; the costs are made up.
"""

import math
import random
from collections import Counter
from fractions import Fraction
from pathlib import Path

import pytest

from schemas import CostItem, FieldCosts
from text_plan import (
    ALWAYS_FACTS,
    BROKER_TONE,
    FACTS,
    LENGTHS,
    STATES,
    TONES,
    ExpectedCost,
    conflict_amount,
    draw_planted,
    draw_state,
    draw_style,
    load_plan_params,
    plan_cost,
    plan_costs,
)

DATA = Path(__file__).parent.parent / "data"
ROUNDING = 10  # data/generator_assumptions.md: cost amounts rounding

VAAD = CostItem(status="extra", amount=300, period_months=1)
PARKING_INCLUDED = CostItem(status="included")
PARKING_NONE = CostItem(status="none")
BROKER = CostItem(status="extra", months_of_rent=1.0)
UNKNOWN = CostItem(status="unknown")


@pytest.fixture(scope="module")
def params():
    return load_plan_params((DATA / "text_plan.md").read_text(encoding="utf-8"))


class Scripted:
    """A fake rng that returns the given values from random(), in order."""

    def __init__(self, *values):
        self.values = list(values)

    def random(self):
        return self.values.pop(0)

    def randrange(self, n):
        return 0


def plan(params, cost, true, state, rng=None):
    return plan_cost(cost, true, state, rng or random.Random(1), params, ROUNDING)


# --- what each state shows, tells and expects ---


def test_field_only_shows_the_truth_and_forbids_the_keywords(params):
    shown, cost_plan = plan(params, "vaad", VAAD, "field_only")
    assert shown == VAAD
    assert cost_plan.forbidden_keywords == list(params.keywords["vaad"])
    assert (cost_plan.text_status, cost_plan.text_amount, cost_plan.wording) == (None, None, None)
    assert cost_plan.expected == ExpectedCost(status="extra", amount=300, period_months=1)


def test_field_only_of_a_cost_that_does_not_exist_expects_none(params):
    shown, cost_plan = plan(params, "parking", PARKING_NONE, "field_only")
    assert shown == PARKING_NONE
    assert cost_plan.expected == ExpectedCost(status="none")


@pytest.mark.parametrize(
    ("cost", "true", "text_amount", "text_months", "expected"),
    [
        ("vaad", VAAD, 300, None, ExpectedCost(status="extra", amount=300, period_months=1)),
        ("broker_fee", BROKER, None, 1.0, ExpectedCost(status="extra", months_of_rent=1.0)),
        ("parking", PARKING_INCLUDED, None, None, ExpectedCost(status="included")),
    ],
)
def test_text_only_hides_the_field_and_tells_the_true_value(params, cost, true, text_amount, text_months, expected):
    shown, cost_plan = plan(params, cost, true, "text_only")
    assert shown == UNKNOWN
    assert cost_plan.text_status == true.status
    assert (cost_plan.text_amount, cost_plan.text_months_of_rent) == (text_amount, text_months)
    assert cost_plan.forbidden_keywords == []
    assert cost_plan.expected == expected


def test_both_match_shows_the_truth_and_tells_the_same_value(params):
    shown, cost_plan = plan(params, "vaad", VAAD, "both_match")
    assert shown == VAAD
    assert (cost_plan.text_status, cost_plan.text_amount) == ("extra", 300)
    assert cost_plan.expected == ExpectedCost(status="extra", amount=300, period_months=1)


def test_both_conflict_shows_the_truth_tells_another_amount_and_expects_the_conflict(params):
    shown, cost_plan = plan(params, "vaad", VAAD, "both_conflict")
    assert shown == VAAD
    assert cost_plan.text_status == "extra"
    assert cost_plan.text_amount is not None and cost_plan.text_amount != 300
    # The conflict is flagged, not decided: no single amount is expected.
    assert cost_plan.expected == ExpectedCost(status="extra", conflict_amounts=(300, cost_plan.text_amount))


def test_not_mentioned_hides_the_field_forbids_the_keywords_and_expects_unknown(params):
    shown, cost_plan = plan(params, "arnona", CostItem(status="extra", amount=250, period_months=1), "not_mentioned")
    assert shown == UNKNOWN
    assert cost_plan.forbidden_keywords == list(params.keywords["arnona"])
    assert cost_plan.expected == ExpectedCost(status="unknown")


def test_vague_hides_the_field_tells_a_listed_wording_and_expects_unknown_with_it(params):
    shown, cost_plan = plan(params, "vaad", VAAD, "vague")
    assert shown == UNKNOWN
    assert cost_plan.wording in params.vague["vaad"]
    assert cost_plan.text_amount is None
    assert cost_plan.expected == ExpectedCost(status="unknown", wording=cost_plan.wording)


@pytest.mark.parametrize(("cost", "true"), [("vaad", VAAD), ("parking", PARKING_NONE), ("parking", PARKING_INCLUDED)])
def test_negation_tells_a_wording_of_the_true_status_and_expects_its_meaning(params, cost, true):
    shown, cost_plan = plan(params, cost, true, "negation")
    assert shown == UNKNOWN
    wordings = dict(params.negation[(cost, true.status)])
    assert cost_plan.wording in wordings
    assert cost_plan.expected == ExpectedCost(status=wordings[cost_plan.wording])


def test_a_state_that_is_not_allowed_for_the_true_status_is_refused(params):
    with pytest.raises(ValueError, match="parking.*none.*text_only"):
        plan(params, "parking", PARKING_NONE, "text_only")


# --- the conflicting amount ---


def test_a_conflict_up_uses_the_up_factor_and_rounds(params):
    # 0.1 < 50%: up; factor 1.2 + 0.5 × 0.3 = 1.35; 300 × 1.35 = 405, rounded half up to 410.
    assert conflict_amount(300, Scripted(0.1, 0.5), params.conflict, ROUNDING) == 410


def test_a_conflict_down_uses_the_down_factor_and_rounds(params):
    # 0.9 ≥ 50%: down; factor 0.5 + 0.5 × 0.3 = 0.65; 300 × 0.65 = 195, rounded half up to 200.
    assert conflict_amount(300, Scripted(0.9, 0.5), params.conflict, ROUNDING) == 200


@pytest.mark.parametrize(
    ("true", "values", "expected"),
    [
        (60, (0.1, 0.0), 110),  # up: 72 → 70, a gap of 10 → 60 + 50
        (60, (0.9, 1.0), 10),  # down: 48 → 50, a gap of 10 → 60 − 50 = 10
        (40, (0.9, 1.0), 10),  # down: 40 − 50 is below the minimum amount → 10
        (10, (0.9, 1.0), 60),  # down: it would stay 10, equal to the truth → up by the minimum gap
    ],
)
def test_a_small_gap_is_widened_and_the_amount_never_equals_the_truth(params, true, values, expected):
    assert conflict_amount(true, Scripted(*values), params.conflict, ROUNDING) == expected


def test_the_conflicting_amount_always_differs_from_the_truth(params):
    rng = random.Random(2126)
    for _ in range(2000):
        true = rng.randrange(1, 300) * ROUNDING
        other = conflict_amount(true, rng, params.conflict, ROUNDING)
        assert other != true and other >= params.conflict.min_amount and other % ROUNDING == 0, (true, other)


# --- drawing the state ---

TRUE_ITEMS = {
    ("vaad", "extra"): VAAD,
    ("arnona", "extra"): CostItem(status="extra", amount=250, period_months=1),
    ("parking", "extra"): CostItem(status="extra", amount=900, period_months=1),
    ("parking", "included"): PARKING_INCLUDED,
    ("parking", "none"): PARKING_NONE,
    ("broker_fee", "extra"): BROKER,
    ("broker_fee", "none"): CostItem(status="none"),
}
DRAWS = 2000


@pytest.mark.parametrize("key", sorted(TRUE_ITEMS))
def test_only_allowed_states_are_drawn_at_their_scaled_rates(params, key):
    # Tolerance fixed before the run: four standard errors of a share over DRAWS draws.
    cost, status = key
    allowed = params.allowed[key]
    total = sum(params.state_rates[state] for state in allowed)
    rng = random.Random(f"rates:{cost}:{status}")
    counts = Counter(draw_state(cost, status, rng, params) for _ in range(DRAWS))
    assert set(counts) <= set(allowed)
    for state in allowed:
        share = params.state_rates[state] / total
        assert abs(Fraction(counts[state], DRAWS) - share) <= 4 * math.sqrt(share * (1 - share) / DRAWS), state


def test_plan_costs_keeps_the_rent_and_plans_each_cost_in_a_fixed_order(params):
    true = FieldCosts(
        rent_monthly=7350, vaad=VAAD, arnona=TRUE_ITEMS[("arnona", "extra")], broker_fee=BROKER, parking=PARKING_NONE
    )
    shown, costs_plan = plan_costs(true, random.Random(7), params, ROUNDING)
    assert shown.rent_monthly == 7350
    assert list(costs_plan.model_dump()) == ["vaad", "arnona", "parking", "broker_fee"]
    again_shown, again_plan = plan_costs(true, random.Random(7), params, ROUNDING)
    assert (again_shown, again_plan) == (shown, costs_plan)


# --- the style: length, tone, facts mentioned ---


def styles(params, advertiser, n=DRAWS, seed="style"):
    rng = random.Random(f"{seed}:{advertiser}")
    return [draw_style(rng, params, advertiser) for _ in range(n)]


def within(count, share, n=DRAWS):
    # Tolerance fixed before the run: four standard errors of a share over n draws.
    return abs(Fraction(count, n) - share) <= 4 * math.sqrt(share * (1 - share) / n)


def test_city_and_rooms_are_always_mentioned_and_the_facts_keep_a_fixed_order(params):
    for style in styles(params, "private", 500):
        assert style.facts[:2] == ["city", "rooms"]
        assert style.facts == [fact for fact in FACTS if fact in style.facts]


@pytest.mark.parametrize("fact", ["neighborhood", "street", "floor", "area", "features", "furnished"])
def test_each_optional_fact_is_mentioned_at_its_rate(params, fact):
    # Only where the length asks for no more than city and rooms: there the facts are drawn once.
    drawn = [s for s in styles(params, "broker_office") if params.min_facts[s.length] <= len(ALWAYS_FACTS)]
    assert len(drawn) > DRAWS // 2
    assert within(sum(fact in style.facts for style in drawn), params.fact_rates[fact], len(drawn)), fact


def test_every_style_has_at_least_the_minimum_facts_of_its_length(params):
    drawn = styles(params, "private")
    assert any(style.length == "long" for style in drawn)
    for style in drawn:
        assert len(style.facts) >= params.min_facts[style.length], style


def test_a_neighborhood_without_a_street_and_a_street_without_a_neighborhood_both_occur(params):
    drawn = styles(params, "private", 500)
    assert any("neighborhood" in s.facts and "street" not in s.facts for s in drawn)
    assert any("street" in s.facts and "neighborhood" not in s.facts for s in drawn)


def test_the_lengths_are_drawn_at_their_rates(params):
    counts = Counter(style.length for style in styles(params, "private"))
    assert set(counts) <= set(LENGTHS)
    for length in LENGTHS:
        assert within(counts[length], params.lengths[length][0]), length


def test_a_broker_office_gets_every_tone_at_its_rate(params):
    counts = Counter(style.tone for style in styles(params, "broker_office"))
    for tone in TONES:
        assert within(counts[tone], params.tones[tone][0]), tone


def test_a_private_owner_never_gets_the_broker_tone_and_the_other_rates_are_scaled(params):
    counts = Counter(style.tone for style in styles(params, "private"))
    assert counts[BROKER_TONE] == 0
    total = sum(rate for tone, (rate, _) in params.tones.items() if tone != BROKER_TONE)
    for tone in TONES:
        if tone != BROKER_TONE:
            assert within(counts[tone], params.tones[tone][0] / total), tone


def test_the_same_rng_gives_the_same_style(params):
    assert styles(params, "private", 50, "again") == styles(params, "private", 50, "again")


# --- planted features: bright, quiet, renovated ---


def planted(params, condition, n=DRAWS, seed="planted"):
    rng = random.Random(f"{seed}:{condition}")
    return [draw_planted(rng, params, condition) for _ in range(n)]


@pytest.mark.parametrize("name", ["bright", "quiet"])
def test_a_planted_feature_with_no_condition_is_yes_at_its_rate(params, name):
    drawn = planted(params, "maintained")
    assert within(sum(getattr(p, name).value == "yes" for p in drawn), params.planted[name].yes_rate), name


def test_renovated_is_yes_only_when_the_condition_is_renovated(params):
    assert all(p.renovated.value == "yes" for p in planted(params, "renovated", 500))
    for condition in ("maintained", "needs_renovation", "new_lived_in", "new_from_builder"):
        assert all(p.renovated.value == "unknown" for p in planted(params, condition, 500)), condition


@pytest.mark.parametrize("name", ["bright", "quiet", "renovated"])
def test_a_yes_feature_is_in_the_text_at_its_rate_and_an_unknown_one_never(params, name):
    drawn = [getattr(p, name) for p in planted(params, "renovated")]
    yes = [f for f in drawn if f.value == "yes"]
    assert within(sum(f.in_text for f in yes), params.planted[name].in_text_rate, len(yes)), name
    assert not any(f.in_text for f in drawn if f.value == "unknown")


def test_the_expected_answer_is_yes_only_when_the_word_is_in_the_text(params):
    # A yes that the text does not say cannot be extracted: the expected answer is unknown.
    for p in planted(params, "renovated", 500):
        for name, feature in p:
            assert feature.expected == ("yes" if feature.in_text else "unknown")
            assert feature.word == params.planted[name].word


def test_each_planted_feature_takes_two_draws_whatever_its_condition(params):
    # A fixed number of draws, so the condition of one listing never moves the draws after it.
    rng = Scripted(0.1, 0.1, 0.1, 0.9, 0.1, 0.1, 0.5)
    p = draw_planted(rng, params, "maintained")
    assert (p.bright.value, p.bright.in_text) == ("yes", True)
    assert (p.quiet.value, p.quiet.in_text) == ("yes", False)
    assert (p.renovated.value, p.renovated.in_text) == ("unknown", False)
    assert rng.values == [0.5]


def test_the_same_rng_gives_the_same_planted_features(params):
    assert planted(params, "renovated", 50, "again") == planted(params, "renovated", 50, "again")


def test_every_state_is_a_known_state(params):
    assert set(params.state_rates) == set(STATES)
