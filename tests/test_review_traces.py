"""Unit tests for the trace review script, on a small log written by run_log itself. No model, no network."""

from datetime import datetime

import pytest

import review_traces as rt
import run_log as rl


class FakeClock:
    def __init__(self):
        self.seconds = 0.0

    def __call__(self) -> float:
        return self.seconds

    def tick(self, seconds: float) -> None:
        self.seconds += seconds


USAGE = {"api_calls": 1, "cache_hits": 0, "prompt_tokens": 300, "output_tokens": 100, "total_tokens": 400}


@pytest.fixture
def log_path(tmp_path):
    """Three runs: one answered, one answered with a flag, one that failed in a model step."""
    path = tmp_path / "agent-runs.jsonl"
    clock = FakeClock()

    def run(turn: int, request: str) -> rl.RunLog:
        return rl.RunLog(path, "s1", turn, request, clock=clock, now=lambda: datetime(2026, 12, 11, 10, 0, turn))

    with run(1, "דירת 3 חדרים בגבעתיים עם מעלית") as log:
        with log.step("understand_request", "model") as step:
            clock.tick(1.2)
            step.usage(USAGE)
            step.record(criteria={"rooms_min": 3})
        with log.step("search", "code") as step:
            clock.tick(0.004)
            step.record(found=11)
        log.finish("answered", shown=["gen-0019"])

    with run(2, "עד 7,500 כולל הכול") as log:
        with log.step("understand_request", "model") as step:
            clock.tick(1.0)
            step.usage(USAGE)
        with log.step("check_numbers", "guardrail") as step:
            step.flag("explanation rejected: 7900 is in no field")
        log.finish("answered", shown=["gen-0003"])

    with pytest.raises(TimeoutError):
        with run(3, "משהו שקט") as log:
            with log.step("understand_request", "model"):
                clock.tick(30)
                raise TimeoutError("no answer after 30 seconds")
    return path


# --- reading the file ---


def test_every_line_is_one_run(log_path):
    runs = rt.load_runs(log_path)
    assert [run["run_id"] for run in runs] == ["s1:1", "s1:2", "s1:3"]


def test_a_broken_line_is_reported_with_its_number(log_path):
    with log_path.open("ab") as file:
        file.write(b'{"run_id": "s1:4", "outcome"\n')
    with pytest.raises(ValueError, match="line 4"):
        rt.load_runs(log_path)


def test_empty_lines_are_skipped(log_path):
    with log_path.open("ab") as file:
        file.write(b"\n")
    assert len(rt.load_runs(log_path)) == 3


# --- which runs need a look ---


def test_a_run_needs_review_when_it_did_not_answer_or_failed_a_step_or_was_flagged(log_path):
    clean, flagged, failed = rt.load_runs(log_path)
    assert rt.needs_review(clean) is False
    assert rt.needs_review(flagged) is True  # answered, but a guardrail rejected something on the way
    assert rt.needs_review(failed) is True


def test_a_handled_step_error_also_needs_review(tmp_path):
    path = tmp_path / "log.jsonl"
    with rl.RunLog(path, "s", 1, "בקשה") as log:
        try:
            with log.step("explain", "model"):
                raise RuntimeError("503")
        except RuntimeError:
            pass
        log.finish("answered")
    assert rt.needs_review(rt.load_runs(path)[0]) is True


# --- the summary ---


def test_the_summary_has_a_row_for_every_run_and_the_totals(log_path):
    text = rt.summary(rt.load_runs(log_path))
    assert "runs: 3" in text
    assert "answered: 2" in text and "error: 1" in text
    assert "model requests: 2" in text
    assert "tokens: 800" in text
    assert "need review: 2" in text
    for run_id in ("s1:1", "s1:2", "s1:3"):
        assert run_id in text
    assert "דירת 3 חדרים בגבעתיים עם מעלית" in text


def test_the_summary_of_no_runs_says_so():
    assert rt.summary([]) == "no runs\n"


def test_a_long_request_is_cut_in_the_summary(tmp_path):
    path = tmp_path / "log.jsonl"
    with rl.RunLog(path, "s", 1, "א" * 200) as log:
        log.finish("answered")
    text = rt.summary(rt.load_runs(path))
    assert "א" * 61 not in text
    assert "א" * 60 in text


