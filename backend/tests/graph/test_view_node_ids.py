import pytest

from verstehen.graph.model import derive_view, get_graph, view_node_ids
from verstehen.store.graph import GraphChain, GraphLedger, GraphNode


def node(id: str) -> GraphNode:
    return GraphNode(id=id, name=id.upper(), statement=f"{id} holds")


def chain(id: str, premises: list[str], conclusion: str) -> GraphChain:
    return GraphChain(id=id, premises=premises, conclusion=conclusion)


LEDGERS = {
    "empty": GraphLedger(),
    "nodes only": GraphLedger(nodes=[node("a"), node("b")]),
    "duplicate nodes and chains": GraphLedger(
        nodes=[node("a"), node("b"), node("c"), node("a")],
        chains=[
            chain("ab-c", ["a", "b"], "c"),
            chain("ab-c-again", ["a", "b"], "c"),
            chain("a-c", ["a"], "c"),
            chain("a-c-again", ["a"], "c"),
        ],
    ),
    "reordered premises keep the first id": GraphLedger(
        nodes=[node("a"), node("b"), node("c")],
        chains=[chain("first", ["b", "a"], "c"), chain("second", ["a", "b"], "c")],
    ),
    "missing endpoints": GraphLedger(
        nodes=[node("a"), node("b")],
        chains=[
            chain("missing-premise", ["a", "x"], "b"),
            chain("missing-conclusion", ["a", "b"], "y"),
            chain("missing-single", ["z"], "a"),
        ],
    ),
    "axiom chain with no premises": GraphLedger(
        nodes=[node("a")], chains=[chain("axiom", [], "a")]
    ),
}


@pytest.mark.parametrize("ledger", LEDGERS.values(), ids=LEDGERS.keys())
def test_view_node_ids_match_the_derived_view(ledger: GraphLedger) -> None:
    expected = {n.id for n in derive_view(get_graph(ledger)).nodes}
    assert view_node_ids(ledger) == expected


def test_view_node_ids_keep_the_first_chain_id_of_a_reordered_duplicate() -> None:
    ids = view_node_ids(LEDGERS["reordered premises keep the first id"])
    assert ids == {"a", "b", "c", "first"}
