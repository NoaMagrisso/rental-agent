"""Unit tests for the shared data structures. No model calls, no files, no network."""

from datetime import date

import pytest
from pydantic import ValidationError

from schemas import (
    ApartmentDetails,
    CostItem,
    Costs,
    Entry,
    Features,
    FieldCosts,
    Listing,
    Location,
    Publication,
    Terms,
    TextCosts,
    YesNoUnknown,
)


def cost_names(model) -> set[str]:
    """Names of the fields of a model that hold a CostItem."""
    return {name for name, field in model.model_fields.items() if field.annotation is CostItem}


def make_field_costs(**overrides) -> FieldCosts:
    """Rent 8,000 and every cost unknown. Each test changes only what it is about."""
    values = {"rent_monthly": 8000}
    values.update({name: CostItem(status="unknown") for name in cost_names(FieldCosts)})
    values.update(overrides)
    return FieldCosts(**values)


def test_parking_is_a_cost_in_the_listing_fields():
    costs = make_field_costs(parking=CostItem(status="extra", amount=300))
    assert costs.parking.status == "extra"
    assert costs.parking.amount == 300


def test_a_listing_without_rent_is_rejected():
    # Every synthetic listing has a price.
    with pytest.raises(ValidationError):
        make_field_costs(rent_monthly=None)


def test_a_cost_that_is_left_out_is_rejected():
    # An empty field is written as status "unknown". It is never filled in silently.
    values = make_field_costs().model_dump()
    del values["vaad"]
    with pytest.raises(ValidationError):
        FieldCosts(**values)


def test_every_cost_extracted_from_the_text_also_has_a_field():
    # The two sources are kept apart and compared cost by cost, so the names must line up.
    assert cost_names(Costs) <= cost_names(FieldCosts)


# --- features ---


def make_features(**overrides) -> Features:
    """Every feature unknown. Each test changes only what it is about."""
    values = {name: "unknown" for name in Features.model_fields}
    values.update(overrides)
    return Features(**values)


@pytest.mark.parametrize("value", ["yes", "no", "unknown"])
def test_a_feature_has_three_possible_values(value):
    assert make_features(elevator=value).elevator == value


@pytest.mark.parametrize("bad_value", [True, False, None, "maybe"])
def test_a_feature_accepts_nothing_else(bad_value):
    # No booleans and no None: "not written" must not be readable as "no".
    with pytest.raises(ValidationError):
        make_features(elevator=bad_value)


def test_a_feature_that_is_left_out_is_rejected():
    values = make_features().model_dump()
    del values["mamad"]
    with pytest.raises(ValidationError):
        Features(**values)


@pytest.mark.parametrize("value", ["yes", "no", "unknown"])
def test_mamak_has_three_possible_values(value):
    assert make_features(mamak=value).mamak == value


@pytest.mark.parametrize("bad_value", [True, False, None])
def test_mamak_is_not_a_bool(bad_value):
    with pytest.raises(ValidationError):
        make_features(mamak=bad_value)


def test_mamak_that_is_left_out_is_rejected():
    values = make_features().model_dump()
    del values["mamak"]
    with pytest.raises(ValidationError):
        Features(**values)


def test_every_feature_is_three_valued():
    # Guards against a feature added later as a plain bool.
    for name, field in Features.model_fields.items():
        assert field.annotation is YesNoUnknown, name


# --- apartment details ---


def make_details(**overrides) -> ApartmentDetails:
    """A plain 3-room apartment. Each test changes only what it is about."""
    values = {
        "property_type": "apartment",
        "condition": "maintained",
        "rooms": 3,
        "area_sqm": 75,
        "built_area_sqm": 75,
        "floor": 2,
        "total_floors": 4,
        "balcony_sqm": None,
        "toilets": None,
        "showers": None,
        "balconies": None,
        "parking_spots": None,
    }
    values.update(overrides)
    return ApartmentDetails(**values)


