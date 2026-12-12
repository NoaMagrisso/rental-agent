# Cost and latency

What the agent cost in model requests and tokens, how long its turns took, how big its prompts are, where the design saves tokens and what each saving costs, and what none of this proves. Every number comes from a file named next to it. Where something was not measured, this page says "not measured". There is **no conversion to money**: no price per token is set, the agent has no billing account, and it runs on a free tier.

**Read the sample first.** The numbers below come from 6 real sessions of the agent: 4 runs of the agent and 2 runs of the end-to-end set, 48 recorded model requests, one model (`gemini-3.5-flash-lite`), one provider, one free tier. That is enough to show what a turn looks like, not enough for a rate, a confidence interval or a promise about another day or another model.

Related: [evaluation.md](evaluation.md) (what was evaluated, layer e is the run log), [architecture.md](architecture.md) (the steps named below), [files.md](files.md) (every file), [build-log.md](build-log.md).

## 1. How a request and a token are counted

- **A request** is one call of the model API. A retry after a 503 is another request. A failed request counts as a request and adds no tokens. The agent's own daily counter (`request_budget.DailyCounter`, file `cache/agent-daily-requests.json`, local date, the agent only) counts the same way: it holds 43 for 2026-12-12, and the logs of that day add up to the same number (12 + 5 + 2 requests of the agent runs 2 to 4, and 22 + 2 of the end-to-end set). The counter does not see the scripts that generate or extract data.
- **Tokens** are the numbers the model API reports for a call (`usage_metadata`: `prompt_token_count`, `candidates_token_count`, `total_token_count`), summed by `llm_client.py` into `stats`. They are not estimated by the project. A call that reports no count goes to `calls_without_usage` and adds nothing ("unknown is not 0"); it was 0 in every saved extractor run. No thinking setting and no output limit are set in the code.
- **In every run below, total tokens equal prompt tokens plus output tokens.** About 90% of the tokens are prompt tokens (65,794 of 73,190).
- **The run log** (`run_log.py`, one JSON line per turn) records for every model step `ms` and `usage` (api calls, cache hits, prompt, output and total tokens). `runs/` is outside git, so runs 1 to 4 are checkable only on this machine and through the build log entries named below; the end-to-end runs are also in `results/`.

## 2. Tokens and requests per real run

All runs: `gemini-3.5-flash-lite`, free tier, `--fresh` (no cached answer).

| Run | Date | Source | Turns | Requests | 503 | Prompt tokens | Output tokens | Total tokens |
|---|---|---|---|---|---|---|---|---|
| Agent run 1 | 2026-12-11 | `runs/agent-runs.jsonl`; build log 13 | 3 | 5 | 1 | 4,876 | 915 | 5,791 |
| Agent run 2 | 2026-12-12 | `runs/agent-runs.jsonl`; build log 21 | 5 | 12 | 4 | 11,335 | 1,267 | 12,602 |
| Agent run 3 | 2026-12-12 | `runs/agent-runs.jsonl`; build log 24 | 3 | 5 | 0 | 8,317 | 851 | 9,168 |
| Agent run 4 (a visit) | 2026-12-12 | `runs/run4-visit.jsonl`; build log 26 | 6 | 2 | 0 | 3,339 | 311 | 3,650 |
| End-to-end set, real run | 2026-12-12 | `results/2026-12-12_231338_e2e-eval_real.json`; `runs/e2e-eval-runs.jsonl`; build log 30 | 13 | 22 | 0 | 34,614 | 3,700 | 38,314 |
| e2e-10 alone | 2026-12-12 | `results/2026-12-12_232911_e2e-eval_real.json`; build log 30 | 6 | 2 | 0 | 3,313 | 352 | 3,665 |
| **Total** | | | **36** | **48** | **5** | **65,794** | **7,396** | **73,190** |

