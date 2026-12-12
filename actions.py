"""What the renter can ask the agent to do: today one action, a visit to a listing as a local calendar file.

Everything here is plain code, and nothing here calls a tool. The agent (agent.py) does the calling.

- The command is closed and read in code (Noa, 2026-12-12): "ביקור 2 2026-12-20 18:00", with an optional
  length in minutes. No model reads it and no prompt knows about it. A message whose first word is the
  command word is a command: it is carried out or refused, and is never sent to the model.
- The listing is one of the cards of the last answer that showed cards, by its number in that answer. The
  renter never types a listing id.
- The approval question is a template filled in code. It says exactly what will be written and where, and
  shows the text of the file. Only the approving word approves; any other reply cancels.
- Every sentence the renter reads about an action is here, as a template: a refusal, a failure, the result.

Renter-facing Hebrew, impersonal. Written by Claude Code; Noa edits it.
"""

import re
from dataclasses import dataclass
from typing import Optional

from pydantic import ValidationError

import tool_client as tc
import visit_event as ve
from schemas import IngestedListing
from text_common import CITY_NAMES

VISIT_WORD = "ביקור"
APPROVE_WORD = "כן"
DECLINE_WORD = "לא"
DEFAULT_DURATION_MINUTES = 30  # when the command gives no length. Our decision, no source.
APPROVE_VISIT = "approve_visit"  # the kind of the approval question (Answer.question_kind)

# The whole command: the word, the number of a card, a date, a start, and optionally a length in minutes.
_FORM = re.compile(r"ביקור (\d{1,2}) (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2})(?: (\d{1,3}))?")

# Why a command is refused before any tool is called.
BAD_FORM = "bad_form"
NO_CARDS = "no_cards"  # no listing was shown in this conversation yet
NO_SUCH_CARD = "no_such_card"
BAD_REQUEST = "bad_request"  # a date that does not exist, a start off the grid, a length that is not offered
COMMAND_REFUSALS = (BAD_FORM, NO_CARDS, NO_SUCH_CARD, BAD_REQUEST)

USAGE = (
    "כדי לקבוע ביקור יש לכתוב: ביקור, מספר הדירה ברשימה, תאריך ושעה. למשל: ביקור 2 2026-12-20 18:00. "
    "אפשר להוסיף בסוף את המשך בדקות: 30, 45 או 60."
)
NOTHING_WRITTEN = "שום קובץ לא נכתב."
REFUSAL_TEXT = {
    BAD_FORM: USAGE,
    NO_CARDS: "עוד לא הוצגו דירות בשיחה הזאת, ולכן אין דירה לקבוע בה ביקור.",
    NO_SUCH_CARD: "מספר הדירות ברשימה האחרונה שהוצגה: {shown}. אין בה דירה עם המספר שנכתב.",
    BAD_REQUEST: (
        "התאריך צריך להיות תאריך שקיים, בצורה 2026-12-20. השעה בין 08:00 ל-21:00, ברבעי שעה, "
        "והמשך 30, 45 או 60 דקות."
    ),
    # The refusals of the tool (visit_event.REFUSALS).
    ve.DATE_IN_PAST: "התאריך הזה כבר עבר.",
    ve.DATE_TOO_FAR: f"אפשר לקבוע ביקור עד {ve.MAX_DAYS_AHEAD} יום קדימה.",
    ve.FILE_EXISTS: "כבר קיים קובץ ביקור לדירה הזאת באותו יום ובאותה שעה: {file}. הוא לא שונה.",
    ve.LISTING_NOT_ACTIVE: "המודעה הזאת כבר לא פעילה.",
    ve.LISTING_NOT_FOUND: "אי אפשר לקבוע ביקור בדירה הזאת.",
    ve.LOCATION_NOT_KNOWN: "אי אפשר לקבוע ביקור בדירה הזאת.",
    ve.NOT_AS_PREVIEWED: "הקובץ שהיה נכתב עכשיו שונה ממה שאושר. אפשר לבקש את הביקור שוב.",
}
TOOLS_UNAVAILABLE = "כלי הביקורים לא זמין כרגע. החיפוש ממשיך לעבוד כרגיל."
# A write that did not end in a clear answer: unknown stays unknown, and the renter is told where to look.
WRITE_UNKNOWN = "הכתיבה לא הסתיימה כמו שצריך, ולא ידוע אם הקובץ נכתב. אפשר לבדוק אם הוא קיים: {file}."
DONE = "הביקור נרשם בקובץ: {file}. אפשר לפתוח אותו ביומן. הקובץ לא נשלח לאף אחד."
CANCELLED = "הביקור לא אושר. " + NOTHING_WRITTEN
# The reply to the approval question was another message: the visit is cancelled, and the message is then
# read as any message. This comes first in the answer to it.
NOT_APPROVED_BEFORE = "הביקור שהוצע קודם לא אושר, ושום קובץ לא נכתב."
APPROVAL = (
    "לקבוע את הביקור הזה? זה מה שייכתב, ושום דבר אחר לא יקרה:\n"
    "- קובץ יומן במחשב הזה: {file}\n"
    "- דירה {card} ברשימה: {address}\n"
    "- יום {weekday}, {day}, מ-{start} עד {end} ({minutes} דקות), לפי השעון המקומי\n"
    "- אין בקובץ מוזמנים, והוא לא נשלח לאף אחד.\n"
    "תוכן הקובץ, כמו שייכתב:\n"
    "{ics}\n"
    'כדי לאשר יש לענות "כן". כל תשובה אחרת מבטלת, ושום קובץ לא נכתב.'
)
WEEKDAYS = ("שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון")  # date.weekday(): Monday is 0


