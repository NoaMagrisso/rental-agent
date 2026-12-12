"""Unit tests for the understanding step, with a fake model. No model, no network.

The fake model returns what a test scripts. The tests show what the code does with the answer:
what it turns into search criteria, and what it refuses.
"""

import json
from datetime import date, datetime

import pytest

import review_traces as rt
import run_log as rl
import understand as un
from typing import Optional

from schemas import Criteria, MonthPart

TODAY = date(2026, 12, 11)
LOCATIONS = {
    "tel_aviv": {"פלורנטין": ["ויטל"], "יפו": ["יפת"]},
    "givatayim": {"בורוכוב": ["כצנלסון"]},
    "ramat_gan": {"לב העיר": ["ביאליק"]},
}
NOTHING = dict(
    cities=[], neighborhoods=[], unknown_places=[], rooms_min=None, rooms_max=None, max_total_monthly=None,
    budget_includes=None, min_area_sqm=None, entry_immediate=False, entry_day=None, entry_month=None,
    entry_year=None, entry_month_part=None, must_have=[], nice_to_have=[], strength_not_said=[], free_text=None,
)


def asked(**given) -> un.RequestCriteria:
    """What the model reported. Everything the test does not give was not said by the renter."""
    return un.RequestCriteria(**{**NOTHING, **given})


def answer(about_renter: list[str] | None = None, **given) -> un.Understanding:
    return un.Understanding(criteria=asked(**given), profile={"about_renter": about_renter or []})


def criteria_of(**given) -> Criteria:
    criteria, problems = un.to_criteria(asked(**given), TODAY, LOCATIONS)
    assert problems == []
    return criteria


def problems_of(**given) -> list[str]:
    criteria, problems = un.to_criteria(asked(**given), TODAY, LOCATIONS)
    assert criteria is None
    return problems


class FakeUnderstander:
    """A fake model: returns the scripted answers in order, or raises. Counts like llm_client."""

    def __init__(self, stats: dict, *answers):
        self.stats = stats
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> un.Understanding:
        self.prompts.append(prompt)
        self.stats["api_calls"] += 1
        item = self.answers.pop(0)
        if isinstance(item, Exception):
            raise item
        self.stats["prompt_tokens"] += 700
        self.stats["output_tokens"] += 100
        self.stats["total_tokens"] += 800
        return item


@pytest.fixture
def stats() -> dict:
    return {key: 0 for key in rl.USAGE_KEYS}


@pytest.fixture
def path(tmp_path):
    return tmp_path / "runs" / "agent-runs.jsonl"


def run_understand(path, message: str, understander, stats: dict, previous=None, asked=None) -> un.Understood:
    with rl.RunLog(path, "s1", 1, message, clock=lambda: 100.0, now=lambda: datetime(2026, 12, 11, 10, 0, 0)) as run:
        understood = un.understand(message, previous, understander, run, stats, TODAY, LOCATIONS, asked)
        run.finish("answered")
    return understood


def logged(path) -> dict:
    [record] = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return record


# --- the structure the model fills ---


def test_the_model_reports_every_field_the_search_reads():
    # Criteria is what the search reads; RequestCriteria is what the model fills. They must stay in step.
    reported = set(un.RequestCriteria.model_fields)
    read_by_search = set(Criteria.model_fields)
    # The date is built in code from the parts below. The month, the part of it and the year the renter said stay in
    # the criteria only so that a card can say "entry in mid February" and nothing more (entry_asked_*).
    assert read_by_search - reported == {"entry_by", "entry_asked_month", "entry_asked_year", "entry_asked_part"}
    assert reported - read_by_search == {
        "unknown_places", "entry_immediate", "entry_day", "entry_month", "entry_year", "entry_month_part",
        # Read by the agent when the search found nothing, to decide whether to ask "required or preferred?"
        # (the relaxation step). Never by the search.
        "strength_not_said",
    }


def test_every_field_must_be_answered_so_not_said_is_written_on_purpose():
    for model in (un.RequestCriteria, un.RenterProfile, un.Understanding):
        assert all(field.is_required() for field in model.model_fields.values()), model.__name__


