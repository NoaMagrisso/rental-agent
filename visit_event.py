"""A visit to an apartment as a local calendar file (.ics): the request, the refusals, the text of the file,
the write, and the check of a result on the agent's side.

Plain code: no model, no network, and nothing of MCP. The server (mcp_server.py) wraps preview() and write()
as two tools, and the client (tool_client.py) reads the same schemas, so both sides share one definition.

The request is closed (Noa, 2026-12-12): a listing id, a day, a start on a grid of 15 minutes between 08:00
and 21:00, and one of three lengths. It has no title, no note, no guest and no path, and an unknown field
is refused. So nothing that a listing wrote can reach the file through the request.

What goes into the file comes from three places only: the request, a fixed template, and the address fields
of the listing, which must be names of data/locations.json. The free text of the listing is never read here.
The file names no person: no ATTENDEE, no ORGANIZER, and nothing is sent anywhere.

The time is local time with no time zone ("floating" time in RFC 5545; Noa, 2026-12-12): a calendar shows
18:00 as 18:00 wherever it is opened. A time zone would need a VTIMEZONE block, or tzdata on Windows.

The write is tied to the preview: write() gets the sha256 of the text the renter was shown, builds the text
again, and writes only when the two are equal. A file that exists is never overwritten.

The numbers (the hours, the step, the lengths, the days ahead) are our decisions, no source.
"""

import hashlib
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal, Mapping, Optional

from pydantic import BaseModel, ConfigDict, Field

from locations import KnownLocations, check_location
from schemas import IngestedListing
from text_common import CITY_NAMES

# The start of a visit: from 08:00 to 21:00, both included, in steps of 15 minutes.
FIRST_START_HOUR = 8
LAST_START_HOUR = 21
START_STEP_MINUTES = 15
# The same grid as a pattern, so that the schema a client reads is itself closed. A test walks every
# minute of the day and checks the pattern against the three constants above.
START_PATTERN = r"^(?:(?:0[89]|1[0-9]|20):(?:00|15|30|45)|21:00)$"
DURATIONS = (30, 45, 60)  # minutes
MAX_DAYS_AHEAD = 90
# A listing id is part of the file name: lowercase letters, a dash and digits, and nothing a path is made of.
LISTING_ID_PATTERN = r"^[a-z]{1,10}-[0-9]{1,6}$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"

# Why a visit is refused. A closed list: a refusal is never free text.
LISTING_NOT_FOUND = "listing_not_found"
LISTING_NOT_ACTIVE = "listing_not_active"
LOCATION_NOT_KNOWN = "location_not_known"  # the address of the listing is not in data/locations.json
DATE_IN_PAST = "date_in_past"
DATE_TOO_FAR = "date_too_far"
FILE_EXISTS = "file_exists"
NOT_AS_PREVIEWED = "not_as_previewed"  # the text to write is not the text whose hash was approved
REFUSALS = (
    LISTING_NOT_FOUND, LISTING_NOT_ACTIVE, LOCATION_NOT_KNOWN, DATE_IN_PAST, DATE_TOO_FAR, FILE_EXISTS, NOT_AS_PREVIEWED,
)

# Every line of the file is one of these, with no parameter. The check on the agent's side refuses any other.
ALLOWED_PROPERTIES = ("BEGIN", "END", "VERSION", "PRODID", "UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY", "LOCATION")
ONCE_EACH = ("VERSION", "PRODID", "UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY", "LOCATION")
PRODID = "-//rental-agent//visit//HE"
# The names of the two tools the MCP server makes of this file (mcp_server.py). The client names them too.
PREVIEW_TOOL = "preview_visit_event"
CREATE_TOOL = "create_visit_event"
# The version of the tools: the server gives it as its own, and the run manifest of the agent holds it.
# Bump it by hand whenever a tool is added or removed, a schema above changes, or the text of the file does.
TOOLS_VERSION = 1
# Renter-facing Hebrew. Written by Claude Code; Noa edits it.
SUMMARY = "ביקור בדירה {listing_id}"
MAX_LINE_OCTETS = 75  # RFC 5545, 3.1: longer lines are folded


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VisitRequest(_Closed):
    """What a visit is made of. Nothing else can be asked for."""

    listing_id: str = Field(pattern=LISTING_ID_PATTERN)
    day: date
    start: str = Field(pattern=START_PATTERN)  # HH:MM, local time
    duration_minutes: Literal[30, 45, 60]


