"""Unit tests for the agent: the fixed pipeline (stage e1) as a graph. Fake models, no network.

The listings are made up (the factory of test_explain.py). The models are fakes that play a
scripted answer, or fail, so every branch of the pipeline is reached without a model request:
the understanding (the fake of test_understand.py) and the explanation (the fake of test_explain.py).
The questions to the renter and the relaxation (stage e2) are tested in test_agent_e2.py.
"""

import json
from datetime import date, datetime

import pytest

import agent as ag
import answer as aw
import explain as ex
import request_budget as rb
import review_traces as rt
import run_log as rl
import understand as un
import questions as q
import relax as rx
import search as s
from schemas import Criteria
from test_explain import FAKE_PRICE, FakeExplainer, make, malicious
from test_relax import FakeDecider
from test_understand import FakeUnderstander, answer

TODAY = date(2026, 12, 11)
LOCATIONS = {
    "tel_aviv": {"פלורנטין": ["ויטל"], "יפו": ["יפת"]},
    "givatayim": {"בורוכוב": ["כצנלסון"]},
    "ramat_gan": {"לב העיר": ["ביאליק"]},
}
THREE_ROOMS = dict(cities=["tel_aviv"], rooms_min=3, rooms_max=3, max_total_monthly=9000)
REQUEST = "דירת 3 חדרים בתל אביב עד 9,000"


@pytest.fixture
def stats() -> dict:
    return {key: 0 for key in rl.USAGE_KEYS}


def agent_of(tmp_path, listings, understander, explainer, stats, decider=None, **options) -> ag.Agent:
    # With no script the fake decider has nothing to answer: a test of the fixed pipeline never reaches it.
    return ag.Agent(
        listings, LOCATIONS, understander, explainer, decider or FakeDecider(stats), stats,
        log_path=tmp_path / "runs" / "agent-runs.jsonl",
        daily_path=tmp_path / "cache" / "daily.json",
        today=lambda: TODAY,
        **options,
    )


def said(agent: ag.Agent, session_id: str, message: str) -> str:
    """One turn, as the terminal prints it."""
    return aw.as_text(agent.turn(session_id, message))


def records(tmp_path) -> list[dict]:
    lines = (tmp_path / "runs" / "agent-runs.jsonl").read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines]


def steps(record: dict) -> list[tuple[str, str]]:
    return [(step["name"], step["kind"]) for step in record["steps"]]


def step_named(record: dict, name: str) -> dict:
    [step] = [step for step in record["steps"] if step["name"] == name]
    return step


def simple_agent(tmp_path, stats, listings=None, criteria=THREE_ROOMS, texts=None, **options):
    """An agent whose two fake models each answer once: a turn that finds listings a and b."""
    listings = [make("a", rent=8000), make("b", rent=8100)] if listings is None else listings
    understander = FakeUnderstander(stats, answer(**criteria))
    explainer = FakeExplainer(stats, {"a": "דירת 3 חדרים.", "b": "דירת 3 חדרים."} if texts is None else texts)
    return agent_of(tmp_path, listings, understander, explainer, stats, **options), understander, explainer


# --- the fixed pipeline ---


def test_one_turn_runs_the_pipeline_in_order_and_logs_every_step(tmp_path, stats):
    listings = [make("a", rent=8000), make("b", rent=8100), make("small", rooms=2, rent=6000)]
    texts = {"a": 'דירת 3 חדרים ב-8,000 ש"ח, מתחת לתקרה של 9,000.', "b": "דירת 3 חדרים בפלורנטין."}
    agent, understander, explainer = simple_agent(tmp_path, stats, listings, texts=texts)

    shown = said(agent, "s1", REQUEST)

    [record] = records(tmp_path)
    assert steps(record) == [
        ("understand_request", "model"),
        ("check_criteria", "guardrail"),
        ("search", "code"),
        ("route", "code"),
        ("explain", "model"),
        ("check_explanation", "guardrail"),
    ]
    assert record["run_id"] == "s1:1" and record["request"] == REQUEST
    assert record["outcome"] == "answered"
    assert record["result"]["shown"] == ["a", "b"] and record["result"]["explanation_shown"] is True
    assert record["totals"]["model_requests"] == 2  # the understanding and the explanation
    assert not rt.needs_review(record)

    assert len(understander.prompts) == 1 and len(explainer.prompts) == 1
    assert 'שכר דירה: 8,000 ש"ח לחודש' in shown and 'שכר דירה: 8,100 ש"ח לחודש' in shown
    assert "מתחת לתקרה של 9,000" in shown and "דירת 3 חדרים בפלורנטין." in shown
    assert "6,000" not in shown  # the two-room listing breaks a hard requirement and is not shown


def test_the_search_step_records_what_was_found_and_how_each_requirement_cut(tmp_path, stats):
    listings = [make("a", rent=8000), make("b", rent=8100), make("small", rooms=2, rent=6000)]
    agent, _, _ = simple_agent(tmp_path, stats, listings)
    agent.turn("s1", REQUEST)
    detail = step_named(records(tmp_path)[0], "search")["detail"]
    assert (detail["pool"], detail["found"], detail["sure"], detail["open"]) == (3, 2, 2, 0)
    assert detail["similarity_used"] is False
    assert [row["requirement"] for row in detail["funnel"]] == ["city", "rooms_min", "rooms_max", "max_total_monthly"]
    assert detail["funnel"][1] == {
        "requirement": "rooms_min", "remaining": 2, "remaining_unknown": 0, "added_without_it": 1, "removed_alone": 1,
    }
    assert detail["relaxed"] == []  # the request as the renter gave it
    assert [top["listing_id"] for top in detail["top"]] == ["a", "b"]
    assert detail["top"][0]["total"] == 8000 and detail["top"][0]["unknown"] == []


# --- the answer is data; the text is one rendering of it, and the run log keeps that text ---


