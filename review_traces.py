"""Read the run log (run_log.py): a summary, the runs that need a look, or one run step by step.

    python review_traces.py                      a summary of runs/agent-runs.jsonl
    python review_traces.py <log.jsonl>          a summary of another log
    python review_traces.py --review             only the runs that need a look
    python review_traces.py --run <run_id>       one run as a timeline

The timeline of a run ends with the text the renter was shown, when the log holds it.

No model, no network. A run needs a look when it did not end in one of OK_OUTCOMES (a question to the
renter is an ordinary way for a turn to end), when one of its steps raised an error (also one
the agent handled), or when a step flagged something. A search that found nothing is flagged by the
agent, so such a turn needs a look also when it ended in a question or in relaxed listings.
Reading those runs, one by one, is the trace review of design section 9.1.
"""

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

from run_log import DEFAULT_PATH
from run_manifest import in_words

# The ordinary ways for a turn to end. The last three are of an action (agent.py): the approval question,
# a file that was written after the renter approved, and a visit the renter declined. An action that was
# refused or a tool that failed is not here, so such a turn needs a look.
OK_OUTCOMES = ("answered", "asked", "approval_asked", "action_done", "action_cancelled")
REQUEST_CHARS = 60


def load_runs(path: Path) -> list[dict]:
    """Every run in the log, in the order written. A line that is not valid JSON is an error, with its number."""
    runs = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            runs.append(json.loads(line))
        except json.JSONDecodeError as error:
            raise ValueError(f"{Path(path).name}: line {number} is not valid JSON ({error.msg})") from error
    return runs


def needs_review(run: dict) -> bool:
    return (
        run["outcome"] not in OK_OUTCOMES
        or any(step["error"] is not None for step in run["steps"])
        or run["totals"]["flags"] > 0
    )


def _short(request: str) -> str:
    return request if len(request) <= REQUEST_CHARS else request[:REQUEST_CHARS] + "…"


def summary(runs: list[dict]) -> str:
    """One line of totals, then one row per run. A row that needs a look starts with "!"."""
    if not runs:
        return "no runs\n"
    outcomes = Counter(run["outcome"] for run in runs)
    times = [run["totals"]["ms"] for run in runs]
    head = " | ".join(
        [
            f"runs: {len(runs)}",
            ", ".join(f"{outcome}: {count}" for outcome, count in sorted(outcomes.items())),
            f"need review: {sum(needs_review(run) for run in runs)}",
            f"model requests: {sum(run['totals']['model_requests'] for run in runs)}",
            f"tokens: {sum(run['totals']['total_tokens'] for run in runs):,}",
            f"time: median {round(statistics.median(times)):,} ms, max {max(times):,} ms",
        ]
    )
    rows = [("", "run", "outcome", "steps", "requests", "tokens", "ms", "flags", "request")]
    for run in runs:
        totals = run["totals"]
        rows.append(
            (
                "!" if needs_review(run) else "",
                run["run_id"],
                run["outcome"],
                str(totals["steps"]),
                str(totals["model_requests"]),
                f"{totals['total_tokens']:,}",
                f"{totals['ms']:,}",
                str(totals["flags"]),
                _short(run["request"]),
            )
        )
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]) - 1)]
    lines = [head, ""]
    for row in rows:
        cells = [cell.ljust(width) for cell, width in zip(row, widths)]
        lines.append("  ".join(cells + [row[-1]]).rstrip())
    return "\n".join(lines) + "\n"


def timeline(run: dict) -> str:
    """One run: the manifest of the run that made it, then step by step what ran, how long, what it used,
    what it recorded, and where it broke."""
    totals = run["totals"]
    lines = [
        f"run {run['run_id']}  {run['started_at']}  outcome: {run['outcome']}",
        f"request: {run['request']}",
        "",
    ]
    # A line written before the manifest existed has no such key; a run that was given none holds null.
    manifest = run.get("run_manifest")
    if manifest:
        lines += ["run manifest:"] + [f"    {line}" for line in in_words(manifest)]
    else:
        lines.append("run manifest: none")
    lines.append("")
    for number, step in enumerate(run["steps"], start=1):
        mark = "!" if step["error"] is not None or step["flags"] else " "
        line = f"{mark} {number}. {step['name']} [{step['kind']}]  {step['ms']:,} ms"
        if step["usage"] is not None:
            usage = step["usage"]
            line += f"  {usage['api_calls']} requests, {usage['total_tokens']:,} tokens"
            if usage["cache_hits"]:
                line += f", {usage['cache_hits']} from the cache"
        lines.append(line)
        for key, value in step["detail"].items():
            lines.append(f"       {key}: {json.dumps(value, ensure_ascii=False)}")
        for flag in step["flags"]:
            lines.append(f"       flag: {flag}")
        if step["error"] is not None:
            lines.append(f"       error: {step['error']['type']}: {step['error']['message']}")
    lines.append("")
    if run["error"] is not None:
        where = f" in step {run['error']['step']}" if run["error"]["step"] else ""
        lines.append(f"the run stopped{where}: {run['error']['type']}: {run['error']['message']}")
    # The text of the answer (the agent logs it since 2026-12-11) is printed as it was shown, line by line.
    result = dict(run["result"])
    shown_text = result.pop("shown_text", None)
    if shown_text is not None:
        lines.append("shown to the renter:")
        lines += [f"    | {line}".rstrip() for line in shown_text.splitlines()]
        lines.append("")
    if result:
        lines.append(f"result: {json.dumps(result, ensure_ascii=False)}")
    lines.append(
        f"totals: {totals['ms']:,} ms, {totals['steps']} steps, {totals['model_requests']} model requests, "
        f"{totals['total_tokens']:,} tokens, {totals['flags']} flags"
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Read the agent's run log.")
    parser.add_argument("log", type=Path, nargs="?", default=DEFAULT_PATH)
    parser.add_argument("--run", help="show one run step by step, by its run id")
    parser.add_argument("--review", action="store_true", help="only the runs that need a look")
    args = parser.parse_args(argv)

    runs = load_runs(args.log)
    if args.run:
        chosen = [run for run in runs if run["run_id"] == args.run]
        if not chosen:
            raise SystemExit(f"no run {args.run} in {args.log}")
        print(timeline(chosen[-1]), end="")
        return
    if args.review:
        runs = [run for run in runs if needs_review(run)]
    print(summary(runs), end="")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # the requests are in Hebrew, also when the output is piped
    main()
