"""The agent's side of the MCP tools: the rules of a tool call, and the connection to the server.

The only file on the agent's side that imports the MCP SDK, as llm_client.py is for the model SDK, and it
imports it only when a connection opens. Code calls the tools: no model is ever given the list of tools,
and no model chooses a tool or its arguments.

Two layers:

- ToolClient: the rules. A closed list of tools (TOOLS); typed arguments, checked again as they are sent;
  a write tool only with an Approval of exactly these arguments, used once (guardrail 3, design 9.3); one
  timeout for a call; a limit on the size of an answer, refused and never cut; the answer checked against
  a closed schema and against the request it answers before anyone gets it. It never raises for a tool
  that failed: every call ends in one outcome of a closed list (OUTCOMES), and the agent decides what to say.
- McpConnection: the transport. It starts the server (mcp_server.py) as a subprocess on the first call,
  talks MCP with it over stdio, and keeps it until close(). The SDK is async and the agent's graph is
  not, so one thread in the background runs the event loop that owns the connection, and call() waits
  for it with a timeout. The tests of the rules use a fake connection, with no SDK at all.

What a tool answered is data, never instructions (guardrail 1, extended to tool results). The words of an
answer that was refused are dropped here: they are not kept, not logged and not shown. An error answer is
read only as one of the tool's closed list of refusals; any other error text is dropped as well.

Nothing is retried. After a write that timed out nobody knows whether the file was written, and a second
try would need a new approval.

The numbers are our decisions, no source (Noa approved them, 2026-12-12).
"""

import concurrent.futures
import hashlib
import json
import sys
import threading
import time
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import BaseModel, ValidationError

import visit_event as ve

ROOT = Path(__file__).parent
SERVER_LOG = ROOT / "runs" / "mcp-server.log"  # what the server process writes to stderr; outside git

TOOL_TIMEOUT_SECONDS = 10  # one call, the start of the server included when the call is the first
MAX_RESULT_BYTES = 64 * 1024  # of the structured answer, as JSON in UTF-8
# Margins of the transport, not of the rules: how long past the timeout the waiting thread gives the event
# loop to report it, and how long a close may take before the session is cancelled.
BACKSTOP_SECONDS = 2
CLOSE_SECONDS = 5

# How a call ended. A closed list.
OK = "ok"
NOT_OFFERED = "not_offered"  # the tool is not in TOOLS. Nothing was sent.
INVALID_ARGUMENTS = "invalid_arguments"  # not the arguments of this tool. Nothing was sent.
NOT_APPROVED = "not_approved"  # a write tool with no approval of exactly these arguments. Nothing was sent.
SERVER_DOWN = "server_down"  # the server did not start, or the connection failed
TIMEOUT = "timeout"  # no answer in time. For a write: not known whether it happened.
REFUSED = "refused"  # the tool refused, with a reason of its closed list (Called.refusal)
TOOL_ERROR = "tool_error"  # any other error answer; its text is dropped
TOO_LARGE = "too_large"  # the answer is larger than the limit; none of it is kept
INVALID_RESULT = "invalid_result"  # the answer is not of the schema, or does not fit the request (Called.problems)
OUTCOMES = (
    OK, NOT_OFFERED, INVALID_ARGUMENTS, NOT_APPROVED, SERVER_DOWN, TIMEOUT, REFUSED, TOOL_ERROR, TOO_LARGE, INVALID_RESULT,
)

# How the SDK words an error that a tool raised on purpose: this, and then the tool's own message.
# A unit test checks it against the real server (tests/test_mcp_server.py).
REFUSAL_PREFIX = "Error executing tool {tool}: "


@dataclass(frozen=True)
class Tool:
    """One tool the agent may call."""

    arguments: type[BaseModel]  # what is sent
    result: type[BaseModel]  # what a good answer must be; a closed schema
    writes: bool  # True = it changes something, and needs an Approval
    refusals: tuple[str, ...]  # the reasons it may refuse with
    problems: Callable[[Any, Any], list[str]]  # (arguments, result) -> what does not fit; empty = the answer is accepted


# The closed list. A tool that is not here is never called, whatever the server offers.
TOOLS = {
    ve.PREVIEW_TOOL: Tool(ve.PreviewArguments, ve.VisitPreview, False, ve.REFUSALS, ve.preview_problems),
    ve.CREATE_TOOL: Tool(ve.CreateArguments, ve.VisitWritten, True, ve.REFUSALS, ve.written_problems),
}
WRITE_TOOLS = tuple(name for name, tool in TOOLS.items() if tool.writes)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


class Approval:
    """The renter's approval of one write: this tool, with exactly these arguments. It is used once.

    The agent makes one only after the renter answered the approval question with the approving word.
    It holds a hash of what was shown, so arguments that changed afterwards are not approved by it.
    """

    def __init__(self, tool: str, arguments: BaseModel):
        self.tool = tool
        self.arguments_sha256 = _sha256(arguments.model_dump(mode="json"))
        self.used = False

    def covers(self, tool: str, sent: dict) -> bool:
        return not self.used and self.tool == tool and self.arguments_sha256 == _sha256(sent)


