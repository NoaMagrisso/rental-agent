# rental-agent: working rules

An apartment-search agent for rentals in the Tel Aviv area. It is a portfolio project: the owner, Noa, must be able to explain every decision in a job interview. Working code that she cannot explain is a failure.

The history of what was built and why is in `docs/build-log.md`. Read it at the start of a session before proposing anything.

Read `docs/data-generation-rules.md` before touching the generator, the writer prompt, `data/text_plan.md` or `check_text`, and add every new defect found in a review to it.

## How we work

- Chat with Noa in Hebrew. Keep technical terms in English (prompt, schema, cache, retry).
- Code, comments, file names and commit messages are in English.
- Small steps. One change at a time, then stop.
- Before each step, say what you are about to do, why, and one alternative you rejected.
- Simplest solution first. No abstraction, option or dependency that today's step does not need.
- When Noa pushes back with a reason, weigh the reason. Do not defend a previous answer for its own sake.
- When you made the mistake, say so plainly.

## Git

- Noa runs every `git commit` and `git push` herself. Never commit or push.
- Propose a Conventional Commit message (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`) and the exact `git add` command.
- Add files by name. Never `git add .` or `git add -A`.
- One commit is one measured state: code together with the results file it produced.
- Before proposing a commit, run `git status` and check that `.env` is not listed.

## Hard constraints

- Budget is zero. No payment method is connected to any service. Never add a paid service, a paid tier, or anything that can create a charge.
- The API key lives only in `.env`. Never print it, copy it, or put it in code, logs, docs or git.
- No scraping of listings from other websites. All listings are synthetic.
- Do not use code, names or interfaces from any of Noa's past workplaces.

## Engineering principles

- What must be correct is done in code, with unit tests. What needs language understanding is done by the LLM.
- The model reports only what the listing says. Every assumption lives in code (`COST_RULES` in `costs.py`), has a test, and is shown to the renter as an estimate.
- Unknown stays unknown. Never guess, in code or in a prompt.
- Do not put examples from the test listings into a prompt. Prompt rules are general.
- A change to the schema is a change to the model's input. Measure it like a prompt change.
- Change one thing between two model runs, so a change in the score has one possible cause.
- One run proves little. A systematic error (same wrong answer every run) is fixed with guidance to the model. An unstable error (changes between runs) is measured over several runs before any wording is touched.
- A mismatch is not always the model's error. Read it against the listing text before changing the prompt or the answer sheet.

## Running things

Windows, PowerShell, virtual environment in `.venv`.

```
python -m pytest                       unit tests, no model calls
python step0_hebrew_test.py            Hebrew extraction test, uses the cache when possible
python step0_hebrew_test.py --fresh    same test, every listing is sent to the model again
python generate_corpus.py --seed 2126 --count 200    saves a corpus to corpus/seed-2126/, no model, no network
```

- `python generate_text_corpus.py` calls the model (one request per batch of 5, plus retries). Never run it without Noa's explicit approval for that run, with the count and the tag she approved.
- `python step3a_cost_extraction.py` calls the model (200 requests, one per listing of `corpus/seed-2126-text-v1/`). Never run it without Noa's explicit approval. Up to 3 attempts per listing, a retry only on 503, any other error stops the run, a hard cap of 350 requests across resumes (`cache/step3a-extractor-<version>-progress.json`). A resume is part of the same approved run.
- `python step3a_cost_extraction.py --rescore results/<run>.json` scores a saved run again with the current scoring rule. No model, no network.
- `python ingest.py --corpus corpus/seed-2126-text-v1 --extractor-run results/<run>.json` joins the corpus with a saved extractor run and writes `ingested/seed-2126-text-v1/`. No model, no network. It replaces the files there; they are derived, and byte-identical for the same inputs.
- `python eval_retrieval.py` measures the similarity search against the planted words and writes a JSON and a markdown report to `results/`. It loads the local embedding model (multilingual-e5-base, from the Hugging Face cache, `local_files_only`), builds `index/` if it is missing, and sends nothing to the language model or the network. It needs `pip install -r requirements-embeddings.txt`. With `--neutral-query דירה` it measures every variant twice in the same run, without and with the neutral-query subtraction, and adds a comparison to the report. Precision and recall are measured at 3, 5 and 10. Every result opens with a run manifest (`run_manifest.py`: the commit, uncommitted files, the configuration, the previous result and what changed since it), keeps for every query the first 10 listings with their scores and matched sentences, and its markdown report ends with a sample for review by eye (3 queries, the first 3 listings of each, with the whole text).
- `python review_traces.py` reads the agent's run log (`runs/agent-runs.jsonl`, or a path): a summary, `--review` for the runs that need a look, `--run <run_id>` for one run step by step, with its run manifest. No model, no network.
- `python agent.py` calls the model: the agent, stage e1 (`--say "<message>"`, repeated for the turns of one conversation, or typed messages). Never run it without Noa's explicit approval for that run, with the number of turns she approved. An ordinary turn is 2 requests (understand, explain). Caps, in code: 4 requests and 8 steps per turn, 100 requests per day by our own counter (`cache/agent-daily-requests.json`, local date, the agent only); up to 2 attempts per model step, a retry only on 503. `--fresh` is for a measurement run: every request goes to the model, no cached answer. The run log goes to `runs/agent-runs.jsonl` (`--log runs/<name>.jsonl` for a file of its own): outside git, not under `results/`; Noa picks what to commit (her decision, 2026-12-11). Every line holds the run manifest of the run (`run_manifest.py`).
- `python fetch_streets.py` goes to the network (Overpass API). Never run it without Noa's explicit approval for that run.
- The free tier allows 15 requests per minute and 500 per day. One test run is 10 model calls. Ask before running the model test more than once.
- A 503 from the provider is a temporary overload, not a bug. The client retries up to 5 times.
- Before running the model test after a schema change, check that the Google SDK accepts the schema. It supports `ge` and `le` on numbers, not `gt` or `lt`.
- Every model run is saved under `results/` and those files are committed, except the agent's run log (`runs/`, see above). `cache/`, `index/` and `runs/` are not in git.
- Bump `PROMPT_VERSION` by hand whenever `PROMPT_TEMPLATE` changes.
- Bump `EXTRACTOR_PROMPT_VERSION` (in `step3a_cost_extraction.py`) by hand whenever its `PROMPT_TEMPLATE` or `TextCosts` changes.
- Bump `WRITER_PROMPT_VERSION` (in `text_stage.py`) by hand whenever the writer instruction changes.
- Bump `MERGE_RULES_VERSION` (in `merge_costs.py`) by hand whenever a merge rule changes, and run `ingest.py` again.
- Bump `EXPLAINER_PROMPT_VERSION` (in `explain.py`) by hand whenever `PROMPT_RULES`, the layout of `build_prompt`, `fact_lines` or `Explanations` changes.
- Bump `UNDERSTAND_PROMPT_VERSION` (in `understand.py`) by hand whenever `PROMPT_RULES`, the layout of `build_prompt` or `Understanding` (`RequestCriteria`, `RenterProfile`) changes.
- Bump `GENERATOR_VERSION` (in `generator.py`) by hand whenever a change can change a listing for the same seed: the order of the draws, a rule, an rng.
- `generate_corpus.py` refuses to write into a corpus directory that holds files. Use `--overwrite` only with Noa's approval: a saved corpus is a committed, measured state.

## Files

| File | Role |
|---|---|
| `llm_client.py` | The only file that talks to the model SDK. Retry (a caller can narrow it: `max_attempts`, `retry_status_codes`, `retry_invalid_output`), cache, rate limit, and counters in `stats`: calls, cache hits, tokens (prompt, output, total) and `calls_without_usage`. Knows nothing about apartments. |
| `tests/test_llm_client.py` | Unit tests for the token counters and the retry parameters, with a fake client. Skipped (`importorskip`) when the Google SDK is not installed. |
| `schemas.py` | Shared data structures: `CostItem`, `Costs` (sent to the model by the Hebrew test; a change here is a change to the model's input), `TextCosts` (the four costs read from the text in step 3a, no rent; also sent to the model), `Listing` with its parts (only what the owner gave), `MergedCosts` and `CostConflict` (the costs after the merge, never sent to a model), `IngestedListing` (a listing after ingest; `features_from_text` is None until extracted) and `Criteria` (what the renter asked; hard requirements and preferences). |
| `costs.py` | Deterministic cost rules (`COST_RULES`: vaad, arnona, parking, broker fee). Never calls the model. Reads `MergedCosts`, or `Costs` (the frozen Hebrew test, no parking: skipped for it only, `NOT_IN_HEBREW_TEST`). A charge in the total with no amount makes the total a lower bound (`CostBreakdown.complete`, `missing`); `display_total` shows "at least" with the listing's own wording, never turned into a number. |
| `merge_costs.py` | Merges the field costs with the text costs, one cost at a time: the value the total uses, its source, and a conflict when the two disagree (the higher monthly amount is used, both are kept). The broker fee is decided from `publication.advertiser_type`. `MERGE_RULES_VERSION`. Never calls the model. |
| `tests/test_merge_costs.py` | Unit tests for every merge rule, the conflicts, the broker fee by advertiser, and the total after the merge. |
| `ingest.py` | Ingest, once and offline: joins a corpus with a saved extractor run (`outputs` in a step 3a results file), merges the costs, writes `ingested/<corpus>/listings.json` and `manifest.json`. Refuses a run of other listings (sha256). `load_ingested` refuses a listings file that does not match its manifest. Never calls the model. |
| `tests/test_ingest.py` | Unit tests for the ingest on temporary directories, plus one check of the saved ingested files against the saved corpus. |
| `ingested/seed-2126-text-v1/` | The listings the search reads: each listing with the extractor's answer, the merged costs and `features_from_text` (null: not extracted). The manifest names the extractor run it was built from. Derived files, committed. |
| `search.py` | The search by rules: hard requirements with three answers (yes, no, unknown; unknown is kept and listed, never dropped), the ceiling against the total monthly cost, a rules score for preferences, a fixed order, and the funnel of FR-15 (`FunnelRow`). Active listings only. An optional similarity function is asked only about the listings that passed the hard requirements; its answers are scaled to 0..1 over them and combined with the rules score (`SIMILARITY_WEIGHT`, our decision, no source). Never calls the model, knows nothing about embeddings. |
| `tests/test_search.py` | Unit tests for the search on made-up listings, plus one check on the saved ingested corpus. |
| `embeddings.py` | The sentence index: `split_sentences`, `build_index` (every sentence and every whole text as a vector, "passage: " prefix), `similarity` (the one function a vector DB would replace; "query: " prefix; variants `whole_text`, `best_sentence`, `top_two_mean`; the default is `top_two_mean`, Noa's decision after the measurement, on weak evidence; an optional `neutral_query` subtracts from every sentence its score for a neutral query before the best sentences are picked, off by default: measured on 2026-12-11, it lowered precision at 5, and it stays as a documented experiment, Noa's decision), `similarity_with_sentences` (the same scores, with the sentences each score was made from; the measurement keeps them), `save_index` and `load_index` (`.npy` plus `index.json`; refuses other listings or another model). The model comes in as a function; `e5_encoder` is the real one, local files only. Knows nothing about apartments. |
| `tests/fake_encoder.py` | A fake embedding model for unit tests: one dimension per known word, plus a part every text shares. Records what it was asked to encode. |
| `tests/test_embeddings.py` | Unit tests for the sentence index with the fake encoder: splitting, prefixes, the three variants, the neutral-query option, the sentences behind a score, save and load. No torch. |
| `eval_retrieval.py` | The free retrieval measurement: every query of `data/retrieval_eval_queries.json` under every variant, against the listings whose text holds the planted word. Precision and recall at 3, 5 and 10 (`KS`), MRR, by kind of query and by feature, the number of relevant listings of each query, and the number of different listings that fill the top-k places. Keeps for every query the first 10 listings: id, score, relevant or not, and the sentences the score was made from; never a whole listing text. Every result opens with a run manifest. The markdown report ends with a sample for review by eye (`sample_queries`: one query of each kind, each of another feature, the same in every run). With `--neutral-query`, every variant again with the neutral-query subtraction, and a comparison (`comparison_markdown`). Loads the local embedding model; no model requests. Writes to `results/`. |
| `tests/test_eval_retrieval.py` | Unit tests for the metrics, the measurement on a tiny made-up corpus with the fake encoder (the several k, what is kept of every returned listing, the report with its manifest and its sample), the comparison with and without a neutral query, and the queries file (only an "exact" query may contain the planted word). |
| `data/retrieval_eval_queries.json` | 15 hand-written queries for the retrieval measurement: for each planted feature one with the planted word, two with a word of the same root, two paraphrases. Proposed by Claude Code, edited by Noa. |
| `requirements-embeddings.txt` | sentence-transformers and torch, pinned. Only for the real embedding model; tests and CI do not need it. |
| `run_log.py` | The run log: one JSON line per turn of the agent (`RunLog`, a context manager), with the run manifest it was given (written as it is; null when none) and every step (`model`, `tool`, `code`, `guardrail`, `interrupt`), its time, model usage (`usage_between` on two snapshots of `llm_client.stats`), recorded detail, flags and error, the outcome and totals. Written also when the turn fails; an error is recorded and raised again. Values of environment variables that look like secrets are replaced before writing. Knows nothing about apartments or models. |
| `review_traces.py` | Reads the run log: a summary, the runs that need a look (not "answered", a step error, or a flag), or one run as a timeline that opens with its run manifest and prints the text the renter saw (`shown_text`). No model, no network. |
| `tests/test_run_log.py`, `tests/test_review_traces.py` | Unit tests for the two files above, on temporary files with a fake clock. |
| `run_manifest.py` | The run manifest of a saved result: `git_state` (the commit and the uncommitted files; null when git does not answer, never "clean"), `configuration` (the settings and data hashes of this project that can change a result: the similarity form and its weight, `neutral_query`, the two prompt versions, the model names, the hashes of the corpus, the ingested listings and the index), `build`, `changes_since` (the list of what changed since the previous run, computed from the two manifests, never written by hand), `latest_result` and `last_logged` (the previous run: the latest results file of the kind, or the last line of a run log), and `in_words` (lines for a reader). Used by `eval_retrieval.py` and `agent.py`. No model, no network. |
| `tests/test_run_manifest.py` | Unit tests for the run manifest, with a fake git and temporary directories. |
| `explain.py` | The explanation step. From prompt 3 (Noa's decision after the first real run, 2026-12-11) code says why a listing is in the list and the model only adds what the listing text says: `reason_lines` (the requirements the listing meets according to the search, in the search order, then the preferences it meets) and `open_lines` (the requirements it leaves open, worded by `open_requirement`) are built in code and are not given to the model; the prompt for up to three selected listings in one request is built only from their structured fields, the values of the cost tool, the terms of the rental, their own text and the renter's request (`build_prompt`, `fact_lines`), and asks for at most one sentence per listing about what only its text says, or an empty text (`ONE_SENTENCE_RULE`, `EMPTY_RULE`), never a verdict on a requirement (`NO_VERDICT_RULE`), with the NFR-1 rule (`FAIRNESS_RULE`); `card_lines`, the lines of a listing's card, built in code (the rent from the field, the total and each cost from the cost tool, and the terms of the rental from the fields, `term_lines`); `cards` builds the `Card` of every shown listing (card lines, reasons, open requirements, the model's sentence); `allowed_numbers` and `check_explanation` (guardrail 2: every number in a sentence of the model must match a source of the same listing; a number comes from the text only through the extractor); and `explain`, which logs a model step and a guardrail step and, when the check or the request fails, shows the results with no sentence of the model at all. "At most one sentence" and "no verdict" are guidance to the model, with no check in code. The model comes in as a function. `EXPLAINER_PROMPT_VERSION`. Never imports the model SDK. |
| `tests/test_explain.py` | Unit tests for the explanation step with a fake model, on made-up listings: each source of a number, the card, the reasons and the open requirements built in code, the prompt, an empty sentence, the cards of the answer, the fallback, the run log, and a malicious listing whose text plants a price and an instruction. No model, no network. |
| `text_common.py` | The number reader (`numbers_in`) and the Hebrew names of features and cities, shared by `text_stage.py` and `explain.py`, plus `REQUIREMENT_NAMES` (every name a renter can ask for, for the understanding prompt; a separate table, so the writer prompt does not change). Does not import the generator, so the agent side does not load the code that makes the data (a test in `tests/test_explain.py` checks it). |
| `understand.py` | The understanding step: one model request per turn reads the renter's message, with the understanding of the conversation so far, and answers `Understanding` (`RequestCriteria` and `RenterProfile`, sent to the model; no date type, the entry date comes in parts). `to_criteria` converts and checks the answer in code against today's date and `data/locations.json` (a place outside the data, a date that does not exist, a range upside down), and repairs nothing: an answer with a problem is not searched. "The start of a month" is a rule in code: the model only reports that the renter said it (`entry_start_of_month`), and code makes it the 10th of that month (`START_OF_MONTH_DAY`, Noa's decision, no source); a month with no day stays the last day of the month. `understand` logs a model step and a guardrail step. The prompt holds the guardrail 5 rule (`FAIRNESS_RULE`: people are never a search field) and, from prompt 3, three rules written after the first real run (`RENTER_FACT_RULE`: a fact about the renter goes to the profile only; `FREE_TEXT_RULE`: `free_text` holds only soft descriptions; `ENTRY_DATE_RULE`: only the parts of a date the renter wrote), all as guidance only, with no check in code. The model comes in as a function. `UNDERSTAND_PROMPT_VERSION`. Never imports the model SDK. |
| `tests/test_understand.py` | Unit tests for the understanding step with a fake model: the prompt (also that no wording of the first real run is in it), the conversion, the entry date rules with the start of a month, the problems, the run log. No model, no network. |
| `request_budget.py` | Guardrail 4 in numbers: `DailyCounter` (the agent's model requests today, in a small JSON file; an unreadable file is an error, never zero) and `TurnBudget` (steps and requests of one turn; a model step starts only if all its attempts fit the turn cap and the daily cap). Knows nothing about apartments or models. |
| `tests/test_request_budget.py` | Unit tests for the two classes above, on temporary files with a fake date. |
| `agent.py` | The agent, stage e1: a fixed LangGraph pipeline, understand → search → route → explain. `route` is the empty router: it always answers "continue" and makes no model request (e2 replaces it with a model decision). The graph state is plain JSON (the conversation: messages and the last understanding, in memory, by `thread_id`); the working objects of one turn live in `Turn`. Every step is logged in the run log; a cap that stops the turn is a `limit` guardrail step and is said to the renter. `Agent.turn` is one turn and returns an `Answer` (`build_answer`; `answer.py`), never text: `main` prints `as_text` of it, and the same text is logged in the result of the turn (`shown_text`, in `runs/` only). The outcomes of a turn: `answered`, `no_results`, `not_understood` (the model's answer could not be used), `place_not_in_data` (a place outside the data; the request was understood), `limit_reached` (a cap stopped the turn before the search), and `error` (written by the run log when a step raises). `real_models` builds the two real model functions (the only place that imports `llm_client`, lazily); `build_run_manifest` builds the run manifest of one run, written on every line of its run log; `main` **calls the model**. |
| `tests/test_agent.py` | Unit tests for the agent with two fake models, on made-up listings: the order of the steps and the log, the graph and the router, a second turn, two conversations, a failed understanding, a place outside the data, no results, the failed number check, the malicious listing, the three caps, an error in a step, the retry policy of the real functions, the run manifest, the answer as data, the shown text in the log, the reasons under each card. No model, no network. |
| `answer.py` | The agent's answer as data, so a UI can render it without a change to the agent: `Answer` (the outcome, the summary line, the cards, the notes, what was understood, the pool, the funnel, and a question to the renter, always empty in e1) and `Card` (the card lines, why the listing is in the list, what it leaves open, the sentence from its text). `as_text` is the only place that turns an answer into text, for the terminal; what was understood and the funnel are not printed. Imports nothing of the project. |
| `tests/test_answer.py` | Unit tests for `as_text`, on made-up answers. |
| `locations.py` | Loads `data/locations.json` and checks that a neighborhood belongs to its city and a street to its neighborhood. |
| `pricing.py` | Reads `data/price_source.md`: the rent table (section 1), arnona and vaad (section 2), the coefficients, rounding and price row by street (section 4). A cell it cannot read raises an error; "—" and "היצע נדיר" are valid and mean "not produced". Also `price_listing`: one price with its breakdown. |
| `generator.py` | The listing skeleton: true facts, price and answer record for each listing, from the data files. One `rng` per listing, seeded from (seed, index), and a separate one for its point (`:point`). `load_street_points` is the real point function: a point along the street's OSM lines, rounded to 6 decimals. Never calls the model. |
| `tests/test_generator.py` | Unit tests for `generator.py`: reproducibility, rules on 500 listings, answer sheet, validity, conditional rates on 2,000 listings (all with a fake point), and the real point on 200 listings. |
| `generate_corpus.py` | Saves a corpus: `listings.json` (only what the model sees), `answers.json` (only test code reads it) and `manifest.json` (seed, count, `GENERATOR_VERSION`, sha256 of the data files and the corpus files after CRLF-to-LF, no date). Byte-identical for the same inputs. Never calls the model. |
| `tests/test_generate_corpus.py` | Unit tests for `generate_corpus.py`, on temporary directories: byte-identical reruns, no answer-sheet key in `listings.json`, the manifest, the format, refusal to overwrite. |
| `text_noise.py` | Noise in a listing text: typos and abbreviations, every change recorded (`NoiseChange`). Never calls the model. Numbers, protected words and short words are not touched. Also reads `data/text_noise.md` (`load_noise_params`). |
| `streets.py` | Reads `data/street_geometry.json` (street center lines from OpenStreetMap, ODbL), normalizes names for matching, draws a point uniformly by length along a street. `check_street_geometry` checks the file against `data/locations.json`, the area box `AREA_BOUNDS` and the attribution. No network. |
| `fetch_streets.py` | One-off script: fetches the street lines from the Overpass API. The only file that goes to the network, only in `main()`. Run only with Noa's explicit approval. |
| `tests/test_streets.py`, `tests/test_fetch_streets.py` | Unit tests for the two files above, on made-up lines and a made-up response, plus one check of the real `data/street_geometry.json`. No network. |
| `data/street_geometry.json` | Street center lines for every street in `data/locations.json`, from OpenStreetMap (ODbL, "© OpenStreetMap contributors"). Written by `fetch_streets.py --from-files` from exports run by hand in overpass-turbo; holds the queries as run and the approved aliases. `osm_raw/` (the raw exports) is not in git. |
| `tests/test_text_noise.py` | Unit tests for `add_noise`, on fixed made-up sentences. |
| `tests/test_text_noise_params.py` | Unit tests for reading `data/text_noise.md`, including a check that every protected word marked "test listings" appears in the test listings. |
| `text_plan.py` | What is written where (step 1a): reads `data/text_plan.md` (`load_plan_params`) and checks every value. `plan_costs` draws the state of each cost for a listing (own rng `:plan`), then `draw_style` the style and `draw_planted` the planted features from the same rng: what the field shows, what the writer is told (`CostPlan`), and the expected answer (`ExpectedCost`). `mentions` matches a keyword as a whole word. Never calls the model. |
| `tests/test_text_plan.py` | Unit tests for drawing the states: each state, the conflicting amount, the rates over 2,000 draws. |
| `text_stage.py` | The text stage: the facts the style chose for the writer (`writer_facts`), the style lines, the instruction (`writer_instruction`, `cost_line`), the check of a written text against the plan (`check_text`, every number must be allowed, the rent is forbidden, a planted word required or forbidden), and the retry feedback. `WRITER_PROMPT_VERSION`. Never calls the model. |
| `generate_text_corpus.py` | Saves a text corpus to `corpus/seed-<seed>-<tag>/`: listings with a text that passed the check, answers with `text_attempts`, a manifest with `failed_listings` and `requests` (no tokens: they differ on a resumed run). **Calls the model**, in `main` only; writes a run log with the counters to `results/`. Nothing is written until every listing is done; a stopped run resumes from the cache. |
| `tests/test_generate_text_corpus.py` | Unit tests for the batch rounds (`text_stage.write_texts`) and the text corpus, with a fake writer. No model, no network. |
| `tests/test_text_stage.py` | Unit tests for `text_stage.py`, on generator records and fixed sentences, including a check that a text following the instruction passes for 200 listings. |
| `data/text_plan.md` | The seven states of a cost (field against text): rates, the states allowed for each true status, vague wordings, negation wordings with their meaning, keywords, the conflicting-amount rule. Sections 7 to 9: the style of the text (length with its minimum of facts, facts given to the writer, tone), drawn after the costs from the same plan rng. Section 10: the planted features (מוארת, שקטה, משופצת). Our decisions, no source. No wording is copied from the test listings, except these three planted words (the author's decision, 2026-12-08). |
| `tests/test_text_plan_params.py` | Unit tests for reading `data/text_plan.md`, including a check that no wording is copied from `data/hebrew_test_listings.json`, and that the planted words are exactly the three excepted ones. |
| `data/text_noise.md` | Noise parameters: rates, abbreviations, protected words with their source. Our decisions, no source. |
| `assumptions.py` | Reads `data/generator_assumptions.md`. Every row must be a parameter the code reads or a rule implemented in code (`RULES_IN_CODE`); checked at load time. |
| `tests/test_assumptions.py` | Unit tests for `assumptions.py`, including a load of the real file. |
| `md_tables.py` | Small helpers for the markdown tables in `data/*.md`: a numbered section, the cells of a row, the separator row. Shared by the readers. |
| `tests/test_pricing.py` | Unit tests for `pricing.py`, including a read of the real price source. |
| `tests/test_costs.py` | Unit tests for `costs.py`. |
| `tests/test_schemas.py` | Unit tests for `schemas.py`. |
| `tests/test_locations.py`, `tests/locations_sample.json` | Unit tests for `locations.py`, with a small made-up locations file. |
| `step3a_cost_extraction.py` | Step 3a: the model reads the listing text only and answers `TextCosts`; plain code compares each cost with what the text says (from the plan in `answers.json`), per state and per part, and writes a JSON and a markdown report to `results/`. `EXTRACTOR_PROMPT_VERSION`. Checks the schema with the SDK locally before any call. `SCORING_RULE` (2: a vague vaad or arnona is extra with no amount); every report shows the score under rule 1 too. `--rescore <results.json>` scores a saved run again, without the model. **Calls the model**, in `main` only. |
| `tests/test_step3a_cost_extraction.py` | Unit tests for step 3a, with a fake extractor: the expected answer per state, the comparison, the report, the prompt (text only), stop, resume and the request cap. No model, no network. |
| `step0_hebrew_test.py` | Runs the extraction on the test listings, compares to the answer sheet, saves the run. |
| `step0_hello_model.py` | First experiment: one sample listing. |
| `data/hebrew_test_listings.json` | The listings. The only thing the model sees. |
| `data/hebrew_test_expected.json` | The answer sheet. Only the test code reads it. |
| `data/locations.json` | Cities, neighborhoods and streets for the generator: city -> neighborhood -> streets. Every street belongs to one neighborhood. |
| `data/price_source.md` | Price source for the generator. Model-generated, not verified; section 4 holds the approved pricing rules. |
| `data/generator_assumptions.md` | Our own assumptions for the listing skeleton (area, floors, features, dates). Not market data. |
| `requirements.txt` | The six direct dependencies of the code and the unit tests, pinned (numpy was added with the sentence index, langgraph with the agent). |
| `pytest.ini` | Limits pytest to `tests/`, so the unit tests do not need the model SDK. |
| `README.md` | The entry page of the repo, in English: what the project is, honest status, what was measured, data notes, links to the documents, and how to run the unit tests. |
| `docs/build-log.md` | The build log. |
| `docs/data-design.md` | The data architecture in English, for a first-time reader: the listing structure, the decisions, the data pipeline and the generator design. Keep it in step with the build log when a step closes. |
| `docs/design-requirements.md` | The design and requirements document. Section 7.1 is partly out of date; the build log lists what changed. |

## The build log

`docs/build-log.md` is the single source of what was built. Update it after every closed step, as part of the step.

- It is written in Hebrew, in Noa's first person, right to left. Keep the existing right-to-left marks around lines and table cells.
- For each step: what was done, why, what was rejected, what came out, what was learned, and the limits that have to be said out loud.
- Record every real model run in the runs table: when, what changed since the previous run, the score, the mismatches.
- No invented numbers. Write only results that were actually produced. When a result was not seen, say that it was not seen.
- Keep the status table, the files table, the planned list and the interview lines up to date.
- Open questions and decisions waiting for Noa are listed there. Do not decide them for her.