# Data design

An apartment-search agent for rentals in Tel Aviv, Ramat Gan and Givatayim. This document explains how the project's data is structured, how the parts connect, and why each decision was made. It is written for a first-time reader. The step-by-step history is in `docs/build-log.md` (in Hebrew); the product requirements are in `docs/design-requirements.md`.

All listings are synthetic. No listing is scraped from any website.

Last updated: 2026-12-07.

---

## 1. The core idea

Two kinds of work, kept apart:

- **What must be correct is done in code, with unit tests.** Prices, costs, consistency checks, every assumption.
- **What needs language understanding is done by the LLM.** Reading a listing's free text, and (planned) writing it.

The model reports only what a listing says. Every assumption lives in code or in a data file, has a test, and is shown to the renter as an estimate. Unknown stays unknown: never guessed, in code or in a prompt.

---

## 2. The listing (`schemas.py`)

A `Listing` holds only what the owner gave: the structured fields and the free text. What the system later concludes from the text is stored elsewhere (section 4).

```mermaid
classDiagram
    direction LR
    class Listing {
        listing_id: str
        owner_description: str
    }
    class Publication {
        created_at: date
        status: Literal
        advertiser_type: Literal
    }
    class Location {
        city: City
        neighborhood: str
        street: str
        lat: float
        lon: float
    }
    class ApartmentDetails {
        property_type: Literal
        condition: Literal
        rooms: float
        area_sqm: int
        built_area_sqm: int
        floor: int
        total_floors: int
        balcony_sqm: Optional~int~
        toilets: Optional~int~
        showers: Optional~int~
        balconies: Optional~int~
        parking_spots: Optional~int~
    }
    class Features {
        elevator: YesNoUnknown
        storage: YesNoUnknown
        mamad: YesNoUnknown
        mamak: YesNoUnknown
        building_shelter: YesNoUnknown
        air_conditioning: YesNoUnknown
        bars: YesNoUnknown
        accessible: YesNoUnknown
        sun_boiler: YesNoUnknown
        kosher_kitchen: YesNoUnknown
        master_suite: YesNoUnknown
    }
    class Entry {
        entry_date: Optional~date~
        entry_flexible: YesNoUnknown
    }
    class Terms {
        pets_allowed: YesNoUnknown
        roommates_allowed: YesNoUnknown
        long_term: YesNoUnknown
        furnished: Literal
    }
    class FieldCosts {
        rent_monthly: int
        vaad: CostItem
        arnona: CostItem
        broker_fee: CostItem
        parking: CostItem
    }
    class CostItem {
        status: Literal
        amount: Optional~int~
        period_months: Optional~int~
        months_of_rent: Optional~float~
        wording: Optional~str~
    }
    class Costs {
        rent_monthly: Optional~int~
        vaad: CostItem
        arnona: CostItem
        broker_fee: CostItem
        evidence: str
    }

    Listing *-- Publication
    Listing *-- Location
    Listing *-- ApartmentDetails
    Listing *-- Features
    Listing *-- Entry
    Listing *-- Terms
    Listing *-- FieldCosts
    FieldCosts *-- "4" CostItem : vaad, arnona, broker_fee, parking
    Costs *-- "3" CostItem : vaad, arnona, broker_fee

    note for Costs "Not part of Listing: extracted by the model from owner_description"
```

### 2.1 Representation rules

| Rule | What it means | Why |
|---|---|---|
| `YesNoUnknown` for every yes/no fact | `"yes"`, `"no"` or `"unknown"`, never `bool` | "Not stated" is not "no". With `Optional[bool]`, both `None` and `False` are falsy, so `if not listing.elevator` would silently drop an apartment whose listing says nothing about an elevator. |
| `None` only in numeric fields | `None` = not stated, `0` = none | Code checks `is None`, never `if not x`, because `not 0` is true. |
| Every field is required | No default values | "Not stated" is always written on purpose. A field the generator forgot is rejected, not filled silently. |
| Closed value lists | `Literal[...]` for city, property type, condition, furnished | A value outside the list is rejected at creation. |
| No cross-field rules in the schema | e.g. built area vs total area | See decision 3.2. |

### 2.2 The groups

