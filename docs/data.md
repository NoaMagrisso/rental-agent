# The synthetic data

Where the listings come from, how they are made, what they cover and what is wrong with them. Every fact here is taken from the repo; the file it comes from is named next to it. Where the repo does not record something, this page says **not recorded**.

Related: [docs/data-design.md](data-design.md) (the data architecture and the decisions), [docs/data-generation-rules.md](data-generation-rules.md) (the defect log of the generated texts), [docs/evaluation.md](evaluation.md) (how the data and the layers on top of it were checked).

## 1. Why synthetic

- **No real listings.** The project does not scrape any website (`README.md`, `docs/data-design.md`). The design document records why: scraping a listing board is the same action under the platform's terms of use whether a script or an agent does it, and the board that was checked on 2026-11-18 blocks automated access to single listing pages; the terms of use themselves were not read (`docs/design-requirements.md`, section 5, scope exclusions).
- **No contact details.** No phone number or email address is generated, and there is no field for one: a generated number could belong to a real person, and no message must reach one (`docs/design-requirements.md`, 9.2; `docs/data-generation-rules.md`, decisions of 2026-12-10).
- **Reproducible.** Every fact, price and random choice is made in code from a seeded random generator. The same seed and the same data files give the same corpus, byte for byte; the seed, the `GENERATOR_VERSION` and the sha256 of the data files are saved in the corpus manifest (`docs/data-design.md` 3.4 and 6.2, `corpus/seed-2126/manifest.json`). The reference date of the generator is fixed to 2026-12-07, not today's date, so that the same seed does not change with the calendar (`data/generator_assumptions.md`, section 12).
- **Plausible, not a market sample.** The goal of the corpus is coverage and plausibility, not the real distribution of the market (`docs/design-requirements.md`, section 7).

There is no UI or map in this repo yet. Any platform name that appears in a future UI or map is fictional.

## 2. How the listings are generated

The pipeline for one listing (`docs/data-design.md` 3.4 and 6.2):

1. A seed and an index give one random generator per listing (`generator.py`: `random.Random(f"{seed}:{index}")`). A separate generator is used for the point (`:point`), for the text plan (`:plan`) and for the noise (`:noise`), so that adding a draw to one does not move the others. A listing depends only on (seed, index) and the data files.
2. Code picks a neighborhood, a street and a room group, and builds the skeleton: the true facts (rooms, area, floor, features, costs). The skeleton has no "unknown": the truth is complete, and the fields shown to the model are made from it later.
3. Code prices it: a draw from the range of the neighborhood and room group, clipped to the range, multiplied by coefficients, rounded to 50.
4. Code draws a point on the street (section 6).
5. Code draws a text plan, "what is written where" (section 3).
6. The model writes only the free text of the owner (`owner_description`). It decides no fact, price or field. A check in code (`check_text`) accepts or rejects the text against the plan, with retries.
7. Output: the listing (what the model and the agent see), and an answer sheet (what is true; only test code reads it).

Versions today: `GENERATOR_VERSION` is 6 (`generator.py`) and `WRITER_PROMPT_VERSION` is 6 (`text_stage.py`). The saved corpora were made earlier:

| Corpus | What it is | Generator version | Writer prompt |
|---|---|---|---|
| `corpus/seed-2126/` | 200 listings, skeleton only (no written text) | 1 | none |
| `corpus/seed-2126-text-v1/` | 200 listings with model-written text, frozen. The corpus of every measurement in [evaluation.md](evaluation.md) | 5 | 4 |

The versions 6 of the generator and the writer prompt have not produced a corpus yet (`docs/data-generation-rules.md`). The corpus v1 is not regenerated to fix a defect: a fix applies to the next corpus.

### Parameters

All of these are decisions of the project with no market source, except where a range is said to come from `data/price_source.md`, which is itself an unverified model-generated summary (section 5).

