"""Step 0, Hebrew test: run the cost extraction on hard listings and compare.

Listings and expected answers live in two separate files on purpose:
the model only ever sees the listings (no answer leakage).

Every run is saved to its own file under results/, together with everything
that can change the outcome (model, prompt, schema), so runs can be compared.

Run:
    python step0_hebrew_test.py            answers come from the cache when possible
    python step0_hebrew_test.py --fresh    every listing is sent to the model again
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from llm_client import MODEL_ID, generate_structured, stats
from schemas import Costs

DATA_DIR = Path("data")
LISTINGS_FILE = DATA_DIR / "hebrew_test_listings.json"
EXPECTED_FILE = DATA_DIR / "hebrew_test_expected.json"
RESULTS_DIR = Path("results")

# Bump the version by hand every time PROMPT_TEMPLATE changes.
PROMPT_VERSION = "v2"
PROMPT_TEMPLATE = (
    "Extract the costs from this Hebrew rental listing. "
    "If something is not written, answer 'unknown' or null. Do not guess.\n"
    "Rules for the status of a cost:\n"
    "- 'included' only if the listing names that cost as included, or says the price includes everything. "
    "A general phrase that some bills or expenses are included does not say which ones: answer 'unknown'.\n"
    "- A listing published by the owner, with no broker involved, counts as saying there is no broker fee: answer 'none'.\n\n"
    "Listing:\n{listing_text}"
)

COST_NAMES = ["vaad", "arnona", "broker_fee"]

# Compared exactly. A dotted name means a field inside a cost, e.g. "vaad.status".
COMPARED_FIELDS = ["rent_monthly"] + [
    f"{cost}.{part}" for cost in COST_NAMES for part in ("status", "amount", "period_months", "months_of_rent")
]
# "wording" is free text, so it is not compared exactly. It is checked only where the
# answer sheet expects one, and passes when the expected words appear in the model's answer.
WORDING_FIELDS = [f"{cost}.wording" for cost in COST_NAMES]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def get_field(record: dict, dotted_name: str):
    """Read "vaad.status" from {"vaad": {"status": ...}}."""
    value = record
    for key in dotted_name.split("."):
        value = value[key]
    return value


def build_prompt(listing_text: str) -> str:
    return PROMPT_TEMPLATE.format(listing_text=listing_text)


def save_run(run: dict, run_at: datetime) -> Path:
    """Write one run to results/<date>_<time>_<model>_prompt-<version>.json."""
    RESULTS_DIR.mkdir(exist_ok=True)
    file_name = f"{run_at:%Y-%m-%d_%H%M%S}_{MODEL_ID}_prompt-{PROMPT_VERSION}.json"
    path = RESULTS_DIR / file_name
    path.write_text(json.dumps(run, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> None:
    listings = load_json(LISTINGS_FILE)
    expected = load_json(EXPECTED_FILE)
    run_at = datetime.now()
    use_cache = "--fresh" not in sys.argv

    outputs = {}
    all_mismatches = {}
    correct_fields = 0
    total_fields = 0

    for listing in listings:
        listing_id = listing["id"]
        got = generate_structured(build_prompt(listing["text"]), Costs, use_cache=use_cache).model_dump()
        outputs[listing_id] = got

        mismatches = []
        for field in COMPARED_FIELDS:
            want, have = get_field(expected[listing_id], field), get_field(got, field)
            total_fields += 1
            if have == want:
                correct_fields += 1
            else:
                mismatches.append(f"{field}: expected {want!r}, got {have!r}")

        for field in WORDING_FIELDS:
            want, have = get_field(expected[listing_id], field), get_field(got, field)
            if want is None:
                continue
            total_fields += 1
            if have is not None and want in have:
                correct_fields += 1
            else:
                mismatches.append(f"{field}: expected text containing {want!r}, got {have!r}")

        status = "OK" if not mismatches else "MISMATCH"
        print(f"{listing_id}  {status}")
        for line in mismatches:
            print(f"      {line}")
        if mismatches:
            all_mismatches[listing_id] = mismatches

    run = {
        "run_at": run_at.isoformat(timespec="seconds"),
        "model": MODEL_ID,
        "prompt_version": PROMPT_VERSION,
        "prompt_template": PROMPT_TEMPLATE,
        "schema": Costs.model_json_schema(),
        "listings_file": LISTINGS_FILE.as_posix(),
        "listings_count": len(listings),
        "compared_fields": COMPARED_FIELDS,
        "wording_fields": WORDING_FIELDS,
        "correct_fields": correct_fields,
        "total_fields": total_fields,
        "api_calls": stats["api_calls"],
        "cache_hits": stats["cache_hits"],
        "prompt_tokens": stats["prompt_tokens"],
        "output_tokens": stats["output_tokens"],
        "total_tokens": stats["total_tokens"],
        "calls_without_usage": stats["calls_without_usage"],
        "mismatches": all_mismatches,
        "outputs": outputs,
    }
    path = save_run(run, run_at)

    print(f"\nCorrect fields: {correct_fields}/{total_fields}")
    print(f"Model calls: {stats['api_calls']}, from cache: {stats['cache_hits']}")
    print(
        f"Tokens: prompt {stats['prompt_tokens']}, output {stats['output_tokens']}, total {stats['total_tokens']}"
        f" (calls without usage: {stats['calls_without_usage']})"
    )
    print(f"Run saved to {path}")


if __name__ == "__main__":
    main()