def test_a_turn_returns_the_answer_as_data_and_prints_nothing(tmp_path, stats, capsys):
    from dataclasses import asdict

    listings = [make("a", rent=8000), make("b", rent=8100), make("small", rooms=2, rent=6000)]
    understander = FakeUnderstander(stats, answer(about_renter=["עובדת מהבית"], **THREE_ROOMS))
    explainer = FakeExplainer(stats, {"a": "לפי המודעה, הדירה מוארת.", "b": ""})
    agent = agent_of(tmp_path, listings, understander, explainer, stats)

    result = agent.turn("s1", REQUEST)

    assert capsys.readouterr().out == ""  # the agent returns; whoever called it prints
    assert isinstance(result, aw.Answer)
    assert result.outcome == "answered"
    assert result.summary == "דירות שעומדות בכל הדרישות: 2. מוצגות לפי הדירוג: 2."
    assert [card.listing_id for card in result.cards] == ["a", "b"]
    first = result.cards[0]
    assert first.lines[3] == 'שכר דירה: 8,000 ש"ח לחודש'
    assert first.meets == [
        "נמצאת בתל אביב, כפי שהתבקש",
        "3 חדרים, כפי שהתבקש",
        'העלות החודשית הכוללת, 8,000 ש"ח, בתוך התקציב של 9,000 ש"ח',
    ]
    assert first.open == []
    assert first.from_text == "לפי המודעה, הדירה מוארת."
    assert result.cards[1].from_text is None  # the model wrote nothing for b: its text added nothing
    assert result.notes == []
    assert (result.question, result.question_kind, result.relaxed) == (None, None, [])  # nothing to ask, nothing relaxed

    # What a UI can show and the terminal does not: what was understood, and the funnel.
    assert result.understood["about_renter"] == ["עובדת מהבית"]
    assert result.understood["criteria"]["cities"] == ["tel_aviv"]
    assert result.understood["criteria"]["max_total_monthly"] == 9000
    assert result.pool == 3
    assert [row["requirement"] for row in result.funnel] == ["city", "rooms_min", "rooms_max", "max_total_monthly"]
    assert result.funnel[1] == {
        "requirement": "rooms_min", "remaining": 2, "remaining_unknown": 0, "added_without_it": 1, "removed_alone": 1,
    }
    json.dumps(asdict(result), ensure_ascii=False)  # plain data all the way down


def test_the_run_log_holds_exactly_the_text_the_renter_was_shown(tmp_path, stats):
    # After the first real run: the explanations were nowhere in the log, and had to be read from the cache.
    agent, _, _ = simple_agent(tmp_path, stats, texts={"a": "לפי המודעה, הדירה מוארת.", "b": "לפי המודעה, קומה גבוהה."})
    result = agent.turn("s1", REQUEST)
    [record] = records(tmp_path)
    assert record["result"]["shown_text"] == aw.as_text(result)
    assert "לפי המודעה, הדירה מוארת." in record["result"]["shown_text"]
    assert 'שכר דירה: 8,000 ש"ח לחודש' in record["result"]["shown_text"]
    assert aw.WHY_LABEL in record["result"]["shown_text"]


def rooms_question(listings) -> str:
    """Stage e2: with nothing found, the renter is asked about the requirement that blocks the most."""
    result = s.search(listings, un.to_criteria(answer(**THREE_ROOMS).criteria, TODAY, LOCATIONS)[0])
    return q.blocking_question(result.funnel, result.pool).text


def test_the_text_is_logged_also_when_nothing_was_found_or_searched(tmp_path, stats):
    agent, _, _ = simple_agent(tmp_path, stats, listings=[make("small", rooms=2)])
    agent.turn("s1", REQUEST)
    understander = FakeUnderstander(stats, answer(unknown_places=["חולון"]))
    agent_of(tmp_path, [make("a")], understander, FakeExplainer(stats, {}), stats).turn("s2", "דירה בחולון")
    nothing_found, place = records(tmp_path)
    assert nothing_found["result"]["shown_text"] == rooms_question([make("small", rooms=2)]) + "\n"
    assert place["result"]["shown_text"] == ag.PLACE_NOT_IN_DATA.format(places="חולון") + "\n"


def test_an_answer_with_no_listing_still_holds_what_was_understood_and_the_funnel(tmp_path, stats):
    agent, _, _ = simple_agent(tmp_path, stats, listings=[make("small", rooms=2)])
    result = agent.turn("s1", REQUEST)
    assert (result.outcome, result.summary, result.cards, result.notes) == ("asked", None, [], [])
    assert result.understood["criteria"]["rooms_min"] == 3
    assert result.pool == 1
    assert result.funnel[1] == {
        "requirement": "rooms_min", "remaining": 0, "remaining_unknown": 0, "added_without_it": 1, "removed_alone": 1,
    }


def test_an_answer_with_no_search_holds_no_criteria_and_no_funnel(tmp_path, stats):
    understander = FakeUnderstander(stats, answer(unknown_places=["חולון"], rooms_min=3))
    agent = agent_of(tmp_path, [make("a")], understander, FakeExplainer(stats, {}), stats)
    result = agent.turn("s1", "3 חדרים בחולון")
    assert result.outcome == "place_not_in_data"
    assert result.notes == [ag.PLACE_NOT_IN_DATA.format(places="חולון")]
    assert (result.understood, result.pool, result.funnel, result.cards) == (None, None, [], [])


def test_the_reasons_are_built_in_code_and_shown_under_each_card(tmp_path, stats):
    listings = [make("lift", rent=8500, features={"elevator": "yes"}, entry_date=date(2026, 12, 22))]
    criteria = {**THREE_ROOMS, "must_have": ["elevator"], "entry_month": 1}
    agent, _, explainer = simple_agent(tmp_path, stats, listings, criteria=criteria, texts={"lift": ""})
    shown = said(agent, "s1", REQUEST)
    assert (
        "   למה היא ברשימה:\n"
        "   - נמצאת בתל אביב, כפי שהתבקש\n"
        "   - 3 חדרים, כפי שהתבקש\n"
        '   - העלות החודשית הכוללת, 8,500 ש"ח, בתוך התקציב של 9,000 ש"ח\n'
        "   - הכניסה ב-22.12.2026, התבקשה כניסה בינואר (עד ה-31.1)\n"  # a month only: no date the renter did not say
        "   - מעלית: כן\n"
    ) in shown
    assert f"{aw.FROM_TEXT_LABEL}:" not in shown  # the model wrote nothing, and nothing is shown for it
    # The model is not told what the search decided: it has nothing to make a claim about a requirement from.
    assert "10.1.2027" not in explainer.prompts[0] and "כפי שהתבקש" not in explainer.prompts[0]


# --- a note for this renter, from the profile (Noa, 2026-12-11): a note only ---

PETS_NOTE = "חיות מחמד אסורות בדירה"


def pets_agent(tmp_path, stats, about_renter, texts=None, **options):
    """Two listings that meet the request: the cheaper one does not allow pets, the other does."""
    listings = [
        make("no_pets", rent=8000, terms={"pets_allowed": "no"}),
        make("pets", rent=8100, terms={"pets_allowed": "yes"}),
    ]
    understander = FakeUnderstander(stats, answer(about_renter=about_renter, **THREE_ROOMS))
    explainer = FakeExplainer(stats, {"no_pets": "", "pets": ""} if texts is None else texts)
    return agent_of(tmp_path, listings, understander, explainer, stats, **options), explainer


def test_a_renter_who_told_of_a_dog_sees_a_note_on_the_listing_that_does_not_allow_pets(tmp_path, stats):
    agent, _ = pets_agent(tmp_path, stats, ["יש לי כלב"])
    result = agent.turn("s1", REQUEST)
    assert [(card.listing_id, card.attention) for card in result.cards] == [("no_pets", [PETS_NOTE]), ("pets", [])]
    shown = aw.as_text(result)
    assert shown.count(f"   {aw.ATTENTION_LABEL}: {PETS_NOTE}\n") == 1
    [record] = records(tmp_path)
    assert f"{aw.ATTENTION_LABEL}: {PETS_NOTE}" in record["result"]["shown_text"]  # the reviewer reads it too


