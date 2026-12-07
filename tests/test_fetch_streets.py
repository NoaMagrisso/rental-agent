"""Unit tests for fetch_streets.py: the query, reading the response, and the two modes.

No network: the response is made up, and the network mode is tested with a fake fetch function.
The real fetch runs only by hand, after the author approves.
"""

import json
import re
from pathlib import Path

import pytest

from fetch_streets import (
    APPROVED_ALIASES,
    ATTRIBUTION,
    CITY_OSM_NAMES,
    HIGHWAY_TYPES,
    LOCATIONS,
    QUERY_PARTS,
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
    response_files,
    street_parts,
    write_query_files,
)
from streets import load_street_geometry, normalize_name

SAMPLE = Path(__file__).parent / "overpass_sample_tel_aviv.json"

STREETS = ["רוטשילד", "אלנבי", "המלך ג'ורג'", "דיזנגוף"]
ALIASES = {"רוטשילד": ["שדרות רוטשילד"]}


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


def test_the_tel_aviv_area_name_is_written_as_in_osm():
    # Checked 2026-12-07 against the OSM area 3601382494 (admin_level 8): a Hebrew maqaf between
    # תל and אביב, an en dash between אביב and יפו. "תל אביב-יפו" matched no area.
    assert CITY_OSM_NAMES["tel_aviv"] == "תל־אביב–יפו"
    assert CITY_OSM_NAMES["givatayim"] == "גבעתיים" and CITY_OSM_NAMES["ramat_gan"] == "רמת גן"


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


TWO_NAMES = {"אלנבי": ["אלנבי", "שדרות אלנבי"]}


def test_a_street_with_several_osm_names_is_matched_through_any_of_them():
    response = {
        "elements": [
            way(1, "אלנבי", "residential", [(32.07, 34.77), (32.071, 34.771)]),
            way(2, "שדרות אלנבי", "primary", [(32.072, 34.772), (32.073, 34.773)]),
            way(3, "סמטת אלנבי", "residential", [(32.074, 34.774), (32.075, 34.775)]),
        ]
    }
    lines, _ = parse_overpass(response, ["אלנבי"], TWO_NAMES)
    assert [line["osm_way"] for line in lines["אלנבי"]] == [1, 2]  # 3 is another name


def test_the_query_holds_every_name_of_a_street_with_several_names():
    query = build_query("תל אביב-יפו", ["אלנבי"], TWO_NAMES)
    assert '"name"~"אלנבי|שדרות[- ־]אלנבי"' in query


def test_an_alias_written_as_a_plain_string_is_rejected():
    # A string would be read as a list of letters; every alias is a full list of OSM names.
    with pytest.raises(TypeError, match="רוטשילד"):
        build_query("תל אביב-יפו", ["רוטשילד"], {"רוטשילד": "שדרות רוטשילד"})
    with pytest.raises(TypeError, match="רוטשילד"):
        parse_overpass(RESPONSE, ["רוטשילד"], {"רוטשילד": "שדרות רוטשילד"})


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


ONE_PART = {}  # every city in one query, as in the files of these tests


def test_the_document_from_saved_files_goes_through_parse_overpass(tmp_path):
    doc, report = document_from_files(SAMPLE_LOCATIONS, {}, saved_dir(tmp_path), parts=ONE_PART)
    geometry = load_street_geometry(json.dumps(doc, ensure_ascii=False))
    assert set(geometry) == {("tel_aviv", "אלנבי")}  # the footway is ignored, דיזנגוף is not found
    assert [line["osm_way"] for line in doc["streets"]["tel_aviv"]["אלנבי"]] == [9]
    assert any("NOT FOUND דיזנגוף" in line and "כיכר דיזנגוף" in line for line in report)


