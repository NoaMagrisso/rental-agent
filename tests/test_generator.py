"""Unit tests for the listing skeleton (generator.py). No model calls, no network.

What each group proves:
- building and reproducing: a listing depends only on (seed, index), in any process;
- rules: every listing in a seeded corpus of 500 obeys every rule of the assumptions file;
- answer sheet: every number in a listing can be recomputed from its answer record;
- validity: every listing passes the Listing schema and the location check on the real files;
- conditional rates: each share in the assumptions file holds among the listings it applies to.

The point function is a fake in the rule tests, so they do not depend on the geometry file. The
point tests use the real one (load_street_points), on data/street_geometry.json.
"""

import json
import math
import os
import random
import subprocess
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path

import pytest

from assumptions import item
from generator import (
    GENERATOR_VERSION,
    TEXT_NOT_WRITTEN,
    AnswerRecord,
    Truth,
    build_corpus,
    build_listing,
    load_sources,
    load_street_points,
)
from streets import AREA_BOUNDS, EARTH_RADIUS_M, load_street_geometry
from text_plan import STATES, draw_planted, draw_style, plan_costs
from locations import check_location
from pricing import BUILDING_SHELTER, MAMAD, MAMAK, NO_ELEVATOR_FLOOR_3_4, round_half_up
from schemas import CostItem, Listing

ROOT = Path(__file__).parent.parent
SEED = 2026
FAKE_POINT = (32.0, 34.8)


def fake_point(city, neighborhood, street, rng):
    return FAKE_POINT


@pytest.fixture(scope="module")
def sources():
    return load_sources()


@pytest.fixture(scope="module")
def corpus(sources):
    return build_corpus(SEED, 500, sources, fake_point)


def a(sources, key: str):
    return sources.assumptions[item(key)]


# --- building and reproducing ---


def test_listing_ids_are_numbered_from_gen_0001(sources):
    listing, record = build_listing(1, SEED, sources, fake_point)
    assert listing.listing_id == "gen-0001" == record.listing_id
    assert build_listing(42, SEED, sources, fake_point)[0].listing_id == "gen-0042"


def test_the_same_seed_and_index_give_the_same_listing(sources):
    assert build_listing(7, SEED, sources, fake_point) == build_listing(7, SEED, sources, fake_point)


def test_another_seed_gives_another_corpus(sources):
    first = [listing for listing, _ in build_corpus(SEED, 20, sources, fake_point)]
    second = [listing for listing, _ in build_corpus(SEED + 1, 20, sources, fake_point)]
    assert first != second


def test_a_listing_built_alone_equals_the_same_listing_in_a_corpus(sources):
    alone = build_listing(150, SEED, sources, fake_point)
    in_corpus = build_corpus(SEED, 200, sources, fake_point)[149]
    assert alone == in_corpus


def test_a_listing_does_not_depend_on_the_hash_seed():
    code = (
        "from generator import build_listing, load_sources;"
        "from generator import load_street_points;"
        "listing, record = build_listing(7, 2026, load_sources(), load_street_points());"
        "print(listing.model_dump_json() + record.model_dump_json())"
    )
    outputs = []
    for hash_seed in ("0", "1"):
        # UTF-8 on both ends of the pipe: the output holds Hebrew, and the Windows default code page cannot read it.
        env = {**os.environ, "PYTHONHASHSEED": hash_seed, "PYTHONIOENCODING": "utf-8"}
        result = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, encoding="utf-8", check=True
        )
        outputs.append(result.stdout)
    # Not empty: two empty outputs would be equal and prove nothing.
    assert '"listing_id":"gen-0007"' in outputs[0]
    assert outputs[0] == outputs[1]


def test_the_text_is_marked_as_not_written_yet(corpus):
    assert all(listing.owner_description == TEXT_NOT_WRITTEN for listing, _ in corpus)


def test_the_point_comes_from_the_point_function(corpus):
    assert all((listing.location.lat, listing.location.lon) == FAKE_POINT for listing, _ in corpus)


# --- the point (step 1.2e-3) ---

