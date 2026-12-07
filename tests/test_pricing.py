"""Unit tests for reading data/price_source.md. No model calls, no network.

Most tests use a short markdown text written inline, each broken in its own way.
One test reads the real file, so a cell there that cannot be parsed fails pytest.
"""

from pathlib import Path

import pytest

from pricing import RentRange, parse_coefficients, parse_rent_cell, parse_rent_table

PRICE_SOURCE = Path(__file__).parent.parent / "data" / "price_source.md"

HEADER = "| שכונה | רחובות נבחרים | ממוצע למ\"ר (טווח) | 1–1.5 חדרים | 2–2.5 חדרים | 3–3.5 חדרים | 4–4.5 חדרים | 5+ חדרים |"
SEPARATOR = "|---|---|---|---|---|---|---|---|"
ROW_A = "| שכונה א | רחוב 1 | 100 (90–110) | 4,000–5,000 (4,500) | — | 7,000–9,000 (8,000) | 9,000–11,000 (10,000) | היצע נדיר |"


def rent_section(*lines: str, city: str = "tel_aviv") -> str:
    return "\n".join(["## 1. Rent", "", f"### {city}", "", *lines, "", "---", "", "## 2. Next"])


# --- one cell ---


def test_a_range_with_an_average_is_read():
    assert parse_rent_cell("5,200–7,200 (6,100)") == RentRange(low=5200, high=7200, mean=6100)


def test_a_plus_after_the_top_of_the_range_is_read_as_the_top():
    assert parse_rent_cell("18,000–26,000+ (21,000)") == RentRange(low=18000, high=26000, mean=21000)


def test_a_dash_is_a_valid_cell_that_is_not_produced():
    assert parse_rent_cell("—") is None


def test_rare_supply_is_a_valid_cell_that_is_not_produced():
    assert parse_rent_cell("היצע נדיר") is None


def test_a_cell_that_is_not_a_range_is_rejected():
    with pytest.raises(ValueError, match="בערך 5,000"):
        parse_rent_cell("בערך 5,000")


def test_a_range_without_an_average_is_rejected():
    with pytest.raises(ValueError):
        parse_rent_cell("5,200–7,200")


def test_an_average_outside_the_range_is_rejected():
    with pytest.raises(ValueError, match="average"):
        parse_rent_cell("5,200–7,200 (8,000)")


def test_a_range_with_the_low_above_the_high_is_rejected():
    with pytest.raises(ValueError, match="low"):
        parse_rent_cell("7,200–5,200 (6,000)")


# --- the rent table ---


def test_the_table_is_read_as_city_neighborhood_room_group():
    table = parse_rent_table(rent_section(HEADER, SEPARATOR, ROW_A))
    assert table["tel_aviv"]["שכונה א"] == {
        1: RentRange(low=4000, high=5000, mean=4500),
        2: None,
        3: RentRange(low=7000, high=9000, mean=8000),
        4: RentRange(low=9000, high=11000, mean=10000),
        5: None,
    }


def test_a_bad_cell_is_reported_with_its_neighborhood():
    row = ROW_A.replace("7,000–9,000 (8,000)", "בערך 8,000")
    with pytest.raises(ValueError, match="שכונה א"):
        parse_rent_table(rent_section(HEADER, SEPARATOR, row))


def test_a_row_with_a_missing_cell_is_rejected():
    row = "| שכונה א | רחוב 1 | 100 (90–110) | 4,000–5,000 (4,500) | — |"
    with pytest.raises(ValueError, match="שכונה א"):
        parse_rent_table(rent_section(HEADER, SEPARATOR, row))


def test_an_unexpected_header_is_rejected():
    # The room groups are read by column position, so a changed header must not pass silently.
    header = HEADER.replace("5+ חדרים", "5–5.5 חדרים")
    with pytest.raises(ValueError, match="header"):
        parse_rent_table(rent_section(header, SEPARATOR, ROW_A))


def test_a_city_outside_the_area_is_rejected():
    with pytest.raises(ValueError, match="jerusalem"):
        parse_rent_table(rent_section(HEADER, SEPARATOR, ROW_A, city="jerusalem"))


def test_a_neighborhood_listed_twice_in_one_city_is_rejected():
    with pytest.raises(ValueError, match="שכונה א"):
        parse_rent_table(rent_section(HEADER, SEPARATOR, ROW_A, ROW_A))


def test_a_text_without_the_rent_section_is_rejected():
    with pytest.raises(ValueError, match="section 1"):
        parse_rent_table("## 2. Something else\n")


# --- the coefficients ---

COEFFICIENTS = "\n".join(
    [
        "## 4. Rules",
        "",
        "| Item | Value | Where it comes from |",
        "|---|---|---|",
        "| mamad | +16% | Middle of the source range |",
        "| no elevator, floor 3-4 | -14% | Middle of the source range |",
        "",
        "Further rules:",
    ]
)


def test_the_coefficients_are_read_as_fractions():
    assert parse_coefficients(COEFFICIENTS) == {"mamad": 0.16, "no elevator, floor 3-4": -0.14}


def test_a_coefficient_that_is_not_a_percent_is_rejected():
    with pytest.raises(ValueError, match="mamad"):
        parse_coefficients(COEFFICIENTS.replace("+16%", "about 16"))


def test_a_text_without_the_rules_section_is_rejected():
    with pytest.raises(ValueError, match="section 4"):
        parse_coefficients("## 1. Rent\n")


# --- the real file ---


def test_every_cell_of_the_real_price_source_is_parsed():
    text = PRICE_SOURCE.read_text(encoding="utf-8")
    table = parse_rent_table(text)
    # Nachalat Yitzhak is two rows (old and towers), so Tel Aviv has 13 rows for 12 neighborhoods.
    assert {city: len(rows) for city, rows in table.items()} == {"tel_aviv": 13, "givatayim": 6, "ramat_gan": 9}
    assert table["tel_aviv"]["נחלת יצחק (מגדלים)"][1] is None  # a dash
    assert table["tel_aviv"]["כרם התימנים"][5] is None  # rare supply
    assert table["tel_aviv"]["לב תל אביב"][5] == RentRange(low=18000, high=26000, mean=21000)


def test_the_real_coefficients_are_parsed():
    coefficients = parse_coefficients(PRICE_SOURCE.read_text(encoding="utf-8"))
    assert coefficients == {
        "mamad": 0.16,
        "mamak (floor-level protected space)": 0.08,
        "shared building shelter": 0.04,
        "no elevator, floor 3-4": -0.14,
    }
