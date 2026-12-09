# Generator assumptions

Our own decisions, approved by the author on 2026-12-07. Nothing in this file comes from a market source, unless a line says "source: price_source". These numbers exist only to make the synthetic listings plausible.

Rent, the pricing coefficients, arnona and vaad live in `data/price_source.md`. This file holds everything else the skeleton needs.

The skeleton holds the truth: what the apartment really has. There is no "unknown" here; every feature is yes or no and every number is known. Which facts are written in the fields and in the text, and which are left unknown, is a later layer ("what is written where", design section 7.2). Price outliers are also a later step.

Formats: a share is a percent of the listings it applies to. A range `a–b` means a uniform draw of a whole number between a and b, both included.

---

## 1. Location

| Item | Value |
|---|---|
| neighborhood | uniform over all neighborhoods in `data/locations.json` (27: tel_aviv 12, givatayim 6, ramat_gan 9) |
| street | uniform over the streets of the neighborhood |

About 44% of the listings are in Tel Aviv (12 of 27 neighborhoods).

## 2. Rooms

The room groups are those of `data/price_source.md`, section 1: 1–1.5, 2–2.5, 3–3.5, 4–4.5 and 5+.

| Item | Value |
|---|---|
| room group | uniform over the groups that have a price in the listing's price row (`data/price_source.md`, section 1) |
| rooms, groups 1–4: whole (1, 2, 3, 4) | 70% |
| rooms, groups 1–4: half (1.5, 2.5, 3.5, 4.5) | 30% |
| rooms, group 5+ | 5, 5.5 or 6, uniform |

The source's 5+ group has no upper limit; 6 is our decision.

## 3. Property type

V1 produces only these four types. Not produced: basement, duplex, housing_unit (no pricing coefficient for them).

| property_type | share, 1–1.5 rooms | share, 2 rooms and up |
|---|---|---|
| apartment | 85% | 90% |
| garden_apartment | 5% | 5% |
| roof_or_penthouse | 5% | 5% |
| studio_or_loft | 5% | 0% |

## 4. Area

Built area in sqm, by number of rooms. The only anchor in the source is about 75 sqm for 3 rooms. Area does not affect the price in V1.

| rooms | built_area_sqm |
|---|---|
| 1 | 28–38 |
| 1.5 | 33–45 |
| 2 | 45–58 |
| 2.5 | 52–65 |
| 3 | 65–82 |
| 3.5 | 75–90 |
| 4 | 85–105 |
| 4.5 | 95–115 |
| 5 | 110–135 |
| 5.5 | 120–145 |
| 6 | 130–160 |

| Item | Value |
|---|---|
| area_sqm, apartment and studio_or_loft | equal to built_area_sqm |
| garden added to area_sqm, garden_apartment | 20–60 |
| roof added to area_sqm, roof_or_penthouse | 15–50 |

## 5. Building and floor

| Item | Value |
|---|---|
| total_floors | 2–8 |
| floor | 0 to total_floors, uniform |
| floor, garden_apartment | 0 |
| floor, roof_or_penthouse | total_floors |
| elevator, total_floors 5 and up | 100% |
| elevator, total_floors 3 to 4 | 40% |
| elevator, total_floors 2 | none |

No towers in V1. No basement floor (-1). The elevator rule makes sure no apartment on floor 5 or higher is without an elevator, which the price rules do not cover. A building of 2 floors has no elevator: corpus v1 had one (gen-0075), found in the manual review (docs/data-generation-rules.md, b1). The elevator draw is made for every building, so a 2-floor building does not move the draws after it.

## 6. Protection

Three separate facts. The price counts only the highest one (`data/price_source.md`, section 4).

| Item | Value |
|---|---|
| mamad | 35% |
| mamak, only when there is no mamad | 10% |
| building_shelter, independent of the other two | 50% |

## 7. Other features

