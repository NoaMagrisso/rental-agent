"""Step 3a: how well does the extractor read the costs from the listing text?

The model reads the listing text only (owner_description), never the structured fields, and
answers with TextCosts: vaad, arnona, parking and broker fee. Plain code then compares each cost
with what the text says, according to the answer sheet of the frozen corpus
corpus/seed-2126-text-v1/ (answers.json, read only here, never sent to the model).
This is not an LLM-as-judge.

What the text says comes from the plan of each cost (its state, one of seven). Merging the text
with the field, and flagging a conflict between them, is a later step in code; it is not measured here.

The quota is protected (Noa, 2026-12-10): up to 3 attempts per listing, a retry only on 503,
every other error stops the run at once, and a hard cap of 350 requests counts every attempt
of every process of this run. A stopped run resumes from the disk cache.

Run (calls the model, only with Noa's explicit approval):
    python step3a_cost_extraction.py

Re-score a saved run with the current scoring rule (no model, no network):
    python step3a_cost_extraction.py --rescore results/<run>.json
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from google.genai import _transformers

from llm_client import MODEL_ID, generate_structured, stats
from schemas import TextCosts
from text_plan import STATES

CORPUS_DIR = Path("corpus/seed-2126-text-v1")
RESULTS_DIR = Path("results")
COSTS = ("vaad", "arnona", "parking", "broker_fee")

# Bump the version by hand every time PROMPT_TEMPLATE or TextCosts changes.
# Version 1 was the rules of prompt v2 (step0_hebrew_test.py) as they are: a baseline.
# Version 2 (Noa, 2026-12-10), exactly two changes: the rule "a listing published by the owner means
# no broker fee" is removed (the extractor reads the text only: none only when the text says so),
# and WORDING_RULE is added.
# Version 3 (Noa, 2026-12-10), exactly one change: VAGUE_CHARGE_RULE is added (the meaning of the L03
# decision of step 0.3, the same as scoring rule 2).
EXTRACTOR_PROMPT_VERSION = 3
WORDING_RULE = "- When the listing describes a cost in words without a number, copy those words from the listing into 'wording'.\n"
VAGUE_CHARGE_RULE = (
    "- When the listing describes the vaad or the arnona only in vague words, without a number, the charge exists "
    "and its amount is not stated: answer 'extra' with amount null, and keep those words in 'wording'.\n"
)
PROMPT_TEMPLATE = (
    "Extract the costs from this Hebrew rental listing. "
    "If something is not written, answer 'unknown' or null. Do not guess.\n"
    "Rules for the status of a cost:\n"
    "- 'included' only if the listing names that cost as included, or says the price includes everything. "
    "A general phrase that some bills or expenses are included does not say which ones: answer 'unknown'.\n"
    + WORDING_RULE
    + VAGUE_CHARGE_RULE
    + "\nListing:\n{listing_text}"
)

# What the text alone says about a vague wording. The rule changed after the first run (Noa, 2026-12-10).
# 1: every vague wording is unknown, with the wording kept (data/text_plan.md as it was on 2026-12-08).
# 2: a vague vaad or arnona is a charge with no amount: extra, no amount, the wording kept. This is the
#    meaning of the L03 decision of step 0.3 ("there is a vaad, small, paid separately"), which predates
#    the run. Parking and broker fee wordings stay unknown (broker fee wordings are an open question).
SCORING_RULES = {
    1: "a vague wording is unknown, with the wording kept",
    2: "a vague vaad or arnona is extra with no amount, the wording kept; other vague wordings stay unknown",
}
SCORING_RULE = 2
VAGUE_CHARGE_COSTS = ("vaad", "arnona")

# The quota policy approved for this run (Noa, 2026-12-10).
MAX_ATTEMPTS = 3
RETRY_STATUS_CODES = frozenset({503})
REQUEST_CAP = 350
PROGRESS_FILE = Path("cache") / f"step3a-extractor-{EXTRACTOR_PROMPT_VERSION}-progress.json"

# A cell with fewer costs than this is marked in the report: too few to read a rate from.
# Our decision, no source.
SMALL_CELL = 10

# Compared exactly; together with the wording (when one is expected) they decide whether a cost is correct.
EXACT_PARTS = ("status", "amount", "months_of_rent")
# Reported in its own column, outside the cost's correctness: the writer was told "לחודש",
# but check_text does not check that it was written (Noa, 2026-12-10).
PERIOD_PART = "period_months"
PARTS = EXACT_PARTS + ("wording", PERIOD_PART)
ANSWER_KEYS = ("status", "amount", "period_months", "months_of_rent", "wording")
# States in which the text says nothing about the cost: the right answer is unknown.
SILENT_STATES = ("field_only", "not_mentioned")


class RequestCapReached(RuntimeError):
    """The next listing could pass the request cap of this run."""


def build_prompt(listing: dict) -> str:
    """The listing text only. No field, no answer-sheet key."""
    return PROMPT_TEMPLATE.format(listing_text=listing["owner_description"])


def expected_from_text(cost_plan: dict, cost: str, rule: int = SCORING_RULE) -> dict:
    """What the text alone says about one cost, from its plan in answers.json, under a scoring rule."""
    if rule not in SCORING_RULES:
        raise ValueError(f"unknown scoring rule {rule!r}")
    state = cost_plan["state"]
    answer = dict.fromkeys(ANSWER_KEYS)
    if state in ("field_only", "not_mentioned"):
        answer["status"] = "unknown"
    elif state in ("text_only", "both_match", "both_conflict"):
        # In both_conflict the text amount is the conflicting one; that is what the text says.
        answer.update(
            status=cost_plan["text_status"],
            amount=cost_plan["text_amount"],
            period_months=cost_plan["text_period_months"],
            months_of_rent=cost_plan["text_months_of_rent"],
        )
    elif state == "vague":
        charge = rule >= 2 and cost in VAGUE_CHARGE_COSTS
        answer.update(status="extra" if charge else "unknown", wording=cost_plan["wording"])
    elif state == "negation":
        answer["status"] = cost_plan["expected"]["status"]
    else:
        raise ValueError(f"unknown state {state!r}")
    return answer


def compare(expected: dict, got: dict) -> dict:
    """Part by part. The wording passes when the model's wording contains the expected one."""
    parts = {part: got[part] == expected[part] for part in EXACT_PARTS}
    if expected["wording"] is None:
        parts["wording"] = None
    else:
        parts["wording"] = got["wording"] is not None and expected["wording"] in got["wording"]
    parts[PERIOD_PART] = got[PERIOD_PART] == expected[PERIOD_PART]
    parts["correct"] = all(parts[part] for part in EXACT_PARTS) and parts["wording"] is not False
    return parts


