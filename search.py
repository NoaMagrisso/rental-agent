"""Search the ingested listings: hard requirements, a rules score, and how much each requirement cut.

Plain code, covered by unit tests. Never calls the model. The same criteria and the same listings
always give the same list in the same order.

The order of work: the hard requirements first; then, only for the listings that remain, the
similarity of their text to what the renter described (a function given from outside, so this file
knows nothing about embeddings); then one rank score from the rules score and the similarity.

Every check answers one of three values. "no" removes the listing. "unknown" does not: a listing
that does not say whether it has an elevator did not say it has none. Such a listing stays in the
list, after the listings that meet every requirement for sure, with the names of what it leaves open.

The ceiling is compared with the total monthly cost (costs.total_monthly_cost on the merged costs),
not with the rent. An incomplete total is a lower bound: above the ceiling it is "no", under it
it is "unknown", because the missing charge may push it over.

Which costs that total holds follows what the renter said the budget covers (Criteria.budget_includes,
BUDGET_COVERS; Noa, 2026-12-12). When the renter did not say, the vaad is counted and the arnona is
not, as before. Parking and the broker fee are counted in every case: the renter is not asked about them.
"""

from dataclasses import dataclass
from typing import Callable, Optional

from costs import CostBreakdown, total_monthly_cost
from schemas import Criteria, Features, IngestedListing

YES, NO, UNKNOWN = "yes", "no", "unknown"

# One hard requirement: its name, and a check of one listing (with its cost breakdown) that answers yes, no or unknown.
Check = Callable[[IngestedListing, CostBreakdown], str]

# Listing ids in, a similarity for each of them out. Built by the caller from the renter's free text
# (embeddings.similarity); a vector DB could stand behind the same function.
Similarity = Callable[[list[str]], dict[str, float]]

# How much the similarity counts in the rank score, against the rules score. Our decision, no source;
# to be set on the development set (design section 9, "לפי מה מדרגים").
SIMILARITY_WEIGHT = 0.5

# What the renter said the budget covers -> the costs to add to the default total, and the costs to
# leave out of it (the two arguments of costs.total_monthly_cost). By default the vaad is in the
# total and the arnona is not, so None and "vaad" change nothing.
BUDGET_COVERS = {
    None: ((), ()),
    "vaad": ((), ()),
    "rent_only": ((), ("vaad",)),
    "arnona": (("arnona",), ("vaad",)),
    "vaad_and_arnona": (("arnona",), ()),
}


def budget_costs(criteria: Criteria) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The costs to add to the total and the costs to leave out of it, for this renter's budget."""
    return BUDGET_COVERS[criteria.budget_includes]


def _yes_if(condition: bool) -> str:
    return YES if condition else NO


def _has_any(count) -> str:
    """A count field as a yes/no fact. None = the listing does not state it."""
    if count is None:
        return UNKNOWN
    return _yes_if(count > 0)


def feature_value(listing: IngestedListing, name: str) -> str:
    """One yes/no fact about a listing, by its name in schemas.FeatureName."""
    if name in Features.model_fields:
        return getattr(listing.features, name)
    if name == "parking":
        return _has_any(listing.details.parking_spots)
    if name == "balcony":
        return _has_any(listing.details.balconies)
    if name in ("pets_allowed", "roommates_allowed", "long_term"):
        return getattr(listing.terms, name)
    raise ValueError(f"unknown feature name: {name}")


def _entry(listing: IngestedListing, entry_by) -> str:
    entry_date = listing.entry.entry_date
    if entry_date is None:
        return UNKNOWN
    if entry_date <= entry_by:
        return YES
    # Later than the renter needs. A listing that says the date is flexible is not ruled out.
    return UNKNOWN if listing.entry.entry_flexible == "yes" else NO


def _budget(breakdown: CostBreakdown, ceiling: int) -> str:
    if breakdown.total > ceiling:
        return NO  # even a lower bound above the ceiling is above it
    return YES if breakdown.complete else UNKNOWN