class PreviewArguments(_Closed):
    """The arguments of the tool preview_visit_event."""

    request: VisitRequest


class CreateArguments(_Closed):
    """The arguments of the tool create_visit_event: the request, and the hash of the previewed text."""

    request: VisitRequest
    approved_sha256: str = Field(pattern=SHA256_PATTERN)


class VisitPreview(_Closed):
    """What would be written. Nothing was."""

    file_name: str
    ics: str
    sha256: str  # of the text, as UTF-8


class VisitWritten(_Closed):
    """What was written."""

    file_name: str
    sha256: str


class VisitRefused(Exception):
    """A visit that is not made, with a reason of the closed list."""

    def __init__(self, reason: str):
        if reason not in REFUSALS:
            raise ValueError(f"unknown refusal: {reason!r}; expected one of {REFUSALS}")
        super().__init__(reason)
        self.reason = reason


def file_name(request: VisitRequest) -> str:
    """One file per listing and start. The length is not in the name: a second visit at the same start is refused."""
    return f"visit_{request.listing_id}_{request.day.isoformat()}_{request.start.replace(':', '')}.ics"


def start_and_end(request: VisitRequest) -> tuple[str, str]:
    """The start and the end as the file writes them: local time, no time zone."""
    hour, minute = (int(part) for part in request.start.split(":"))
    start = datetime(request.day.year, request.day.month, request.day.day, hour, minute)
    end = start + timedelta(minutes=request.duration_minutes)
    return f"{start:%Y%m%dT%H%M%S}", f"{end:%Y%m%dT%H%M%S}"


def escape(text: str) -> str:
    """A text value as RFC 5545 writes it (3.3.11)."""
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line: str) -> str:
    """Fold a line longer than 75 octets: each further line starts with one space. Never inside a letter."""
    parts, current, size = [], "", 0
    for char in line:
        octets = len(char.encode("utf-8"))
        if size + octets > MAX_LINE_OCTETS:
            parts.append(current)
            current, size = " ", 1
        current += char
        size += octets
    return "\r\n".join(parts + [current])


def unfold(text: str) -> str:
    """The reverse of fold: a line that starts with a space is the rest of the line above it."""
    return text.replace("\r\n ", "")


def ics_text(request: VisitRequest, listing: IngestedListing, today: date) -> str:
    """The whole file. The same request on the same day gives the same bytes, so a hash can stand for the text."""
    start, end = start_and_end(request)
    place = listing.location
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "BEGIN:VEVENT",
        f"UID:{file_name(request).removesuffix('.ics')}@rental-agent",
        # When the file was made: the day only, so that a preview and its write on the same day are equal.
        f"DTSTAMP:{today:%Y%m%d}T000000Z",
        f"DTSTART:{start}",
        f"DTEND:{end}",
        f"SUMMARY:{escape(SUMMARY.format(listing_id=request.listing_id))}",
        f"LOCATION:{escape(', '.join([place.street, place.neighborhood, CITY_NAMES[place.city]]))}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "".join(fold(line) + "\r\n" for line in lines)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def preview(
    request: VisitRequest,
    listings: Mapping[str, IngestedListing],
    locations: KnownLocations,
    today: date,
    directory: Optional[Path] = None,
) -> VisitPreview:
    """Check the request and build the file text. Writes nothing. Raises VisitRefused, in a fixed order of checks."""
    listing = listings.get(request.listing_id)
    if listing is None:
        raise VisitRefused(LISTING_NOT_FOUND)
    if listing.publication.status != "active":
        raise VisitRefused(LISTING_NOT_ACTIVE)
    try:
        check_location(listing.location, locations)
    except ValueError:
        raise VisitRefused(LOCATION_NOT_KNOWN) from None
    if request.day < today:
        raise VisitRefused(DATE_IN_PAST)
    if request.day > today + timedelta(days=MAX_DAYS_AHEAD):
        raise VisitRefused(DATE_TOO_FAR)
    name = file_name(request)
    if directory is not None and (Path(directory) / name).exists():
        raise VisitRefused(FILE_EXISTS)
    text = ics_text(request, listing, today)
    return VisitPreview(file_name=name, ics=text, sha256=_sha256(text))