def test_from_files_the_query_recorded_is_the_saved_query_as_run(tmp_path):
    # Not rebuilt by build_query: the aliases may have changed since the query was pasted.
    doc, _ = document_from_files(SAMPLE_LOCATIONS, {}, saved_dir(tmp_path), parts=ONE_PART)
    assert doc["queries"] == {"tel_aviv": [QUERY_AS_RUN]}


def test_from_files_the_source_says_overpass_turbo_by_hand(tmp_path):
    doc, _ = document_from_files(SAMPLE_LOCATIONS, {}, saved_dir(tmp_path), parts=ONE_PART)
    assert doc["source"] == SOURCE_FILES
    assert "overpass-turbo.eu" in SOURCE_FILES and "by hand" in SOURCE_FILES


def test_from_files_a_missing_query_file_names_its_path(tmp_path):
    saved_dir(tmp_path)
    (tmp_path / "query_tel_aviv.overpassql").unlink()
    with pytest.raises(FileNotFoundError, match="query_tel_aviv.overpassql"):
        document_from_files(SAMPLE_LOCATIONS, {}, tmp_path, parts=ONE_PART)


def test_from_files_an_alias_is_applied_and_recorded(tmp_path):
    aliases = {"tel_aviv": {"דיזנגוף": ["כיכר דיזנגוף"]}}
    doc, _ = document_from_files(SAMPLE_LOCATIONS, aliases, saved_dir(tmp_path), parts=ONE_PART)
    assert [line["osm_way"] for line in doc["streets"]["tel_aviv"]["דיזנגוף"]] == [7]
    assert doc["aliases"] == aliases


def test_from_network_the_query_recorded_is_the_one_sent_and_the_source_says_api():
    sent = []

    def fake_fetch(query: str) -> dict:
        sent.append(query)
        return read_response(SAMPLE)

    doc, _ = document_from_network(SAMPLE_LOCATIONS, {}, fake_fetch, parts=ONE_PART)
    expected = build_query(CITY_OSM_NAMES["tel_aviv"], ["אלנבי", "דיזנגוף"], {})
    assert sent == [expected]
    assert doc["queries"] == {"tel_aviv": [expected]}
    assert doc["source"] == SOURCE_NETWORK


def test_the_document_holds_the_date_of_the_data_and_the_attribution(tmp_path):
    doc, _ = document_from_files(SAMPLE_LOCATIONS, {}, saved_dir(tmp_path), parts=ONE_PART)
    assert doc["fetched_at"] == "2026-12-07"  # from osm3s.timestamp_osm_base
    assert doc["attribution"] == "© OpenStreetMap contributors"


def test_the_date_is_the_earliest_data_date_across_cities():
    late = read_response(SAMPLE)
    early = json.loads(json.dumps(late))
    early["osm3s"]["timestamp_osm_base"] = "2026-12-05T23:00:00Z"
    locations = {"tel_aviv": {"x": ["אלנבי"]}, "ramat_gan": {"y": ["אלנבי"]}}
    doc, _ = build_document(
        locations, {"tel_aviv": late, "ramat_gan": early}, {}, queries={"tel_aviv": ["q"], "ramat_gan": ["q"]}, source="s"
    )
    assert doc["fetched_at"] == "2026-12-05"


# --- --print-queries ---


def test_the_queries_to_paste_are_written_from_build_query(tmp_path):
    paths = write_query_files(SAMPLE_LOCATIONS, {}, tmp_path, parts=ONE_PART)
    assert paths == [tmp_path / "query_tel_aviv.overpassql"]
    expected = build_query(CITY_OSM_NAMES["tel_aviv"], ["אלנבי", "דיזנגוף"], {})
    assert paths[0].read_text(encoding="utf-8") == expected


def test_print_queries_refuses_to_overwrite_a_saved_query(tmp_path):
    # The saved query is the record of what was run: overwriting it would break that record.
    saved_dir(tmp_path)
    with pytest.raises(FileExistsError, match="query_tel_aviv.overpassql"):
        write_query_files(SAMPLE_LOCATIONS, {}, tmp_path, parts=ONE_PART)
    assert (tmp_path / "query_tel_aviv.overpassql").read_text(encoding="utf-8") == QUERY_AS_RUN


