from collections.abc import Collection

from pydantic import BaseModel, ConfigDict, Field

from verstehen.store.graph import GraphChain, GraphLedger, GraphNode


def chain_key(chain: GraphChain) -> str:
    return "+".join(sorted(chain.premises)) + ">" + chain.conclusion


class DerivedGraph(BaseModel):
    nodes: list[GraphNode]
    chains: list[GraphChain]


class GraphEdge(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    from_: str = Field(alias="from")
    to: str


class ImplicationLink(BaseModel):
    id: str
    premises: list[str]
    conclusion: str


class GraphView(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge] = Field(default_factory=list)
    logical_edges: list[GraphEdge] = Field(default_factory=list)
    imp_links: list[ImplicationLink] = Field(default_factory=list)


def chain_groups(chains: list[GraphChain]) -> list[list[GraphChain]]:
    """Ledger chain rows grouped by chain_key in first-seen order; the first row's id wins."""
    groups: dict[str, list[GraphChain]] = {}
    for chain in chains:
        groups.setdefault(chain_key(chain), []).append(chain)
    return list(groups.values())


def get_graph(ledger: GraphLedger) -> DerivedGraph:
    nodes: dict[str, GraphNode] = {}
    for line in ledger.nodes:
        if line.id not in nodes:
            nodes[line.id] = line.model_copy(deep=True)
            continue
        node = nodes[line.id]
        for wording in [line.statement, *line.aliases]:
            if wording and wording not in node.aliases:
                node.aliases.append(wording)
        for point in line.provenance:
            if point not in node.provenance:
                node.provenance.append(point)
    chains = []
    for first, *rest in chain_groups(ledger.chains):
        chain = first.model_copy(deep=True)
        for point in (point for line in rest for point in line.provenance):
            if point not in chain.provenance:
                chain.provenance.append(point)
        chains.append(chain)
    return DerivedGraph(nodes=list(nodes.values()), chains=chains)


def nodes_and_chains(ledger: GraphLedger) -> tuple[list[GraphNode], list[GraphChain]]:
    derived = get_graph(ledger)
    return derived.nodes, derived.chains


def is_drawn(chain: GraphChain, node_ids: Collection[str]) -> bool:
    return chain.conclusion in node_ids and all(p in node_ids for p in chain.premises)


def is_implication(chain: GraphChain) -> bool:
    """A chain drawn through its own ⟹ node rather than as one direct edge."""
    return len(chain.premises) != 1


def view_node_ids(ledger: GraphLedger) -> set[str]:
    """The ids of every node derive_view(get_graph(ledger)) draws, without copying the graph."""
    node_ids = {node.id for node in ledger.nodes}
    implication_ids = {
        first.id
        for first, *_ in chain_groups(ledger.chains)
        if is_implication(first) and is_drawn(first, node_ids)
    }
    return node_ids | implication_ids


def derive_view(graph: DerivedGraph) -> GraphView:
    nodes = {node.id: node for node in graph.nodes}
    view = GraphView(nodes=list(graph.nodes))
    logical_seen: set[tuple[str, str]] = set()
    for chain in graph.chains:
        if not is_drawn(chain, nodes):
            continue
        for premise in chain.premises:
            if (premise, chain.conclusion) not in logical_seen:
                view.logical_edges.append(GraphEdge(from_=premise, to=chain.conclusion))
                logical_seen.add((premise, chain.conclusion))
        if not is_implication(chain):
            view.edges.append(GraphEdge(from_=chain.premises[0], to=chain.conclusion))
            continue
        statement = (
            ", ".join(nodes[p].name for p in sorted(chain.premises))
            + " → "
            + nodes[chain.conclusion].name
        )
        view.nodes.append(
            GraphNode(
                id=chain.id,
                name="⟹",
                statement=statement,
                created_at=chain.created_at,
                provenance=chain.provenance,
            )
        )
        view.imp_links.append(
            ImplicationLink(
                id=chain.id, premises=chain.premises, conclusion=chain.conclusion
            )
        )
        view.edges.extend(GraphEdge(from_=p, to=chain.id) for p in chain.premises)
        view.edges.append(GraphEdge(from_=chain.id, to=chain.conclusion))
    return view