| Group | Fields | Notes |
|---|---|---|
| **Listing** | `listing_id`, `owner_description` | The free text is the owner's own words. |
| **Publication** | `created_at` (date), `status` (`active` / `archived`), `advertiser_type` (`private` / `broker_office`) | Only active listings enter the search. No `unknown` for the advertiser: the generator always knows who posted. |
| **Location** | `city` (`tel_aviv` / `ramat_gan` / `givatayim`), `neighborhood`, `street`, `lat`, `lon` | `lat` and `lon` are required and limited only to the universal ranges; there is no checked source for a geographic box yet. Whether the neighborhood and street exist is checked in `locations.py`, not here. |
| **ApartmentDetails** | `property_type` (7 values), `condition` (5 values + `unknown`), `rooms` (1–10, half steps), `area_sqm`, `built_area_sqm`, `floor` (-1 = basement), `total_floors`, `balcony_sqm`, `toilets`, `showers`, `balconies`, `parking_spots` | Areas are whole sqm. The balcony counts in neither area field. The counts are `Optional[int]`: `None` = not stated, `0` = none. |
| **Features** | `elevator`, `storage`, `mamad`, `mamak`, `building_shelter`, `air_conditioning`, `bars`, `accessible`, `sun_boiler`, `kosher_kitchen`, `master_suite` | All `YesNoUnknown`. Three protection levels are three separate facts (decision 3.6). |
| **Entry** | `entry_date` (`Optional[date]`), `entry_flexible` (`YesNoUnknown`) | "Immediate entry" is derived from the date, not stored. |
| **Terms** | `pets_allowed`, `roommates_allowed`, `long_term` (all `YesNoUnknown`), `furnished` (`unfurnished` / `partly` / `fully` / `unknown`) | "Partly furnished" is not "furnished". |
| **FieldCosts** | `rent_monthly` (int), `vaad`, `arnona`, `broker_fee`, `parking` (each a `CostItem`) | A cost field the owner left empty is `status: "unknown"`. |
| **CostItem** | `status` (`included` / `extra` / `none` / `unknown`), `amount`, `period_months` (1–12), `months_of_rent`, `wording` | One shape for every cost. `period_months` divides (400 for 2 months = 200 a month); `months_of_rent` multiplies (1 = one month of rent). Two fields, because one number with two opposite meanings would be a bug waiting to happen. |

### 2.3 Example

**Example** only: a made-up listing, not generated and not part of any data file. It validates against `Listing` and its location passes the check against `data/locations.json`. The coordinates are illustrative, not from a checked source. Several values are deliberately `"unknown"` or `null`, to show the representation rules: the owner did not say whether there is storage or a mamak, whether the entry date is flexible, or what the arnona is.

```json
{
  "listing_id": "example-001",
  "owner_description": "דירת 3 חדרים שמורה ומוארת בקומה 2, קרוב לבורוכוב. מקלט בבניין. ועד בית 250 ש\"ח. כניסה בינואר.",
  "publication": {
    "created_at": "2026-12-01",
    "status": "active",
    "advertiser_type": "private"
  },
  "location": {
    "city": "givatayim",
    "neighborhood": "בורוכוב",
    "street": "כצנלסון",
    "lat": 32.07,
    "lon": 34.81
  },
  "details": {
    "property_type": "apartment",
    "condition": "maintained",
    "rooms": 3.0,
    "area_sqm": 72,
    "built_area_sqm": 72,
    "floor": 2,
    "total_floors": 4,
    "balcony_sqm": 6,
    "toilets": 1,
    "showers": 1,
    "balconies": 1,
    "parking_spots": 0
  },
  "features": {
    "elevator": "no",
    "storage": "unknown",
    "mamad": "no",
    "mamak": "unknown",
    "building_shelter": "yes",
    "air_conditioning": "yes",
    "bars": "unknown",
    "accessible": "no",
    "sun_boiler": "yes",
    "kosher_kitchen": "unknown",
    "master_suite": "no"
  },
  "entry": {
    "entry_date": "2027-01-15",
    "entry_flexible": "unknown"
  },
  "terms": {
    "pets_allowed": "unknown",
    "roommates_allowed": "yes",
    "long_term": "yes",
    "furnished": "partly"
  },
  "field_costs": {
    "rent_monthly": 7150,
    "vaad": {"status": "extra", "amount": 250, "period_months": 1, "months_of_rent": null, "wording": null},
    "arnona": {"status": "unknown", "amount": null, "period_months": null, "months_of_rent": null, "wording": null},
    "broker_fee": {"status": "none", "amount": null, "period_months": null, "months_of_rent": null, "wording": null},
    "parking": {"status": "none", "amount": null, "period_months": null, "months_of_rent": null, "wording": null}
  }
}
```

---

## 3. Architecture decisions

### 3.1 What the owner said vs what the system concluded: `FieldCosts` and `Costs`

