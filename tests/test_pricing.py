"""Unit tests for pricing.py: reading data/price_source.md, and the price function. No model calls, no network.

Most parsing tests use a short markdown text written inline, each broken in its own way.
Some tests read the real file, so a cell there that cannot be parsed fails pytest.

Most price tests use FixedRng, which returns a chosen draw, so every rule can be checked exactly.
Only the tests of the draw itself use a seeded random.Random.
"""

import random
from fractions import Fraction
from pathlib import Path

import pytest

from pricing import (
    BUILDING_SHELTER,
    MAMAD,
    MAMAK,
    NO_ELEVATOR_FLOOR_3_4,
    IntRange,
    RentRange,
    parse_coefficients,
    parse_monthly_costs,
    parse_price_rows_by_street,
    parse_rent_cell,
    parse_rent_table,
    parse_rounding,
    price_listing,
    price_row_for,
    round_half_up,
)
from locations import load_locations

LOCATIONS = Path(__file__).parent.parent / "data" / "locations.json"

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


def test_every_coefficient_name_the_price_function_uses_is_in_the_real_file():
    # A coefficient renamed in the file must fail here, not go missing from prices silently.
    coefficients = parse_coefficients(PRICE_SOURCE.read_text(encoding="utf-8"))
    for name in (MAMAD, MAMAK, BUILDING_SHELTER, NO_ELEVATOR_FLOOR_3_4):
        assert name in coefficients


# --- rounding ---


def test_the_real_rounding_is_50():
    assert parse_rounding(PRICE_SOURCE.read_text(encoding="utf-8")) == 50


def test_a_missing_rounding_row_is_rejected():
    with pytest.raises(ValueError, match="rounding"):
        parse_rounding(COEFFICIENTS)


def test_a_rounding_that_is_not_a_whole_number_is_rejected():
    text = COEFFICIENTS + "\n\n| Item | Value | Where it comes from |\n|---|---|---|\n| price rounding, ILS | about 50 | x |\n"
    with pytest.raises(ValueError, match="rounding"):
        parse_rounding(text)


@pytest.mark.parametrize(
    "amount, expected",
    [(7324, 7300), (7376, 7400), (7350, 7350), (7325, 7350), (7374, 7350), (7375, 7400)],
)
def test_round_half_up_to_50(amount, expected):
    assert round_half_up(Fraction(amount), 50) == expected


def test_a_fraction_just_below_halfway_rounds_down():
    assert round_half_up(Fraction(732499, 100), 50) == 7300


# --- the price function ---

RENT = RentRange(low=6000, high=8000, mean=7000)
COEFS = {MAMAD: 0.16, MAMAK: 0.08, BUILDING_SHELTER: 0.04, NO_ELEVATOR_FLOOR_3_4: -0.14}


class FixedRng:
    """Stands in for random.Random: returns a chosen draw and records what it was asked for."""

    def __init__(self, draw: float):
        self.draw = draw
        self.calls: list[tuple[float, float]] = []

    def gauss(self, mu: float, sigma: float) -> float:
        self.calls.append((mu, sigma))
        return self.draw


def price(draw=7000.0, rent=RENT, mamad=False, mamak=False, building_shelter=False, elevator=True, floor=1, rng=None):
    return price_listing(
        rent,
        mamad=mamad,
        mamak=mamak,
        building_shelter=building_shelter,
        elevator=elevator,
        floor=floor,
        coefficients=COEFS,
        rounding=50,
        rng=rng or FixedRng(draw),
    )


# draw and clip


def test_the_same_seed_gives_the_same_price():
    first = price(rng=random.Random(42))
    second = price(rng=random.Random(42))
    assert first == second


def test_the_draw_uses_the_cell_average_and_a_quarter_of_the_range_as_sigma():
    rng = FixedRng(7000.0)
    price(rng=rng)
    assert rng.calls == [(7000, 500)]  # (8000 - 6000) / 4


def test_a_draw_above_the_range_is_clipped_to_the_top():
    assert price(draw=9500.0).base == 8000


def test_a_draw_below_the_range_is_clipped_to_the_bottom():
    assert price(draw=4100.0).base == 6000


def test_the_base_is_in_whole_shekels():
    assert price(draw=7123.9).base == 7123


# Set before running: clipping moves the mean of the draws, and 1000 draws have sampling error.
# sigma is 500 here; the sampling error alone is about 16. 100 leaves room for both.
MEAN_TOLERANCE = 100


def test_many_draws_stay_in_the_range_and_center_on_the_average():
    rng = random.Random(7)
    bases = [price(rng=rng).base for _ in range(1000)]
    assert all(RENT.low <= base <= RENT.high for base in bases)
    assert abs(sum(bases) / len(bases) - RENT.mean) <= MEAN_TOLERANCE


