"""A requirement the renter's answer removed, and the line that says so (Noa, 2026-12-12).

The first real run of the end-to-end set (build log, step 3.20) showed it: the renter answered a question about
a requirement with "nice to have", the model read the answer as being about the number of rooms and reported no
rooms at all, and the next card showed a 2-room listing for a 3-room request without a word. The code did what
its rules say. What was missing is that the renter is not told.

This file compares the understanding before the answer with the one after it, and names the requirements that
were set before and are not set now. It is plain code: no model, no prompt, and nothing here filters, ranks or
is saved. The line is a template per requirement, and no line holds a number.

What counts as removed, for four kinds of requirement:

- rooms: a minimum or a maximum was set, and neither is now. A limit that was dropped while the other one stays
  is a change and is not said (known limit).
- budget: the maximum monthly total was set, and is not now. What the budget covers is not a requirement.
- entry date: any part of the entry date was set (immediately, a month, a day, a year, a part of a month), and
  none is now.
- a required feature: it was in must_have, and is now in neither must_have nor nice_to_have. A feature that
  moved to nice_to_have is not removed: the renter still wants it, and it ranks.

The two answers are compared as the model reported them (understand.RequestCriteria), before the entry date is
turned into a day. A relaxation done by the agent never reaches here: it is made on a copy of the criteria for
one answer, and the understanding that is saved never holds it.
"""

from understand import RequestCriteria
from text_common import REQUIREMENT_NAMES

# The keys of what was removed. A feature is "must_have:<name>", as in the funnel of the search.
ROOMS = "rooms"
BUDGET = "max_total_monthly"
ENTRY = "entry_by"
FEATURE_PREFIX = "must_have:"

# Renter-facing Hebrew, impersonal, one template for each requirement. Written by Claude Code; Noa edits it.
LINES = {
    ROOMS: "בעקבות תשובתך הוסרה הדרישה למספר החדרים",
    BUDGET: "בעקבות תשובתך הוסרה הדרישה לתקציב",
    ENTRY: "בעקבות תשובתך הוסרה הדרישה לתאריך הכניסה",
}
FEATURE_LINE = "בעקבות תשובתך הוסרה הדרישה לתכונה: {name}"


def _rooms_set(criteria: RequestCriteria) -> bool:
    return criteria.rooms_min is not None or criteria.rooms_max is not None


def _entry_set(criteria: RequestCriteria) -> bool:
    return criteria.entry_immediate or any(
        part is not None for part in (criteria.entry_day, criteria.entry_month, criteria.entry_year, criteria.entry_month_part)
    )


def removed_requirements(before: RequestCriteria, after: RequestCriteria) -> list[str]:
    """The requirements the understanding `before` held and `after` does not, as keys, in a fixed order:
    rooms, budget, entry date, then the features in the order they were."""
    keys = []
    if _rooms_set(before) and not _rooms_set(after):
        keys.append(ROOMS)
    if before.max_total_monthly is not None and after.max_total_monthly is None:
        keys.append(BUDGET)
    if _entry_set(before) and not _entry_set(after):
        keys.append(ENTRY)
    kept = set(after.must_have) | set(after.nice_to_have)
    keys += [FEATURE_PREFIX + name for name in before.must_have if name not in kept]
    return keys


def line(key: str) -> str:
    """The sentence for a key. A key with no template is an error: nothing is worded by guess."""
    if key in LINES:
        return LINES[key]
    name = key[len(FEATURE_PREFIX):] if key.startswith(FEATURE_PREFIX) else None
    if name in REQUIREMENT_NAMES:
        return FEATURE_LINE.format(name=REQUIREMENT_NAMES[name])
    raise ValueError(f"no words for a removed requirement: {key}")


def lines(keys: list[str]) -> list[str]:
    return [line(key) for key in keys]