**Place** (`data/generator_assumptions.md`, section 1). The neighborhood is drawn uniformly over the 27 neighborhoods, the street uniformly within it. About 44% of the listings are in Tel Aviv. In the corpus v1: Tel Aviv 91, Ramat Gan 57, Givatayim 52.

**Rooms and type** (sections 2 and 3). The room group is drawn uniformly over the groups that have a price. In the groups 1 to 4 a whole number of rooms is drawn 70% of the time and a half room 30%. The group "5+" is 5, 5.5 or 6. Property type: apartment 85% (90% where a studio is not possible), garden apartment 5%, roof or penthouse 5%, studio or loft 5% (1 to 1.5 rooms only). Basement, duplex and housing unit are not produced.

**Area** (section 4), built square meters by rooms: 1 room 28-38, 2 rooms 45-58, 3 rooms 65-82, 4 rooms 85-105, 5 rooms 110-135, 6 rooms 130-160; a garden apartment adds 20-60, a roof apartment 15-50. The only anchor in the sources is about 75 sqm for three rooms.

**Building** (section 5). 2 to 8 floors (no towers, no basement). The floor is uniform from 0 to the top; a garden apartment is on floor 0, a roof apartment on the top floor. Elevator: always from 5 floors, 40% for 3 to 4 floors, none for 2 floors.

**Other features** (sections 6 to 9). Safe room (mamad) 35%, floor safe room (mamak) 10% (only without a mamad), building shelter 50%. Air conditioning 85%, solar boiler 70%, window bars 40%, storage 30%, kosher kitchen 20%, accessible 20% (elevator only), master suite 30% (3 rooms or more). Condition: new from the builder 5%, new and lived in 10%, renovated 30%, maintained 45%, needs renovation 10%. Balconies 0, 1 or 2 at 30, 55 and 15%, 4 to 12 sqm each. Parking spots 0, 1 or 2 at 60, 35 and 5%.

**Advertiser and dates** (sections 11 and 12). Private owner 70%, broker office 30%. A private owner charges no fee; a broker office charges one month of rent 80% of the time (VAT not included) and nothing 20%. Created 0 to 60 days before the reference date, active 90%, entry 0 to 90 days after it. Flexible entry, pets and roommates 50% each, long term 80%, furnished: unfurnished 50%, partly 35%, fully 15%.

**Rent** (`data/price_source.md`, sections 1 and 4). One table per city: a row per neighborhood, a column per room group (1-1.5, 2-2.5, 3-3.5, 4-4.5, 5+), and in each cell a range with an average, for example Lev Tel Aviv, 3-3.5 rooms: 9,800-16,000 (average 12,200). A cell with "—" or "היצע נדיר" (rare supply) means that the combination is not produced. The draw is normal with the average of the cell as mean and a quarter of the range as the standard deviation, clipped to the range, then multiplied by coefficients, then rounded to the nearest 50. The final price may fall outside the source range, on purpose. Coefficients: safe room +16%, floor safe room +8%, building shelter +4% (only the highest protection counts), no elevator on floor 3 to 4: -14%. Area and condition do not change the price (`docs/data-design.md` 6.5). Nachalat Yitzhak is priced by street (two rows); Shinkin street is priced by the Borochov row.

**Arnona, vaad and parking** (`data/generator_assumptions.md`, section 10). Arnona is monthly and placed in the range of the neighborhood by built area, linearly, with no noise, rounded to 10; the slope is flatter than reality. Vaad is placed by the building (floors and elevator) with 10% noise, using only the lower half of the range of the neighborhood, rounded to 10. Parking, when a spot exists, is included 50% of the time and extra 50%; the extra range is 700-1,300 per month for all spots, written for Tel Aviv and part of Givatayim, and it may be too high for Ramat Gan.

### The free text and the defects planted on purpose

The reason (`data/text_plan.md`, introduction): real listings show their costs sometimes in a field, sometimes only in the text, sometimes vaguely or in conflict. A search by total monthly cost has to cope with all of these, so the corpus contains all of them, at known rates, with the true answer saved in the answer sheet.