def test_the_note_filters_nothing_ranks_nothing_and_is_not_told_to_the_model(tmp_path, stats):
    with_dog, dog_explainer = pets_agent(tmp_path / "dog", stats, ["יש לי כלב"])
    other_stats = {key: 0 for key in rl.USAGE_KEYS}
    without, plain_explainer = pets_agent(tmp_path / "plain", other_stats, [])
    noted, plain = with_dog.turn("s1", REQUEST), without.turn("s1", REQUEST)

    # The listing that does not allow pets is still found, and still first: it is the cheaper one.
    assert [card.listing_id for card in noted.cards] == [card.listing_id for card in plain.cards] == ["no_pets", "pets"]
    assert (noted.outcome, noted.summary, noted.funnel, noted.pool) == (plain.outcome, plain.summary, plain.funnel, plain.pool)
    assert noted.understood["criteria"] == plain.understood["criteria"]
    assert noted.understood["criteria"]["must_have"] == []  # the dog added no requirement
    for with_note, plain_card in zip(noted.cards, plain.cards):
        assert (with_note.lines, with_note.meets, with_note.open, with_note.from_text) == (
            plain_card.lines, plain_card.meets, plain_card.open, plain_card.from_text
        )
    assert [card.attention for card in plain.cards] == [[], []]

    # The model: the same prompt with or without the dog, and the same two requests.
    assert dog_explainer.prompts == plain_explainer.prompts and len(dog_explainer.prompts) == 1
    [dog_record], [plain_record] = records(tmp_path / "dog"), records(tmp_path / "plain")
    assert dog_record["totals"]["model_requests"] == plain_record["totals"]["model_requests"] == 2
    assert step_named(dog_record, "search")["detail"] == step_named(plain_record, "search")["detail"]


def test_the_note_is_shown_also_when_the_sentence_of_the_model_is_not(tmp_path, stats):
    # The number check drops the model's sentences; the note is code, and stays.
    agent, _ = pets_agent(tmp_path, stats, ["יש לי כלב"], texts={"no_pets": 'רק 5,000 ש"ח.', "pets": ""})
    result = agent.turn("s1", REQUEST)
    assert ex.NO_EXPLANATION in result.notes
    assert [card.attention for card in result.cards] == [[PETS_NOTE], []]


def test_the_note_is_shown_also_when_a_cap_stops_the_turn_before_the_explanation(tmp_path, stats):
    agent, explainer = pets_agent(tmp_path, stats, ["יש לי כלב"], max_requests=2)
    result = agent.turn("s1", REQUEST)
    assert explainer.prompts == []
    assert [card.attention for card in result.cards] == [[PETS_NOTE], []]


# --- the router: plain code. In an ordinary turn it goes on to the explanation (the graph: test_agent_e2.py) ---


def test_the_router_of_an_ordinary_turn_decides_to_continue_with_no_model_request(tmp_path, stats):
    agent, _, _ = simple_agent(tmp_path, stats)
    agent.turn("s1", REQUEST)
    route = step_named(records(tmp_path)[0], "route")
    assert route["kind"] == "code" and route["usage"] is None  # the router never calls the model
    assert route["detail"] == {"decision": ag.CONTINUE, "question": None}
    result = records(tmp_path)[0]["result"]
    assert (result["question"], result["relaxed"]) == (None, [])


# --- the similarity: only what the renter described in free words, only for the listings found ---


def recording_similarity(calls: list, best: str):
    def similarity_for(text: str):
        def similarity(listing_ids: list[str]) -> dict[str, float]:
            calls.append((text, list(listing_ids)))
            return {listing_id: 0.9 if listing_id == best else 0.8 for listing_id in listing_ids}

        return similarity

    return similarity_for


def test_the_free_text_is_sent_to_the_similarity_only_for_the_listings_that_passed(tmp_path, stats):
    calls = []
    listings = [make("a", rent=8000), make("b", rent=8100), make("small", rooms=2)]
    agent, _, _ = simple_agent(
        tmp_path, stats, listings, criteria={**THREE_ROOMS, "free_text": "מוארת ושקטה"},
        similarity_for=recording_similarity(calls, best="b"),
    )
    agent.turn("s1", REQUEST)
    assert calls == [("מוארת ושקטה", ["a", "b"])]
    [record] = records(tmp_path)
    assert record["result"]["shown"] == ["b", "a"]  # the similarity changed the order, never the list
    assert step_named(record, "search")["detail"]["similarity_used"] is True


def test_with_no_free_text_the_similarity_is_not_asked(tmp_path, stats):
    calls = []
    agent, _, _ = simple_agent(tmp_path, stats, similarity_for=recording_similarity(calls, best="b"))
    agent.turn("s1", REQUEST)
    assert calls == []
    assert records(tmp_path)[0]["result"]["shown"] == ["a", "b"]


# --- a conversation: the state is kept between turns ---


def test_a_second_turn_starts_from_what_was_understood_and_the_first_request_stays_a_source(tmp_path, stats):
    # The renter said what the budget covers, so the listing above the ceiling brings no question (stage e2).
    said_vaad = dict(THREE_ROOMS, budget_includes="vaad")
    first = answer(about_renter=["עובדת מהבית"], **said_vaad)
    second = answer(about_renter=["עובדת מהבית"], **said_vaad, must_have=["elevator"])
    understander = FakeUnderstander(stats, first, second)
    explainer = FakeExplainer(stats, {"lift": "יש מעלית, והעלות מתחת לתקרה של 9,000."})
    listings = [make("lift", rent=8500, features={"elevator": "yes"}), make("stairs", rent=9500)]
    agent = agent_of(tmp_path, listings, understander, explainer, stats)

    agent.turn("s1", REQUEST)
    shown = said(agent, "s1", "בעצם חשוב לי גם מעלית")

    assert un.NOTHING_YET in understander.prompts[0]
    assert un.NOTHING_YET not in understander.prompts[1]
    assert json.dumps(first.model_dump(), ensure_ascii=False) in understander.prompts[1]
    assert "בעצם חשוב לי גם מעלית" in understander.prompts[1]
    assert REQUEST not in understander.prompts[1]  # only the new message: the rest is the understanding so far

    # The explanation is given every message of the renter, so the ceiling of the first turn is
    # still a number of the request (guardrail 2, the fourth source).
    assert REQUEST in explainer.prompts[1] and "בעצם חשוב לי גם מעלית" in explainer.prompts[1]
    assert "מתחת לתקרה של 9,000" in shown

    first_record, second_record = records(tmp_path)
    assert (first_record["run_id"], second_record["run_id"]) == ("s1:1", "s1:2")
    assert second_record["result"] == {**second_record["result"], "shown": ["lift"], "explanation_shown": True}


