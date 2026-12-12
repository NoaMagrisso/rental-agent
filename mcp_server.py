"""The MCP server of the agent: our own small local server (design 9.2), run as a subprocess of the agent.

It talks MCP over stdio: the agent starts it, writes requests to its stdin and reads answers from its stdout.
No port, no network, and it ends when the agent closes the pipe. Nothing may be printed to stdout here:
stdout is the channel. The SDK writes its log to stderr.

Two tools today, both about a visit to an apartment (visit_event.py holds all the logic):

- preview_visit_event: checks a request and answers the exact text of the calendar file. Writes nothing.
- create_visit_event: writes the file, only when given the hash of the previewed text, and never over a file
  that exists. The agent calls it only after the renter approved the preview (guardrail 3, design 9.3).

The server cannot know that a person approved. What it enforces is narrower: a write must name the hash of
a text the server itself would write now, so nothing is written that was not previewed first.

A refusal is an error answer whose text ends with a reason of a closed list (visit_event.REFUSALS), after the
SDK's own opening words (tool_client.REFUSAL_PREFIX; a unit test checks the two against each other). Any other
failure answers the SDK's own generic text: the text of a crash stays in this process.

The server reads the listings and the locations file, and writes only into the visits directory. It never
loads the model client or the .env file, and the SDK starts it with a short list of environment variables,
so the API key is not in this process (a unit test checks what the file loads).

Run by the agent (tool_client.py), never by hand in a normal session:
    python mcp_server.py [--ingested ingested/seed-2126-text-v1] [--visits visits]

The version the server gives is visit_event.TOOLS_VERSION: the agent's run manifest holds the same number
without loading this file.
"""

import argparse
from datetime import date
from pathlib import Path
from typing import Annotated, Callable

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

import visit_event as ve
from locations import KnownLocations
from schemas import IngestedListing

ROOT = Path(__file__).parent
SERVER_NAME = "rental-agent-tools"
# The tools the server offers, and whether each one writes. A closed list; a unit test compares it with the server.
TOOLS = {ve.PREVIEW_TOOL: False, ve.CREATE_TOOL: True}


def build_server(
    listings: list[IngestedListing],
    locations: KnownLocations,
    visits_dir: Path,
    today: Callable[[], date] = date.today,
) -> MCPServer:
    """The server over these listings. Building it starts nothing; run("stdio") does."""
    by_id = {listing.listing_id: listing for listing in listings}
    # WARNING: a refusal is logged at INFO and is not worth a line; a crash is logged with its traceback.
    server = MCPServer(SERVER_NAME, version=str(ve.TOOLS_VERSION), log_level="WARNING")

    @server.tool(name=ve.PREVIEW_TOOL, annotations=ToolAnnotations(read_only_hint=True, open_world_hint=False))
    def preview_visit_event(request: ve.VisitRequest) -> ve.VisitPreview:
        """Check a visit request and answer the exact text of the calendar file (.ics) it would write. Writes nothing."""
        try:
            return ve.preview(request, by_id, locations, today(), visits_dir)
        except ve.VisitRefused as refused:
            raise ToolError(refused.reason) from None

    @server.tool(
        name=ve.CREATE_TOOL,
        annotations=ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False),
    )
    def create_visit_event(
        request: ve.VisitRequest, approved_sha256: Annotated[str, Field(pattern=ve.SHA256_PATTERN)]
    ) -> ve.VisitWritten:
        """Write the calendar file of a visit, one local .ics file. Call it only after a person approved the preview:
        approved_sha256 is the sha256 that preview_visit_event answered for the same request. Never overwrites a file."""
        try:
            return ve.write(request, approved_sha256, by_id, locations, today(), visits_dir)
        except ve.VisitRefused as refused:
            raise ToolError(refused.reason) from None

    return server


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The MCP server of the apartment-search agent, over stdio. Started by the agent.")
    parser.add_argument("--ingested", type=Path, default=ROOT / "ingested" / "seed-2126-text-v1")
    parser.add_argument("--locations", type=Path, default=ROOT / "data" / "locations.json")
    parser.add_argument("--visits", type=Path, default=ROOT / "visits", help="where the calendar files are written; outside git")
    return parser


def main(argv: list[str] | None = None) -> None:
    from ingest import load_ingested
    from locations import load_locations

    args = build_parser().parse_args(argv)
    server = build_server(load_ingested(args.ingested), load_locations(args.locations), args.visits)
    server.run("stdio")


if __name__ == "__main__":
    main()
