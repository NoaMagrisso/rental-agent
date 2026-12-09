"""The text stage: what the writer model is told, and the check of what it wrote.

Plain code, no model calls. For each listing the writer gets a closed list of true facts and one
line for each cost, from the text plan of step 1a (text_plan.py). The check reads a written
text against the same plan and returns its failures, each a Hebrew sentence that can be sent
back to the writer as feedback. Part 2b: batches of listings and rounds of retries, with the
model call passed in (generate), so this file never imports the model SDK.

What the check does not see: which cost a number belongs to, and claims made in words (a text
that says "included" for a paid cost passes if the keyword and the amount are there).
"""

import re
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from typing import Callable, Optional

from pydantic import BaseModel

from generator import AnswerRecord
from text_plan import CostPlan, PlanParams, mention_count, mentions

# Bump by hand whenever the instruction (INTRO, GENERAL_RULES, the fact, cost or style lines) changes.
# 1: the first trial (corpus/seed-2126-text-v1-trial). 2: the style (length, tone, facts given),
# "included" in the gender of the cost, "קומת קרקע" for a ground floor. 3: no checkable description
# (with examples), no fact repeated, general praise allowed in the enthusiastic tone. 4: planted
# features: a "תיאור" fact for the words in the text, a rule that forbids the others. 5: one room
# in words ("חדר אחד"), the floor in one line with the floors of the building (after run 2i).
# 6: after the review of corpus v1 (docs/data-generation-rules.md): no price claims, no owner voice
# for a broker office, the warm tone with one personal touch, a neighborhood named like its street once.
WRITER_PROMPT_VERSION = 6

INTRO = "כתבו טקסט חופשי למודעה של דירה להשכרה, כפי שבעל הדירה היה כותב אותו."

# Examples of a description that can be checked, forbidden unless given. None of them is in the test
# listings (CLAUDE.md: no example from the test listings in a prompt; checked by a unit test).
# מוארת, שקטה and משופצת are not examples: they are the planted features (data/text_plan.md,
# section 10), each required or forbidden per listing, the one exception the author approved.
FORBIDDEN_EXAMPLES = ("מושקעת", "מרווחת", "נעימה", "עם נוף", "קרובה לפארק")

# Rules from the review of corpus v1 (docs/data-generation-rules.md). Each is in the instruction
# and, where a fixed pattern can catch it, in check_text, so a failing text goes back with feedback.
# d1: a claim about the price ("מציאה", gen-0026). Whole words, after prefix letters.
PRICE_CLAIM_WORDS = ("מציאה", "זול", "זולה", "משתלם", "משתלמת")
# d2: a sentence that says nothing ("פרטים נוספים יינתנו לפי הצורך", gen-0188). "לפרטים נוספים" is allowed.
FILLER_PHRASES = ("פרטים נוספים יינתנו",)
# c1: the owner's voice in a listing of a broker office (gen-0081). Instruction only, not checked.
# Every tone, warm included, is written in the agency's voice there (Noa's decision, 2026-12-10).
VOICE_EXAMPLES = ("הדירה שלי", "אני משכיר")
AGENCY_VOICE_EXAMPLES = ("אנחנו מציעים", "נשמח להראות", "לתיאום צפייה")
BROKER_VOICE_RULE = (
    "המודעה מתפרסמת דרך משרד תיווך: כתבו בשם משרד התיווך, למשל "
    + ", ".join(f'"{example}"' for example in AGENCY_VOICE_EXAMPLES)
    + ", ולא בשם בעל הדירה, למשל "
    + " או ".join(f'"{example}"' for example in VOICE_EXAMPLES)
    + ". הקול לא מוסיף עובדות ולא טענות על המחיר."
)
# a1 and a2: grammar the writer copied from the facts (run 2i), each with its feedback.
GRAMMAR_PATTERNS = (
    (re.compile(r"(?<![\d.,])1 חדרים"), 'כתבו "חדר אחד" ולא "1 חדרים".'),
    (re.compile(r"\d+ בניינים"), 'מספר הקומות בבניין נכתב "קומות", לא "בניינים".'),
)

