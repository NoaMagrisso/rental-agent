"""Unit tests for the pure parts of fetch_streets.py: the query and reading the response.

No network: the response is made up. The function that sends the query (main) is not tested
here; it runs once, by hand, only after the author approves.
"""

import json

import pytest

from fetch_streets import HIGHWAY_TYPES, build_query, geometry_document, parse_overpass
from streets import load_street_geometry

STREETS = ["רוטשילד", "אלנבי", "המלך ג'ורג'", "דיזנגוף"]
ALIASES = {"רוטשילד": "שדרות רוטשילד"}


def way(way_id: int, name: str, highway: str, points, name_key: str = "name") -> dict:
    return {
        "type": "way",
        "id": way_id,
        "tags": {name_key: name, "highway": highway},
        "geometry": [{"lat": lat, "lon": lon} for lat, lon in points],
    }


RESPONSE = {
    "elements": [
        way(10, "שדרות רוטשילד", "primary", [(32.0631234567, 34.7741234567), (32.0651, 34.7751)]),
        way(9, "אלנבי", "residential", [(32.0700, 34.7700), (32.0710, 34.7710)]),
        way(3, "אלנבי", "secondary", [(32.0690, 34.7690), (32.0700, 34.7700)]),
        way(4, "אלנבי", "footway", [(32.0600, 34.7600), (32.0601, 34.7601)]),
        way(5, "המלך ג׳ורג׳", "tertiary", [(32.0720, 34.7740), (32.0730, 34.7750)]),
        way(7, "כיכר דיזנגוף", "pedestrian", [(32.0780, 34.7740), (32.0781, 34.7741)]),
    ]
}


# --- the query ---


def test_the_query_is_limited_to_the_city_area():
    query = build_query("תל אביב-יפו", STREETS, ALIASES)
    assert 'area["boundary"="administrative"]["name"="תל אביב-יפו"]' in query
    assert "out geom;" in query


def test_the_query_asks_only_for_the_approved_road_types():
    query = build_query("תל אביב-יפו", STREETS, ALIASES)
    for highway in ("pedestrian", "living_street", "residential", "primary"):
        assert highway in query
    for highway in ("footway", "service", "steps", "motorway"):
        assert highway not in query


def test_the_query_names_every_street_through_its_alias_and_tolerates_quote_and_space_forms():
    query = build_query("תל אביב-יפו", STREETS, ALIASES)
    assert "שדרות[- ־]רוטשילד" in query  # the alias, with hyphen, space or maqaf
    assert "אלנבי" in query and "דיזנגוף" in query
    assert "המלך[- ־]ג['׳]ורג['׳]" in query


def test_a_gershayim_in_a_name_is_escaped_inside_the_query_string():
    # The name pattern sits inside a double-quoted Overpass string: a bare '"' would end it.
    query = build_query("גבעתיים", ['רמב"ם'], {})
    assert 'רמב[\\"״]ם' in query


def test_a_name_with_an_unsupported_character_is_rejected():
    with pytest.raises(ValueError, match="אלנבי."):
        build_query("תל אביב-יפו", ["אלנבי."], {})


def test_the_approved_road_types_are_exactly_these():
    assert set(HIGHWAY_TYPES) == {
        "trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "pedestrian",
    }


# --- reading the response ---


def test_a_street_is_matched_exactly_after_normalization():
    lines, _ = parse_overpass(RESPONSE, STREETS, ALIASES)
    assert [line["osm_way"] for line in lines["המלך ג'ורג'"]] == [5]


def test_a_street_is_matched_through_its_alias():
    lines, _ = parse_overpass(RESPONSE, STREETS, ALIASES)
    assert [line["osm_way"] for line in lines["רוטשילד"]] == [10]


def test_lines_are_sorted_by_way_id_and_other_road_types_are_ignored():
    lines, _ = parse_overpass(RESPONSE, STREETS, ALIASES)
    assert [line["osm_way"] for line in lines["אלנבי"]] == [3, 9]  # way 4 is a footway


def test_points_are_rounded_to_six_decimals():
    lines, _ = parse_overpass(RESPONSE, STREETS, ALIASES)
    assert lines["רוטשילד"][0]["points"][0] == [32.063123, 34.774123]


def test_an_unmatched_street_is_reported_with_candidate_names_and_gets_no_line():
    lines, unmatched = parse_overpass(RESPONSE, STREETS, ALIASES)
    assert "דיזנגוף" not in lines
    assert unmatched == {"דיזנגוף": ["כיכר דיזנגוף"]}


def test_name_he_is_used_when_name_is_missing():
    response = {"elements": [way(1, "אלנבי", "residential", [(32.07, 34.77), (32.071, 34.771)], name_key="name:he")]}
    lines, _ = parse_overpass(response, ["אלנבי"], {})
    assert [line["osm_way"] for line in lines["אלנבי"]] == [1]


# --- the document ---


def test_the_document_carries_the_license_and_reads_back():
    lines, _ = parse_overpass(RESPONSE, STREETS, ALIASES)
    doc = geometry_document(
        {"tel_aviv": lines}, {"tel_aviv": ALIASES}, {"tel_aviv": "query text"}, fetched_at="2026-12-07"
    )
    assert "ODbL" in doc["license"] and "OpenStreetMap contributors" in doc["license"]
    assert doc["aliases"] == {"tel_aviv": ALIASES}
    geometry = load_street_geometry(json.dumps(doc, ensure_ascii=False))
    assert set(geometry) == {("tel_aviv", "רוטשילד"), ("tel_aviv", "אלנבי"), ("tel_aviv", "המלך ג'ורג'")}