def requirements(criteria: Criteria) -> list[tuple[str, Check]]:
    """The hard requirements the renter actually gave, in a fixed order. Nothing asked, nothing checked."""
    checks: list[tuple[str, Check]] = []
    if criteria.cities:
        checks.append(("city", lambda l, b: _yes_if(l.location.city in criteria.cities)))
    if criteria.neighborhoods:
        checks.append(("neighborhood", lambda l, b: _yes_if(l.location.neighborhood in criteria.neighborhoods)))
    if criteria.rooms_min is not None:
        checks.append(("rooms_min", lambda l, b: _yes_if(l.details.rooms >= criteria.rooms_min)))
    if criteria.rooms_max is not None:
        checks.append(("rooms_max", lambda l, b: _yes_if(l.details.rooms <= criteria.rooms_max)))
    if criteria.max_total_monthly is not None:
        checks.append(("max_total_monthly", lambda l, b: _budget(b, criteria.max_total_monthly)))
    if criteria.min_area_sqm is not None:
        checks.append(("min_area_sqm", lambda l, b: _yes_if(l.details.area_sqm >= criteria.min_area_sqm)))
    if criteria.entry_by is not None:
        checks.append(("entry_by", lambda l, b: _entry(l, criteria.entry_by)))
    for name in criteria.must_have:
        checks.append((f"must_have:{name}", lambda l, b, name=name: feature_value(l, name)))
    return checks


@dataclass
class Found:
    """One listing in the result."""

    listing: IngestedListing
    breakdown: CostBreakdown  # the total that was compared with the ceiling
    unknown: list[str]  # hard requirements this listing leaves open; empty = it meets all of them for sure
    met_preferences: list[str]
    score: float  # the rules score: the share of the renter's preferences the listing meets, 0 to 1
    similarity: Optional[float] = None  # the cosine similarity as it came, when a similarity function was given
    rank_score: float = 0.0  # what the order is decided by: the rules score, combined with the scaled similarity


@dataclass
class FunnelRow:
    """How much one hard requirement cut the list (FR-15)."""

    requirement: str
    remaining: int  # listings that meet every requirement up to this one, for sure
    remaining_unknown: int  # not ruled out up to this one, but leaving something open
    added_without_it: int  # listings that only this requirement rules out: what dropping it would add
    removed_alone: int  # listings of the whole pool that this requirement rules out, whatever the others say


@dataclass
class SearchResult:
    pool: int  # active listings, before any requirement
    found: list[Found]  # ranked: sure matches first, then by rank score, then the cheaper total, then the id
    funnel: list[FunnelRow]


def _rank_scores(found: list[Found], similarity: Optional[Similarity], weight: float) -> None:
    """Set the rank score of every listing found. Without a similarity function it is the rules score."""
    for item in found:
        item.rank_score = item.score
    if similarity is None or not found:
        return
    raw = similarity([item.listing.listing_id for item in found])
    # Cosine similarities of one model sit in a narrow band, so they are scaled to 0..1 over the
    # listings found: the least similar is 0, the most similar is 1. Our decision, no source.
    low, high = min(raw.values()), max(raw.values())
    for item in found:
        item.similarity = raw[item.listing.listing_id]
        scaled = (item.similarity - low) / (high - low) if high > low else 0.0
        item.rank_score = (1 - weight) * item.score + weight * scaled


def search(
    listings: list[IngestedListing],
    criteria: Criteria,
    similarity: Optional[Similarity] = None,
    similarity_weight: float = SIMILARITY_WEIGHT,
) -> SearchResult:
    if not 0 <= similarity_weight <= 1:
        raise ValueError(f"similarity_weight must be between 0 and 1, got {similarity_weight}")
    checks = requirements(criteria)
    also_include, exclude = budget_costs(criteria)
    active = [listing for listing in listings if listing.publication.status == "active"]

    found = []
    all_answers = []  # for every active listing: its answer to every requirement, in order
    for listing in active:
        breakdown = total_monthly_cost(listing.costs, also_include, exclude)
        answers = [check(listing, breakdown) for _, check in checks]
        all_answers.append(answers)
        if NO in answers:
            continue
        unknown = [name for (name, _), answer in zip(checks, answers) if answer == UNKNOWN]
        met = [name for name in criteria.nice_to_have if feature_value(listing, name) == YES]
        score = len(met) / len(criteria.nice_to_have) if criteria.nice_to_have else 0.0
        found.append(Found(listing, breakdown, unknown, met, score))

    _rank_scores(found, similarity, similarity_weight)
    found.sort(key=lambda f: (bool(f.unknown), -f.rank_score, f.breakdown.total, f.listing.listing_id))

    funnel = []
    for i, (name, _) in enumerate(checks):
        so_far = [answers[: i + 1] for answers in all_answers]
        funnel.append(
            FunnelRow(
                requirement=name,
                remaining=sum(all(answer == YES for answer in answers) for answers in so_far),
                remaining_unknown=sum(NO not in answers and UNKNOWN in answers for answers in so_far),
                added_without_it=sum(
                    answers[i] == NO and NO not in answers[:i] + answers[i + 1 :] for answers in all_answers
                ),
                removed_alone=sum(answers[i] == NO for answers in all_answers),
            )
        )
    return SearchResult(pool=len(active), found=found, funnel=funnel)
