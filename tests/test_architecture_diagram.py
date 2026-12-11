"""Unit tests for architecture_diagram.py: diagram 1 of docs/architecture.md is drawn from the real graph.

The graph is the agent's own LangGraph graph, built with no model. The test of the saved file fails
when docs/architecture.md no longer matches the graph. No model, no network.
"""

import pytest

import architecture_diagram as ad


class FakeGraph:
    """What agent_flow_mermaid reads of a drawable graph: the node names, and the drawing."""

    def __init__(self, names, drawing: str = "graph TD;\n"):
        self.nodes = dict.fromkeys(("__start__", *names, "__end__"))
        self._drawing = drawing

    def draw_mermaid(self) -> str:
        return self._drawing


REAL_NODES = ("understand", "search", "route", "explain")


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
    assert "class understand,explain model" in overlay and "class search,route code" in overlay


def test_the_two_steps_of_e2_are_drawn_as_planned_with_their_loops_back():
    overlay = ad.agent_flow_mermaid(ad.agent_graph()).split(ad.OVERLAY_STARTS)[1]
    assert 'ask_user("ask_user [planned]' in overlay and 'relax_or_narrow("relax_or_narrow [planned' in overlay
    assert "class ask_user,relax_or_narrow planned" in overlay
    for edge in ("route -.->", "ask_user -.->", "relax_or_narrow -.->"):
        [line] = [line for line in overlay.splitlines() if line.strip().startswith(edge) and "planned" in line][:1]
    assert any(line.strip().startswith("ask_user -.->") and line.rstrip().endswith("understand;") for line in overlay.splitlines())
    assert any(line.strip().startswith("relax_or_narrow -.->") and line.rstrip().endswith("search;") for line in overlay.splitlines())


def test_the_two_side_exits_are_drawn_and_are_not_planned():
    overlay = ad.agent_flow_mermaid(ad.agent_graph()).split(ad.OVERLAY_STARTS)[1]
    exits = [line for line in overlay.splitlines() if line.rstrip().endswith(("place_not_in_data;", "without_sentence;"))]
    assert len(exits) == 2 and all("planned" not in line for line in exits)
    assert exits[0].strip().startswith("understand -.->") and exits[1].strip().startswith("explain -.->")
    assert "class place_not_in_data,without_sentence outcome" in overlay


def test_the_outcome_drawn_for_a_place_outside_the_data_is_the_word_the_agent_logs():
    import agent as ag

    assert ag.PLACE_OUTSIDE_THE_DATA == "place_not_in_data"
    assert f'place_not_in_data(["{ag.PLACE_OUTSIDE_THE_DATA}<br/>' in ad.agent_flow_mermaid(ad.agent_graph())


# --- a graph that changed must be noticed, not drawn wrong ---


def test_a_new_node_of_the_graph_with_no_label_is_an_error():
    with pytest.raises(ValueError, match="no label.*rerank"):
        ad.agent_flow_mermaid(FakeGraph((*REAL_NODES, "rerank")))


def test_a_label_for_a_node_the_graph_no_longer_has_is_an_error():
    with pytest.raises(ValueError, match="not in the graph.*route"):
        ad.agent_flow_mermaid(FakeGraph(("understand", "search", "explain")))


def test_a_planned_step_that_is_now_in_the_graph_is_an_error():
    # When e2 adds ask_user to the code, the overlay must stop calling it planned.
    with pytest.raises(ValueError, match="no longer planned.*ask_user"):
        ad.agent_flow_mermaid(FakeGraph((*REAL_NODES, "ask_user")))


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


def test_drawing_the_diagram_loads_neither_the_model_sdk_nor_the_embedding_model():
    import subprocess
    import sys
    from pathlib import Path

    heavy = "{'llm_client', 'google.genai', 'torch', 'sentence_transformers', 'embeddings'}"
    check = (
        "import sys, architecture_diagram as ad; ad.agent_flow_mermaid(ad.agent_graph()); "
        f"print(sorted({heavy} & set(sys.modules)))"
    )
    out = subprocess.run(
        [sys.executable, "-c", check], cwd=Path(__file__).parent.parent, capture_output=True, text=True, check=True
    )
    assert out.stdout.strip() == "[]"