@dataclass
class Called:
    """One call, as the agent and the run log get it."""

    tool: str
    outcome: str  # one of OUTCOMES
    arguments: Optional[dict] = None  # as sent, plain JSON; None when they were not the tool's arguments
    sent: bool = False  # a request went to the server
    refusal: Optional[str] = None  # with REFUSED: the reason
    problems: list[str] = field(default_factory=list)  # with INVALID_RESULT: what did not fit, worded by our code
    result: Optional[BaseModel] = None  # with OK only: the checked answer
    ms: int = 0
    result_bytes: Optional[int] = None
    result_sha256: Optional[str] = None
    server: Optional[tuple[str, str]] = None  # the name and the version the server gave

    def log_detail(self) -> dict:
        """What the run log keeps of the call. Plain JSON, and none of the words of an answer that was refused."""
        return {
            "tool": self.tool,
            "arguments": self.arguments,
            "writes": self.tool in WRITE_TOOLS,
            "sent": self.sent,
            "outcome": self.outcome,
            "refusal": self.refusal,
            "problems": list(self.problems),
            "ms": self.ms,
            "result_bytes": self.result_bytes,
            "result_sha256": self.result_sha256,
            "server": list(self.server) if self.server else None,
        }


# --- what a connection gives the rules ---


@dataclass
class RawAnswer:
    """The answer of a tool as it came, before any check."""

    is_error: bool
    structured: Any  # the structured content: any JSON value, or None
    text: str  # the text content; read only for the reason of an error answer


class ToolTimeout(Exception):
    """The tool did not answer in time."""


class ServerDown(Exception):
    """The server did not start, or the connection to it failed."""


class BadAnswer(Exception):
    """The server answered something that is not a valid MCP answer."""


class ToolClient:
    """The rules of a tool call, over a connection (McpConnection, or a fake one in the tests)."""

    def __init__(
        self,
        connection,
        timeout: float = TOOL_TIMEOUT_SECONDS,
        max_result_bytes: int = MAX_RESULT_BYTES,
        clock: Callable[[], float] = time.perf_counter,
    ):
        self.connection = connection
        self.timeout = timeout
        self.max_result_bytes = max_result_bytes
        self._clock = clock

    def __enter__(self) -> "ToolClient":
        return self

    def __exit__(self, *error) -> None:
        self.close()

    def close(self) -> None:
        self.connection.close()

    def call(self, name: str, arguments: BaseModel, approval: Optional[Approval] = None) -> Called:
        """Call one tool and return how it ended. A tool that failed is an outcome, not an exception."""
        started = self._clock()
        called = self._call(name, arguments, approval)
        called.ms = round((self._clock() - started) * 1000)
        called.server = getattr(self.connection, "server", None)
        return called

    def _call(self, name: str, arguments: BaseModel, approval: Optional[Approval]) -> Called:
        tool = TOOLS.get(name)
        if tool is None:
            return Called(name, NOT_OFFERED)
        if not isinstance(arguments, tool.arguments):
            return Called(name, INVALID_ARGUMENTS)
        sent = arguments.model_dump(mode="json")
        try:
            tool.arguments.model_validate(sent)  # exactly what goes out, as it is now
        except ValidationError:
            return Called(name, INVALID_ARGUMENTS)
        if tool.writes:
            if not isinstance(approval, Approval) or not approval.covers(name, sent):
                return Called(name, NOT_APPROVED, arguments=sent)
            approval.used = True  # spent by the attempt, also when it fails

        called = Called(name, OK, arguments=sent, sent=True)
        try:
            answer = self.connection.call(name, sent, self.timeout)
        except ToolTimeout:
            called.outcome = TIMEOUT
            return called
        except ServerDown:
            called.outcome = SERVER_DOWN
            return called
        except BadAnswer:
            called.outcome = INVALID_RESULT
            return called

        if answer.is_error:
            # Only a reason of the tool's closed list is read. Any other text is dropped here.
            prefix = REFUSAL_PREFIX.format(tool=name)
            reason = answer.text[len(prefix):] if answer.text.startswith(prefix) else None
            if reason in tool.refusals:
                called.outcome, called.refusal = REFUSED, reason
            else:
                called.outcome = TOOL_ERROR
            return called

        raw = _canonical(answer.structured)
        called.result_bytes = len(raw)
        called.result_sha256 = hashlib.sha256(raw).hexdigest()
        if len(raw) > self.max_result_bytes:
            called.outcome = TOO_LARGE
            return called
        try:
            result = tool.result.model_validate(answer.structured)
        except ValidationError:
            called.outcome = INVALID_RESULT
            return called
        problems = tool.problems(arguments, result)
        if problems:
            called.outcome, called.problems = INVALID_RESULT, problems
            return called
        called.result = result
        return called


# --- the connection to the real server ---