def score(
    answers: list[dict], outputs: dict[str, dict], texts: dict[str, str] | None = None, rule: int = SCORING_RULE
) -> list[dict]:
    """One row per listing and cost. A listing without an output is an error, never skipped."""
    rows = []
    for record in answers:
        listing_id = record["listing_id"]
        output = outputs[listing_id]
        for cost in COSTS:
            cost_plan = record["text_plan"]["costs"][cost]
            expected = expected_from_text(cost_plan, cost, rule)
            got = {key: output[cost][key] for key in ANSWER_KEYS}
            rows.append(
                {
                    "listing_id": listing_id,
                    "cost": cost,
                    "state": cost_plan["state"],
                    "expected": expected,
                    "got": got,
                    "parts": compare(expected, got),
                    "evidence": output.get("evidence", ""),
                    "text": (texts or {}).get(listing_id, ""),
                }
            )
    return rows


def summarize(rows: list[dict]) -> dict:
    """[correct, n] per state and cost, and per part and cost."""
    by_state = {state: {cost: [0, 0] for cost in COSTS} for state in STATES}
    by_part = {part: {cost: [0, 0] for cost in COSTS} for part in PARTS}
    for row in rows:
        cell = by_state[row["state"]][row["cost"]]
        cell[0] += row["parts"]["correct"]
        cell[1] += 1
        for part in PARTS:
            result = row["parts"][part]
            if result is None:
                continue
            by_part[part][row["cost"]][0] += result
            by_part[part][row["cost"]][1] += 1
    return {"by_state": by_state, "by_part": by_part}