`FieldCosts` holds the cost fields the owner filled. `Costs` holds what the model extracts from the free text. They are stored side by side and never merged silently, so a contradiction between them can be shown instead of decided quietly. Both use the same `CostItem`, and a test checks that every extracted cost has a matching field.

`Costs` is also the schema sent to the model, so a change to it is a change to the model's input and is measured like a prompt change. Parking was therefore added to `FieldCosts` only.

*Rejected:* an optional `Costs` inside `Listing`, filled after extraction. It would mix the owner's facts with the system's conclusions in one object.

### 3.2 Consistency rules in a separate function, not in the schema

Rules like "built area is not larger than total area", "floor is not above the top floor" or "a private advertiser does not charge a broker fee" will live in a separate function with its own tests (planned). The schema accepts any single valid field.

*Why:* the corpus needs some deliberately inconsistent listings, as in real life, and the agent must detect them. A rule enforced in the schema would make such a listing impossible to create.

*Rejected:* Pydantic validators on the schema.

### 3.3 Reference data in files, not in code

| File | Holds | Read by |
|---|---|---|
| `data/locations.json` | city → neighborhood → streets (27 neighborhoods, 73 streets) | `locations.py` |
| `data/price_source.md` | Rent ranges by neighborhood and room group; pricing coefficients and generator rules | `pricing.py` |
| `data/generator_assumptions.md` | Our own assumptions for the listing skeleton: area, floors, features, dates | the generator (planned) |

`pricing.py` parses `price_source.md` directly, so there is one source for prices. A cell it cannot read raises an error that names the row and the room group. `"—"` and `"היצע נדיר"` (rare supply) are valid cells meaning "not produced". The location check sits in `locations.py`, so creating a `Location` (in a test, for example) never depends on a file.

*Rejected:* a JSON copy of the price numbers (simpler code, but two sources that can drift apart); a location check inside `Location`.

### 3.4 Deterministic generator with a seed; the model writes only the text

- All facts, prices and every random choice are made in code, from a random generator seeded once. The seed and the generator version are saved, so the same seed recreates the same corpus.
- The model writes only `owner_description`, at the text stage. It decides no fact, price or field. It gets an instruction per listing: what must appear, what must not, and in what style.
- Spelling noise and abbreviations are planted in code after the model writes, and every change is recorded in the answer sheet.

*Why:* the correct answer is known in advance and does not depend on what the model chose to write.

*Rejected:* asking the model to write with typos. Nobody could tell exactly what it changed, so it could not be recorded or reproduced.

### 3.5 The model reports; code assumes

Example: "ועד בית 180" comes back from the model as `amount: 180` with no period, because "per month" is not written. The assumption that a vaad without a period is monthly is a row in `COST_RULES` (`costs.py`), with a test, and the result is marked as an estimate.

### 3.6 Smaller decisions

| Decision | Rejected | Why |
|---|---|---|
| A closed list of costs with one shape (`CostItem`) | An open dict the model fills | The model could invent keys that no rule in code knows. |
| Three protection fields (`mamad`, `mamak`, `building_shelter`) | One "protection level" field | A listing can state one and say nothing about another. "Only the highest counts" is computed in code. |
| `period_months` and `months_of_rent` as two fields | One field for both | One divides, the other multiplies. |
| Every street belongs to one neighborhood | Streets shared between neighborhoods | A definition for the synthetic data, not a claim about real streets. |

---

## 4. Data pipeline

Solid boxes exist today. Dashed boxes are planned.

```mermaid
flowchart LR
    PS[data/price_source.md]
    LJ[data/locations.json]
    GA[data/generator_assumptions.md]

    PP[pricing.py<br/>parser]
    LP[locations.py<br/>location check]

    GEN[Generator<br/>step 1.2]
    OUT[Listings file<br/>+ answer sheet]
    EXT[Extraction<br/>llm_client.py + Costs]
    COST[costs.py<br/>total monthly cost]
    MEAS[Measurement<br/>results/]

    HT[data/hebrew_test_listings.json<br/>10 hand-written listings]
    HE[data/hebrew_test_expected.json]

    PS --> PP --> GEN
    LJ --> LP --> GEN
    GA --> GEN
    GEN --> OUT --> EXT
    HT --> EXT
    EXT --> COST
    EXT --> MEAS
    HE --> MEAS
    OUT -.-> MEAS

    classDef planned stroke-dasharray: 5 5
    class GEN,OUT planned
```

