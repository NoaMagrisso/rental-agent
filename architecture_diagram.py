"""Diagram 1 of docs/architecture.md, the agent flow, drawn from the real graph of the agent.

The diagram has two parts, in one Mermaid text:

1. What LangGraph itself draws for the graph of agent.py (get_graph().draw_mermaid()), as it is,
   not edited. A node or an edge added to the graph changes this part.
2. An overlay written by hand here, after it. Mermaid uses the last text given for a node, so the
   overlay can label the nodes of part 1 without touching its lines. The overlay holds:
   - the label of every node: whether the step is the model or code;
   - four ways a turn ends that the code has and the graph does not show as edges: two side exits
     (when a turn is stopped, the remaining nodes run and do nothing), and the two stops that wait
     for the renter: ask_user, where the turn ends with a question, and approve_action, where it
     ends with the approval question of an action.

Until stage e2 was built (2026-12-12) the overlay also drew its two steps as "planned". They are
nodes of the graph now, so LangGraph draws them and nothing here is planned. The same holds for the
three nodes of an action (propose_action, approve_action, write_action), built on the same day.

The overlay can go stale, so two things are errors and not a wrong drawing: a node of the graph
with no label here, and a label for a node the graph no longer has.

The graph is built with no model, no listings and no files: nothing runs, it is only drawn.

Run (no model, no network):
    python architecture_diagram.py            write the diagram into docs/architecture.md, between its two markers
    python architecture_diagram.py --check    change nothing; exit 1 when the document is out of date

tests/test_architecture_diagram.py makes the same check, so an out-of-date document fails the unit tests.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).parent
DOC = ROOT / "docs" / "architecture.md"

# The diagram sits in the document between these two lines, in a mermaid code block.
BLOCK_START = "<!-- agent-flow: written by architecture_diagram.py from the graph of agent.py. Do not edit by hand. -->"
BLOCK_END = "<!-- agent-flow: end -->"

OVERLAY_STARTS = "Overlay, written by hand in architecture_diagram.py. Everything above is drawn by LangGraph."

# The label of every node of the graph (but its start and its end), and its kind: does the step send
# a request to the model. check_criteria, check_explanation and check_decision are steps in the run
# log, inside the nodes understand, explain and relax_or_narrow; they are not nodes of the graph.
NODE_LABELS = {
    "understand": ("model", "understand [model]<br/>then check_criteria [code]"),
    "search": ("code", "search [code]<br/>hard requirements, rules score, similarity"),
    "route": ("code", "route [code]<br/>go on, ask the renter,<br/>or nothing found / too many"),
    "ask_user": ("code", "ask_user [code, an interrupt]<br/>a question built in code;<br/>the renter's answer is a new turn"),
    "relax_or_narrow": (
        "model",
        "relax_or_narrow [model + code]<br/>nothing found: the model relaxes one feature<br/>of a closed list, or asks<br/>too many: code asks to narrow",
    ),
    "explain": ("model", "explain [model + code]<br/>the model adds one sentence per listing<br/>code checks every number in it"),
    # The three nodes of an action (2026-12-12). No model request: the command is read in code, and code
    # calls the tools of the MCP server.
    "propose_action": (
        "code",
        "propose_action [code, calls an MCP tool]<br/>reads the visit command, gets the preview of the file<br/>and checks it; nothing is written",
    ),
    "approve_action": (
        "code",
        "approve_action [code, an interrupt]<br/>shows what will be written;<br/>only the approving word approves",
    ),
    "write_action": (
        "code",
        "write_action [code, calls an MCP tool]<br/>the write tool, once,<br/>with the approval of what was shown",
    ),
}

# Four ways a turn ends that the code has (agent.py) and the graph does not draw.
OUTCOME_LABELS = {
    "place_not_in_data": "place_not_in_data<br/>no search, the place is named to the renter",
    "asked": "asked<br/>the turn ends with the question,<br/>and the graph waits at ask_user",
    "without_sentence": "answered, without the sentence of the model<br/>the cards and the reasons built in code are shown",
    "approval_asked": "approval_asked<br/>the turn ends with the approval question,<br/>and the graph waits at approve_action",
}
OUTCOME_EDGES = (
    ("understand", "a place that is not in the data", "place_not_in_data"),
    ("ask_user", "the interrupt", "asked"),
    ("explain", "the number check fails, the model fails,<br/>or a cap is reached", "without_sentence"),
    ("approve_action", "the interrupt", "approval_asked"),
)

# The same kinds, and the same colors, as the legend and diagram 2 in docs/architecture.md.
CLASS_DEFS = (
    "classDef model fill:#ffe0b2,stroke:#e65100,color:#1a1a1a",
    "classDef code fill:#e3f2fd,stroke:#1565c0,color:#1a1a1a",
    "classDef outcome fill:#eeeeee,stroke:#616161,color:#1a1a1a",
)


def agent_graph():
    """The graph of the agent as LangGraph can draw it. No model, no listings, no tools: nothing is run or written."""
    import agent  # here, so that reading or checking a document does not need langgraph

    return agent.Agent([], {}, understander=None, explainer=None, decider=None, stats={}).graph.get_graph()


def _overlay(node_names: set[str]) -> list[str]:
    """The lines of the overlay, after checking it against the nodes the graph has now."""
    inner = node_names - {"__start__", "__end__"}
    unlabelled = sorted(inner - set(NODE_LABELS))
    if unlabelled:
        raise ValueError(f"a node of the graph has no label in NODE_LABELS: {', '.join(unlabelled)}")
    gone = sorted(set(NODE_LABELS) - inner)
    if gone:
        raise ValueError(f"a label for a node that is not in the graph: {', '.join(gone)}")

    def edges(triples):
        return [f'{source} -.->|"{label}"| {target};' for source, label, target in triples]

    def of_kind(kind: str) -> str:
        return ",".join(name for name, (node_kind, _) in NODE_LABELS.items() if node_kind == kind)

    return [
        f"%% {OVERLAY_STARTS}",
        "%% The label of every node: is the step the model or code.",
        *(f'{name}("{label}")' for name, (_, label) in NODE_LABELS.items()),
        "%% Ways a turn ends. They are in the code, and are not edges of the graph.",
        *(f'{name}(["{label}"])' for name, label in OUTCOME_LABELS.items()),
        *edges(OUTCOME_EDGES),
        *CLASS_DEFS,
        f"class {of_kind('model')} model",
        f"class {of_kind('code')} code",
        f"class {','.join(OUTCOME_LABELS)} outcome",
    ]


def agent_flow_mermaid(graph) -> str:
    """The Mermaid text of diagram 1: what LangGraph draws for the graph, then the overlay."""
    drawn = graph.draw_mermaid()
    if not drawn.endswith("\n"):
        drawn += "\n"
    return drawn + "".join(f"\t{line}\n" for line in _overlay(set(graph.nodes)))


# --- the block in the document ---


def _block(mermaid: str) -> str:
    return f"{BLOCK_START}\n```mermaid\n{mermaid}```\n{BLOCK_END}"


def _split(text: str) -> tuple[str, str, str]:
    """The document as what is before the block, the block, and what is after it."""
    before, start, rest = text.partition(BLOCK_START)
    block, end, after = rest.partition(BLOCK_END)
    if not start or not end:
        raise ValueError("the document does not hold the two markers of the agent-flow diagram")
    return before, start + block + end, after


def diagram_in(text: str) -> str:
    """The Mermaid text that is between the two markers of a document."""
    block = _split(text)[1]
    opening, closing = f"{BLOCK_START}\n```mermaid\n", f"```\n{BLOCK_END}"
    if not (block.startswith(opening) and block.endswith(closing)):
        raise ValueError("between the two markers there must be one mermaid code block and nothing else")
    return block[len(opening) : -len(closing)]


def with_diagram(text: str, mermaid: str) -> str:
    """The document with this diagram between its two markers. Nothing else changes."""
    before, _, after = _split(text)
    return before + _block(mermaid) + after


def _read(path: Path) -> str:
    """The document with \\n line ends, also when git checked it out with Windows ones."""
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def is_up_to_date(path: Path, mermaid: str) -> bool:
    return diagram_in(_read(path)) == mermaid


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write the agent-flow diagram of docs/architecture.md from the graph of agent.py. No model.")
    parser.add_argument("--check", action="store_true", help="write nothing; exit 1 when the document is out of date")
    parser.add_argument("--doc", type=Path, default=DOC)
    args = parser.parse_args(argv)

    mermaid = agent_flow_mermaid(agent_graph())
    if is_up_to_date(args.doc, mermaid):
        print(f"{args.doc}: the agent-flow diagram is up to date")
        return 0
    if args.check:
        print(f"{args.doc}: the agent-flow diagram is out of date. Run: python architecture_diagram.py")
        return 1
    args.doc.write_bytes(with_diagram(_read(args.doc), mermaid).encode("utf-8"))
    print(f"{args.doc}: the agent-flow diagram was written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