# --- one run as a timeline ---


def test_the_timeline_shows_every_step_in_order_with_time_and_tokens(log_path):
    text = rt.timeline(rt.load_runs(log_path)[0])
    assert "s1:1" in text and "answered" in text
    assert "דירת 3 חדרים בגבעתיים עם מעלית" in text
    assert text.index("understand_request") < text.index("search")
    assert "1,200 ms" in text and "4 ms" in text
    assert "400 tokens" in text
    assert '"rooms_min": 3' in text  # the detail of the step
    assert "gen-0019" in text  # the result


def test_the_timeline_shows_the_text_the_renter_was_shown_as_it_was_shown(tmp_path):
    # The agent logs the text of its answer (result.shown_text). It is printed as lines, not as one JSON string.
    path = tmp_path / "runs" / "agent-runs.jsonl"
    with rl.RunLog(path, "s1", 1, "דירה", clock=lambda: 1.0) as run:
        run.finish("answered", shown=["gen-0019"], shown_text='1. תל אביב\n   שכר דירה: 8,000 ש"ח לחודש\n\nהערה.\n')
    [logged] = rt.load_runs(path)
    text = rt.timeline(logged)
    assert (
        "shown to the renter:\n"
        "    | 1. תל אביב\n"
        '    |    שכר דירה: 8,000 ש"ח לחודש\n'
        "    |\n"
        "    | הערה.\n"
    ) in text
    assert 'result: {"shown": ["gen-0019"]}' in text  # the rest of the result, without the text again
    assert "\\n" not in text


def test_the_timeline_of_a_run_logged_before_the_text_was_kept_has_no_such_part(log_path):
    assert "shown to the renter" not in rt.timeline(rt.load_runs(log_path)[0])


def test_the_timeline_shows_a_flag_and_an_error_where_they_happened(log_path):
    runs = rt.load_runs(log_path)
    flagged = rt.timeline(runs[1])
    assert "explanation rejected: 7900 is in no field" in flagged
    assert flagged.index("check_numbers") < flagged.index("explanation rejected")
    failed = rt.timeline(runs[2])
    assert "TimeoutError: no answer after 30 seconds" in failed
    assert "30,000 ms" in failed


def test_the_timeline_shows_the_run_manifest_of_the_run(tmp_path):
    import run_manifest as rm

    git = {"commit": "a" * 40, "uncommitted_changes": True, "uncommitted_files": ["explain.py"]}
    manifest = rm.build("agent-run", datetime(2026, 12, 11, 9, 0, 0), git, {"explainer_prompt_version": 2}, None)
    path = tmp_path / "agent-runs.jsonl"
    now = lambda: datetime(2026, 12, 11, 10, 0, 0)
    with rl.RunLog(path, "s1", 1, "דירה", clock=FakeClock(), now=now, manifest=manifest) as log:
        log.finish("answered")
    text = rt.timeline(rt.load_runs(path)[0])
    for line in rm.in_words(manifest):
        assert line in text
    assert text.index("uncommitted changes: yes (explain.py)") < text.index("totals:")


def test_the_timeline_of_a_run_with_no_manifest_says_so(log_path):
    run = rt.load_runs(log_path)[0]
    assert "run manifest: none" in rt.timeline(run)
    del run["run_manifest"]  # a line written before the manifest existed has no such key
    assert "run manifest: none" in rt.timeline(run)


# --- the command line ---


def test_main_prints_the_summary(log_path, capsys):
    rt.main([str(log_path)])
    assert "runs: 3" in capsys.readouterr().out


def test_main_with_review_shows_only_the_runs_that_need_a_look(log_path, capsys):
    rt.main([str(log_path), "--review"])
    out = capsys.readouterr().out
    assert "s1:2" in out and "s1:3" in out
    assert "s1:1" not in out


def test_main_with_a_run_id_prints_its_timeline(log_path, capsys):
    rt.main([str(log_path), "--run", "s1:3"])
    assert "TimeoutError" in capsys.readouterr().out


def test_main_with_an_unknown_run_id_exits_with_a_clear_message(log_path):
    with pytest.raises(SystemExit, match="no run s1:9"):
        rt.main([str(log_path), "--run", "s1:9"])
