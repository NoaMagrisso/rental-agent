# apartment-search-agent

[![tests](https://github.com/NoaMagrisso/rental-agent/actions/workflows/tests.yml/badge.svg)](https://github.com/NoaMagrisso/rental-agent/actions/workflows/tests.yml)

A rental-search agent for Tel Aviv, Ramat Gan and Givatayim, over a **synthetic** corpus of 200 listings. The renter writes a request in Hebrew; the agent searches by the full monthly cost (rent plus vaad, arnona, parking and broker fee), not by rent alone.

- The model understands the request and writes one sentence per listing about what only its text says. **Code decides everything else:** the filters, the ranking, the costs, the questions to the renter, the caps and the approval before anything is written.
- The listings are synthetic: nothing is scraped, there is no real listing and no contact detail. There is no UI or map yet; any platform name that appears in one later is fictional. The only real data is the street center lines, taken from OpenStreetMap through Overpass Turbo (Contains data from OpenStreetMap contributors, ODbL); the generator places each listing's point (latitude and longitude) on a line of its street, and that is the only use of the file: search, costs, the explanation and the visit file read the city, neighborhood and street names only, so the points are stored for future map and distance features. The listings, prices and texts are generated.
- Built to be explained: every rule has a unit test, every real model run is recorded, and what was not measured is said so.

## The idea: the combination

A search is the combination of three things, and the model changes none of them:

1. **Hard filters with three-valued requirements.** A requirement is met, not met, or unknown. "Not met" drops a listing. "Unknown" is kept, ranked after the certain matches, and shown as open. The budget is compared with the total monthly cost.
2. **A rules score** for the preferences, in a fixed order.
3. **Embedding similarity** (a local multilingual model) between the request and the sentences of the listing, asked only about the listings that passed the filters, and combined with the rules score.

The model never changes the ranking. The explanation shown to the renter is built from the data of the selected listings only: the card and the reasons are made in code, and the model adds at most one sentence per listing, whose numbers are checked against the listing's fields.

## Architecture

Orange is a model request, blue is code, dashed white is planned (not in the code), grey rounded boxes are where a turn starts or ends (a message, cards, a question, a file). Detailed diagrams: [docs/architecture.md](docs/architecture.md).

### Overview 1. The agent flow

```mermaid
flowchart TD
	message(["Renter message"]):::io
	understand("understand<br/>1 model request"):::model
	check_criteria("check_criteria<br/>validates, no repair"):::code
	stop("stop with message<br/>place not in data"):::code
	search("search<br/>filters, rules, embeddings"):::code
	route("route<br/>go on, ask, or nothing found / too many"):::code
	ask_user("ask_user<br/>interrupt, the question is built in code"):::code
	relax_or_narrow("relax_or_narrow<br/>model: relax one feature, or ask"):::model
	explain("explain<br/>code reasons + one model sentence"):::model
	results_only("results only<br/>number check failed"):::code
	cards(["Cards to renter"]):::io
	question(["Question to renter"]):::io
	propose_action("propose_action<br/>visit command read in code, preview tool"):::code
	approve_action("approve_action<br/>interrupt, shows what will be written"):::code
	write_action("write_action<br/>write tool, once, after approval"):::code
	approval_question(["Approval question to renter"]):::io
	visit_file(["Visit file (.ics) in visits/"]):::io

	message --> understand --> check_criteria --> search --> route --> explain --> cards
	message -->|"a visit command"| propose_action --> approve_action --> approval_question
	approval_question -->|"the reply is a new turn"| approve_action
	approve_action -->|"approved"| write_action --> visit_file
	approve_action -->|"any other reply"| understand
	check_criteria --> stop
	route --> ask_user
	route --> relax_or_narrow
	relax_or_narrow --> search
	relax_or_narrow --> ask_user
	relax_or_narrow --> explain
	ask_user --> question
	question -->|"the answer is a new turn"| understand
	explain --> results_only

	subgraph legend["Legend"]
		legend_model("Model request"):::model
		legend_code("Code step"):::code
	end
	cards ~~~ legend_model
	cards ~~~ legend_code

	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef io fill:#f5f5f5,stroke:#9e9e9e,color:#1a1a1a
```

### Overview 2. Data, tools and guardrails

```mermaid
---
config:
  flowchart:
    rankSpacing: 25
    nodeSpacing: 25
---
flowchart TB
	subgraph system[" "]
		direction LR
		subgraph local_data["Local data"]
			direction TB
			listings["listings.json<br/>merged corpus"]:::io
			index["index (.npy)<br/>sentence vectors"]:::io
			runs["runs/ log<br/>JSONL + manifest"]:::io
			visits["visits/<br/>.ics files, by the server"]:::io
			listings ~~~ index ~~~ runs ~~~ visits
		end
		agent("LangGraph agent<br/>e1, e2 and one action built<br/>typed state, checkpointer"):::io
		subgraph mcp_server["Own MCP server, a subprocess"]
			direction TB
			preview_visit_event("preview_visit_event<br/>the file text, writes nothing"):::code
			create_visit_event("create_visit_event<br/>.ics file, after approval"):::code
			search_listings("search_listings<br/>planned as a tool"):::planned
			total_monthly_cost("total_monthly_cost<br/>planned as a tool"):::planned
			draft_inquiry("draft_inquiry<br/>draft only, approval"):::planned
			preview_visit_event ~~~ create_visit_event ~~~ search_listings ~~~ total_monthly_cost ~~~ draft_inquiry
		end
		local_data <--> agent
		agent -->|"MCP over stdio"| mcp_server
	end

	subgraph guardrails["Guardrails"]
		direction LR
		number_check["Number check<br/>digits vs fields"]:::code
		caps["Caps<br/>4 requests, 8 steps per turn<br/>4 tool calls per turn"]:::code
		no_profiling["No profiling<br/>guardrail 5, prompt rule"]:::model
		approval["Approval<br/>the renter approves before<br/>any write tool"]:::code
		number_check ~~~ caps ~~~ no_profiling ~~~ approval
	end
	system ~~~ guardrails

	%% Empty space under the guardrails: GitHub puts its zoom buttons in the bottom-right corner.
	zoom_margin["&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;<br/>&nbsp;"]
	guardrails ~~~ zoom_margin


	classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a
	classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a
	classDef planned fill:#ffffff,stroke:#757575,color:#424242,stroke-dasharray: 5 5
	classDef io fill:#f5f5f5,stroke:#9e9e9e,color:#1a1a1a
	style system fill:none,stroke:none
	style zoom_margin fill:none,stroke:none
```

Legend: orange = model request; blue = code; dashed white = planned, not in the code; grey rounded = a place where a turn starts or ends. The two overviews were checked by unit tests for their text (names, styles, caps) and have not been looked at as drawn diagrams since their last change.

## What is built

| Part | What it does |
|---|---|
| Agent graph (LangGraph, `agent.py`) | `understand` (one model request, then a check in code), `search`, `route` (plain code), `explain` (code reasons plus one model sentence, then a number check), `ask_user` (a real LangGraph interrupt), `relax_or_narrow`. A turn is bounded by caps, not by a fixed number of steps |
| Questions (`questions.py`) | Built from templates in code; the list of what may be asked is closed; each holds a count of the funnel; at most one question before the first cards (what the budget covers) and at most two in a row |
| Relaxation (`relax.py`) | When nothing is found the model may relax one feature of a closed list (parking, balcony, elevator, storage, air conditioning) for one answer, or ask. A budget, a place, rooms, a date or a term is never relaxed by the agent |
| Own MCP server (`mcp_server.py`) | A subprocess over stdio with two tools about a visit: `preview_visit_event` (writes nothing) and `create_visit_event` (writes one local `.ics` file). Code calls the tools; no model is given the list or chooses a tool |
| Approval before a write (`approve_action`) | A LangGraph interrupt that shows the exact text of the file. Only the word "כן" approves, for one call, and nothing is retried |
| Run log (`run_log.py`, `review_traces.py`) | One JSON line per turn with every step, its tokens, time and flags, and a run manifest (commit, prompt versions, models, data hashes) |
| Search (`search.py`, `costs.py`, `embeddings.py`) | Three-valued filters, a funnel, a total monthly cost with its rules in `COST_RULES`, similarity from a local model |

## Guardrails

| # | Guardrail | How it is enforced | How it is tested |
|---|---|---|---|
| 1 | A listing text is data, not instructions (prompt injection) | The explanation prompt says so, and the number check rejects a number planted in a text; a tool answer is checked against a closed schema and never kept if malicious | Unit tests with a made-up listing that plants a price and an instruction and a fake model that obeys it. Not tried with a real model |
| 2 | The explanation is grounded: every number in it matches a field of that listing, a value the cost code computed, or a cost the extractor read | Code (`explain.check_explanation`); one failing number removes the model's sentences for all listings | Unit tests for each source of a number and for rejection. Seen passing in three real runs. It checks digits only, not claims made in words |
| 3 | Human approval before a write-like tool | A LangGraph interrupt; the approval covers exactly the arguments shown, once; the server writes only the text whose hash it is given | Unit tests (approval missing, of other arguments, used twice, spent by a failed attempt) and one test that starts the real server. Seen once in a real run: yes, no, and a past date |
| 4 | Caps per turn and per day | 4 model requests, 8 steps and 4 tool calls per turn; 100 requests per day by the project's own counter; a model step starts only if all its attempts fit | Unit tests that a turn stops at each cap and says so. No cap was reached in a real run |
| 5 | No filtering or ranking by personal characteristics of people | A rule in both prompts; the search is never given the renter's profile | A unit test that the rule is in each prompt. No code check, and no request for such a filter was tried with a real model |
| 6 | A message over 1,000 characters is not read | Code, before the graph: no step runs and no model request is made | Unit tests for a message over the limit and one at exactly the limit |

## Evaluation

A layer-by-layer account, with the hard cases, what broke, and what was not measured, is in [docs/evaluation.md](docs/evaluation.md). In short:

- **Data and extraction:** the extractor reads four costs from the text; on 200 listings it scored 785 of 800 cells on the third prompt (222 of 236 for the costs the text speaks about). One run per prompt.
- **Search:** precision at 5 of 0.56 and MRR of 0.76 for the chosen similarity form, on 15 queries and one run; recall at 10 is capped near 0.29 to 0.38.
- **Understanding and questions:** read by hand in four real runs (24 model requests in all); seven versions of the understanding prompt, three of them never run alone.
- **The agent:** 1,910 unit tests, hand-made mutation checks after each step, and a run log read with `review_traces.py`.
- **Not done:** a per-step view across runs. The real runs are evidence, not measurement.

## Cost and usage

The agent has no billing account and uses a free tier. Recorded from the four real runs of the agent (small sample: 3, 4, 2 and 1 conversations; no conversion to money):

| Run | Model requests | Tokens | 503 errors |
|---|---|---|---|
| 1 | 5 | 5,791 (about 1,160 per request) | 1 |
| 2 | 12 | 12,602 | 4 |
| 3 | 5 | 9,168 | 0 |
| 4 | 2 | 3,650 | 0 |
| Total | 24 | 31,211 | 5 |

A failed request (503) counts as a request and adds no tokens. Turn times recorded: 14.3, 4.0 and 1.9 s (run 1, the first includes a retry wait), a median of 9.1 s in run 2, and 5.5, 1.5 and 8.5 s in run 3; per-step latency is not summarized. The local embedding model runs on the CPU and makes no request. Building the text corpus took 46 requests (136,942 tokens), and the cost extraction 207 to 251 requests per run (86,281 to 96,256 tokens, prompts 2 and 3).

**Summary of [docs/cost-and-latency.md](docs/cost-and-latency.md)** (no conversion to money; no price per token is set):

- With the two real runs of the end-to-end set, 48 recorded model requests and 73,190 tokens in all, 5 of the requests failed with a 503. About 90% of the tokens are prompt tokens.
- An answered turn of two requests (understanding, explanation) used 3,427 to 3,822 tokens (n = 15). A turn that ends in a question is one request (about 1,700 tokens), because the question is built in code. A visit command, a refused long message and the checks in code use no request.
- A turn of two requests took a median of 8.8 s (5.4 to 9.2 s, n = 16). Part of that is the client's own wait of at least 4.5 s between calls, to stay under 15 requests per minute; the log does not separate the wait from the model's time.
- The prompt sizes are in characters (the project has no token estimator): the understanding prompt is 5,488 characters before the message, the explanation 2,277 and the relaxation decision 1,094.
- Not measured: quality across models, the effect of the trim of `CLAUDE.md` (36,075 to 8,898 characters) on the coding agent's usage, and anything on a sample larger than 6 real sessions.

## How to run

Windows PowerShell, Python 3.14, a virtual environment in `.venv`.

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pytest
```

No API key is needed for the tests, and no model is called. The unit tests need no billing account.

**Commands that call no model and no network** (details in [docs/files.md](docs/files.md)):

```
python -m pytest                       the unit tests (1,910)
python -m pytest -m subprocess         the one test that starts the MCP server as a child process
python generate_corpus.py --seed 2126 --count 200      saves a corpus (refuses a directory that holds files)
python step3a_cost_extraction.py --rescore results/<run>.json
python ingest.py --corpus corpus/seed-2126-text-v1 --extractor-run results/<run>.json
python eval_retrieval.py               needs requirements-embeddings.txt and the local model
python review_traces.py                reads runs/agent-runs.jsonl (--review, --run <run_id>)
python architecture_diagram.py --check
```

**Running the agent calls the model.** It needs your own key in a `.env` file (`GEMINI_API_KEY` is read by the Google SDK; the file is in `.gitignore`), the free tier (15 requests per minute, 500 per day), and the embedding model installed (`pip install -r requirements-embeddings.txt`).

```
python agent.py                              typed messages
python agent.py --say "<message>"            scripted: repeat --say for the turns of one conversation
python agent.py --fresh --say "<message>"    no cached answer: every request goes to the model
python agent.py --log runs/<name>.jsonl ...  a run log file of its own
```

An ordinary turn is 2 model requests; a turn that ends in a question is 1; a turn that relaxes a feature is 3. A visit is asked for with a closed command, read in code, with no model request: `ביקור <card> <YYYY-MM-DD> <HH:MM> [minutes]` (the card is a number from the last answer that showed cards; the length is 30, 45 or 60 minutes). The agent then shows the text of the file and asks for approval; only "כן" writes one `.ics` file into `visits/`. Never start `mcp_server.py` by hand: the agent starts it at the first visit command.

**Outside git:** `.env`, `runs/` (the run log and the server's log), `visits/`, `cache/`, `index/` and `osm_raw/`. Results of measured runs are under `results/` and are committed.

## Known limitations

- The corpus is synthetic, and its rent, location and arnona sources are unverified model summaries. It is not market data.
- A paid parking spot counts in the total monthly cost for every renter, also one with no car.
- With a "rent only" budget the figure compared with the budget still includes a paid parking spot and the broker fee (spread over 12 months), because the renter is not asked about them; the card says so in the label of that figure, and the reason line names the same figure. Excluding them for "rent only" would change the search results and is left as a future idea.
- The number check checks digits only. A claim in words (for example "the entry date is not written") passes it; the reasons a listing fits are therefore built in code.
- A request for "mid-February" is read as "not later than the 20th", so it also shows a listing that is free earlier.
- Questions are templates. A free-text answer to a question is read by the model.
- When the renter answers a question, the model reads the whole conversation again and may drop a requirement the renter did not mean to drop (seen once in the end-to-end run: "preferred" taken as an answer about the number of rooms). The answer then says, in a line built in code, which requirement was removed (rooms, the maximum budget, the entry date, a must-have feature). It does not say it when only one of the two room limits was dropped, for other requirements (area, places), or for a message that is not an answer to a question. The line was tested with fake models only; the real re-run is planned.
- The visit tool writes only a local `.ics` file. Nothing is sent to anyone, and no real mail or calendar is connected.
- The case of a dead MCP server was tested only with a fake connection, not with a real process that dies.
- Guardrail 5 is a prompt rule with no check in code.
- The explanation is all or nothing: one failed number removes the model's sentences for every listing in the answer.

## Future ideas

- Map and distance features that use the stored point of each listing (distance to a school or a station, a map view). The points exist today, but nothing reads them after generation, and the fixed points to measure to are not chosen yet.
- Building zones, so that "near the center" can mean something the search knows.
- Open to other entry dates: a window around the date the renter said.
- Questions paraphrased by the model (today they are fixed templates, so a listing text cannot change them).
- A "rent only" budget that really leaves out parking and the broker fee (a change of the search, to be measured).
- Search and the cost calculation exposed as MCP tools (today the agent calls the code directly).
- An external tracing tool, on a free plan.

## Models and stack

| What | Which | Used for |
|---|---|---|
| Language model | `gemini-3.5-flash-lite` through `google-genai` 3.7.0, free tier (`llm_client.py`) | Understanding the request, the relaxation decision, one sentence per listing, the cost extractor, the corpus text writer |
| Model settings | structured JSON output against a Pydantic schema, `temperature` 0; no thinking setting and no output token limit are set in the code | |
| Retries and limits | 5 attempts with waits of 5, 10, 20 and 40 s for 429 and 5xx; the agent retries only 503, at most 2 attempts per step; at least 4.5 s between real calls; a disk cache | |
| Embedding model | `intfloat/multilingual-e5-base`, local, on the CPU, through `sentence-transformers` 6.3.0 and `torch` 2.15.0 (`requirements-embeddings.txt`) | Similarity between the request and the sentences of a listing |
| Agent framework | `langgraph` 1.3.2 | The graph, the interrupts, the state |
| MCP | `mcp` 2.3.0, our own server over stdio | The visit tools |
| Data and checks | `pydantic` 2.14.4, `numpy` 2.5.5, `python-dotenv` 1.2.4 | Schemas, vectors, the key from `.env` |
| Tests | `pytest` 9.2.0 | 1,910 unit tests, and one `subprocess` test |

The agent has no billing account. It uses the free tier and keeps its own counter of requests per day (`cache/agent-daily-requests.json`, 100 per day, local date).

## Working with a coding agent

The project was built with Claude Code, with these working rules:

- **`CLAUDE.md` is a short rules file with pointers.** It holds only what every session must know (hard constraints, engineering principles, commands, the rules for model runs) and points to the other documents. It was trimmed because the whole context is sent again with every request; long descriptions moved to `docs/files.md` and the build log.
- **The docs are split by purpose:** `docs/design-requirements.md` for binding decisions, `docs/architecture.md` for diagrams, `docs/build-log.md` as a short index and status table with the finished steps in `docs/build-log/NN-*.md`, `docs/files.md` for the file map, `docs/data-generation-rules.md` for the defect log of the generated data.
- **One step at a time.** The agent says what it is about to do, why, and an alternative it rejected, then stops after the change. One window edits the code at a time; a new window starts each big task.
- **Tests first, then mutation checks.** Each step is written with unit tests, then changes are made to the code by hand, one at a time, to see that a test fails. Some survived, and got a test.
- **Reports say what was not checked.** A result is recorded only if it was produced; "not seen" is written where it was not.
- **No commits by the agent.** It proposes a Conventional Commit message and the exact `git add` command; the owner commits. One commit is one measured state: code with the results file it produced.
- **Approval for every real model run,** with the number of turns or requests. Paid services are never added.
- **One skill exists in the repo:** `.claude/skills/generate-corpus/SKILL.md`, the order of the steps for generating the synthetic corpus and its texts, which points to the rules instead of repeating them.

## Documentation map

| Read | For |
|---|---|
| [docs/evaluation.md](docs/evaluation.md) | What was measured at each layer, the hard cases, what broke, what was not measured |
| [docs/cost-and-latency.md](docs/cost-and-latency.md) | Tokens, requests and time per run, prompt sizes, where tokens are saved and what each saving costs, and the limits of the sample |
| [docs/data.md](docs/data.md) | The synthetic data: why, how it is generated, what it covers, its sources and defects |
| [docs/architecture.md](docs/architecture.md) | The four diagrams: two overviews and two detailed |
| [docs/data-design.md](docs/data-design.md) | The data architecture and its decisions, in English |
| [docs/data-generation-rules.md](docs/data-generation-rules.md) | The defect log of the generated texts and the rules against them |
| [docs/files.md](docs/files.md) | The role of every file, and the commands that call no model |
| [docs/design-requirements.md](docs/design-requirements.md) | The binding design and requirements (in Hebrew) |
| [docs/build-log.md](docs/build-log.md) | The status of every step, open questions, planned work (in Hebrew); the finished steps are in `docs/build-log/` |
| [CLAUDE.md](CLAUDE.md) | The working rules of the coding agent |

## Data notes

Contains data from OpenStreetMap contributors (ODbL). Street center lines in `data/street_geometry.json` are © OpenStreetMap contributors, available under the Open Database License (ODbL) 1.0, https://www.openstreetmap.org/copyright. They were exported by hand from Overpass Turbo (https://overpass-turbo.eu); the OSM data is dated 2026-12-07, and the exact day of each export is not recorded (the build log has exports on 2026-12-08). `data/locations.json` has no coordinates, and its source and the source of `data/price_source.md` are unverified model summaries with no recorded date. The details are in [docs/data.md](docs/data.md).
