"""Step 0, Hebrew test: run the cost extraction on hard listings and compare.

Listings and expected answers live in two separate files on purpose:
the model only ever sees the listings (no answer leakage).

Run:
    python step0_hebrew_test.py
"""

import json
import time
from pathlib import Path

from dotenv import load_dotenv
from google import genai

from step0_hello_model import MODEL_ID, Costs

load_dotenv()

DATA_DIR = Path("data")
LISTINGS_FILE = DATA_DIR / "hebrew_test_listings.json"
EXPECTED_FILE = DATA_DIR / "hebrew_test_expected.json"
RESULTS_FILE = DATA_DIR / "hebrew_test_results.json"

SECONDS_BETWEEN_CALLS = 4.5  # free tier allows 15 requests per minute
COMPARED_FIELDS = ["rent_monthly", "vaad_included", "vaad_monthly", "arnona_amount", "arnona_period_months", "broker_fee"]


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_prompt(listing_text: str) -> str:
    return (
        "Extract the costs from this Hebrew rental listing. "
        "If something is not written, answer 'unknown' or null. Do not guess.\n\n"
        f"Listing:\n{listing_text}"
    )


def extract_costs(client: genai.Client, listing_text: str) -> Costs:
    response = client.models.generate_content(
        model=MODEL_ID,
        contents=build_prompt(listing_text),
        config={
            "response_mime_type": "application/json",
            "response_schema": Costs,
            "temperature": 0,
        },
    )
    return Costs.model_validate_json(response.text)


def main() -> None:
    listings = load_json(LISTINGS_FILE)
    expected = load_json(EXPECTED_FILE)
    client = genai.Client()

    results = {}
    correct_fields = 0
    total_fields = 0

    for listing in listings:
        listing_id = listing["id"]
        got = extract_costs(client, listing["text"]).model_dump()
        results[listing_id] = got

        mismatches = []
        for field in COMPARED_FIELDS:
            total_fields += 1
            if got[field] == expected[listing_id][field]:
                correct_fields += 1
            else:
                mismatches.append(f"{field}: expected {expected[listing_id][field]!r}, got {got[field]!r}")

        status = "OK" if not mismatches else "MISMATCH"
        print(f"{listing_id}  {status}")
        for line in mismatches:
            print(f"      {line}")

        time.sleep(SECONDS_BETWEEN_CALLS)

    RESULTS_FILE.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nCorrect fields: {correct_fields}/{total_fields}")
    print(f"Raw model output saved to {RESULTS_FILE}")


if __name__ == "__main__":
    main()