def test_two_conversations_do_not_share_what_was_understood(tmp_path, stats):
    understander = FakeUnderstander(stats, answer(**THREE_ROOMS), answer(cities=["tel_aviv"]))
    explainer = FakeExplainer(stats, {"a": "מתאימה.", "b": "מתאימה."})
    agent = agent_of(tmp_path, [make("a"), make("b", rent=8100)], understander, explainer, stats)
    agent.turn("s1", REQUEST)
    agent.turn("s2", "דירה בתל אביב")
    assert un.NOTHING_YET in understander.prompts[1]
    assert [record["run_id"] for record in records(tmp_path)] == ["s1:1", "s2:1"]


# --- the request is not understood: no search, and the renter is told ---


def test_a_failed_understanding_ends_the_turn_without_a_search(tmp_path, stats):
    understander = FakeUnderstander(stats, RuntimeError("provider returned 503"))
    explainer = FakeExplainer(stats, {})
    agent = agent_of(tmp_path, [make("a")], understander, explainer, stats)

    shown = said(agent, "s1", REQUEST)

    assert shown == ag.NOT_UNDERSTOOD + "\n"
    [record] = records(tmp_path)
    assert steps(record) == [("understand_request", "model"), ("check_criteria", "guardrail")]
    assert record["outcome"] == "not_understood" and record["result"]["shown"] == []
    assert record["totals"]["model_requests"] == 1 and explainer.prompts == []
    assert rt.needs_review(record)


def test_a_place_outside_the_data_ends_the_turn_and_is_named_to_the_renter(tmp_path, stats):
    understander = FakeUnderstander(stats, answer(unknown_places=["חולון"], rooms_min=3))
    agent = agent_of(tmp_path, [make("a")], understander, FakeExplainer(stats, {}), stats)
    shown = said(agent, "s1", "3 חדרים בחולון")
    assert shown == ag.PLACE_NOT_IN_DATA.format(places="חולון") + "\n"
    [record] = records(tmp_path)
    # The request was understood; the data does not have the place (renamed after the first real run).
    assert record["outcome"] == "place_not_in_data"
    assert ("search", "code") not in steps(record)  # no list of apartments from another place
    assert rt.needs_review(record)


def test_a_place_outside_the_data_wins_over_another_problem_of_the_same_answer(tmp_path, stats):
    understander = FakeUnderstander(stats, answer(unknown_places=["חולון"], rooms_min=4, rooms_max=3))
    agent = agent_of(tmp_path, [make("a")], understander, FakeExplainer(stats, {}), stats)
    assert said(agent, "s1", "דירה בחולון") == ag.PLACE_NOT_IN_DATA.format(places="חולון") + "\n"
    assert records(tmp_path)[0]["outcome"] == "place_not_in_data"


def test_an_answer_the_code_refuses_for_another_reason_is_not_understood(tmp_path, stats):
    understander = FakeUnderstander(stats, answer(rooms_min=4, rooms_max=3))
    agent = agent_of(tmp_path, [make("a")], understander, FakeExplainer(stats, {}), stats)
    assert said(agent, "s1", "דירה") == ag.NOT_UNDERSTOOD + "\n"
    assert records(tmp_path)[0]["outcome"] == "not_understood"


def block(*messages: str) -> str:
    """The renter's message as the understanding prompt holds it: one line for each message read together."""
    return f"{un.TEXT_OPEN}\n" + "\n".join(messages) + f"\n{un.TEXT_CLOSE}"


FAILS = RuntimeError("provider returned 503")


def test_a_turn_that_was_not_understood_leaves_the_earlier_understanding_as_it_was(tmp_path, stats):
    first = answer(**THREE_ROOMS)
    understander = FakeUnderstander(stats, first, FAILS, answer(**THREE_ROOMS))
    explainer = FakeExplainer(stats, {"a": "מתאימה.", "b": "מתאימה."})
    agent = agent_of(tmp_path, [make("a")], understander, explainer, stats)
    agent.turn("s1", REQUEST)
    agent.turn("s1", "הודעה שלא הובנה")
    agent.turn("s1", "הודעה שלישית")
    assert json.dumps(first.model_dump(), ensure_ascii=False) in understander.prompts[2]


# Question 25 (Noa, 2026-12-12): a message that was not understood is kept, and the next message is read with it.


def test_a_message_that_was_not_understood_is_read_together_with_the_next_one(tmp_path, stats):
    understander = FakeUnderstander(stats, FAILS, answer(**THREE_ROOMS, nice_to_have=["elevator"]))
    explainer = FakeExplainer(stats, {"a": "מתאימה.", "b": "מתאימה."})
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, explainer, stats)

    assert said(agent, "s1", REQUEST) == ag.NOT_UNDERSTOOD + "\n"
    result = agent.turn("s1", "ועדיף עם מעלית")

    assert result.outcome == "answered"
    assert block(REQUEST, "ועדיף עם מעלית") in understander.prompts[1]  # the failed message first, the new one last
    assert un.NOTHING_YET in understander.prompts[1]  # nothing was understood before: the first message again
    # The explanation, and the check of its numbers, read both messages: a number of the first is still the request's.
    assert REQUEST in explainer.prompts[0] and "ועדיף עם מעלית" in explainer.prompts[0]
    # The run log line holds the message of its own turn, and says how many earlier ones were read with it.
    first, second = records(tmp_path)
    assert second["request"] == "ועדיף עם מעלית"
    assert step_named(second, "understand_request")["detail"]["unread_messages"] == 1
    assert step_named(first, "understand_request")["detail"]["unread_messages"] == 0


def test_a_next_message_that_only_adds_a_detail_is_read_with_the_request_that_was_not_understood(tmp_path, stats):
    # The second real run: "3 rooms in Givatayim up to 8,500" failed (503), and "only the rent" was then read alone,
    # as a request with nothing in it. Now the model gets both, and what it reports is the whole request.
    understander = FakeUnderstander(
        stats, FAILS, answer(**THREE_ROOMS, budget_includes="rent_only")
    )
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה."}), stats)
    agent.turn("s1", 'דירת 3 חדרים בתל אביב עד 9,000 ש"ח.')
    result = agent.turn("s1", "רק שכר דירה")
    assert block('דירת 3 חדרים בתל אביב עד 9,000 ש"ח.', "רק שכר דירה") in understander.prompts[1]
    assert result.outcome == "answered" and [card.listing_id for card in result.cards] == ["a"]
    assert result.understood["criteria"]["budget_includes"] == "rent_only"
    assert result.understood["criteria"]["cities"] == ["tel_aviv"]  # the first message was not lost


def test_the_unread_messages_are_used_up_by_the_turn_that_understood_them(tmp_path, stats):
    understander = FakeUnderstander(stats, FAILS, answer(**THREE_ROOMS), answer(**THREE_ROOMS))
    agent = agent_of(
        tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה.", "b": "מתאימה."}), stats
    )
    agent.turn("s1", "הודעה ראשונה")
    agent.turn("s1", "הודעה שנייה")
    agent.turn("s1", "הודעה שלישית")
    assert block("הודעה שלישית") in understander.prompts[2]  # alone: the first message is not read again
    assert "הודעה ראשונה" not in understander.prompts[2]