@dataclass
class VisitCommand:
    """A visit command that was read: which card, and the closed request it makes."""

    card: int  # the number of the card in the last answer, from 1
    request: ve.VisitRequest


def is_command(message: str) -> bool:
    """Is the message a command, by its first word alone. A command is never sent to the model."""
    words = message.split()
    return bool(words) and words[0] == VISIT_WORD


def read_visit(message: str, shown: list[str]) -> tuple[Optional[VisitCommand], Optional[str]]:
    """The command of a message, or why it is refused: one of COMMAND_REFUSALS, or the tool's own
    "listing not found" for a card whose listing id the closed request does not accept.

    shown: the listing ids of the cards of the last answer that showed cards, in their order.
    """
    match = _FORM.fullmatch(" ".join(message.split()))
    if match is None:
        return None, BAD_FORM
    if not shown:
        return None, NO_CARDS
    card = int(match.group(1))
    if not 1 <= card <= len(shown):
        return None, NO_SUCH_CARD
    try:
        request = ve.VisitRequest(
            listing_id=shown[card - 1],
            day=match.group(2),
            start=match.group(3),
            duration_minutes=int(match.group(4) or DEFAULT_DURATION_MINUTES),
        )
    except ValidationError as error:
        # An id that cannot be part of a file name is not the renter's mistake, and is not reported as one.
        bad_id = any(problem["loc"] == ("listing_id",) for problem in error.errors())
        return None, ve.LISTING_NOT_FOUND if bad_id else BAD_REQUEST
    return VisitCommand(card, request), None


def approves(reply: str) -> bool:
    """Only the approving word, alone, approves (Noa, 2026-12-12)."""
    return reply.strip() == APPROVE_WORD


def declines(reply: str) -> bool:
    """The declining word, alone: the action is cancelled and the turn ends. Any other reply that does not
    approve cancels too, and is then read as an ordinary message."""
    return reply.strip() == DECLINE_WORD


def file_label(directory_name: str, file_name: str) -> str:
    """The file as the renter is told of it: the directory by its name, never a full path."""
    return f"{directory_name}/{file_name}"


def address(listing: IngestedListing) -> str:
    place = listing.location
    return ", ".join([place.street, place.neighborhood, CITY_NAMES[place.city]])


def approval_text(command: VisitCommand, listing: IngestedListing, preview: ve.VisitPreview, directory_name: str) -> str:
    """The approval question: what will be written and where, and the text of the file, line by line."""
    request = command.request
    _, end = ve.start_and_end(request)
    return APPROVAL.format(
        file=file_label(directory_name, preview.file_name),
        card=command.card,
        address=address(listing),
        weekday=WEEKDAYS[request.day.weekday()],
        day=f"{request.day.day}.{request.day.month}.{request.day.year}",
        start=request.start,
        end=f"{end[9:11]}:{end[11:13]}",
        minutes=request.duration_minutes,
        ics="\n".join(line for line in preview.ics.split("\r\n") if line),
    )


def refusal_text(reason: str, **values) -> str:
    """A refused command in words, and that nothing was written. `reason` is of COMMAND_REFUSALS or of the tool."""
    return f"{REFUSAL_TEXT[reason].format(**values)} {NOTHING_WRITTEN}"


def failure_text(called: tc.Called, file: str) -> str:
    """A tool call that failed, in words.

    After a write request that went out, nobody knows whether the file was written, and that is what is
    said. A call that was never sent, and any call of a tool that only reads, wrote nothing.
    """
    if called.tool in tc.WRITE_TOOLS and called.sent:
        return WRITE_UNKNOWN.format(file=file)
    return f"{TOOLS_UNAVAILABLE} {NOTHING_WRITTEN}"
