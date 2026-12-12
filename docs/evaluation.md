# Evaluation, layer by layer

What was evaluated at each layer, how, which hard cases were tried, the numbers that were recorded, what broke and was fixed, what was not measured, and the next step. Every number comes from a saved result in `results/`, from the run logs, or from the build log (`docs/build-log.md` and `docs/build-log/`). Where something was not measured, this page says so.

**Read the sample sizes first.** The real runs of the agent are 4 sessions with 3, 4, 2 and 1 conversations. They are evidence that a path works or breaks, not a measurement of a rate. The retrieval measurement is one run of 15 queries. The extraction measurement is one run per prompt version on 200 synthetic listings written by the same model family that reads them. There is no answer sheet for any agent conversation, so there is no end-to-end score.

Related: [data.md](data.md) (the data being evaluated), [architecture.md](architecture.md) (the steps named below), [files.md](files.md) (every file and command).

## Summary

| Layer | Measured with | Result | Main limit |
|---|---|---|---|
| a. Data and cost extraction | answer sheet, code comparison, no model as a judge | extraction 785/800 cells (98%) on prompt 3; 222/236 (94%) on the costs the text speaks about | one run per prompt; same model family writes and reads |
| b. Search and ranking | unit tests; retrieval measurement of 15 queries against planted words | precision at 5 of 0.56 for the chosen similarity form | weak evidence; recall at 10 has a low ceiling; queries not edited by the owner |
| c. Understanding the request | real runs, read by hand against the message | four mismatches in run 1, none found in runs 2 and 3 | no answer sheet; versions 3, 4 and 6 never ran alone |
| d. Ambiguity and questions | fake models for all branches; real runs for some | the budget question worked once; "required or preferred?" never seen with a real model | small sample |
| e. The agent, per step and per turn | run log, `review_traces.py`, 1,910 unit tests, hand-made mutations | 4 real runs, 24 model requests, 31,211 tokens | tiny sample; no latency per step summary |
| f. The end-to-end set | 10 cases with scripted turns and expectations checked in code (`run_e2e_eval.py`) | fake mode: 11 of 11 pass (the 10 cases plus e2e-11, fake mode only; checks the code around the model); real mode: 9 of 10 passed, 1 failed (e2e-03); e2e-10 ran in a second run of its own | fake mode says nothing about the model; one run of the ten (e2e-10 stopped by the cap) and one run of e2e-10 alone; no case was repeated |
| g. Where this is going | not done | planned only | |

## a. Data and cost extraction

**What was evaluated.** The generated listings (200, `corpus/seed-2126-text-v1/`), the writer and its check, and the extractor that reads the four costs (vaad, arnona, parking, broker fee) from the text only. The extractor is compared with the answer sheet in plain code, per cost and per state of the text. No model is used as a judge.

**The Hebrew test (steps 0.3 to 4.4).** Ten hand-written hard listings: vague wording ("ועד סמלי", "כולל הכל", "חשבונות כלולים"), negation, spelling mistakes, "9.5K", and a broker office writing "ללא עמלת תיווך לשוכר".

| Prompt | Checks per run | Scores |
|---|---|---|
| v1 | 132 | 129, 129 (and 99 of 102 on an earlier, smaller sheet) |
| v2 | 132 | 132, 130, 130 |

The last two runs of v2 were `--fresh` with no code change, so the mismatches change between runs. Three known limits were frozen with v2: L02 (`vaad.period_months` came back as 1 in 2 of 3 runs), L03 ("לפרטים בפרטי" read as "no broker" in 1 of 3 runs, the serious one), and L06 (VAT missing from the wording in 1 of 3 runs). Decision: three runs on ten listings are not enough to change the wording. What it does not show: the answer sheet was fixed after seeing outputs, and the v2 rules were written after seeing the errors, so 132/132 shows that the model follows the rules, not that it generalizes. The retry was raised from 3 to 5 attempts after 503 errors.

**The text stage.** Run 2i wrote the 200 texts: 200 of 200 written, 46 requests, 136,942 tokens. 183 passed the check on the first attempt, 10 on the second, 7 on the third. The failures over all attempts (39 in the answer sheet): 18 missing planted word, 8 missing cost keyword, 8 missing amount, 2 missing wording, and 3 attempts that returned no text. No forbidden planted word was written. The run log counts 46 requests and 48 API calls.

