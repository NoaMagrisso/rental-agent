"""What one turn of the agent may spend, and a count of the model requests of the day.

Guardrail 4 (design 9.3): a cap on the steps, on the model requests and on the tool calls of one
turn, so a loop cannot run on, and a daily count, so the free quota is not used up by accident.
Knows nothing about apartments, models or tools: the agent tells it what was spent.

A model step may retry, so before it starts it asks whether all its attempts fit under the caps
(the same rule as the request cap of step 3a). A step that could pass a cap does not start.

The daily count is our own: the requests the agent made on this machine, by the local date, kept
in a small JSON file so they add up across processes. It does not see the requests of other
scripts, and the provider resets its quota at its own time.
"""

import json
from datetime import date
from pathlib import Path
from typing import Callable, Optional

# Why a model step may not start (TurnBudget.refusal).
TURN_REQUEST_CAP = "turn_request_cap"
DAILY_REQUEST_CAP = "daily_request_cap"
# Why a tool may not be called (TurnBudget.take_tool_call).
TOOL_CALL_CAP = "tool_call_cap"


class DailyCounter:
    """The model requests of today, in a file: {"date": "2026-12-11", "requests": 12}."""

    def __init__(self, path: Path, today: Callable[[], date] = date.today):
        self.path = Path(path)
        self._today = today

    def used(self) -> int:
        """Requests counted today. A file of another day, or no file, is zero."""
        if not self.path.exists():
            return 0
        try:
            saved = json.loads(self.path.read_text(encoding="utf-8"))
            day, requests = saved["date"], int(saved["requests"])
        except (ValueError, KeyError, TypeError) as error:
            # Not read as zero: a broken counter would stop protecting the quota.
            raise ValueError(f"{self.path.name} cannot be read as a daily counter ({error})") from error
        return requests if day == self._today().isoformat() else 0

    def add(self, requests: int) -> None:
        if requests == 0:
            return
        total = self.used() + requests
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"date": self._today().isoformat(), "requests": total}), encoding="utf-8")


class TurnBudget:
    """The caps of one turn. A new turn gets a new budget; the daily counter is shared."""

    def __init__(self, daily: DailyCounter, max_steps: int, max_requests: int, daily_cap: int, max_tool_calls: int):
        self.daily = daily
        self.max_steps = max_steps
        self.max_requests = max_requests
        self.daily_cap = daily_cap
        self.max_tool_calls = max_tool_calls
        self.steps = 0
        self.requests = 0
        self.tool_calls = 0

    def take_step(self) -> bool:
        """Count one step of the agent. False = the step cap is reached, and the step must not run."""
        if self.steps >= self.max_steps:
            return False
        self.steps += 1
        return True

    def take_tool_call(self) -> bool:
        """Count one call to a tool (the MCP server). False = the cap is reached, and the tool must not be called.

        A tool call is never retried, so one call is one count.
        """
        if self.tool_calls >= self.max_tool_calls:
            return False
        self.tool_calls += 1
        return True

    def refusal(self, attempts: int) -> Optional[str]:
        """Why a model step that may use up to `attempts` requests must not start. None = it may."""
        if self.requests + attempts > self.max_requests:
            return TURN_REQUEST_CAP
        if self.daily.used() + attempts > self.daily_cap:
            return DAILY_REQUEST_CAP
        return None

    def spent(self, requests: int) -> None:
        """The requests a model step actually used, a failed attempt included."""
        self.requests += requests
        self.daily.add(requests)