@pytest.mark.parametrize("rooms", [1, 2.5, 3, 4.5])
def test_rooms_in_half_steps_are_accepted(rooms):
    assert make_details(rooms=rooms).rooms == rooms


@pytest.mark.parametrize("bad_rooms", [2.3, 0.5, 0, 11])
def test_rooms_outside_half_steps_or_range_are_rejected(bad_rooms):
    with pytest.raises(ValidationError):
        make_details(rooms=bad_rooms)


def test_an_unlisted_property_type_is_rejected():
    # Private houses and sublets are outside V1.
    with pytest.raises(ValidationError):
        make_details(property_type="private_house")


def test_condition_can_be_unknown():
    assert make_details(condition="unknown").condition == "unknown"


@pytest.mark.parametrize("field", ["area_sqm", "built_area_sqm"])
def test_area_in_half_square_meters_is_rejected(field):
    # Areas are whole square meters; only rooms come in half steps.
    with pytest.raises(ValidationError):
        make_details(**{field: 72.5})


@pytest.mark.parametrize("field", ["area_sqm", "built_area_sqm"])
def test_area_given_as_a_whole_float_is_stored_as_an_int(field):
    # Pydantic's default (lax) mode turns 72.0 into 72. Kept on purpose: the value is the same whole number.
    value = getattr(make_details(**{field: 72.0}), field)
    assert value == 72
    assert type(value) is int


def test_no_balcony_and_balcony_not_stated_are_different():
    # 0 = the listing says there is no balcony; None = the listing does not say.
    no_balcony = make_details(balcony_sqm=0).balcony_sqm
    not_stated = make_details(balcony_sqm=None).balcony_sqm
    assert no_balcony == 0
    assert not_stated is None
    assert no_balcony != not_stated


def test_negative_balcony_area_is_rejected():
    with pytest.raises(ValidationError):
        make_details(balcony_sqm=-1)


def test_balcony_area_that_is_left_out_is_rejected():
    # "Not stated" is written as None on purpose; a field that is forgotten is not filled in silently.
    values = make_details().model_dump()
    del values["balcony_sqm"]
    with pytest.raises(ValidationError):
        ApartmentDetails(**values)


# --- publication ---


def make_publication(**overrides) -> Publication:
    """An active listing posted by a private owner. Each test changes only what it is about."""
    values = {"created_at": "2026-12-01", "status": "active", "advertiser_type": "private"}
    values.update(overrides)
    return Publication(**values)


def test_publication_date_is_read_as_a_date():
    assert make_publication(created_at="2026-12-01").created_at == date(2026, 12, 1)


def test_an_impossible_publication_date_is_rejected():
    with pytest.raises(ValidationError):
        make_publication(created_at="2026-13-01")


@pytest.mark.parametrize("status", ["active", "archived"])
def test_listing_status_values_are_accepted(status):
    assert make_publication(status=status).status == status


@pytest.mark.parametrize("advertiser_type", ["private", "broker_office"])
def test_advertiser_type_values_are_accepted(advertiser_type):
    assert make_publication(advertiser_type=advertiser_type).advertiser_type == advertiser_type


@pytest.mark.parametrize("field, bad_value", [("status", "deleted"), ("advertiser_type", "unknown")])
def test_values_outside_the_lists_are_rejected(field, bad_value):
    # advertiser_type has no "unknown": the generator always knows who posted the listing.
    with pytest.raises(ValidationError):
        make_publication(**{field: bad_value})


@pytest.mark.parametrize("field", ["created_at", "status", "advertiser_type"])
def test_publication_field_that_is_left_out_is_rejected(field):
    values = make_publication().model_dump()
    del values[field]
    with pytest.raises(ValidationError):
        Publication(**values)


# --- location ---


def make_location(**overrides) -> Location:
    """A point in Ramat Gan. Each test changes only what it is about."""
    values = {"city": "ramat_gan", "neighborhood": "מרכז העיר", "street": "ביאליק", "lat": 32.08, "lon": 34.81}
    values.update(overrides)
    return Location(**values)