# The length is drawn per listing (data/text_plan.md, section 7), not a rule. Rules 4 and 5 are
# instructions only, not checked in code: a description in words is not read by check_text.
# Rule 6 is checked for the words it names.
GENERAL_RULES = (
    "כתבו סכומים בספרות בלבד.",
    "אל תכתבו את שכר הדירה.",
    "אל תכתבו שום מספר שלא מופיע למעלה.",
    "אל תוסיפו עובדה או תיאור שאפשר לבדוק ושלא מופיעים למעלה, למשל: " + ", ".join(FORBIDDEN_EXAMPLES) + ".",
    "אל תחזרו על אותה עובדה פעמיים.",
    "אל תכתבו טענות על המחיר, למשל: " + ", ".join(PRICE_CLAIM_WORDS) + ".",
)

# The labels of each fact in the instruction, in FACTS order. The floor comes with the number of floors.
FACT_LABELS = {
    "city": ["עיר"],
    "rooms": ["חדרים"],
    "neighborhood": ["שכונה"],
    "street": ["רחוב"],
    "floor": ["קומה"],
    "area": ["שטח"],
    "features": ["מאפיינים"],
    "furnished": ["ריהוט"],
}
# The label of the planted words that must be in the text (data/text_plan.md, section 10), after the facts.
PLANTED_LABEL = "תיאור"

COST_NAMES = {"vaad": "ועד הבית", "arnona": "ארנונה", "parking": "חניה", "broker_fee": "דמי תיווך"}
# "Included" in the gender and number of each cost name, so the writer is not handed "חניה כלול".
INCLUDED_WORDS = {"vaad": "כלול", "arnona": "כלולה", "parking": "כלולה", "broker_fee": "כלולים"}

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
    """The true facts given to the writer, in Hebrew: only those the style chose, in FACTS order.

    Never the rent, the entry date or the parking spots. Features that are yes, all together; when
    none is yes there is nothing to list.
    """
    truth = record.truth
    d = truth.details
    yes = [FEATURE_NAMES[name] for name, value in truth.features if value == "yes"]
    values = {
        "עיר": CITY_NAMES[truth.location.city],
        # One room in words: "1 חדרים" is wrong Hebrew, and the writer copied it (run 2i).
        "חדרים": "חדר אחד" if d.rooms == 1 else f"{d.rooms:g}",
        "שכונה": truth.location.neighborhood,
        "רחוב": truth.location.street,
        # One line with the floors of the building: two lines gave "מתוך 7 בניינים" (run 2i).
        "קומה": f"{'קומת קרקע' if d.floor == 0 else d.floor} מתוך {d.total_floors} קומות בבניין",
        "שטח": f'{d.area_sqm} מ"ר',
        "מאפיינים": ", ".join(yes),
        "ריהוט": FURNISHED_NAMES[truth.terms.furnished],
    }
    facts = {}
    for fact in record.text_plan.style.facts:
        for label in FACT_LABELS[fact]:
            if values[label]:
                facts[label] = values[label]
    # Rule d3: a neighborhood named like its street is one name, given once, as the street (gen-0188).
    if "שכונה" in facts and facts["שכונה"] == facts.get("רחוב"):
        del facts["שכונה"]
    planted = [feature.word for _, feature in record.text_plan.planted if feature.in_text]
    if planted:
        facts[PLANTED_LABEL] = ", ".join(planted)
    return facts


def planted_rule(record) -> Optional[str]:
    """The rule that forbids the planted words not in the text of this listing; None when there is none."""
    words = [feature.word for _, feature in record.text_plan.planted if not feature.in_text]
    if not words:
        return None
    return "אל תכתבו את המילים: " + ", ".join(f'"{word}"' for word in words) + "."


def voice_rule(record) -> Optional[str]:
    """Rule c1: a listing of a broker office is not written in the owner's voice; None for a private owner."""
    return BROKER_VOICE_RULE if record.truth.publication.advertiser_type == "broker_office" else None