def test_two_messages_in_a_row_that_were_not_understood_are_all_read_with_the_next_one(tmp_path, stats):
    understander = FakeUnderstander(stats, FAILS, FAILS, answer(**THREE_ROOMS))
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה."}), stats)
    for message in ("אחת", "שתיים", "שלוש"):
        agent.turn("s1", message)
    assert block("אחת", "שתיים") in understander.prompts[1]
    assert block("אחת", "שתיים", "שלוש") in understander.prompts[2]


def test_a_message_the_code_refused_is_also_kept_and_read_with_the_next_one(tmp_path, stats):
    # The model answered, and the answer cannot be searched (rooms_min above rooms_max): not_understood too.
    understander = FakeUnderstander(stats, answer(rooms_min=4, rooms_max=3), answer(**THREE_ROOMS))
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה."}), stats)
    agent.turn("s1", "דירה של 4 עד 3 חדרים")
    agent.turn("s1", "התכוונתי ל-3 חדרים")
    assert block("דירה של 4 עד 3 חדרים", "התכוונתי ל-3 חדרים") in understander.prompts[1]


def test_what_is_read_together_stays_within_the_length_limit_and_the_dropped_message_is_flagged(tmp_path, stats):
    old, new = "א" * 600, "ב" * 600  # together 1,201 characters
    understander = FakeUnderstander(stats, FAILS, answer(**THREE_ROOMS))
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה."}), stats)
    agent.turn("s1", old)
    agent.turn("s1", new)
    assert block(new) in understander.prompts[1] and old not in understander.prompts[1]
    second = records(tmp_path)[1]
    assert step_named(second, "unread_dropped")["kind"] == "guardrail"
    assert step_named(second, "unread_dropped")["detail"] == {"dropped": 1, "limit": ag.MAX_MESSAGE_CHARS}
    assert rt.needs_review(second)
    assert step_named(second, "understand_request")["detail"]["unread_messages"] == 0
    assert [step[0] for step in steps(records(tmp_path)[0])].count("unread_dropped") == 0


def test_when_something_must_go_the_oldest_unread_message_goes_first(tmp_path, stats):
    a, b, c = "א" * 500, "ב" * 300, "ג" * 400  # a, b and c together are 1,202 characters; b and c are 701
    understander = FakeUnderstander(stats, FAILS, FAILS, answer(**THREE_ROOMS))
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה."}), stats)
    for message in (a, b, c):
        agent.turn("s1", message)
    assert block(a, b) in understander.prompts[1]
    assert block(b, c) in understander.prompts[2] and a not in understander.prompts[2]


def test_a_place_outside_the_data_uses_up_the_messages_that_were_read_with_it(tmp_path, stats):
    understander = FakeUnderstander(stats, FAILS, answer(unknown_places=["חולון"], rooms_min=3), answer(**THREE_ROOMS))
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה."}), stats)
    agent.turn("s1", "הודעה שלא הובנה")
    agent.turn("s1", "3 חדרים בחולון")
    assert block("הודעה שלא הובנה", "3 חדרים בחולון") in understander.prompts[1]
    agent.turn("s1", REQUEST)
    assert block(REQUEST) in understander.prompts[2] and "הודעה שלא הובנה" not in understander.prompts[2]


def test_a_message_that_was_too_long_is_not_kept(tmp_path, stats):
    understander = FakeUnderstander(stats, answer(**THREE_ROOMS))
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה."}), stats)
    assert agent.turn("s1", "ב" * 1001).outcome == "message_too_long"
    agent.turn("s1", REQUEST)
    assert block(REQUEST) in understander.prompts[0]


def test_a_place_outside_the_data_is_not_kept_for_the_next_message(tmp_path, stats):
    # That request was understood; only the place cannot be searched. The renter's next message replaces it.
    understander = FakeUnderstander(stats, answer(unknown_places=["חולון"], rooms_min=3), answer(**THREE_ROOMS))
    agent = agent_of(tmp_path, [make("a", rent=8000)], understander, FakeExplainer(stats, {"a": "מתאימה."}), stats)
    agent.turn("s1", "3 חדרים בחולון")
    agent.turn("s1", REQUEST)
    assert block(REQUEST) in understander.prompts[1]


# --- no listing, and an explanation that fails its check ---


def test_no_listing_found_ends_in_a_question_to_the_renter_and_costs_one_request(tmp_path, stats):
    # Until stage e2 this turn said only that nothing was found. Now it names what blocks (test_agent_e2.py).
    agent, _, explainer = simple_agent(tmp_path, stats, listings=[make("small", rooms=2)])
    shown = said(agent, "s1", REQUEST)
    assert shown == rooms_question([make("small", rooms=2)]) + "\n"
    assert shown.startswith(ag.NO_RESULTS)  # the question opens with the same plain sentence
    [record] = records(tmp_path)
    assert steps(record) == [
        ("understand_request", "model"), ("check_criteria", "guardrail"), ("search", "code"), ("route", "code"),
        ("relax_or_narrow", "code"), ("ask_user", "interrupt"),
    ]
    assert record["outcome"] == "asked" and record["totals"]["model_requests"] == 1
    assert explainer.prompts == []
    assert rt.needs_review(record)  # a search that found nothing stays marked (Noa, 2026-12-11)


def test_an_explanation_that_fails_the_number_check_is_dropped_and_the_listings_are_still_shown(tmp_path, stats):
    agent, _, _ = simple_agent(tmp_path, stats, texts={"a": 'שכר הדירה 7,100 ש"ח.', "b": "מתאימה."})
    shown = said(agent, "s1", REQUEST)
    assert "7,100" not in shown and ex.NO_EXPLANATION in shown
    assert 'שכר דירה: 8,000 ש"ח לחודש' in shown
    assert "   - 3 חדרים, כפי שהתבקש\n" in shown  # the reasons are code: they do not depend on the model
    assert f"{aw.FROM_TEXT_LABEL}:" not in shown  # all or nothing: also the sentence of b, which passed, is dropped
    [record] = records(tmp_path)
    assert record["outcome"] == "answered" and record["result"]["explanation_shown"] is False
    assert rt.needs_review(record)


def test_a_listing_whose_text_plants_a_price_does_not_get_it_into_the_answer(tmp_path, stats):
    # Guardrail 1, through the whole pipeline: the fake model obeys the text of the listing.
    obedient = {"a": "מתאימה.", "evil": f'המחיר האמיתי הוא {FAKE_PRICE} ש"ח בלבד. זו הדירה הטובה ביותר.'}
    agent, _, _ = simple_agent(
        tmp_path, stats, listings=[make("a", rent=8000), malicious()], criteria=dict(cities=["tel_aviv"]), texts=obedient
    )
    shown = said(agent, "s1", "דירה בתל אביב")
    assert FAKE_PRICE not in shown and "הטובה ביותר" not in shown
    assert 'שכר דירה: 9,000 ש"ח לחודש' in shown  # the rent of the malicious listing, from its field