- The four agent runs alone: 24 requests, 31,211 tokens (the README table). The two end-to-end runs: 24 requests, 41,979 tokens.
- Run 1 used 5 of the 8 requests approved; run 2 used 12 of 18; the end-to-end run used 22 of 23. The approved number is a cap, not a forecast.
- The 5 failed requests (10% of 48) were all in the first two sessions: 1 explanation (run 1), 1 relaxation decision, 1 understanding that then succeeded, and 2 attempts of one understanding that both failed (run 2, conversation 4, turn 1; the turn ended `not_understood` and cost 0 tokens).
- The README says "about 1,160 per request" for run 1: that is 5,791 / 5 requests, with the failed request in the denominator. Per successful request it is 5,791 / 4 = 1,448. Over all 43 successful requests of the table: 73,190 / 43 = 1,702 tokens.
- **A forecast that was wrong.** The plan of the end-to-end run estimated about 29,900 tokens for 23 requests (1,300 per request, from the four agent runs: `run_e2e_eval.EARLIER_RUNS`). The run used 38,314 for 22 requests, 1,741 per request, 28% above the estimate. Two reasons are visible in the data: the average of the earlier runs counted 5 failed requests with no tokens, and run 1 had a shorter understanding prompt (section 4). `run_e2e_eval.estimate_tokens` is this per-request average; it is not a prompt-size estimator.
- **Building and measuring the data** (not the agent; each from its file in `results/`): the text stage wrote 200 texts in 46 requests (48 API calls), 136,942 tokens (112,215 prompt, 24,727 output; `2026-12-08_030355_..._text-stage-4.json`). The cost extractor on 200 listings: prompt 1, 247 API calls and 10 cache hits, 87,214 tokens; prompt 2, 207 calls, 86,281 tokens; prompt 3, 251 calls and 341 cache hits, 96,256 tokens (`..._extractor-1/2/3.json`). The extractor's output tokens (48,215 to 48,748) are at least as many as its prompt tokens (38,066 to 47,866), the opposite of the agent, where about 90% are prompt tokens. The Hebrew test runs (10 listings each) are not summarized here.

### Per request, by step

Successful requests only (43 of 48). Tokens as reported by the API.

| Step | n | Prompt tokens: min / median / max | Output tokens: min / median / max |
|---|---|---|---|
| understanding, first message of a conversation | 20 | 1,023 / 1,500 / 1,516 | 181 / 203 / 223 |
| understanding, a message that answers a question | 4 | 1,675 / 1,678 / 1,711 | 208 / 209 / 219 |
| explanation (one request for up to three listings) | 17 | 1,446 / 1,797 / 1,845 | 97 / 135 / 303 |
| relaxation decision | 2 | 278 / 295 / 312 | 17 / 17 / 17 |
| all | 43 | 278 / 1,516 / 1,845 | 17 / 196 / 303 |

The spread has known causes and some unknown ones. Understanding at prompt version 2 (3 requests, run 1) was 1,023 to 1,056 prompt tokens; at version 5 (4 requests) 1,425 to 1,452; at version 7 (13 requests) 1,485 to 1,516. The explanation of version 2 (1 request) had 303 output tokens; of version 3 (16 requests) 97 to 190. How many listings were in each explanation request, and how long their texts were, is not separated in this table, so the spread of the explanation is not explained.

### Per turn and per conversation

- **A turn of two requests that answered** (understanding and explanation, no retry): 3,427 to 3,822 tokens, median 3,664 (n = 15).
- **A turn that ended in a question**, 1 request (the question is built in code): 1,700 (run 3) and 1,707 (e2e-05). With a relaxation decision first: 2,017 (e2e-03, 2 requests) and 1,987 (run 2, 3 requests, one of them failed).
- **A turn that found nothing, or a place not in the data**, 1 request: 1,274 (run 1), 1,684 (e2e-09).
- **A turn that was not understood** and failed on 503 twice: 0 tokens, 2 requests on the daily counter. A turn that was not understood with no 503: 1,204 (run 1, conversation 3, Haifa, before the outcome `place_not_in_data` existed).
- **Turns with a retry** cost the same tokens as without (a failed attempt adds none), plus one request on the counter and the wait of the retry.
- **A conversation:** one answered turn, 3,313 to 3,822 tokens. A question and its answer (two turns): 5,134 (e2e-05), 5,522 (run 3, conversation 2), 5,802 (e2e-03). Two answered turns: 7,329 (e2e-04). These are single samples; there is no per-conversation distribution.
- **A turn with no model request costs no tokens:** see section 3.

## 3. Latency

Time is the `ms` the run log records for a step or a whole turn. The sample is small and the runs were scripted turns, one after another.