POINT_SEED = 2126
POINT_COUNT = 200


def without_point(listing, record) -> tuple[dict, dict]:
    listing_data, record_data = listing.model_dump(), record.model_dump()
    for data in (listing_data["location"], record_data["truth"]["location"]):
        del data["lat"], data["lon"]
    return listing_data, record_data


def test_the_point_changes_no_other_fact(sources):
    # The point has its own rng: swapping the point function leaves every other draw as it was.
    def another_point(city, neighborhood, street, rng):
        rng.random()
        return (32.1, 34.79)

    for index in (1, 2, 3, 50):
        assert without_point(*build_listing(index, SEED, sources, fake_point)) == without_point(
            *build_listing(index, SEED, sources, another_point)
        )


def test_the_point_function_gets_the_listing_point_rng(sources):
    received = []

    def recording_point(city, neighborhood, street, rng):
        received.append(rng.random())
        return FAKE_POINT

    build_listing(7, SEED, sources, recording_point)
    assert received == [random.Random(f"{SEED}:7:point").random()]


@pytest.fixture(scope="module")
def real_points():
    return load_street_points()


@pytest.fixture(scope="module")
def point_corpus(sources, real_points):
    return build_corpus(POINT_SEED, POINT_COUNT, sources, real_points)


@pytest.fixture(scope="module")
def geometry():
    return load_street_geometry((ROOT / "data" / "street_geometry.json").read_text(encoding="utf-8"))


def test_the_same_seed_and_index_give_the_same_real_point(sources, real_points):
    first = build_listing(9, POINT_SEED, sources, real_points)[0].location
    second = build_listing(9, POINT_SEED, sources, real_points)[0].location
    assert (first.lat, first.lon) == (second.lat, second.lon)


def _distance_to_segment_m(point, a, b) -> float:
    """Planar distance from a point to a segment, in the same local projection as streets.py."""
    lat0 = math.radians((a[0] + b[0]) / 2)

    def xy(p):
        return (math.radians(p[1]) * math.cos(lat0) * EARTH_RADIUS_M, math.radians(p[0]) * EARTH_RADIUS_M)

    (px, py), (ax, ay), (bx, by) = xy(point), xy(a), xy(b)
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


# Derived from the rounding to 6 decimals: half a millionth of a degree is up to about 5.5 cm of
# latitude and 4.7 cm of longitude here, about 7 cm together. 0.1 m covers that and nothing more.
ON_STREET_M = 0.1


def test_every_real_point_lies_on_its_street_and_inside_the_area(point_corpus, geometry):
    (lat_min, lat_max), (lon_min, lon_max) = AREA_BOUNDS["lat"], AREA_BOUNDS["lon"]
    for listing, _ in point_corpus:
        place = listing.location
        point = (place.lat, place.lon)
        lines = geometry[(place.city, place.street)]
        distance = min(_distance_to_segment_m(point, a, b) for line in lines for a, b in zip(line, line[1:]))
        assert distance < ON_STREET_M, (listing.listing_id, place.city, place.street, point, distance)
        assert lat_min <= place.lat <= lat_max and lon_min <= place.lon <= lon_max


def test_two_listings_on_the_same_street_get_different_points(point_corpus):
    by_street = defaultdict(set)
    for listing, _ in point_corpus:
        by_street[(listing.location.city, listing.location.street)].add((listing.location.lat, listing.location.lon))
    shared = {street: points for street, points in by_street.items() if len(points) > 1}
    assert shared  # 200 listings on 73 streets: some streets repeat
    counts = defaultdict(int)
    for listing, _ in point_corpus:
        counts[(listing.location.city, listing.location.street)] += 1
    assert all(len(by_street[street]) == counts[street] for street in by_street)


def test_real_points_are_rounded_to_six_decimals(point_corpus):
    for listing, _ in point_corpus:
        assert listing.location.lat == round(listing.location.lat, 6)
        assert listing.location.lon == round(listing.location.lon, 6)


