from collections import Counter
from typing import Literal

from pydantic import BaseModel, Field

from verstehen.graph.model import DerivedGraph, GraphView, derive_view, get_graph
from verstehen.store.graph import (
    GraphChain,
    GraphLedger,
    GraphNode,
    NotesSource,
    Position,
    SourcePlacement,
)
from verstehen.store.sessions import Session


class Cluster(BaseModel):
    id: str
    label: str | None
    members: list[str]


class GraphSnapshot(GraphView):
    propositions: list[GraphNode]
    chains: list[GraphChain] = Field(default_factory=list)
    sessions: dict[str, str]
    file_sources: dict[str, str]
    node_sessions: dict[str, list[str]]
    code_source_ids: list[str] = Field(default_factory=list)
    clusters: list[Cluster]
    positions: dict[str, Position]
    revision: int
    teach_sessions: int
    practice_sessions: int
    code_sessions: int
    chat_sessions: int = 0


class GraphTitles(BaseModel):
    """Every session's current title, for retitling a drawn graph without refetching it."""

    sessions: dict[str, str]


class GraphSessionEntry(BaseModel):
    id: str
    name: str
    kind: Literal["chat", "file"]
    created_at: str | None
    updated_at: str | None
    propositions: int


def source_title(session: Session) -> str:
    """How the graph names a session; a Code session's title is only its project folder."""
    return f"Code · {session.title}" if session.kind == "code" else session.title


def birth_session(node: GraphNode) -> str | None:
    return node.provenance[0].session_id if node.provenance else None


def birth_partition(graph: DerivedGraph) -> dict[str, list[str]]:
    members: dict[str, list[str]] = {}
    for node in graph.nodes:
        if (birth := birth_session(node)) is not None:
            members.setdefault(birth, []).append(node.id)
    return dict(
        sorted(
            ((id, sorted(ids)) for id, ids in members.items()),
            key=lambda pair: (-len(pair[1]), pair[0]),
        )
    )


def source_file_label(path: str) -> str:
    base = path.replace("\\", "/").split("/")[-1] or path
    return (base.rsplit(".", 1)[0] or base) if "." in base else base


def notes_label(source: NotesSource, placement: SourcePlacement | None) -> str:
    if placement and placement.name is not None:
        return placement.name
    return source_file_label(source.file_path)


def graph_snapshot(ledger: GraphLedger, sessions: list[Session]) -> GraphSnapshot:
    graph = get_graph(ledger)
    view = derive_view(graph)
    chats = {session.id: session for session in sessions}
    sources = {source.id: source for source in ledger.sources}
    ids = dict.fromkeys(
        p.session_id for row in [*view.nodes, *graph.chains] for p in row.provenance
    )
    titles = {id: source_title(chats[id]) for id in ids if id in chats}
    files = {
        id: sources[id].file_path for id in ids if id not in chats and id in sources
    }
    node_sessions = {}
    for node in view.nodes:
        visible = list(
            dict.fromkeys(
                p.session_id
                for p in node.provenance
                if p.session_id in titles or p.session_id in files
            )
        )
        if visible:
            node_sessions[node.id] = visible
    clusters = {
        id: Cluster(
            id=id,
            label=titles[id]
            if id in titles
            else notes_label(sources[id], ledger.organization.placements.get(id))
            if id in files
            else None,
            members=members,
        )
        for id, members in birth_partition(graph).items()
        if len(members) >= 3
    }
    births = {node.id: birth_session(node) for node in graph.nodes}
    live = set(births)
    for chain in graph.chains:
        if (
            len(chain.premises) < 2
            or chain.conclusion not in live
            or any(p not in live for p in chain.premises)
        ):
            continue
        counts = Counter(b for p in chain.premises if (b := births[p]) is not None)
        own = chain.provenance[0].session_id if chain.provenance else None
        top = max(counts.values(), default=0)
        winners = sorted(id for id, count in counts.items() if count == top)
        key = (
            winners[0]
            if len(winners) == 1
            else own or (winners[0] if winners else None)
        )
        if key in clusters:
            clusters[key].members.append(chain.id)
    for cluster in clusters.values():
        cluster.members.sort()
    kinds = Counter(session.kind for session in sessions)
    return GraphSnapshot(
        nodes=view.nodes,
        edges=view.edges,
        logical_edges=view.logical_edges,
        imp_links=view.imp_links,
        propositions=graph.nodes,
        chains=graph.chains,
        sessions=titles,
        file_sources=files,
        node_sessions=node_sessions,
        code_source_ids=[id for id in titles if chats[id].kind == "code"],
        clusters=list(clusters.values()),
        positions=ledger.positions,
        revision=ledger.revision,
        teach_sessions=kinds["teach"],
        practice_sessions=kinds["practice"],
        code_sessions=kinds["code"],
        chat_sessions=kinds["chat"],
    )


def graph_titles(sessions: list[Session]) -> GraphTitles:
    return GraphTitles(
        sessions={session.id: source_title(session) for session in sessions}
    )


def graph_session_index(
    ledger: GraphLedger, sessions: list[Session]
) -> list[GraphSessionEntry]:
    chats = {session.id: session for session in sessions}
    sources = {source.id: source for source in ledger.sources}
    entries = []
    for id, members in birth_partition(get_graph(ledger)).items():
        name, created, updated = id, None, None
        if chat := chats.get(id):
            name = source_title(chat)
            created, updated = chat.created_at.isoformat(), chat.updated_at.isoformat()
        elif source := sources.get(id):
            name, created, updated = (
                source.file_path,
                source.imported_at,
                source.imported_at,
            )
        entries.append(
            GraphSessionEntry(
                id=id,
                name=name,
                kind="chat" if chat else "file",
                created_at=created,
                updated_at=updated,
                propositions=len(members),
            )
        )
    entries.sort(key=lambda entry: entry.id)
    entries.sort(
        key=lambda entry: (entry.updated_at or "", entry.created_at or ""), reverse=True
    )
    return entries


def format_graph_sessions(
    ledger: GraphLedger, sessions: list[Session], *, auditor: bool = False
) -> str:
    entries = graph_session_index(ledger, sessions)
    if not entries:
        return "The knowledge graph is empty — no session has contributed propositions yet."
    lines = []
    for i, s in enumerate(entries):
        dates = (
            ""
            if auditor
            else f", born {s.created_at or 'unknown date'}"
            + (f", last active {s.updated_at}" if s.updated_at else "")
        )
        lines.append(
            f"{i + 1}. {s.name} ({s.kind}, {s.propositions} proposition{'' if s.propositions == 1 else 's'}{dates}) — id: {s.id}"
        )
    head = f"{len(entries)} session(s)" + (
        ":" if auditor else " in the knowledge graph, most recent first:"
    )
    return head + "\n" + "\n".join(lines)


def format_graph_propositions(
    ledger: GraphLedger, session: str, *, auditor: bool = False
) -> str:
    nodes = [
        node
        for node in sorted(get_graph(ledger).nodes, key=lambda n: n.id)
        if birth_session(node) == session
    ]
    if not nodes:
        return f'No propositions born in session "{session}". Call list_sessions for the current ids.'
    lines = [
        f"- {node.id} :: {node.name}\n  statement: {node.statement}"
        if auditor
        else f"- {node.name}"
        for node in nodes
    ]
    return (
        f"{len(nodes)} proposition(s) {'born in' if auditor else 'covered in'} this session:\n"
        + "\n".join(lines)
    )
