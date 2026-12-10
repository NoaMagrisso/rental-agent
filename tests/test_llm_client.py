"""Unit tests for the token usage counters in llm_client.py.

No model calls, no network: the SDK client is replaced by a fake that returns scripted responses.
The cache is written to a temporary directory. The file needs the Google SDK to import
llm_client; without it, the whole file is skipped (pytest shows the reason).
"""

from types import SimpleNamespace

import pytest

pytest.importorskip("google.genai")

from google.genai import errors  # noqa: E402
from pydantic import BaseModel  # noqa: E402

import llm_client  # noqa: E402


class Answer(BaseModel):
    value: int


def usage(prompt, output, total):
    return SimpleNamespace(prompt_token_count=prompt, candidates_token_count=output, total_token_count=total)


def response(text, usage_metadata):
    return SimpleNamespace(text=text, usage_metadata=usage_metadata)


class FakeClient:
    """Returns (or raises) the scripted items in order, one per call."""

    def __init__(self, *items):
        self.items = list(items)
        self.models = self
        self.calls = 0

    def generate_content(self, **kwargs):
        self.calls += 1
        item = self.items.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture
def fake(monkeypatch, tmp_path):
    """Install a fake client; fresh counters, cache in tmp_path, no waiting."""
    monkeypatch.setattr(llm_client, "stats", {name: 0 for name in llm_client.stats})
    monkeypatch.setattr(llm_client, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(llm_client, "MIN_SECONDS_BETWEEN_CALLS", 0)
    monkeypatch.setattr(llm_client.time, "sleep", lambda seconds: None)

    def install(*items):
        client = FakeClient(*items)
        monkeypatch.setattr(llm_client, "_get_client", lambda: client)
        return client

    return install


def tokens():
    s = llm_client.stats
    return s["prompt_tokens"], s["output_tokens"], s["total_tokens"], s["calls_without_usage"]


def test_one_call_adds_exactly_the_reported_tokens(fake):
    fake(response('{"value": 1}', usage(120, 30, 170)))
    assert llm_client.generate_structured("p", Answer) == Answer(value=1)
    assert tokens() == (120, 30, 170, 0)


def test_an_attempt_that_failed_the_schema_still_counts(fake):
    # The model answered, so its tokens were spent, even if the answer was thrown away.
    fake(response('{"value": "not a number"}', usage(100, 20, 130)), response('{"value": 2}', usage(100, 10, 115)))
    assert llm_client.generate_structured("p", Answer) == Answer(value=2)
    assert tokens() == (200, 30, 245, 0)
    assert llm_client.stats["api_calls"] == 2


def test_a_cache_hit_adds_no_tokens(fake):
    fake(response('{"value": 3}', usage(50, 5, 60)))
    llm_client.generate_structured("p", Answer)
    client = fake()  # a second call to the model would fail: nothing scripted
    assert llm_client.generate_structured("p", Answer) == Answer(value=3)
    assert client.calls == 0
    assert llm_client.stats["cache_hits"] == 1
    assert tokens() == (50, 5, 60, 0)


@pytest.mark.parametrize(
    "missing",
    [
        None,
        usage(None, 10, 20),
        usage(10, None, 20),
        usage(10, 5, None),
    ],
)
def test_missing_usage_is_counted_apart_and_not_as_zero(fake, missing):
    fake(response('{"value": 4}', missing))
    llm_client.generate_structured("p", Answer)
    assert tokens() == (0, 0, 0, 1)


def test_a_provider_error_has_no_answer_and_adds_no_tokens(fake):
    fake(errors.ServerError(503, {}), response('{"value": 5}', usage(80, 8, 90)))
    assert llm_client.generate_structured("p", Answer) == Answer(value=5)
    assert llm_client.stats["api_calls"] == 2
    assert tokens() == (80, 8, 90, 0)


def test_max_attempts_limits_the_retries(fake):
    client = fake(errors.ServerError(503, {}), errors.ServerError(503, {}), errors.ServerError(503, {}))
    with pytest.raises(RuntimeError, match="after 3 attempts"):
        llm_client.generate_structured("p", Answer, max_attempts=3)
    assert client.calls == 3
    assert llm_client.stats["api_calls"] == 3


def test_a_status_outside_the_retry_codes_stops_at_once(fake):
    client = fake(errors.ClientError(429, {}), response('{"value": 6}', usage(1, 1, 2)))
    with pytest.raises(errors.ClientError):
        llm_client.generate_structured("p", Answer, retry_status_codes={503})
    assert client.calls == 1


def test_invalid_output_stops_at_once_when_not_retried(fake, tmp_path):
    client = fake(response('{"value": "not a number"}', usage(10, 2, 12)), response('{"value": 7}', usage(1, 1, 2)))
    with pytest.raises(RuntimeError, match="did not match the schema"):
        llm_client.generate_structured("p", Answer, retry_invalid_output=False)
    assert client.calls == 1
    assert tokens() == (10, 2, 12, 0)  # the answer was spent, so it is counted
    assert not (tmp_path / "cache").exists()  # an invalid answer is never cached


def test_the_defaults_still_retry_up_to_five_times(fake):
    client = fake(*[errors.ServerError(503, {}) for _ in range(5)])
    with pytest.raises(RuntimeError, match="after 5 attempts"):
        llm_client.generate_structured("p", Answer)
    assert client.calls == 5


def test_the_token_counters_exist():
    for name in ("prompt_tokens", "output_tokens", "total_tokens", "calls_without_usage"):
        assert name in llm_client.stats