def test_the_real_point_function_names_a_street_it_has_no_lines_for(real_points):
    with pytest.raises(ValueError, match="tel_aviv.*רחוב שלא קיים"):
        real_points("tel_aviv", "שכונה", "רחוב שלא קיים", random.Random(1))


# --- rules, on every listing of the corpus ---


def test_no_combination_that_is_not_produced(corpus, sources):
    for listing, record in corpus:
        assert sources.rent_table[listing.location.city][record.price_row][record.room_group] is not None
        if listing.features.elevator == "no":
            assert listing.details.floor < 5


def test_nachalat_yitzhak_is_priced_by_street(corpus):
    rows = {"עליית הנוער": "נחלת יצחק (ותיק)", "תוצרת הארץ": "נחלת יצחק (מגדלים)"}
    seen = set()
    for listing, record in corpus:
        if listing.location.street in rows:
            assert record.price_row == rows[listing.location.street]
            seen.add(listing.location.street)
    assert seen == set(rows)  # both streets occur, so the check is not empty


def test_rooms_follow_the_room_group(corpus):
    for listing, record in corpus:
        rooms = listing.details.rooms
        if record.room_group < 5:
            assert rooms in (record.room_group, record.room_group + 0.5)
        else:
            assert rooms in (5, 5.5, 6)


def test_only_the_v1_property_types_and_studios_only_up_to_1_5_rooms(corpus):
    for listing, _ in corpus:
        kind = listing.details.property_type
        assert kind in ("apartment", "garden_apartment", "roof_or_penthouse", "studio_or_loft")
        if kind == "studio_or_loft":
            assert listing.details.rooms <= 1.5


def test_areas_follow_the_rooms_and_the_property_type(corpus, sources):
    garden = a(sources, "garden added to area_sqm, garden_apartment")
    roof = a(sources, "roof added to area_sqm, roof_or_penthouse")
    for listing, _ in corpus:
        d = listing.details
        low, high = sources.assumptions[("rooms", f"{d.rooms:g}", "built_area_sqm")]
        assert low <= d.built_area_sqm <= high
        added = d.area_sqm - d.built_area_sqm
        if d.property_type == "garden_apartment":
            assert garden[0] <= added <= garden[1]
        elif d.property_type == "roof_or_penthouse":
            assert roof[0] <= added <= roof[1]
        else:
            assert added == 0


def test_floors_follow_the_building_and_the_property_type(corpus):
    for listing, _ in corpus:
        d = listing.details
        assert 2 <= d.total_floors <= 8
        assert 0 <= d.floor <= d.total_floors
        if d.property_type == "garden_apartment":
            assert d.floor == 0
        if d.property_type == "roof_or_penthouse":
            assert d.floor == d.total_floors


def test_a_building_of_5_floors_or_more_always_has_an_elevator(corpus):
    for listing, _ in corpus:
        if listing.details.total_floors >= 5:
            assert listing.features.elevator == "yes"


def test_a_building_of_2_floors_never_has_an_elevator(corpus):
    # Rule b1 (docs/data-generation-rules.md): an elevator in a 2-floor building (gen-0075, corpus v1).
    low = [listing for listing, _ in corpus if listing.details.total_floors == 2]
    assert low
    for listing in low:
        assert listing.features.elevator == "no", listing.listing_id
        assert listing.features.accessible == "no", listing.listing_id


def test_features_that_depend_on_other_facts(corpus):
    for listing, _ in corpus:
        f = listing.features
        if f.mamad == "yes":
            assert f.mamak == "no"
        if f.elevator == "no":
            assert f.accessible == "no"
        if listing.details.rooms < 3:
            assert f.master_suite == "no"


def test_toilets_and_showers(corpus):
    for listing, _ in corpus:
        d = listing.details
        if listing.features.master_suite == "yes":
            assert d.toilets >= 2 and d.showers >= 2
        elif d.rooms <= 2.5:
            assert (d.toilets, d.showers) == (1, 1)
        else:
            assert d.toilets in (1, 2) and d.showers in (1, 2)


def test_balconies(corpus):
    for listing, _ in corpus:
        d = listing.details
        assert d.balconies in (0, 1, 2)
        assert 4 * d.balconies <= d.balcony_sqm <= 12 * d.balconies