# --- from the model's answer to search criteria, in code ---


def test_a_request_with_nothing_said_gives_criteria_that_require_nothing():
    assert criteria_of() == Criteria()


def test_what_the_renter_said_is_carried_over_as_it_is():
    criteria = criteria_of(
        cities=["tel_aviv", "givatayim"], neighborhoods=["פלורנטין"], rooms_min=3, rooms_max=3.5,
        max_total_monthly=8000, budget_includes="arnona", min_area_sqm=60,
        must_have=["elevator"], nice_to_have=["balcony", "parking"], free_text="מוארת ושקטה",
    )
    assert criteria == Criteria(
        cities=["tel_aviv", "givatayim"], neighborhoods=["פלורנטין"], rooms_min=3, rooms_max=3.5,
        max_total_monthly=8000, budget_includes="arnona", min_area_sqm=60,
        must_have=["elevator"], nice_to_have=["balcony", "parking"], free_text="מוארת ושקטה",
    )


# --- what the budget covers, and how firmly a feature was asked for (prompt 4, Noa, 2026-12-12) ---


@pytest.mark.parametrize("covers", ["rent_only", "vaad", "arnona", "vaad_and_arnona"])
def test_what_the_renter_said_the_budget_covers_is_carried_over(covers):
    assert criteria_of(max_total_monthly=8000, budget_includes=covers).budget_includes == covers


def test_a_budget_whose_cover_was_not_said_stays_not_said_in_code():
    # Unknown stays unknown: code never fills a value. The agent asks when the answer matters.
    assert criteria_of(max_total_monthly=8000).budget_includes is None


def test_a_value_the_schema_does_not_list_for_the_cover_of_the_budget_is_refused_by_the_schema():
    with pytest.raises(ValueError):
        asked(max_total_monthly=8000, budget_includes="everything")


def test_how_firmly_a_feature_was_asked_for_is_reported_and_is_not_a_search_field():
    request = asked(must_have=["elevator", "parking"], strength_not_said=["parking"])
    criteria, problems = un.to_criteria(request, TODAY, LOCATIONS)
    assert problems == [] and criteria.must_have == ["elevator", "parking"]  # still a hard requirement until the renter answers
    assert "strength_not_said" not in Criteria.model_fields


def test_an_empty_free_text_is_nothing_said():
    assert criteria_of(free_text="  ").free_text is None


def test_a_feature_named_twice_is_one_requirement():
    assert criteria_of(must_have=["elevator", "elevator", "mamad"]).must_have == ["elevator", "mamad"]


# --- the entry date: the model reports the parts the renter said, code builds the date ---


def test_a_full_date_is_that_date():
    assert criteria_of(entry_day=15, entry_month=2, entry_year=2027).entry_by == date(2027, 2, 15)


def test_a_month_with_no_day_and_no_part_means_until_the_end_of_that_month():
    assert criteria_of(entry_month=2, entry_year=2027).entry_by == date(2027, 2, 28)
    assert criteria_of(entry_month=2, entry_year=2028).entry_by == date(2028, 2, 29)  # a leap year


def test_the_model_reports_which_part_of_the_month_was_said_and_never_a_day():
    # Noa, 2026-12-12, replacing the rule of step 3.12 (a month with no day): the model reports start, mid, end or
    # none, and code turns the part into a day. The field is a closed list, so the model cannot write a day in it.
    assert un.RequestCriteria.model_fields["entry_month_part"].annotation == Optional[MonthPart]
    with pytest.raises(ValueError):
        asked(entry_month=2, entry_month_part="10")
    assert not hasattr(un, "START_OF_MONTH_DAY") and "entry_start_of_month" not in un.RequestCriteria.model_fields


@pytest.mark.parametrize(
    "part, last_day", [("start", 10), ("mid", 20), ("end", 28), (None, 28)]
)
def test_a_part_of_the_month_is_the_latest_day_code_gives_it(part, last_day):
    # start = the 10th, mid = the 20th, end and no part = the last day of the month (our decision, Noa, 2026-12-12).
    criteria = criteria_of(entry_month=2, entry_year=2027, entry_month_part=part)
    assert criteria.entry_by == date(2027, 2, last_day)