def write(
    request: VisitRequest,
    approved_sha256: str,
    listings: Mapping[str, IngestedListing],
    locations: KnownLocations,
    today: date,
    directory: Path,
) -> VisitWritten:
    """Write the file, only if its text is the text that was approved, and only if no such file exists."""
    directory = Path(directory)
    made = preview(request, listings, locations, today, directory)
    if made.sha256 != approved_sha256:
        raise VisitRefused(NOT_AS_PREVIEWED)
    directory.mkdir(parents=True, exist_ok=True)
    try:
        # "x": the file is created here or not at all, so a file made in the meantime is not overwritten.
        with open(directory / made.file_name, "xb") as f:
            f.write(made.ics.encode("utf-8"))
    except FileExistsError:
        raise VisitRefused(FILE_EXISTS) from None
    return VisitWritten(file_name=made.file_name, sha256=made.sha256)


# --- the agent's side: what a tool answered is checked before anyone is shown it ---

_PROPERTY_LINE = re.compile(r"([A-Z]+):(.*)")  # a name and a value, with no parameter between them


def preview_problems(arguments: PreviewArguments, preview: VisitPreview) -> list[str]:
    """What is wrong with a preview, against the request it answers. Empty = it may be shown for approval.

    A check that any client can make, without the code of the server: the file name is the one of the
    request, the hash is the hash of the text, every line is a property of the closed list with no
    parameter, there is one event, and its start and end are those of the request. It does not check
    the words of the title or of the address.
    """
    request = arguments.request
    problems = []
    if preview.file_name != file_name(request):
        problems.append("the file name is not the one of the request")
    if preview.sha256 != _sha256(preview.ics):
        problems.append("the hash is not the hash of the text")
    values: dict[str, list[str]] = {}
    for line in unfold(preview.ics).split("\r\n"):
        if not line:
            continue
        match = _PROPERTY_LINE.fullmatch(line)
        if match is None or match.group(1) not in ALLOWED_PROPERTIES:
            problems.append("a line that is not a property of the closed list")
            continue
        values.setdefault(match.group(1), []).append(match.group(2))
    if values.get("BEGIN") != ["VCALENDAR", "VEVENT"] or values.get("END") != ["VEVENT", "VCALENDAR"]:
        problems.append("not one calendar with one event")
    for name in ONCE_EACH:
        if len(values.get(name, [])) != 1:
            problems.append(f"{name} is not there exactly once")
    start, end = start_and_end(request)
    if values.get("DTSTART") != [start]:
        problems.append("the start is not the one of the request")
    if values.get("DTEND") != [end]:
        problems.append("the end is not the one of the request")
    return problems


def written_problems(arguments: CreateArguments, written: VisitWritten) -> list[str]:
    """What is wrong with the answer of a write, against what was approved. Empty = it may be reported as done."""
    problems = []
    if written.file_name != file_name(arguments.request):
        problems.append("the file name is not the one of the request")
    if written.sha256 != arguments.approved_sha256:
        problems.append("the hash of what was written is not the hash that was approved")
    return problems