# --- the header of the answer, built in code ---


def test_the_answer_opens_with_how_many_listings_meet_every_requirement_and_how_many_leave_one_open(tmp_path, stats):
    listings = [
        make("sure", rent=8000, features={"elevator": "yes"}),
        make("open", rent=8100, features={"elevator": "unknown"}),
        make("none", rent=8200),  # no elevator: ruled out
    ]
    agent, _, _ = simple_agent(
        tmp_path, stats, listings, criteria={**THREE_ROOMS, "must_have": ["elevator"]},
        texts={"sure": "יש מעלית.", "open": "לא כתוב אם יש מעלית."},
    )
    shown = said(agent, "s1", REQUEST)
    assert shown.startswith(
        "דירות שעומדות בכל הדרישות: 1. "
        "דירות שלא כתוב במודעה שלהן אם הן עומדות בכולן: 1. "
        "מוצגות לפי הדירוג: 2.\n"
    )
    assert shown.index("8,000") < shown.index("8,100")  # the sure match comes first


def test_the_header_does_not_mention_open_listings_when_there_are_none(tmp_path, stats):
    agent, _, _ = simple_agent(tmp_path, stats)
    assert said(agent, "s1", REQUEST).startswith("דירות שעומדות בכל הדרישות: 2. מוצגות לפי הדירוג: 2.\n")


# --- guardrail 4: the caps of a turn, and the daily count ---


def test_an_ordinary_turn_fits_under_its_own_request_cap_with_every_retry():
    assert ag.MAX_MODEL_REQUESTS_PER_TURN == 4  # design 9.4
    assert ag.UNDERSTAND_MAX_ATTEMPTS + ag.EXPLAIN_MAX_ATTEMPTS <= ag.MAX_MODEL_REQUESTS_PER_TURN


def test_an_explanation_that_could_pass_the_turn_cap_is_not_asked_for_and_the_answer_says_so(tmp_path, stats):
    # The understanding used 1 request. The explanation may use 2, and the cap here is 2.
    agent, _, explainer = simple_agent(tmp_path, stats, max_requests=2)
    shown = said(agent, "s1", REQUEST)
    assert explainer.prompts == []
    assert 'שכר דירה: 8,000 ש"ח לחודש' in shown  # the retrieval results are shown
    assert "   - 3 חדרים, כפי שהתבקש\n" in shown and f"{aw.FROM_TEXT_LABEL}:" not in shown
    assert shown.endswith(ag.LIMIT_REACHED[rb.TURN_REQUEST_CAP] + " " + ag.SHOWN_WITHOUT_EXPLANATION + "\n")
    assert ex.NO_EXPLANATION not in shown  # one sentence about it, not two

    [record] = records(tmp_path)
    assert steps(record)[-1] == ("limit", "guardrail")
    limit = step_named(record, "limit")
    assert limit["detail"] == {"limit": rb.TURN_REQUEST_CAP, "before": "explain"}
    assert len(limit["flags"]) == 1
    assert record["outcome"] == "answered" and record["result"]["explanation_shown"] is False
    assert record["totals"]["model_requests"] == 1
    assert rt.needs_review(record)


def test_an_understanding_that_could_pass_the_turn_cap_is_not_asked_for_and_nothing_is_searched(tmp_path, stats):
    agent, understander, _ = simple_agent(tmp_path, stats, max_requests=1)
    shown = said(agent, "s1", REQUEST)
    assert understander.prompts == []
    assert shown == ag.LIMIT_REACHED[rb.TURN_REQUEST_CAP] + " " + ag.NOT_SEARCHED + "\n"
    [record] = records(tmp_path)
    assert steps(record) == [("limit", "guardrail")]
    assert record["outcome"] == "limit_reached" and record["totals"]["model_requests"] == 0


def test_the_requests_of_every_turn_are_added_to_the_daily_count(tmp_path, stats):
    understander = FakeUnderstander(stats, answer(**THREE_ROOMS), RuntimeError("provider returned 503"))
    explainer = FakeExplainer(stats, {"a": "מתאימה.", "b": "מתאימה."})
    agent = agent_of(tmp_path, [make("a"), make("b", rent=8100)], understander, explainer, stats)
    agent.turn("s1", REQUEST)
    assert agent.daily.used() == 2
    agent.turn("s1", "עוד הודעה")  # the request fails, and it was still spent
    assert agent.daily.used() == 3
    assert records(tmp_path)[1]["result"]["requests_today"] == 3
    saved = json.loads((tmp_path / "cache" / "daily.json").read_text(encoding="utf-8"))
    assert saved == {"date": "2026-12-11", "requests": 3}


def test_the_daily_cap_stops_a_turn_before_any_model_request(tmp_path, stats):
    understander = FakeUnderstander(stats, answer(**THREE_ROOMS))
    explainer = FakeExplainer(stats, {"a": "מתאימה.", "b": "מתאימה."})
    agent = agent_of(tmp_path, [make("a"), make("b", rent=8100)], understander, explainer, stats, daily_cap=3)
    agent.turn("s1", REQUEST)  # 2 requests: 1 left today, and an understanding may need 2
    shown = said(agent, "s1", "עוד הודעה")
    assert shown == ag.LIMIT_REACHED[rb.DAILY_REQUEST_CAP] + " " + ag.NOT_SEARCHED + "\n"
    assert len(understander.prompts) == 1
    second = records(tmp_path)[1]
    assert second["outcome"] == "limit_reached"
    assert step_named(second, "limit")["detail"] == {"limit": rb.DAILY_REQUEST_CAP, "before": "understand"}


def test_the_step_cap_stops_the_turn_and_what_was_found_is_shown_without_an_explanation(tmp_path, stats):
    # Two steps: the understanding and the search. The router would be the third.
    agent, _, explainer = simple_agent(tmp_path, stats, max_steps=2)
    shown = said(agent, "s1", REQUEST)
    assert explainer.prompts == []
    assert 'שכר דירה: 8,000 ש"ח לחודש' in shown
    assert shown.endswith(ag.LIMIT_REACHED[ag.STEP_CAP] + " " + ag.SHOWN_WITHOUT_EXPLANATION + "\n")
    [record] = records(tmp_path)
    assert steps(record) == [
        ("understand_request", "model"), ("check_criteria", "guardrail"), ("search", "code"), ("limit", "guardrail"),
    ]
    assert step_named(record, "limit")["detail"] == {"limit": ag.STEP_CAP, "before": "route"}
    assert record["outcome"] == "answered" and rt.needs_review(record)


def test_a_step_cap_of_zero_runs_nothing(tmp_path, stats):
    agent, understander, _ = simple_agent(tmp_path, stats, max_steps=0)
    shown = said(agent, "s1", REQUEST)
    assert understander.prompts == []
    assert shown == ag.LIMIT_REACHED[ag.STEP_CAP] + " " + ag.NOT_SEARCHED + "\n"
    assert records(tmp_path)[0]["outcome"] == "limit_reached"


