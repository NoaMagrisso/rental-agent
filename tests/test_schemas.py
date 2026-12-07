"""Unit tests for the shared data structures. No model calls, no files, no network."""

import pytest
from pydantic import ValidationError

from schemas import CostItem, Costs, FieldCosts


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