def test_parking_cost_follows_the_parking_spots(corpus):
    for listing, record in corpus:
        parking = record.truth.field_costs.parking
        if listing.details.parking_spots == 0:
            assert parking.status == "none"
        elif parking.status == "extra":
            assert 700 <= parking.amount <= 1300 and parking.amount % 10 == 0
            assert parking.period_months == 1
        else:
            assert parking.status == "included"


def test_arnona_is_placed_by_built_area(corpus, sources):
    areas = [sources.assumptions[key] for key in sources.assumptions if key[0] == "rooms"]
    smallest, largest = min(low for low, _ in areas), max(high for _, high in areas)
    for listing, record in corpus:
        p, cost = record.arnona, record.truth.field_costs.arnona
        low, high = sources.monthly_costs[listing.location.city][listing.location.neighborhood]["arnona"]
        assert (p.low, p.high) == (low, high)
        position = Fraction(listing.details.built_area_sqm - smallest, largest - smallest)
        assert p.position == float(position) and p.noise == 0
        assert cost.status == "extra" and cost.period_months == 1
        assert cost.amount == p.amount == round_half_up(low + position * (high - low), 10)


def test_arnona_does_not_go_down_as_the_area_goes_up_within_a_neighborhood(corpus):
    by_neighborhood = defaultdict(list)
    for listing, record in corpus:
        key = (listing.location.city, listing.location.neighborhood)
        by_neighborhood[key].append((listing.details.built_area_sqm, record.truth.field_costs.arnona.amount))
    for pairs in by_neighborhood.values():
        amounts = [amount for _, amount in sorted(pairs)]
        assert amounts == sorted(amounts)


def test_vaad_is_placed_by_building_with_noise_in_the_lower_part_of_the_range(corpus, sources):
    floors_low, floors_high = a(sources, "total_floors")
    used = a(sources, "vaad: part of the neighborhood's range used, no towers in V1")
    noise = a(sources, "vaad: noise around the position, ± part of the used range")
    for listing, record in corpus:
        p, cost = record.vaad, record.truth.field_costs.vaad
        low, high = sources.monthly_costs[listing.location.city][listing.location.neighborhood]["vaad"]
        assert (p.low, p.high) == (low, high) and p.used_part == float(used)
        elevator = 1 if listing.features.elevator == "yes" else 0
        position = (Fraction(listing.details.total_floors - floors_low, floors_high - floors_low) + elevator) / 2
        assert p.position == float(position)
        assert abs(p.noise) <= noise
        assert p.final_position == min(max(p.position + p.noise, 0.0), 1.0)
        assert cost.status == "extra" and cost.period_months == 1
        assert cost.amount == p.amount == round_half_up(low + Fraction(p.final_position) * used * (high - low), 10)
        assert low <= cost.amount <= low + used * (high - low) + 5  # +5: rounding to 10


def test_broker_fee_follows_the_advertiser(corpus):
    for listing, record in corpus:
        fee = record.truth.field_costs.broker_fee
        if listing.publication.advertiser_type == "private":
            assert fee.status == "none"
        else:
            assert (fee.status, fee.months_of_rent) in (("extra", 1), ("none", None))


def test_dates_are_inside_their_windows(corpus, sources):
    reference = a(sources, "reference date")
    for listing, _ in corpus:
        assert 0 <= (reference - listing.publication.created_at).days <= 60
        assert 0 <= (listing.entry.entry_date - reference).days <= 90


def test_nothing_in_the_truth_is_unknown(corpus):
    # The truth, not the listing: from step 1a a shown cost can be unknown.
    for _, record in corpus:
        dumped = record.truth.model_dump_json()
        assert '"unknown"' not in dumped
        d = record.truth.details
        for value in (d.balcony_sqm, d.toilets, d.showers, d.balconies, d.parking_spots, record.truth.entry.entry_date):
            assert value is not None


# --- the answer sheet ---


