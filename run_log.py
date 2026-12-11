"""The run log: one JSON line for every turn of the agent. Knows nothing about apartments or models.

    with RunLog(path, session_id, turn, request) as run:
        with run.step("understand_request", "model") as step:
            ...
            step.usage(usage_between(before, after))
            step.record(criteria=...)
        run.finish("answered", shown=[...])

Each line holds the run manifest it was given (the commit, the configuration, the previous run:
run_manifest.py; null when none was given), the request, every step in order (its kind, its time, its model usage, what it
recorded, anything flagged for review, its error), the outcome, and totals. This is the record
FR-10 asks for, and what review_traces.py reads.

The line is written once, when the run ends, also when it ends in an error: a failed run is the
one a reviewer most needs. An error is recorded and raised again, never swallowed here.

Nothing is written that the caller did not hand over, and the value of any environment variable
that looks like a secret (an API key) is replaced before the line reaches the file.
"""

import json
import os
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterator, Optional

LOG_VERSION = 2  # 2 (2026-12-11): every line holds the run manifest of the run that wrote it (run_manifest.py)
DEFAULT_PATH = Path(__file__).parent / "runs" / "agent-runs.jsonl"

# What a step is: a call to the language model, a tool, plain code (search, ranking),
# a guardrail check, or a stop that waits for the person.
STEP_KINDS = ("model", "tool", "code", "guardrail", "interrupt")

# The counters of the model client that a step can report. The same names as llm_client.stats.
USAGE_KEYS = ("api_calls", "cache_hits", "prompt_tokens", "output_tokens", "total_tokens")

REDACTED = "[redacted]"
_SECRET_NAME_PARTS = ("KEY", "TOKEN", "SECRET")
_MAX_ERROR_CHARS = 500


def usage_between(before: dict, after: dict) -> dict:
    """What the model client counted between two snapshots of its counters (copies of llm_client.stats)."""
    return {key: after[key] - before[key] for key in USAGE_KEYS}


def _error(error: BaseException) -> dict:
    return {"type": type(error).__name__, "message": str(error)[:_MAX_ERROR_CHARS]}


def _redact(line: str) -> str:
    """Replace the value of every environment variable that looks like a secret."""
    for name, value in os.environ.items():
        if len(value) >= 8 and any(part in name.upper() for part in _SECRET_NAME_PARTS):
            line = line.replace(value, REDACTED)
            line = line.replace(json.dumps(value, ensure_ascii=False)[1:-1], REDACTED)  # as JSON wrote it
    return line


class Step:
    """One step of a run, while it is running."""

    def __init__(self, name: str, kind: str):
        self.name = name
        self.kind = kind
        self.ms: Optional[int] = None
        self.model_usage: Optional[dict] = None
        self.detail: dict = {}
        self.flags: list[str] = []
        self.error: Optional[dict] = None

    def record(self, **detail) -> None:
        """Anything worth reading later: the criteria that came out, how many listings were found."""
        self.detail.update(detail)

    def usage(self, usage: dict) -> None:
        """The model requests and tokens this step used (see usage_between)."""
        self.model_usage = {key: usage[key] for key in USAGE_KEYS}

    def flag(self, message: str) -> None:
        """Mark something a reviewer should look at: a rejected explanation, a retry, a fallback."""
        self.flags.append(message)

    def as_dict(self) -> dict:
        return {
            "name": self.name,
            "kind": self.kind,
            "ms": self.ms,
            "usage": self.model_usage,
            "detail": self.detail,
            "flags": self.flags,
            "error": self.error,
        }


class RunLog:
    """One turn of the agent. Use it as a context manager: the line is written when the block ends."""

    def __init__(
        self,
        path: Path,
        session_id: str,
        turn: int,
        request: str,
        clock: Callable[[], float] = time.perf_counter,
        now: Callable[[], datetime] = datetime.now,
        manifest: Optional[dict] = None,  # the run manifest (run_manifest.py); written as it is given
    ):
        self.path = Path(path)
        self.manifest = manifest
        self.session_id = session_id
        self.turn = turn
        self.request = request
        self._clock = clock
        self._now = now
        self._steps: list[Step] = []
        self._outcome = "not_finished"
        self._result: dict = {}
        self._failed: Optional[tuple[BaseException, str]] = None  # the last error raised in a step, and the step

    def __enter__(self) -> "RunLog":
        self._started = self._clock()
        self._started_at = self._now()
        return self

    def __exit__(self, error_type, error, traceback) -> bool:
        run_error = None
        if error is not None:
            self._outcome = "error"
            in_step = self._failed[1] if self._failed is not None and self._failed[0] is error else None
            run_error = {**_error(error), "step": in_step}
        self._write(run_error)
        return False  # an error is recorded, never swallowed

    @contextmanager
    def step(self, name: str, kind: str) -> Iterator[Step]:
        if kind not in STEP_KINDS:
            raise ValueError(f"unknown kind of step: {kind}; expected one of {STEP_KINDS}")
        step = Step(name, kind)
        started = self._clock()
        try:
            yield step
        except BaseException as error:
            step.error = _error(error)
            self._failed = (error, name)
            raise
        finally:
            step.ms = round((self._clock() - started) * 1000)
            self._steps.append(step)

    def finish(self, outcome: str, **result) -> None:
        """How the turn ended ("answered", or what happened instead), and what the person was shown."""
        self._outcome = outcome
        self._result = result

    def _write(self, run_error: Optional[dict]) -> None:
        steps = [step.as_dict() for step in self._steps]
        used = [step["usage"] for step in steps if step["usage"] is not None]
        record = {
            "log_version": LOG_VERSION,
            "run_id": f"{self.session_id}:{self.turn}",
            "session_id": self.session_id,
            "turn": self.turn,
            "started_at": self._started_at.isoformat(timespec="seconds"),
            "run_manifest": self.manifest,
            "request": self.request,
            "steps": steps,
            "outcome": self._outcome,
            "result": self._result,
            "error": run_error,
            "totals": {
                "ms": round((self._clock() - self._started) * 1000),
                "steps": len(steps),
                "model_requests": sum(usage["api_calls"] for usage in used),
                "cache_hits": sum(usage["cache_hits"] for usage in used),
                "prompt_tokens": sum(usage["prompt_tokens"] for usage in used),
                "output_tokens": sum(usage["output_tokens"] for usage in used),
                "total_tokens": sum(usage["total_tokens"] for usage in used),
                "flags": sum(len(step["flags"]) for step in steps),
            },
        }
        # default=str: a value JSON cannot write (a date) becomes text, so a line is never lost.
        line = _redact(json.dumps(record, ensure_ascii=False, default=str))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("ab") as file:  # bytes: no newline translation on Windows
            file.write((line + "\n").encode("utf-8"))
