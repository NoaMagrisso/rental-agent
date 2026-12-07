"""Unit tests for streets.py: reading street geometry, name normalization, a point along a street,
and the check of a geometry file against data/locations.json.

No model calls, no network. Every line here is made up, near Tel Aviv so the distances are
realistic, except in the one test that checks the real data/street_geometry.json.
"""

import json
import math
import random
from pathlib import Path

import pytest

from streets import (
    AREA_BOUNDS,
    ATTRIBUTION,
    check_street_geometry,
    line_length_m,
    load_street_geometry,
    normalize_name,
    point_on_street,
)

DATA = Path(__file__).parent.parent / "data"

EARTH_RADIUS_M = 6_371_000

# A horizontal piece and a vertical piece, about 100 m and 300 m.
SHORT = [[32.08, 34.78], [32.08, 34.78106]]
LONG = [[32.08, 34.79], [32.0827, 34.79]]
# One street drawn as a polyline with three segments.
BENT = [[32.07, 34.77], [32.0705, 34.77], [32.0705, 34.7710], [32.0712, 34.7710]]


def document(streets=None, **overrides) -> str:
    doc = {
        "source": "OpenStreetMap, via the Overpass API",
        "license": "ODbL 1.0. © OpenStreetMap contributors",
        "attribution": "© OpenStreetMap contributors",
        "fetched_at": "2026-12-07",
        "highway_types": ["residential"],
        "queries": {},
        "aliases": {},
        "streets": streets if streets is not None else {"tel_aviv": {"אלנבי": [{"osm_way": 1, "points": BENT}]}},
    }
    doc.update(overrides)
    return json.dumps(doc, ensure_ascii=False)


def street(*lines) -> dict:
    return {"tel_aviv": {"אלנבי": [{"osm_way": i + 1, "points": points} for i, points in enumerate(lines)]}}


def distance_to_segment_m(point, a, b) -> float:
    """Planar distance from a point to a segment, in the same local projection as the code."""
    lat0 = math.radians((a[0] + b[0]) / 2)

    def xy(p):
        return (math.radians(p[1]) * math.cos(lat0) * EARTH_RADIUS_M, math.radians(p[0]) * EARTH_RADIUS_M)

    (px, py), (ax, ay), (bx, by) = xy(point), xy(a), xy(b)
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def distance_to_line_m(point, points) -> float:
    return min(distance_to_segment_m(point, a, b) for a, b in zip(points, points[1:]))


# --- reading the file ---


def test_lines_are_read_by_city_and_street():
    geometry = load_street_geometry(document())
    assert geometry[("tel_aviv", "אלנבי")] == [[tuple(p) for p in BENT]]


def test_an_unknown_city_is_rejected():
    with pytest.raises(ValueError, match="haifa"):
        load_street_geometry(document({"haifa": {"הרצל": [{"osm_way": 1, "points": SHORT}]}}))


def test_a_street_without_lines_is_rejected():
    with pytest.raises(ValueError, match="אלנבי"):
        load_street_geometry(document({"tel_aviv": {"אלנבי": []}}))


def test_a_line_with_one_point_is_rejected_with_its_street():
    with pytest.raises(ValueError, match="אלנבי"):
        load_street_geometry(document(street([[32.08, 34.78]])))


def test_a_line_of_zero_length_is_rejected_with_its_street():
    with pytest.raises(ValueError, match="אלנבי"):
        load_street_geometry(document(street([[32.08, 34.78], [32.08, 34.78]])))


@pytest.mark.parametrize("point", [[91.0, 34.78], [32.08, 181.0], [32.08], ["32.08", 34.78]])
def test_a_point_that_is_not_a_valid_lat_lon_pair_is_rejected(point):
    with pytest.raises(ValueError, match="אלנבי"):
        load_street_geometry(document(street([[32.08, 34.78], point])))


