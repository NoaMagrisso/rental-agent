"""Step 0, first run: one Hebrew listing in, structured costs out.

Setup (once):
    pip install google-genai pydantic python-dotenv
    put GEMINI_API_KEY=your-key in a .env file
Run:
    python step0_hello_model.py
"""

from llm_client import generate_structured
from schemas import Costs

LISTING = (
    "דירת 3 חדרים מוארת ושקטה ברמת גן, קומה 2 עם מעלית. "
    "8,200 ש\"ח כולל ועד בית. ארנונה 400 לחודשיים. ללא תיווך!!"
)


PROMPT = (
    "Extract the costs from this Hebrew rental listing. "
    "If something is not written, answer 'unknown' or null. Do not guess.\n\n"
    f"Listing:\n{LISTING}"
)


def main() -> None:
    costs = generate_structured(PROMPT, Costs)
    print(costs.model_dump_json(indent=2))


if __name__ == "__main__":
    main()