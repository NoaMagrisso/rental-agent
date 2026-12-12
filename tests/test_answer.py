"""Unit tests for the agent's answer as data (answer.Answer, answer.Card) and its rendering as plain text.

Made-up cards. No listings, no model, no network.
"""

import json
from dataclasses import asdict

import answer as aw

LINES = ["תל אביב, פלורנטין, ויטל", 'שכר דירה: 8,000 ש"ח לחודש']


def card(listing_id: str = "a", **given) -> aw.Card:
    return aw.Card(listing_id=listing_id, lines=given.pop("lines", LINES), **given)


def test_an_answer_is_plain_data_that_json_can_write_and_read_back():
    answer = aw.Answer(
        outcome="answered",
        summary="דירות שעומדות בכל הדרישות: 1.",
        cards=[card(meets=["3 חדרים, כפי שהתבקש"], open=["מעלית (לא כתוב במודעה)"],
                    relaxed=["מחסן (אין)"], attention=["חיות מחמד אסורות בדירה"], from_text="לפי המודעה, מוארת.")],
        notes=["הערה."],
        understood={"criteria": {"rooms_min": 3.0}, "about_renter": ["עובדת מהבית"]},
        pool=183,
        funnel=[{"requirement": "rooms_min", "remaining": 84, "remaining_unknown": 0, "added_without_it": 18, "removed_alone": 99}],
        question="מעלית: חובה או עדיף?",
        question_kind="must_or_nice",
        relaxed=["storage"],
    )
    assert json.loads(json.dumps(asdict(answer), ensure_ascii=False)) == asdict(answer)
    assert asdict(answer)["cards"][0] == {
        "listing_id": "a",
        "lines": LINES,
        "meets": ["3 חדרים, כפי שהתבקש"],
        "open": ["מעלית (לא כתוב במודעה)"],
        "relaxed": ["מחסן (אין)"],
        "attention": ["חיות מחמד אסורות בדירה"],
        "from_text": "לפי המודעה, מוארת.",
    }


def test_an_answer_with_nothing_given_is_empty_and_asks_nothing():
    answer = aw.Answer(outcome="no_results")
    assert (answer.summary, answer.cards, answer.notes, answer.understood, answer.pool, answer.funnel) == (
        None, [], [], None, None, [],
    )
    assert (answer.question, answer.question_kind, answer.relaxed) == (None, None, [])


def test_the_text_numbers_the_cards_and_puts_the_reasons_the_open_requirements_and_the_sentence_under_each():
    answer = aw.Answer(
        outcome="answered",
        summary="כותרת.",
        cards=[
            card("a", meets=["3 חדרים, כפי שהתבקש", "מעלית: כן"], open=["תאריך הכניסה (לא כתוב במודעה)"],
                 from_text="לפי המודעה, מוארת."),
            card("b", lines=["גבעתיים, בורוכוב, כצנלסון"], meets=["נמצאת בגבעתיים, כפי שהתבקש"]),
        ],
        notes=["הערה אחרונה."],
    )
    assert aw.as_text(answer) == (
        "כותרת.\n"
        "\n"
        "1. תל אביב, פלורנטין, ויטל\n"
        '   שכר דירה: 8,000 ש"ח לחודש\n'
        "   למה היא ברשימה:\n"
        "   - 3 חדרים, כפי שהתבקש\n"
        "   - מעלית: כן\n"
        "   מה נשאר פתוח:\n"
        "   - תאריך הכניסה (לא כתוב במודעה)\n"
        "   מהטקסט של המודעה: לפי המודעה, מוארת.\n"
        "\n"
        "2. גבעתיים, בורוכוב, כצנלסון\n"
        "   למה היא ברשימה:\n"
        "   - נמצאת בגבעתיים, כפי שהתבקש\n"
        "\n"
        "הערה אחרונה.\n"
    )


def test_a_part_of_a_card_with_nothing_in_it_has_no_label():
    text = aw.as_text(aw.Answer(outcome="answered", cards=[card()]))
    assert text == '1. תל אביב, פלורנטין, ויטל\n   שכר דירה: 8,000 ש"ח לחודש\n'
    for label in (aw.WHY_LABEL, aw.OPEN_LABEL, aw.RELAXED_LABEL, aw.ATTENTION_LABEL, aw.FROM_TEXT_LABEL):
        assert label not in text


def test_a_note_for_this_renter_is_a_line_of_its_own_after_what_is_left_open_and_before_the_sentence():
    # Noa, 2026-12-11: a note built in code, for example that pets are not allowed, for a renter who told of a dog.
    noted = card(meets=["מעלית: כן"], open=["תאריך הכניסה (לא כתוב במודעה)"],
                 attention=["חיות מחמד אסורות בדירה"], from_text="לפי המודעה, מוארת.")
    assert aw.as_text(aw.Answer(outcome="answered", cards=[noted])) == (
        "1. תל אביב, פלורנטין, ויטל\n"
        '   שכר דירה: 8,000 ש"ח לחודש\n'
        "   למה היא ברשימה:\n"
        "   - מעלית: כן\n"
        "   מה נשאר פתוח:\n"
        "   - תאריך הכניסה (לא כתוב במודעה)\n"
        "   לתשומת לב: חיות מחמד אסורות בדירה\n"
        "   מהטקסט של המודעה: לפי המודעה, מוארת.\n"
    )