Today, extraction and measurement run only on the 10 hand-written test listings (`step0_hebrew_test.py`), not on generated ones.

---

## 5. Status

| Part | Status |
|---|---|
| Model call (`llm_client.py`): structured output, retry up to 5 attempts on temporary errors, disk cache, rate limit | Built |
| Hebrew extraction test: 10 hand-written listings, 132 checks | Prompt v2 frozen. Three runs: 132, 130 and 130 of 132. Three known unstable mismatches. Measured on 10 listings only |
| Cost rules (`costs.py`, `COST_RULES`) | Built, unit-tested |
| `Listing` schema and location check | Built, unit-tested |
| Reference data: locations, prices, skeleton assumptions | Written. Locations and prices come from model-generated summaries that were not verified against primary sources |
| Price-source parser and price function (`pricing.py`) | Built, unit-tested (steps 1.2a and 1.2b). Not yet run on a corpus |
| Listing skeleton and answer sheet (`generator.py`) | Built, unit-tested (step 1.2c), in memory only. No corpus saved yet |
| Text noise function and its parameters file (`text_noise.py`, `data/text_noise.md`) | Built, unit-tested on fixed sentences (step 1.2d). Not yet run on a model-written text |
| Street geometry (`streets.py`, `fetch_streets.py`, `data/street_geometry.json`) | Built, unit-tested (steps 1.2e-1 and 1.2e-2). Center lines of all 73 streets from OpenStreetMap (ODbL), fetched by hand in overpass-turbo; checked at load time against `data/locations.json`, a rough area box and the attribution. Wired into the generator (step 1.2e-3): each listing gets a point along its street, from its own rng, rounded to 6 decimals |
| Saving a corpus (`generate_corpus.py`) | Built, unit-tested on temporary directories (step 1.2e-4): `listings.json`, `answers.json`, `manifest.json`, byte-identical for the same inputs. First run saved in `corpus/seed-2126/` (200 listings: Tel Aviv 91, Ramat Gan 57, Givatayim 52), byte-identical on a second run. Skeleton only: no listing text yet |
| What is written where, costs (`text_plan.py`, `data/text_plan.md`) | Built, unit-tested (step 1a). Each cost in a listing gets one of seven states (field only, text only, both matching, both conflicting, not mentioned, vague, negation), from its own rng (`seed:index:plan`). The listing's fields show a cost only in the three field states, otherwise `unknown`; the answer sheet keeps the truth and adds the text plan with the expected answer. `GENERATOR_VERSION` 2; the saved corpus is still version 1. Features (1b) and style (1c) are deferred |
| Text stage, part 2a (`text_stage.py`) | Built, unit-tested: the writer's closed list of facts, the instruction built from the text plan, and the check of a written text (keywords, amounts, wordings, and every number must be allowed; the rent is forbidden in the text). Not yet sent to a model |
| Text stage, part 2b (`text_stage.write_texts`, `generate_text_corpus.py`) | Built, unit-tested with a fake writer: batches of 5, up to 3 attempts per listing with feedback, failed listings left out and listed in the manifest, nothing written until done, a stopped run resumes from the cache. No real run yet |
| Style of the text (`data/text_plan.md` sections 7 to 9, `draw_style`) | Built, unit-tested: length, tone and the facts given to the writer, drawn per listing after the costs from the plan rng and kept in the answer sheet. Only the numbers of the facts given are allowed in the text. A long text gets at least 4 facts. `GENERATOR_VERSION` 4, `WRITER_PROMPT_VERSION` 3. Claims in words are not checked |
| Planted features (`data/text_plan.md` section 10, `draw_planted`) | Built, unit-tested: bright (מוארת), quiet (שקטה) and renovated (משופצת), each yes or unknown per listing, drawn last from the plan rng (renovated only where the condition field says renovated). A yes is in the text at a rate; a word in the text must appear, every other one is forbidden and caught as a whole word. The expected answer is yes only when the word is in the text. The one exception to "no wording from the test listings", approved by the author. `GENERATOR_VERSION` 5, `WRITER_PROMPT_VERSION` 4. Only the exact word form is checked |
| 699 unit tests | Pass, no model calls |
| Cross-field consistency function | Planned |
| Extraction measured on a generated corpus | Planned. No result exists yet |

`lat` and `lon` are required in `Location`. They come from a point drawn along the street's OSM center lines (`data/street_geometry.json`), not from `data/locations.json` (step 1.2e-3). The point has its own rng per listing (`seed:index:point`), so it never moves any other drawn fact. Known limitations: a street's length is the sum of all its OSM ways, so a street drawn as two carriageways counts twice; and the point is drawn along the whole street, also where a long street leaves the listing's neighborhood.