@pytest.mark.parametrize("key", ["source", "license", "attribution", "fetched_at", "queries", "streets", "aliases"])
def test_a_missing_top_level_key_is_rejected(key):
    doc = json.loads(document())
    del doc[key]
    with pytest.raises(ValueError, match=key):
        load_street_geometry(json.dumps(doc, ensure_ascii=False))


# --- names ---


@pytest.mark.parametrize(
    ("ours", "osm"),
    [
        ('רמב"ם', "רמב״ם"),  # ASCII quote vs Hebrew gershayim
        ("המלך ג'ורג'", "המלך ג׳ורג׳"),  # ASCII apostrophe vs Hebrew geresh
        ("שדרות בן-גוריון", "שדרות בן גוריון"),  # hyphen vs space
        ("שדרות בן-גוריון", "שדרות בן־גוריון"),  # hyphen vs Hebrew maqaf
        ("דרך השלום", "  דרך  השלום "),  # extra spaces
    ],
)
def test_names_that_differ_only_in_punctuation_normalize_to_the_same(ours, osm):
    assert normalize_name(ours) == normalize_name(osm)


def test_normalization_does_not_drop_words():
    # "שדרות רוטשילד" and "רוטשילד" are matched only through an alias approved by hand.
    assert normalize_name("שדרות רוטשילד") != normalize_name("רוטשילד")


# --- length ---


def test_the_length_of_a_line_is_in_meters():
    # 0.001 degree of latitude is about 111.2 m.
    assert line_length_m([(32.08, 34.78), (32.081, 34.78)]) == pytest.approx(111.2, abs=0.5)


def test_the_length_of_a_polyline_is_the_sum_of_its_segments():
    points = [tuple(p) for p in BENT]
    parts = sum(line_length_m([a, b]) for a, b in zip(points, points[1:]))
    assert line_length_m(points) == pytest.approx(parts)


# --- a point along a street ---


def test_the_same_rng_gives_the_same_point():
    geometry = load_street_geometry(document())
    a = point_on_street(geometry, "tel_aviv", "אלנבי", random.Random(5))
    b = point_on_street(geometry, "tel_aviv", "אלנבי", random.Random(5))
    assert a == b


def test_the_point_lies_on_the_street():
    geometry = load_street_geometry(document())
    rng = random.Random(1)
    for _ in range(300):
        point = point_on_street(geometry, "tel_aviv", "אלנבי", rng)
        assert distance_to_line_m(point, BENT) < 0.01


def test_points_are_spread_by_length_across_the_segments_of_a_line():
    # Tolerance fixed before the run: four standard errors of a share over n points.
    points = [[32.08, 34.78], [32.08, 34.78106], [32.0827, 34.78106]]  # about 100 m, then about 300 m
    geometry = load_street_geometry(document(street(points)))
    share = line_length_m(points[:2]) / line_length_m(points)
    n = 4000
    rng = random.Random(2126)
    on_first = sum(
        distance_to_segment_m(point_on_street(geometry, "tel_aviv", "אלנבי", rng), points[0], points[1]) < 0.01
        for _ in range(n)
    )
    assert abs(on_first / n - share) <= 4 * math.sqrt(share * (1 - share) / n)


def test_points_are_spread_by_length_across_the_lines_of_a_street():
    geometry = load_street_geometry(document(street(SHORT, LONG)))
    share = line_length_m(SHORT) / (line_length_m(SHORT) + line_length_m(LONG))
    n = 4000
    rng = random.Random(2126)
    on_short = sum(
        distance_to_line_m(point_on_street(geometry, "tel_aviv", "אלנבי", rng), SHORT) < 0.01 for _ in range(n)
    )
    assert abs(on_short / n - share) <= 4 * math.sqrt(share * (1 - share) / n)


def test_a_street_without_geometry_raises_and_makes_up_no_point():
    geometry = load_street_geometry(document())
    with pytest.raises(ValueError, match="tel_aviv.*דיזנגוף"):
        point_on_street(geometry, "tel_aviv", "דיזנגוף", random.Random(1))


