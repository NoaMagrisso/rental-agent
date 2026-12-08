"""The text stage, part 2a: what the writer model is told, and the check of what it wrote.

Plain code, no model calls. For each listing the writer gets a closed list of true facts and one
line for each cost, from the text plan of step 1a (text_plan.py). The check reads a written
text against the same plan and returns its failures, each a Hebrew sentence that can be sent
back to the writer as feedback. Sending to the model, batches and retries come in part 2b.

What the check does not see: which cost a number belongs to, and claims made in words (a text
that says "included" for a paid cost passes if the keyword and the amount are there).
"""

import re
from fractions import Fraction
from typing import Optional

from text_plan import CostPlan, PlanParams, mentions

# Bump by hand whenever the instruction (INTRO, GENERAL_RULES, the fact or cost lines) changes.
WRITER_PROMPT_VERSION = 1

INTRO = "כתבו טקסט חופשי למודעה של דירה להשכרה, כפי שבעל הדירה היה כותב אותו."

# The length is our decision, no source. Written in words, so the rules hold no number.
GENERAL_RULES = (
    "כתבו סכומים בספרות בלבד.",
    "אל תכתבו את שכר הדירה.",
    "אל תכתבו שום מספר שלא מופיע למעלה.",
    "אל תוסיפו עובדה שלא מופיעה למעלה.",
    "כתבו בין שניים לשישה משפטים.",
)

COST_NAMES = {"vaad": "ועד הבית", "arnona": "ארנונה", "parking": "חניה", "broker_fee": "דמי תיווך"}

FEATURE_NAMES = {
    "elevator": "מעלית",
    "storage": "מחסן",
    "mamad": 'ממ"ד',
    "mamak": 'ממ"ק',
    "building_shelter": "מקלט בבניין",
    "air_conditioning": "מיזוג אוויר",
    "bars": "סורגים",
    "accessible": "נגישה",
    "sun_boiler": "דוד שמש",
    "kosher_kitchen": "מטבח כשר",
    "master_suite": "יחידת הורים",
}
CITY_NAMES = {"tel_aviv": "תל אביב", "ramat_gan": "רמת גן", "givatayim": "גבעתיים"}
FURNISHED_NAMES = {"unfurnished": "לא מרוהטת", "partly": "מרוהטת חלקית", "fully": "מרוהטת"}

SILENT_STATES = ("field_only", "not_mentioned")
TOLD_STATES = ("text_only", "both_match", "both_conflict")

# A number: digits, possibly with commas or points inside. A comma followed by exactly three
# digits separates thousands; any other comma or a point is a decimal mark.
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_THOUSANDS = re.compile(r",(?=\d{3}(?!\d))")


# --- what the writer gets ---


def writer_facts(record) -> dict[str, str]:
    """The closed list of true facts, in Hebrew. No rent, no entry date, no parking spots."""
    truth = record.truth
    d = truth.details
    facts = {
        "עיר": CITY_NAMES[truth.location.city],
        "שכונה": truth.location.neighborhood,
        "רחוב": truth.location.street,
        "חדרים": f"{d.rooms:g}",
        "קומה": "קרקע" if d.floor == 0 else str(d.floor),
        "קומות בבניין": str(d.total_floors),
        "שטח": f'{d.area_sqm} מ"ר',
    }
    features = [FEATURE_NAMES[name] for name, value in truth.features if value == "yes"]
    if features:
        facts["מאפיינים"] = ", ".join(features)
    facts["ריהוט"] = FURNISHED_NAMES[truth.terms.furnished]
    return facts


def cost_line(cost: str, plan: CostPlan, params: PlanParams) -> str:
    """The instruction line for one cost, by its state."""
    name = COST_NAMES[cost]
    if plan.state in SILENT_STATES:
        words = ", ".join(f'"{keyword}"' for keyword in plan.forbidden_keywords)
        return f"{name}: אל תזכירו בכלל, ואל תשתמשו במילים: {words}."
    if plan.state in TOLD_STATES:
        keywords = ", ".join(f'"{keyword}"' for keyword in params.keywords[cost])
        return f"{name}: {_told_value(plan)}. כתבו את זה בטקסט, וקראו לזה באחת המילים: {keywords}."
    return f'{name}: כללו בטקסט את הניסוח "{plan.wording}" מילה במילה, בלי סכום.'


def _told_value(plan: CostPlan) -> str:
    if plan.text_amount is not None:
        if plan.text_period_months != 1:
            raise ValueError("an amount for more than one month comes in a later sub-step")
        return f'{plan.text_amount} ש"ח לחודש'
    if plan.text_months_of_rent is not None:
        if plan.text_months_of_rent != 1:
            raise ValueError(f"months_of_rent {plan.text_months_of_rent} is not produced by the generator")
        return "חודש שכירות אחד"
    if plan.text_status == "included":
        return "כלול במחיר השכירות"
    raise ValueError(f"nothing to tell for status {plan.text_status!r} in state {plan.state!r}")


