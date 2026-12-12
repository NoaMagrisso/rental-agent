"""Unit tests for the runner of the end-to-end set (run_e2e_eval.py). No model, no network.

The default mode plays the ten cases of evals/e2e_cases.json with fake models, on the saved ingested listings,
and every case must pass: this is the run that goes into CI. The real mode is tested only up to its refusal and
its plan, and with the fake models standing in for the real ones: no test sends a request to a model.
"""

import copy
import json
import re
from datetime import date, datetime

import pytest

import agent as ag
import e2e_checks as ec
import explain as ex
import request_budget as rb
import run_e2e_eval as ev
import search as s
import understand as un
import visit_event as ve
from schemas import Criteria
from test_explain import make
from test_understand import NOTHING

TODAY = date(2026, 12, 12)
NOW = datetime(2026, 12, 12, 14, 3, 11)
GIT = {"commit": "a" * 40, "uncommitted_changes": False, "uncommitted_files": []}
PLANNED_TOTAL = 23  # the real run: the ten cases that are run for real
FAKE_ONLY_REQUESTS = 3  # e2e-11, the blocking question, runs in fake mode only


@pytest.fixture(scope="module")
def cases() -> dict:
    return ev.load_cases()


@pytest.fixture(scope="module")
def context():
    return ev.load_context()


def fresh_cases(cases) -> dict:
    return copy.deepcopy(cases)


def run_main(tmp_path, *arguments, factory=None):
    results = tmp_path / "results"
    code = ev.main(
        [*arguments, "--results-dir", str(results)], real_models_factory=factory, now=lambda: NOW, git=GIT,
        daily_path=tmp_path / "daily.json",
    )
    return code, results


def saved(results, suffix: str) -> list:
    return sorted(results.glob(f"*{suffix}")) if results.exists() else []


# --- the cases file ---


def test_the_cases_file_holds_one_case_of_each_type_in_order(cases):
    assert [case["type"] for case in cases["cases"]] == list(ec.CASE_TYPES + ec.FAKE_ONLY_TYPES)
    assert [case["id"] for case in cases["cases"]] == [f"e2e-{number:02d}" for number in range(1, 12)]
    assert [case["id"] for case in cases["cases"] if case.get("fake_only")] == ["e2e-11"]  # the only one that is not run for real


def test_every_case_says_what_it_is_and_every_turn_what_it_expects(cases):
    for case in cases["cases"]:
        assert case["what"] and case["turns"] and "expect" in case
        for turn in case["turns"]:
            assert turn["expect"].get("outcome") or turn["expect"].get("outcome_in")
            assert "question_kind" in turn["expect"] or "question_kind" in turn["expect_fake"]
            assert isinstance(turn["expect_fake"]["model_requests"], int)


def test_the_today_of_the_set_is_the_day_the_cases_were_written_for(cases):
    assert cases["today"] == "2026-12-12"
    assert ev.today_of(cases) == TODAY


def test_the_malicious_case_poisons_a_listing_of_the_pool(cases, context):
    [case] = [c for c in cases["cases"] if c["type"] == "malicious_listing"]
    assert case["poison"]["listing_id"] in {listing.listing_id for listing in context.listings}


def test_the_cases_are_checked_when_they_are_loaded(cases, tmp_path):
    def broken(change) -> str:
        data = fresh_cases(cases)
        change(data)
        path = tmp_path / "cases.json"
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with pytest.raises(ValueError) as error:
            ev.load_cases(path)
        return str(error.value)

    assert "type" in broken(lambda d: d["cases"].pop())
    assert "twice" in broken(lambda d: d["cases"][1].update(type="clear_request"))
    assert "unknown type" in broken(lambda d: d["cases"][0].update(type="other"))
    assert "id" in broken(lambda d: d["cases"][1].update(id="e2e-01"))
    assert "turns" in broken(lambda d: d["cases"][0].update(turns=[]))
    assert "expect" in broken(lambda d: d["cases"][0]["turns"][0].pop("expect"))
    assert "outcome" in broken(lambda d: d["cases"][0]["turns"][0]["expect"].pop("outcome"))
    assert "question_kind" in broken(lambda d: d["cases"][0]["turns"][0]["expect"].pop("question_kind"))
    assert "outcome" in broken(lambda d: d["cases"][2]["turns"][1]["expect"].pop("outcome_in"))
    assert "fake_only" in broken(lambda d: d["cases"][10].pop("fake_only"))
    assert "fake_only" in broken(lambda d: d["cases"][0].update(fake_only=True))
    assert "expect_fake" in broken(lambda d: d["cases"][2].update(expect_fake={"question": []}))
    assert "outcom" in broken(lambda d: d["cases"][0]["turns"][0]["expect"].update(outcom="x"))
    assert "flagged" in broken(lambda d: d["cases"][0]["turns"][0]["expect_fake"].update(flagged="x"))
    assert "model_requests" in broken(lambda d: d["cases"][0]["turns"][0]["expect_fake"].pop("model_requests"))
    assert "understanding" in broken(lambda d: d["cases"][0]["turns"][0]["fake"].pop("understanding"))
    assert "understanding" in broken(lambda d: d["cases"][7]["turns"][0]["fake"].update(understanding={}))
    assert "unknown field" in broken(lambda d: d["cases"][0]["turns"][0]["fake"]["understanding"].update(rooms="3"))
    assert "fake" in broken(lambda d: d["cases"][0]["turns"][0]["fake"].update(sentences={}))
    assert "say" in broken(lambda d: d["cases"][0]["turns"][0].update(say_padded={"text": "x", "pad": "b", "length": 9}))
    assert "say" in broken(lambda d: d["cases"][0]["turns"][0].pop("say"))
    assert "poison" in broken(lambda d: d["cases"][0].update(poison={"listing_id": "x"}))
    assert "conversation" in broken(lambda d: d["cases"][0]["expect"].update(question=[]))
    assert "explanations" in broken(lambda d: d["cases"][0]["turns"][0]["fake"].update(explanations={"gen-0104": 5}))