def test_the_rent_is_the_final_price_and_can_be_recomputed(corpus, sources):
    for listing, record in corpus:
        assert listing.field_costs.rent_monthly == record.price.final
        factor = Fraction(1)
        for value in record.price.coefficients.values():
            factor *= 1 + Fraction(str(value))
        assert round_half_up(record.price.base * factor, sources.rounding) == record.price.final


def test_the_price_coefficients_follow_the_true_features(corpus):
    for listing, record in corpus:
        f, applied = listing.features, record.price.coefficients
        expected = MAMAD if f.mamad == "yes" else MAMAK if f.mamak == "yes" else BUILDING_SHELTER if f.building_shelter == "yes" else None
        assert [name for name in applied if name != NO_ELEVATOR_FLOOR_3_4] == ([expected] if expected else [])
        no_elevator_3_4 = f.elevator == "no" and listing.details.floor in (3, 4)
        assert (NO_ELEVATOR_FLOOR_3_4 in applied) == no_elevator_3_4


def test_the_record_holds_the_truth_of_the_listing(corpus):
    # Every part but the costs is shown as it is; the costs are shown by the text plan (step 1a).
    for listing, record in corpus:
        assert record.index == int(listing.listing_id[4:])
        for name in Truth.model_fields:
            if name != "field_costs":
                assert getattr(record.truth, name) == getattr(listing, name), name
        assert record.price.outlier_type is None


FIELD_STATES = {"field_only", "both_match", "both_conflict"}


def test_each_shown_cost_follows_its_state_in_the_text_plan(corpus):
    for listing, record in corpus:
        for cost, cost_plan in record.text_plan.costs:
            shown, true = getattr(listing.field_costs, cost), getattr(record.truth.field_costs, cost)
            expected = true if cost_plan.state in FIELD_STATES else CostItem(status="unknown")
            assert shown == expected, (listing.listing_id, cost, cost_plan.state)


def test_the_shown_rent_is_always_the_true_rent(corpus):
    for listing, record in corpus:
        assert listing.field_costs.rent_monthly == record.truth.field_costs.rent_monthly


def test_the_text_plan_has_its_own_rng_and_does_not_move_the_truth(sources, monkeypatch):
    import generator

    received = []
    real_plan_costs = generator.plan_costs

    def recording_plan_costs(true_costs, rng, params, rounding):
        received.append(rng.random())
        return real_plan_costs(true_costs, random.Random(0), params, rounding)

    _, before = build_listing(7, SEED, sources, fake_point)
    monkeypatch.setattr(generator, "plan_costs", recording_plan_costs)
    _, after = build_listing(7, SEED, sources, fake_point)
    assert received == [random.Random(f"{SEED}:7:plan").random()]
    assert after.truth == before.truth


def test_every_cost_state_has_at_least_15_cases_in_the_first_corpus(sources):
    # Section 7.3 of the design document: at least 15 examples of each state, over the costs.
    counts = Counter(
        cost_plan.state
        for _, record in build_corpus(2126, 200, sources, fake_point)
        for _, cost_plan in record.text_plan.costs
    )
    short = {state: counts[state] for state in STATES if counts[state] < 15}
    assert not short, short


def test_the_style_is_drawn_from_the_plan_rng_after_the_costs(corpus, sources):
    # The costs take the first draws of the plan rng, so adding the style did not move a cost state.
    for listing, record in corpus[:50]:
        rng = random.Random(f"{SEED}:{record.index}:plan")
        shown, costs_plan = plan_costs(record.truth.field_costs, rng, sources.plan, 10)
        assert costs_plan == record.text_plan.costs
        assert shown == listing.field_costs
        assert record.text_plan.style == draw_style(rng, sources.plan, record.truth.publication.advertiser_type)
        # The planted features come last, so they moved neither a cost state nor the style.
        assert record.text_plan.planted == draw_planted(rng, sources.plan, record.truth.details.condition)


def test_a_planted_renovated_never_contradicts_the_condition_field(corpus):
    for listing, record in corpus:
        if record.text_plan.planted.renovated.value == "yes":
            assert listing.details.condition == "renovated", listing.listing_id