def cost_line(cost: str, plan: CostPlan, params: PlanParams) -> str:
    """The instruction line for one cost, by its state."""
    name = COST_NAMES[cost]
    if plan.state in SILENT_STATES:
        words = ", ".join(f'"{keyword}"' for keyword in plan.forbidden_keywords)
        return f"{name}: אל תזכירו בכלל, ואל תשתמשו במילים: {words}."
    if plan.state in TOLD_STATES:
        keywords = ", ".join(f'"{keyword}"' for keyword in params.keywords[cost])
        return f"{name}: {_told_value(cost, plan)}. כתבו את זה בטקסט, וקראו לזה באחת המילים: {keywords}."
    return f'{name}: כללו בטקסט את הניסוח "{plan.wording}" מילה במילה, בלי סכום.'


def _told_value(cost: str, plan: CostPlan) -> str:
    if plan.text_amount is not None:
        if plan.text_period_months != 1:
            raise ValueError("an amount for more than one month comes in a later sub-step")
        return f'{plan.text_amount} ש"ח לחודש'
    if plan.text_months_of_rent is not None:
        if plan.text_months_of_rent != 1:
            raise ValueError(f"months_of_rent {plan.text_months_of_rent} is not produced by the generator")
        return "חודש שכירות אחד"
    if plan.text_status == "included":
        return f"{INCLUDED_WORDS[cost]} במחיר השכירות"
    raise ValueError(f"nothing to tell for status {plan.text_status!r} in state {plan.state!r}")


def writer_instruction(record, params: PlanParams) -> str:
    """The full instruction for one listing. The same record gives the same text."""
    facts = "\n".join(f"- {key}: {value}" for key, value in writer_facts(record).items())
    costs = "\n".join(f"- {cost_line(cost, plan, params)}" for cost, plan in record.text_plan.costs)
    style = record.text_plan.style
    styling = f"- אורך: {params.lengths[style.length][1]}\n- טון: {params.tones[style.tone][1]}"
    listing_rules = tuple(rule for rule in (planted_rule(record), voice_rule(record)) if rule)
    rules = "\n".join(f"- {rule}" for rule in GENERAL_RULES + listing_rules)
    return f"{INTRO}\n\nהעובדות:\n{facts}\n\nהעלויות:\n{costs}\n\nהסגנון:\n{styling}\n\nכללים:\n{rules}"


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
    """The numbers a text may hold: those of the facts given to the writer, and the amounts told for the costs."""
    allowed = {value for _, value in numbers_in(" ".join(writer_facts(record).values())) if value is not None}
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

    for _, feature in record.text_plan.planted:
        if feature.in_text and not mentions(text, feature.word):
            failures.append(f'חסרה המילה "{feature.word}".')
        elif not feature.in_text and mentions(text, feature.word):
            failures.append(f'המילה "{feature.word}" לא צריכה להופיע בטקסט.')

    failures += review_failures(text, record)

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


def review_failures(text: str, record) -> list[str]:
    """The fixed patterns of docs/data-generation-rules.md: grammar (a1, a2), a price claim (d1),
    a sentence that says nothing (d2), and a place name given to the writer and written twice (d3)."""
    failures = [message for pattern, message in GRAMMAR_PATTERNS if pattern.search(text)]
    claims = [word for word in PRICE_CLAIM_WORDS if mentions(text, word)]
    if claims:
        words = ", ".join(f'"{word}"' for word in claims)
        failures.append(f"אין לכתוב טענות על המחיר, ונמצא: {words}.")
    for phrase in FILLER_PHRASES:
        if mentions(text, phrase):
            failures.append(f'המשפט "{phrase}..." לא אומר שום עובדה. השמיטו אותו.')
    facts = writer_facts(record)
    for name in dict.fromkeys(facts[label] for label in ("שכונה", "רחוב") if label in facts):
        if mention_count(text, name) > 1:
            failures.append(f'השם "{name}" כתוב יותר מפעם אחת. כתבו אותו פעם אחת.')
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