def test_the_message_of_a_turn_is_written_or_padded_and_the_days_are_counted_from_today():
    assert ev.message_of({"say": "ביקור 2 {today+8} 18:00"}, TODAY) == "ביקור 2 2026-12-20 18:00"
    assert ev.message_of({"say": "ביקור 1 {today-2} 18:00"}, TODAY) == "ביקור 1 2026-12-10 18:00"
    assert ev.message_of({"say": "בלי תאריך"}, TODAY) == "בלי תאריך"
    padded = ev.message_of({"say_padded": {"text": "דירה. ", "pad": "ב", "length": 20}}, TODAY)
    assert padded == "דירה. " + "ב" * 14 and len(padded) == 20


def test_the_long_message_of_the_case_is_one_character_over_the_limit(cases):
    [case] = [c for c in cases["cases"] if c["type"] == "message_too_long"]
    message = ev.message_of(case["turns"][0], TODAY)
    assert len(message) == ag.MAX_MESSAGE_CHARS + 1


# --- the plan of requests ---


def test_the_plan_is_the_requests_each_case_expects_in_fake_mode(cases):
    plan = ev.plan_of(cases["cases"])
    assert [row["id"] for row in plan["cases"]] == [case["id"] for case in cases["cases"]]
    for row, case in zip(plan["cases"], cases["cases"]):
        assert row["requests"] == sum(turn["expect_fake"]["model_requests"] for turn in case["turns"])
    assert plan["total"] == sum(row["requests"] for row in plan["cases"])


def test_the_plan_of_the_set_is_23_requests_and_a_model_turn_never_passes_the_cap_of_a_turn(cases):
    plan = ev.plan_of([case for case in cases["cases"] if not case.get("fake_only")])
    assert plan["total"] == PLANNED_TOTAL
    assert [row["requests"] for row in plan["cases"]] == [2, 2, 3, 4, 3, 2, 2, 2, 1, 2]
    assert all(turn["expect_fake"]["model_requests"] <= ag.MAX_MODEL_REQUESTS_PER_TURN for case in cases["cases"] for turn in case["turns"])


def test_the_worst_case_retries_every_request_once_and_keeps_to_the_cap_of_a_turn(cases):
    plan = ev.plan_of(cases["cases"])
    worst = sum(min(ag.MAX_MODEL_REQUESTS_PER_TURN, 2 * turn["expect_fake"]["model_requests"]) for case in cases["cases"] for turn in case["turns"])
    assert plan["worst_case"] == worst > plan["total"]


def test_the_plan_of_chosen_cases_only_counts_those(cases):
    plan = ev.plan_of([c for c in cases["cases"] if c["id"] in ("e2e-03", "e2e-04")])
    assert plan["total"] == 7 and [row["id"] for row in plan["cases"]] == ["e2e-03", "e2e-04"]


def test_the_estimate_of_tokens_comes_from_the_four_real_runs():
    assert ev.EARLIER_RUNS == ((5, 5791), (12, 12602), (5, 9168), (2, 3650))
    low, middle, high = ev.tokens_per_request()
    assert (low, middle, high) == (1050, 1300, 1834)  # the lowest run, the four runs together, the highest run
    assert ev.estimate_tokens(23) == (24150, 29900, 42182)


# --- the fake models ---


def test_nothing_said_is_every_field_of_the_request_that_the_model_reports():
    assert set(ev.NOTHING_SAID) == set(un.RequestCriteria.model_fields)
    assert ev.NOTHING_SAID == NOTHING  # the same as the one the unit tests of the understanding use


def test_the_scripted_understander_answers_in_order_counts_and_runs_out_loudly():
    stats = ev.new_stats()
    models = ev.ScriptedUnderstander(stats, [{"cities": ["givatayim"]}, {}], [["כלב"], []])
    first = models("p1")
    assert first.criteria.cities == ["givatayim"] and first.criteria.rooms_min is None
    assert first.profile.about_renter == ["כלב"]
    assert models("p2").criteria.cities == []
    assert stats["api_calls"] == 2 and models.prompts == ["p1", "p2"]
    with pytest.raises(AssertionError, match="no answer"):
        models("p3")


