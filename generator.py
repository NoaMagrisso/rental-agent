"""The listing skeleton: the true facts and the price of each synthetic listing, in code.

Plain code, no model calls. Every number comes from a data file:
- data/locations.json: cities, neighborhoods, streets;
- data/price_source.md: rent ranges, arnona and vaad ranges, coefficients, rounding, price row by street;
- data/generator_assumptions.md: everything else (our own decisions);
- data/street_geometry.json: the street lines a point is drawn on (OpenStreetMap, ODbL).

Each listing has its own random generator, seeded from (seed, index), so one listing can be
rebuilt alone and does not depend on the listings before it. The order of the draws below is
part of the corpus: changing it changes every listing.

The answer record holds the truth: every feature is yes or no, every number is known. The listing
shows the costs by the text plan (text_plan.py, step 1a): some are left unknown in the fields.
Price outliers, the features in the plan, the model's text and the text noise are later layers.
"""

import json
import random
from dataclasses import dataclass
from datetime import timedelta
from fractions import Fraction
from pathlib import Path
from typing import Callable, Optional

from pydantic import BaseModel

from assumptions import LARGE, PROPERTY_TYPES, SMALL, CONDITIONS, Key, Value, item, load_assumptions
from locations import KnownLocations, load_locations
from pricing import (
    MonthlyCosts,
    PriceRowsByStreet,
    RentTable,
    parse_coefficients,
    parse_monthly_costs,
    parse_price_rows_by_street,
    parse_rent_table,
    parse_rounding,
    price_listing,
    price_row_for,
    round_half_up,
)
from schemas import (
    ApartmentDetails,
    City,
    CostItem,
    Entry,
    Features,
    FieldCosts,
    Listing,
    Location,
    Publication,
    Terms,
)
from streets import check_street_geometry, point_on_street
from text_plan import PlanParams, TextPlan, draw_planted, draw_style, load_plan_params, plan_costs

DATA = Path(__file__).parent / "data"

# Bump by hand whenever a change can change a listing for the same seed: the order of the draws,
# a rule, an rng. Saved corpora record it in their manifest.
# 1: the first saved corpus (corpus/seed-2126). 2: the fields show the costs by the text plan (step 1a).
# 3: the text plan also holds the style (length, tone, facts given to the writer), drawn after the costs.
# 4: a length may require a minimum of facts (a long text gets at least 4).
# 5: planted features (bright, quiet, renovated) in the text plan, drawn after the style.
# 6: no elevator in a building of 2 floors (review of corpus v1, docs/data-generation-rules.md, b1).
GENERATOR_VERSION = 6

# owner_description is required and not empty. Until the text stage runs, it holds this marker,
# which must never reach a measurement (a test for that comes with the text stage).
TEXT_NOT_WRITTEN = "[text stage not run]"

# (city, neighborhood, street, rng) -> (lat, lon). The rng is the listing's own point rng, so the
# point never moves any other draw of the listing.
PointFor = Callable[[City, str, str, random.Random], tuple[float, float]]

POINT_DECIMALS = 6  # about 0.1 m, the precision of the points in data/street_geometry.json


def load_street_points(data: Path = DATA) -> PointFor:
    """The real point function: a point drawn along the street's OSM lines, from the checked geometry file.

    The neighborhood is not used: the point is drawn along the whole street (decision (i), step 1.2e),
    also where a long street leaves the listing's neighborhood.
    """
    locations = json.loads((data / "locations.json").read_text(encoding="utf-8"))
    geometry = check_street_geometry((data / "street_geometry.json").read_text(encoding="utf-8"), locations)

    def point_for(city: City, neighborhood: str, street: str, rng: random.Random) -> tuple[float, float]:
        lat, lon = point_on_street(geometry, city, street, rng)
        return round(lat, POINT_DECIMALS), round(lon, POINT_DECIMALS)

    return point_for


@dataclass
class Sources:
    """Everything the generator reads from the data files, loaded once."""

    locations: KnownLocations
    rent_table: RentTable
    rows_by_street: PriceRowsByStreet
    monthly_costs: MonthlyCosts
    coefficients: dict[str, float]
    rounding: int
    assumptions: dict[Key, Value]
    plan: PlanParams


