"""Unit tests for architecture_diagram.py: diagram 1 of docs/architecture.md is drawn from the real graph.

The graph is the agent's own LangGraph graph, built with no model. The test of the saved file fails
when docs/architecture.md no longer matches the graph. The two overview diagrams at the top of the
document are written by hand; the tests at the end tie them to the graph and to the caps of the agent.
No model, no network.
"""

import re

import pytest

import architecture_diagram as ad


class FakeGraph:
    """What agent_flow_mermaid reads of a drawable graph: the node names, and the drawing."""

    def __init__(self, names, drawing: str = "graph TD;\n"):
        self.nodes = dict.fromkeys(("__start__", *names, "__end__"))
        self._drawing = drawing

    def draw_mermaid(self) -> str:
        return self._drawing


SEARCH_NODES = ("understand", "search", "route", "ask_user", "relax_or_narrow", "explain")
ACTION_NODES = ("propose_action", "approve_action", "write_action")
REAL_NODES = SEARCH_NODES + ACTION_NODES


# --- the diagram: what LangGraph draws, then the overlay ---


def test_the_diagram_opens_with_exactly_what_langgraph_draws_for_the_agent():
    graph = ad.agent_graph()
    drawn = graph.draw_mermaid()
    diagram = ad.agent_flow_mermaid(graph)
    assert diagram.startswith(drawn)
    assert diagram[len(drawn):].startswith(f"\t%% {ad.OVERLAY_STARTS}\n")  # everything after it is the overlay


def test_the_graph_is_built_with_no_model_and_is_the_pipeline_of_the_agent():
    graph = ad.agent_graph()
    assert set(graph.nodes) == {"__start__", *REAL_NODES, "__end__"}


def test_every_node_of_the_graph_is_labelled_as_model_or_code():
    diagram = ad.agent_flow_mermaid(ad.agent_graph())
    overlay = diagram.split(ad.OVERLAY_STARTS)[1]
    assert 'understand("understand [model]<br/>then check_criteria [code]")' in overlay
    assert 'search("search [code]' in overlay
    assert 'route("route [code]' in overlay
    assert 'explain("explain [model + code]' in overlay
    assert 'ask_user("ask_user [code, an interrupt]' in overlay
    assert 'relax_or_narrow("relax_or_narrow [model + code]' in overlay
    assert 'propose_action("propose_action [code, calls an MCP tool]' in overlay
    assert 'approve_action("approve_action [code, an interrupt]' in overlay
    assert 'write_action("write_action [code, calls an MCP tool]' in overlay
    # An action sends no model request: its three nodes are code.
    assert "class understand,relax_or_narrow,explain model" in overlay
    assert "class search,route,ask_user,propose_action,approve_action,write_action code" in overlay


def test_the_two_steps_of_e2_are_drawn_by_langgraph_with_their_loops_back_and_nothing_is_planned():
    # Until 2026-12-12 the overlay drew them by hand as "planned". Now they are nodes of the graph.
    graph = ad.agent_graph()
    drawn, diagram = graph.draw_mermaid(), ad.agent_flow_mermaid(graph)
    lines = [line.strip() for line in drawn.splitlines()]
    # The renter's answer is understood like any message, unless it is a visit command.
    assert any(line.startswith("ask_user -.") and line.endswith("understand;") for line in lines)
    assert any(line.startswith("relax_or_narrow -.") and line.endswith("search;") for line in lines)  # the loop
    assert any(line.startswith("route -.") and line.endswith("ask_user;") for line in lines)
    assert any(line.startswith("route -.") and line.endswith("relax_or_narrow;") for line in lines)
    assert "planned" not in diagram


def test_the_three_action_nodes_are_drawn_by_langgraph_from_the_command_to_the_write():
    lines = [line.strip() for line in ad.agent_graph().draw_mermaid().splitlines()]

    def edge(source: str, target: str) -> bool:
        return any(line.startswith(f"{source} -") and line.endswith(f" {target};") for line in lines)

    assert edge("__start__", "propose_action") and edge("__start__", "understand")  # a command, or a message
    assert edge("ask_user", "propose_action")  # a command as the reply to a question
    assert edge("propose_action", "approve_action") and edge("propose_action", "__end__")
    assert edge("approve_action", "write_action")  # the only way into the write
    assert edge("approve_action", "__end__") and edge("approve_action", "understand")
    assert edge("approve_action", "propose_action")  # another command as the reply
    assert "write_action --> __end__;" in lines
    into_the_write = [line for line in lines if line.endswith(" write_action;")]
    assert len(into_the_write) == 1 and into_the_write[0].startswith("approve_action ")