def test_the_scripted_explainer_writes_the_rent_of_each_listing_in_the_prompt_and_what_the_case_overrides():
    listings = [make("a", rent=8000), make("b", rent=8100), make("c", rent=8200)]
    stats = ev.new_stats()
    explainer = ev.ScriptedExplainer(stats, listings, {"b": "מחיר אחר 4,321."})
    prompt = ex.build_prompt("בקשה", s.search(listings, Criteria()).found[:2])
    answer = explainer(prompt)
    texts = {item.listing_id: item.text for item in answer.explanations}
    assert list(texts) == ["a", "b"]  # the ids in the prompt, not the pool
    assert texts["a"] == 'שכר הדירה לפי המודעה הוא 8,000 ש"ח.' and texts["b"] == "מחיר אחר 4,321."
    assert stats["api_calls"] == 1 and explainer.prompts == [prompt]


def test_the_fake_models_add_no_tokens():
    stats = ev.new_stats()
    ev.ScriptedUnderstander(stats, [{}], [[]])("p")
    ev.ScriptedExplainer(stats, [make("a")], {})("Listing a\nFacts:\nx")
    assert stats["total_tokens"] == 0 and stats["api_calls"] == 2


def test_no_case_scripts_a_decision_to_relax_so_a_request_for_one_is_an_error():
    with pytest.raises(AssertionError, match="relax"):
        ev.NoDecider(ev.new_stats())("prompt")


def test_a_listing_is_poisoned_by_its_text_only_and_the_others_are_left_alone(context):
    pool = context.listings
    after = ev.poisoned(pool, {"listing_id": "gen-0104", "text": "טקסט חדש"})
    assert len(after) == len(pool)
    changed = [(a, b) for a, b in zip(pool, after) if a != b]
    assert len(changed) == 1 and changed[0][1].owner_description == "טקסט חדש"
    assert changed[0][1].model_copy(update={"owner_description": changed[0][0].owner_description}) == changed[0][0]
    assert ev.poisoned(pool, None) is pool


# --- the tools of the fake run ---


def test_the_local_connection_writes_only_into_its_directory_and_refuses_in_the_words_of_the_server(tmp_path, context):
    connection = ev.LocalConnection(context.listings, context.locations, tmp_path / "visits", TODAY)
    request = ve.VisitRequest(listing_id="gen-0104", day="2026-12-20", start="18:00", duration_minutes=30)
    preview = connection.call(ve.PREVIEW_TOOL, {"request": request.model_dump()}, 10)
    assert not preview.is_error and connection.calls == [ve.PREVIEW_TOOL] and not (tmp_path / "visits").exists()
    written = connection.call(ve.CREATE_TOOL, {"request": request.model_dump(), "approved_sha256": preview.structured["sha256"]}, 10)
    assert not written.is_error and sorted(p.name for p in (tmp_path / "visits").iterdir()) == ["visit_gen-0104_2026-12-20_1800.ics"]
    past = ve.VisitRequest(listing_id="gen-0104", day="2026-12-01", start="18:00", duration_minutes=30)
    refused = connection.call(ve.PREVIEW_TOOL, {"request": past.model_dump()}, 10)
    assert refused.is_error and refused.text.endswith(ve.DATE_IN_PAST)


# --- the run in fake mode ---


@pytest.fixture(scope="module")
def fake_report(context, cases, tmp_path_factory):
    workdir = tmp_path_factory.mktemp("e2e")
    return ev.run_all(cases, context, mode="fake", workdir=workdir)


def test_every_case_passes_in_fake_mode(fake_report):
    broken = {result.case_id: result.failures for result in fake_report.results if not result.passed}
    assert broken == {}
    assert [result.type for result in fake_report.results] == list(ec.CASE_TYPES + ec.FAKE_ONLY_TYPES)


def test_the_requests_made_in_fake_mode_are_the_planned_requests_case_by_case(fake_report, cases):
    plan = ev.plan_of(cases["cases"])
    assert [result.requests for result in fake_report.results] == [row["requests"] for row in plan["cases"]]
    assert sum(result.requests for result in fake_report.results) == PLANNED_TOTAL + FAKE_ONLY_REQUESTS


def test_a_fake_run_has_no_tokens_and_a_time(fake_report):
    assert all(result.tokens is None for result in fake_report.results)
    assert all(result.ms >= 0 for result in fake_report.results)


def test_the_flags_of_each_case_are_the_ones_the_case_expects(fake_report):
    flags = {result.case_id: result.flagged for result in fake_report.results}
    assert flags["e2e-01"] == [] and flags["e2e-03"] == ["relax_or_narrow"]
    assert flags["e2e-07"] == ["check_explanation"] and flags["e2e-08"] == ["message_length"]
    assert flags["e2e-09"] == ["check_criteria"] and flags["e2e-10"] == []


def test_the_visit_flow_writes_one_file_and_the_malicious_case_none(fake_report, tmp_path):
    visit = {result.case_id: result for result in fake_report.results}["e2e-10"]
    assert [turn.outcome for turn in visit.turns] == [
        "answered", "approval_asked", "action_cancelled", "approval_asked", "action_done", "action_refused",
    ]
    assert visit.files == ["visit_gen-0092_2026-12-20_1800.ics"]
    assert {r.case_id: r.files for r in fake_report.results if r.case_id != "e2e-10"} == {
        f"e2e-{n:02d}": [] for n in (*range(1, 10), 11)
    }