def _cell(correct: int, n: int) -> str:
    if n == 0:
        return "—"
    mark = "*" if n < SMALL_CELL else ""
    return f"{correct}/{n} ({round(100 * correct / n)}%){mark}"


def _answer_text(answer: dict) -> str:
    return ", ".join(f"{key}={value}" for key, value in answer.items() if value is not None) or "—"


NOTES = [
    "The extractor is the free tier of Gemini 3.5 Flash Lite (15 requests a minute, 500 a day). One run only.",
    "The numbers may be optimistic: the texts were written by the same model family that reads them, "
    "and the prompt rules (v2) were written after seeing the errors of the ten hand-written test listings.",
    "field_only is most of the costs (the text is silent); there the model is right when it says unknown. "
    "A model that answers unknown for every cost scores 564 of 800 (70%) on this corpus and 0% on the costs "
    "the text speaks about (offline check, no model, 2026-12-10). Read the line for those costs, not only the overall one.",
    f"* marks a cell with fewer than {SMALL_CELL} costs (our decision, no source).",
    "period_months is reported apart and does not decide whether a cost is correct: the text was not checked for it.",
    "Read every failure against the listing text before changing the prompt or the answer sheet.",
    "Extractor prompt 2 made two changes in one run (the owner rule removed, the wording line added), "
    "accepted by Noa on 2026-12-10. They touch different fields, with one known exception: a change in the "
    "broker fee wording cannot be traced to one of the two. "
    "Extractor prompt 3 added exactly one line: a vague vaad or arnona is 'extra' with no amount, the words kept.",
]


def render_report(summary: dict, rows: list[dict], meta: dict, rows_rule_1: list[dict] | None = None) -> str:
    """Markdown: a table per state and cost, a table per part, the failures, and the notes.

    rows and summary are scored with the current rule. rows_rule_1, when given, are the same
    outputs scored with rule 1, shown as totals next to the current ones.
    """
    header = "| " + " | ".join(COSTS) + " |"
    separator = "|---" * (len(COSTS) + 1) + "|"
    lines = [f"# Step 3a: cost extraction from text, extractor prompt {meta['extractor_prompt_version']}", ""]

    def total(selected):
        return _cell(sum(row["parts"]["correct"] for row in selected), len(selected))

    def totals(selected):
        spoken = [row for row in selected if row["state"] not in SILENT_STATES]
        silent = [row for row in selected if row["state"] in SILENT_STATES]
        return [
            f"Overall: {total(selected)} costs correct.",
            f"Costs the text speaks about: {total(spoken)}.",
            f"Costs the text is silent about: {total(silent)}.",
        ]

    if rows_rule_1 is not None:
        lines += [f"Scoring rule {SCORING_RULE} (current): {SCORING_RULES[SCORING_RULE]}.", ""]
    lines += totals(rows) + [""]
    if rows_rule_1 is not None:
        lines += [f"The same outputs under scoring rule 1 ({SCORING_RULES[1]}):", ""]
        lines += totals(rows_rule_1) + [""]
        lines += [
            "The scoring rule changed after the first run (Noa, 2026-12-10). Rule 2 gives a vague vaad or "
            "arnona the meaning of the L03 decision of step 0.3, which predates the run: a charge exists, paid "
            "separately, no amount stated. Rule 1 was the wording of data/text_plan.md, which disagreed with it. "
            "The tables below use rule 2.",
            "",
        ]

    lines += ["## By state and cost", "", "| State " + header, separator]
    for state in STATES:
        cells = [_cell(*summary["by_state"][state][cost]) for cost in COSTS]
        lines.append(f"| {state} | " + " | ".join(cells) + " |")

    lines += ["", "## By part and cost", "", "| Part " + header, separator]
    for part in PARTS:
        label = f"{part} (not in correctness)" if part == PERIOD_PART else part
        cells = [_cell(*summary["by_part"][part][cost]) for cost in COSTS]
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    failures = [row for row in rows if not row["parts"]["correct"]]
    lines += ["", f"## Failures ({len(failures)})", "", "| Listing | Cost | State | Expected | Got | Evidence |", "|---|---|---|---|---|---|"]
    for row in failures:
        lines.append(
            f"| {row['listing_id']} | {row['cost']} | {row['state']} | {_answer_text(row['expected'])} | "
            f"{_answer_text(row['got'])} | {row['evidence']} |"
        )

    texts = {row["listing_id"]: row["text"] for row in failures if row["text"]}
    if texts:
        lines += ["", "## Texts of the listings with a failure", ""]
        lines += [f"- {listing_id}: {text}" for listing_id, text in texts.items()]

    lines += ["", "## Notes", ""] + [f"- {note}" for note in NOTES]
    return "\n".join(lines) + "\n"


