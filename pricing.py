"""Reads the price source for the generator: the rent table and the pricing coefficients.

Plain code, no model calls. data/price_source.md is the only source for prices, so the
generator reads it directly instead of a copy of its numbers. A cell that cannot be read
raises an error that names it; nothing is skipped silently.

Only the two structures the generator needs are read: the rent tables in section 1 and
the first table in section 4. This is not a general markdown parser.
"""

import math
import random
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import NamedTuple, Optional

from pydantic import TypeAdapter, ValidationError

from schemas import City


class RentRange(NamedTuple):
    """Monthly rent for one neighborhood and room group, in ILS: the range and its average."""

    low: int
    high: int
    mean: int


# Room group -> range, where group 5 stands for "5 rooms and up". None = not produced.
RentRow = dict[int, Optional[RentRange]]
RentTable = dict[City, dict[str, RentRow]]

RENT_HEADER = [
    "שכונה",
    "רחובות נבחרים",
    'ממוצע למ"ר (טווח)',
    "1–1.5 חדרים",
    "2–2.5 חדרים",
    "3–3.5 חדרים",
    "4–4.5 חדרים",
    "5+ חדרים",
]
ROOM_GROUP_COLUMNS = {1: 3, 2: 4, 3: 5, 4: 6, 5: 7}  # room group -> column index in RENT_HEADER

# Valid cells that mean "the generator does not produce this combination". Not errors.
NOT_PRODUCED = {"—", "היצע נדיר"}

_NUMBER = r"(\d{1,3}(?:,\d{3})*)"
# "5,200–7,200 (6,100)". The range uses an en dash. A "+" after the top ("26,000+") is read as the top.
_RENT_CELL = re.compile(rf"^{_NUMBER}–{_NUMBER}\+? \({_NUMBER}\)$")
_PERCENT = re.compile(r"^([+-])(\d+(?:\.\d+)?)%$")

_CITY = TypeAdapter(City)


def parse_rent_cell(cell: str) -> Optional[RentRange]:
    """One cell of the rent table. None for a combination that is not produced."""
    cell = cell.strip()
    if cell in NOT_PRODUCED:
        return None
    match = _RENT_CELL.match(cell)
    if match is None:
        raise ValueError(f"cannot read rent cell {cell!r}")
    low, high, mean = (int(group.replace(",", "")) for group in match.groups())
    if low > high:
        raise ValueError(f"rent cell {cell!r}: low is above high")
    if not low <= mean <= high:
        raise ValueError(f"rent cell {cell!r}: average is outside the range")
    return RentRange(low=low, high=high, mean=mean)


def parse_rent_table(text: str) -> RentTable:
    """Section 1 of the price source: city -> neighborhood row -> room group -> range or None."""
    table: RentTable = {}
    city: Optional[City] = None
    header_seen = False

    for line in _section(text, 1):
        if line.startswith("### "):
            name = line[4:].strip()
            try:
                city = _CITY.validate_python(name)
            except ValidationError:
                raise ValueError(f"city {name!r} in section 1 is not in the V1 area") from None
            table[city] = {}
            header_seen = False
            continue
        if not line.startswith("|"):
            continue
        if city is None:
            raise ValueError("a table in section 1 has no city heading above it")

        cells = _cells(line)
        if _is_separator(cells):
            continue
        if not header_seen:
            if cells != RENT_HEADER:
                raise ValueError(f"unexpected header for {city!r} in section 1: {cells}")
            header_seen = True
            continue

        name = cells[0]
        if len(cells) != len(RENT_HEADER):
            raise ValueError(f"row {name!r} in {city!r}: expected {len(RENT_HEADER)} cells, got {len(cells)}")
        if name in table[city]:
            raise ValueError(f"row {name!r} appears twice in {city!r}")
        row: RentRow = {}
        for group, column in ROOM_GROUP_COLUMNS.items():
            try:
                row[group] = parse_rent_cell(cells[column])
            except ValueError as error:
                raise ValueError(f"row {name!r} in {city!r}, room group {group}: {error}") from None
        table[city][name] = row

    return table