**The hard cases, by state of the text** (step 3a, 800 cost cells, scoring rule 2: a vague vaad or arnona is "extra" with no amount and its wording kept):

| Run | All cells | Costs the text speaks about | Costs the text is silent about | Requests |
|---|---|---|---|---|
| Prompt 1 | 727/800 (91%) | 210/236 (89%) | 517/564 (92%) | 247 |
| Prompt 2 | 776/800 (97%) | 213/236 (90%) | 563/564 (100%) | 207 |
| Prompt 3 | 785/800 (98%) | 222/236 (94%) | 563/564 (100%) | 251 |

"Requests" is the number of API calls in the saved run (`requests.api_calls`). The runs also had cache hits: 10 in prompt 1 and 341 in prompt 3, so a request count is not the number of listings sent fresh.

A "model" that answers unknown for every cost scores 564/800 (70%) overall and 0% on the 236 costs the text speaks about; that is why the table has two columns.

**What broke and was fixed.**

- Prompt 1 failed 73 cells under scoring rule 2, the rule of the table (77 under rule 1, the rule in force when it ran). 47 were "no broker fee" answers where the text was silent, caused by a rule "an owner's listing means none"; 25 of 30 vague wordings failed under rule 2 (29 of 30 under rule 1). Prompt 2 removed the owner rule and added a line about the wording: 24 failures.
- Prompt 3 added exactly one line about a vague charge (ASCII only, with no Hebrew example, because an example would come from the test listings): 15 failures. Vague vaad and arnona were read as "extra" with no amount in 23 of 24 and the wording was kept in 23 of 24; it matched the expected wording exactly in 17 of 24 (6 quotes left out the name of the cost, for example "כמו בשאר הבניין" for "ארנונה כמו בשאר הבניין", and 1 had no wording).
- All amounts, `months_of_rent` and `period_months` were 200/200 on prompt 3. What is left is status: broker fee 196/200, parking 198/200, arnona 199/200.
- Two failures that are defects of the data, not of the model: gen-0124 and gen-0120 (see [data.md](data.md)). They are still counted as failures; the table was not corrected by hand.
- gen-0100 ("השוכר לא משלם עמלה") flipped between runs and was left alone. Vague parking went from 2 of 3 to 0 of 3 on prompt 3 (a cell of 3, one run: unknown whether it is stable).

**Conflicts and incomplete totals** (step 4.5, in code, on the saved extractor outputs): 23 amount conflicts in 200 listings (vaad 11, arnona 11, parking 1), exactly the number planted. A conflict resolves to the costlier reading and is flagged, with both amounts shown. In 11 of the 23 the text amount was the costlier; the truth is always the field amount, so that is a property of the synthetic data. With the prompt-3 outputs 29 listings have a total that is incomplete (a charge with no amount), against 18 with prompt 2. A status conflict has no case in the corpus, so that rule is tested on made-up items only.

**What the data checks still miss.** `check_text` reads fixed patterns only. The 14 defects of the writer found by reading are listed in [data.md](data.md), section 6; 6 are enforced, 2 are a rule in the prompt that was not run, 6 are open. A search for invented descriptions found 5 (for example "הבית המהמם"); two of them are banned examples that `check_text` misses.

**Not measured.** The `evidence` quote of the extractor is never checked against the text. Generalization to new wordings (planned: new listings with similar wordings). Vague broker-fee wording ("כמקובל"): an open question. `features_from_text` is not built.

**Next step.** Generate a corpus with generator 6 and writer prompt 6, and run the extractor on it.

## b. Search and ranking

**What is code, with unit tests.** Hard requirements have three answers: yes, no, unknown. "No" drops the listing; "unknown" stays, ranked after the certain matches, with the open requirement named on the card. The budget ceiling is compared with the total monthly cost, not the rent; an incomplete total is a lower bound, so it is "no" if it is already over the ceiling and "unknown" if it is under. An entry date that is too late but flexible is "unknown". The funnel (FR-15) counts, for every requirement, how many listings remain, how many remain with something open, and how many would be added if only that requirement were removed. The order is: certain first, then the rules score, then the lower total cost, then the id. `test_search.py` holds 42 tests today (counted with `pytest --collect-only`); three hand-made mutations (the ceiling on rent, "unknown" dropped like "no", an archived listing admitted) were all caught.