---

## 6. Generator design (step 1.2)

### 6.1 Sub-steps

| Sub-step | What | Status |
|---|---|---|
| 1.2a | Parser for `price_source.md`: rent table and coefficients | Done |
| 1.2b | Pure price function: returns the price and its breakdown | Done |
| 1.2c | Listing skeleton (the true facts) and answer record | Done |
| 1.2d | Text noise function: returns the text and a list of changes | Done |
| 1.2e | Coordinates, then the first run that saves listings and answer sheet | Done: street geometry and the point in the generator (1.2e-1 to 1.2e-3); the corpus saved in `corpus/seed-2126/` (1.2e-4) |

### 6.2 Pipeline

Solid: in the approved plan for step 1.2. Dashed: not built yet: coordinates (1.2e) and the later layers outside step 1.2. The noise function is built (1.2d), but it stays dashed here: it runs only on a text the model wrote, and the text stage is not built.

```mermaid
flowchart TD
    SEED([seed])
    PICK[Pick neighborhood, street<br/>and room group]
    SKEL[Skeleton: the true facts<br/>rooms, area, floor, features, costs]
    COORD[Coordinates<br/>step 1.2e]
    subgraph PRICE [Price]
        direction LR
        DRAW[Draw from the range] --> CLIP[Clip to the range] --> COEF[Apply coefficients] --> ROUND[Round to 50]
    end
    OUTL[Price outliers]
    WRITE[What is written where]
    TEXT[Model writes owner_description]
    NOISE[Noise planted in code]
    OUT[Listing + answer sheet]

    SEED --> PICK --> SKEL --> PRICE
    PICK -.-> COORD
    PRICE --> OUT
    COORD -.-> OUT
    PRICE -.-> OUTL -.-> WRITE -.-> TEXT -.-> NOISE -.-> OUT

    classDef later stroke-dasharray: 5 5
    class COORD,OUTL,WRITE,TEXT,NOISE later
```

In step 1.2, the skeleton holds the truth: every feature is yes or no and every number is known. The later layer "what is written where" decides which facts appear in the fields, which in the text, and which are left unknown. For the four costs it is built (step 1a, after step 1.2): the plan never states a false value, except in the conflict state, where the text carries another amount and the expected answer flags both. In the diagram it stays dashed until it covers the features too. The price breakdown keeps a place for an outlier type, empty in step 1.2.

**What the generator guarantees** (step 1.2c; each line is checked by unit tests in `tests/test_generator.py`):

| Guarantee | How it is checked |
|---|---|
| A listing depends only on `(seed, index)` and the data files | Same pair gives the same listing; listing 150 alone equals listing 150 in a corpus; the same output in two processes with different `PYTHONHASHSEED` |
| Every rule of `generator_assumptions.md` holds in every listing | Checked on each of 500 seeded listings: no "not produced" combination, rooms, property types, areas, floors, elevator, feature dependencies, toilets and showers, balconies, parking, broker fee, dates, no `unknown` |
| Every number can be recomputed from the answer record | Rent from the price breakdown, coefficients from the true features, arnona and vaad from their recorded position in the range |
| Every listing is valid | Passes `Listing` and the location check against the real files; its JSON round-trips unchanged |
| Each share in the file holds where it applies | Conditional rates on 2,000 seeded listings (e.g. mamak among apartments without a mamad), within 4 standard errors set before the run; every group has at least 200 listings |
| No listing can be saved with made-up coordinates | The real point function (`load_street_points`) draws the point along the street's OSM lines and raises for a street it has no lines for; only the rule tests pass a fake one |
| The text is visibly not written yet | `owner_description` holds a fixed marker, `[text stage not run]` |

What it does not guarantee: that the assumptions themselves are realistic (they are our decisions), or that a single seed shows the exact distribution.

### 6.3 Pricing rules