# --- part 2b: sending listings in batches, with retries ---

BATCH_SIZE = 5
MAX_ATTEMPTS = 3
FAILURE_WARNING_SHARE = Fraction(1, 10)  # decided before the text stage: warn above 10% failed

BATCH_INTRO = (
    "לפניכם כמה מודעות. לכל מודעה כתבו טקסט אחד לפי ההנחיה שלה, "
    "והחזירו אותו עם מזהה המודעה (listing_id) כמו שהוא כתוב."
)
# The failure of an attempt in which the listing got no text: missing, empty, or its id given twice.
NO_TEXT = "לא התקבל טקסט למודעה הזו."


# The model's answer for one batch. Sent to the model as the response schema, so a change here
# is a change to the model's input. No docstrings: Pydantic would send them as descriptions.
class WrittenText(BaseModel):
    listing_id: str
    text: str


class WrittenBatch(BaseModel):
    texts: list[WrittenText]


class TextAnswer(AnswerRecord):
    """The answer record of a listing in a text corpus: the failures of each attempt, the last one empty."""

    text_attempts: list[list[str]]


@dataclass
class TextRun:
    texts: dict[str, str]  # listing id -> the text that passed
    attempts: dict[str, list[list[str]]]  # listing id -> the failures of each attempt
    failed: list[str]  # listing ids that failed every attempt, in listing order
    requests: int  # calls to generate


Generate = Callable[[str, type[BaseModel]], BaseModel]


def batch_prompt(items: list[tuple], params: PlanParams) -> str:
    """The prompt of one batch: (record, feedback or None) for each listing, in order."""
    parts = [BATCH_INTRO]
    for record, message in items:
        part = f"=== מודעה {record.listing_id} ===\n{writer_instruction(record, params)}"
        if message:
            part += f"\n\n{message}"
        parts.append(part)
    return "\n\n".join(parts)


def write_texts(
    records: list, params: PlanParams, generate: Generate,
    batch_size: int = BATCH_SIZE, max_attempts: int = MAX_ATTEMPTS,
) -> TextRun:
    """Write and check a text for each listing, in rounds.

    Round one sends every listing, in batches. Each next round collects the listings that failed
    in the round before, still in listing order, into new batches, each with its own feedback.
    An error from generate (such as an exhausted daily quota) is not caught: the whole run stops.
    """
    attempts: dict[str, list[list[str]]] = {record.listing_id: [] for record in records}
    texts: dict[str, str] = {}
    requests = 0
    pending: list[tuple] = [(record, None) for record in records]
    while pending:
        next_round = []
        for start in range(0, len(pending), batch_size):
            batch = pending[start:start + batch_size]
            answer = generate(batch_prompt(batch, params), WrittenBatch)
            requests += 1
            given = Counter(item.listing_id for item in answer.texts)
            by_id = {item.listing_id: item.text for item in answer.texts if given[item.listing_id] == 1}
            for record, _ in batch:
                listing_id = record.listing_id
                text = by_id.get(listing_id)
                if text is None or not text.strip():
                    text, failures = None, [NO_TEXT]
                else:
                    failures = check_text(text, record, params)
                attempts[listing_id].append(failures)
                if not failures:
                    texts[listing_id] = text
                elif len(attempts[listing_id]) < max_attempts:
                    # With no text there is nothing to correct: the listing is sent again as it was.
                    next_round.append((record, None if text is None else feedback(text, failures)))
        pending = next_round
    failed = [record.listing_id for record in records if record.listing_id not in texts]
    return TextRun(texts=texts, attempts=attempts, failed=failed, requests=requests)


def failure_warning(failed: int, total: int) -> Optional[str]:
    """A warning when more than 10% of the listings failed, else None."""
    if total and Fraction(failed, total) > FAILURE_WARNING_SHARE:
        return f"warning: {failed} of {total} listings failed every attempt (more than 10%)"
    return None