def load_sources(data: Path = DATA) -> Sources:
    price_text = (data / "price_source.md").read_text(encoding="utf-8")
    return Sources(
        locations=load_locations(data / "locations.json"),
        rent_table=parse_rent_table(price_text),
        rows_by_street=parse_price_rows_by_street(price_text),
        monthly_costs=parse_monthly_costs(price_text),
        coefficients=parse_coefficients(price_text),
        rounding=parse_rounding(price_text),
        assumptions=load_assumptions((data / "generator_assumptions.md").read_text(encoding="utf-8")),
        plan=load_plan_params((data / "text_plan.md").read_text(encoding="utf-8")),
    )


# --- the answer sheet ---


class PriceRecord(BaseModel):
    """The price breakdown of pricing.price_listing, as stored in the answer sheet."""

    drawn: float
    base: int
    coefficients: dict[str, float]
    final: int
    outlier_type: Optional[str]


class CostPlacement(BaseModel):
    """Where a monthly cost sits in its neighborhood's range, so the amount can be recomputed."""

    low: int
    high: int
    position: float  # from the formula, 0 to 1
    noise: float  # 0 for arnona
    final_position: float  # position + noise, clipped to 0–1
    used_part: float  # 1 for arnona; for vaad, the lower part of the range in use
    amount_before_rounding: float
    amount: int


class Truth(BaseModel):
    """The true facts of a listing: every part except its id and its text."""

    publication: Publication
    location: Location
    details: ApartmentDetails
    features: Features
    entry: Entry
    terms: Terms
    field_costs: FieldCosts


class AnswerRecord(BaseModel):
    """What the test code knows about one listing. The listing itself never holds it."""

    listing_id: str
    index: int
    price_row: str
    room_group: int
    price: PriceRecord
    arnona: CostPlacement
    vaad: CostPlacement
    truth: Truth  # field_costs here are the true costs; the listing shows them by the text plan
    text_plan: TextPlan


# --- building ---


def build_corpus(seed: int, count: int, sources: Sources, point_for: PointFor) -> list[tuple[Listing, AnswerRecord]]:
    """Listings gen-0001 to gen-<count>, in memory. Saving comes in step 1.2e."""
    return [build_listing(index, seed, sources, point_for) for index in range(1, count + 1)]


