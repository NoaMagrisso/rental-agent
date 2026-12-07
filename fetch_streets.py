"""One-off: fetch the center lines of our streets from OpenStreetMap into data/street_geometry.json.

This is the only file in the project that goes to the network, and only in main() with no flag.
That mode runs by hand, only after the author approves. The generator never goes to the network:
it reads the saved file.

Two more modes, without network, because the public Overpass server asks automated clients not
to use it and was at capacity (HTTP 502) on 2026-12-07:
  --print-queries  writes the exact queries (from build_query) to osm_raw/, to paste in overpass-turbo;
  --from-files     reads the responses saved from overpass-turbo ("raw data directly from Overpass API").
Both modes go through the same build_document and parse_overpass.

For each city, one query to the Overpass API (free, no key): named roads of the approved types
inside the city's administrative area, whose name contains one of our street names. Then each of
our streets is matched exactly, after normalize_name, to the OSM name (or to its alias, approved
by hand). A street with no match gets no line and is reported with the OSM names that contain it.

Data © OpenStreetMap contributors, under the Open Database License (ODbL) 1.0.
"""

import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

from streets import line_length_m, normalize_name

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "rental-agent-synthetic-data"  # generic on purpose: no personal details
OUTPUT = Path(__file__).parent / "data" / "street_geometry.json"
LOCATIONS = Path(__file__).parent / "data" / "locations.json"

# The cities' names as written in OSM. Not checked yet: an empty answer will show a wrong name.
CITY_OSM_NAMES = {"tel_aviv": "תל אביב-יפו", "ramat_gan": "רמת גן", "givatayim": "גבעתיים"}

# Approved road types. Not motorways, ramps, footways, service roads, steps, paths or cycleways.
HIGHWAY_TYPES = ("trunk", "primary", "secondary", "tertiary", "unclassified", "residential", "living_street", "pedestrian")

LICENSE = "Open Database License (ODbL) 1.0. Data © OpenStreetMap contributors, https://www.openstreetmap.org/copyright"
ATTRIBUTION = "© OpenStreetMap contributors"

SOURCE_NETWORK = "OpenStreetMap, via the Overpass API (overpass-api.de), fetched by fetch_streets.py"
SOURCE_FILES = (
    "OpenStreetMap, via the Overpass API, run by hand in overpass-turbo (https://overpass-turbo.eu), "
    "raw export saved and read by fetch_streets.py --from-files"
)

# Our street name -> its name in OSM, where they differ beyond normalize_name. Approved by the author
# on 2026-12-07 after the first report. "מבוא נגבה" is a different street and is not an alias.
APPROVED_ALIASES = {"ramat_gan": {"נגבה": "דרך נגבה", "אהרון קציר": "שדרות אהרון קציר"}}

# Raw responses saved by hand from overpass-turbo, and the queries that were run (--from-files). Not in git.
RAW_DIR = Path(__file__).parent / "osm_raw"


def build_query(osm_city_name: str, streets: list[str], aliases: dict[str, str]) -> str:
    """One Overpass query for one city: ways of the approved types whose name contains one of the streets."""
    names = "|".join(_name_pattern(aliases.get(street, street)) for street in streets)
    highways = "|".join(HIGHWAY_TYPES)
    return (
        "[out:json][timeout:90];\n"
        f'area["boundary"="administrative"]["name"="{osm_city_name}"]->.city;\n'
        f'way(area.city)["highway"~"^({highways})$"]["name"~"{names}"];\n'
        "out geom;\n"
    )


def _name_pattern(name: str) -> str:
    """A regex part that accepts the name with either quote form and with hyphen, maqaf or space.

    The pattern sits inside a double-quoted Overpass string, so '"' is escaped as '\\"'. Only
    Hebrew letters, spaces and these marks are allowed; anything else would need its own escaping.
    """
    pattern = []
    for char in normalize_name(name):
        if char == '"':
            pattern.append('[\\"״]')
        elif char == "'":
            pattern.append("['׳]")
        elif char == " ":
            pattern.append("[- ־]")
        elif re.fullmatch("[א-ת]", char):
            pattern.append(char)
        else:
            raise ValueError(f"street name {name!r}: character {char!r} is not supported in the query")
    return "".join(pattern)


def parse_overpass(response: dict, streets: list[str], aliases: dict[str, str]) -> tuple[dict, dict]:
    """(lines by our street name, unmatched street -> OSM names that contain it)."""
    targets = {street: normalize_name(aliases.get(street, street)) for street in streets}
    lines: dict[str, list[dict]] = {}
    seen_names: set[str] = set()
    for element in response.get("elements", []):
        tags = element.get("tags", {})
        name = tags.get("name") or tags.get("name:he")
        if element.get("type") != "way" or name is None or tags.get("highway") not in HIGHWAY_TYPES:
            continue
        seen_names.add(name)
        points = [[round(p["lat"], 6), round(p["lon"], 6)] for p in element["geometry"]]
        for street, target in targets.items():
            if normalize_name(name) == target:
                lines.setdefault(street, []).append({"osm_way": element["id"], "points": points})

    for street_lines in lines.values():
        street_lines.sort(key=lambda line: line["osm_way"])
    unmatched = {
        street: sorted(name for name in seen_names if normalize_name(street) in normalize_name(name))
        for street in streets
        if street not in lines
    }
    return lines, unmatched


def geometry_document(lines_by_city: dict, aliases: dict, queries: dict, fetched_at: str, source: str) -> dict:
    return {
        "source": source,
        "license": LICENSE,
        "attribution": ATTRIBUTION,
        "fetched_at": fetched_at,
        "highway_types": list(HIGHWAY_TYPES),
        "queries": queries,
        "aliases": aliases,
        "streets": lines_by_city,
    }