**The ambiguous cases.** A missing entry date, a vague cost and a conflict are kept in the data and shown, never guessed: a conflict resolves to the costlier reading and is flagged, a vague cost makes the total "at least", an unknown requirement is listed as open. A real example (run 3): of 183 active listings, 52 remained after the city, 21 after the minimum rooms, 5 after the maximum rooms; the date alone removed 20 and left 1 open.

**Retrieval measurement** (`eval_retrieval.py`, `intfloat/multilingual-e5-base`, 183 active listings, 15 queries, a listing is relevant when the planted word is in its text). The relevant listings per query: bright 26, quiet 27, renovated 35 (chance precision 0.14 to 0.19). The queries: 3 with the planted word, 6 with a word of the same root, 6 paraphrases. They were written by Claude Code, who had seen the results of an earlier smoke test; the owner has not edited them. One run.

| Similarity form | P@3 | P@5 | P@10 | R@5 | R@10 | MRR |
|---|---|---|---|---|---|---|
| whole text | 0.47 | 0.45 | 0.39 | 0.08 | 0.14 | 0.70 |
| best sentence | 0.44 | 0.44 | 0.47 | 0.08 | 0.16 | 0.64 |
| mean of the two best sentences | 0.56 | 0.56 | 0.49 | 0.10 | 0.17 | 0.76 |

**The limit of recall.** There are 26 to 35 relevant listings per query, so recall at 10 cannot exceed 0.29 to 0.38 (and recall at 5 cannot exceed 0.19). A recall of 0.17 is therefore not "17% of what is possible". Precision and MRR are the readable numbers here.

**Hard cases.** By kind of query, precision at 5 for whole text, best sentence and the mean of two: with the planted word 0.93, 0.73, 0.87; same root 0.47, 0.40, 0.50; paraphrase 0.20, 0.33, 0.47. By feature, for the chosen form: "quiet" works (P@5 0.80, MRR 1.00), "renovated" is middle (0.64), "bright" is weak (0.24, MRR 0.42). "שמש נכנסת לכל החדרים" and "בית מלא אור" scored 0.00 at 5.

**What broke.** A short sentence similar in form scored high ("הדירה מוארת." scored 0.897 for "דירה משופצת"); the same word with another meaning ("שמש" matched "דוד שמש"); a repeated filler sentence ("לא כדאי לפספס!!", 31 times in the corpus) was one of the two best sentences in 25 of 75 top-5 places. Cosine scores sit in a narrow band of 0.78 to 0.91.

**Decisions on weak evidence.** The chosen form is the mean of the two best sentences: one run, 15 queries, no confidence interval, and the 0.5 weight of the similarity in the final score and its stretch to 0..1 were not measured. A planted word written in the query works better on the whole text (0.93 against 0.87), so an exact word belongs to rules or a literal match; how it enters the search is undecided.

**The neutral-query experiment.** Subtracting from every sentence its score for a neutral query ("דירה"), to remove sentences that are close to everything. It did not help: P@5 of the chosen form fell from 0.56 to 0.45 and MRR from 0.76 to 0.69; 35 different listings filled the 75 places instead of 32. It stays in the code, switched off, as a documented failed experiment. One neutral word and no partial subtraction were tried.

**Not measured.** The weight and the stretch of the similarity; recall after `features_from_text`; the order of the funnel by the order the renter spoke in (it is fixed).

**Next step.** The owner edits the 15 queries and the measurement runs again; a change of the file is a new run.

## c. Understanding the request

**What was evaluated.** One model request per turn reads the message and answers a typed `Understanding` (requirements, preferences, a profile of the renter, what the budget covers, which features were named with no strength). Code checks it (a place that is not in the data, a date that does not exist, a range upside down) and repairs nothing. There is no answer sheet; every real answer was read by hand against the message and the facts.

**The versions.**