def build_listing(index: int, seed: int, sources: Sources, point_for: PointFor) -> tuple[Listing, AnswerRecord]:
    """One listing and its answer record. Depends only on (seed, index) and the data files."""
    rng = random.Random(f"{seed}:{index}")  # a str seed is stable across processes and hash seeds
    A = sources.assumptions

    def share(row: str) -> Fraction:
        return A[item(row)]

    def chance(row: str) -> bool:
        return rng.random() < share(row)

    def between(key: Key) -> int:
        low, high = A[key]
        return rng.randint(low, high)

    # Location and price row
    all_neighborhoods = [(city, name) for city, names in sources.locations.items() for name in names]
    city, neighborhood = rng.choice(all_neighborhoods)
    street = rng.choice(sources.locations[city][neighborhood])
    price_row = price_row_for(city, neighborhood, street, sources.rent_table, sources.rows_by_street)

    # Rooms
    row = sources.rent_table[city][price_row]
    room_group = rng.choice([group for group, cell in row.items() if cell is not None])
    if room_group < 5:
        rooms = room_group + (0.5 if not chance("rooms, groups 1–4: whole (1, 2, 3, 4)") else 0.0)
    else:
        rooms = rng.choice([5.0, 5.5, 6.0])

    # Property type and area
    column = SMALL if rooms <= 1.5 else LARGE
    property_type = _pick(rng, [(kind, A[("property_type", kind, column)]) for kind in PROPERTY_TYPES])
    built_area = between(("rooms", f"{rooms:g}", "built_area_sqm"))
    area = built_area
    if property_type == "garden_apartment":
        area += between(item("garden added to area_sqm, garden_apartment"))
    elif property_type == "roof_or_penthouse":
        area += between(item("roof added to area_sqm, roof_or_penthouse"))

    # Building and floor
    total_floors = between(item("total_floors"))
    if property_type == "garden_apartment":
        floor = 0
    elif property_type == "roof_or_penthouse":
        floor = total_floors
    else:
        floor = rng.randint(0, total_floors)
    # Drawn for every building, so a 2-floor building does not move the draws after it.
    elevator_draw = rng.random()
    if total_floors >= 5:
        elevator = elevator_draw < share("elevator, total_floors 5 and up")
    elif total_floors >= 3:
        elevator = elevator_draw < share("elevator, total_floors 3 to 4")
    else:
        elevator = False  # rule "elevator, total_floors 2": none (review of corpus v1, gen-0075)

    # Protection and other features
    mamad = chance("mamad")
    mamak = not mamad and chance("mamak, only when there is no mamad")
    building_shelter = chance("building_shelter, independent of the other two")
    air_conditioning = chance("air_conditioning")
    sun_boiler = chance("sun_boiler")
    bars = chance("bars")
    storage = chance("storage")
    kosher_kitchen = chance("kosher_kitchen")
    accessible = elevator and chance("accessible, only when there is an elevator")
    master_suite = rooms >= 3 and chance("master_suite, only from 3 rooms")
    condition = _pick(rng, [(name, A[("condition", name, "share")]) for name in CONDITIONS])

    # Balconies, toilets, showers, parking
    balconies = int(_pick(rng, [(n, A[("balconies", n, "share")]) for n in ("0", "1", "2")]))
    balcony_sqm = sum(between(item("balcony_sqm per balcony")) for _ in range(balconies))
    if rooms <= 2.5:
        toilets, showers = 1, 1
    else:
        toilets, showers = rng.choice([1, 2]), rng.choice([1, 2])
    if master_suite:
        toilets, showers = max(toilets, 2), max(showers, 2)
    parking_spots = int(_pick(rng, [(n, A[("parking_spots", n, "share")]) for n in ("0", "1", "2")]))

    # Costs in the fields
    rounding = A[item("cost amounts rounding, ILS (arnona, vaad, parking)")]
    if parking_spots == 0:
        parking = CostItem(status="none")
    elif _pick(rng, [("included", share("parking, when there is a spot: included")),
                     ("extra", share("parking, when there is a spot: extra"))]) == "included":
        parking = CostItem(status="included")
    else:
        amount = round_half_up(Fraction(between(item("parking amount when extra, ILS per month (source: price_source, section 3)"))), rounding)
        parking = CostItem(status="extra", amount=amount, period_months=1)

    ranges = sources.monthly_costs[city][neighborhood]
    areas = [A[key] for key in A if key[0] == "rooms"]
    smallest, largest = min(low for low, _ in areas), max(high for _, high in areas)
    arnona = _place(ranges["arnona"], Fraction(built_area - smallest, largest - smallest), None, Fraction(1), rounding)

    floors_low, floors_high = A[item("total_floors")]
    vaad_position = (Fraction(total_floors - floors_low, floors_high - floors_low) + (1 if elevator else 0)) / 2
    noise = share("vaad: noise around the position, ± part of the used range")
    vaad_noise = rng.uniform(-float(noise), float(noise))
    vaad = _place(ranges["vaad"], vaad_position, vaad_noise, share("vaad: part of the neighborhood's range used, no towers in V1"), rounding)

    # Advertiser and broker fee
    advertiser = _pick(rng, [("private", share("advertiser private")), ("broker_office", share("advertiser broker_office"))])
    if advertiser == "private":
        broker_fee = CostItem(status="none")
    elif _pick(rng, [
        ("month", share("broker fee, broker_office: one month of rent (months_of_rent 1), VAT not included")),
        ("none", share("broker fee, broker_office: no fee to the renter")),
    ]) == "month":
        broker_fee = CostItem(status="extra", months_of_rent=1.0)
    else:
        broker_fee = CostItem(status="none")

    # Dates and terms
    reference = A[item("reference date")]
    created_at = reference - timedelta(days=between(item("created_at, days before the reference date")))
    status = "active" if chance("status active") else "archived"
    entry_date = reference + timedelta(days=between(item("entry_date, days after the reference date")))
    entry_flexible = chance("entry_flexible yes")
    pets_allowed = chance("pets_allowed yes")
    roommates_allowed = chance("roommates_allowed yes")
    long_term = chance("long_term yes")
    furnished = _pick(rng, [(name, share(f"furnished: {name}")) for name in ("unfurnished", "partly", "fully")])

    # Price, from the true facts
    breakdown = price_listing(
        row[room_group],
        mamad=mamad,
        mamak=mamak,
        building_shelter=building_shelter,
        elevator=elevator,
        floor=floor,
        coefficients=sources.coefficients,
        rounding=sources.rounding,
        rng=rng,
    )

    lat, lon = point_for(city, neighborhood, street, random.Random(f"{seed}:{index}:point"))

    truth = Truth(
        publication=Publication(created_at=created_at, status=status, advertiser_type=advertiser),
        location=Location(city=city, neighborhood=neighborhood, street=street, lat=lat, lon=lon),
        details=ApartmentDetails(
            property_type=property_type,
            condition=condition,
            rooms=rooms,
            area_sqm=area,
            built_area_sqm=built_area,
            floor=floor,
            total_floors=total_floors,
            balcony_sqm=balcony_sqm,
            toilets=toilets,
            showers=showers,
            balconies=balconies,
            parking_spots=parking_spots,
        ),
        features=Features(
            elevator=_yes_no(elevator),
            storage=_yes_no(storage),
            mamad=_yes_no(mamad),
            mamak=_yes_no(mamak),
            building_shelter=_yes_no(building_shelter),
            air_conditioning=_yes_no(air_conditioning),
            bars=_yes_no(bars),
            accessible=_yes_no(accessible),
            sun_boiler=_yes_no(sun_boiler),
            kosher_kitchen=_yes_no(kosher_kitchen),
            master_suite=_yes_no(master_suite),
        ),
        entry=Entry(entry_date=entry_date, entry_flexible=_yes_no(entry_flexible)),
        terms=Terms(
            pets_allowed=_yes_no(pets_allowed),
            roommates_allowed=_yes_no(roommates_allowed),
            long_term=_yes_no(long_term),
            furnished=furnished,
        ),
        field_costs=FieldCosts(
            rent_monthly=breakdown.final,
            vaad=CostItem(status="extra", amount=vaad.amount, period_months=1),
            arnona=CostItem(status="extra", amount=arnona.amount, period_months=1),
            broker_fee=broker_fee,
            parking=parking,
        ),
    )

    # What is written where (step 1a), from its own rng: the plan never moves a true fact.
    # The costs take the first draws, the style the next ones and the planted features the last,
    # so each later part moved nothing drawn before it.
    plan_rng = random.Random(f"{seed}:{index}:plan")
    shown_costs, costs_plan = plan_costs(truth.field_costs, plan_rng, sources.plan, rounding)
    style = draw_style(plan_rng, sources.plan, advertiser)
    planted = draw_planted(plan_rng, sources.plan, truth.details.condition)
    text_plan = TextPlan(costs=costs_plan, style=style, planted=planted)

    listing_id = f"gen-{index:04d}"
    listing = Listing(
        listing_id=listing_id, owner_description=TEXT_NOT_WRITTEN, **{**dict(truth), "field_costs": shown_costs}
    )
    record = AnswerRecord(
        listing_id=listing_id,
        index=index,
        price_row=price_row,
        room_group=room_group,
        price=PriceRecord(**vars(breakdown)),
        arnona=arnona,
        vaad=vaad,
        truth=truth,
        text_plan=text_plan,
    )
    return listing, record


def _place(cost_range, position: Fraction, noise: Optional[float], used: Fraction, rounding: int) -> CostPlacement:
    """Place a monthly cost in its range: low + final position × used part × (high − low), rounded.

    noise=None means no noise (arnona): the exact position is used. With noise (vaad), the
    final position is a float, and the amount is computed from that float exactly.
    """
    low, high = cost_range
    if noise is None:
        final_position, exact = float(position), position
    else:
        final_position = min(max(float(position) + noise, 0.0), 1.0)
        exact = Fraction(final_position)
    amount = low + exact * used * (high - low)
    return CostPlacement(
        low=low,
        high=high,
        position=float(position),
        noise=noise or 0.0,
        final_position=final_position,
        used_part=float(used),
        amount_before_rounding=float(amount),
        amount=round_half_up(amount, rounding),
    )


def _pick(rng: random.Random, options: list[tuple[str, Fraction]]) -> str:
    """One value, by its share. Shares add up to 1 (checked when the assumptions are loaded)."""
    r = rng.random()
    total = Fraction(0)
    for value, weight in options:
        total += weight
        if r < total:
            return value
    raise ValueError(f"shares add up to {float(total)}, not 1")


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"