| Rule | Value | Source |
|---|---|---|
| Base price | Normal draw: mean = the cell's average, sigma = a quarter of the range | `price_source.md`, sections 1 and 4 |
| Clip | To the cell's range | section 4 |
| Coefficients | mamad +16%, mamak +8%, shelter +4% (only the highest counts); no elevator on floor 3–4: -14% | section 4 (+16% and -14% are the middle of the source's range; +8% and +4% are our assumptions) |
| Order | Draw, clip, coefficients, round. A final price may fall outside the source range, on purpose | decision |
| Combining coefficients | Multiplied, not added: a mamad and no elevator on floor 3 give 1.16 × 0.86 | decision (the source does not say) |
| Rounding | To the nearest 50; exactly halfway goes up. Exact arithmetic: the base in whole shekels, coefficients as fractions | section 4 |
| Not produced | `"—"` and rare-supply cells; no elevator on floor 5 or higher | section 4 |
| Coefficients use | The true facts, not what is written in the fields | decision |
| Arnona | Placed in the neighborhood's range by built area, linearly between the smallest and largest built areas of the corpus. No noise. Rounded to 10 | range: `price_source.md`, section 2; placement: our decision, no source |
| Vaad | Placed by building: the average of the floor count's position in its range and the elevator (1 or 0), moved by ±10% noise. Only the lower 50% of the neighborhood's range is used, because its upper end looks like towers, which V1 does not produce. Rounded to 10 | range: `price_source.md`, section 2; placement, 50% and 10%: our decision, no source |

The arnona slope is flatter than in reality: in a 650–950 range, an 85 sqm apartment pays about 20% more than a 28 sqm one, where a per-sqm tariff would charge about three times as much. That is the price of staying inside the source's neighborhood range.

### 6.3a Text noise (step 1.2d)

`add_noise(text, rng, params)` returns the noisy text and a list of changes. Each change holds its kind (substitute, delete, double, abbreviation), the whole word before and after, and the position where the new word starts in the noisy text. The parameters are in `data/text_noise.md`, all our decisions with no source.

| Rule | Value |
|---|---|
| Typo rate | 3% per eligible word: one letter replaced, deleted or doubled, never the last letter, never into a final letter |
| Abbreviations | 50% per occurrence, from a closed list: חדרים → חד', קומה → ק', ש"ח → שח |
| Never touched | A word that touches a digit; a protected word, alone or after up to two prefix letters; a word shorter than 3 letters; no typo in a word with a geresh or gershayim |
| Protected words | Cost, negation, inclusion, period and advertiser words, taken from the ten hand-written test listings (a unit test checks each one appears there), plus three forms added by decision |
| rng | Its own per listing, `Random(f"{seed}:{index}:noise")`, so a change in the skeleton does not move the noise |

What the tests guarantee: undoing the recorded changes, last first, gives back the original text exactly (on 200 seeds), so nothing changes that is not recorded. What they do not: the protected list covers the wordings seen in the test listings, not necessarily what the model will write; and a substitution can create a different real word (חדרים → גדרים).

### 6.4 Decisions and what was rejected

| Decision | Rejected |
|---|---|
| Parse `price_source.md` directly, with a test that fails on any unreadable cell | A JSON copy of the numbers |
| Coefficients after clipping | Coefficients before clipping (they would be erased at the top of the range) |
| No apartment without an elevator on floor 5+ | Applying -14% there too (no number for it in the source) |
| Nachalat Yitzhak priced by street: עליית הנוער → old row, תוצרת הארץ → towers row | One row for the whole neighborhood |
| Shinkin street in Givatayim stays in Borochov and is priced by it | Moving the street to the Shinkin neighborhood for the price file's sake |
| Property types in V1: apartment, garden apartment, roof/penthouse, studio (1–1.5 rooms only) | basement, duplex, housing unit (no price coefficient for them) |
| No towers: buildings of 2–8 floors | Taller buildings in tower areas |
| Broker fee: one month of rent, without VAT | One month plus VAT (whether VAT enters the total is still open) |
| Noise never touches numbers or cost words | Letting noise hit them as hard cases (possible later, as a separate change) |
| Noise planted in code after the model writes, every change recorded | Asking the model to write with typos (nobody could tell what it changed) |
| Random non-final letter for a substitution | Hebrew keyboard neighbors (more realistic, but one more assumption with no source) |
| Noise parameters in their own file with their own reader | A section in `generator_assumptions.md` (its reader does not read a table of word pairs) |
| Coordinates in step 1.2e, no download without the author's approval | A temporary made-up point in the real file |
| Outliers and "what is written where" deferred | Everything in step 1.2 |

### 6.5 Limitations

- The rent ranges and the location lists come from model-generated summaries (Google AI Mode and AI Overview), not verified against primary sources. They exist only to make the synthetic data plausible.
- Area and condition do not affect the price.
- No towers, even in rows priced as towers.
- Shinkin street in Givatayim is priced by the Borochov row.
- Every percentage in `generator_assumptions.md` is our own decision, not market data.
