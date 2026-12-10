"""Single entry point for every model call in the project.

Why one place: the rest of the code never talks to a provider SDK directly,
so swapping the model or the provider means changing this file only.

What it adds on top of a plain SDK call:
- structured output validated with Pydantic
- retry with exponential backoff on temporary failures
- a disk cache, so the same request is never paid for twice
- a minimum wait between real API calls (free-tier rate limit)
"""

import hashlib
import json
import time
from pathlib import Path
from typing import TypeVar

from dotenv import load_dotenv
from google import genai
from google.genai import errors
from pydantic import BaseModel, ValidationError

load_dotenv()

MODEL_ID = "gemini-3.5-flash-lite"

MAX_ATTEMPTS = 5
FIRST_WAIT_SECONDS = 5.0  # doubles after every failed attempt: 5s, 10s, 20s, 40s

# Temporary problems on the provider side. Waiting and retrying can help.
# 429 = rate limit, 5xx = provider overloaded or failing.
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

# Free tier allows 15 requests per minute, so keep real calls 4.5s apart.
MIN_SECONDS_BETWEEN_CALLS = 4.5

CACHE_DIR = Path("cache")

# Counters for the current process. A test run saves them next to its score,
# so it is always clear whether the numbers came from the model or the cache.
# Tokens are counted for every answer the model returned, also one that failed the schema
# (it was spent). A cache hit and a provider error add none. When the provider does not
# report a count, the call goes to calls_without_usage and adds nothing: unknown is not 0.
stats = {
    "api_calls": 0,
    "cache_hits": 0,
    "prompt_tokens": 0,
    "output_tokens": 0,
    "total_tokens": 0,
    "calls_without_usage": 0,
}

# Our counter name -> the SDK's field in response.usage_metadata.
USAGE_FIELDS = {
    "prompt_tokens": "prompt_token_count",
    "output_tokens": "candidates_token_count",
    "total_tokens": "total_token_count",
}

SchemaT = TypeVar("SchemaT", bound=BaseModel)

_client: genai.Client | None = None
_last_call_time = 0.0


def _get_client() -> genai.Client:
    """Create the SDK client once and reuse it."""
    global _client
    if _client is None:
        _client = genai.Client()  # reads GEMINI_API_KEY from the environment
    return _client


def _cache_path(prompt: str, schema: type[BaseModel], model: str) -> Path:
    """One file per unique request. Any change to model, prompt or schema gives a new key."""
    request = json.dumps(
        {"model": model, "prompt": prompt, "schema": schema.model_json_schema()},
        ensure_ascii=False,
        sort_keys=True,
    )
    key = hashlib.sha256(request.encode("utf-8")).hexdigest()[:24]
    return CACHE_DIR / f"{key}.json"


def _count_usage(response) -> None:
    """Add the tokens of one model answer to stats; all three counts, or none of them."""
    metadata = getattr(response, "usage_metadata", None)
    counts = {name: getattr(metadata, field, None) for name, field in USAGE_FIELDS.items()}
    if None in counts.values():
        stats["calls_without_usage"] += 1
        return
    for name, count in counts.items():
        stats[name] += count


def _wait_for_rate_limit() -> None:
    global _last_call_time
    seconds_since_last_call = time.monotonic() - _last_call_time
    if seconds_since_last_call < MIN_SECONDS_BETWEEN_CALLS:
        time.sleep(MIN_SECONDS_BETWEEN_CALLS - seconds_since_last_call)
    _last_call_time = time.monotonic()


def generate_structured(
    prompt: str,
    schema: type[SchemaT],
    model: str = MODEL_ID,
    use_cache: bool = True,
    max_attempts: int = MAX_ATTEMPTS,
    retry_status_codes: set[int] | frozenset[int] = RETRYABLE_STATUS_CODES,
    retry_invalid_output: bool = True,
) -> SchemaT:
    """Send a prompt and return the answer as a validated `schema` object.

    With use_cache=True, an answer already saved for the exact same
    model + prompt + schema is returned without calling the model.

    Retries on temporary provider errors and on output that fails validation.
    Any other error (bad request, wrong API key) is raised immediately,
    because retrying the same request would fail the same way.

    A caller that must protect the daily quota can narrow this: fewer attempts
    (max_attempts), retry only some status codes (retry_status_codes), and stop
    at once on output that fails validation (retry_invalid_output=False).
    Every attempt is counted in stats["api_calls"].
    """
    cache_file = _cache_path(prompt, schema, model)

    if use_cache and cache_file.exists():
        saved = json.loads(cache_file.read_text(encoding="utf-8"))
        stats["cache_hits"] += 1
        return schema.model_validate(saved["response"])

    wait_seconds = FIRST_WAIT_SECONDS

    for attempt in range(1, max_attempts + 1):
        _wait_for_rate_limit()
        try:
            stats["api_calls"] += 1
            response = _get_client().models.generate_content(
                model=model,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": schema,
                    "temperature": 0,
                },
            )
            _count_usage(response)
            result = schema.model_validate_json(response.text)

            # Only valid answers are cached, and always written, even when
            # use_cache=False, so a fresh run refreshes the saved answer.
            CACHE_DIR.mkdir(exist_ok=True)
            cache_file.write_text(
                json.dumps(
                    {"model": model, "prompt": prompt, "response": result.model_dump()},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            return result

        except errors.APIError as error:
            if error.code not in retry_status_codes:
                raise
            reason = f"provider returned {error.code}"
            last_error: Exception = error

        except ValidationError as error:
            reason = "model output did not match the schema"
            if not retry_invalid_output:
                raise RuntimeError(f"Model call stopped after attempt {attempt} ({reason})") from error
            last_error = error

        if attempt == max_attempts:
            raise RuntimeError(
                f"Model call failed after {max_attempts} attempts ({reason})"
            ) from last_error

        print(f"  attempt {attempt} failed ({reason}), retrying in {wait_seconds:.0f}s")
        time.sleep(wait_seconds)
        wait_seconds *= 2

    raise AssertionError("unreachable")