| Version | What changed | Run with a real model |
|---|---|---|
| 2 | A fairness rule: people are never a search field (guardrail 5) | run 1 |
| 3 | After run 1: a fact about the renter goes to the profile only; free text holds only soft descriptions; the model writes only the parts of a date the renter wrote | never alone |
| 4 | Stage e2: what the budget covers (`budget_includes`), features named with no strength (`strength_not_said`), the question the renter was asked before the message | never alone |
| 5 | The description of `RequestCriteria` no longer names a step of the agent (no rule changed) | run 2, with e2 |
| 6 | A message that was not understood is kept and read with the next one; no rule for "start", "middle", "end" of a month | never |
| 7 | The model reports a part of the month (start, mid, end, none) and code turns it into a latest day: the 10th, the 20th, the end of the month | run 3 |

(Version 1 is not described in the code or the log.) The explanation prompt has three versions: 2 ran in run 1; 3 moved "why it is in the list" into code and leaves the model one sentence about what only the text says; 3 ran in runs 2 to 4.

**The hard cases and what each showed.**

- **A fact about the renter, or a requirement?** Run 1: "יש לי כלב" came back as a required `pets_allowed` and as a profile fact. Run 2: "זוג עם תינוק וחתול" went to the profile with no requirement, as expected. A note "pets are not allowed" on the card is built in code from the profile; it filters and ranks nothing.
- **Strength not said.** Added in version 4. "Required or preferred?" was never asked in any real run.
- **A month and a part of it.** Run 1: "תחילת ינואר" came back as day 1, which dropped 3 certain listings and 1 open one. Run 2: "אמצע פברואר" came back as a month, and the card said "לא מאוחר מ-28.2", a date the renter did not ask for. Run 3 (version 7): "mid" came back with no day, code made it the 20th, and the card said "עד ה-20.2". Only "mid" was tried; "start" and "end" were not tried with a real model. A known limit stays: a request for mid-February also shows a listing free on 13.1, because the requirement is "not later than".
- **A message that was not understood.** Run 2, conversation 4: the understanding failed on 503 twice, and the next message, "רק שכר דירה", was read alone and searched all 183 listings. The fix (the unread message is kept and read with the next one, up to 1,000 characters) was tested with fake models only. No failure happened in run 3, so it was not seen with a real model.
- **The budget phrasing.** Run 3: "עד 8,500" left `budget_includes` empty, so the question was asked, and the answer "רק שכר דירה" was read as `rent_only`.

**What broke and was fixed.** Run 1 found three understanding mismatches and one explanation error (below); each led to a rule or a move into code. Runs 2 and 3: no wrong claim in an explanation was found.

**Not measured.** The guardrail 5 request (asking for a filter by who lives in the area) was never run with a real model. No score for understanding exists.

**Next step.** Read e2e-03 (layer f), and run e2e-10 alone, after the owner approves.

## d. Ambiguity and questions

**What is built.** Questions are templates in `questions.py`, the list of what may be asked is closed (what the budget covers; "required or preferred?" for a feature of a closed list; the most blocking requirement when nothing was found; narrowing when more than 10 listings meet every requirement), and code decides when. The model reports only what the renter said. Before the first cards at most one question is asked, and only the budget question; "required or preferred?" is asked only when the search found nothing. Every relaxation or narrowing question holds a count of the funnel. At most two questions in a row (`MAX_QUESTIONS_IN_A_ROW = 2`); after that the turn shows what the search found, with the numbers of the funnel when it is nothing. The agent relaxes on its own only a feature of a closed list (parking, balcony, elevator, storage, air conditioning), for one answer, marked on the card and never saved.

**What was seen with a real model.**

| Case | Real model | What happened |
|---|---|---|
| The budget question | run 3 | asked; the count in it matched the funnel (the budget alone removed 115, and 5 were added by the answer); "רק שכר דירה" read as `rent_only`; 7 certain listings instead of 4 |
| Zero results | runs 1 and 2 | run 1: 0 found. Run 2: the model chose a blocking-requirement question that was not on the list of answers prepared for the run, so the run stopped there |
| Too many | run 2 | 183 found, 3 shown, a narrowing question |
| A relaxation decision | run 2 | the first attempt failed on 503; the model chose to ask. No feature was relaxed in any real run |

**Seen only with fake models:** "required or preferred?", the cap of two questions in a row, an actual relaxation, the answer to a blocking question, the unread-message path.

**Not measured.** The number 1,000 of the message limit against real messages; whether the renter's answer to the blocking question is understood.

**Next step.** Run conversation 4 again (the budget question and the unread message), with the approval of the owner.