@pytest.mark.parametrize("city", ["tel_aviv", "ramat_gan", "givatayim"])
def test_the_three_cities_are_accepted(city):
    assert make_location(city=city).city == city


def test_a_city_outside_the_area_is_rejected():
    with pytest.raises(ValidationError):
        make_location(city="jerusalem")


def test_neighborhood_is_free_text():
    # Free text until the neighborhood list is ready.
    assert make_location(neighborhood="כל שם").neighborhood == "כל שם"


@pytest.mark.parametrize("field", ["neighborhood", "street"])
def test_an_empty_name_is_rejected(field):
    # An empty string would be "not stated" in disguise.
    with pytest.raises(ValidationError):
        make_location(**{field: ""})


@pytest.mark.parametrize("field, value", [("lat", -90), ("lat", 90), ("lon", -180), ("lon", 180)])
def test_coordinates_at_the_edge_of_the_globe_are_accepted(field, value):
    # Only the universal ranges are checked; there is no geographic box around the area.
    assert getattr(make_location(**{field: value}), field) == value


@pytest.mark.parametrize("field, value", [("lat", -90.1), ("lat", 90.1), ("lon", -180.1), ("lon", 180.1)])
def test_coordinates_outside_the_globe_are_rejected(field, value):
    with pytest.raises(ValidationError):
        make_location(**{field: value})


@pytest.mark.parametrize("field", ["city", "neighborhood", "street", "lat", "lon"])
def test_location_field_that_is_left_out_is_rejected(field):
    values = make_location().model_dump()
    del values[field]
    with pytest.raises(ValidationError):
        Location(**values)


# --- entry ---


def make_entry(**overrides) -> Entry:
    """Entry date not stated, flexibility not stated. Each test changes only what it is about."""
    values = {"entry_date": None, "entry_flexible": "unknown"}
    values.update(overrides)
    return Entry(**values)


def test_entry_date_is_read_as_a_date():
    assert make_entry(entry_date="2027-01-15").entry_date == date(2027, 1, 15)


def test_entry_date_can_be_not_stated():
    # None = the listing does not give a date. It is written on purpose, not filled in by default.
    assert make_entry(entry_date=None).entry_date is None


@pytest.mark.parametrize("value", ["yes", "no", "unknown"])
def test_entry_flexibility_has_three_values(value):
    assert make_entry(entry_flexible=value).entry_flexible == value


@pytest.mark.parametrize("bad_value", [True, False, None])
def test_entry_flexibility_is_not_a_bool(bad_value):
    # "Not stated" must not be readable as "not flexible", or a listing could be filtered out by mistake.
    with pytest.raises(ValidationError):
        make_entry(entry_flexible=bad_value)


@pytest.mark.parametrize("field", ["entry_date", "entry_flexible"])
def test_entry_field_that_is_left_out_is_rejected(field):
    values = make_entry().model_dump()
    del values[field]
    with pytest.raises(ValidationError):
        Entry(**values)


# --- terms ---


THREE_VALUED_TERMS = ["pets_allowed", "roommates_allowed", "long_term"]


def make_terms(**overrides) -> Terms:
    """Nothing stated. Each test changes only what it is about."""
    values = {name: "unknown" for name in THREE_VALUED_TERMS}
    values["furnished"] = "unknown"
    values.update(overrides)
    return Terms(**values)


@pytest.mark.parametrize("field", THREE_VALUED_TERMS)
def test_terms_are_three_valued(field):
    assert Terms.model_fields[field].annotation is YesNoUnknown


@pytest.mark.parametrize("field", THREE_VALUED_TERMS)
def test_terms_are_not_bools(field):
    # "Not stated" must not be readable as "not allowed".
    with pytest.raises(ValidationError):
        make_terms(**{field: False})


