import pytest
from pydantic import TypeAdapter

from verstehen.graph.model import get_graph
from verstehen.graph.proposals import build_graph_proposal, validate_changes
from verstehen.graph.writing import (
    AddIdea,
    EditIdea,
    GraphChange,
    MergeIdeas,
    add_chain,
    add_idea,
    apply_change,
    edit_idea,
    merge_ideas,
)
from verstehen.store.graph import (
    GraphChain,
    GraphLedger,
    GraphNode,
    Position,
    ProvenancePoint,
)

CHANGE = TypeAdapter(GraphChange)


def ledger():
    return GraphLedger(
        nodes=[
            GraphNode(
                id="n_a",
                name="A",
                statement="First",
                provenance=[ProvenancePoint(session_id="lesson")],
            ),
            GraphNode(
                id="n_b",
                name="B",
                statement="Second",
                aliases=["Other wording"],
                provenance=[ProvenancePoint(session_id="notes")],
            ),
            GraphNode(id="n_c", name="C", statement="Third"),
        ],
        chains=[GraphChain(id="arg_one", premises=["n_a"], conclusion="n_b")],
    )


def test_added_ideas_and_chains_use_chat_provenance_without_coverage_or_checkpoints():
    graph = ledger()
    node_id = add_idea(
        graph, AddIdea(kind="add_idea", id="p1", name="D", statement="Fourth"), "chat"
    )
    chain_id = add_chain(graph, ["n_c"], node_id, "chat")
    assert node_id.startswith("n_") and chain_id.startswith("arg_")
    assert graph.nodes[-1].provenance == [ProvenancePoint(session_id="chat")]
    assert graph.chains[-1].provenance == [ProvenancePoint(session_id="chat")]
    assert not graph.coverage and not graph.checkpoints


def test_edit_changes_identity_in_place_without_retaining_its_old_statement():
    graph = ledger()
    link = graph.nodes[0].model_copy(deep=True)
    link.aliases = ["First", "Additional"]
    graph.nodes.append(link)
    edit_idea(
        graph,
        EditIdea(
            kind="edit_idea", node_id="n_a", name="Renamed", statement="New truth"
        ),
    )
    assert graph.nodes[0].name == "Renamed"
    assert graph.nodes[0].provenance[0].session_id == "lesson"
    assert len(graph.nodes) == 4
    node = get_graph(graph).nodes[0]
    assert node.statement == "New truth" and "First" not in node.aliases
    assert "Additional" in node.aliases


def test_delete_idea_removes_its_chains_and_positions():
    graph = ledger()
    graph.positions = {"n_a": Position(x=1, y=2), "arg_one": Position(x=3, y=4)}
    apply_change(
        graph,
        CHANGE.validate_python({"kind": "delete_idea", "node_id": "n_a"}),
        "chat",
        {},
    )
    assert not graph.chains and not graph.positions
    assert [n.id for n in graph.nodes] == ["n_b", "n_c"]


def test_delete_chain_keeps_ideas():
    graph = ledger()
    apply_change(
        graph,
        CHANGE.validate_python({"kind": "delete_chain", "chain_id": "arg_one"}),
        "chat",
        {},
    )
    assert len(graph.nodes) == 3 and not graph.chains


def test_merge_keeps_identity_and_provenance_rewrites_chains_and_cleans_positions():
    graph = ledger()
    graph.chains.extend(
        [
            GraphChain(id="arg_two", premises=["n_b", "n_c"], conclusion="n_a"),
            GraphChain(
                id="arg_three",
                premises=["n_c"],
                conclusion="n_a",
                provenance=[ProvenancePoint(session_id="third")],
            ),
        ]
    )
    graph.positions = {
        "n_b": Position(x=1, y=2),
        "arg_one": Position(x=3, y=4),
        "arg_two": Position(x=3, y=4),
    }
    dropped = merge_ideas(
        graph, MergeIdeas(kind="merge_ideas", keep_id="n_a", merge_ids=["n_b"])
    )
    assert set(dropped) == {"arg_one", "arg_two"}
    assert [c.id for c in graph.chains] == ["arg_three"]
    assert graph.chains[0].premises == ["n_c"] and graph.chains[0].conclusion == "n_a"
    assert graph.chains[0].provenance[0].session_id == "third"
    assert not graph.positions
    node = get_graph(graph).nodes[0]
    assert node.name == "A" and node.statement == "First"
    assert "Second" in node.aliases and "Other wording" in node.aliases
    assert [p.session_id for p in node.provenance] == ["lesson", "notes"]


def test_redundant_chain_is_refused_without_simplifying_the_existing_graph():
    graph = ledger()
    before = graph.model_copy(deep=True)
    with pytest.raises(ValueError, match="redundant"):
        add_chain(graph, ["n_a", "n_c"], "n_b", "chat")
    assert graph == before


@pytest.mark.parametrize(
    "items",
    [
        [
            {"kind": "edit_idea", "node_id": "n_a", "name": "New"},
            {"kind": "delete_idea", "node_id": "n_a"},
        ],
        [
            {"kind": "merge_ideas", "keep_id": "n_a", "merge_ids": ["n_b"]},
            {"kind": "add_chain", "premises": ["n_b"], "conclusion": "n_c"},
        ],
        [
            {"kind": "add_idea", "id": "p1", "name": "", "statement": ""},
            {"kind": "delete_idea", "node_id": "n_missing"},
        ],
    ],
)
def test_conflicting_or_invalid_items_refuse_the_whole_proposal(items):
    with pytest.raises(ValueError, match="Nothing was proposed"):
        validate_changes(ledger(), [CHANGE.validate_python(i) for i in items])


