"""Street geometry from OpenStreetMap, and a point along a street.

Plain code, no network. data/street_geometry.json is written once by fetch_streets.py (step
1.2e) and read here. The data is © OpenStreetMap contributors, under the ODbL.

A point is drawn uniformly by length along all the lines of a street: a distance between 0 and
the street's total length, then the segment it falls in, then a straight interpolation. It lies
on the street's center line, not on a building. A street with no geometry raises: no point is
ever made up.
"""

import json
import math
import random
import re
from typing import get_args

from schemas import City

EARTH_RADIUS_M = 6_371_000
REQUIRED_KEYS = ("source", "license", "attribution", "fetched_at", "highway_types", "queries", "aliases", "streets")

ATTRIBUTION = "© OpenStreetMap contributors"

# A rough box around Tel Aviv-Yafo, Givatayim and Ramat Gan. Our decision (2026-12-08), no source:
# the points of the real file with a margin. It catches gross errors (swapped lat and lon, a street
# of the same name elsewhere), not a point in the wrong city.
AREA_BOUNDS = {"lat": (32.00, 32.17), "lon": (34.72, 34.87)}

Point = tuple[float, float]  # (lat, lon)
StreetGeometry = dict[tuple[str, str], list[list[Point]]]  # (city, street) -> lines


def normalize_name(name: str) -> str:
    """For matching names only: Hebrew geresh and gershayim as ASCII, hyphen and maqaf as space, single spaces."""
    name = name.replace("״", '"').replace("׳", "'")
    name = re.sub("[-־]", " ", name)
    return " ".join(name.split())


def load_street_geometry(text: str) -> StreetGeometry:
    """Every line of every street, checked. Anything wrong raises an error that names the street."""
    doc = json.loads(text)
    for key in REQUIRED_KEYS:
        if key not in doc:
            raise ValueError(f"street geometry: key {key!r} is missing")

    cities = get_args(City)
    geometry: StreetGeometry = {}
    for city, streets in doc["streets"].items():
        if city not in cities:
            raise ValueError(f"street geometry: city {city!r} is not one of {cities}")
        for street, lines in streets.items():
            if not lines:
                raise ValueError(f"street geometry: {city} / {street!r} has no lines")
            geometry[(city, street)] = [_read_line(line["points"], city, street) for line in lines]
    return geometry


def check_street_geometry(text: str, locations: dict) -> StreetGeometry:
    """The geometry file, read and checked against locations (city -> neighborhood -> streets).

    Exactly the streets of locations, each under its own city; every point inside AREA_BOUNDS;
    the OSM attribution as required by the ODbL. Anything wrong raises an error that names it.
    """
    attribution = json.loads(text).get("attribution")
    if attribution != ATTRIBUTION:
        raise ValueError(f"street geometry: attribution must be {ATTRIBUTION!r}, got {attribution!r}")

    geometry = load_street_geometry(text)
    expected = {(city, street) for city, hoods in locations.items() for names in hoods.values() for street in names}
    missing, extra = sorted(expected - set(geometry)), sorted(set(geometry) - expected)
    if missing:
        raise ValueError(f"street geometry: no lines for {missing}")
    if extra:
        raise ValueError(f"street geometry: streets not in locations: {extra}")

    (lat_min, lat_max), (lon_min, lon_max) = AREA_BOUNDS["lat"], AREA_BOUNDS["lon"]
    for (city, street), street_lines in geometry.items():
        for lat, lon in (point for line in street_lines for point in line):
            if not (lat_min <= lat <= lat_max and lon_min <= lon <= lon_max):
                raise ValueError(f"street geometry: {city} / {street!r}: ({lat}, {lon}) is outside {AREA_BOUNDS}")
    return geometry


def _read_line(raw, city: str, street: str) -> list[Point]:
    points = []
    for point in raw:
        valid = (
            isinstance(point, list)
            and len(point) == 2
            and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in point)
            and -90 <= point[0] <= 90
            and -180 <= point[1] <= 180
        )
        if not valid:
            raise ValueError(f"street geometry: {city} / {street!r}: {point!r} is not a valid [lat, lon]")
        points.append((float(point[0]), float(point[1])))
    if len(points) < 2:
        raise ValueError(f"street geometry: {city} / {street!r}: a line needs at least two points")
    if line_length_m(points) == 0:
        raise ValueError(f"street geometry: {city} / {street!r}: a line has zero length")
    return points


def line_length_m(points: list[Point]) -> float:
    return sum(_segment_m(a, b) for a, b in zip(points, points[1:]))


def _segment_m(a: Point, b: Point) -> float:
    """Length in meters, in a flat local projection. Good enough at street scale (well under 1% error)."""
    lat0 = math.radians((a[0] + b[0]) / 2)
    dx = math.radians(b[1] - a[1]) * math.cos(lat0) * EARTH_RADIUS_M
    dy = math.radians(b[0] - a[0]) * EARTH_RADIUS_M
    return math.hypot(dx, dy)


def point_on_street(geometry: StreetGeometry, city: str, street: str, rng: random.Random) -> Point:
    """A point drawn uniformly by length along the street. One draw from rng."""
    lines = geometry.get((city, street))
    if lines is None:
        raise ValueError(f"no geometry for {city} / {street!r}; no point is made up")

    segments = [(a, b, _segment_m(a, b)) for line in lines for a, b in zip(line, line[1:])]
    target = rng.random() * sum(length for _, _, length in segments)
    for a, b, length in segments:
        if target < length:
            t = target / length
            return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
        target -= length
    a, b, _ = segments[-1]  # floating-point leftover at the very end of the street
    return b
