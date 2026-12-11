"""Unit tests for the run log, on temporary files with a fake clock. No model, no network."""

import json
from datetime import date, datetime

import pytest

import run_log as rl


class FakeClock:
    """A clock that moves only when a test moves it, so every duration is known in advance."""

    def __init__(self):
        self.seconds = 100.0

    def __call__(self) -> float:
        return self.seconds

    def tick(self, seconds: float) -> None:
        self.seconds += seconds


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def path(tmp_path):
    return tmp_path / "runs" / "agent-runs.jsonl"


def new_run(path, clock, request="דירת 3 חדרים בגבעתיים", session_id="s1", turn=1) -> rl.RunLog:
    return rl.RunLog(path, session_id, turn, request, clock=clock, now=lambda: datetime(2026, 12, 11, 10, 0, 0))


def lines(path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- one run is one line ---


def test_a_finished_run_is_one_json_line_with_the_request_and_the_outcome(path, clock):
    with new_run(path, clock) as run:
        run.finish("answered", shown=["gen-0019", "gen-0055"])
    [record] = lines(path)
    assert record["log_version"] == rl.LOG_VERSION
    assert record["run_id"] == "s1:1"
    assert (record["session_id"], record["turn"]) == ("s1", 1)
    assert record["started_at"] == "2026-12-11T10:00:00"
    assert record["request"] == "דירת 3 חדרים בגבעתיים"
    assert record["outcome"] == "answered"
    assert record["result"] == {"shown": ["gen-0019", "gen-0055"]}
    assert record["error"] is None


def test_the_run_manifest_is_written_on_the_line_as_it_was_given(path, clock):
    manifest = {"kind": "agent-run", "git": {"commit": "abc"}, "configuration": {"fresh": True}}
    now = lambda: datetime(2026, 12, 11, 10, 0, 0)
    with rl.RunLog(path, "s1", 1, "דירה", clock=clock, now=now, manifest=manifest) as run:
        run.finish("answered")
    assert lines(path)[0]["run_manifest"] == manifest


def test_a_run_that_was_given_no_manifest_says_so(path, clock):
    with new_run(path, clock) as run:
        run.finish("answered")
    assert lines(path)[0]["run_manifest"] is None
    assert rl.LOG_VERSION == 2  # 2: the line holds the run manifest


def test_nothing_is_written_before_the_run_ends(path, clock):
    with new_run(path, clock) as run:
        assert not path.exists()
        run.finish("answered")
    assert path.exists()


def test_two_runs_are_two_lines_and_the_first_is_untouched(path, clock):
    with new_run(path, clock, turn=1) as run:
        run.finish("answered")
    first = path.read_bytes()
    with new_run(path, clock, request="עכשיו רק עם מעלית", turn=2) as run:
        run.finish("answered")
    assert path.read_bytes().startswith(first)
    assert [record["run_id"] for record in lines(path)] == ["s1:1", "s1:2"]


def test_the_file_is_utf8_with_lf_and_hebrew_as_written(path, clock):
    with new_run(path, clock) as run:
        run.finish("answered")
    content = path.read_bytes()
    assert content.endswith(b"\n") and b"\r" not in content
    assert "דירת 3 חדרים".encode("utf-8") in content


def test_a_run_that_was_never_finished_says_so(path, clock):
    with new_run(path, clock):
        pass
    assert lines(path)[0]["outcome"] == "not_finished"


# --- steps ---


def test_steps_are_recorded_in_order_with_their_kind_and_time(path, clock):
    with new_run(path, clock) as run:
        with run.step("understand_request", "model") as step:
            clock.tick(1.2)
            step.record(criteria={"rooms_min": 3})
        with run.step("search", "code") as step:
            clock.tick(0.003)
            step.record(found=11)
        run.finish("answered")
    record = lines(path)[0]
    assert [(s["name"], s["kind"], s["ms"]) for s in record["steps"]] == [
        ("understand_request", "model", 1200),
        ("search", "code", 3),
    ]
    assert record["steps"][0]["detail"] == {"criteria": {"rooms_min": 3}}
    assert record["steps"][1]["detail"] == {"found": 11}
    assert record["steps"][0]["error"] is None


def test_an_unknown_kind_of_step_is_rejected(path, clock):
    with pytest.raises(ValueError):
        with new_run(path, clock) as run:
            with run.step("think", "magic"):
                pass


def test_model_usage_is_recorded_on_the_step_and_summed_for_the_run(path, clock):
    with new_run(path, clock) as run:
        with run.step("understand_request", "model") as step:
            clock.tick(1.0)
            step.usage({"api_calls": 1, "cache_hits": 0, "prompt_tokens": 300, "output_tokens": 100, "total_tokens": 400})
        with run.step("search", "code"):
            clock.tick(0.5)
        with run.step("explain", "model") as step:
            clock.tick(2.0)
            step.usage({"api_calls": 2, "cache_hits": 0, "prompt_tokens": 900, "output_tokens": 250, "total_tokens": 1150})
        run.finish("answered")
    record = lines(path)[0]
    assert record["steps"][0]["usage"]["total_tokens"] == 400
    assert record["steps"][1]["usage"] is None
    assert record["totals"] == {
        "ms": 3500,
        "steps": 3,
        "model_requests": 3,
        "cache_hits": 0,
        "prompt_tokens": 1200,
        "output_tokens": 350,
        "total_tokens": 1550,
        "flags": 0,
    }


def test_the_total_time_covers_the_whole_run_not_only_its_steps(path, clock):
    with new_run(path, clock) as run:
        clock.tick(0.4)  # time between steps counts too
        with run.step("search", "code"):
            clock.tick(0.1)
        run.finish("answered")
    assert lines(path)[0]["totals"]["ms"] == 500


def test_a_flag_marks_something_a_reviewer_should_look_at(path, clock):
    with new_run(path, clock) as run:
        with run.step("check_numbers", "guardrail") as step:
            step.flag("explanation rejected: 7500 is in no field of gen-0019")
        run.finish("answered_without_explanation")
    record = lines(path)[0]
    assert record["steps"][0]["flags"] == ["explanation rejected: 7500 is in no field of gen-0019"]
    assert record["totals"]["flags"] == 1


# --- failures ---


def test_an_error_inside_a_step_is_recorded_on_that_step_and_raised_again(path, clock):
    with pytest.raises(TimeoutError):
        with new_run(path, clock) as run:
            with run.step("understand_request", "model"):
                clock.tick(30)
                raise TimeoutError("no answer after 30 seconds")
    record = lines(path)[0]
    assert record["outcome"] == "error"
    assert record["error"] == {"type": "TimeoutError", "message": "no answer after 30 seconds", "step": "understand_request"}
    assert record["steps"][0]["error"] == {"type": "TimeoutError", "message": "no answer after 30 seconds"}
    assert record["steps"][0]["ms"] == 30000


def test_an_error_that_the_caller_handles_stays_on_the_step_and_the_run_goes_on(path, clock):
    with new_run(path, clock) as run:
        try:
            with run.step("explain", "model"):
                raise RuntimeError("503")
        except RuntimeError:
            pass
        run.finish("answered_without_explanation")
    record = lines(path)[0]
    assert record["outcome"] == "answered_without_explanation"
    assert record["error"] is None
    assert record["steps"][0]["error"]["type"] == "RuntimeError"


def test_an_error_outside_any_step_is_recorded_too(path, clock):
    with pytest.raises(KeyError):
        with new_run(path, clock):
            raise KeyError("criteria")
    record = lines(path)[0]
    assert record["outcome"] == "error"
    assert record["error"]["type"] == "KeyError"
    assert record["error"]["step"] is None


# --- what may be written ---


def test_a_value_that_json_cannot_write_is_written_as_text_and_the_line_is_kept(path, clock):
    with new_run(path, clock) as run:
        with run.step("understand_request", "model") as step:
            step.record(entry_by=date(2027, 2, 1))
        run.finish("answered")
    assert lines(path)[0]["steps"][0]["detail"] == {"entry_by": "2027-02-01"}


def test_an_api_key_never_reaches_the_file(path, clock, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key-123456")
    with pytest.raises(RuntimeError):
        with new_run(path, clock, request="what is not-a-real-key-123456?") as run:
            with run.step("understand_request", "model") as step:
                step.record(url="https://example.invalid/?key=not-a-real-key-123456")
                raise RuntimeError("rejected key not-a-real-key-123456")
    content = path.read_text(encoding="utf-8")
    assert "not-a-real-key-123456" not in content
    assert content.count(rl.REDACTED) == 4  # the request, the detail, the step error and the run error
    assert lines(path)[0]["outcome"] == "error"  # still one valid JSON line


# --- model usage between two snapshots of the client's counters ---


def test_usage_between_two_snapshots_is_their_difference():
    before = {"api_calls": 10, "cache_hits": 4, "prompt_tokens": 1000, "output_tokens": 500, "total_tokens": 1500, "calls_without_usage": 0}
    after = {"api_calls": 12, "cache_hits": 4, "prompt_tokens": 1700, "output_tokens": 640, "total_tokens": 2340, "calls_without_usage": 0}
    assert rl.usage_between(before, after) == {
        "api_calls": 2, "cache_hits": 0, "prompt_tokens": 700, "output_tokens": 140, "total_tokens": 840,
    }