@pytest.mark.parametrize("value", ["unfurnished", "partly", "fully", "unknown"])
def test_furnished_values_are_accepted(value):
    assert make_terms(furnished=value).furnished == value


@pytest.mark.parametrize("bad_value", ["yes", True, None])
def test_furnished_is_not_yes_or_no(bad_value):
    # "Partly furnished" is its own state, so a yes/no answer is rejected.
    with pytest.raises(ValidationError):
        make_terms(furnished=bad_value)


@pytest.mark.parametrize("field", THREE_VALUED_TERMS + ["furnished"])
def test_terms_field_that_is_left_out_is_rejected(field):
    values = make_terms().model_dump()
    del values[field]
    with pytest.raises(ValidationError):
        Terms(**values)


# --- apartment details: counts ---


COUNT_FIELDS = ["toilets", "showers", "balconies", "parking_spots"]


@pytest.mark.parametrize("field", COUNT_FIELDS)
def test_zero_and_not_stated_are_different_counts(field):
    # 0 = the listing says there are none (e.g. no parking); None = the listing does not say.
    zero = getattr(make_details(**{field: 0}), field)
    not_stated = getattr(make_details(**{field: None}), field)
    assert zero == 0
    assert not_stated is None
    assert zero != not_stated


@pytest.mark.parametrize("field", COUNT_FIELDS)
def test_negative_count_is_rejected(field):
    with pytest.raises(ValidationError):
        make_details(**{field: -1})


@pytest.mark.parametrize("field", COUNT_FIELDS)
def test_count_that_is_left_out_is_rejected(field):
    values = make_details().model_dump()
    del values[field]
    with pytest.raises(ValidationError):
        ApartmentDetails(**values)


@pytest.mark.parametrize("floor", [-1, 0])
def test_basement_and_ground_floors_are_accepted(floor):
    assert make_details(floor=floor).floor == floor


# --- listing ---


def make_listing(**overrides) -> Listing:
    """A listing built from the plain parts above. Each test changes only what it is about."""
    values = {
        "listing_id": "S0001",
        "owner_description": "דירה מוארת ושקטה",
        "publication": make_publication(),
        "location": make_location(),
        "details": make_details(),
        "features": make_features(),
        "entry": make_entry(),
        "terms": make_terms(),
        "field_costs": make_field_costs(),
    }
    values.update(overrides)
    return Listing(**values)


def test_a_listing_is_built_from_its_parts():
    listing = make_listing()
    assert listing.listing_id == "S0001"
    assert listing.field_costs.rent_monthly == 8000


@pytest.mark.parametrize("field", ["listing_id", "owner_description"])
def test_an_empty_id_or_description_is_rejected(field):
    with pytest.raises(ValidationError):
        make_listing(**{field: ""})


@pytest.mark.parametrize("field", list(Listing.model_fields))
def test_listing_field_that_is_left_out_is_rejected(field):
    values = make_listing().model_dump()
    del values[field]
    with pytest.raises(ValidationError):
        Listing(**values)


def test_a_listing_holds_only_what_the_owner_gave():
    # Costs extracted from the text are derived at ingestion (step 4) and kept outside the listing.
    assert all(field.annotation is not Costs for field in Listing.model_fields.values())


def test_a_listing_survives_a_round_trip_through_json():
    # The generator saves listings as JSON, so loading them back must give the same listing.
    listing = make_listing(entry=make_entry(entry_date="2027-01-15"))
    assert Listing.model_validate_json(listing.model_dump_json()) == listing


def test_text_costs_holds_the_four_costs_and_no_rent():
    # Step 3a reads the costs from the text only. The rent is never in the text (check_text forbids it).
    assert cost_names(TextCosts) == {"vaad", "arnona", "parking", "broker_fee"}
    assert set(TextCosts.model_fields) == {"vaad", "arnona", "parking", "broker_fee", "evidence"}


def test_text_costs_has_the_same_costs_as_the_fields():
    assert cost_names(TextCosts) == cost_names(FieldCosts)
