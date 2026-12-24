from pydantic import BaseModel, Field

from verstehen.graph.model import get_graph
from verstehen.store.entries import MarkerEntry
from verstehen.store.graph import GraphStore
from verstehen.store.syllabi import SyllabusBlockLink

MAX_GRAPH_CONTEXT_PICKS = 64


class GraphContextPick(BaseModel):
    id: str
    name: str
    statement: str
    origins: list[str] | None = None


class StationLink(BaseModel):
    session_id: str
    station_id: str


class GraphContext(BaseModel):
    propositions: list[GraphContextPick] = Field(default_factory=list)
    chains: list[str] = Field(default_factory=list)
    station: StationLink | None = None
    syllabus_block: SyllabusBlockLink | None = None


async def graph_context_message(
    context: GraphContext, graph_store: GraphStore
) -> MarkerEntry:
    if not context.propositions and context.syllabus_block is not None:
        details = GraphContext(
            propositions=[],
            chains=[],
            station=context.station,
            syllabus_block=context.syllabus_block,
        )
        return MarkerEntry(
            marker_type="graph-context",
            content="[Session context] — started from a syllabus block.",
            details=details.model_dump(mode="json", exclude_none=True),
            display=False,
        )
    graph = get_graph(await graph_store.read())
    nodes = {n.id: n for n in graph.nodes}
    picks = context.propositions[:MAX_GRAPH_CONTEXT_PICKS]
    selected = {p.id for p in picks if p.id in nodes}
    included = [
        c
        for c in graph.chains
        if c.conclusion in selected and all(p in selected for p in c.premises)
    ]
    chained = {p for c in included for p in [*c.premises, c.conclusion]}
    chains = [
        (
            c.id,
            ", ".join(nodes[p].name for p in sorted(c.premises))
            + " → "
            + nodes[c.conclusion].name,
        )
        for c in included
    ]
    chains.extend((id, nodes[id].name + " (no premises)") for id in selected - chained)
    context = GraphContext(
        propositions=picks,
        chains=[text for _, text in sorted(chains)],
        station=context.station,
        syllabus_block=context.syllabus_block,
    )
    lines = [
        "[Session context] — picked from the learner's knowledge map when starting this session:",
        "",
        "Propositions (id — name: statement; the problem tool's target field uses these ids):",
    ]
    for pick in context.propositions:
        origins = f" (from {', '.join(pick.origins)})" if pick.origins else ""
        lines.append(f"- [{pick.id}] {pick.name}: {pick.statement}{origins}")
    if context.chains:
        lines.extend(
            [
                "",
                "Reasoning chains among them (premises → conclusion):",
                *(f"- {c}" for c in context.chains),
            ]
        )
    return MarkerEntry(
        marker_type="graph-context",
        content="\n".join(lines),
        details=context.model_dump(mode="json", exclude_none=True),
    )