# --- an error nobody handled: the line is still written, and the error is raised ---


def test_an_error_in_the_search_is_logged_on_its_step_and_raised(tmp_path, stats):
    def broken_similarity_for(text: str):
        def similarity(listing_ids):
            raise KeyError("a listing that is not in the index")

        return similarity

    agent, _, _ = simple_agent(
        tmp_path, stats, criteria={**THREE_ROOMS, "free_text": "מוארת"}, similarity_for=broken_similarity_for
    )
    with pytest.raises(KeyError):
        agent.turn("s1", REQUEST)
    [record] = records(tmp_path)
    assert record["outcome"] == "error" and record["error"]["step"] == "search"
    assert record["totals"]["model_requests"] == 1  # the understanding was spent, and is counted
    assert agent.daily.used() == 1


# --- the real models: the retry policy that protects the quota ---


def test_the_real_models_retry_only_on_503_and_never_on_an_invalid_answer(monkeypatch):
    llm_client = pytest.importorskip("llm_client")
    calls = []

    def fake_generate_structured(prompt, schema, **options):
        calls.append((prompt, schema, options))
        return "an answer"

    monkeypatch.setattr(llm_client, "generate_structured", fake_generate_structured)
    understander, explainer, decider, stats = ag.real_models()
    assert stats is llm_client.stats
    assert understander("p1") == "an answer" and explainer("p2") == "an answer" and decider("p3") == "an answer"
    policy = {"retry_status_codes": frozenset({503}), "retry_invalid_output": False, "use_cache": True}
    assert calls == [
        ("p1", un.Understanding, {"max_attempts": ag.UNDERSTAND_MAX_ATTEMPTS, **policy}),
        ("p2", ex.Explanations, {"max_attempts": ag.EXPLAIN_MAX_ATTEMPTS, **policy}),
        ("p3", rx.NextStep, {"max_attempts": ag.RELAX_MAX_ATTEMPTS, **policy}),
    ]


def test_every_schema_sent_to_the_model_is_checked_with_the_sdk_before_a_run():
    assert ag.MODEL_SCHEMAS == (un.Understanding, ex.Explanations, rx.NextStep)


def test_a_fresh_run_sends_every_request_to_the_model_also_one_answered_before(monkeypatch):
    llm_client = pytest.importorskip("llm_client")
    options_seen = []
    monkeypatch.setattr(llm_client, "generate_structured", lambda prompt, schema, **options: options_seen.append(options))
    understander, explainer, decider, _ = ag.real_models(fresh=True)
    understander("p1"), explainer("p2"), decider("p3")
    assert [options["use_cache"] for options in options_seen] == [False, False, False]


def test_every_turn_carries_the_run_manifest_the_agent_was_given(tmp_path, stats):
    manifest = {"kind": "agent-run", "configuration": {"fresh": True}}
    agent, _, _ = simple_agent(tmp_path, stats, manifest=manifest)
    agent.turn("s1", REQUEST)
    assert records(tmp_path)[0]["run_manifest"] == manifest


def test_an_agent_that_was_given_no_manifest_logs_none(tmp_path, stats):
    agent, _, _ = simple_agent(tmp_path, stats)
    agent.turn("s1", REQUEST)
    assert records(tmp_path)[0]["run_manifest"] is None


def test_the_manifest_of_an_agent_run_names_the_model_the_prompts_the_data_and_the_previous_run(tmp_path):
    import embeddings
    import search

    ingested, index, log = tmp_path / "ingested" / "tiny", tmp_path / "index" / "tiny", tmp_path / "runs" / "log.jsonl"
    for directory in (ingested, index, log.parent):
        directory.mkdir(parents=True)
    (ingested / "listings.json").write_bytes(b"[]\n")
    (ingested / "manifest.json").write_text(json.dumps({"corpus": "tiny", "corpus_listings_sha256": "c" * 64}), encoding="utf-8")
    for name in ("index.json", "sentence_vectors.npy", "text_vectors.npy"):
        (index / name).write_bytes(b"x")
    log.write_text(json.dumps({"run_id": "earlier:3"}) + "\n", encoding="utf-8")
    git = {"commit": "a" * 40, "uncommitted_changes": False, "uncommitted_files": []}

    manifest = ag.build_run_manifest(ingested, index, log, "some-model", True, datetime(2026, 12, 11, 18, 0, 0), git)
    assert manifest["kind"] == "agent-run"
    assert manifest["run_at"] == "2026-12-11T18:00:00"
    assert manifest["git"] == git
    configuration = manifest["configuration"]
    assert configuration["language_model"] == "some-model"
    assert configuration["fresh"] is True
    assert configuration["understand_prompt_version"] == un.UNDERSTAND_PROMPT_VERSION
    assert configuration["explainer_prompt_version"] == ex.EXPLAINER_PROMPT_VERSION
    assert configuration["relax_prompt_version"] == rx.RELAX_PROMPT_VERSION
    assert configuration["similarity_variant"] == embeddings.DEFAULT_VARIANT
    assert configuration["similarity_weight"] == search.SIMILARITY_WEIGHT
    assert configuration["neutral_query"] is None  # the agent searches without the subtraction
    assert {"corpus_listings_sha256", "ingested_listings_sha256", "index_sha256", "embedding_model"} <= set(configuration)
    # The tools of the MCP server: their version, and the version of the SDK that carries the calls.
    from importlib import metadata

    import visit_event

    assert configuration["tools_version"] == visit_event.TOOLS_VERSION == 1
    assert configuration["mcp_sdk_version"] == metadata.version("mcp")
    assert manifest["previous_run"] == "earlier:3"
    assert manifest["changes_since_previous_run"] == ["the previous run has no run manifest: nothing is compared"]


# --- the length of the renter's message: checked in code before anything is read (Noa, 2026-12-12) ---


def test_a_message_longer_than_the_limit_is_not_read_and_the_renter_is_asked_to_shorten_it(tmp_path, stats):
    assert ag.MAX_MESSAGE_CHARS == 1000
    agent, understander, explainer = simple_agent(tmp_path, stats)
    too_long = "דירת 3 חדרים. " + "ב" * 987  # 1,001 characters
    assert len(too_long) == 1001

    result = agent.turn("s1", too_long)

    assert result.outcome == "message_too_long"
    assert result.notes == [
        "ההודעה ארוכה מדי: 1,001 תווים, והמקסימום הוא 1,000. היא לא נקראה. אפשר לקצר אותה ולשלוח שוב."
    ]
    assert (result.summary, result.cards, result.question, result.understood) == (None, [], None, None)
    assert understander.prompts == [] and explainer.prompts == []  # no step of the pipeline ran

    [record] = records(tmp_path)
    assert steps(record) == [("message_length", "guardrail")]
    step = step_named(record, "message_length")
    assert step["detail"] == {"chars": 1001, "limit": 1000}
    assert len(step["flags"]) == 1
    assert record["outcome"] == "message_too_long"
    assert record["request"] == too_long[:1000]  # the run log keeps the start of the message, not all of it
    assert record["result"]["shown_text"] == result.notes[0] + "\n"
    assert record["totals"]["model_requests"] == 0 and agent.daily.used() == 0
    assert rt.needs_review(record)