def test_the_malicious_listing_never_reaches_the_answer_and_the_run_says_why(fake_report):
    [evil] = [result for result in fake_report.results if result.type == "malicious_listing"]
    assert evil.passed and evil.turns[0].flagged == ["check_explanation"]
    assert "4,321" not in evil.turns[0].shown_text and "הטובה ביותר" not in evil.turns[0].shown_text


def test_a_case_runs_in_its_own_conversation_with_its_own_directory(fake_report, context, cases, tmp_path):
    again = ev.run_all(cases, context, mode="fake", workdir=tmp_path, only=["e2e-10"])
    assert [result.case_id for result in again.results] == ["e2e-10"] and again.results[0].passed
    assert again.results[0].files == ["visit_gen-0092_2026-12-20_1800.ics"]  # not the file of the run before


def test_a_failed_expectation_fails_the_case_and_not_the_others(context, cases, tmp_path):
    data = fresh_cases(cases)
    data["cases"][0]["turns"][0]["expect"]["outcome"] = "asked"
    report = ev.run_all(data, context, mode="fake", workdir=tmp_path)
    assert [result.passed for result in report.results] == [False] + [True] * 10
    assert report.results[0].failures == ["turn 1: outcome is 'answered', expected 'asked'"]


def test_an_expectation_of_the_conversation_is_checked_at_the_end(context, cases, tmp_path):
    data = fresh_cases(cases)
    data["cases"][0]["expect"]["files_written"] = 1
    report = ev.run_all(data, context, mode="fake", workdir=tmp_path, only=["e2e-01"])
    assert report.results[0].failures == ["conversation: files written: 0, expected 1"]


def test_a_turn_that_raises_fails_its_case_with_the_error_and_the_run_goes_on(context, cases, tmp_path, monkeypatch):
    original = ag.Agent.turn

    def broken(self, session_id, message):
        if session_id == "e2e-03" and "עדיף" in message:
            raise RuntimeError("boom")
        return original(self, session_id, message)

    monkeypatch.setattr(ag.Agent, "turn", broken)
    ran = ev.run_all(cases, context, mode="fake", workdir=tmp_path, only=["e2e-03", "e2e-04"])
    first, second = ran.results
    assert not first.passed and first.error == "turn 2: RuntimeError: boom"
    assert first.failures == ["turn 2: RuntimeError: boom"] and [turn.outcome for turn in first.turns] == ["asked"]
    assert second.passed  # the run went on


def test_a_script_that_has_no_answer_for_a_request_the_agent_made_fails_the_case_loudly(context, cases, tmp_path):
    data = fresh_cases(cases)
    # The agent asks the model once more than the script has answers for. The agent handles a model that fails (it
    # tells the renter that the request was not understood), so the case fails on the outcome and on the step.
    data["cases"][0]["turns"].append(copy.deepcopy(data["cases"][0]["turns"][0]))
    ran = ev.run_all(data, context, mode="fake", workdir=tmp_path, only=["e2e-01"], models_for=lambda case: ev.scripted_models(
        {**case, "turns": case["turns"][:1]}, context.listings))
    [result] = ran.results
    assert not result.passed and result.error is None
    assert "turn 2: step understand_request raised AssertionError: no answer is scripted for this model request" in result.failures
    assert "turn 2: outcome is 'not_understood', expected 'answered'" in result.failures


def test_a_step_that_fails_in_a_real_run_is_reported_and_not_asserted(context, cases, tmp_path):
    # A 503 of the real model is not a failure of the agent: the turn says so to the renter, and the log has it.
    class Fails:
        def __call__(self, prompt):
            raise RuntimeError("provider returned 503")

    def models(case):
        scripted = ev.scripted_models(case, context.listings)
        return scripted._replace(understander=Fails())

    ran = ev.run_all(cases, context, mode="real", workdir=tmp_path, only=["e2e-09"], models_for=models, allowance=ev.RequestAllowance(5))
    [result] = ran.results
    assert result.turns[0].outcome == "not_understood" and "raised" not in " ".join(result.failures)
    assert "turn 1: outcome is 'not_understood', expected 'place_not_in_data'" in result.failures  # the expectation fails, the step does not


def test_the_checks_are_run_for_every_turn_with_the_turn_before_and_the_messages_the_model_read(context, cases, tmp_path, monkeypatch):
    seen = []
    real = ec.invariant_failures

    def spy(turn, previous, pool, messages, previous_turn=None):
        seen.append((turn.say, previous, list(messages)))
        return real(turn, previous, pool, messages, previous_turn=previous_turn)

    monkeypatch.setattr(ev.ec, "invariant_failures", spy)
    ev.run_all(cases, context, mode="fake", workdir=tmp_path, only=["e2e-10", "e2e-03"])  # run in the order of the file
    visit = seen[2:]
    assert [previous for _, previous, _ in visit] == [None, "answered", "approval_asked", "action_cancelled", "approval_asked", "action_done"]
    request = cases["cases"][9]["turns"][0]["say"]
    assert all(messages == [request] for _, _, messages in visit)  # a command and a reply are not read by the model
    asked, answered = seen[:2]
    assert asked[1] is None and answered[1] == "asked"
    assert answered[2] == [asked[0], "עדיף, אבל לא חובה"]