### Per request

| Step | n (one API call, no retry) | ms: min / median / max |
|---|---|---|
| understanding, first message | 19 | 1,440 / 3,985 / 4,970 |
| understanding, answer to a question | 4 | 4,351 / 4,530 / 5,157 |
| explanation | 16 | 3,598 / 4,103 / 4,629 |
| relaxation decision | 1 | 4,043 |

A step that needed a retry took 7,267 (understanding), 11,346 (explanation) and 8,466 (relaxation decision) ms: the failed attempt, the wait before the retry (5 s by default, `llm_client.FIRST_WAIT_SECONDS`) and the second attempt.

**The recorded time includes a wait of the client.** `llm_client._wait_for_rate_limit` keeps at least 4.5 s (`MIN_SECONDS_BETWEEN_CALLS`) between two calls, because the free tier allows 15 requests per minute, and the step time wraps that call. The data fits it: 9 of 40 single-call steps took under 3 s (1,440 to 2,756 ms), the first request of a session or after a pause; the other 31 took 3.6 to 5.2 s, in a range that sits around the 4.5 s spacing. The log does not separate waiting from model time, so the share of the model itself is **not measured**; the 1.4 to 2.8 s of the requests with no wait is the only direct hint of it. A person typing a message between turns would wait less than these scripted runs did.

### Per turn

| Kind of turn | n | ms: min / median / max |
|---|---|---|
| 2 requests, no retry | 16 | 5,426 / 8,753 / 9,212 |
| 1 request, no retry | 5 | 1,478 / 4,023 / 4,802 |
| a turn with a retry | 4 | 7,307 / 11,008 / 14,346 |

Per run, in the order of the turns: run 1, 14.3, 4.0 and 1.9 s; run 2, 11.5, 10.6, 5.4, 7.3 and 9.1 s; run 3, 5.5, 1.5 and 8.5 s; run 4, 5.4 s for the search turn. The whole end-to-end real run took 95,249 ms for 13 turns and 22 requests; e2e-10 alone took 5,443 ms. The per-turn numbers are the same numbers as in [evaluation.md](evaluation.md), layer e.

### Turns and steps with no model

These cost no tokens and no requests on the counter.

- **A visit command, the approval, a "no", an approval and a refusal** (a turn of `actions.py`): 3 to 13 ms in run 4 and 2 to 4 ms in the end-to-end runner. The first visit command of run 4 took 2,284 ms, of which the `preview_visit_event` call was 2,270 ms; the server (`mcp_server.py`) starts as a subprocess at the first visit command, so this is the one call that went through the real process. The time to start the server was not measured separately. In the end-to-end runner the tool runs in the process (a temporary directory), which is why its calls took 0 to 4 ms.
- **A message over 1,000 characters** (`message_too_long`): 0 ms and 0 tokens (e2e-08).
- **The steps of code inside a turn** (`check_criteria`, `route`, `check_explanation`, `relax_or_narrow`, `ask_user`, the checks of an action): 0 to 4 ms each. `search`, which asks the local embedding model for a similarity, took 1 to 237 ms, median 3 ms (n = 22). The question to the renter is a template in code (`questions.py`): the turn that asks it has only the understanding request.
- **What no real run has measured:** the embedding model's load time (it is local, on the CPU, and no request is made), and any step of a long conversation.

## 4. Prompt sizes

**There is no function in the project that estimates the tokens of a prompt.** `llm_client.py` counts only what the API reports, and `run_e2e_eval.tokens_per_request` is an average per request of earlier runs. So the sizes below are **characters of the text that `build_prompt` makes today, not tokens and not the API count**. They were measured offline with a throwaway script (not saved in the repo; it imports `understand`, `explain` and `relax`, calls no API and no network). No ratio between characters and tokens is claimed: the prompt is Hebrew and English mixed, and the API counts also the schema that the SDK sends.

