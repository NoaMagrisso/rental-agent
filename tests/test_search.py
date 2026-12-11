"""Unit tests for the search: hard requirements, the ranking and the funnel. No model, no network.

The listings are made up here, one per test case, plus one check on the saved ingested corpus.
"""

from datetime import date
from typing import get_args

import pytest

import ingest
import search as s
from merge_costs import merge_costs
from schemas import Criteria, FeatureName, FieldCosts, IngestedListing, TextCosts

UNKNOWN_COST = {"status": "unknown"}
NO_TEXT_COSTS = TextCosts(vaad=UNKNOWN_COST, arnona=UNKNOWN_COST, parking=UNKNOWN_COST, broker_fee=UNKNOWN_COST, evidence="")
FEATURE_FIELDS = (
    "elevator", "storage", "mamad", "mamak", "building_shelter", "air_conditioning", "bars",
    "accessible", "sun_boiler", "kosher_kitchen", "master_suite",
)


def make(
    listing_id: str = "t-1",
    status: str = "active",
    city: str = "tel_aviv",
    neighborhood: str = "פלורנטין",
    rooms: float = 3,
    area_sqm: int = 70,
    rent: int = 8000,
    vaad: dict = UNKNOWN_COST,
    arnona: dict = UNKNOWN_COST,
    entry_date=date(2027, 1, 1),
    entry_flexible: str = "no",
    parking_spots=0,
    balconies=0,
    pets_allowed: str = "unknown",
    **features: str,
) -> IngestedListing:
    """A plain private listing: 3 rooms in Tel Aviv, rent 8,000, no feature. Each test changes what it is about."""
    field_costs = FieldCosts(
        rent_monthly=rent, vaad=vaad, arnona=arnona, broker_fee={"status": "none"}, parking={"status": "none"}
    )
    return IngestedListing(
        listing_id=listing_id,
        owner_description="טקסט",
        publication={"created_at": date(2026, 12, 1), "status": status, "advertiser_type": "private"},
        location={"city": city, "neighborhood": neighborhood, "street": "רחוב", "lat": 32.06, "lon": 34.77},
        details={
            "property_type": "apartment", "condition": "maintained", "rooms": rooms, "area_sqm": area_sqm,
            "built_area_sqm": area_sqm, "floor": 2, "total_floors": 4, "balcony_sqm": None, "toilets": 1,
            "showers": 1, "balconies": balconies, "parking_spots": parking_spots,
        },
        features={name: features.get(name, "no") for name in FEATURE_FIELDS},
        entry={"entry_date": entry_date, "entry_flexible": entry_flexible},
        terms={"pets_allowed": pets_allowed, "roommates_allowed": "unknown", "long_term": "unknown", "furnished": "unknown"},
        field_costs=field_costs,
        text_costs=NO_TEXT_COSTS,
        costs=merge_costs(field_costs, NO_TEXT_COSTS, "private"),
        features_from_text=None,
    )


def ids(result: s.SearchResult) -> list[str]:
    return [found.listing.listing_id for found in result.found]


# --- what enters the search ---


def test_no_requirement_returns_every_active_listing():
    result = s.search([make("a"), make("b", status="archived"), make("c")], Criteria())
    assert ids(result) == ["a", "c"]
    assert result.pool == 2
    assert result.funnel == []


def test_an_archived_listing_never_enters_even_when_it_fits():
    result = s.search([make("a", status="archived", rooms=3)], Criteria(rooms_min=3))
    assert ids(result) == []
    assert result.pool == 0


# --- hard requirements on plain fields ---


def test_city_and_neighborhood():
    listings = [
        make("a", city="tel_aviv", neighborhood="פלורנטין"),
        make("b", city="tel_aviv", neighborhood="הצפון הישן"),
        make("c", city="givatayim", neighborhood="בורוכוב"),
    ]
    assert ids(s.search(listings, Criteria(cities=["tel_aviv"]))) == ["a", "b"]
    assert ids(s.search(listings, Criteria(cities=["tel_aviv", "givatayim"]))) == ["a", "b", "c"]
    assert ids(s.search(listings, Criteria(neighborhoods=["הצפון הישן", "בורוכוב"]))) == ["b", "c"]


