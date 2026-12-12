"""Data structures shared across the project."""

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field


class CostItem(BaseModel):
    """One cost that may come on top of the rent. Unknown stays unknown, never guessed."""

    status: Literal["included", "extra", "none", "unknown"] = Field(
        description=(
            "included = the listing names this specific cost as included, or says the price includes everything. "
            "extra = paid on top of the rent. "
            "none = the listing says explicitly that this cost does not exist. "
            "unknown = not mentioned, or not clear."
        )
    )
    amount: Optional[int] = Field(None, description="Amount in ILS exactly as written. Null if no number is written.")
    period_months: Optional[int] = Field(
        None, ge=1, le=12,
        description="Number of months the amount covers, only if the listing states it: 1 = monthly, 2 = bi-monthly. Null if not stated.",
    )
    months_of_rent: Optional[float] = Field(
        None, ge=0.1, le=12,
        description="Only when the listing states this cost as a multiple of the monthly rent instead of an amount: 1 = one month of rent, 0.5 = half a month. Null otherwise.",
    )
    wording: Optional[str] = Field(
        None,
        description="The listing's own Hebrew words describing how much this cost is, when no number is written: a vague size or a formula. Null otherwise.",
    )


class Costs(BaseModel):
    """Costs found in the listing text."""

    rent_monthly: Optional[int] = Field(None, description="Rent in ILS per month")
    vaad: CostItem = Field(description="Building maintenance fee (vaad bayit)")
    arnona: CostItem = Field(description="Municipal tax (arnona)")
    broker_fee: CostItem = Field(description="Broker fee (dmei tivuch) paid by the renter")
    evidence: str = Field(description="Short Hebrew quote the answer relies on")


class TextCosts(BaseModel):
    """Costs found in the listing text only (step 3a). Sent to the model: a change here is a change to its input.

    The same four costs as FieldCosts, so the two can be set side by side. No rent: the rent is
    always in its field and never in the text. Costs stays as it is, for the frozen Hebrew test (v2).
    """

    vaad: CostItem = Field(description="Building maintenance fee (vaad bayit)")
    arnona: CostItem = Field(description="Municipal tax (arnona)")
    parking: CostItem = Field(
        description="Parking spot. none = the listing says explicitly that the apartment has no parking spot."
    )
    broker_fee: CostItem = Field(description="Broker fee (dmei tivuch) paid by the renter")
    evidence: str = Field(description="Short Hebrew quote the answer relies on")


class FieldCosts(BaseModel):
    """Costs as filled in the structured fields of a listing.

    Kept apart from Costs, which holds what was extracted from the free text:
    the two sources are stored side by side and never merged silently.
    A field the owner left empty is written as status "unknown".
    """

    rent_monthly: int
    vaad: CostItem
    arnona: CostItem
    broker_fee: CostItem
    parking: CostItem


# "unknown" is not "no": an owner who did not write whether there is an elevator did not say there is none.
YesNoUnknown = Literal["yes", "no", "unknown"]


class Features(BaseModel):
    """Yes/no features of an apartment, as filled in the structured fields of a listing."""

    elevator: YesNoUnknown
    storage: YesNoUnknown
    # Three levels of protection, each its own fact. A listing may state one and say nothing about another.
    mamad: YesNoUnknown  # protected room inside the apartment, for this apartment only
    mamak: YesNoUnknown  # protected space on the floor, shared by the apartments on that floor
    building_shelter: YesNoUnknown  # shared shelter for the whole building, usually not on the apartment's floor
    air_conditioning: YesNoUnknown
    bars: YesNoUnknown  # window bars
    accessible: YesNoUnknown
    sun_boiler: YesNoUnknown
    kosher_kitchen: YesNoUnknown
    master_suite: YesNoUnknown


