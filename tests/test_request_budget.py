"""Unit tests for the limits of one turn and the daily request counter. Temporary files, a fake date."""

import json
from datetime import date

import pytest

import request_budget as rb

DAY = date(2026, 12, 11)


def counter(tmp_path, day: date = DAY) -> rb.DailyCounter:
    return rb.DailyCounter(tmp_path / "cache" / "daily.json", today=lambda: day)


def budget(tmp_path, max_steps: int = 8, max_requests: int = 4, daily_cap: int = 100, max_tool_calls: int = 4) -> rb.TurnBudget:
    return rb.TurnBudget(
        counter(tmp_path), max_steps=max_steps, max_requests=max_requests, daily_cap=daily_cap, max_tool_calls=max_tool_calls
    )


# --- the daily counter ---


def test_a_day_with_no_file_has_no_requests(tmp_path):
    assert counter(tmp_path).used() == 0


def test_requests_add_up_across_counters_of_the_same_day(tmp_path):
    counter(tmp_path).add(2)
    counter(tmp_path).add(3)  # another object, as another process would be
    assert counter(tmp_path).used() == 5
    saved = json.loads((tmp_path / "cache" / "daily.json").read_text(encoding="utf-8"))
    assert saved == {"date": "2026-12-11", "requests": 5}


def test_a_new_day_starts_from_zero(tmp_path):
    counter(tmp_path).add(40)
    tomorrow = date(2026, 12, 12)
    assert counter(tmp_path, tomorrow).used() == 0
    counter(tmp_path, tomorrow).add(1)
    assert counter(tmp_path, tomorrow).used() == 1


def test_adding_nothing_writes_nothing(tmp_path):
    counter(tmp_path).add(0)
    assert not (tmp_path / "cache" / "daily.json").exists()


def test_a_file_that_cannot_be_read_is_an_error_not_a_zero(tmp_path):
    # A broken counter must not read as "nothing used today": that would stop protecting the quota.
    path = tmp_path / "cache" / "daily.json"
    path.parent.mkdir()
    path.write_text("not json", encoding="utf-8")
    with pytest.raises(ValueError, match="daily.json"):
        counter(tmp_path).used()


# --- the step cap ---


def test_steps_are_allowed_up_to_the_cap_and_refused_after_it(tmp_path):
    turn = budget(tmp_path, max_steps=2)
    assert turn.take_step() and turn.take_step()
    assert not turn.take_step()
    assert turn.steps == 2  # a refused step is not counted


# --- the tool-call cap ---


def test_tool_calls_are_allowed_up_to_the_cap_and_refused_after_it(tmp_path):
    turn = budget(tmp_path, max_tool_calls=2)
    assert turn.take_tool_call() and turn.take_tool_call()
    assert not turn.take_tool_call()
    assert turn.tool_calls == 2  # a refused call is not counted
    assert (turn.steps, turn.requests) == (0, 0)  # a tool call is neither a step nor a model request
    assert counter(tmp_path).used() == 0  # and the daily count is of model requests only


def test_a_new_turn_starts_its_tool_calls_from_zero(tmp_path):
    first = budget(tmp_path, max_tool_calls=1)
    assert first.take_tool_call() and not first.take_tool_call()
    assert budget(tmp_path, max_tool_calls=1).take_tool_call()


# --- the request caps ---


def test_a_model_step_may_start_when_all_its_attempts_fit_under_the_turn_cap(tmp_path):
    turn = budget(tmp_path, max_requests=4)
    assert turn.refusal(attempts=2) is None
    turn.spent(2)
    assert turn.refusal(attempts=2) is None  # 2 spent, 2 more possible: exactly the cap
    turn.spent(1)
    assert turn.refusal(attempts=2) == rb.TURN_REQUEST_CAP  # 3 spent, 2 more could pass 4


def test_spent_requests_are_added_to_the_turn_and_to_the_day(tmp_path):
    turn = budget(tmp_path)
    turn.spent(2)
    turn.spent(1)
    assert turn.requests == 3
    assert counter(tmp_path).used() == 3


def test_the_daily_cap_refuses_a_step_whose_attempts_could_pass_it(tmp_path):
    counter(tmp_path).add(99)
    turn = budget(tmp_path, daily_cap=100)
    assert turn.refusal(attempts=1) is None
    assert turn.refusal(attempts=2) == rb.DAILY_REQUEST_CAP


def test_the_daily_cap_counts_requests_of_earlier_turns(tmp_path):
    first = budget(tmp_path, daily_cap=5)
    first.spent(4)
    second = budget(tmp_path, daily_cap=5)  # a new turn: its own requests start from zero
    assert second.requests == 0
    assert second.refusal(attempts=2) == rb.DAILY_REQUEST_CAP


def test_the_turn_cap_is_reported_before_the_daily_cap(tmp_path):
    counter(tmp_path).add(100)
    turn = budget(tmp_path, max_requests=1, daily_cap=100)
    assert turn.refusal(attempts=2) == rb.TURN_REQUEST_CAP