def test_rooms_range_includes_both_ends():
    listings = [make("a", rooms=2.5), make("b", rooms=3), make("c", rooms=3.5), make("d", rooms=4)]
    assert ids(s.search(listings, Criteria(rooms_min=3, rooms_max=3.5))) == ["b", "c"]
    assert ids(s.search(listings, Criteria(rooms_min=3.5))) == ["c", "d"]
    assert ids(s.search(listings, Criteria(rooms_max=2.5))) == ["a"]


def test_minimum_area():
    listings = [make("a", area_sqm=59), make("b", area_sqm=60)]
    assert ids(s.search(listings, Criteria(min_area_sqm=60))) == ["b"]


# --- the ceiling: total monthly cost, not rent ---


def test_the_ceiling_is_compared_with_the_total_not_the_rent():
    vaad_400 = {"status": "extra", "amount": 400, "period_months": 1}
    listings = [
        make("rent-under-total-over", rent=7800, vaad=vaad_400),  # 8,200 in total
        make("vaad-included", rent=8000, vaad={"status": "included"}),  # 8,000 in total
    ]
    result = s.search(listings, Criteria(max_total_monthly=8000))
    assert ids(result) == ["vaad-included"]
    assert result.found[0].breakdown.total == 8000


def test_a_total_exactly_at_the_ceiling_passes():
    assert ids(s.search([make("a", rent=8000)], Criteria(max_total_monthly=8000))) == ["a"]


def test_an_incomplete_total_under_the_ceiling_is_unknown_not_dropped():
    listing = make("a", rent=7500, vaad={"status": "extra", "wording": "ועד בית צנוע"})
    result = s.search([listing], Criteria(max_total_monthly=8000))
    assert ids(result) == ["a"]
    assert result.found[0].unknown == ["max_total_monthly"]


def test_an_incomplete_total_already_over_the_ceiling_is_dropped():
    listing = make("a", rent=8100, vaad={"status": "extra", "wording": "ועד בית צנוע"})
    assert ids(s.search([listing], Criteria(max_total_monthly=8000))) == []


def test_arnona_counts_only_when_the_budget_covers_it():
    listing = make("a", rent=7800, arnona={"status": "extra", "amount": 600, "period_months": 2})
    assert ids(s.search([listing], Criteria(max_total_monthly=8000))) == ["a"]
    assert ids(s.search([listing], Criteria(max_total_monthly=8000, budget_includes="vaad_and_arnona"))) == []
    assert ids(s.search([listing], Criteria(max_total_monthly=8100, budget_includes="vaad_and_arnona"))) == ["a"]


# --- what the budget covers (Noa, 2026-12-12): the renter's answer decides which costs meet the ceiling ---

# Rent 7,800, vaad 300 a month, arnona 600 for two months: 7,800 alone, 8,100 with the vaad,
# 8,100 with the arnona, 8,400 with both.
COVERED = {None: 8100, "vaad": 8100, "rent_only": 7800, "arnona": 8100, "vaad_and_arnona": 8400}


def priced() -> IngestedListing:
    return make(
        "a", rent=7800, vaad={"status": "extra", "amount": 300},
        arnona={"status": "extra", "amount": 600, "period_months": 2},
    )


@pytest.mark.parametrize("covers, total", COVERED.items())
def test_the_total_compared_with_the_ceiling_holds_exactly_what_the_budget_covers(covers, total):
    at_the_ceiling = s.search([priced()], Criteria(max_total_monthly=total, budget_includes=covers))
    assert ids(at_the_ceiling) == ["a"] and at_the_ceiling.found[0].breakdown.total == total
    assert ids(s.search([priced()], Criteria(max_total_monthly=total - 1, budget_includes=covers))) == []


def test_a_budget_whose_cover_was_not_said_is_compared_as_before_with_the_vaad_and_without_the_arnona():
    assert s.budget_costs(Criteria()) == s.budget_costs(Criteria(budget_includes="vaad")) == ((), ())


def test_every_value_of_budget_includes_has_a_rule():
    from schemas import BudgetIncludes

    assert set(s.BUDGET_COVERS) == {None, *get_args(BudgetIncludes)}


