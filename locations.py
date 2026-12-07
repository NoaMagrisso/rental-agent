"""Known places, and the check that a listing's location is one of them.

Plain code, no model calls. The file is a nested map: city -> neighborhood -> streets.
Every street belongs to one neighborhood of its city, and load_locations rejects a file
that breaks this. That is a definition for the synthetic data, not a claim about real streets.
The same street name in two cities is allowed: those are different streets.
"""

import json
from pathlib import Path

from pydantic import TypeAdapter

from schemas import City, Location

KnownLocations = dict[City, dict[str, list[str]]]

_KNOWN_LOCATIONS = TypeAdapter(KnownLocations)


def load_locations(path: Path) -> KnownLocations:
    """Read the locations file. A city outside the V1 area, or a street under two neighborhoods of one city, is rejected."""
    with open(path, encoding="utf-8") as f:
        known = _KNOWN_LOCATIONS.validate_python(json.load(f))

    for city, neighborhoods in known.items():
        seen: dict[str, str] = {}  # street -> the neighborhood it was first found under
        for neighborhood, streets in neighborhoods.items():
            for street in streets:
                if street in seen:
                    raise ValueError(
                        f"street {street!r} in {city!r} is listed under both {seen[street]!r} and {neighborhood!r}"
                    )
                seen[street] = neighborhood
    return known


def check_location(location: Location, known: KnownLocations) -> None:
    """Raise ValueError unless the neighborhood belongs to the city and the street to the neighborhood."""
    neighborhoods = known.get(location.city, {})
    if location.neighborhood not in neighborhoods:
        raise ValueError(f"neighborhood {location.neighborhood!r} is not listed under city {location.city!r}")
    if location.street not in neighborhoods[location.neighborhood]:
        raise ValueError(f"street {location.street!r} is not listed under neighborhood {location.neighborhood!r}")