def test_a_cell_that_is_not_produced_is_rejected():
    with pytest.raises(ValueError, match="not produced"):
        price(rent=None)


# coefficients


def test_no_protection_and_an_elevator_means_no_coefficient():
    result = price()
    assert result.coefficients == {}
    assert result.final == 7000


@pytest.mark.parametrize(
    "facts, name, final",
    [
        ({"mamad": True}, MAMAD, 8100),  # 7000 * 1.16 = 8120
        ({"mamak": True}, MAMAK, 7550),  # 7000 * 1.08 = 7560
        ({"building_shelter": True}, BUILDING_SHELTER, 7300),  # 7000 * 1.04 = 7280
    ],
)
def test_one_protection_level(facts, name, final):
    result = price(**facts)
    assert result.coefficients == {name: COEFS[name]}
    assert result.final == final


@pytest.mark.parametrize(
    "facts, name",
    [
        ({"mamad": True, "building_shelter": True}, MAMAD),
        ({"mamak": True, "building_shelter": True}, MAMAK),
        ({"mamad": True, "mamak": True, "building_shelter": True}, MAMAD),
    ],
)
def test_only_the_highest_protection_counts(facts, name):
    assert price(**facts).coefficients == {name: COEFS[name]}


@pytest.mark.parametrize("floor", [3, 4])
def test_no_elevator_on_floor_3_or_4_lowers_the_price(floor):
    result = price(elevator=False, floor=floor)
    assert result.coefficients == {NO_ELEVATOR_FLOOR_3_4: -0.14}
    assert result.final == 6000  # 7000 * 0.86 = 6020


@pytest.mark.parametrize("floor", [-1, 0, 1, 2])
def test_no_elevator_below_floor_3_has_no_coefficient(floor):
    assert price(elevator=False, floor=floor).coefficients == {}


def test_an_elevator_on_floor_3_has_no_coefficient():
    assert price(elevator=True, floor=3).coefficients == {}


@pytest.mark.parametrize("floor", [5, 8])
def test_no_elevator_on_floor_5_or_higher_is_rejected(floor):
    with pytest.raises(ValueError, match="elevator"):
        price(elevator=False, floor=floor)


def test_two_coefficients_are_multiplied():
    result = price(mamad=True, elevator=False, floor=3)
    assert result.coefficients == {MAMAD: 0.16, NO_ELEVATOR_FLOOR_3_4: -0.14}
    assert result.final == 7000  # 7000 * 1.16 * 0.86 = 6983.2; added it would be 7140


def test_coefficients_are_applied_after_clipping():
    result = price(draw=9500.0, mamad=True)
    assert result.base == 8000
    assert result.final == 9300  # 8000 * 1.16 = 9280: above the range, on purpose


# rounding and the breakdown


def test_the_final_price_is_always_a_multiple_of_50():
    rng = random.Random(11)
    for i in range(1000):
        result = price(rng=rng, mamad=i % 2 == 0, building_shelter=i % 3 == 0, elevator=i % 5 != 0, floor=i % 5)
        assert result.final % 50 == 0


def test_the_final_price_can_be_recomputed_from_the_breakdown():
    rng = random.Random(3)
    for i in range(200):
        result = price(rng=rng, mamak=i % 2 == 0, elevator=i % 3 != 0, floor=3)
        factor = Fraction(1)
        for value in result.coefficients.values():
            factor *= 1 + Fraction(str(value))
        assert round_half_up(result.base * factor, 50) == result.final


# --- section 2: arnona and vaad ---

COSTS_HEADER = "| עיר | שכונה | ארנונה חודשית מוערכת | ועד בית / ניהול חודשי |"


def costs_section(*rows: str) -> str:
    return "\n".join(["## 2. Arnona and vaad", "", COSTS_HEADER, "|---|---|---|---|", *rows, "", "## 3. Next"])


def test_arnona_and_vaad_ranges_are_read():
    costs = parse_monthly_costs(costs_section("| tel_aviv | שכונה א | 650 – 950 | 800 – 1,800+ |"))
    assert costs["tel_aviv"]["שכונה א"] == {"arnona": IntRange(650, 950), "vaad": IntRange(800, 1800)}


def test_a_cost_cell_that_cannot_be_read_is_rejected_with_its_neighborhood():
    with pytest.raises(ValueError, match="שכונה א"):
        parse_monthly_costs(costs_section("| tel_aviv | שכונה א | about 700 | 800 – 1,800 |"))


def test_a_cost_row_for_a_city_outside_the_area_is_rejected():
    with pytest.raises(ValueError, match="jerusalem"):
        parse_monthly_costs(costs_section("| jerusalem | שכונה א | 650 – 950 | 800 – 1,800 |"))


