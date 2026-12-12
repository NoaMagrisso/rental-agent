"""The questions the agent asks the renter (stage e2). Every question is built here, in code.

The model never words a question and never decides to ask one. It reports what the renter said
(understand.py), the search counts what each requirement cut (search.FunnelRow), and the functions
here decide from both whether a question is worth asking and what it says.

The questions are templates, and the list of what may be asked is closed (Noa, 2026-12-12): it is
known exactly when the agent asks and what it says, each rule has a test, and the text of a listing
cannot change the wording. Four kinds:

- budget_includes: the renter gave a budget and did not say what it covers, and at least one listing
  is ruled out by the budget alone (added_without_it > 0), so the answer can change the results.
  Asked once in a conversation. The only question that may come before the first cards.
- must_or_nice: nothing was found, and a required feature of the closed list (relax.RELAXABLE) that
  the renter named without calling it required alone rules out at least one listing. Asked once per
  feature, by the relaxation step, before the model is asked to decide. Never when listings were found.
- blocking_requirement: nothing was found, and no feature was relaxed. The question names the
  requirement that blocks the most (FR-8). Any requirement can be named here, also a budget, a place
  or a term of the rental: those are never relaxed by the agent, only by the renter's answer.
- narrow: more than relax.TOO_MANY listings meet every requirement. The question is shown next to
  the first listings and names the kinds of requirement the renter has not given yet.

Every question holds a count of the funnel, filled in here: added_without_it (listings that only
this requirement rules out) or removed_alone (listings of the whole pool that it rules out). A
narrowing question of a request with no requirement has no funnel row; it gives the size of the pool.

How many questions may be asked in a row is the agent's rule (agent.MAX_QUESTIONS_IN_A_ROW), not
decided here. When a question may not be asked, the agent says the numbers of the blocking question
as a statement (blocking_numbers).

"The answer changes the results" is read from one number, added_without_it. It does not see an
answer that would remove listings (a budget that turns out to cover the arnona too).

The Hebrew is impersonal. Written by Claude Code; Noa edits it after the next real run.
Plain code, no model, and no import of the agent.
"""

from dataclasses import dataclass
from typing import Optional

from relax import RELAXABLE
from schemas import Criteria
from search import FunnelRow
from text_common import REQUIREMENT_NAMES

# The kinds of question. The same words are in Answer.question_kind and in the run log.
BUDGET_INCLUDES = "budget_includes"
MUST_OR_NICE = "must_or_nice"
BLOCKING_REQUIREMENT = "blocking_requirement"
NARROW = "narrow"

BUDGET_TEXT = (
    'התקציב של {budget:,} ש"ח כולל ועד בית, ארנונה, את שניהם, או שכר דירה בלבד? '
    "התשובה משנה את התוצאות. דירות שרק התקציב פוסל: {count}."
)
MUST_OR_NICE_TEXT = "{feature}: חובה או עדיף? דירות שרק הדרישה הזאת פוסלת: {count}."
# What the funnel counted for the most blocking requirement. Said inside the blocking question, and on its
# own when the agent may not ask another question (agent.MAX_QUESTIONS_IN_A_ROW).
BLOCKING_NUMBERS = "הדרישה שחוסמת הכי הרבה: {name}. דירות שרק היא פוסלת: {count}."
# Dropping any one requirement adds nothing: at least two of them have to change.
BLOCKING_TOGETHER_NUMBERS = (
    "ויתור על דרישה אחת בלבד לא מוסיף דירות. הדרישה שפוסלת לבדה הכי הרבה דירות: {name} ({count} מתוך {pool})."
)
BLOCKING_TEXT = "לא נמצאו דירות שעומדות בכל הדרישות. " + BLOCKING_NUMBERS + " אפשר לשנות אותה, או דרישה אחרת?"
BLOCKING_TOGETHER_TEXT = (
    "לא נמצאו דירות שעומדות בכל הדרישות, ו" + BLOCKING_TOGETHER_NUMBERS + " איזו דרישה אפשר לשנות?"
)
NARROW_TEXT = (
    "נמצאו {sure} דירות שעומדות בכל הדרישות, ומוצגות {shown} הראשונות. {cut} כדי לצמצם אפשר {how}. מה חשוב לך?"
)
# What the requirements given so far cut, from the funnel: the one that rules out the most of the pool.
NARROW_CUT = "הדרישה שפוסלת לבדה הכי הרבה דירות עכשיו: {name} ({count} מתוך {pool} במאגר)."
NARROW_NO_REQUIREMENT = "עדיין לא ניתנה אף דרישה, ולכן אף דירה מתוך {pool} במאגר לא נפסלה."
NARROW_ADD = "להוסיף: {kinds}"
NARROW_TIGHTEN = "להדק אחת מהדרישות"

# The hard requirements of search.requirements, by name, as the renter is told of them.
REQUIREMENT_WORDS = {
    "city": "העיר",
    "neighborhood": "השכונה",
    "rooms_min": "מספר החדרים המינימלי",
    "rooms_max": "מספר החדרים המקסימלי",
    "max_total_monthly": "התקציב",
    "min_area_sqm": "השטח המינימלי",
    "entry_by": "תאריך הכניסה",
}


