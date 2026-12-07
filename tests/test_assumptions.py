"""Unit tests for reading data/generator_assumptions.md. No model calls, no network.

Most tests pass a short inline text together with a small list of parameters, rules and
distributions, so each test needs only the rows it is about. Some tests read the real file.
"""

from datetime import date
from fractions import Fraction
from pathlib import Path

import pytest

from assumptions import DISTRIBUTIONS, PARAMETERS, RULES_IN_CODE, item, load_assumptions

ASSUMPTIONS = Path(__file__).parent.parent / "data" / "generator_assumptions.md"


def text(*rows: str, header: str = "| Item | Value |", separator: str = "|---|---|") -> str:
    return "\n".join(["## 1. Sample", "", header, separator, *rows, ""])


def load(sample: str, parameters=None, rules=frozenset(), distributions=None):
    return load_assumptions(sample, parameters=parameters or {}, rules=rules, distributions=distributions or {})


# --- one cell ---


def test_a_share_is_read_as_an_exact_fraction():
    values = load(text("| mamad | 35% |"), parameters={item("mamad"): "share"})
    assert values[item("mamad")] == Fraction(35, 100)


@pytest.mark.parametrize("raw", ["35", "about 35%", "135%"])
def test_a_share_that_cannot_be_read_is_rejected_with_its_row(raw):
    with pytest.raises(ValueError, match="mamad"):
        load(text(f"| mamad | {raw} |"), parameters={item("mamad"): "share"})


def test_a_range_is_read():
    values = load(text("| total_floors | 2–8 |"), parameters={item("total_floors"): "range"})
    assert values[item("total_floors")] == (2, 8)


@pytest.mark.parametrize("raw", ["8–2", "two to eight", "2-8"])
def test_a_range_that_cannot_be_read_is_rejected_with_its_row(raw):
    # "2-8" uses a hyphen: the file uses an en dash for ranges.
    with pytest.raises(ValueError, match="total_floors"):
        load(text(f"| total_floors | {raw} |"), parameters={item("total_floors"): "range"})


def test_a_whole_number_is_read():
    values = load(text("| rounding | 10 |"), parameters={item("rounding"): "int"})
    assert values[item("rounding")] == 10


@pytest.mark.parametrize("raw", ["0", "10.5", "about 10"])
def test_a_whole_number_that_cannot_be_read_is_rejected_with_its_row(raw):
    with pytest.raises(ValueError, match="rounding"):
        load(text(f"| rounding | {raw} |"), parameters={item("rounding"): "int"})


def test_a_date_is_read():
    values = load(text("| reference date | 2026-12-07 |"), parameters={item("reference date"): "date"})
    assert values[item("reference date")] == date(2026, 12, 7)


# --- every row accounted for ---


def test_a_parameter_missing_from_the_file_is_rejected():
    with pytest.raises(ValueError, match="storage"):
        load(text("| mamad | 35% |"), parameters={item("mamad"): "share", item("storage"): "share"})


def test_a_row_that_is_neither_a_parameter_nor_a_rule_is_rejected():
    with pytest.raises(ValueError, match="balcony color"):
        load(text("| mamad | 35% |", "| balcony color | blue |"), parameters={item("mamad"): "share"})


def test_a_rule_in_code_is_accepted_and_not_parsed():
    values = load(
        text("| mamad | 35% |", "| floor | 0 to total_floors, uniform |"),
        parameters={item("mamad"): "share"},
        rules={item("floor")},
    )
    assert item("floor") not in values


def test_a_row_listed_twice_is_rejected():
    with pytest.raises(ValueError, match="mamad"):
        load(text("| mamad | 35% |", "| mamad | 40% |"), parameters={item("mamad"): "share"})


def test_a_table_with_two_value_columns_is_keyed_by_column():
    sample = text(
        "| apartment | 85% | 90% |",
        header="| property_type | share, small | share, large |",
        separator="|---|---|---|",
    )
    keys = {("property_type", "apartment", "share, small"): "share", ("property_type", "apartment", "share, large"): "share"}
    values = load(sample, parameters=keys)
    assert values[("property_type", "apartment", "share, large")] == Fraction(90, 100)


# --- distributions ---


def test_a_distribution_that_does_not_add_up_to_100_is_rejected():
    keys = {item("private"): "share", item("broker_office"): "share"}
    with pytest.raises(ValueError, match="advertiser"):
        load(
            text("| private | 70% |", "| broker_office | 20% |"),
            parameters=keys,
            distributions={"advertiser": list(keys)},
        )


# --- the real file ---


def test_the_real_file_loads_with_every_row_accounted_for():
    values = load_assumptions(ASSUMPTIONS.read_text(encoding="utf-8"))
    assert set(values) == set(PARAMETERS)


def test_parameters_and_rules_do_not_overlap():
    assert not set(PARAMETERS) & set(RULES_IN_CODE)


def test_every_real_distribution_adds_up_to_exactly_100_percent():
    values = load_assumptions(ASSUMPTIONS.read_text(encoding="utf-8"))
    for name, keys in DISTRIBUTIONS.items():
        assert sum(values[key] for key in keys) == 1, name


def test_some_real_values():
    values = load_assumptions(ASSUMPTIONS.read_text(encoding="utf-8"))
    assert values[item("mamad")] == Fraction(35, 100)
    assert values[item("total_floors")] == (2, 8)
    assert values[("rooms", "3", "built_area_sqm")] == (65, 82)
    assert values[("property_type", "studio_or_loft", "share, 2 rooms and up")] == 0
    assert values[item("reference date")] == date(2026, 12, 7)
    assert values[item("cost amounts rounding, ILS (arnona, vaad, parking)")] == 10
    assert values[item("vaad: part of the neighborhood's range used, no towers in V1")] == Fraction(1, 2)
    assert values[item("vaad: noise around the position, ± part of the used range")] == Fraction(1, 10)