def test_the_four_ways_a_turn_ends_outside_the_graph_are_drawn():
    overlay = ad.agent_flow_mermaid(ad.agent_graph()).split(ad.OVERLAY_STARTS)[1]
    exits = [
        line.strip() for line in overlay.splitlines()
        if line.rstrip().endswith(("place_not_in_data;", " asked;", "without_sentence;", "approval_asked;"))
    ]
    assert [line.split(" ")[0] for line in exits] == ["understand", "ask_user", "explain", "approve_action"]
    assert all(line.split(" ")[1].startswith("-.->") for line in exits)
    assert "class place_not_in_data,asked,without_sentence,approval_asked outcome" in overlay


def test_the_outcome_drawn_for_a_place_outside_the_data_is_the_word_the_agent_logs():
    import agent as ag

    assert ag.PLACE_OUTSIDE_THE_DATA == "place_not_in_data"
    assert f'place_not_in_data(["{ag.PLACE_OUTSIDE_THE_DATA}<br/>' in ad.agent_flow_mermaid(ad.agent_graph())


def test_the_outcome_drawn_for_a_question_is_the_word_the_agent_logs():
    import agent as ag
    from datetime import date

    turn = ag.Turn(run=None, budget=None, today=date(2026, 12, 12), question={"kind": "budget_includes"})
    assert ag.outcome_of(turn) == "asked"
    assert 'asked(["asked<br/>' in ad.agent_flow_mermaid(ad.agent_graph())


def test_the_outcome_drawn_for_an_approval_question_is_the_word_the_agent_logs():
    import agent as ag

    assert ag.APPROVAL_ASKED == "approval_asked"
    assert f'approval_asked(["{ag.APPROVAL_ASKED}<br/>' in ad.agent_flow_mermaid(ad.agent_graph())


# --- a graph that changed must be noticed, not drawn wrong ---


def test_a_new_node_of_the_graph_with_no_label_is_an_error():
    with pytest.raises(ValueError, match="no label.*rerank"):
        ad.agent_flow_mermaid(FakeGraph((*REAL_NODES, "rerank")))


def test_a_label_for_a_node_the_graph_no_longer_has_is_an_error():
    with pytest.raises(ValueError, match="not in the graph.*route"):
        ad.agent_flow_mermaid(FakeGraph(tuple(name for name in REAL_NODES if name != "route")))


# --- the block in the document ---

DOC = f"# Title\n\nBefore.\n\n{ad.BLOCK_START}\n```mermaid\nold\n```\n{ad.BLOCK_END}\n\nAfter.\n"


def test_the_diagram_is_read_from_between_the_two_markers():
    assert ad.diagram_in(DOC) == "old\n"


def test_a_document_with_no_markers_is_an_error():
    with pytest.raises(ValueError, match="markers"):
        ad.diagram_in("# Title\n\n```mermaid\nold\n```\n")


def test_writing_replaces_only_the_diagram_between_the_markers():
    updated = ad.with_diagram(DOC, "new\nlines\n")
    assert ad.diagram_in(updated) == "new\nlines\n"
    assert updated.startswith("# Title\n\nBefore.\n\n") and updated.endswith("\n\nAfter.\n")
    assert ad.with_diagram(updated, "new\nlines\n") == updated  # writing again changes nothing


def test_windows_line_endings_in_the_document_do_not_make_it_out_of_date(tmp_path):
    doc = tmp_path / "architecture.md"
    doc.write_bytes(ad.with_diagram(DOC, "new\n").replace("\n", "\r\n").encode("utf-8"))
    assert ad.is_up_to_date(doc, "new\n")
    assert not ad.is_up_to_date(doc, "newer\n")