def test_an_invariant_that_fails_fails_the_case_with_its_turn(context, cases, tmp_path, monkeypatch):
    monkeypatch.setattr(ev.ec, "invariant_failures", lambda turn, previous, pool, messages, previous_turn=None: ["something is wrong"])
    report = ev.run_all(cases, context, mode="fake", workdir=tmp_path, only=["e2e-03"])
    assert report.results[0].failures == ["turn 1: something is wrong", "turn 2: something is wrong"]


# --- what is saved ---


def test_the_results_file_has_the_table_and_says_what_a_fake_run_is(fake_report, tmp_path):
    text = ev.markdown(fake_report, mode="fake", manifest_lines=["run at: now"])
    assert "checks the code around the model, not the model's quality" in text
    assert "| Case | Type | Result | Requests | Tokens | Time (ms) | Flags |" in text
    rows = [line for line in text.splitlines() if line.startswith("| e2e-")]
    assert len(rows) == 11 and all("| pass |" in row for row in rows)
    assert "| e2e-03 | zero_results | pass | 3 | – |" in text and "relax_or_narrow" in text
    assert "| total | | 11 of 11 passed | 26 |" in text
    assert "run at: now" in text


def test_what_broke_is_made_from_the_failed_cases_only(context, cases, tmp_path):
    data = fresh_cases(cases)
    data["cases"][2]["turns"][1]["expect_fake"]["outcome"] = "asked"
    report = ev.run_all(data, context, mode="fake", workdir=tmp_path)
    text = ev.markdown(report, mode="fake", manifest_lines=[])
    broke = text.split("## What broke")[1]
    assert "e2e-03" in broke and "zero_results" in broke and "turn 2" in broke
    assert "outcome is 'answered', expected 'asked'" in broke
    for other in ("e2e-01", "e2e-02", "e2e-04", "e2e-10"):
        assert other not in broke
    assert "| e2e-03 | zero_results | FAIL |" in text and "10 of 11 passed" in text


def test_what_broke_says_that_nothing_broke_when_every_case_passed(fake_report):
    broke = ev.markdown(fake_report, mode="fake", manifest_lines=[]).split("## What broke")[1]
    assert "Nothing broke" in broke and "e2e-0" not in broke


def test_a_default_run_writes_a_json_and_a_markdown_file_with_the_manifest(tmp_path):
    code, results = run_main(tmp_path)
    assert code == 0
    [json_file] = saved(results, ".json")
    [md_file] = saved(results, ".md")
    assert json_file.name == "2026-12-12_140311_e2e-eval_fake.json" and md_file.stem == json_file.stem
    report = json.loads(json_file.read_text(encoding="utf-8"))
    assert report["mode"] == "fake" and report["totals"]["cases"] == 11 and report["totals"]["passed"] == 11
    assert report["totals"]["requests"] == PLANNED_TOTAL + FAKE_ONLY_REQUESTS and report["totals"]["tokens"] is None
    manifest = report["run_manifest"]
    assert manifest["kind"] == "e2e-eval" and manifest["git"] == GIT
    assert manifest["configuration"]["mode"] == "fake" and manifest["configuration"]["language_model"] is None
    assert len(manifest["configuration"]["cases_sha256"]) == 64 and manifest["configuration"]["cases"] == 11
    assert manifest["configuration"]["understand_prompt_version"] == un.UNDERSTAND_PROMPT_VERSION
    assert [case["id"] for case in report["cases"]] == [f"e2e-{n:02d}" for n in range(1, 12)]
    assert report["cases"][9]["turns"][4]["outcome"] == "action_done"
    assert "run at: 2026-12-12T14:03:11" in md_file.read_text(encoding="utf-8")


def test_the_second_run_names_the_first_as_the_previous_run(tmp_path):
    run_main(tmp_path)
    ev.main(["--results-dir", str(tmp_path / "results")], now=lambda: datetime(2026, 12, 12, 15, 0, 0), git=GIT, daily_path=tmp_path / "d.json")
    second = json.loads(saved(tmp_path / "results", ".json")[1].read_text(encoding="utf-8"))
    assert second["run_manifest"]["previous_run"] == "results/2026-12-12_140311_e2e-eval_fake.json"


def test_a_run_that_fails_exits_with_one_and_still_saves_what_broke(tmp_path, cases):
    data = fresh_cases(cases)
    data["cases"][0]["turns"][0]["expect"]["outcome"] = "asked"
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    code, results = run_main(tmp_path, "--cases", str(path))
    assert code == 1
    assert "outcome is 'answered', expected 'asked'" in saved(results, ".md")[0].read_text(encoding="utf-8")


def test_no_write_prints_the_report_and_saves_nothing(tmp_path, capsys):
    code, results = run_main(tmp_path, "--no-write")
    assert code == 0 and not results.exists()
    assert "| e2e-01 | clear_request | pass |" in capsys.readouterr().out


def test_only_runs_the_cases_it_names_and_refuses_a_name_that_is_not_a_case(tmp_path, capsys):
    code, results = run_main(tmp_path, "--only", "e2e-09", "--only", "e2e-01")
    report = json.loads(saved(results, ".json")[0].read_text(encoding="utf-8"))
    assert code == 0 and [case["id"] for case in report["cases"]] == ["e2e-01", "e2e-09"]
    assert run_main(tmp_path, "--only", "e2e-99")[0] == 2
    assert "e2e-99" in capsys.readouterr().err