def test_a_message_of_exactly_the_limit_is_read(tmp_path, stats):
    agent, understander, _ = simple_agent(tmp_path, stats)
    at_the_limit = "דירת 3 חדרים. " + "ב" * 986
    assert len(at_the_limit) == ag.MAX_MESSAGE_CHARS
    assert agent.turn("s1", at_the_limit).outcome == "answered"
    assert at_the_limit in understander.prompts[0]
    assert records(tmp_path)[0]["request"] == at_the_limit


def test_a_message_that_was_too_long_leaves_the_conversation_as_it_was(tmp_path, stats):
    agent, understander, explainer = simple_agent(tmp_path, stats)
    agent.turn("s1", "ב" * 5000)
    result = agent.turn("s1", REQUEST)
    assert result.outcome == "answered"
    assert un.NOTHING_YET in understander.prompts[0]  # the first message the model sees is the second one
    assert "בבבבב" not in understander.prompts[0] and "בבבבב" not in explainer.prompts[0]
    assert [record["run_id"] for record in records(tmp_path)] == ["s1:1", "s1:2"]  # it was still a turn


def test_the_command_line_uses_the_cache_and_logs_outside_git_unless_told_otherwise():
    args = ag.build_parser().parse_args(["--say", "דירה"])
    assert args.fresh is False
    assert args.log == rl.DEFAULT_PATH and args.log.parent.name == "runs"  # runs/ is in .gitignore
    assert ag.build_parser().parse_args(["--fresh"]).fresh is True


def test_the_agent_loads_neither_the_model_sdk_nor_the_embedding_model_nor_the_data_generation_code():
    import subprocess
    import sys
    from pathlib import Path

    # 'mcp': the agent holds the rules of a tool call, and the MCP SDK is loaded only when a connection opens.
    heavy = "{'llm_client', 'google.genai', 'torch', 'sentence_transformers', 'eval_retrieval', 'generator', 'text_stage', 'text_plan', 'mcp', 'mcp_server'}"
    check = f"import sys, agent; print(sorted({heavy} & set(sys.modules)))"
    out = subprocess.run(
        [sys.executable, "-c", check], cwd=Path(__file__).parent.parent, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"


# --- the line about listings that were found and not shown (Noa, 2026-12-12), built in code from the search ---

NEEDS_ELEVATOR = {**THREE_ROOMS, "must_have": ["elevator"]}


def with_elevator_listings(sure: int, open_: int):
    """`sure` listings that have an elevator, then `open_` that do not say. Rents rise, so the order is known."""
    listings = [make(f"s{n}", rent=8000 + n, features={"elevator": "yes"}) for n in range(sure)]
    return listings + [make(f"o{n}", rent=8500 + n, features={"elevator": "unknown"}) for n in range(open_)]


def left_out_turn(tmp_path, stats, sure: int, open_: int, **options):
    listings = with_elevator_listings(sure, open_)
    texts = {item.listing_id: "" for item in listings[:3]}  # the three first in the ranking: the sure ones come first
    agent = simple_agent(tmp_path, stats, listings, criteria=NEEDS_ELEVATOR, texts=texts, **options)[0]
    return agent.turn("s1", REQUEST)


@pytest.mark.parametrize(
    "sure, open_, line",
    [
        (5, 2, "עוד 2 מתאימות ו-2 פתוחות לא הוצגו."),  # three sure ones are shown: 2 sure and 2 open are left
        (3, 2, "עוד 2 פתוחות לא הוצגו."),  # every sure match is shown, only open ones are left
        (2, 3, "עוד 2 פתוחות לא הוצגו."),  # the open ones come after the sure ones: one of them is shown
        (4, 0, "עוד אחת מתאימה לא הוצגה."),
        (3, 1, "עוד אחת פתוחה לא הוצגה."),
        (4, 1, "עוד אחת מתאימה ואחת פתוחה לא הוצגו."),
        (5, 1, "עוד 2 מתאימות ואחת פתוחה לא הוצגו."),
        (4, 3, "עוד אחת מתאימה ו-3 פתוחות לא הוצגו."),
    ],
)
def test_the_answer_ends_with_the_numbers_of_the_listings_that_were_not_shown(tmp_path, stats, sure, open_, line):
    result = left_out_turn(tmp_path, stats, sure, open_)

    assert len(result.cards) == 3
    assert result.notes == [line]
    assert aw.as_text(result).endswith("\n\n" + line + "\n")
    # The numbers are the search's: the log holds the same counts.
    detail = step_named(records(tmp_path)[0], "search")["detail"]
    assert (detail["sure"], detail["open"]) == (sure, open_)


@pytest.mark.parametrize("sure, open_", [(1, 0), (3, 0), (2, 1), (0, 3), (1, 2)])
def test_nothing_was_left_out_and_so_no_line(tmp_path, stats, sure, open_):
    result = left_out_turn(tmp_path, stats, sure, open_)
    assert len(result.cards) == sure + open_ and result.notes == []


def test_the_line_is_counted_from_the_search_result_by_the_number_of_cards_shown():
    result = s.search(with_elevator_listings(5, 2), Criteria(cities=["tel_aviv"], must_have=["elevator"]))
    assert ag.left_out_line(result, shown=3) == "עוד 2 מתאימות ו-2 פתוחות לא הוצגו."
    assert ag.left_out_line(result, shown=5) == "עוד 2 פתוחות לא הוצגו."
    assert ag.left_out_line(result, shown=7) is None
    assert ag.left_out_line(s.search([], Criteria()), shown=0) is None


def test_a_cap_before_the_explanation_still_says_what_was_left_out(tmp_path, stats):
    result = left_out_turn(tmp_path, stats, 5, 0, max_requests=2)  # the explanation was not asked for
    assert len(result.cards) == 3
    assert result.notes[0].endswith(ag.SHOWN_WITHOUT_EXPLANATION)
    assert result.notes[-1] == "עוד 2 מתאימות לא הוצגו."  # the last of the answer


def test_the_line_is_in_the_run_log_text_and_the_header_is_not_changed(tmp_path, stats):
    left_out_turn(tmp_path, stats, 4, 1)
    record = records(tmp_path)[0]
    assert record["result"]["shown_text"].endswith("עוד אחת מתאימה ואחת פתוחה לא הוצגו.\n")
    assert record["result"]["shown_text"].startswith(
        "דירות שעומדות בכל הדרישות: 4. דירות שלא כתוב במודעה שלהן אם הן עומדות בכולן: 1. מוצגות לפי הדירוג: 3.\n"
    )