**Seven states of a cost** (vaad, arnona, parking, broker fee; `data/text_plan.md`, section 1):

| State | Rate | What the field shows | What the text says |
|---|---|---|---|
| field only | 52% | the cost | nothing about it |
| text only | 15% | unknown | the cost |
| both match | 9% | the cost | the same amount |
| both conflict | 6% | the true amount | another amount |
| not mentioned | 6% | unknown | nothing |
| vague | 6% | unknown | a wording with no number |
| negation | 6% | unknown | "not included", "paid separately" |

The states allowed depend on the true status of the cost, and the rates are rescaled over the allowed states. Rent is always in its field. A conflict is an amount at least 20% away (factor 1.2-1.5 up, 0.5-0.8 down, a gap of at least 50), because 5% would read as rounding. There is no broker-fee conflict in V1. Vague wordings have no number and a few forms per cost (`data/text_plan.md`, section 3); a vague vaad or arnona is expected to be read as "a charge with no amount", never as zero.

**Style** (sections 7 to 9). Length: very short 25% (1-2 sentences), medium 50% (3-5), long 25% (6 or more). The facts mentioned: city and rooms always; neighborhood 60%, street 50%, floor 50%, area 60%, features 50%, furnished 30%. Tone: matter of fact 30%, warm 20%, enthusiastic 20%, terse 15%, broker 15% (broker only for broker offices).

**Planted features** (section 10). Three single words that exist only in the text: bright (מוארת), quiet (שקטה), renovated (משופצת). They give the retrieval measurement a ground truth. A feature that is true but not written must not appear in the text.

**Noise.** Spelling mistakes (3% of the words that qualify) and abbreviations (50% of the occurrences, from a closed list) with every change recorded, and no change to a word with a digit or to the protected words (`data/text_noise.md`). It is built and unit-tested, but **it is not applied to any saved corpus**: `add_noise` is called only from its own tests, and `docs/data-design.md` says it was not yet run on a model-written text. The corpus v1 has no planted typos.

## 3. What is covered

`data/locations.json`: 3 cities, 27 neighborhoods, 73 streets.

| City | Neighborhoods | Streets |
|---|---|---|
| Tel Aviv | 12 | 36 |
| Ramat Gan | 9 | 23 |
| Givatayim | 6 | 14 |

Tel Aviv: Lev Tel Aviv, the Old North, the New North, Neve Tzedek, Kerem HaTeimanim, Florentin, Yad Eliyahu, Nachalat Yitzhak, Ramat HaHayal, Bavli, Ramat Aviv, Jaffa. Givatayim: Borochov, Shinkin, Arlozorov, Rambam, Kiryat Yosef, HaHistadrut. Ramat Gan: the Bursa area, Lev HaIr, Nachlat Ganim, Tel Yehuda, Negba, Marom Neve, Ramat Chen, Ramat Amidar, Kiryat Krinitzi.

**Not covered:**

- Any other city. In the first real run of the agent a request for Haifa was answered with "the place is not in the data" and no search (`docs/build-log/13-steps-3.4-3.6.md`).
- Buildings above 8 floors (no towers), basements, duplexes, housing units, and an apartment on floor 5 or above with no elevator.
- Some combinations of a neighborhood and room count that the price source marks as rare (for example one room in Ramat Chen, five rooms in Florentin; `data/price_source.md`, section 4).
- A street belongs to exactly one neighborhood. That is a definition of the synthetic data, not a claim about reality (`docs/build-log/02-step-1.1-listing.md`).

## 4. The user-side reasons behind the choices