def check_schema_with_sdk() -> None:
    """Convert the schema with the SDK's own converter, locally, without a model call.

    Raises if the SDK would refuse it (for example gt or lt on a number). Uses a private SDK
    function (_transformers.t_schema), so an SDK upgrade can move it.
    """
    _transformers.t_schema(None, TextCosts)


def _load_progress(path: Path, counter_names) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"totals": {name: 0 for name in counter_names}, "attempts_by_listing": {}}


def extract_all(listings: list[dict], extract, progress_path: Path, stats: dict, cap: int = REQUEST_CAP):
    """Extract every listing, in order. Any error stops the run and is raised.

    The attempts of this process are added to those saved by earlier processes of the same run,
    and saved even when the run stops. Before each listing, the run stops if that listing could
    pass the cap with all its attempts. A listing already answered comes from the cache and costs nothing.
    """
    progress = _load_progress(progress_path, stats)
    saved = dict(progress["totals"])
    start = dict(stats)

    def requests_so_far() -> int:
        return saved["api_calls"] + stats["api_calls"] - start["api_calls"]

    outputs = {}
    try:
        for listing in listings:
            listing_id = listing["listing_id"]
            if requests_so_far() + MAX_ATTEMPTS > cap:
                raise RequestCapReached(
                    f"{requests_so_far()} requests so far; {listing_id} could need {MAX_ATTEMPTS} more, over the cap of {cap}"
                )
            before = stats["api_calls"]
            try:
                outputs[listing_id] = extract(build_prompt(listing)).model_dump()
            finally:
                attempts = stats["api_calls"] - before
                if attempts:
                    by_listing = progress["attempts_by_listing"]
                    by_listing[listing_id] = by_listing.get(listing_id, 0) + attempts
    finally:
        progress["totals"] = {name: saved[name] + stats[name] - start[name] for name in saved}
        progress_path.parent.mkdir(parents=True, exist_ok=True)
        progress_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")
    return outputs, progress


def build_run_record(rows: list[dict], outputs: dict, progress: dict, run_at: str) -> dict:
    manifest = json.loads((CORPUS_DIR / "manifest.json").read_text(encoding="utf-8"))
    return {
        "run_at": run_at,
        "model": MODEL_ID,
        "extractor_prompt_version": EXTRACTOR_PROMPT_VERSION,
        "scoring_rule": SCORING_RULE,
        "prompt_template": PROMPT_TEMPLATE,
        "schema": TextCosts.model_json_schema(),
        "corpus_dir": CORPUS_DIR.as_posix(),
        "corpus_files": manifest["corpus_files"],
        "listings_count": len(outputs),
        "requests": {
            **progress["totals"],
            "listings_with_retries": {k: v for k, v in progress["attempts_by_listing"].items() if v > 1},
            "max_attempts": MAX_ATTEMPTS,
            "retry_status_codes": sorted(RETRY_STATUS_CODES),
            "request_cap": REQUEST_CAP,
        },
        "summary": summarize(rows),
        "rows": _without_text(rows),
        "outputs": outputs,
        "notes": NOTES,
    }


