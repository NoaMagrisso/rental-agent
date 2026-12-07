"""Known places, and the check that a listing's location is one of them.

Plain code, no model calls. The file is a nested map: city -> neighborhood -> streets.
In data/locations.json every street belongs to one neighborhood of its city. That is a
definition for the synthetic data, not a claim about real streets, and this module does not enforce it.
"""

import json
from pathlib import Path

from pydantic import TypeAdapter

from schemas import City, Location

KnownLocations = dict[City, dict[str, list[str]]]

_KNOWN_LOCATIONS = TypeAdapter(KnownLocations)


def load_locations(path: Path) -> KnownLocations:
    """Read the locations file. A city outside the V1 area is rejected."""
    with open(path, encoding="utf-8") as f:
        return _KNOWN_LOCATIONS.validate_python(json.load(f))


def check_location(location: Location, known: KnownLocations) -> None:
    """Raise ValueError unless the neighborhood belongs to the city and the street to the neighborhood."""
    neighborhoods = known.get(location.city, {})
    if location.neighborhood not in neighborhoods:
        raise ValueError(f"neighborhood {location.neighborhood!r} is not listed under city {location.city!r}")
    if location.street not in neighborhoods[location.neighborhood]:
        raise ValueError(f"street {location.street!r} is not listed under neighborhood {location.neighborhood!r}")