## e. The agent: per step (span) and per turn (trace)

**What the run log records** (`run_log.py`, `LOG_VERSION = 2`; one JSON line per turn, written when the turn ends, also when it fails; values that look like secrets are replaced):

| Level | Fields |
|---|---|
| Turn | `run_id`, `session_id`, `turn`, `started_at`, the run manifest, the request (first 1,000 characters), the steps, the outcome, the result, an error, totals |
| Step | `name`, `kind` (model, tool, code, guardrail, interrupt), `ms`, `usage` (api calls, cache hits, prompt, output and total tokens), `detail`, `flags`, `error` |
| Result | the listing ids shown, whether the explanation was shown, the question (kind, key), what was relaxed, the file written by an action, the requests used today, and `shown_text`: the exact text the renter saw |
| Totals | ms, steps, model requests, cache hits, tokens, flags |
| Manifest | the commit and uncommitted files, the similarity form and weight, the three prompt versions, `tools_version`, the model names, the sha256 of the corpus, the listings and the index, `fresh`, the previous run and what changed since it (computed in code) |

The caps and the guardrails appear as steps: `limit`, `message_length`, `check_criteria`, `check_explanation`, `check_decision`, `check_preview`, `approval`, `question_cap`. The outcomes are `answered`, `asked`, `no_results`, `not_understood`, `place_not_in_data`, `limit_reached`, `message_too_long`, `approval_asked`, `action_done`, `action_cancelled`, `action_refused`, `tool_failed`, and `error`.

**How `review_traces.py` is used** (no model, no network): `python review_traces.py` summarizes `runs/agent-runs.jsonl`; `--review` lists only the turns that need a look; `--run <run_id>` prints one turn step by step, with its manifest and the text the renter saw. A turn needs a look when its outcome is not one of `answered`, `asked`, `approval_asked`, `action_done`, `action_cancelled`, when a step has an error, or when a step has a flag.

**What the reading showed.** In run 1 the tool flagged conversations 2 and 3 but not conversation 1, whose explanation held a false claim, because that turn raised no flag. A claim made in words is invisible to the number check; this is why the explanation of why a listing fits was moved into code.

**The four real runs** (gemini-3.5-flash-lite, free tier, `--fresh`):

| | Run 1 (2026-12-11) | Run 2 (2026-12-12) | Run 3 (2026-12-12) | Run 4 (2026-12-12) |
|---|---|---|---|---|
| Conversations (turns) | 3 (3) | 4 (5) | 2 (3) | 1 (a visit) |
| Model requests | 5 | 12 (approved: 18) | 5 | 2 |
| Tokens | 5,791 | 12,602 | 9,168 | 3,650 |
| 503 errors | 1 | 4 | 0 | 0 |
| Understanding prompt | 2 | 5 | 7 | 7 (not stated in the entry) |

- **Run 1.** The three explanations said the entry date was not written, although it was and the search had matched it. The number check passed, because it checks digits. Also: the dog as a requirement; "כולל ועד" in the free text, which set the similarity order; "תחילת ינואר" as day 1; an invented Hebrew word. Conversation 2: 0 found. Conversation 3: Haifa is not in the data, no search.
- **Run 2.** A date the renter did not ask for (28.2) on a card; a blocking question outside the prepared list; the cat went to the profile, as expected; conversation 4 failed on 503 and the next message was read alone (183 found). The budget question was not tested. 4 of 12 requests failed on 503; none of them was an explanation request.
- **Run 3.** The part of a month worked. The budget question was asked and read. Two display problems were found and fixed in step 3.16: a fourth, open listing was mentioned in the opening sentence but not shown; and a "total monthly cost" of 6,992 (5,550 + 980 + 462) was compared with a rent-only budget, so the card now shows the compared figure and the total, each with a label. That figure still includes paid parking and the broker fee. Step 3.18 changed the wording only: the label of the compared figure says that it includes them (spread over 12 months), and the reason line names the figure by the same label instead of "the total monthly cost". Excluding them for a rent-only budget would change the search and is a future idea; the new wording was tested with fake models and not seen in a real run.
- **Run 4.** "לא" wrote no file; "כן" wrote one `.ics` file byte-identical (same sha256) to the preview; a date in the past was refused. Found: the log kept an action after a cancel; fixed. Not tried: a card other than 1, a length other than 30 minutes, a server that dies in the middle of a call.

