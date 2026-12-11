---
name: generate-corpus
description: Use when generating or regenerating the synthetic listing corpus or its texts.
---

# Generate the corpus

The rules live in [docs/data-generation-rules.md](../../../docs/data-generation-rules.md) and the working rules in `CLAUDE.md`. This skill is the order of the steps. It does not repeat the rules.

## 1. Before anything

- Read `docs/data-generation-rules.md` and the last step files in `docs/build-log/` (the index is in `docs/build-log.md`).
- Check that `GENERATOR_VERSION` (`generator.py`) and `WRITER_PROMPT_VERSION` (`text_stage.py`) were bumped for every change since the last saved corpus.
- Run the unit tests: `python -m pytest`. Stop if anything fails.

## 2. The skeleton (no model, no network)

- `python generate_corpus.py --seed <seed> --count <count>` writes to `corpus/seed-<seed>/`.
- It refuses a directory that holds files. Never pass `--overwrite` without Noa's approval: a saved corpus is a committed, measured state.

## 3. The texts (calls the model)

- **Stop and ask Noa first.** Give her the exact command, the count and the tag, and the expected number of requests (one per batch of 5, plus retries) against the free-tier limits (15 per minute, 500 per day).
- Run only the run she approved: `python generate_text_corpus.py --seed <seed> --count <count> --tag <tag>`.
- Never regenerate a frozen corpus (such as `corpus/seed-2126-text-v1/`). A fix applies to the next corpus.
- A 503 is a temporary overload, not a bug; the client retries.

## 4. Manual review

- Draw 20 texts for review, spread over tone and length, with a fixed seed. Save the list and the texts under `docs/samples/`. Save the selection script too, or the sample cannot be redrawn.
- Noa reads them. For each defect she finds, count it over the whole corpus with a read-only script (no model).

## 5. Log new defects

- Add each new defect to `docs/data-generation-rules.md`, following its section "How to add a new defect": ID, example, rule, where it is enforced, status.
- A fix is a separate step: test first, then code, then a version bump. It is not part of the run.

## 6. Record and hand over

- Update the log (the step file in `docs/build-log/`, and the status table in `docs/build-log.md`): the run in its runs table (when, what changed, requests, tokens, failures), what was learned, the limits. No invented numbers.
- Run `git status`, check that `.env` is not listed, and propose a Conventional Commit message with `git add` by file name.
- **Never commit or push.** Noa commits herself.