| Prompt (version today) | Fixed rules, characters | `build_prompt` with a one-letter message and nothing else, characters | What is added at run time |
|---|---|---|---|
| Understanding (7) | 4,407 | 5,488 (5,824 UTF-8 bytes): the rules, today's date, the feature names, the cities and neighborhoods of `data/locations.json`, "nothing understood yet", no question | the renter's message (at most 1,000 characters), the understanding so far (a JSON of the criteria), the question asked before the message |
| Explanation (3) | 2,252 | 2,277 with no listing | per listing, its fact lines and its own text; the 200 texts of `corpus/seed-2126-text-v1` are 40 to 338 characters (median 162, mean 159.6); the fact lines were not measured |
| Relaxation decision (1) | 875 | 1,094 with one option | the renter's messages, one line per option offered (up to 5, the closed list `RELAXABLE`) |

Next to them, the API's own prompt tokens (section 2): understanding, first message, 1,485 to 1,516 at version 7; explanation 1,446 to 1,845; relaxation decision 278 to 312. The understanding prompt grew by about 400 tokens between version 2 (1,023 to 1,056) and version 5 (1,425 to 1,452): what was added after the first real run (rules for the renter's facts, for free text, for dates, what the budget covers, features named with no strength, the question asked before the message) is paid in every understanding request. The prompt versions 3, 4 and 6 never ran alone, so the growth cannot be split among them.

## 5. Where tokens are saved by design, and what each saving costs

| Choice | What it saves | What it costs | Evidence |
|---|---|---|---|
| The questions to the renter are built in code (`questions.py`), the list of what may be asked is closed, code decides when | A question turn is 1 request, not 2 or 3, and no model request to word a question | Fixed wording; a question outside the list cannot be asked. In run 2 the model picked a blocking-requirement question that was not on the list of answers prepared for the run, and the run stopped there | 1,700 and 1,707 tokens for a turn that asked; evaluation.md, layers d and f |
| The card, the reasons a listing fits and what it leaves open are built in code; the model writes at most one sentence per listing about what only the text says | The explanation request carries only facts and the text, and its output is one short sentence per listing: 97 to 190 output tokens at version 3 | The model can no longer give a reasoned verdict; one failed number check removes the model's sentences for every listing of the answer (all or nothing). The saving against the version in which the model gave the reasons is **not measured**: version 2 and version 3 were not run on the same listings | table in section 2; evaluation.md, layer c |
| Caps per turn: 4 model requests, 8 steps, 4 tool calls; a model step starts only if all its attempts fit | A turn cannot loop or retry without limit; the worst turn is bounded | A turn that reaches a cap ends without the model's sentence (open question 10 of the build log); no cap was reached in a real run, so the cost of a cap is untested | `request_budget.py`, `agent.py`; README, guardrail 4 |
| A cap per day: 100 requests by the agent's own counter, against 500 per day of the free tier | Keeps room for the scripts that share the key. At 2 requests per ordinary turn, 100 requests are at most 50 ordinary turns (arithmetic, not observed) | The counter sees only the agent, so the provider's quota can be used up while the counter is low | `DAILY_REQUEST_CAP`; build log 11 |
| A free tier, and the model chosen by its quota | No payment method, no charge. The first choice, Flash, was dropped after reading the limits in the account on 2026-11-20: Flash 5 requests per minute and 20 per day, Flash Lite 15 per minute and 500 per day (250K tokens per minute for both). The binding limit is the requests per day, not the tokens | The Hebrew quality of Flash Lite was checked only by a small test (10 listings) and by indirect evidence; Flash was not run on the same cases, so **quality across models is not measured**. The limits change often and were not read again for this page | design-requirements.md, section 8.3; build log 05 |
| At least 4.5 s between real calls (`MIN_SECONDS_BETWEEN_CALLS`) | Never passes 15 requests per minute | Adds up to 4.5 s of waiting to a turn (section 3) | `llm_client.py` |
| A message over 1,000 characters is refused, not cut (`MAX_MESSAGE_CHARS`; guardrail 6) | The input of the understanding request is bounded, and the messages that are sent again with every request cannot grow without limit in one message; a refused message costs 0 requests | The renter must shorten it; 1,000 was not compared with real messages, and the number of turns is not limited, so the length of a whole conversation is not bounded (open question 22) | e2e-08: 0 ms, 0 tokens |
| A retry only on 503, at most 2 attempts per agent step | A failed step cannot multiply requests | A turn can fail: run 2, conversation 4, turn 1 | 5 of 48 requests failed |
| A disk cache in `llm_client`, bypassed by `--fresh` | A repeated call adds no request and no tokens: 341 cache hits in the third extractor run | A measurement run needs `--fresh`, or it measures the cache | extractor-3 result |
| The embedding model is local, on the CPU, and the search is exact in NumPy | The similarity makes no request and no token; no vector database to run | CPU time, small at 200 listings (the `search` step, median 3 ms); an exact search grows with the number of sentences, and it was not measured at a larger size. Quality: precision at 5 of 0.56 on 15 queries, one run | evaluation.md, layer b |
| `CLAUDE.md` and the build log were cut (the coding agent's usage, not the product's) | See the next paragraph | Details moved to `docs/files.md` and `docs/build-log/`, opened only when needed | commit `87b8cee` |