@dataclass
class Question:
    """One question to the renter."""

    kind: str
    key: str  # what the conversation remembers as asked, so a question is not asked twice
    text: str


def requirement_name(name: str) -> str:
    """A hard requirement (a name from search.requirements) in words for the renter. No words is an error."""
    if name in REQUIREMENT_WORDS:
        return REQUIREMENT_WORDS[name]
    kind, _, feature = name.partition(":")
    if kind == "must_have" and feature in REQUIREMENT_NAMES:
        return REQUIREMENT_NAMES[feature]
    raise ValueError(f"no words for a requirement: {name}")


def _row(funnel: list[FunnelRow], requirement: str) -> Optional[FunnelRow]:
    return next((row for row in funnel if row.requirement == requirement), None)


def budget_question(criteria: Criteria, funnel: list[FunnelRow], asked: list[str]) -> Optional[Question]:
    """Ask what the budget covers: only when the renter did not say, was not asked, and the answer can add listings."""
    if criteria.max_total_monthly is None or criteria.budget_includes is not None or BUDGET_INCLUDES in asked:
        return None
    row = _row(funnel, "max_total_monthly")
    if row is None or row.added_without_it == 0:
        return None
    text = BUDGET_TEXT.format(budget=criteria.max_total_monthly, count=row.added_without_it)
    return Question(BUDGET_INCLUDES, BUDGET_INCLUDES, text)


def must_or_nice_question(
    criteria: Criteria, strength_not_said: list[str], funnel: list[FunnelRow], asked: list[str]
) -> Optional[Question]:
    """Ask "required or preferred?" about the first required feature that the renter named plainly, that can
    be given up, that was not asked about, and that alone rules out at least one listing.

    The caller asks it only when the search found nothing (agent.py, the relaxation step).
    """
    for feature in criteria.must_have:
        key = f"{MUST_OR_NICE}:{feature}"
        if feature not in RELAXABLE or feature not in strength_not_said or key in asked:
            continue
        row = _row(funnel, f"must_have:{feature}")
        if row is not None and row.added_without_it > 0:
            text = MUST_OR_NICE_TEXT.format(feature=REQUIREMENT_NAMES[feature], count=row.added_without_it)
            return Question(MUST_OR_NICE, key, text)
    return None


def _most_blocking(funnel: list[FunnelRow]) -> FunnelRow:
    """The requirement that alone rules out the most listings (added_without_it); a tie goes to the one that
    rules out more of the whole pool (removed_alone), then to the first."""
    return max(funnel, key=lambda row: (row.added_without_it, row.removed_alone))  # max keeps the first of equals


def blocking_question(funnel: list[FunnelRow], pool: int) -> Question:
    """Nothing was found: name the requirement that blocks the most, and ask whether to change it."""
    top = _most_blocking(funnel)
    name = requirement_name(top.requirement)
    if top.added_without_it > 0:
        text = BLOCKING_TEXT.format(name=name, count=top.added_without_it)
    else:
        text = BLOCKING_TOGETHER_TEXT.format(name=name, count=top.removed_alone, pool=pool)
    return Question(BLOCKING_REQUIREMENT, f"{BLOCKING_REQUIREMENT}:{top.requirement}", text)


def blocking_numbers(funnel: list[FunnelRow], pool: int) -> str:
    """Nothing was found, and no question may be asked: the numbers of the blocking question, as a statement."""
    top = _most_blocking(funnel)
    name = requirement_name(top.requirement)
    if top.added_without_it > 0:
        return BLOCKING_NUMBERS.format(name=name, count=top.added_without_it)
    return BLOCKING_TOGETHER_NUMBERS.format(name=name, count=top.removed_alone, pool=pool)


def narrowing_question(criteria: Criteria, sure: int, shown: int, funnel: list[FunnelRow], pool: int) -> Question:
    """Too many listings: say what the requirements given so far cut, and name the kinds the renter has not given.

    The count is the funnel's: the requirement that rules out the most of the pool (removed_alone);
    a tie goes to the first. The kinds are named in a fixed order.
    """
    if funnel:
        top = max(funnel, key=lambda row: row.removed_alone)  # max keeps the first of equals
        cut = NARROW_CUT.format(name=requirement_name(top.requirement), count=top.removed_alone, pool=pool)
    else:
        cut = NARROW_NO_REQUIREMENT.format(pool=pool)
    not_given = [
        ("שכונה", not criteria.neighborhoods),
        ("תקציב", criteria.max_total_monthly is None),
        ("מספר חדרים", criteria.rooms_min is None and criteria.rooms_max is None),
        ("תאריך כניסה", criteria.entry_by is None),
        ("מאפיין שחובה שיהיה", not criteria.must_have),
    ]
    kinds = [name for name, missing in not_given if missing]
    how = NARROW_ADD.format(kinds=", ".join(kinds)) if kinds else NARROW_TIGHTEN
    return Question(NARROW, NARROW, NARROW_TEXT.format(sure=sure, shown=shown, cut=cut, how=how))