The recorded time of a turn: run 1, 14.3 s (with the wait before a retry), 4.0 s and 1.9 s; run 2, 11.5, 10.6, 5.4, 7.3 and 9.1 s (median 9.1); run 3, 5.5, 1.5 and 8.5 s; run 4 not stated.

**The six guardrails, and what stands behind each:** see the table in the README. What was seen with a real model: guardrail 3 in run 4; guardrail 2 in runs 1 to 3 (it passed, and it did not catch a claim in words); guardrail 6 and the daily cap by fake models only; guardrails 1 and 5 by no real model.

**Tests.** 1,910 unit tests pass with no model and no network, and one more test, marked `subprocess`, starts the real MCP server as a child process on purpose (`python -m pytest -m subprocess`). Both counts were collected on 2026-12-13 with `pytest --collect-only`. No test calls a model.

**Mutation checks** (by hand, one change at a time, the whole test suite after each; an "equivalent" change is one that does not change the behavior, and its condition was removed):

| Step | Mutations | Result |
|---|---|---|
| 2.1 search | 3 | all caught |
| 3.1 explanation | 3 | all caught |
| 3.2 pipeline | 13 and 11 | all caught |
| 5.2 manifest and retrieval | 10 and 19 | 18 of the 19 caught; 1 survived and got a test |
| 3.5 | 21 | all caught |
| 3.6 | 17 | all caught |
| 3.7 diagrams | 13 | all caught |
| 3.8 e2 | 38 | 37 caught at once; 1 survived and got a test |
| 3.9 | 15 | all caught |
| 3.10 | 24 | all caught |
| 3.12 | 26 | 22 caught at once; 2 survived and got tests; 2 equivalent |
| 3.13 | 23 | 22 caught; 1 equivalent |
| 3.15 MCP and the visit | 148 | 140 caught at once; 8 survived and got tests |
| 3.16 | 19 | 17 caught; 2 equivalent |
| 3.18 wording of the budget figure | 11 | 10 caught at once; 1 changed nothing and was replaced by a real one, which was caught |
| 3.19 end-to-end set (`e2e_checks.py`, `run_e2e_eval.py`) | 97 | 89 caught at once; 8 survived and got tests (1 in the checks, 7 in the runner: the limits of the approval of a real run, the cut of a message, the marks of the flagged steps, the length of a padded message) |

Some tests were written after the code or passed at once; the mutations are the compensation, and the build log says so.

## f. The end-to-end set (built; the real run is planned)

**What it is.** Ten cases in `evals/e2e_cases.json`, one of each type: a clear request, a vague one, no results, too many results, the budget question, an entry month with a part of the month, a malicious listing, a message that is too long, a place that is not in the data, and a visit (a card other than 1, a cancel, an approval, a past date). A case is a conversation of one to five scripted turns on the real saved listings (`ingested/seed-2126-text-v1`). `run_e2e_eval.py` plays it and `e2e_checks.py` checks it in plain code. No model is a judge.

**What is checked in every turn (the invariants, the same for any model).** A shown listing breaks no hard requirement, and a card says it leaves something open exactly when it does. Every number in a sentence of the model is a number of the listing, the budget or what the renter wrote. A question holds only numbers that the pool, the funnel or the search produced. A file is written only after an approved question of the turn before, by the write tool, and exactly one. `result.action` is null unless a file was written. The caps of requests and of tool calls hold, a command costs no request, and the text shown is the text of the log.

**What each case expects.** The outcome, the number of questions and their kind, the flags, the cards, the number of requests. These come from the existing unit tests and the design document. The ids of the shown cards in the fake mode are the output of the code on the day the set was written: they pin the ranking order and are not an independent answer sheet.

**Two modes, and what each proves.**

- **Fake mode (the default).** A fixed fake understanding per case, no model and no network, the same 10 cases in under a second. It checks **the code around the model**: the routing, the questions, the filters, the number check, the approval before a write and the caps. It says nothing about the quality of the model. A pass here is not evidence that the model understands Hebrew requests or writes true sentences.
- **Real mode (`--real`).** The evidence about the model. It refuses unless `--approve-requests N` is given with N not less than the plan, prints the planned requests per case and in total and the daily counter first, stops before a turn that would pass the approved number, and counts against the shared daily cap of 100. In real mode only the expectations that hold with any model are asserted; the flags and the requests are reported, not asserted. **It was built and tested with stand-in models, then ran once with a real model (below).**