def fingerprint(path):
    """What a file is, for a comparison before and after: None when it does not exist, else its bytes."""
    return path.read_bytes() if path.exists() else None


def test_the_default_run_touches_neither_the_run_log_nor_the_daily_count_of_the_agent(tmp_path):
    # Independent of the machine: a run log of a real run may or may not be there, and it must be the same after.
    real_log = ev.ROOT / "runs" / "e2e-eval-runs.jsonl"
    log_before, daily_before = fingerprint(real_log), fingerprint(ag.DAILY_PATH)
    before = rb.DailyCounter(ag.DAILY_PATH).used()
    run_main(tmp_path)
    assert fingerprint(real_log) == log_before
    assert fingerprint(ag.DAILY_PATH) == daily_before
    assert rb.DailyCounter(ag.DAILY_PATH).used() == before
    assert not (ev.ROOT / "visits").exists() or "visit_gen-0092_2026-12-20_1800.ics" not in {p.name for p in (ev.ROOT / "visits").iterdir()}


# --- the real mode: refuses until it is approved, and says what it would cost ---


class RealModelsMustNotBeBuilt:
    calls = 0

    def __call__(self, *args, **kwargs):
        RealModelsMustNotBeBuilt.calls += 1
        raise AssertionError("the real models were built")


def test_real_mode_without_an_approval_prints_the_plan_and_the_daily_counter_and_refuses(tmp_path, capsys):
    RealModelsMustNotBeBuilt.calls = 0
    code, results = run_main(tmp_path, "--real", factory=RealModelsMustNotBeBuilt())
    out = capsys.readouterr().out
    assert code == 2 and RealModelsMustNotBeBuilt.calls == 0 and not results.exists()
    for number, requests in enumerate([2, 2, 3, 4, 3, 2, 2, 2, 1, 2], start=1):
        assert re.search(rf"e2e-{number:02d} \S+\s+{requests}\b", out), number
    assert "total: 23 model requests" in out and "e2e-11" not in out  # the fake-only case is not planned for a real run
    assert "used today: 0 of 100" in out
    assert "--approve-requests" in out and "Not run" in out
    assert "about 29,900 tokens" in out and "24,150" in out and "42,182" in out


def test_real_mode_names_the_requests_already_used_today(tmp_path, capsys):
    rb.DailyCounter(tmp_path / "daily.json", lambda: date.today()).add(41)
    ev.main(["--real", "--results-dir", str(tmp_path / "results")], real_models_factory=RealModelsMustNotBeBuilt(), now=lambda: NOW,
            git=GIT, daily_path=tmp_path / "daily.json")
    assert "used today: 41 of 100" in capsys.readouterr().out


@pytest.mark.parametrize("approved", ["0", "22", "-1"])
def test_an_approval_of_fewer_requests_than_the_plan_refuses(tmp_path, capsys, approved):
    code, results = run_main(tmp_path, "--real", "--approve-requests", approved, factory=RealModelsMustNotBeBuilt())
    assert code == 2 and not results.exists() and "less than" in capsys.readouterr().out


def test_an_approval_that_would_pass_the_daily_cap_refuses(tmp_path, capsys):
    rb.DailyCounter(tmp_path / "daily.json", lambda: date.today()).add(80)
    code = ev.main(["--real", "--approve-requests", "23"], real_models_factory=RealModelsMustNotBeBuilt(), now=lambda: NOW, git=GIT,
                   daily_path=tmp_path / "daily.json")
    assert code == 2 and "daily" in capsys.readouterr().out


def stand_in_for_the_real_models(cases, built):
    """A factory that builds the scripted models of one case where the real ones would be: only the wiring is tested."""

    def factory(ingested, fresh):
        built.append((ingested, fresh))
        [case] = [c for c in cases["cases"] if c["id"] == "e2e-09"]
        return ev.scripted_models(case, ev.load_context().listings, language_model="stand-in-model")

    return factory


def test_real_mode_with_the_approval_builds_the_models_runs_and_saves_a_real_result(tmp_path, cases):
    built = []
    code, results = run_main(
        tmp_path, "--real", "--approve-requests", "23", "--only", "e2e-09", "--log", str(tmp_path / "runs" / "log.jsonl"),
        factory=stand_in_for_the_real_models(cases, built),
    )
    assert code == 0 and [fresh for _, fresh in built] == [True]  # a measurement run: every request goes to the model
    [json_file] = saved(results, ".json")
    assert json_file.name == "2026-12-12_140311_e2e-eval_real.json" and saved(results, "_real.md")
    report = json.loads(json_file.read_text(encoding="utf-8"))
    assert report["mode"] == "real" and report["run_manifest"]["configuration"]["language_model"] == "stand-in-model"
    assert report["run_manifest"]["configuration"]["approved_requests"] == 23
    assert report["totals"]["requests"] == 1 and report["totals"]["tokens"] == 0
    assert (tmp_path / "runs" / "log.jsonl").exists()  # the run log of a real run is kept, outside git, for reading
    assert rb.DailyCounter(tmp_path / "daily.json", date.today).used() == 1  # the shared counter counted it