def test_a_rent_only_budget_does_not_wait_for_a_vaad_with_no_amount():
    # With the vaad counted, a vague vaad leaves the budget open. A budget for the rent alone does not read the vaad.
    listing = make("a", rent=7500, vaad={"status": "extra", "wording": "ועד בית צנוע"})
    assert s.search([listing], Criteria(max_total_monthly=8000)).found[0].unknown == ["max_total_monthly"]
    assert s.search([listing], Criteria(max_total_monthly=8000, budget_includes="rent_only")).found[0].unknown == []


def test_a_listing_with_an_arnona_charge_and_no_amount_stays_open_when_the_budget_covers_arnona():
    # As before the change: unknown stays unknown, and a charge with no amount leaves the budget open.
    vague = make("vague", rent=7500, arnona={"status": "extra", "wording": "ארנונה סבירה"})
    silent = make("silent", rent=7500)
    result = s.search([vague, silent], Criteria(max_total_monthly=8000, budget_includes="arnona"))
    assert {found.listing.listing_id: found.unknown for found in result.found} == {
        "silent": [], "vague": ["max_total_monthly"],
    }


# --- entry date ---


def test_entry_date():
    listings = [
        make("early", entry_date=date(2027, 1, 1)),
        make("late", entry_date=date(2027, 3, 1)),
        make("late-flexible", entry_date=date(2027, 3, 1), entry_flexible="yes"),
        make("not-stated", entry_date=None),
    ]
    result = s.search(listings, Criteria(entry_by=date(2027, 2, 1)))
    assert ids(result) == ["early", "late-flexible", "not-stated"]
    assert [found.unknown for found in result.found] == [[], ["entry_by"], ["entry_by"]]


# --- yes/no features: three values ---


def test_must_have_keeps_yes_and_unknown_and_drops_no():
    listings = [make("yes", elevator="yes"), make("no", elevator="no"), make("unknown", elevator="unknown")]
    result = s.search(listings, Criteria(must_have=["elevator"]))
    assert ids(result) == ["yes", "unknown"]  # the sure match first
    assert result.found[0].unknown == []
    assert result.found[1].unknown == ["must_have:elevator"]


def test_parking_and_balcony_are_read_from_the_counts():
    assert s.feature_value(make(parking_spots=1), "parking") == "yes"
    assert s.feature_value(make(parking_spots=0), "parking") == "no"
    assert s.feature_value(make(parking_spots=None), "parking") == "unknown"  # None is "not stated", not zero
    assert s.feature_value(make(balconies=2), "balcony") == "yes"
    assert s.feature_value(make(balconies=None), "balcony") == "unknown"
    assert s.feature_value(make(pets_allowed="yes"), "pets_allowed") == "yes"


def test_every_feature_name_can_be_read():
    listing = make()
    for name in get_args(FeatureName):
        assert s.feature_value(listing, name) in ("yes", "no", "unknown")
    with pytest.raises(ValueError):
        s.feature_value(listing, "sea_view")


# --- ranking ---


def test_preferences_change_the_order_and_never_the_list():
    listings = [
        make("none"),
        make("one", storage="yes"),
        make("both", storage="yes", air_conditioning="yes"),
    ]
    result = s.search(listings, Criteria(nice_to_have=["storage", "air_conditioning"]))
    assert ids(result) == ["both", "one", "none"]
    assert [found.score for found in result.found] == [1.0, 0.5, 0.0]
    assert result.found[1].met_preferences == ["storage"]
    assert result.funnel == []  # a preference is not in the funnel


def test_a_sure_match_comes_before_a_listing_that_leaves_something_open():
    listings = [
        make("open-but-preferred", elevator="unknown", storage="yes"),
        make("sure", elevator="yes"),
    ]
    result = s.search(listings, Criteria(must_have=["elevator"], nice_to_have=["storage"]))
    assert ids(result) == ["sure", "open-but-preferred"]


def test_ties_go_to_the_cheaper_total_and_then_to_the_id():
    listings = [make("b", rent=7000), make("c", rent=6500), make("a", rent=7000)]
    assert ids(s.search(listings, Criteria())) == ["c", "a", "b"]


def test_the_same_search_twice_gives_the_same_order():
    listings = [make(f"t-{i}", rent=7000 + (i * 37) % 500, storage="yes" if i % 3 else "no") for i in range(30)]
    criteria = Criteria(max_total_monthly=7400, nice_to_have=["storage"])
    assert ids(s.search(listings, criteria)) == ids(s.search(list(reversed(listings)), criteria))


# --- similarity from the embeddings, combined with the rules score ---


