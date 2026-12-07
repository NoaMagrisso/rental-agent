# rental-agent

An apartment-search agent for rentals in Tel Aviv, Ramat Gan and Givatayim. The renter describes what they want in their own words, and the agent searches listings by the full monthly cost (rent plus the costs that come on top of it), not by rent alone.

This is a portfolio project in an early stage. The agent itself does not exist yet: what is built so far is the data layer and the cost extraction it will rest on.

## Principles

- What must be correct is done in code, with unit tests. What needs language understanding is done by the LLM.
- The model reports only what a listing says. Every assumption lives in code, has a test, and is shown to the renter as an estimate.
- Unknown stays unknown: never guessed, in code or in a prompt.

## Status

| Part | Status |
|---|---|
| Model access (`llm_client.py`): structured output, retry, disk cache, rate limit | Built |
| Cost rules (`costs.py`) | Built, unit-tested |
| `Listing` schema (`schemas.py`) and location check (`locations.py`) | Built, unit-tested |
| Price-source parser and price function (`pricing.py`) | Built, unit-tested |
| Synthetic listing generator | In progress: parsers, price function, and listing skeleton with answer sheet built (in memory), a text noise function tested on fixed sentences, and a point for each listing along its street, from OSM street geometry checked against the locations file. A first corpus of 200 listings is saved in `corpus/seed-2126/` (skeleton only: the listing text is not written yet) |
| Search, ranking, the agent itself | Not started |

**What has been measured:** cost extraction (Gemini 3.5 Flash Lite, prompt v2) on 10 hand-written Hebrew listings, 132 checks per run. Three runs scored 132, 130 and 130. The mismatches change between runs, and the prompt was written after seeing the errors, so this shows the model follows the rules, not that it generalizes. Extraction has not been measured on a generated corpus yet. Every run is saved under `results/`.

479 unit tests pass, with no model calls and no network.

## Data

- **All listings are synthetic.** Nothing is scraped from any website.
- **The price and location files are unverified estimates.** `data/price_source.md` (rent by neighborhood and room count) and `data/locations.json` (neighborhoods and streets) come from model-generated summaries and were not checked against primary sources. They exist only to make the synthetic listings plausible; they are not market data.
- `data/generator_assumptions.md` holds our own assumptions for the generator (area, floors, features). Also not market data.
- **Street geometry is from OpenStreetMap.** `data/street_geometry.json` holds the center lines of our streets. © OpenStreetMap contributors, available under the Open Database License (ODbL) 1.0, https://www.openstreetmap.org/copyright. The data is from 2026-12-07; it was fetched by hand in overpass-turbo. The queries and the approved name aliases are recorded inside the file.

## Documents

- [docs/data-design.md](docs/data-design.md): the data architecture, the decisions and what was rejected, with diagrams of the listing structure and the pipelines. Start here.
- [docs/build-log.md](docs/build-log.md): the build log, step by step (in Hebrew).
- [docs/design-requirements.md](docs/design-requirements.md): the product design and requirements (in Hebrew). Section 7.1 is partly out of date; the build log lists what changed.

## Running the unit tests

Python 3.14 was used.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest
```

No API key is needed and no model is called. `pytest.ini` limits pytest to the `tests/` folder, so the unit tests need only `pydantic` and `pytest`; `python-dotenv` and `google-genai` in `requirements.txt` are for the model client.

The extraction test (`step0_hebrew_test.py`) calls the model and needs your own API key; it is not covered here.