| Item | Value |
|---|---|
| air_conditioning | 85% |
| sun_boiler | 70% |
| bars | 40% |
| storage | 30% |
| kosher_kitchen | 20% |
| accessible, only when there is an elevator | 20% |
| master_suite, only from 3 rooms | 30% |

## 8. Condition

Condition does not affect the price in V1.

| condition | share |
|---|---|
| new_from_builder | 5% |
| new_lived_in | 10% |
| renovated | 30% |
| maintained | 45% |
| needs_renovation | 10% |

## 9. Balconies, toilets, showers, parking

| balconies | share |
|---|---|
| 0 | 30% |
| 1 | 55% |
| 2 | 15% |

| Item | Value |
|---|---|
| balcony_sqm per balcony | 4–12 |
| toilets and showers, up to 2.5 rooms | 1 and 1 |
| toilets, from 3 rooms | 1 or 2, uniform |
| showers, from 3 rooms | 1 or 2, uniform |
| toilets and showers, with master_suite | at least 2 each |

| parking_spots | share |
|---|---|
| 0 | 60% |
| 1 | 35% |
| 2 | 5% |

## 10. Costs in the fields

| Item | Value |
|---|---|
| parking, when there is a spot: included | 50% |
| parking, when there is a spot: extra | 50% |
| parking amount when extra, ILS per month (source: price_source, section 3) | 700–1300 |
| arnona | extra, monthly. Our decision, no source (2026-12-07): placed in the neighborhood's range (source: price_source, section 2) by built area. t = (built_area_sqm − smallest) / (largest − smallest), with the smallest and largest built areas of section 4; amount = low + t × (high − low). No noise. Rounded as in the last row |
| vaad | extra, monthly. Our decision, no source (2026-12-07): placed in the neighborhood's range (source: price_source, section 2) by building. t = ((total_floors − lowest) / (highest − lowest) + elevator) / 2, with the total_floors range of section 5 and elevator 1 or 0. t moves by the noise below and is clipped to 0–1; amount = low + t × used part × (high − low). Rounded as in the last row. "1,800+" is read as 1,800 |
| vaad: part of the neighborhood's range used, no towers in V1 | 50% |
| vaad: noise around the position, ± part of the used range | 10% |
| cost amounts rounding, ILS (arnona, vaad, parking) | 10 |

The parking amount is the total for all the listing's parking spots, not an amount per spot. Our decision (2026-12-07).

The parking range in the source is written for Tel Aviv and part of Givatayim; for Ramat Gan it may be too high.

The source does not say what places an apartment within the arnona or vaad range. Tying arnona to area and vaad to the building is our decision. The formulas are linear; the equal weights of floors and elevator, the 50% used part and the 10% noise are arbitrary. The upper ends of the vaad ranges look like towers with a management company, which V1 does not produce; hence only the lower half is used. The arnona slope is flatter than in reality: in the 650–950 range, an 85 sqm apartment pays about 20% more than a 28 sqm one, where a per-sqm tariff would charge about three times as much. That is the price of staying inside the neighborhood's range.

## 11. Advertiser and broker fee

| Item | Value |
|---|---|
| advertiser private | 70% |
| advertiser broker_office | 30% |
| broker fee, private | none |
| broker fee, broker_office: one month of rent (months_of_rent 1), VAT not included | 80% |
| broker fee, broker_office: no fee to the renter | 20% |

Whether VAT on the broker fee enters the total is an open question (build log).

## 12. Dates and terms

| Item | Value |
|---|---|
| reference date | 2026-12-07 |
| created_at, days before the reference date | 0–60 |
| status active | 90% |
| entry_date, days after the reference date | 0–90 |
| entry_flexible yes | 50% |
| pets_allowed yes | 50% |
| roommates_allowed yes | 50% |
| long_term yes | 80% |
| furnished: unfurnished | 50% |
| furnished: partly | 35% |
| furnished: fully | 15% |

The reference date is fixed, not "today", so the same seed always produces the same corpus.
