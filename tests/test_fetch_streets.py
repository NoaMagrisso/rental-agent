"""Unit tests for fetch_streets.py: the query, reading the response, and the two modes.

No network: the response is made up, and the network mode is tested with a fake fetch function.
The real fetch runs only by hand, after the author approves.
"""

import json
from pathlib import Path

import pytest

from fetch_streets import (
    APPROVED_ALIASES,
    ATTRIBUTION,
    CITY_OSM_NAMES,
    HIGHWAY_TYPES,
    LOCATIONS,
    SOURCE_FILES,
    SOURCE_NETWORK,
    build_document,
    build_query,
    document_from_files,
    document_from_network,
    geometry_document,
    parse_overpass,
    read_response,
    response_file,
    write_query_files,
)
from streets import load_street_geometry

SAMPLE = Path(__file__).parent / "overpass_sample_tel_aviv.json"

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
        {"tel_aviv": lines}, {"tel_aviv": ALIASES}, {"tel_aviv": "query text"}, fetched_at="2026-12-07", source="s"
    )
    assert "ODbL" in doc["license"] and "OpenStreetMap contributors" in doc["license"]
    assert doc["attribution"] == ATTRIBUTION == "© OpenStreetMap contributors"
    assert doc["aliases"] == {"tel_aviv": ALIASES}
    geometry = load_street_geometry(json.dumps(doc, ensure_ascii=False))
    assert set(geometry) == {("tel_aviv", "רוטשילד"), ("tel_aviv", "אלנבי"), ("tel_aviv", "המלך ג'ורג'")}


# --- saved responses (--from-files) and the queries to paste (--print-queries) ---

SAMPLE_LOCATIONS = {"tel_aviv": {"לב תל אביב": ["אלנבי", "דיזנגוף"]}}


def test_a_saved_raw_overpass_export_is_read():
    response = read_response(SAMPLE)
    assert len(response["elements"]) == 3


@pytest.mark.parametrize("drop", ["elements", "osm3s"])
def test_a_saved_file_that_is_not_a_raw_overpass_export_is_rejected(tmp_path, drop):
    doc = json.loads(SAMPLE.read_text(encoding="utf-8"))
    del doc[drop]
    path = tmp_path / "overpass_tel_aviv.json"
    path.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match=drop):
        read_response(path)


def test_a_missing_saved_file_names_the_path_and_the_way_to_make_it(tmp_path):
    with pytest.raises(FileNotFoundError, match="overpass_tel_aviv.json.*--print-queries"):
        read_response(response_file("tel_aviv", tmp_path))


def test_response_files_are_named_by_city():
    assert response_file("ramat_gan", Path("osm_raw")) == Path("osm_raw") / "overpass_ramat_gan.json"


QUERY_AS_RUN = "[out:json];\n// the query exactly as pasted in overpass-turbo\nout geom;\n"


def saved_dir(tmp_path: Path, query_text: str = QUERY_AS_RUN) -> Path:
    """A raw directory with the sample response and the query that was run for it."""
    (tmp_path / "overpass_tel_aviv.json").write_text(SAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "query_tel_aviv.overpassql").write_text(query_text, encoding="utf-8")
    return tmp_path


def test_the_document_from_saved_files_goes_through_parse_overpass(tmp_path):
    doc, report = document_from_files(SAMPLE_LOCATIONS, {}, saved_dir(tmp_path))
    geometry = load_street_geometry(json.dumps(doc, ensure_ascii=False))
    assert set(geometry) == {("tel_aviv", "אלנבי")}  # the footway is ignored, דיזנגוף is not found
    assert [line["osm_way"] for line in doc["streets"]["tel_aviv"]["אלנבי"]] == [9]
    assert any("NOT FOUND דיזנגוף" in line and "כיכר דיזנגוף" in line for line in report)


def test_from_files_the_query_recorded_is_the_saved_query_as_run(tmp_path):
    # Not rebuilt by build_query: the aliases may have changed since the query was pasted.
    doc, _ = document_from_files(SAMPLE_LOCATIONS, {}, saved_dir(tmp_path))
    assert doc["queries"] == {"tel_aviv": QUERY_AS_RUN}


def test_from_files_the_source_says_overpass_turbo_by_hand(tmp_path):
    doc, _ = document_from_files(SAMPLE_LOCATIONS, {}, saved_dir(tmp_path))
    assert doc["source"] == SOURCE_FILES
    assert "overpass-turbo.eu" in SOURCE_FILES and "by hand" in SOURCE_FILES


def test_from_files_a_missing_query_file_names_its_path(tmp_path):
    saved_dir(tmp_path)
    (tmp_path / "query_tel_aviv.overpassql").unlink()
    with pytest.raises(FileNotFoundError, match="query_tel_aviv.overpassql"):
        document_from_files(SAMPLE_LOCATIONS, {}, tmp_path)