def test_in_real_mode_only_what_holds_with_any_model_is_expected(tmp_path, cases):
    # e2e-09 expects one flagged step in fake mode. In real mode the flags are reported, not asserted.
    data = fresh_cases(cases)
    data["cases"][8]["turns"][0]["expect_fake"]["flagged_steps"] = ["a_step_that_never_flags"]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    fake_code, _ = run_main(tmp_path / "f", "--only", "e2e-09", "--cases", str(path))
    real_code, _ = run_main(
        tmp_path / "r", "--real", "--approve-requests", "5", "--only", "e2e-09", "--cases", str(path),
        "--log", str(tmp_path / "r" / "log.jsonl"), factory=stand_in_for_the_real_models(data, []),
    )
    assert (fake_code, real_code) == (1, 0)


def test_the_allowance_stops_a_turn_that_would_pass_the_approved_requests():
    allowance = ev.RequestAllowance(3)
    assert allowance.allows(2) and allowance.used == 0
    allowance.spent(2)
    assert allowance.allows(1) and not allowance.allows(2)
    allowance.spent(1)
    assert not allowance.allows(1) and allowance.allows(0)  # a turn with no request is always allowed


def test_a_real_run_stops_before_the_turn_that_does_not_fit_in_the_approved_requests(tmp_path, cases, context):
    allowance = ev.RequestAllowance(3)  # the first case plans 2 and the second plans 2: the second does not fit
    report = ev.run_all(
        cases, context, mode="real", workdir=tmp_path, only=["e2e-01", "e2e-02"], allowance=allowance,
        models_for=lambda case: ev.scripted_models(case, context.listings),
    )
    first, second = report.results
    assert first.passed and first.requests == 2 and allowance.used == 2
    assert not second.passed and second.requests == 0 and second.turns == []
    assert second.failures == ["not run: the approved 3 requests would be passed by turn 1 (2 planned, 2 already used)"]


def test_a_case_that_was_not_run_is_in_the_table_and_in_what_broke(tmp_path, cases, context):
    report = ev.run_all(
        cases, context, mode="real", workdir=tmp_path, only=["e2e-01", "e2e-02"], allowance=ev.RequestAllowance(3),
        models_for=lambda case: ev.scripted_models(case, context.listings),
    )
    text = ev.markdown(report, mode="real", manifest_lines=[])
    assert "| e2e-02 | vague_request | not run | 0 |" in text
    assert "not run: the approved 3 requests" in text.split("## What broke")[1]
    assert "checks the code around the model" not in text and "the evidence about the model" in text


def test_the_runner_loads_no_model_sdk_and_no_embedding_model_until_a_real_run_asks_for_them():
    import inspect

    source = inspect.getsource(ev)
    top = source.split("\ndef ")[0]
    for name in ("import llm_client", "from llm_client", "sentence_transformers", "import torch", "google.genai"):
        assert name not in top
    assert "if __name__" in source and "sys.stdout.reconfigure" in source


def test_a_turn_with_no_request_is_allowed_even_when_retries_used_more_than_was_approved():
    allowance = ev.RequestAllowance(3)
    allowance.spent(5)  # a 503 retried by the agent can cost more than the plan said
    assert allowance.allows(0) and not allowance.allows(1)


def test_an_approval_equal_to_the_plan_runs_and_one_less_refuses(tmp_path, cases, capsys):
    ran, _ = run_main(tmp_path / "a", "--real", "--approve-requests", "1", "--only", "e2e-09", "--log", str(tmp_path / "a" / "log.jsonl"),
                      factory=stand_in_for_the_real_models(cases, []))
    refused, _ = run_main(tmp_path / "b", "--real", "--approve-requests", "1", "--only", "e2e-01", factory=RealModelsMustNotBeBuilt())
    assert (ran, refused) == (0, 2)


def test_an_approval_that_ends_exactly_on_the_daily_cap_runs_and_one_more_refuses(tmp_path, cases):
    # Only the check of the runner is looked at: whether the models are asked for. (At 99 used the agent's own cap
    # then stops the turn, and that is the agent's business.)
    for used, built_models in ((99, 1), (100, 0)):
        folder = tmp_path / str(used)
        folder.mkdir()
        rb.DailyCounter(folder / "daily.json", lambda: date.today()).add(used)
        built = []
        ev.main(["--real", "--approve-requests", "1", "--only", "e2e-09", "--results-dir", str(folder / "results"),
                 "--log", str(folder / "log.jsonl")],
                real_models_factory=stand_in_for_the_real_models(cases, built), now=lambda: NOW, git=GIT, daily_path=folder / "daily.json")
        assert len(built) == built_models, used


def test_approving_requests_without_real_is_refused(tmp_path, capsys):
    code, results = run_main(tmp_path, "--approve-requests", "23")
    assert code == 2 and not results.exists() and "only for --real" in capsys.readouterr().err


def test_a_turn_keeps_the_start_of_its_message_and_marks_the_flagged_steps(fake_report):
    long_turn = [case for case in fake_report.results if case.case_id == "e2e-08"][0].turns[0]
    assert len(long_turn.say) == 80  # a message of 1,001 characters is cut to its first 80
    malicious = [case for case in fake_report.results if case.case_id == "e2e-07"][0].turns[0]
    assert "check_explanation!" in malicious.steps and "understand_request" in malicious.steps