def test_the_end_of_the_month_is_the_last_day_of_a_month_of_any_length():
    assert criteria_of(entry_month=1, entry_year=2027, entry_month_part="end").entry_by == date(2027, 1, 31)
    assert criteria_of(entry_month=2, entry_year=2028, entry_month_part="end").entry_by == date(2028, 2, 29)
    assert criteria_of(entry_month=4, entry_year=2027, entry_month_part="end").entry_by == date(2027, 4, 30)


def test_a_month_and_its_part_are_remembered_so_that_a_card_never_names_a_date_the_renter_did_not_say():
    criteria = criteria_of(entry_month=2, entry_month_part="mid")
    assert (criteria.entry_asked_month, criteria.entry_asked_year, criteria.entry_asked_part) == (2, None, "mid")
    said_year = criteria_of(entry_month=2, entry_year=2028)
    assert (said_year.entry_asked_month, said_year.entry_asked_year, said_year.entry_asked_part) == (2, 2028, None)


def test_a_part_of_a_month_with_no_year_passes_to_next_year_when_that_date_has_passed():
    # Today is 2026-12-11: the start of December (the 10th) has passed, the middle (the 20th) has not.
    assert criteria_of(entry_month=12, entry_month_part="start").entry_by == date(2027, 12, 10)
    assert criteria_of(entry_month=12, entry_month_part="mid").entry_by == date(2026, 12, 20)


def test_an_exact_date_is_used_as_it_is_and_is_not_a_month_request():
    exact = criteria_of(entry_day=15, entry_month=2, entry_year=2027)
    assert (exact.entry_by, exact.entry_asked_month, exact.entry_asked_year, exact.entry_asked_part) == (
        date(2027, 2, 15), None, None, None,
    )


def test_an_immediate_entry_and_no_entry_are_not_a_month_request():
    for given in (dict(entry_immediate=True), dict()):
        criteria = criteria_of(**given)
        assert (criteria.entry_asked_month, criteria.entry_asked_year, criteria.entry_asked_part) == (None, None, None)


def test_a_date_with_no_year_is_the_next_such_date_from_today():
    assert criteria_of(entry_month=1).entry_by == date(2027, 1, 31)  # January has passed this year
    assert criteria_of(entry_month=12).entry_by == date(2026, 12, 31)  # this month is not over
    assert criteria_of(entry_day=20, entry_month=12).entry_by == date(2026, 12, 20)
    assert criteria_of(entry_day=5, entry_month=12).entry_by == date(2027, 12, 5)  # the 5th has passed


def test_today_itself_has_not_passed():
    assert criteria_of(entry_day=11, entry_month=12).entry_by == TODAY


def test_immediate_entry_means_today():
    assert criteria_of(entry_immediate=True).entry_by == TODAY


def test_no_entry_date_said_means_no_requirement():
    assert criteria_of().entry_by is None


@pytest.mark.parametrize(
    "parts, problem",
    [
        (dict(entry_day=5), "an entry day, year or part of a month with no month"),
        (dict(entry_year=2027), "an entry day, year or part of a month with no month"),
        (dict(entry_day=30, entry_month=2, entry_year=2027), "not a date: day 30, month 2, year 2027"),
        (dict(entry_immediate=True, entry_month=3), "both an immediate entry and an entry date"),
        (dict(entry_immediate=True, entry_month_part="mid"), "both an immediate entry and an entry date"),
        (dict(entry_month_part="mid"), "an entry day, year or part of a month with no month"),
        (dict(entry_day=5, entry_month=2, entry_month_part="mid"), "both an entry day and a part of a month"),
    ],
)
def test_entry_parts_that_do_not_make_a_date_are_refused(parts, problem):
    assert problems_of(**parts) == [problem]


# --- what the code refuses: a hard requirement must never be dropped or bent silently ---