def test_print_queries_writes_nothing_when_any_query_file_exists(tmp_path):
    locations = {"tel_aviv": {"x": ["אלנבי"]}, "ramat_gan": {"y": ["ביאליק"]}}
    (tmp_path / "query_ramat_gan.overpassql").write_text(QUERY_AS_RUN, encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_query_files(locations, {}, tmp_path, parts=ONE_PART)
    assert not (tmp_path / "query_tel_aviv.overpassql").exists()


def test_print_queries_overwrites_only_when_asked(tmp_path):
    saved_dir(tmp_path)
    write_query_files(SAMPLE_LOCATIONS, {}, tmp_path, overwrite=True, parts=ONE_PART)
    expected = build_query(CITY_OSM_NAMES["tel_aviv"], ["אלנבי", "דיזנגוף"], {})
    assert (tmp_path / "query_tel_aviv.overpassql").read_text(encoding="utf-8") == expected


# --- a city split into several queries (Tel Aviv: one query hangs or fails) ---

FIVE = {"tel_aviv": {"a": ["אלנבי", "דיזנגוף", "בזל"], "b": ["יפת", "שבזי"]}}
TWO_PARTS = {"tel_aviv": 2}


def test_every_city_is_one_query():
    # Tel Aviv was split while its area name was wrong; with the right name one query returned
    # everything (2026-12-07). The split stays in the code, unused.
    assert QUERY_PARTS == {}


def test_a_split_city_gets_numbered_query_files_with_its_streets_in_halves(tmp_path):
    paths = write_query_files(FIVE, {}, tmp_path, parts=TWO_PARTS)
    assert paths == [tmp_path / "query_tel_aviv_1.overpassql", tmp_path / "query_tel_aviv_2.overpassql"]
    name = CITY_OSM_NAMES["tel_aviv"]
    assert paths[0].read_text(encoding="utf-8") == build_query(name, ["אלנבי", "דיזנגוף", "בזל"], {})
    assert paths[1].read_text(encoding="utf-8") == build_query(name, ["יפת", "שבזי"], {})
    assert not (tmp_path / "query_tel_aviv.overpassql").exists()


def test_a_split_city_has_numbered_response_files():
    assert response_files("tel_aviv", Path("osm_raw"), parts=TWO_PARTS) == [
        Path("osm_raw") / "overpass_tel_aviv_1.json",
        Path("osm_raw") / "overpass_tel_aviv_2.json",
    ]
    assert response_files("givatayim", Path("osm_raw"), parts=TWO_PARTS) == [Path("osm_raw") / "overpass_givatayim.json"]


def test_a_split_of_the_real_tel_aviv_streets_keeps_each_street_in_exactly_one_part():
    locations = json.loads(LOCATIONS.read_text(encoding="utf-8"))
    streets = [street for names in locations["tel_aviv"].values() for street in names]
    halves = street_parts(streets, 2)
    assert [street for half in halves for street in half] == streets  # none dropped, none repeated
    assert [len(half) for half in halves] == [18, 18]


def split_dir(tmp_path: Path, second: dict) -> Path:
    first = read_response(SAMPLE)  # ways 9 (אלנבי), 4 (footway), 7 (כיכר דיזנגוף)
    (tmp_path / "overpass_tel_aviv_1.json").write_text(json.dumps(first, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "overpass_tel_aviv_2.json").write_text(json.dumps(second, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "query_tel_aviv_1.overpassql").write_text("QUERY 1 AS RUN\n", encoding="utf-8")
    (tmp_path / "query_tel_aviv_2.overpassql").write_text("QUERY 2 AS RUN\n", encoding="utf-8")
    return tmp_path


def second_part(*elements, timestamp="2026-12-07T09:20:00Z") -> dict:
    return {"version": 0.6, "osm3s": {"timestamp_osm_base": timestamp}, "elements": list(elements)}


def test_from_files_the_parts_of_a_city_are_merged_into_one_report_without_duplicate_ways(tmp_path):
    sample = read_response(SAMPLE)
    duplicate_of_9 = sample["elements"][0]
    another_allenby = way(12, "אלנבי", "tertiary", [(32.072, 34.772), (32.073, 34.773)])
    raw = split_dir(tmp_path, second_part(duplicate_of_9, another_allenby))
    doc, report = document_from_files(SAMPLE_LOCATIONS, {}, raw, parts=TWO_PARTS)
    assert [line["osm_way"] for line in doc["streets"]["tel_aviv"]["אלנבי"]] == [9, 12]  # 9 once
    assert sum("tel_aviv:" in line for line in report) == 1  # one report for the city
    assert any("NOT FOUND דיזנגוף" in line and "כיכר דיזנגוף" in line for line in report)


def test_from_files_a_way_that_differs_between_parts_is_an_error(tmp_path):
    changed_9 = way(9, "אלנבי", "residential", [(32.07, 34.77), (32.0715, 34.7715)])
    raw = split_dir(tmp_path, second_part(changed_9))
    with pytest.raises(ValueError, match="9"):
        document_from_files(SAMPLE_LOCATIONS, {}, raw, parts=TWO_PARTS)


def test_from_files_every_query_of_a_split_city_is_recorded_in_order(tmp_path):
    raw = split_dir(tmp_path, second_part())
    doc, _ = document_from_files(SAMPLE_LOCATIONS, {}, raw, parts=TWO_PARTS)
    assert doc["queries"] == {"tel_aviv": ["QUERY 1 AS RUN\n", "QUERY 2 AS RUN\n"]}


def test_from_files_a_missing_part_names_its_file(tmp_path):
    raw = split_dir(tmp_path, second_part())
    (raw / "overpass_tel_aviv_2.json").unlink()
    with pytest.raises(FileNotFoundError, match="overpass_tel_aviv_2.json"):
        document_from_files(SAMPLE_LOCATIONS, {}, raw, parts=TWO_PARTS)


def test_from_files_the_date_is_the_earliest_across_the_parts(tmp_path):
    raw = split_dir(tmp_path, second_part(timestamp="2026-12-06T22:00:00Z"))
    doc, _ = document_from_files(SAMPLE_LOCATIONS, {}, raw, parts=TWO_PARTS)
    assert doc["fetched_at"] == "2026-12-06"


def test_from_network_a_split_city_sends_one_query_per_part_and_records_both():
    sent = []

    def fake_fetch(query: str) -> dict:
        sent.append(query)
        return read_response(SAMPLE)  # the same ways twice: merged without duplicates

    doc, _ = document_from_network(SAMPLE_LOCATIONS, {}, fake_fetch, parts=TWO_PARTS)
    name = CITY_OSM_NAMES["tel_aviv"]
    expected = [build_query(name, ["אלנבי"], {}), build_query(name, ["דיזנגוף"], {})]
    assert sent == expected
    assert doc["queries"] == {"tel_aviv": expected}
    assert [line["osm_way"] for line in doc["streets"]["tel_aviv"]["אלנבי"]] == [9]


# --- the approved aliases ---


def test_the_aliases_are_exactly_the_approved_ones():
    # Approved 2026-12-07 and 2026-12-08. Not aliases: "מבוא נגבה" and "סמטת נורדאו" (other streets),
    # "כיכר איינשטיין" (a square), "מאוריציו ויטלה" (another street).
    assert APPROVED_ALIASES == {
        "givatayim": {"דרך יצחק רבין": ["יצחק רבין"], "שינקין": ["שינקין", "שיינקין"]},
        "ramat_gan": {
            "נגבה": ["דרך נגבה"],
            "אהרון קציר": ["שדרות אהרון קציר"],
            "דרך הטייסים": ["הטייסים"],
            "דרך בן-גוריון": ["בן גוריון", "דוד בן גוריון"],
            "דרך שיבא": ["שיבא"],
            "ז'בוטינסקי": ["ז'בוטינסקי", "זאב ז'בוטינסקי"],
        },
        "tel_aviv": {
            "רוטשילד": ["שדרות רוטשילד"],
            "נורדאו": ["שדרות נורדאו"],
            "איינשטיין": ["אינשטיין"],
            "שדרות בן-גוריון": ["שדרות דוד בן גוריון"],
            "לה גוארדיה": ["לה גווארדיה"],
            "דרך השלום": ["השלום"],
            "ויטל": ["ויטל חיים"],
        },
    }


def test_vital_is_found_through_its_approved_alias_with_geometry():
    # Approved 2026-12-08: "ויטל חיים" touches the Florentin lines; "מאוריציו ויטלה" is about 5 km away.
    assert APPROVED_ALIASES["tel_aviv"]["ויטל"] == ["ויטל חיים"]
    response = {
        "elements": [
            way(1, "ויטל חיים", "residential", [(32.0559, 34.7677), (32.0561, 34.7679)]),
            way(2, "מאוריציו ויטלה", "residential", [(32.1017, 34.7909), (32.1018, 34.7911)]),
        ]
    }
    lines, unmatched = parse_overpass(response, ["ויטל"], APPROVED_ALIASES["tel_aviv"])
    assert [line["osm_way"] for line in lines["ויטל"]] == [1]
    assert unmatched == {}


def test_the_givatayim_query_catches_shinkin_with_a_double_yod_and_not_tabenkin():
    # Found by the diagnostic query 2026-12-08: in OSM the street is written "שיינקין" (3 ways).
    assert APPROVED_ALIASES["givatayim"]["שינקין"] == ["שינקין", "שיינקין"]
    # The part of the query that comes from Shinkin alone (טבנקין is our street too, with its own part).
    query = build_query(CITY_OSM_NAMES["givatayim"], ["שינקין"], APPROVED_ALIASES["givatayim"])
    names_regex = re.search(r'\["name"~"([^"]*)"\];', query).group(1)
    assert re.search(names_regex, "שיינקין") and re.search(names_regex, "שינקין")
    assert not re.search(names_regex, "טבנקין")
    lines, _ = parse_overpass(
        {"elements": [
            way(1, "שיינקין", "residential", [(32.07, 34.81), (32.071, 34.811)]),
            way(2, "טבנקין", "residential", [(32.072, 34.812), (32.073, 34.813)]),
        ]},
        ["שינקין"],
        APPROVED_ALIASES["givatayim"],
    )
    assert [line["osm_way"] for line in lines["שינקין"]] == [1]


def test_every_alias_is_a_list_of_names_for_a_street_of_its_city_in_locations():
    locations = json.loads(LOCATIONS.read_text(encoding="utf-8"))
    for city, aliases in APPROVED_ALIASES.items():
        streets = {street for names in locations[city].values() for street in names}
        for ours, osm_names in aliases.items():
            assert ours in streets
            assert isinstance(osm_names, list) and len(osm_names) == len(set(osm_names)) > 0
            assert set(osm_names) != {ours}  # an alias that changes nothing is not an alias


def test_no_osm_name_in_the_aliases_belongs_to_another_street_of_the_same_city():
    # Otherwise one OSM way would be drawn for two of our streets.
    locations = json.loads(LOCATIONS.read_text(encoding="utf-8"))
    for city, aliases in APPROVED_ALIASES.items():
        streets = [street for names in locations[city].values() for street in names]
        owner = {}  # normalized OSM name -> our street that accepts it
        for street in streets:
            for name in aliases.get(street, [street]):
                key = normalize_name(name)
                assert owner.setdefault(key, street) == street, f"{city}: {name!r} is used by {owner[key]!r} and {street!r}"