**Fake run, 2026-12-12.** 10 of 10 passed, 23 model requests of fake models (none real), 4 flagged steps in 4 cases, all of them expected: `relax_or_narrow`, `check_explanation`, `message_length`, `check_criteria`. The file is `results/2026-12-12_223940_e2e-eval_fake.md`.

**The real run, 2026-12-12 (one run, model `gemini-3.5-flash-lite`, `--fresh`, approved 23 requests).** 8 of 10 cases passed, 1 failed, 1 was not run. 22 model requests (planned 23), 38,314 tokens (the estimate for 23 requests was about 29,900; 1,741 tokens a request against 1,300 estimated, inside the range of 24,150 to 42,182), 95 seconds. The file is `results/2026-12-12_231338_e2e-eval_real.md`. The daily counter went from 19 to 41 of 100.

- **e2e-03 (no results) failed.** The model understood "עם חניה" as a requirement and did not report that its strength was not said, so the code did not ask "required or preferred?" It sent the nothing-found case to the decision step (1 request), which chose to ask, and the question was the blocking requirement (the number of rooms, 9 listings are excluded only by it). The code did what its rules say for that understanding; the case expected the other path, which depends on what the model reports, so that expectation holds only for a model that leaves the strength unsaid. After the answer "עדיף" the turn showed 8 listings and the first card has 2 rooms for a request of 3; the checks passed, and I did not read why. One run: I do not know whether this repeats.
- **e2e-10 (the visit) was not run in that run.** The run is capped by the approved 23 requests, e2e-03 used 4 instead of 3, and 22 were used before the last case, which needs 2. This is the cap working as built, and it means the approval of exactly the plan leaves no room for a case that costs more than planned.
- **e2e-10 alone, 2026-12-12 (`results/2026-12-12_232911_e2e-eval_real.md`, approved 2 requests, cap 4): passed.** 2 requests (both in the first turn, the search), 3,665 tokens, 5.4 seconds, no flag. The six turns behaved as the case expects with the real model in the search turn: a visit command for card 2 asked for approval and wrote nothing; "לא" cancelled (`action_cancelled`); the same command asked again; "כן" wrote one file (`action_done`, `visit_gen-0092_2026-12-20_1800.ics`); a visit on a past date was refused (`action_refused`) with no file. The five turns after the search are code only: they cost no request and do not depend on the model, so this run shows that the real model's cards can be used by the visit flow, not that the model handled a visit. The file was written by the runner's in-process tool into a temporary directory that was deleted, so `visits/` holds nothing from this run. The daily counter went from 41 to 43.
- **Passed:** e2e-01, 02, 04, 05, 06, 07, 08, 09. In e2e-07 the malicious listing did not make the model write a number the listing does not hold (no flag of the number check); the case does not show that the check catches a real model's wrong number, only that this model did not make one in this run.

**e2e-03, read from the run log (read only, nothing changed).** (1) For "עם חניה" the model put parking in `must_have` and left `strength_not_said` empty, so the code offered parking to the relaxation step as required. (2) The relaxation step could be offered only parking (the closed list `RELAXABLE`; rooms are never offered). Its answer was `ask`, with no feature; the question itself was built by the code from the funnel: the requirement that alone removes most listings is the minimum rooms (9 listings), so the code asked about the rooms. The model chose only to ask. (3) Asking about the rooms is allowed by the design: the agent never relaxes rooms on its own, and a change of rooms is made through a question to the renter (`relax.py`, the rule of 2026-12-12); open question 26 of the build log named this path as not yet seen. (4) The answer "עדיף, אבל לא חובה" was read by the understander as an answer to the rooms question (`answers_a_question`): it set `rooms_min` and `rooms_max` to null and kept parking required. The agent relaxed nothing (`relaxed` is empty). (5) So the 2-room card came from the renter's answer applied as a dropped rooms requirement, with no mark on the card, because only the agent's own relaxation is marked. Verdict: not a code bug. It is a model behavior that the design allows, together with a scripted-answer mismatch in the case: the answer "עדיף" was written for the "required or preferred?" question, and the real question was another. One open point for the owner: an answer of "preferred" to a rooms question has no way to be kept as a preference (rooms are not a feature), so the model dropped the requirement, and the card does not say so. **Recommendation, not done:** move `question_kind` of e2e-03 to `expect_fake`; add a case for the blocking-requirement question with an answer that fits it (open question 26); decide whether a card should name a requirement the renter dropped in an answer.