def test_the_same_street_name_in_another_city_is_a_different_street():
    geometry = load_street_geometry(document())
    with pytest.raises(ValueError, match="ramat_gan.*אלנבי"):
        point_on_street(geometry, "ramat_gan", "אלנבי", random.Random(1))


# --- the geometry file checked against locations.json ---

LOCATIONS = {"tel_aviv": {"לב תל אביב": ["אלנבי", "דיזנגוף"]}}


def lines(*points_per_line) -> list[dict]:
    return [{"osm_way": i + 1, "points": points} for i, points in enumerate(points_per_line)]


COVERED = {"tel_aviv": {"אלנבי": lines(BENT), "דיזנגוף": lines(SHORT)}}


def test_a_file_that_covers_exactly_the_streets_of_locations_passes():
    geometry = check_street_geometry(document(COVERED), LOCATIONS)
    assert set(geometry) == {("tel_aviv", "אלנבי"), ("tel_aviv", "דיזנגוף")}


def test_a_street_of_locations_without_geometry_is_rejected():
    with pytest.raises(ValueError, match="tel_aviv.*דיזנגוף"):
        check_street_geometry(document({"tel_aviv": {"אלנבי": lines(BENT)}}), LOCATIONS)


def test_a_street_that_is_not_in_locations_is_rejected():
    streets = {"tel_aviv": {**COVERED["tel_aviv"], "בזל": lines(LONG)}}
    with pytest.raises(ValueError, match="tel_aviv.*בזל"):
        check_street_geometry(document(streets), LOCATIONS)


def test_a_street_of_locations_under_another_city_in_the_file_is_rejected():
    streets = {"tel_aviv": {"אלנבי": lines(BENT)}, "ramat_gan": {"דיזנגוף": lines(SHORT)}}
    with pytest.raises(ValueError, match="דיזנגוף"):
        check_street_geometry(document(streets), LOCATIONS)


@pytest.mark.parametrize(
    "point",
    [
        [32.18, 34.78],  # north of the box
        [31.99, 34.78],  # south of the box
        [32.08, 34.71],  # west, in the sea
        [32.08, 34.88],  # east of the box
        [34.78, 32.08],  # lat and lon swapped
    ],
)
def test_a_point_outside_the_area_of_the_three_cities_is_rejected_with_its_street(point):
    streets = {"tel_aviv": {"אלנבי": lines([[32.08, 34.78], point]), "דיזנגוף": lines(SHORT)}}
    with pytest.raises(ValueError, match="אלנבי"):
        check_street_geometry(document(streets), LOCATIONS)


@pytest.mark.parametrize("attribution", ["", "OpenStreetMap", "© OSM contributors"])
def test_a_file_without_the_exact_attribution_is_rejected(attribution):
    with pytest.raises(ValueError, match="attribution"):
        check_street_geometry(document(COVERED, attribution=attribution), LOCATIONS)


def test_the_area_and_the_attribution_are_the_approved_ones():
    # The area is our decision (2026-12-08), no source: a rough box around Tel Aviv-Yafo,
    # Givatayim and Ramat Gan, with a margin around the points of the real file.
    assert AREA_BOUNDS == {"lat": (32.00, 32.17), "lon": (34.72, 34.87)}
    assert ATTRIBUTION == "© OpenStreetMap contributors"


def test_the_real_geometry_file_covers_exactly_the_streets_of_locations():
    locations = json.loads((DATA / "locations.json").read_text(encoding="utf-8"))
    text = (DATA / "street_geometry.json").read_text(encoding="utf-8")
    geometry = check_street_geometry(text, locations)
    expected = {(city, street) for city, hoods in locations.items() for names in hoods.values() for street in names}
    assert set(geometry) == expected
    assert "ODbL" in json.loads(text)["license"]
