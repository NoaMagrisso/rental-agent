"""Step 0, first run: one Hebrew listing in, structured costs out.

Setup (once):
    pip install google-genai pydantic
    set GEMINI_API_KEY=your-key        (Windows cmd)
Run:
    python step0_hello_model.py
"""

from typing import Literal, Optional

from google import genai
from pydantic import BaseModel, Field
from dotenv import load_dotenv

load_dotenv()

MODEL_ID = "gemini-3.5-flash-lite"

LISTING = (
    "דירת 3 חדרים מוארת ושקטה ברמת גן, קומה 2 עם מעלית. "
    "8,200 ש\"ח כולל ועד בית. ארנונה 400 לחודשיים. ללא תיווך!!"
)


class Costs(BaseModel):
    """Costs found in the listing text. Unknown stays unknown, never guessed."""

    rent_monthly: Optional[int] = Field(None, description="Rent in ILS per month")
    vaad_included: Literal["yes", "no", "unknown"] = Field(
        description="Is building maintenance (vaad bayit) included in the rent?"
    )
    vaad_monthly: Optional[int] = Field(None, description="Vaad bayit amount in ILS per month, if written")
    arnona_amount: Optional[int] = Field(None, description="Arnona as written")
    arnona_period_months: Optional[int] = Field(
        None, ge=1, le=12,
        description="Number of months the arnona amount covers: 1 if monthly, 2 if bi-monthly. Null if not written.",
    )
    broker_fee: Literal["yes", "no", "unknown"]
    evidence: str = Field(description="Short Hebrew quote the answer relies on")


PROMPT = (
    "Extract the costs from this Hebrew rental listing. "
    "If something is not written, answer 'unknown' or null. Do not guess.\n\n"
    f"Listing:\n{LISTING}"
)


def main() -> None:
    client = genai.Client()  # reads GEMINI_API_KEY from the environment
    response = client.models.generate_content(
        model=MODEL_ID,
        contents=PROMPT,
        config={
            "response_mime_type": "application/json",
            "response_schema": Costs,
            "temperature": 0,
        },
    )
    costs = Costs.model_validate_json(response.text)
    print(costs.model_dump_json(indent=2))


if __name__ == "__main__":
    main()