class Publication(BaseModel):
    """Who posted the listing, when, and whether it is still searchable.

    listing_id is not here: it identifies the whole listing, so it will sit on Listing itself.
    """

    created_at: date
    status: Literal["active", "archived"]  # only active listings enter the search
    # Who posted the listing. Separate from broker_fee: a broker office may still charge the renter nothing.
    # No "unknown": in the synthetic data the generator always knows who posted.
    advertiser_type: Literal["private", "broker_office"]


City = Literal["tel_aviv", "ramat_gan", "givatayim"]  # the V1 area


class Location(BaseModel):
    """Where the apartment is. Real names and a real point; the map and the V2 layers rest on them.

    Whether the neighborhood and street exist is checked against the locations file, in locations.py.
    """

    city: City
    neighborhood: str = Field(min_length=1)  # free text until the neighborhood list is ready
    street: str = Field(min_length=1)
    # Only the universal coordinate ranges. No geographic box: there is no checked source for one yet.
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Entry(BaseModel):
    """When the renter can move in. Entry date is a common hard requirement (FR-4)."""

    # None = not stated. Required, so "not stated" is always written on purpose.
    # "Immediate entry" is derived from this date, not stored as its own field.
    entry_date: Optional[date]
    # Three values, not a bool: "not stated" must not be read as "not flexible".
    entry_flexible: YesNoUnknown


class Terms(BaseModel):
    """Who may live there and on what terms. Pets and roommates are common hard requirements."""

    pets_allowed: YesNoUnknown
    roommates_allowed: YesNoUnknown
    long_term: YesNoUnknown  # long-term rental
    # Four states, not yes/no: "partly" is common and is not the same as "fully".
    furnished: Literal["unfurnished", "partly", "fully", "unknown"]


class ApartmentDetails(BaseModel):
    """The apartment itself, as filled in the structured fields of a listing."""

    # Private houses and sublets are outside V1.
    property_type: Literal[
        "apartment", "garden_apartment", "roof_or_penthouse", "duplex", "studio_or_loft", "basement", "housing_unit"
    ]
    condition: Literal["new_from_builder", "new_lived_in", "renovated", "maintained", "needs_renovation", "unknown"]
    rooms: float = Field(ge=1, le=10, multiple_of=0.5)  # half steps, so 2.5 rooms is valid
    area_sqm: int = Field(ge=1)
    built_area_sqm: int = Field(ge=1)  # in a garden or roof apartment, the difference is the garden or the roof
    floor: int = Field(ge=-1)  # -1 = basement, 0 = ground floor
    total_floors: int = Field(ge=1)
    # Total area of all balconies together; their number is a separate field.
    # None = not stated, 0 = no balcony. Required, so "not stated" is always written on purpose.
    # The balcony stands alone: it is counted in neither area_sqm nor built_area_sqm, so no rule ties them together.
    # This is how the synthetic data is defined, not a claim about how real listings count area.
    balcony_sqm: Optional[int] = Field(ge=0)
    # Counts. None = not stated, 0 = none. Required, like balcony_sqm.
    # No minimum of 1 for toilets or showers: that is a fact about real apartments,
    # and a listing may still state it wrongly on purpose.
    toilets: Optional[int] = Field(ge=0)
    showers: Optional[int] = Field(ge=0)
    balconies: Optional[int] = Field(ge=0)
    parking_spots: Optional[int] = Field(ge=0)


class Listing(BaseModel):
    """One listing: only what the owner gave, in the structured fields and in the free text.

    Costs extracted from owner_description are not here. They are derived at ingestion (step 4)
    and kept apart, so what the owner said is never mixed with what the system concluded.
    """

    listing_id: str = Field(min_length=1)
    owner_description: str = Field(min_length=1)  # the owner's free text
    publication: Publication
    location: Location
    details: ApartmentDetails
    features: Features
    entry: Entry
    terms: Terms
    field_costs: FieldCosts