def test_check_fails_on_a_document_that_is_out_of_date_and_writing_fixes_it(tmp_path, capsys):
    doc = tmp_path / "architecture.md"
    doc.write_bytes(DOC.encode("utf-8"))
    assert ad.main(["--check", "--doc", str(doc)]) == 1
    assert "out of date" in capsys.readouterr().out
    assert doc.read_bytes() == DOC.encode("utf-8")  # --check writes nothing
    assert ad.main(["--doc", str(doc)]) == 0
    assert ad.main(["--check", "--doc", str(doc)]) == 0
    assert ad.diagram_in(doc.read_text(encoding="utf-8")) == ad.agent_flow_mermaid(ad.agent_graph())


# --- the saved document ---


def test_the_saved_architecture_document_holds_the_diagram_of_the_graph_as_it_is_now():
    # Fails when the graph of agent.py, or the overlay, changed and docs/architecture.md was not written again:
    #     python architecture_diagram.py
    assert ad.is_up_to_date(ad.DOC, ad.agent_flow_mermaid(ad.agent_graph())), (
        "docs/architecture.md is out of date: run `python architecture_diagram.py`"
    )


def test_drawing_the_diagram_loads_neither_the_model_sdk_nor_the_embedding_model_nor_the_mcp_sdk():
    import subprocess
    import sys
    from pathlib import Path

    heavy = "{'llm_client', 'google.genai', 'torch', 'sentence_transformers', 'embeddings', 'mcp'}"
    check = (
        "import sys, architecture_diagram as ad; ad.agent_flow_mermaid(ad.agent_graph()); "
        f"print(sorted({heavy} & set(sys.modules)))"
    )
    out = subprocess.run(
        [sys.executable, "-c", check], cwd=Path(__file__).parent.parent, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"


# --- the two overview diagrams, written by hand ---

OVERVIEW_HEADINGS = ("## Overview 1. The agent flow", "## Overview 2. Data, tools and guardrails")
DETAILS = ("(#1-the-agent-flow)", "(#2-data-tools-and-guardrails)")
ARROW = re.compile(r"-->|-\.->|<-->|---")


def saved_document() -> str:
    return ad.DOC.read_bytes().decode("utf-8").replace("\r\n", "\n")


def overview_section(number: int) -> str:
    """An overview section of the saved document: from its heading to the next heading."""
    heading = OVERVIEW_HEADINGS[number - 1] + "\n"
    text = saved_document()
    assert text.count(heading) == 1, f"docs/architecture.md must hold the heading {heading!r} once"
    return text.split(heading, 1)[1].split("\n## ", 1)[0]


def overview(number: int) -> str:
    """The one Mermaid block of an overview section."""
    blocks = re.findall(r"```mermaid\n(.*?)```", overview_section(number), flags=re.S)
    assert len(blocks) == 1, f"overview {number} must be one mermaid block"
    return blocks[0]


def nodes_of_class(diagram: str, name: str) -> set[str]:
    """The ids of the nodes that are given this class on their own line: id("label"):::name."""
    return set(re.findall(rf"^\s*(\w+)[(\[{{].*:::{name}\s*$", diagram, flags=re.M))


def test_the_two_overviews_come_before_the_detailed_diagrams_and_point_to_them():
    text = saved_document()
    first, second = (text.index(heading) for heading in OVERVIEW_HEADINGS)
    assert first < second < text.index("## 1. The agent flow") < text.index(ad.BLOCK_START)
    for number, link in enumerate(DETAILS, start=1):
        assert link in overview_section(number)
        assert re.search(r"^flowchart ", overview(number), flags=re.M)


def test_overview_1_names_every_node_of_the_real_graph():
    # A node added to the graph of agent.py (e2) must be added to the overview by hand.
    diagram = overview(1)
    nodes = [name for name in ad.agent_graph().nodes if not name.startswith("__")]
    assert nodes
    for name in nodes:
        assert f'("{name}<br/>' in diagram, f"overview 1 does not show the node {name}"


def test_overview_1_marks_the_model_steps_and_the_code_steps_like_the_detailed_diagram():
    diagram = overview(1)
    for kind in ("model", "code"):
        steps = {name for name, (node_kind, _) in ad.NODE_LABELS.items() if node_kind == kind}
        assert steps <= nodes_of_class(diagram, kind)
    model_steps = {name for name, (kind, _) in ad.NODE_LABELS.items() if kind == "model"}
    assert nodes_of_class(diagram, "model") - {"legend_model"} == model_steps
    assert "check_criteria" in nodes_of_class(diagram, "code")
    # Stage e2 and the action are built (2026-12-12): nothing in the flow of the agent is planned.
    assert nodes_of_class(diagram, "planned") == set() and "planned" not in diagram.lower()


def test_overview_1_shows_the_exits_the_question_and_the_legend_of_two_styles():
    diagram = overview(1)
    for label in ("stop with message", "place not in data", "results only", "number check failed", "Question to renter"):
        assert label in diagram
    assert "legend_model" in nodes_of_class(diagram, "model")
    assert "legend_code" in nodes_of_class(diagram, "code")
    for style in ("model", "code"):
        assert f"classDef {style} " in diagram


def test_overview_1_draws_the_two_loops_of_e2():
    lines = [line.strip() for line in overview(1).splitlines()]
    assert "relax_or_narrow --> search" in lines  # search again, with one feature relaxed
    assert any(line.startswith("question -->") and line.endswith("understand") for line in lines)  # the answer


def test_overview_1_draws_the_action_from_the_command_through_the_approval_to_the_file():
    diagram = overview(1)
    lines = [line.strip() for line in diagram.splitlines()]
    assert set(ACTION_NODES) <= nodes_of_class(diagram, "code")  # no model request in an action
    assert 'message -->|"a visit command"| propose_action --> approve_action --> approval_question' in lines
    assert 'approval_question -->|"the reply is a new turn"| approve_action' in lines
    assert 'approve_action -->|"approved"| write_action --> visit_file' in lines
    assert 'approve_action -->|"any other reply"| understand' in lines
    # The write is reached from the approval only.
    assert [line for line in lines if "write_action" in line and "-->" in line] == [
        'approve_action -->|"approved"| write_action --> visit_file'
    ]


def test_overview_2_shows_the_data_the_agent_and_the_tools_with_the_unbuilt_ones_as_planned():
    import tool_client as tc

    diagram = overview(2)
    for label in ("listings.json", "index (.npy)", "runs/ log", "visits/", "LangGraph agent"):
        assert label in diagram
    # The tools the agent may call (the closed list of tool_client.py) are the tools drawn as built.
    assert set(tc.TOOLS) == {"preview_visit_event", "create_visit_event"}
    assert set(tc.TOOLS) <= nodes_of_class(diagram, "code")
    # The search and the costs are code the agent calls directly: as tools of the server they are planned.
    assert nodes_of_class(diagram, "planned") == {"search_listings", "total_monthly_cost", "draft_inquiry"}
    # The server is built (2026-12-12): its box is not planned, and the agent reaches it with a solid arrow.
    assert 'subgraph mcp_server["Own MCP server, a subprocess"]' in diagram
    assert 'agent -->|"MCP over stdio"| mcp_server' in diagram
    assert "style mcp_server" not in diagram


def test_overview_2_shows_the_four_guardrails_with_no_arrows():
    diagram = overview(2)
    guardrails = ("number_check", "caps", "no_profiling", "approval")
    for name in guardrails:
        assert re.search(rf"^\s*{name}\[", diagram, flags=re.M), f"overview 2 does not show the guardrail {name}"
    assert "approval" in nodes_of_class(diagram, "code")  # guardrail 3 is built (2026-12-12)
    for line in diagram.splitlines():
        if ARROW.search(line):
            assert not any(re.search(rf"\b{name}\b", line) for name in guardrails), line


def test_the_caps_in_overview_2_are_the_caps_of_the_agent():
    import agent as ag

    expected = f"{ag.MAX_MODEL_REQUESTS_PER_TURN} requests, {ag.MAX_STEPS_PER_TURN} steps per turn"
    assert expected in overview(2)
    assert f"{ag.MAX_TOOL_CALLS_PER_TURN} tool calls per turn" in overview(2)