def fixed_similarity(scores: dict[str, float]):
    """A similarity function that answers from a fixed table, and records which listings it was asked about."""
    asked: list[list[str]] = []

    def similarity(listing_ids: list[str]) -> dict[str, float]:
        asked.append(list(listing_ids))
        return {listing_id: scores[listing_id] for listing_id in listing_ids}

    similarity.asked = asked
    return similarity


def test_without_similarity_the_rank_score_is_the_rules_score():
    result = s.search([make("a", storage="yes"), make("b")], Criteria(nice_to_have=["storage"]))
    assert [(f.score, f.similarity, f.rank_score) for f in result.found] == [(1.0, None, 1.0), (0.0, None, 0.0)]


def test_similarity_orders_listings_that_the_rules_leave_equal():
    listings = [make("a"), make("b"), make("c")]
    result = s.search(listings, Criteria(), similarity=fixed_similarity({"a": 0.81, "b": 0.86, "c": 0.83}))
    assert ids(result) == ["b", "c", "a"]
    assert [f.similarity for f in result.found] == [0.86, 0.83, 0.81]


def test_similarity_is_asked_only_about_listings_that_passed_the_hard_requirements():
    listings = [make("fits", rooms=3), make("too-small", rooms=2), make("archived", rooms=3, status="archived")]
    similarity = fixed_similarity({"fits": 0.8})  # asking about any other listing would raise KeyError
    result = s.search(listings, Criteria(rooms_min=3), similarity=similarity)
    assert ids(result) == ["fits"]
    assert similarity.asked == [["fits"]]


def test_similarity_changes_the_order_and_never_the_list():
    listings = [make("a", rooms=3), make("b", rooms=3), make("c", rooms=2)]
    without = s.search(listings, Criteria(rooms_min=3))
    with_similarity = s.search(listings, Criteria(rooms_min=3), similarity=fixed_similarity({"a": 0.1, "b": 0.9}))
    assert sorted(ids(with_similarity)) == sorted(ids(without)) == ["a", "b"]
    assert with_similarity.funnel == without.funnel


def test_the_rank_score_combines_the_rules_score_with_the_scaled_similarity():
    listings = [
        make("all-preferences", storage="yes", air_conditioning="yes"),  # rules 1.0, the least similar text
        make("one-preference", storage="yes"),  # rules 0.5, the most similar text
        make("no-preference"),  # rules 0.0, in the middle
    ]
    similarity = fixed_similarity({"all-preferences": 0.80, "one-preference": 0.86, "no-preference": 0.83})
    result = s.search(
        listings, Criteria(nice_to_have=["storage", "air_conditioning"]), similarity=similarity, similarity_weight=0.5
    )
    # The similarities are scaled over the listings found: 0.80 -> 0, 0.83 -> 0.5, 0.86 -> 1.
    assert {f.listing.listing_id: f.rank_score for f in result.found} == pytest.approx(
        {"one-preference": 0.75, "all-preferences": 0.5, "no-preference": 0.25}
    )
    assert ids(result) == ["one-preference", "all-preferences", "no-preference"]


def test_the_weight_decides_how_much_the_similarity_counts():
    listings = [make("preferred", storage="yes"), make("similar")]
    criteria = Criteria(nice_to_have=["storage"])
    similarity = fixed_similarity({"preferred": 0.80, "similar": 0.90})
    assert ids(s.search(listings, criteria, similarity=similarity, similarity_weight=0.0)) == ["preferred", "similar"]
    assert ids(s.search(listings, criteria, similarity=similarity, similarity_weight=1.0)) == ["similar", "preferred"]
    with pytest.raises(ValueError):
        s.search(listings, criteria, similarity=similarity, similarity_weight=1.5)


def test_equal_similarities_scale_to_zero():
    result = s.search([make("a"), make("b")], Criteria(), similarity=fixed_similarity({"a": 0.84, "b": 0.84}))
    assert [f.rank_score for f in result.found] == [0.0, 0.0]
    assert ids(result) == ["a", "b"]  # back to the cheaper total, then the id


def test_a_sure_match_still_comes_first_whatever_the_similarity():
    listings = [make("open", elevator="unknown"), make("sure", elevator="yes")]
    similarity = fixed_similarity({"open": 0.95, "sure": 0.70})
    assert ids(s.search(listings, Criteria(must_have=["elevator"]), similarity=similarity)) == ["sure", "open"]