def test_a_card_has_no_note_unless_it_is_given_one():
    assert card().attention == []


def test_a_requirement_that_was_relaxed_is_marked_on_the_card_after_what_is_left_open_and_before_the_note():
    # Stage e2 (Noa, 2026-12-12): a listing shown only because a feature was relaxed says so on its card.
    relaxed = card(meets=["3 חדרים, כפי שהתבקש"], open=["תאריך הכניסה (לא כתוב במודעה)"],
                   relaxed=["מעלית (אין)", "מחסן (לא כתוב במודעה)"], attention=["חיות מחמד אסורות בדירה"])
    assert aw.as_text(aw.Answer(outcome="answered", cards=[relaxed])) == (
        "1. תל אביב, פלורנטין, ויטל\n"
        '   שכר דירה: 8,000 ש"ח לחודש\n'
        "   למה היא ברשימה:\n"
        "   - 3 חדרים, כפי שהתבקש\n"
        "   מה נשאר פתוח:\n"
        "   - תאריך הכניסה (לא כתוב במודעה)\n"
        "   דרישה שהוגמשה:\n"
        "   - מעלית (אין)\n"
        "   - מחסן (לא כתוב במודעה)\n"
        "   לתשומת לב: חיות מחמד אסורות בדירה\n"
    )


def test_a_card_marks_no_relaxed_requirement_unless_it_is_given_one():
    assert card().relaxed == []


def test_a_turn_that_only_asks_is_the_question_alone():
    answer = aw.Answer(outcome="asked", question="מעלית: חובה או עדיף?", question_kind="must_or_nice")
    assert aw.as_text(answer) == "מעלית: חובה או עדיף?\n"


def test_an_answer_with_no_card_is_its_notes():
    assert aw.as_text(aw.Answer(outcome="no_results", notes=["לא נמצאו דירות."])) == "לא נמצאו דירות.\n"
    assert aw.as_text(aw.Answer(outcome="no_results", notes=["אחת.", "שתיים."])) == "אחת.\n\nשתיים.\n"


def test_a_question_to_the_renter_is_the_last_thing_in_the_text():
    answer = aw.Answer(outcome="answered", cards=[card()], notes=["הערה."], question="באיזו עיר?")
    assert aw.as_text(answer).endswith("הערה.\n\nבאיזו עיר?\n")


def test_what_was_understood_and_the_funnel_are_data_and_are_not_in_the_text():
    # Decision 9 of step 3.2: the renter is not shown them in e1. A UI can read them from the answer.
    quiet = aw.Answer(outcome="answered", cards=[card()])
    loud = aw.Answer(
        outcome="answered", cards=[card()], understood={"criteria": {"cities": ["tel_aviv"]}, "about_renter": []},
        pool=183, funnel=[{"requirement": "city", "remaining": 82, "remaining_unknown": 0, "added_without_it": 5}],
    )
    assert aw.as_text(loud) == aw.as_text(quiet)


def test_the_answer_knows_nothing_about_listings_the_search_or_a_model():
    import subprocess
    import sys
    from pathlib import Path

    heavy = "{'explain', 'search', 'agent', 'schemas', 'costs', 'understand', 'llm_client', 'pydantic'}"
    check = f"import sys, answer; print(sorted({heavy} & set(sys.modules)))"
    out = subprocess.run(
        [sys.executable, "-c", check], cwd=Path(__file__).parent.parent, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"


def test_the_lines_of_what_the_answer_removed_come_first_one_on_each_line_then_a_blank_line():
    lines = ["בעקבות תשובתך הוסרה הדרישה למספר החדרים", "בעקבות תשובתך הוסרה הדרישה לתקציב"]
    answer = aw.Answer("answered", summary="דירות: 1.", cards=[card()], notes=["הערה."], removed=lines)
    text = aw.as_text(answer)
    assert text.startswith(lines[0] + "\n" + lines[1] + "\n\nדירות: 1.\n\n1. ")
    assert text.endswith("הערה.\n")


def test_an_answer_that_removed_nothing_is_shown_as_before():
    answer = aw.Answer("answered", summary="דירות: 1.", cards=[card()])
    assert aw.as_text(answer).startswith("דירות: 1.\n\n1. ") and answer.removed == []


def test_the_lines_come_before_a_question_that_is_the_whole_answer():
    answer = aw.Answer("asked", question="איזו דרישה?", removed=["בעקבות תשובתך הוסרה הדרישה לתקציב"])
    assert aw.as_text(answer) == "בעקבות תשובתך הוסרה הדרישה לתקציב\n\nאיזו דרישה?\n"