def test_a_place_outside_the_data_is_refused_and_named():
    assert problems_of(unknown_places=["חולון"]) == ["a place that is not in the data: חולון"]


def test_a_neighborhood_the_data_does_not_have_is_refused_even_when_the_model_lists_it():
    assert problems_of(neighborhoods=["פלורנטין", "שכונה-שאין"]) == ["a place that is not in the data: שכונה-שאין"]


def test_the_places_outside_the_data_are_listed_for_the_answer_to_the_renter():
    request = asked(neighborhoods=["יפו", "שכונה-שאין"], unknown_places=["חולון"])
    assert un.places_outside_the_data(request, LOCATIONS) == ["חולון", "שכונה-שאין"]


@pytest.mark.parametrize(
    "given, problem",
    [
        (dict(rooms_min=4, rooms_max=3), "rooms_min 4 is above rooms_max 3"),
        (dict(rooms_min=0), "rooms_min must be above zero, got 0"),
        (dict(max_total_monthly=0), "max_total_monthly must be above zero, got 0"),
        (dict(min_area_sqm=-5), "min_area_sqm must be above zero, got -5"),
    ],
)
def test_numbers_that_cannot_be_a_requirement_are_refused(given, problem):
    assert problems_of(**given) == [problem]


def test_every_problem_is_reported_not_only_the_first():
    assert len(problems_of(unknown_places=["חולון"], rooms_min=4, rooms_max=3, entry_day=5)) == 3


# --- the prompt ---


def test_the_first_prompt_holds_the_rules_the_date_the_known_places_and_the_message():
    prompt = un.build_prompt("דירת 3 חדרים בפלורנטין", None, TODAY, LOCATIONS)
    assert un.PROMPT_RULES in prompt
    assert "2026-12-11" in prompt
    for city, neighborhoods in LOCATIONS.items():
        assert city in prompt
        for neighborhood in neighborhoods:
            assert neighborhood in prompt
    assert un.NOTHING_YET in prompt
    assert f"{un.TEXT_OPEN}\nדירת 3 חדרים בפלורנטין\n{un.TEXT_CLOSE}" in prompt


def test_the_prompt_names_every_feature_a_renter_can_ask_for():
    from typing import get_args

    from schemas import FeatureName

    prompt = un.build_prompt("דירה", None, TODAY, LOCATIONS)
    for name in get_args(FeatureName):
        assert f"- {name}: {un.REQUIREMENT_NAMES[name]}" in prompt


def test_a_later_prompt_holds_what_was_understood_so_far_and_only_the_new_message():
    previous = answer(about_renter=["יש כלב"], cities=["ramat_gan"], max_total_monthly=8000)
    prompt = un.build_prompt("בעצם חשוב לי גם מעלית", previous, TODAY, LOCATIONS)
    assert un.NOTHING_YET not in prompt
    assert json.dumps(previous.model_dump(), ensure_ascii=False) in prompt
    assert "בעצם חשוב לי גם מעלית" in prompt


def test_the_prompt_holds_the_rule_that_people_are_never_a_search_field():
    # Guardrail 5 (design 9.3). The rule is guidance to the model; nothing in code can tell a
    # description of people from a description of a place, so this is all a unit test can check.
    prompt = un.build_prompt("דירה", None, TODAY, LOCATIONS)
    assert un.FAIRNESS_RULE in prompt
    assert prompt.index(un.FAIRNESS_RULE) < prompt.index(un.TEXT_OPEN)


def test_prompt_3_holds_the_three_rules_decided_after_the_first_real_run():
    prompt = un.build_prompt("דירה", None, TODAY, LOCATIONS)
    for rule in (un.RENTER_FACT_RULE, un.FREE_TEXT_RULE, un.ENTRY_DATE_RULE):
        assert rule in prompt
        assert prompt.index(rule) < prompt.index(un.TEXT_OPEN)