- **The price on a listing is not the cost of living there.** A rent that includes vaad lets the ceiling stretch; a broker fee means the ceiling should be lower. Vaad, arnona and extras are often written only in the free text or not at all, so a search by total cost cannot rely on fields (`docs/design-requirements.md`, section 1.1). The corpus therefore hides costs in the text on purpose, in the states above.
- **The renter does not think of everything in advance.** A search form does not ask about vaad and a broker fee, so they are not counted until it is too late (`docs/design-requirements.md`, section 1.1, principle 5).
- **A word in the text is not a status.** "ועד" or "חניה" in a text does not mean "included" or "yes": "לא כולל ועד" and "חניה בתוספת תשלום" are in the data to test exactly that.
- **Unknown is never assumed.** A vaad with no stated amount is a charge with no amount, never zero. The total is then shown as "at least", and arnona is shown next to the price and not compared with the ceiling unless the renter says the budget covers it.
- **That is why the budget question exists.** Whether the renter's budget covers vaad, arnona, both or rent only changes which listings are found, so the agent asks it once, in code, with a count of the listings that the answer would add (`questions.py`; CLAUDE.md, engineering principles).
- **Broker fee** is decided from the type of the advertiser in code (`merge_costs.py`); a private owner has no fee.

The repo records no statistic of how many real listings hide costs; the claim above is qualitative.

## 5. Where the sources come from

| File | What it holds | Source as recorded |
|---|---|---|
| `data/locations.json` | cities, neighborhoods, streets (names only). No coordinates: they are in `data/street_geometry.json`, see below. Created 2026-12-07 (commit `d49e00d`) | "Google AI Overview, a summary generated by a model from the pages of the municipalities. It was not checked against the pages. Reviewed by hand by the developer and looked plausible. Not checked street by street against a map or a municipal site" (`docs/build-log/02-step-1.1-listing.md`) |
| `data/price_source.md` | rent by neighborhood and room group, arnona and vaad ranges | "Google AI Mode (an AI-generated answer from a Google search), pasted as received. The figures are model estimates. Not verified". The answer claims to rely on public price sites and statistics bodies; that is the model's own claim and was not checked. No listing content from those sites is copied into the project. **Date of the answer: not recorded** (the file was first committed on 2026-12-07, so the answer is not later than that day; no earlier date is written anywhere) |
| `data/generator_assumptions.md` | the rates and ranges of sections 1 to 12 | our own decisions, not market data |
| `data/street_geometry.json` | street center lines | OpenStreetMap, see below |

### Coordinates

`data/locations.json` has no coordinates. The point of a listing (latitude and longitude) is drawn along the center lines of its street in `data/street_geometry.json`:

- **Source:** OpenStreetMap, through the Overpass API, run by hand in Overpass Turbo (https://overpass-turbo.eu), a web interface for querying OpenStreetMap data. A query was pasted there and the result was exported as "raw data directly from Overpass API"; the export was read by `fetch_streets.py --from-files` and written to `data/street_geometry.json`, not to `locations.json`. The raw exports (`osm_raw/`) are not in git. How the result was looked at in the site (on the map, as a table or as JSON) is **not recorded**.
- **Attribution:** Contains data from OpenStreetMap contributors (ODbL).
- **Why this tool:** the first plan was a script that calls the Overpass API directly. Two runs of it failed (HTTP 502; the public server answered "at capacity" and said it is meant for tools a person operates), so the exports were made by hand in Overpass Turbo (`docs/build-log/03-step-1.2-generator.md`, "השליפה מ-OSM"). A reason beyond that, such as a comparison with other tools, is **not recorded**.
- **Date:** `fetched_at` in the file is 2026-12-07, and the build log says it is the timestamp of the OSM data (`osm3s.timestamp_osm_base`), not the day of the export; the build log says it stayed 2026-12-07 after the second export because the OSM stamp is in UTC. The exports that made the file were run in Overpass Turbo on 2026-12-08 (the build log); the exact day and time of each export is **not recorded**.
- **Query:** recorded. The query text of each city, as run, is in the `queries` field of `data/street_geometry.json`.
- **Terms:** Open Database License (ODbL) 1.0; attribution "© OpenStreetMap contributors", https://www.openstreetmap.org/copyright. The attribution is checked by `streets.check_street_geometry`.
- **Extraction:** Overpass queries by area name and street name, for the highway types trunk, primary, secondary, tertiary, unclassified, residential, living street and pedestrian. The queries as run, and the approved aliases between a street name in `locations.json` and its name in OSM (approved 2026-12-08), are saved inside the file. 73 of 73 streets were found (63 in the first export, 71 in the second after more aliases, and 73 after the double-yod spelling of Shinkin was found; `docs/build-log/03-step-1.2-generator.md`).
- **What is real and what is generated:** only the street lines are taken from OpenStreetMap. There are no coordinates for a neighborhood. The listings, the prices and the texts are generated.
- **The draw:** a point uniformly by length along the lines of the street, with a generator of its own per listing, rounded to 6 decimals. A check refuses a file where a street has no lines, a point is outside a rough box of the three cities, or the attribution differs. No listing is saved with a made-up point.
- **Known limits:** the length of a street is the sum of all its OSM ways, so a street drawn as two carriageways is twice as likely; and a point may fall on a part of a long street that is outside the neighborhood of the listing.
- **What reads the file:** only `generator.py` (`load_street_points`, through `streets.check_street_geometry` and `streets.point_on_street`), when a corpus is made. The point is saved in the listing (`location.lat`, `location.lon`), but after that nothing reads it: `search.py`, `costs.py`, `explain.py`, the agent and the visit file use the city, neighborhood and street names only. The points are stored for future map and distance features (see Future ideas in the README).
- **Fixed points for a distance tool** (a school, a station) are not built: which points, and the source of their coordinates, were postponed (`docs/design-requirements.md`, 9.2). No coordinates are invented.

## 6. What the generator still gets wrong

The defect log is [data-generation-rules.md](data-generation-rules.md): 14 defects found by reading 20 texts of the corpus v1 and counting each one over all 200 with a read-only script. The status of each:

| Status | Defects |
|---|---|
| Fixed and enforced in code (6) | a1 "1 חדרים" (19 of 200), a2 floors called "בניינים" (2), b1 an elevator in a building of 2 floors (6, in 3 of them the text mentions it), d1 a claim about the price (3), d2 a filler sentence (5), d3 the same place written twice (10) |
| A rule in the writer prompt only, not run yet (2) | c1 the owner's voice in a broker-office listing (17 warm broker listings), g1 a warm tone that is only the first person |
| Open (6) | e1 a high vaad for a small apartment (vaad is not tied to the area); g2 an example phrase copied word for word (34 of 200); h1 a forbidden planted word in another form (not seen); h2 a planted word forced into a sentence where its form is wrong (3); i1 a silent broker fee written as "ללא תיווך" (1); i2 a status not said in the text (1 of 10) |

Other limits:

- The corpus v1 is frozen with its known defects. The fixes of the generator version 6 and the writer prompt 6 have not been run, so no corpus without them exists.
- `check_text` reads fixed patterns only. A false claim made in words, and the voice of the owner, are not checked in code.
- The writer and the reader of the text (the cost extractor) are the same model family, so the extraction numbers may be optimistic ([evaluation.md](evaluation.md), layer a).
- The rent, location and arnona sources are unverified model summaries. The corpus is not a sample of the market.
- Few wordings exist per cost, so the score on vague and negated costs may be higher than on real listings.

## 7. Not recorded in the repo

These are not written anywhere in the repo, so this page does not state them:

- The name or address of the site or pages from which the Google summary of `data/locations.json` took the list of neighborhoods and streets, and the date it was produced.
- The date on which the Google AI Mode answer of `data/price_source.md` was obtained. Not written inside `data/price_source.md` either, because that file is hashed in the manifests of the two saved corpora and a change to it would no longer match them.
- The exact day and time of each Overpass Turbo export, how the result was viewed in the site (map, table or JSON), and any reason for choosing Overpass Turbo beyond the two failed runs of the script.
- A statistic of how often real listings hide costs.