def writer_instruction(record, params: PlanParams) -> str:
    """The full instruction for one listing. The same record gives the same text."""
    facts = "\n".join(f"- {key}: {value}" for key, value in writer_facts(record).items())
    costs = "\n".join(f"- {cost_line(cost, plan, params)}" for cost, plan in record.text_plan.costs)
    rules = "\n".join(f"- {rule}" for rule in GENERAL_RULES)
    return f"{INTRO}\n\nהעובדות:\n{facts}\n\nהעלויות:\n{costs}\n\nכללים:\n{rules}"


# --- the check ---


def numbers_in(text: str) -> list[tuple[str, Optional[Fraction]]]:
    """Every number in the text, as written and as a value. A value that cannot be read (a date
    such as 1.3.2027) is None, so it is never an allowed number."""
    found = []
    for match in _NUMBER.finditer(text):
        raw = match.group()
        plain = _THOUSANDS.sub("", raw).replace(",", ".")
        found.append((raw, None if plain.count(".") > 1 else Fraction(plain)))
    return found


def allowed_numbers(record) -> set[Fraction]:
    """The numbers a text may hold: the facts given to the writer and the amounts told for the costs."""
    d = record.truth.details
    allowed = {Fraction(d.rooms), Fraction(d.floor), Fraction(d.total_floors), Fraction(d.area_sqm)}
    for _, plan in record.text_plan.costs:
        if plan.text_amount is not None:
            allowed.add(Fraction(plan.text_amount))
    return allowed


def conflict_collisions(record) -> list[str]:
    """Costs in conflict whose field amount is also an allowed number, so its absence cannot be checked."""
    allowed = allowed_numbers(record)
    return [
        cost
        for cost, plan in record.text_plan.costs
        if plan.state == "both_conflict" and Fraction(plan.expected.conflict_amounts[0]) in allowed
    ]


def check_text(text: str, record, params: PlanParams) -> list[str]:
    """The failures of a written text against the plan; an empty list means it passed."""
    found = numbers_in(text)
    values = {value for _, value in found}
    allowed = allowed_numbers(record)
    failures: list[str] = []
    reported: set[Fraction] = set()

    for cost, plan in record.text_plan.costs:
        name = COST_NAMES[cost]
        if plan.state in SILENT_STATES:
            used = [keyword for keyword in plan.forbidden_keywords if mentions(text, keyword)]
            if used:
                words = ", ".join(f'"{keyword}"' for keyword in used)
                failures.append(f"{name} לא צריך להיות מוזכר בטקסט, ונמצא: {words}.")
        elif plan.state in TOLD_STATES:
            if not any(mentions(text, keyword) for keyword in params.keywords[cost]):
                words = ", ".join(f'"{keyword}"' for keyword in params.keywords[cost])
                failures.append(f"חסר אזכור של {name} באחת המילים: {words}.")
            if plan.text_amount is not None and Fraction(plan.text_amount) not in values:
                failures.append(f"חסר הסכום {plan.text_amount} של {name}.")
            if plan.state == "both_conflict":
                field_amount = Fraction(plan.expected.conflict_amounts[0])
                if field_amount in values and field_amount not in allowed:
                    failures.append(
                        f"הסכום {plan.expected.conflict_amounts[0]} של {name} לא צריך להופיע; "
                        f"הסכום שצריך לכתוב הוא {plan.text_amount}."
                    )
                    reported.add(field_amount)
        elif not mentions(text, plan.wording):
            failures.append(f'חסר הניסוח "{plan.wording}" של {name}, מילה במילה.')

    rent = Fraction(record.truth.field_costs.rent_monthly)
    seen: set[str] = set()
    for raw, value in found:
        if value in allowed or value in reported or raw in seen:
            continue
        seen.add(raw)
        if value == rent:
            failures.append(f"שכר הדירה ({raw}) לא צריך להופיע בטקסט.")
        else:
            failures.append(f"המספר {raw} לא מופיע ברשימת העובדות.")
    return failures


def feedback(text: str, failures: list[str]) -> str:
    """The retry message: the text that failed and what to fix. No fact of its own."""
    listed = "\n".join(f"- {failure}" for failure in failures)
    return (
        "הטקסט הקודם למודעה הזו לא עבר את הבדיקה.\n\n"
        f"הטקסט:\n{text}\n\n"
        f"מה צריך לתקן:\n{listed}\n\n"
        "תקנו רק את אלה, ושמרו על כל השאר."
    )