# Where the merged value of a cost came from. "both" = the field and the text agree;
# "advertiser_type" = decided in code from who posted the listing; "none" = neither source says anything.
CostSource = Literal["field", "text", "both", "advertiser_type", "none"]


class CostConflict(BaseModel):
    """Two sources that disagree about one cost. Both are kept, so the renter can be shown both.

    amount = both say the charge exists, with different amounts. status = they disagree on whether it
    is charged. advertiser = a source states a broker fee on a listing posted by a private owner.
    """

    kind: Literal["amount", "status", "advertiser"]
    in_field: CostItem
    in_text: CostItem


class MergedCosts(BaseModel):
    """The costs of one listing after code merged the fields with the text extraction (merge_costs.py).

    Never sent to a model. It has the shape costs.total_monthly_cost reads: the rent and one CostItem
    per cost. The value of each cost is the one the total uses.
    """

    rent_monthly: int
    vaad: CostItem
    arnona: CostItem
    parking: CostItem
    broker_fee: CostItem
    sources: dict[str, CostSource]  # for every cost: where its value came from
    conflicts: dict[str, CostConflict]  # only the costs whose sources disagree


class IngestedListing(Listing):
    """A listing after ingest: what the owner gave, next to what the system derived from it."""

    text_costs: TextCosts  # the extractor's answer, as saved by the measured run
    costs: MergedCosts
    # None = not extracted yet. An empty list would mean "extracted, and the text names no feature".
    features_from_text: Optional[list[str]]


# What a renter can require or prefer as yes/no. The eleven Features fields, plus four facts read
# from other fields (search.feature_value). "furnished" is not here: it has four states, not three.
FeatureName = Literal[
    "elevator", "storage", "mamad", "mamak", "building_shelter", "air_conditioning", "bars",
    "accessible", "sun_boiler", "kosher_kitchen", "master_suite",
    "parking", "balcony", "pets_allowed", "roommates_allowed", "long_term",
]


# What the renter said the budget covers, next to the rent (Noa, 2026-12-12). The rules are in search.BUDGET_COVERS.
# The part of a month the renter said (start, middle, end). Code turns it into a day; the model never writes one.
MonthPart = Literal["start", "mid", "end"]
BudgetIncludes = Literal["rent_only", "vaad", "arnona", "vaad_and_arnona"]


class Criteria(BaseModel):
    """What the renter asked for, as the search reads it (search.py).

    Hard requirements filter (FR-4). Preferences only rank. An empty value means "not asked":
    no requirement, never a guess. Enforced in code; the model only fills this in.
    """

    # Hard requirements.
    cities: list[City] = []  # any of these; empty = any city
    neighborhoods: list[str] = []  # any of these, as written in data/locations.json; empty = any
    rooms_min: Optional[float] = None
    rooms_max: Optional[float] = None
    # The ceiling is compared with the total monthly cost (FR-1), not with the rent.
    max_total_monthly: Optional[int] = None
    # What the renter said the budget covers. None = the renter did not say: the vaad is counted and the
    # arnona is not, as before this field existed (FR-1).
    budget_includes: Optional[BudgetIncludes] = None
    min_area_sqm: Optional[int] = None
    entry_by: Optional[date] = None  # the renter must be able to move in on or before this date
    # Set only when the renter gave a month and no day (Noa, 2026-12-12). Then entry_by is the latest day of the part
    # of the month the renter said (see understand.PART_LAST_DAY), and the card says "entry in mid <month> (by the
    # 20th)": it never names a date the renter did not say. The year only when the renter said it. Only the card
    # reads these three; the search reads entry_by.
    entry_asked_month: Optional[int] = None
    entry_asked_year: Optional[int] = None
    entry_asked_part: Optional[MonthPart] = None
    must_have: list[FeatureName] = []
    # Preferences: they change the order, never the list.
    nice_to_have: list[FeatureName] = []
    # What the renter described that has no field ("bright and quiet"). Read by the similarity search.
    free_text: Optional[str] = None