def _without_text(rows: list[dict]) -> list[dict]:
    return [{key: value for key, value in row.items() if key != "text"} for row in rows]


def rescore(saved_path: Path) -> tuple[Path, Path]:
    """Score the outputs of a saved run again, with the current rule and with rule 1. No model call.

    Writes <run>_rescored-rule-<N>.md and .json next to the saved run, which is left as it is.
    """
    saved = json.loads(Path(saved_path).read_text(encoding="utf-8"))
    listings = json.loads((CORPUS_DIR / "listings.json").read_text(encoding="utf-8"))
    answers = json.loads((CORPUS_DIR / "answers.json").read_text(encoding="utf-8"))
    texts = {listing["listing_id"]: listing["owner_description"] for listing in listings}
    outputs = saved["outputs"]
    rows = score(answers, outputs, texts, rule=SCORING_RULE)
    rows_rule_1 = score(answers, outputs, texts, rule=1)
    meta = {"extractor_prompt_version": saved["extractor_prompt_version"]}
    report = render_report(summarize(rows), rows, meta, rows_rule_1=rows_rule_1)

    # Built as strings, not with with_suffix: the model name holds a dot ("gemini-3.5-...").
    stem = f"{Path(saved_path).stem}_rescored-rule-{SCORING_RULE}"
    md_path = Path(saved_path).with_name(f"{stem}.md")
    json_path = Path(saved_path).with_name(f"{stem}.json")
    record = {
        "source": Path(saved_path).name,
        "extractor_prompt_version": saved["extractor_prompt_version"],
        "scoring_rule": SCORING_RULE,
        "scoring_rules": SCORING_RULES,
        "summaries": {"1": summarize(rows_rule_1), str(SCORING_RULE): summarize(rows)},
        "rows": _without_text(rows),
    }
    json_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(report, encoding="utf-8")
    return md_path, json_path


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--rescore":
        md_path, json_path = rescore(Path(sys.argv[2]))
        print(f"Re-scored without the model: {md_path} and {json_path}")
        return
    check_schema_with_sdk()
    listings = json.loads((CORPUS_DIR / "listings.json").read_text(encoding="utf-8"))
    answers = json.loads((CORPUS_DIR / "answers.json").read_text(encoding="utf-8"))
    texts = {listing["listing_id"]: listing["owner_description"] for listing in listings}
    run_at = datetime.now()

    def extract(prompt: str) -> TextCosts:
        return generate_structured(
            prompt,
            TextCosts,
            max_attempts=MAX_ATTEMPTS,
            retry_status_codes=RETRY_STATUS_CODES,
            retry_invalid_output=False,
        )

    outputs, progress = extract_all(listings, extract, PROGRESS_FILE, stats)
    rows = score(answers, outputs, texts)
    rows_rule_1 = score(answers, outputs, texts, rule=1)
    record = build_run_record(rows, outputs, progress, run_at.isoformat(timespec="seconds"))
    record["summary_rule_1"] = summarize(rows_rule_1)
    report = render_report(record["summary"], rows, record, rows_rule_1=rows_rule_1)

    RESULTS_DIR.mkdir(exist_ok=True)
    stem = f"{run_at:%Y-%m-%d_%H%M%S}_{MODEL_ID}_extractor-{EXTRACTOR_PROMPT_VERSION}"
    (RESULTS_DIR / f"{stem}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    (RESULTS_DIR / f"{stem}.md").write_text(report, encoding="utf-8")

    print(report)
    totals = progress["totals"]
    print(f"Requests in this run, all processes: {totals['api_calls']} (cap {REQUEST_CAP}); from cache in this process: {stats['cache_hits']}")
    print(f"Saved to {RESULTS_DIR / stem}.json and .md")


if __name__ == "__main__":
    main()