# --- the two ways to get a response: the network, or a file saved from overpass-turbo ---


def _streets_of(neighborhoods: dict) -> list[str]:
    return [street for names in neighborhoods.values() for street in names]


def _query_for(city: str, neighborhoods: dict, aliases: dict) -> str:
    return build_query(CITY_OSM_NAMES[city], _streets_of(neighborhoods), aliases.get(city, {}))


def response_file(city: str, raw_dir: Path = RAW_DIR) -> Path:
    return raw_dir / f"overpass_{city}.json"


def query_file(city: str, raw_dir: Path = RAW_DIR) -> Path:
    return raw_dir / f"query_{city}.overpassql"


def write_query_files(locations: dict, aliases: dict, raw_dir: Path = RAW_DIR, overwrite: bool = False) -> list[Path]:
    """The exact queries build_query makes, one file per city, to paste into overpass-turbo.

    A saved query is the record of what was run for its response, so an existing file is never
    overwritten unless asked. If any file exists, nothing is written.
    """
    paths = [query_file(city, raw_dir) for city in locations]
    existing = [path for path in paths if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(f"query files exist and are the record of what was run: {existing}; use --overwrite")
    raw_dir.mkdir(exist_ok=True)
    for path, (city, neighborhoods) in zip(paths, locations.items()):
        path.write_text(_query_for(city, neighborhoods, aliases), encoding="utf-8", newline="\n")
    return paths


def read_response(path: Path) -> dict:
    """A response saved with overpass-turbo's export "raw data directly from Overpass API"."""
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing; run --print-queries, paste the query in overpass-turbo, save the raw export there")
    response = json.loads(path.read_text(encoding="utf-8"))
    for key in ("elements", "osm3s"):
        if key not in response:
            raise ValueError(f"{path}: key {key!r} is missing; save the raw Overpass export, not GeoJSON")
    return response


def _fetch(query: str) -> dict:
    """Network: one POST to the Overpass API."""
    request = urllib.request.Request(
        OVERPASS_URL,
        data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
        headers={"User-Agent": USER_AGENT},
    )
    with urllib.request.urlopen(request, timeout=120) as reply:
        return json.loads(reply.read().decode("utf-8"))


def document_from_network(locations: dict, aliases: dict, fetch=None) -> tuple[dict, list[str]]:
    """Network mode: build each query, send it, record the query that was sent."""
    fetch = fetch or _fetch
    queries = {city: _query_for(city, hoods, aliases) for city, hoods in locations.items()}
    responses = {city: fetch(query) for city, query in queries.items()}
    return build_document(locations, responses, aliases, queries=queries, source=SOURCE_NETWORK)


def document_from_files(locations: dict, aliases: dict, raw_dir: Path = RAW_DIR) -> tuple[dict, list[str]]:
    """Files mode: the responses saved from overpass-turbo, and the query files as they were run."""
    responses = {city: read_response(response_file(city, raw_dir)) for city in locations}
    queries = {}
    for city in locations:
        path = query_file(city, raw_dir)
        if not path.exists():
            raise FileNotFoundError(f"{path} is missing: the query that was run must be recorded with its response")
        queries[city] = path.read_text(encoding="utf-8")
    return build_document(locations, responses, aliases, queries=queries, source=SOURCE_FILES)


def build_document(locations: dict, responses: dict, aliases: dict, queries: dict, source: str) -> tuple[dict, list[str]]:
    """The geometry document and a report, the same for both modes. Every response goes through parse_overpass.

    fetched_at is the date of the OSM data (osm3s.timestamp_osm_base), the earliest across cities.
    """
    lines_by_city, used_aliases, report = {}, {}, []
    for city, neighborhoods in locations.items():
        streets = _streets_of(neighborhoods)
        used_aliases[city] = aliases.get(city, {})
        lines, unmatched = parse_overpass(responses[city], streets, used_aliases[city])
        lines_by_city[city] = lines

        report.append(f"\n{city}: {len(lines)} of {len(streets)} streets matched")
        for street in streets:
            if street in lines:
                length = sum(line_length_m([tuple(p) for p in line["points"]]) for line in lines[street])
                report.append(f"  {street}: {len(lines[street])} ways, {length:,.0f} m")
        for street, candidates in unmatched.items():
            report.append(f"  NOT FOUND {street}; OSM names that contain it: {candidates or 'none'}")

    fetched_at = min(response["osm3s"]["timestamp_osm_base"][:10] for response in responses.values())
    return geometry_document(lines_by_city, used_aliases, queries, fetched_at, source), report


def main(argv: list[str]) -> None:
    """No flag: the network (run only after approval). --print-queries [--overwrite]: write the
    queries to paste. --from-files: read the responses saved from overpass-turbo. No network in the last two."""
    sys.stdout.reconfigure(encoding="utf-8")
    locations = json.loads(LOCATIONS.read_text(encoding="utf-8"))

    if argv in (["--print-queries"], ["--print-queries", "--overwrite"]):
        for path in write_query_files(locations, APPROVED_ALIASES, overwrite="--overwrite" in argv):
            print(f"\n=== {path} ===\n{path.read_text(encoding='utf-8')}")
        print("Paste each query in https://overpass-turbo.eu, Run, then Export > raw data directly from Overpass API,")
        print(f"and save it as {response_file('<city>')}.")
        return
    if argv == ["--from-files"]:
        doc, report = document_from_files(locations, APPROVED_ALIASES)
    elif argv == []:
        doc, report = document_from_network(locations, APPROVED_ALIASES)
    else:
        raise SystemExit("usage: python fetch_streets.py [--print-queries [--overwrite] | --from-files]")

    print("\n".join(report))
    OUTPUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"\nwritten: {OUTPUT}")


if __name__ == "__main__":
    main(sys.argv[1:])