def parse_coefficients(text: str) -> dict[str, float]:
    """The first table in section 4: item name as written -> coefficient as a fraction (+16% -> 0.16)."""
    coefficients: dict[str, float] = {}
    in_table = False

    for line in _section(text, 4):
        if not line.startswith("|"):
            if in_table:
                break  # only the first table
            continue
        cells = _cells(line)
        if not in_table:
            if cells[:2] != ["Item", "Value"]:
                raise ValueError(f"unexpected header for the coefficients in section 4: {cells}")
            in_table = True
            continue
        if _is_separator(cells):
            continue

        item, value = cells[0], cells[1]
        match = _PERCENT.match(value)
        if match is None:
            raise ValueError(f"coefficient {item!r}: cannot read {value!r} as a percent")
        sign = 1 if match.group(1) == "+" else -1
        coefficients[item] = sign * float(match.group(2)) / 100

    if not coefficients:
        raise ValueError("no coefficients found in section 4")
    return coefficients


def parse_rounding(text: str) -> int:
    """The rounding value in section 4: the row 'price rounding, ILS' in its own table."""
    for line in _section(text, 4):
        if not line.startswith("|"):
            continue
        cells = _cells(line)
        if cells[0] == ROUNDING_ROW:
            if len(cells) < 2 or not cells[1].isdigit() or int(cells[1]) < 1:
                raise ValueError(f"cannot read price rounding {cells[1:2]} as a positive whole number")
            return int(cells[1])
    raise ValueError(f"no {ROUNDING_ROW!r} row found in section 4")


# --- the price ---

# The coefficient names as written in data/price_source.md, section 4. A test checks they are all there.
MAMAD = "mamad"
MAMAK = "mamak (floor-level protected space)"
BUILDING_SHELTER = "shared building shelter"
NO_ELEVATOR_FLOOR_3_4 = "no elevator, floor 3-4"

ROUNDING_ROW = "price rounding, ILS"


@dataclass
class PriceBreakdown:
    """Every stage of one price, so the final price can be recomputed and explained."""

    drawn: float  # the raw normal draw
    base: int  # clipped to the cell's range, in whole shekels
    coefficients: dict[str, float]  # applied coefficients by their name in the price source
    final: int  # base times every (1 + coefficient), rounded
    outlier_type: Optional[str] = field(default=None)  # a later layer; always None in step 1.2


def round_half_up(amount: Fraction, step: int) -> int:
    """Round to the nearest multiple of step; exactly halfway goes up. Exact: no float, no round()."""
    return math.floor((2 * amount + step) / (2 * step)) * step


def price_listing(
    rent: Optional[RentRange],
    *,
    mamad: bool,
    mamak: bool,
    building_shelter: bool,
    elevator: bool,
    floor: int,
    coefficients: dict[str, float],
    rounding: int,
    rng: random.Random,
) -> PriceBreakdown:
    """The monthly rent of one apartment, from its true facts.

    Order: draw, clip to the range, apply the coefficients, round (price_source.md, section 4).
    The facts are the truth, so they are plain bools: there is no "unknown" here.
    """
    if rent is None:
        raise ValueError("this neighborhood and room group is not produced")
    if not elevator and floor >= 5:
        raise ValueError(f"no elevator on floor {floor} is not produced: the source covers only floors 3-4")

    drawn = rng.gauss(rent.mean, (rent.high - rent.low) / 4)
    base = int(min(max(drawn, rent.low), rent.high))

    applied: dict[str, float] = {}
    # Only the highest protection level counts.
    for has_it, name in ((mamad, MAMAD), (mamak, MAMAK), (building_shelter, BUILDING_SHELTER)):
        if has_it:
            applied[name] = coefficients[name]
            break
    if not elevator and floor in (3, 4):
        applied[NO_ELEVATOR_FLOOR_3_4] = coefficients[NO_ELEVATOR_FLOOR_3_4]

    # Multiplied, not added. Fractions keep the arithmetic exact, so a halfway price is never misread.
    factor = Fraction(1)
    for value in applied.values():
        factor *= 1 + Fraction(str(value))
    final = round_half_up(base * factor, rounding)

    return PriceBreakdown(drawn=drawn, base=base, coefficients=applied, final=final)


def _section(text: str, number: int) -> list[str]:
    """The lines of '## <number>.' up to the next '## ' heading, stripped."""
    lines = [line.strip() for line in text.splitlines()]
    start = next((i for i, line in enumerate(lines) if line.startswith(f"## {number}.")), None)
    if start is None:
        raise ValueError(f"section {number} not found")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return lines[start + 1 : end]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip("|").split("|")]


def _is_separator(cells: list[str]) -> bool:
    return all(set(cell) <= {"-", ":"} and cell for cell in cells)
