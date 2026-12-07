"""One-off: fetch the center lines of our streets from OpenStreetMap into data/street_geometry.json.

This is the only file in the project that goes to the network, and only in main(). It runs by
hand, once, after the author approves. The generator never goes to the network: it reads the
saved file.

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
from datetime import date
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


def geometry_document(lines_by_city: dict, aliases: dict, queries: dict, fetched_at: str) -> dict:
    return {
        "source": "OpenStreetMap, via the Overpass API",
        "license": LICENSE,
        "fetched_at": fetched_at,
        "highway_types": list(HIGHWAY_TYPES),
        "queries": queries,
        "aliases": aliases,
        "streets": lines_by_city,
    }


def main() -> None:
    """Network. Run by hand, only after approval."""
    sys.stdout.reconfigure(encoding="utf-8")
    locations = json.loads(LOCATIONS.read_text(encoding="utf-8"))
    old_aliases = json.loads(OUTPUT.read_text(encoding="utf-8"))["aliases"] if OUTPUT.exists() else {}

    lines_by_city, queries, aliases = {}, {}, {}
    for city, neighborhoods in locations.items():
        streets = [street for names in neighborhoods.values() for street in names]
        aliases[city] = old_aliases.get(city, {})
        query = build_query(CITY_OSM_NAMES[city], streets, aliases[city])
        queries[city] = query
        request = urllib.request.Request(
            OVERPASS_URL,
            data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
            headers={"User-Agent": USER_AGENT},
        )
        with urllib.request.urlopen(request, timeout=120) as reply:
            response = json.loads(reply.read().decode("utf-8"))
        lines, unmatched = parse_overpass(response, streets, aliases[city])
        lines_by_city[city] = lines

        print(f"\n{city}: {len(lines)} of {len(streets)} streets matched")
        for street in streets:
            if street in lines:
                length = sum(line_length_m([tuple(p) for p in line["points"]]) for line in lines[street])
                print(f"  {street}: {len(lines[street])} ways, {length:,.0f} m")
        for street, candidates in unmatched.items():
            print(f"  NOT FOUND {street}; OSM names that contain it: {candidates or 'none'}")

    doc = geometry_document(lines_by_city, aliases, queries, fetched_at=date.today().isoformat())
    OUTPUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"\nwritten: {OUTPUT}")


if __name__ == "__main__":
    main()