def test_preview_lists_destructive_chains_and_local_dependencies_and_duplicate_wording():
    graph = ledger()
    before = graph.model_copy(deep=True)
    proposal = build_graph_proposal(
        graph,
        [
            AddIdea(kind="add_idea", id="p1", name="Equivalent", statement="Wording"),
            CHANGE.validate_python(
                {"kind": "add_chain", "premises": ["p1"], "conclusion": "n_c"}
            ),
            CHANGE.validate_python({"kind": "delete_idea", "node_id": "n_b"}),
        ],
        "Review",
        {"p1": "n_a"},
    )
    assert proposal.items[0].preview.match is not None
    assert "Already in your graph as A" in proposal.items[0].preview.match
    assert proposal.items[1].dependencies == ["item-1"]
    assert "First" in proposal.items[2].preview.dropped_chains[0]
    assert proposal.items[2].preview.warning == "This cannot be undone."
    assert graph == before


def test_chat_sources_keep_their_titles_births_and_source_directory_entries():
    from verstehen.graph.organization import known_source_ids, source_directory
    from verstehen.graph.snapshot import format_graph_sessions, graph_snapshot
    from verstehen.store.sessions import Session

    graph = GraphLedger()
    session = Session(id="chat", title="Graph conversation", kind="chat")
    for i in range(3):
        add_idea(
            graph,
            AddIdea(
                kind="add_idea",
                id=f"p{i + 1}",
                name=f"Idea {i}",
                statement=f"Truth {i}",
            ),
            session.id,
        )
    snapshot = graph_snapshot(graph, [session])
    assert snapshot.clusters[0].label == "Graph conversation"
    assert snapshot.sessions == {"chat": "Graph conversation"}
    assert snapshot.chat_sessions == 1
    assert source_directory(graph, [session]).sources[0].session_kind == "chat"
    assert "chat" in known_source_ids(graph, set())
    assert "Graph conversation" in format_graph_sessions(graph, [session])


def test_chain_only_chat_provenance_remains_a_known_missing_source():
    from verstehen.graph.organization import known_source_ids, source_directory

    graph = ledger()
    graph.chains[0].provenance = [ProvenancePoint(session_id="deleted-chat")]
    assert "deleted-chat" in known_source_ids(graph, set())
    source = next(
        s for s in source_directory(graph, []).sources if s.id == "deleted-chat"
    )
    assert source.kind == "missing"


def test_a_chain_made_duplicate_by_a_merge_on_the_same_card_refuses_the_whole_card():
    graph = ledger()
    changes = [
        CHANGE.validate_python(
            {"kind": "add_chain", "premises": ["n_a"], "conclusion": "n_c"}
        ),
        MergeIdeas(kind="merge_ideas", keep_id="n_c", merge_ids=["n_b"]),
    ]
    with pytest.raises(ValueError, match="conflict when combined"):
        build_graph_proposal(graph, changes, "Review", {})


def test_merging_a_premise_into_its_conclusion_never_invents_a_shorter_chain():
    graph = ledger()
    graph.chains = [
        GraphChain(id="arg_both", premises=["n_a", "n_c"], conclusion="n_b")
    ]
    dropped = merge_ideas(
        graph, MergeIdeas(kind="merge_ideas", keep_id="n_a", merge_ids=["n_b"])
    )
    assert dropped == ["arg_both"] and not graph.chains


def test_merges_that_only_together_remove_a_chain_refuse_the_card():
    graph = ledger()
    graph.nodes.append(GraphNode(id="n_d", name="D", statement="Fourth"))
    graph.chains = [
        GraphChain(id="arg_one", premises=["n_a"], conclusion="n_c"),
        GraphChain(id="arg_two", premises=["n_b"], conclusion="n_d"),
    ]
    changes: list[GraphChange] = [
        MergeIdeas(kind="merge_ideas", keep_id="n_a", merge_ids=["n_b"]),
        MergeIdeas(kind="merge_ideas", keep_id="n_c", merge_ids=["n_d"]),
    ]
    with pytest.raises(ValueError, match="separate cards"):
        build_graph_proposal(graph, changes, "Review", {})


def test_previewing_edits_merges_and_additions_never_changes_the_ledger():
    graph = ledger()
    link = graph.nodes[2].model_copy(deep=True)
    link.aliases = ["Third", "Kept"]
    graph.nodes.append(link)
    graph.positions = {"n_b": Position(x=1, y=2), "arg_one": Position(x=3, y=4)}
    before = graph.model_copy(deep=True)
    changes: list[GraphChange] = [
        EditIdea(kind="edit_idea", node_id="n_c", name="C2", statement="Changed"),
        MergeIdeas(kind="merge_ideas", keep_id="n_a", merge_ids=["n_b"]),
        AddIdea(kind="add_idea", id="p1", name="D", statement="Fourth"),
        CHANGE.validate_python(
            {"kind": "add_chain", "premises": ["p1"], "conclusion": "n_c"}
        ),
    ]
    validate_changes(graph, changes)
    proposal = build_graph_proposal(graph, changes, "Review", {})
    assert proposal.items[0].preview.after == ["C2: Changed"]
    assert proposal.items[1].preview.dropped_chains
    assert graph == before