def test_the_real_section_2_has_27_rows():
    costs = parse_monthly_costs(PRICE_SOURCE.read_text(encoding="utf-8"))
    assert {city: len(rows) for city, rows in costs.items()} == {"tel_aviv": 12, "givatayim": 6, "ramat_gan": 9}
    assert costs["ramat_gan"]["מתחם הבורסה"]["vaad"] == IntRange(800, 1800)  # written "800 – 1,800+"


# --- price row by street ---

ROWS_HEADER = "| City | Street | Price row |"


def rows_section(*rows: str) -> str:
    return "\n".join(["## 4. Rules", "", ROWS_HEADER, "|---|---|---|", *rows, ""])


def test_the_real_price_rows_by_street():
    rows = parse_price_rows_by_street(PRICE_SOURCE.read_text(encoding="utf-8"))
    assert rows == {
        ("tel_aviv", "עליית הנוער"): "נחלת יצחק (ותיק)",
        ("tel_aviv", "תוצרת הארץ"): "נחלת יצחק (מגדלים)",
    }


def test_a_street_mapped_twice_in_one_city_is_rejected():
    with pytest.raises(ValueError, match="רחוב 1"):
        parse_price_rows_by_street(rows_section("| tel_aviv | רחוב 1 | שורה א |", "| tel_aviv | רחוב 1 | שורה ב |"))


def test_a_mapping_for_a_city_outside_the_area_is_rejected():
    with pytest.raises(ValueError, match="jerusalem"):
        parse_price_rows_by_street(rows_section("| jerusalem | רחוב 1 | שורה א |"))


RENT_TABLE = {
    "tel_aviv": {"שכונה א": {}, "שורה ותיקה": {}, "שורה חדשה": {}},
    "ramat_gan": {"שכונה ג": {}},
}
ROWS_BY_STREET = {
    ("tel_aviv", "רחוב ישן"): "שורה ותיקה",
    ("tel_aviv", "רחוב חדש"): "שורה חדשה",
    ("tel_aviv", "הרצל"): "שורה חדשה",
}


def test_a_regular_street_is_priced_by_its_neighborhood():
    assert price_row_for("tel_aviv", "שכונה א", "רחוב 1", RENT_TABLE, ROWS_BY_STREET) == "שכונה א"


def test_a_mapped_street_is_priced_by_its_row():
    assert price_row_for("tel_aviv", "שכונה ב", "רחוב ישן", RENT_TABLE, ROWS_BY_STREET) == "שורה ותיקה"


def test_a_mapping_applies_even_in_a_neighborhood_that_has_its_own_row():
    assert price_row_for("tel_aviv", "שכונה א", "רחוב חדש", RENT_TABLE, ROWS_BY_STREET) == "שורה חדשה"


def test_the_same_street_name_in_two_cities_is_mapped_by_city():
    # "הרצל" is mapped in Tel Aviv only. In Ramat Gan it follows its own neighborhood.
    assert price_row_for("tel_aviv", "שכונה א", "הרצל", RENT_TABLE, ROWS_BY_STREET) == "שורה חדשה"
    assert price_row_for("ramat_gan", "שכונה ג", "הרצל", RENT_TABLE, ROWS_BY_STREET) == "שכונה ג"


def test_an_unmapped_street_in_a_neighborhood_without_a_row_is_rejected():
    with pytest.raises(ValueError, match="רחוב 9"):
        price_row_for("tel_aviv", "שכונה ב", "רחוב 9", RENT_TABLE, ROWS_BY_STREET)


def test_a_mapping_to_a_row_that_does_not_exist_is_rejected():
    rows = {("tel_aviv", "רחוב 1"): "שורה שאינה"}
    with pytest.raises(ValueError, match="שורה שאינה"):
        price_row_for("tel_aviv", "שכונה א", "רחוב 1", RENT_TABLE, rows)


# --- the real files agree with each other ---


def test_every_street_in_the_locations_file_has_a_price_row():
    text = PRICE_SOURCE.read_text(encoding="utf-8")
    rent_table, rows_by_street = parse_rent_table(text), parse_price_rows_by_street(text)
    for city, neighborhoods in load_locations(LOCATIONS).items():
        for neighborhood, streets in neighborhoods.items():
            for street in streets:
                row = price_row_for(city, neighborhood, street, rent_table, rows_by_street)
                assert row in rent_table[city]


def test_every_neighborhood_in_the_locations_file_has_arnona_and_vaad():
    costs = parse_monthly_costs(PRICE_SOURCE.read_text(encoding="utf-8"))
    for city, neighborhoods in load_locations(LOCATIONS).items():
        for neighborhood in neighborhoods:
            assert neighborhood in costs[city], (city, neighborhood)


def test_the_breakdown_records_every_stage():
    result = price(draw=7123.9, mamad=True)
    assert result.drawn == 7123.9
    assert result.base == 7123
    assert result.coefficients == {MAMAD: 0.16}
    assert result.final == 8250  # 7123 * 1.16 = 8262.68
    assert result.outlier_type is None