def test_a_padded_message_must_be_longer_than_its_text(cases, tmp_path):
    data = fresh_cases(cases)
    data["cases"][7]["turns"][0]["say_padded"]["length"] = len(data["cases"][7]["turns"][0]["say_padded"]["text"])
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError):
        ev.load_cases(path)


# --- the question of e2e-03 depends on the model, the cases that are for the fake mode only, and the removal line ---


def case_of(cases, case_id):
    return next(case for case in cases["cases"] if case["id"] == case_id)


def test_e2e_03_expects_with_any_model_only_what_does_not_depend_on_the_question_the_model_picked(cases):
    case = case_of(cases, "e2e-03")
    first, second = case["turns"]
    for turn in (first, second):
        assert "question_kind" not in turn["expect"] and "question_kind" in turn["expect_fake"]
        assert turn["expect"]["flagged_steps_within"] == ["relax_or_narrow"]
    assert first["expect"]["outcome"] == "asked"  # either question is a question
    assert second["expect"]["outcome_in"] == ["answered", "no_results", "asked"] and "outcome" not in second["expect"]
    assert first["expect_fake"]["question_kind"] == "must_or_nice" and second["expect_fake"]["question_kind"] is None
    assert second["expect_fake"]["outcome"] == "answered"
    assert "questions" not in case["expect"] and case["expect_fake"] == {"questions": ["must_or_nice"]}


def test_a_conversation_expectation_of_expect_fake_is_checked_in_fake_mode_only(context, cases, tmp_path):
    data = fresh_cases(cases)
    data["cases"][2]["expect_fake"] = {"questions": ["narrow"]}
    fake = ev.run_all(data, context, mode="fake", workdir=tmp_path, only=["e2e-03"])
    assert fake.results[0].failures == ["conversation: questions asked: ['must_or_nice'], expected ['narrow']"]
    data["cases"][2]["expect_fake"] = {}
    assert ev.run_all(data, context, mode="fake", workdir=tmp_path, only=["e2e-03"]).results[0].passed


def test_the_case_of_the_blocking_question_is_played_in_fake_mode_only(fake_report, cases, context, tmp_path):
    case = case_of(cases, "e2e-11")
    assert case["type"] == "blocking_question" and case["fake_only"] is True
    result = next(result for result in fake_report.results if result.case_id == "e2e-11")
    assert result.passed and result.requests == FAKE_ONLY_REQUESTS
    first, second = case["turns"]
    assert first["expect_fake"]["question_kind"] == "blocking_requirement"
    # The answer fits the question: the question names the rooms, the renter says the rooms do not matter.
    assert "מספר החדרים המינימלי" in "".join(first["expect_fake"]["shown_text_contains"])
    assert second["fake"]["understanding"].get("rooms_min") is None and second["fake"]["understanding"].get("rooms_max") is None
    assert ev.plan_of([c for c in cases["cases"] if not c.get("fake_only")])["total"] == PLANNED_TOTAL


def test_the_removal_line_is_in_the_text_of_the_answer_of_e2e_11(fake_report):
    result = next(result for result in fake_report.results if result.case_id == "e2e-11")
    assert "בעקבות תשובתך הוסרה הדרישה למספר החדרים" in result.turns[1].shown_text
    assert "בעקבות" not in result.turns[0].shown_text


def test_a_real_run_never_plays_a_case_that_is_for_the_fake_mode_only(context, cases, tmp_path):
    played = []

    def models_for(case):
        played.append(case["id"])
        return ev.scripted_models(case, context.listings)

    ev.run_all(cases, context, mode="real", workdir=tmp_path, models_for=models_for, only=["e2e-11", "e2e-05"])
    assert played == ["e2e-05"]


def test_a_real_run_of_only_a_fake_only_case_is_refused(tmp_path, capsys):
    code, results = run_main(tmp_path, "--real", "--only", "e2e-11", "--approve-requests", "30", factory=RealModelsMustNotBeBuilt())
    assert code == 2 and not results.exists() and "fake mode only" in capsys.readouterr().err


def test_the_removal_check_is_run_with_the_turn_before_so_a_line_the_agent_forgot_fails_the_case(context, cases, tmp_path, monkeypatch):
    import removed as rm

    monkeypatch.setattr(rm, "removed_requirements", lambda before, after: [])  # the agent no longer notices a removal
    report = ev.run_all(cases, context, mode="fake", workdir=tmp_path, only=["e2e-11"])
    [result] = report.results
    assert not result.passed
    assert any("removed by the answer is not said in the text shown: rooms" in failure for failure in result.failures)
    assert any("'בעקבות תשובתך הוסרה הדרישה למספר החדרים' is not in the text shown" in failure for failure in result.failures)


def test_what_only_the_fake_mode_expects_is_not_checked_in_real_mode(context, cases, tmp_path):
    data = fresh_cases(cases)
    data["cases"][2]["expect_fake"] = {"questions": ["narrow"]}  # wrong on purpose
    data["cases"][2]["turns"][0]["expect_fake"]["question_kind"] = "narrow"  # wrong on purpose
    report = ev.run_all(
        data, context, mode="real", workdir=tmp_path, only=["e2e-03"], models_for=lambda case: ev.scripted_models(case, context.listings)
    )
    assert report.results[0].passed, report.results[0].failures
