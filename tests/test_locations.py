"""Unit tests for the locations check. No model calls, no network.

The sample file holds made-up names only: "רחוב 1" appears in two cities, so the
tests can show that a street is matched to its own neighborhood, not just by name.
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from locations import check_location, load_locations
from schemas import Location

SAMPLE = Path(__file__).parent / "locations_sample.json"


@pytest.fixture
def known():
    return load_locations(SAMPLE)


def location(city: str, neighborhood: str, street: str) -> Location:
    return Location(city=city, neighborhood=neighborhood, street=street, lat=32.0, lon=34.8)


def test_the_sample_file_is_read_as_city_neighborhood_streets(known):
    assert known["tel_aviv"]["שכונה א"] == ["רחוב 1", "רחוב 2"]


def test_a_known_location_passes(known):
    check_location(location("tel_aviv", "שכונה ב", "רחוב 3"), known)


def test_a_neighborhood_from_another_city_is_rejected(known):
    with pytest.raises(ValueError, match="neighborhood"):
        check_location(location("ramat_gan", "שכונה א", "רחוב 1"), known)


def test_an_unknown_neighborhood_is_rejected(known):
    with pytest.raises(ValueError, match="neighborhood"):
        check_location(location("tel_aviv", "שכונה ז", "רחוב 1"), known)


def test_a_street_from_another_neighborhood_is_rejected(known):
    # "רחוב 3" exists in Tel Aviv, but in "שכונה ב", not in "שכונה א".
    with pytest.raises(ValueError, match="street"):
        check_location(location("tel_aviv", "שכונה א", "רחוב 3"), known)


def test_a_city_missing_from_the_file_is_rejected(known):
    # Givatayim is a valid city, but the sample file has no neighborhoods for it.
    with pytest.raises(ValueError, match="neighborhood"):
        check_location(location("givatayim", "שכונה א", "רחוב 1"), known)


def test_a_file_with_a_city_outside_the_area_is_rejected(tmp_path):
    bad_file = tmp_path / "locations.json"
    bad_file.write_text(json.dumps({"jerusalem": {"שכונה א": ["רחוב 1"]}}), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_locations(bad_file)