def test_the_prompt_holds_the_three_rules_of_e2():
    prompt = un.build_prompt("דירה", None, TODAY, LOCATIONS)
    for rule in (un.BUDGET_RULE, un.STRENGTH_RULE, un.ASKED_RULE):
        assert rule in prompt
        assert prompt.index(rule) < prompt.index(un.TEXT_OPEN)


def test_the_schema_sent_to_the_model_names_no_step_of_the_agent():  # since version 5
    # The description of RequestCriteria is part of the schema the model gets. Version 4 said that the router
    # reads strength_not_said, which stopped being true when the question moved to the relaxation step. The
    # model is told what to report, not which step of the agent reads it (Noa, 2026-12-12).
    sent = str(un.Understanding.model_json_schema())
    assert "strength_not_said" in sent
    for step in ("router", "relax_or_narrow", "ask_user", "relaxation step"):
        assert step not in sent
    assert "only reports how the renter named a feature" in un.RequestCriteria.__doc__


def test_the_budget_rule_tells_the_model_to_leave_the_cover_null_when_the_renter_did_not_say_it():
    for word in ("budget_includes", "rent_only", "vaad_and_arnona", "null", "did not say"):
        assert word in un.BUDGET_RULE
    assert "budget_includes_arnona" not in un.PROMPT_RULES  # replaced by budget_includes


def test_the_strength_rule_keeps_a_plainly_named_feature_a_requirement_and_reports_that_it_was_not_called_one():
    for word in ("strength_not_said", "must_have", "nice_to_have", "required"):
        assert word in un.STRENGTH_RULE


def test_the_prompt_holds_the_question_the_renter_was_asked_before_the_message():
    question = "מעלית: חובה או עדיף?"
    prompt = un.build_prompt("עדיף", answer(must_have=["elevator"]), TODAY, LOCATIONS, question)
    assert f"{un.ASKED_HEADING}\n{question}" in prompt
    assert prompt.index(question) < prompt.index(un.TEXT_OPEN)  # before the message, never inside it
    assert un.NO_QUESTION not in prompt


def test_a_prompt_with_no_question_asked_says_so():
    prompt = un.build_prompt("דירה", None, TODAY, LOCATIONS)
    assert f"{un.ASKED_HEADING}\n{un.NO_QUESTION}" in prompt


def test_a_fact_about_the_renter_is_told_to_go_to_the_profile_only():
    assert "profile only" in un.RENTER_FACT_RULE
    assert "must_have" in un.RENTER_FACT_RULE and "nice_to_have" in un.RENTER_FACT_RULE


def test_the_free_text_rule_keeps_costs_and_terms_out():
    for word in ("soft", "cost", "term"):
        assert word in un.FREE_TEXT_RULE


def test_the_entry_date_rule_tells_the_model_to_leave_a_day_or_a_year_the_renter_did_not_write():
    for field in ("entry_day", "entry_year"):
        assert field in un.ENTRY_DATE_RULE


def test_the_entry_date_rule_tells_the_model_to_report_the_part_of_the_month_and_never_a_day():
    for word in ("entry_month_part", "start", "mid", "end", "null", "never"):
        assert word in un.ENTRY_DATE_RULE
    assert "10" not in un.ENTRY_DATE_RULE and "20" not in un.ENTRY_DATE_RULE  # the days are the code's


def test_the_prompt_version_is_7_after_the_part_of_the_month_became_a_field():
    assert un.UNDERSTAND_PROMPT_VERSION == 7


def test_the_rules_hold_no_wording_of_the_requests_of_the_first_real_run():
    # Prompt rules are general (CLAUDE.md). The requests of 2026-12-11 are test material from now on.
    for wording in ("כלב", "כולל ועד", "תחילת ינואר", "dog"):
        assert wording not in un.PROMPT_RULES


def test_the_streets_are_not_in_the_prompt():
    # A renter is asked about cities and neighborhoods; a street is not a requirement the search reads.
    assert "ויטל" not in un.build_prompt("דירה", None, TODAY, LOCATIONS)


# --- the step: one request, the check, the run log ---


