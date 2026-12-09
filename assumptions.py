"""Reads data/generator_assumptions.md: our own assumptions for the listing skeleton.

Plain code, no model calls. Every cell is keyed by (table, row, column): the table is the
header of its first column, the row is the value in the first column, and the column is the
header of the value column. "Item | Value" tables all share the table name "Item".

Every row in the file must be accounted for, at load time:
- PARAMETERS: rows the code reads, each with its kind (share, range or date);
- RULES_IN_CODE: rows that state a rule in words, which the generator implements in code.
A row in neither list, a parameter missing from the file, or a value that cannot be read
raises an error that names the row. So the file and the code cannot drift apart silently.
"""

import re
from datetime import date
from fractions import Fraction
from typing import Literal, Union

import md_tables

Key = tuple[str, str, str]  # (table, row, column)
Kind = Literal["share", "range", "int", "date"]
Value = Union[Fraction, tuple[int, int], int, date]


def item(row: str) -> Key:
    """The key of a row in an "Item | Value" table."""
    return ("Item", row, "Value")


def _distribution(table: str, column: str, rows: list[str]) -> list[Key]:
    return [(table, row, column) for row in rows]


PROPERTY_TYPES = ["apartment", "garden_apartment", "roof_or_penthouse", "studio_or_loft"]
CONDITIONS = ["new_from_builder", "new_lived_in", "renovated", "maintained", "needs_renovation"]
AREA_ROOMS = ["1", "1.5", "2", "2.5", "3", "3.5", "4", "4.5", "5", "5.5", "6"]
SMALL, LARGE = "share, 1–1.5 rooms", "share, 2 rooms and up"

# Groups of shares that must add up to exactly 100%.
DISTRIBUTIONS: dict[str, list[Key]] = {
    "rooms in groups 1–4": [item("rooms, groups 1–4: whole (1, 2, 3, 4)"), item("rooms, groups 1–4: half (1.5, 2.5, 3.5, 4.5)")],
    "property type, 1–1.5 rooms": _distribution("property_type", SMALL, PROPERTY_TYPES),
    "property type, 2 rooms and up": _distribution("property_type", LARGE, PROPERTY_TYPES),
    "condition": _distribution("condition", "share", CONDITIONS),
    "balconies": _distribution("balconies", "share", ["0", "1", "2"]),
    "parking_spots": _distribution("parking_spots", "share", ["0", "1", "2"]),
    "parking cost": [item("parking, when there is a spot: included"), item("parking, when there is a spot: extra")],
    "advertiser": [item("advertiser private"), item("advertiser broker_office")],
    "broker fee, broker_office": [
        item("broker fee, broker_office: one month of rent (months_of_rent 1), VAT not included"),
        item("broker fee, broker_office: no fee to the renter"),
    ],
    "furnished": [item("furnished: unfurnished"), item("furnished: partly"), item("furnished: fully")],
}

_SINGLE_SHARES = [
    "elevator, total_floors 5 and up",
    "elevator, total_floors 3 to 4",
    "mamad",
    "mamak, only when there is no mamad",
    "building_shelter, independent of the other two",
    "air_conditioning",
    "sun_boiler",
    "bars",
    "storage",
    "kosher_kitchen",
    "accessible, only when there is an elevator",
    "master_suite, only from 3 rooms",
    "status active",
    "entry_flexible yes",
    "pets_allowed yes",
    "roommates_allowed yes",
    "long_term yes",
    "vaad: part of the neighborhood's range used, no towers in V1",
    "vaad: noise around the position, ± part of the used range",
]

_RANGES = [
    "garden added to area_sqm, garden_apartment",
    "roof added to area_sqm, roof_or_penthouse",
    "total_floors",
    "balcony_sqm per balcony",
    "parking amount when extra, ILS per month (source: price_source, section 3)",
    "created_at, days before the reference date",
    "entry_date, days after the reference date",
]