def test_the_generator_version_is_6():
    # 1: the first saved corpus (corpus/seed-2126). 2: costs shown by the text plan (step 1a).
    # 3: the style of the text (length, tone, facts mentioned) in the text plan.
    # 4: a long text gets at least 4 facts. 5: planted features (bright, quiet, renovated), drawn last.
    # 6: no elevator in a building of 2 floors (review of corpus v1, gen-0075).
    assert GENERATOR_VERSION == 6


def test_the_record_survives_a_json_round_trip(corpus):
    for _, record in corpus[:50]:
        assert AnswerRecord.model_validate_json(record.model_dump_json()) == record


# --- validity on the real files ---


def test_every_listing_passes_the_schema_and_the_location_check(corpus, sources):
    for listing, _ in corpus:
        check_location(listing.location, sources.locations)
        again = Listing.model_validate_json(listing.model_dump_json())
        assert json.loads(again.model_dump_json()) == json.loads(listing.model_dump_json())


# --- conditional rates ---

RATES_COUNT = 2000
MIN_GROUP = 200  # if a group is smaller, raise RATES_COUNT; never lower this


@pytest.fixture(scope="module")
def rates_corpus(sources):
    return build_corpus(SEED + 100, RATES_COUNT, sources, fake_point)


def _rates(sources):
    """(name, share in the file, which listings the rule applies to, which of them have the property)."""
    return [
        ("mamak among no mamad", a(sources, "mamak, only when there is no mamad"),
         lambda l, r: l.features.mamad == "no", lambda l, r: l.features.mamak == "yes"),
        ("accessible among elevator", a(sources, "accessible, only when there is an elevator"),
         lambda l, r: l.features.elevator == "yes", lambda l, r: l.features.accessible == "yes"),
        ("master suite from 3 rooms", a(sources, "master_suite, only from 3 rooms"),
         lambda l, r: l.details.rooms >= 3, lambda l, r: l.features.master_suite == "yes"),
        ("elevator in 3 to 4 floors", a(sources, "elevator, total_floors 3 to 4"),
         lambda l, r: 3 <= l.details.total_floors <= 4, lambda l, r: l.features.elevator == "yes"),
        ("studio among 1–1.5 rooms", sources.assumptions[("property_type", "studio_or_loft", "share, 1–1.5 rooms")],
         lambda l, r: l.details.rooms <= 1.5, lambda l, r: l.details.property_type == "studio_or_loft"),
        ("half rooms in groups 1–4", a(sources, "rooms, groups 1–4: half (1.5, 2.5, 3.5, 4.5)"),
         lambda l, r: r.room_group < 5, lambda l, r: l.details.rooms % 1 == 0.5),
        ("one month among broker offices", a(sources, "broker fee, broker_office: one month of rent (months_of_rent 1), VAT not included"),
         lambda l, r: l.publication.advertiser_type == "broker_office", lambda l, r: r.truth.field_costs.broker_fee.status == "extra"),
        ("extra among parking", a(sources, "parking, when there is a spot: extra"),
         lambda l, r: l.details.parking_spots > 0, lambda l, r: r.truth.field_costs.parking.status == "extra"),
    ]


def test_each_conditional_group_is_large_enough(rates_corpus, sources):
    for name, _, applies, _ in _rates(sources):
        size = sum(1 for listing, record in rates_corpus if applies(listing, record))
        assert size >= MIN_GROUP, f"{name}: only {size} listings; raise RATES_COUNT"


def test_each_conditional_rate_matches_the_file(rates_corpus, sources):
    # Set before running: 4 standard errors of a share p over a group of n listings.
    for name, share, applies, has in _rates(sources):
        group = [(listing, record) for listing, record in rates_corpus if applies(listing, record)]
        p, n = float(share), len(group)
        observed = sum(1 for listing, record in group if has(listing, record)) / n
        tolerance = 4 * math.sqrt(p * (1 - p) / n)
        assert abs(observed - p) <= tolerance, f"{name}: {observed:.3f} vs {p:.3f} ± {tolerance:.3f} (n={n})"