def test_from_files_an_alias_is_applied_and_recorded(tmp_path):
    aliases = {"tel_aviv": {"דיזנגוף": "כיכר דיזנגוף"}}
    doc, _ = document_from_files(SAMPLE_LOCATIONS, aliases, saved_dir(tmp_path))
    assert [line["osm_way"] for line in doc["streets"]["tel_aviv"]["דיזנגוף"]] == [7]
    assert doc["aliases"] == aliases


def test_from_network_the_query_recorded_is_the_one_sent_and_the_source_says_api():
    sent = []

    def fake_fetch(query: str) -> dict:
        sent.append(query)
        return read_response(SAMPLE)

    doc, _ = document_from_network(SAMPLE_LOCATIONS, {}, fake_fetch)
    expected = build_query(CITY_OSM_NAMES["tel_aviv"], ["אלנבי", "דיזנגוף"], {})
    assert sent == [expected]
    assert doc["queries"] == {"tel_aviv": expected}
    assert doc["source"] == SOURCE_NETWORK


def test_the_document_holds_the_date_of_the_data_and_the_attribution(tmp_path):
    doc, _ = document_from_files(SAMPLE_LOCATIONS, {}, saved_dir(tmp_path))
    assert doc["fetched_at"] == "2026-12-07"  # from osm3s.timestamp_osm_base
    assert doc["attribution"] == "© OpenStreetMap contributors"


def test_the_date_is_the_earliest_data_date_across_cities():
    late = read_response(SAMPLE)
    early = json.loads(json.dumps(late))
    early["osm3s"]["timestamp_osm_base"] = "2026-12-05T23:00:00Z"
    locations = {"tel_aviv": {"x": ["אלנבי"]}, "ramat_gan": {"y": ["אלנבי"]}}
    doc, _ = build_document(
        locations, {"tel_aviv": late, "ramat_gan": early}, {}, queries={"tel_aviv": "q", "ramat_gan": "q"}, source="s"
    )
    assert doc["fetched_at"] == "2026-12-05"


# --- --print-queries ---


def test_the_queries_to_paste_are_written_from_build_query(tmp_path):
    paths = write_query_files(SAMPLE_LOCATIONS, {}, tmp_path)
    assert paths == [tmp_path / "query_tel_aviv.overpassql"]
    expected = build_query(CITY_OSM_NAMES["tel_aviv"], ["אלנבי", "דיזנגוף"], {})
    assert paths[0].read_text(encoding="utf-8") == expected


def test_print_queries_refuses_to_overwrite_a_saved_query(tmp_path):
    # The saved query is the record of what was run: overwriting it would break that record.
    saved_dir(tmp_path)
    with pytest.raises(FileExistsError, match="query_tel_aviv.overpassql"):
        write_query_files(SAMPLE_LOCATIONS, {}, tmp_path)
    assert (tmp_path / "query_tel_aviv.overpassql").read_text(encoding="utf-8") == QUERY_AS_RUN


def test_print_queries_writes_nothing_when_any_query_file_exists(tmp_path):
    locations = {"tel_aviv": {"x": ["אלנבי"]}, "ramat_gan": {"y": ["ביאליק"]}}
    (tmp_path / "query_ramat_gan.overpassql").write_text(QUERY_AS_RUN, encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_query_files(locations, {}, tmp_path)
    assert not (tmp_path / "query_tel_aviv.overpassql").exists()


def test_print_queries_overwrites_only_when_asked(tmp_path):
    saved_dir(tmp_path)
    write_query_files(SAMPLE_LOCATIONS, {}, tmp_path, overwrite=True)
    expected = build_query(CITY_OSM_NAMES["tel_aviv"], ["אלנבי", "דיזנגוף"], {})
    assert (tmp_path / "query_tel_aviv.overpassql").read_text(encoding="utf-8") == expected


# --- the approved aliases ---


def test_the_aliases_are_exactly_the_approved_ones():
    # Approved 2026-12-07. "מבוא נגבה" is a different street and is not an alias.
    assert APPROVED_ALIASES == {"ramat_gan": {"נגבה": "דרך נגבה", "אהרון קציר": "שדרות אהרון קציר"}}


def test_every_alias_is_for_a_street_of_its_city_in_locations():
    locations = json.loads(LOCATIONS.read_text(encoding="utf-8"))
    for city, aliases in APPROVED_ALIASES.items():
        streets = {street for names in locations[city].values() for street in names}
        for ours, osm in aliases.items():
            assert ours in streets
            assert osm != ours