def test_a_good_answer_gives_criteria_and_is_logged_as_a_model_step_and_a_guardrail_step(path, stats):
    understander = FakeUnderstander(stats, answer(about_renter=["עובדת מהבית"], cities=["tel_aviv"], rooms_min=3))
    understood = run_understand(path, "3 חדרים בתל אביב, אני עובדת מהבית", understander, stats)

    assert understood.criteria == Criteria(cities=["tel_aviv"], rooms_min=3)
    assert understood.understanding.profile.about_renter == ["עובדת מהבית"]
    assert understood.problems == []
    assert len(understander.prompts) == 1

    record = logged(path)
    assert [(step["name"], step["kind"]) for step in record["steps"]] == [
        ("understand_request", "model"),
        ("check_criteria", "guardrail"),
    ]
    model_step, check_step = record["steps"]
    assert model_step["usage"]["api_calls"] == 1 and model_step["usage"]["total_tokens"] == 800
    assert model_step["detail"]["prompt_version"] == un.UNDERSTAND_PROMPT_VERSION
    assert model_step["detail"]["understanding"]["profile"] == {"about_renter": ["עובדת מהבית"]}
    assert check_step["detail"]["problems"] == []
    assert check_step["detail"]["criteria"]["cities"] == ["tel_aviv"]
    assert not rt.needs_review(record)


def test_the_step_gives_the_question_to_the_model_and_logs_that_one_was_asked(path, stats):
    question = "התקציב כולל ועד בית, ארנונה, את שניהם, או שכר דירה בלבד?"
    understander = FakeUnderstander(stats, answer(max_total_monthly=8000, budget_includes="rent_only"))
    understood = run_understand(path, "רק שכירות", understander, stats, answer(max_total_monthly=8000), asked=question)
    assert question in understander.prompts[0]
    assert understood.criteria.budget_includes == "rent_only"
    assert logged(path)["steps"][0]["detail"]["answers_a_question"] is True


def test_a_step_with_no_question_logs_that_none_was_asked(path, stats):
    run_understand(path, "דירה", FakeUnderstander(stats, answer()), stats)
    assert logged(path)["steps"][0]["detail"]["answers_a_question"] is False


def test_an_answer_the_code_refuses_gives_no_criteria_and_is_flagged(path, stats):
    understander = FakeUnderstander(stats, answer(unknown_places=["חולון"]))
    understood = run_understand(path, "דירה בחולון", understander, stats)
    assert understood.criteria is None
    assert understood.problems == ["a place that is not in the data: חולון"]
    assert understood.understanding is not None  # the model's answer is kept, to tell the renter what was wrong

    check_step = logged(path)["steps"][1]
    assert check_step["detail"] == {"problems": ["a place that is not in the data: חולון"], "criteria": None}
    assert len(check_step["flags"]) == 1 and "חולון" in check_step["flags"][0]
    # The request was understood; it is the place that the data does not have (the first real run, 2026-12-11).
    assert "not understood" not in check_step["flags"][0]
    assert rt.needs_review(logged(path))


def test_a_failed_model_request_gives_no_criteria_and_the_error_stays_on_its_step(path, stats):
    understander = FakeUnderstander(stats, RuntimeError("provider returned 503"))
    understood = run_understand(path, "דירה", understander, stats)
    assert understood.understanding is None and understood.criteria is None
    assert understood.problems == ["the model gave no answer"]

    record = logged(path)
    model_step, check_step = record["steps"]
    assert model_step["error"] == {"type": "RuntimeError", "message": "provider returned 503"}
    assert model_step["usage"]["api_calls"] == 1  # the failed request was spent, and is counted
    assert check_step["flags"] and record["error"] is None


def test_understand_loads_neither_the_model_sdk_nor_the_data_generation_code():
    import subprocess
    import sys
    from pathlib import Path

    check = (
        "import sys, understand; "
        "print(sorted({'llm_client', 'google.genai', 'generator', 'text_stage', 'text_plan'} & set(sys.modules)))"
    )
    out = subprocess.run(
        [sys.executable, "-c", check], cwd=Path(__file__).parent.parent, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"