PARAMETERS: dict[Key, Kind] = {
    **{key: "share" for keys in DISTRIBUTIONS.values() for key in keys},
    **{item(row): "share" for row in _SINGLE_SHARES},
    **{item(row): "range" for row in _RANGES},
    **{("rooms", rooms, "built_area_sqm"): "range" for rooms in AREA_ROOMS},
    item("cost amounts rounding, ILS (arnona, vaad, parking)"): "int",
    item("reference date"): "date",
}

# Rows that state a rule in words. The generator implements each of them in code (step 1.2c-3).
RULES_IN_CODE: frozenset[Key] = frozenset(
    item(row)
    for row in [
        "neighborhood",
        "street",
        "room group",
        "rooms, group 5+",
        "area_sqm, apartment and studio_or_loft",
        "floor",
        "floor, garden_apartment",
        "floor, roof_or_penthouse",
        "elevator, total_floors 2",
        "toilets and showers, up to 2.5 rooms",
        "toilets, from 3 rooms",
        "showers, from 3 rooms",
        "toilets and showers, with master_suite",
        "arnona",
        "vaad",
        "broker fee, private",
    ]
)

_SHARE = re.compile(r"^(\d+(?:\.\d+)?)%$")
_RANGE = re.compile(r"^(\d+)–(\d+)$")  # en dash, as everywhere in the data files


def load_assumptions(
    text: str,
    parameters: dict[Key, Kind] = PARAMETERS,
    rules: frozenset[Key] = RULES_IN_CODE,
    distributions: dict[str, list[Key]] = DISTRIBUTIONS,
) -> dict[Key, Value]:
    """Every parameter in the file, parsed. Rules in code are checked to exist but not parsed."""
    raw = read_cells(text)

    for key in raw:
        if key not in parameters and key not in rules:
            raise ValueError(f"row {_name(key)} is neither a parameter nor a rule in code")
    for key in parameters:
        if key not in raw:
            raise ValueError(f"parameter {_name(key)} is missing from the file")

    values = {key: _parse(kind, raw[key], key) for key, kind in parameters.items()}

    for name, keys in distributions.items():
        total = sum(values[key] for key in keys)
        if total != 1:
            raise ValueError(f"distribution {name!r} adds up to {float(total):.0%}, not 100%")
    return values


def read_cells(text: str) -> dict[Key, str]:
    """Every value cell of every table in the file, unparsed. A key that appears twice is an error."""
    cells: dict[Key, str] = {}
    header: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            header = []  # a non-table line ends the table
            continue
        row = md_tables.cells(line)
        if md_tables.is_separator(row):
            continue
        if not header:
            header = row
            continue
        for column, value in zip(header[1:], row[1:]):
            key = (header[0], row[0], column)
            if key in cells:
                raise ValueError(f"row {_name(key)} appears twice")
            cells[key] = value
    return cells


def _parse(kind: Kind, raw: str, key: Key) -> Value:
    if kind == "share":
        match = _SHARE.match(raw)
        if match is None or Fraction(match.group(1)) > 100:
            raise ValueError(f"row {_name(key)}: cannot read {raw!r} as a share between 0% and 100%")
        return Fraction(match.group(1)) / 100
    if kind == "range":
        match = _RANGE.match(raw)
        if match is None or int(match.group(1)) > int(match.group(2)):
            raise ValueError(f"row {_name(key)}: cannot read {raw!r} as a range low–high")
        return (int(match.group(1)), int(match.group(2)))
    if kind == "int":
        if not raw.isdigit() or int(raw) < 1:
            raise ValueError(f"row {_name(key)}: cannot read {raw!r} as a positive whole number")
        return int(raw)
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"row {_name(key)}: cannot read {raw!r} as a date") from None


def _name(key: Key) -> str:
    table, row, column = key
    return repr(row) if table == "Item" else repr(f"{table}: {row} ({column})")