def test_no_listing_found_means_similarity_is_not_asked():
    similarity = fixed_similarity({})
    assert ids(s.search([make("a", rooms=2)], Criteria(rooms_min=3), similarity=similarity)) == []
    assert similarity.asked == []


# --- the funnel (FR-15) ---


def test_the_funnel_counts_what_is_left_after_each_requirement():
    listings = [
        make("a", city="tel_aviv", rooms=3, elevator="yes"),
        make("b", city="tel_aviv", rooms=3, elevator="unknown"),
        make("c", city="tel_aviv", rooms=3, elevator="no"),
        make("d", city="tel_aviv", rooms=2, elevator="yes"),
        make("e", city="ramat_gan", rooms=3, elevator="yes"),
    ]
    result = s.search(listings, Criteria(cities=["tel_aviv"], rooms_min=3, must_have=["elevator"]))
    assert result.pool == 5
    assert [(row.requirement, row.remaining, row.remaining_unknown) for row in result.funnel] == [
        ("city", 4, 0),
        ("rooms_min", 3, 0),
        ("must_have:elevator", 1, 1),  # one sure, and one that does not say
    ]
    assert ids(result) == ["a", "b"]


def test_added_without_it_does_not_depend_on_the_order():
    listings = [
        make("only-city-blocks", city="ramat_gan", rooms=3),
        make("only-rooms-block", city="tel_aviv", rooms=2),
        make("both-block", city="ramat_gan", rooms=2),
        make("fits", city="tel_aviv", rooms=3),
    ]
    result = s.search(listings, Criteria(cities=["tel_aviv"], rooms_min=3))
    added = {row.requirement: row.added_without_it for row in result.funnel}
    assert added == {"city": 1, "rooms_min": 1}  # the listing both block would not come back by dropping one


def test_with_no_result_the_funnel_shows_which_requirement_blocks():
    listings = [make("a", rooms=3, rent=9000), make("b", rooms=3, rent=9500), make("c", rooms=2, rent=7000)]
    result = s.search(listings, Criteria(rooms_min=3, max_total_monthly=8000))
    assert ids(result) == []
    added = {row.requirement: row.added_without_it for row in result.funnel}
    assert added == {"rooms_min": 1, "max_total_monthly": 2}


def test_removed_alone_counts_what_one_requirement_rules_out_of_the_whole_pool():
    # Noa, 2026-12-11 (step 3.6): how many listings each filter removes on its own, whatever the others do.
    listings = [
        make("only-city-blocks", city="ramat_gan", rooms=3),
        make("only-rooms-block", city="tel_aviv", rooms=2),
        make("both-block", city="ramat_gan", rooms=2),
        make("fits", city="tel_aviv", rooms=3),
    ]
    result = s.search(listings, Criteria(cities=["tel_aviv"], rooms_min=3))
    assert {row.requirement: row.removed_alone for row in result.funnel} == {"city": 2, "rooms_min": 2}
    assert {row.requirement: row.added_without_it for row in result.funnel} == {"city": 1, "rooms_min": 1}


def test_removed_alone_does_not_count_a_listing_that_only_leaves_the_requirement_open():
    listings = [make("yes", elevator="yes"), make("unknown", elevator="unknown"), make("no", elevator="no")]
    [row] = s.search(listings, Criteria(must_have=["elevator"])).funnel
    assert row.removed_alone == 1


# --- the saved ingested corpus ---


def test_a_search_on_the_saved_corpus_is_consistent():
    listings = ingest.load_ingested(ingest.INGESTED_ROOT / "seed-2126-text-v1")
    criteria = Criteria(cities=["tel_aviv"], rooms_min=3, rooms_max=4, max_total_monthly=12000, must_have=["elevator"])
    result = s.search(listings, criteria)
    assert result.pool == sum(listing.publication.status == "active" for listing in listings)
    last = result.funnel[-1]
    assert last.remaining + last.remaining_unknown == len(result.found) > 0
    for found in result.found:
        listing = found.listing
        assert listing.publication.status == "active"
        assert listing.location.city == "tel_aviv"
        assert 3 <= listing.details.rooms <= 4
        assert found.breakdown.total <= 12000
        assert listing.features.elevator != "no"