@dataclass(frozen=True)
class ServerCommand:
    """How the server process is started."""

    command: str
    args: list[str]
    cwd: str
    # None = no variable of ours. The SDK gives the process only its short list of safe variables
    # (PATH, the user's folders), so the API key of the model is not in the server's environment.
    env: Optional[dict] = None


def server_command(ingested_dir: Path, visits_dir: Path) -> ServerCommand:
    """The command that starts mcp_server.py over these listings, with the Python that runs the agent."""
    args = ["-X", "utf8", str(ROOT / "mcp_server.py"), "--ingested", str(ingested_dir), "--visits", str(visits_dir)]
    return ServerCommand(sys.executable, args, str(ROOT))


class McpConnection:
    """One MCP server: started on the first call, kept until close(). After a failure the next call starts it again.

    server: a ServerCommand (a subprocess, over stdio), or an MCPServer object (connected in memory; tests).
    """

    def __init__(self, server, log_path: Path = SERVER_LOG, backstop: float = BACKSTOP_SECONDS):
        self._server = server
        self._log_path = Path(log_path)
        self._backstop = backstop
        self._stack: Optional[ExitStack] = None  # holds the background thread and the server's log file
        self._portal = None  # runs a coroutine in the event loop of the background thread
        self._session = None  # the future of the task that holds the connection open
        self._client = None  # the SDK's client, inside the event loop
        self._stop = None
        self.server: Optional[tuple[str, str]] = None  # the name and the version the server gave

    def call(self, name: str, arguments: dict, timeout: float) -> RawAnswer:
        """Call a tool. Raises ToolTimeout, ServerDown or BadAnswer."""
        deadline = time.monotonic() + timeout
        if self._client is None:
            self._open(deadline)
        future = self._portal.start_task_soon(self._call, name, arguments, max(deadline - time.monotonic(), 0.001))
        try:
            return future.result(max(deadline - time.monotonic(), 0) + self._backstop)
        except concurrent.futures.TimeoutError:
            # The event loop did not even report the timeout: the connection is not to be trusted.
            future.cancel()
            self.close()
            raise ToolTimeout() from None
        except (ToolTimeout, BadAnswer):
            raise
        except Exception as error:
            self.close()
            raise ServerDown(type(error).__name__) from error

    def close(self) -> None:
        """End the connection and the server process. Safe to call twice, and with nothing open."""
        stack, session = self._stack, self._session
        self._stack = self._session = None
        if stack is None:
            return
        try:
            if session is not None:
                if self._client is not None and self._stop is not None:
                    self._portal.call(self._stop.set)  # the session leaves the SDK's client, which ends the process
                else:
                    session.cancel()
                try:
                    session.result(CLOSE_SECONDS)
                except concurrent.futures.TimeoutError:
                    session.cancel()
                except (Exception, concurrent.futures.CancelledError):
                    pass  # the session ended with an error: there is nothing left to close
        finally:
            self._client = self._stop = self._portal = None
            stack.close()

    def _open(self, deadline: float) -> None:
        from anyio.from_thread import start_blocking_portal

        self._stack = ExitStack()
        try:
            self._portal = self._stack.enter_context(start_blocking_portal())
            opened = threading.Event()
            self._session = self._portal.start_task_soon(self._hold_open, opened)
            in_time = opened.wait(max(deadline - time.monotonic(), 0))
        except Exception as error:
            self.close()
            raise ServerDown(type(error).__name__) from error
        if not in_time or self._client is None:
            self.close()
            raise ServerDown("the server did not start" if in_time else "the server did not start in time")

    async def _hold_open(self, opened: threading.Event) -> None:
        """The task that owns the connection: it enters the SDK's client, waits for close(), and leaves it."""
        import anyio
        from mcp import Client, StdioServerParameters, stdio_client

        try:
            target = self._server
            if isinstance(target, ServerCommand):
                self._log_path.parent.mkdir(parents=True, exist_ok=True)
                log = self._stack.enter_context(open(self._log_path, "a", encoding="utf-8"))
                parameters = StdioServerParameters(command=target.command, args=target.args, cwd=target.cwd, env=target.env)
                target = stdio_client(parameters, errlog=log)
            async with Client(target) as client:
                info = client.server_info
                self.server = (info.name, info.version) if info else None
                self._stop = anyio.Event()
                self._client = client
                opened.set()
                await self._stop.wait()
        finally:
            self._client = None
            opened.set()

    async def _call(self, name: str, arguments: dict, timeout: float) -> RawAnswer:
        from mcp import MCPError
        from mcp_types import REQUEST_TIMEOUT  # the wire types of the SDK, installed with it

        try:
            result = await self._client.call_tool(name, arguments, read_timeout_seconds=timeout)
        except MCPError as error:
            if error.code == REQUEST_TIMEOUT:
                raise ToolTimeout() from None
            raise
        except ValidationError as error:
            raise BadAnswer(type(error).__name__) from None
        text = "".join(block.text for block in result.content if getattr(block, "type", None) == "text")
        return RawAnswer(result.is_error, result.structured_content, text)