**The trim of the coding agent's files** (commit `87b8cee`, measured with `git show` on the file before and after, in characters). `CLAUDE.md`: 36,075 characters (172 lines) to 8,898 (96 lines). `docs/build-log.md`: 322,637 characters (2,310 lines) to 23,203 (136 lines). The 8,898 is a little above the 8.5k that was said in the task; this is the number from git. Both files have grown since: today (HEAD) `CLAUDE.md` is 12,230 characters and the top of the build log 48,029, because the status table and the rules kept growing. The reason for the trim is in the interview line "I looked at what consumed the usage limit": the whole context is sent again with every request, `CLAUDE.md` had reached about 9k tokens per request (read from the usage panel, an estimate), and the build log was read in parts of up to 37k tokens again and again. The text was moved, not rewritten, and a script checked that each of the 2,083 original lines appears in the new files. **The effect on the coding agent's usage after the trim was not measured**: no usage-panel numbers after it were recorded, so there is no before and after in tokens, only in characters. The coding agent's usage is a separate limit from the product's model requests and is not part of the tables above.

## 6. Quality against cost

| Choice | What is gained | What is given up | Measured? |
|---|---|---|---|
| A free model (`gemini-3.5-flash-lite`) | Zero money, a quota of 500 requests per day | A weaker model than the larger ones of the same family may be; 503 errors (10% of the requests here); the Hebrew understanding errors found by hand in run 1 | Quality on 10 hard listings (the Hebrew test) and the extractor on 200 listings, one model. **No other model was run on the same cases.** |
| A local embedding model on the CPU (`multilingual-e5-base`) | No request, no token, no key; it runs offline | The similarity is weak for some features ("bright" scored P@5 0.24); a larger or hosted model might do better | One run, 15 queries, one model; no other embedding model was compared |
| An exact search in NumPy, no vector database | Nothing to run or pay for; the result is exact and reproducible | Linear in the number of sentences | The size of 200 listings only |
| Code for what must be correct (costs, filters, ranking, questions, the number check), the model for language | Fewer model requests per turn (2, not 3 or more) and every rule has a unit test | Less flexible wording; a claim in words is not checked by the number check | 1,910 unit tests, 4 real runs of the agent and one end-to-end run |

## 7. Limits

- **A small sample.** 6 real sessions, 48 requests, 36 turns, one day (2026-12-11 and 2026-12-12). The medians above are medians of 4 to 20 values. There are no confidence intervals and none are computed: with a sample like this they would say little.
- **One model and one provider.** Nothing here says how another model, another day or a paid tier behaves. The latency in particular depends on the provider's load at that time and on the client's own wait.
- **A free tier can fail.** A 503 is a temporary overload, not a bug; 5 of 48 requests got one, all in the first two sessions. The free tier's limits were read once, on 2026-11-20, and not checked again for this page.
- **The runs are scripted and, for the end-to-end set, back to back.** The latency of a person typing, and the tokens of a long conversation, were not measured. No conversation had more than 2 turns that used the model.
- **The prompt versions differ between runs.** Run 1 used understanding version 2 and explanation version 2; runs 2 to 4 and the end-to-end runs used version 5 or 7 and explanation version 3 (runs 2 to 4: 5, 7, 7; end-to-end: 7). A comparison across runs mixes the prompt and the day.
- **No answer sheet for the agent,** so cost is never set against quality per request.
- **The numbers of this page were computed by a throwaway script over the fields `steps[].usage`, `steps[].ms` and `totals` of the run logs, and by reading the results files.** To check them, sum those fields.