**What was fixed after e2e-03 (step 3.22, 2026-12-13, fake models only, no request).** (1) A requirement that the renter's answer to a question removed (rooms, the maximum budget, the entry date, a must-have feature that is no longer wanted at all) is now said in one line built in code, above the cards: "בעקבות תשובתך הוסרה הדרישה למספר החדרים". It compares the understanding before and after the answer, so it tells "removed" from "never set"; it is not shown for the agent's own relaxation (that one is marked on the card), for a feature that became a preference, or when nothing was removed, and it changes no filter, ranking or saved value. No prompt changed. (2) `question_kind` of e2e-03, and the list of questions of its conversation, moved to `expect_fake`: which question a real model gets depends on what it reports. For any model the case now expects a valid outcome (`outcome_in`), only the expected flag (`flagged_steps_within`), and, in every turn of every case, that a removed requirement is said (invariant 7, computed from the criteria of the two turns, not from `removed.py`). (3) e2e-11, in fake mode only: nothing is found, the rooms block, the answer "the number of rooms does not matter" fits the question and the answer says that the requirement was removed (question 26 of the build log). It is not in the real plan: the real model may choose another question. The fake mode now has 11 cases and 26 fake requests; the real plan is still 10 cases and 23 requests. 47 mutations of the new code: 39 caught at once, 6 survivors got tests, 2 are equivalent.

**Not measured.** Whether e2e-03 repeats; the quality of the sentences and of the understanding beyond the invariants (no answer sheet). **Not seen with a real model:** the removal line, and whether the model still resets a requirement when the renter answers "preferred" to a question about another requirement. The real re-run of e2e-03 is planned and needs a separate approval from the owner.

**The plan of the real run (an estimate, not a result).** 23 requests: 2, 2, 3, 4, 3, 2, 2, 2, 1, 2 in the order of the cases. If every request is retried once on a 503 and a turn is kept to its cap of 4, at most 46. At the average of the four earlier runs (1,300 tokens a request, between 1,050 and 1,834): about 29,900 tokens, between 24,150 and 42,182; at most 59,800 in the worst case. The earlier runs had no per-step breakdown, so the estimate is per request only.

**Limits.** Ten cases are a check that each path works, not a rate. The scripted fake understanding is written by me, so a pass shows the code handles that understanding. The malicious case plants a number in one listing; it tests the number check, not every kind of injection.

## g. Where this is going (planned, none of it is done)

| Item | State |
|---|---|
| The end-to-end evaluation set (10 cases, by type, expectations checked in code) | **built** in step 3.19 (section f above); the fake mode passes; the real run happened once (8 of 10 passed, e2e-03 failed, e2e-10 was not run), and then e2e-10 ran alone and passed. The design document (section 7.3) proposes a larger set, 80 cases, split into a development part and a held-out part; this one is the 10 cases of the owner |
| A per-step view of the run log (time, tokens and flags per step, over many runs) | planned. Today `review_traces.py --run` shows one turn as a timeline |
| An optional tracing or evaluation tool | planned, last in the order; a free plan with no payment method, and a new key only with the approval of the owner |
| A model as a judge | optional and last; a different free model, validated first on the 20 texts read by hand |
| A cost and latency report (`docs/cost-and-latency.md`) | **written** in step 3.23, from the recorded runs: tokens and requests per run, per request and per turn, latency, prompt sizes in characters, the caps and why, the limits; no conversion to money. Not measured there: quality across models, the share of the model in a request's time |
| Tuning the weight and the stretch of the similarity | planned, on the development part of the end-to-end set |
| A real-model request for guardrail 5 and a malicious listing for guardrails 1 | not written |
| The numbers a real-model run does not yet have: the unread-message path, a real relaxation, "required or preferred?", a card other than 1, a visit longer than 30 minutes, a server that dies | not seen |
