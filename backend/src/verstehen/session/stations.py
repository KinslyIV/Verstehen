import json
from collections import Counter
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, JsonValue

from verstehen.graph.model import get_graph
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    Entry,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.store.graph import GraphNode, GraphStore
from verstehen.store.sessions import Session, SessionsStore
from verstehen.teaching.phases import tagged_node_ids
from verstehen.teaching.plan.history import current_plan, is_successful_plan_init
from verstehen.teaching.plan.tree import PlanTree
from verstehen.teaching.practice.healing import resolve_target_id
from verstehen.teaching.practice.schemas import (
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
)

StationStatus = Literal["upcoming", "ready", "in_progress", "completed"]
SOLVED_OUTCOMES = ("solved", "solvedWithHints")
ATTEMPTED_OUTCOMES = ("movedOn", "surrendered")


class StationIdea(BaseModel):
    id: str
    name: str
    statement: str
    solved: int


class Station(BaseModel):
    id: str
    title: str
    summary: str | None
    status: StationStatus
    ideas: list[StationIdea]
    resume_session_id: str | None


class StationPlan(BaseModel):
    session_id: str
    title: str
    stations: list[Station]
    not_placed: list[StationIdea]


class PlannedLesson(BaseModel):
    session_id: str
    title: str


class PlannedLessons(BaseModel):
    lessons: list[PlannedLesson]


def stations_in_order(tree: PlanTree) -> list[str]:
    """Plan node ids with every prerequisite before the nodes that need it, else in plan order."""
    needs = {
        node.id: {e.from_id for e in tree.edges if e.to == node.id}
        for node in tree.nodes
    }
    ordered: list[str] = []
    remaining = [node.id for node in tree.nodes]
    while remaining:
        ready = next((i for i in remaining if needs[i] <= set(ordered)), remaining[0])
        ordered.append(ready)
        remaining.remove(ready)
    return ordered


def placed_stations(entries: Sequence[Entry], tree: PlanTree) -> dict[str, str]:
    """Map each teacher message that places an idea to its station; see the plan's rules 1-4."""
    plan_ids = {node.id for node in tree.nodes}
    tags = [[t for t in tagged_node_ids(e) if t in plan_ids] for e in entries]
    first_plan = next(
        (i for i, e in enumerate(entries) if is_successful_plan_init(e)), -1
    )
    next_tag: list[str | None] = [None] * len(entries)
    following = None
    for i in reversed(range(len(entries))):
        next_tag[i] = following
        following = tags[i][0] if tags[i] else following
    placed: dict[str, str] = {}
    previous = None
    for i, entry in enumerate(entries):
        if isinstance(entry, AssistantEntry):
            if tags[i]:
                placed[entry.entry_id] = tags[i][0]
            elif i > first_plan and (station := next_tag[i] or previous):
                placed[entry.entry_id] = station
        previous = tags[i][-1] if tags[i] else previous
    return placed


def _arguments(call: ToolCallPart) -> dict[str, JsonValue]:
    raw = call.arguments
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    return raw if isinstance(raw, dict) else {}


def practice_outcomes(
    entries: Sequence[Entry], nodes: Sequence[GraphNode]
) -> tuple[Counter[str], set[str]]:
    """Solved counts and attempted ideas of one practice session, from its deciding entries."""
    calls: dict[str, ToolCallPart] = {}
    targets: list[str] = []
    solved: Counter[str] = Counter()
    attempted: set[str] = set()
    for entry in entries:
        if isinstance(entry, MarkerEntry) and entry.marker_type == "problem-dismissed":
            targets = []
        elif isinstance(entry, AssistantEntry):
            calls.update(
                {p.tool_call_id: p for p in entry.parts if isinstance(p, ToolCallPart)}
            )
        elif isinstance(entry, ToolResultEntry) and not entry.is_error:
            call = calls.get(entry.tool_call_id)
            if call is None:
                continue
            arguments = _arguments(call)
            if call.tool_name == PRACTICE_PROBLEM_TOOL:
                named = arguments.get("target")
                resolved = (
                    (resolve_target_id(t, nodes) for t in named if isinstance(t, str))
                    if isinstance(named, list)
                    else ()
                )
                targets = list(dict.fromkeys(t for t in resolved if t))
            elif call.tool_name == PRACTICE_CONCLUDE_TOOL:
                outcome = arguments.get("outcome")
                if outcome in SOLVED_OUTCOMES:
                    solved.update(targets)
                elif outcome in ATTEMPTED_OUTCOMES:
                    attempted.update(targets)
                targets = []
    return solved, attempted


def linked_station(entries: Sequence[Entry]) -> tuple[str, str] | None:
    """The (teaching session, station) a practice session's graph-context marker links to."""
    for entry in entries:
        if (
            isinstance(entry, MarkerEntry)
            and entry.marker_type == "graph-context"
            and isinstance(entry.details, dict)
            and isinstance(link := entry.details.get("station"), dict)
            and isinstance(session_id := link.get("session_id"), str)
            and isinstance(station_id := link.get("station_id"), str)
        ):
            return session_id, station_id
    return None


def station_status(
    ideas: Sequence[StationIdea], attempted: set[str], linked: bool
) -> StationStatus:
    if not ideas:
        return "upcoming"
    if all(idea.solved for idea in ideas):
        return "completed"
    if linked or any(idea.solved or idea.id in attempted for idea in ideas):
        return "in_progress"
    return "ready"


class StationService:
    """Derive each lesson plan's stations on read from entries, graph provenance, and practice sessions."""

    def __init__(
        self,
        sessions_store: SessionsStore,
        entries_store: EntriesStore,
        graph_store: GraphStore,
    ):
        self.sessions_store = sessions_store
        self.entries_store = entries_store
        self.graph_store = graph_store

    async def lessons(self) -> PlannedLessons:
        planned = await self.entries_store.planned_session_ids()
        return PlannedLessons(
            lessons=[
                PlannedLesson(session_id=s.id, title=s.title)
                for s in await self.sessions_store.list()
                if s.kind == "teach" and s.id in planned
            ]
        )

    async def plan(self, session_id: str) -> StationPlan | None:
        """The session's stations, or None when it is missing, not a lesson, or has no plan."""
        session = await self.sessions_store.get(session_id)
        if session is None or session.kind != "teach":
            return None
        entries = await self.entries_store.list(session_id)
        tree = current_plan(entries)
        if tree is None:
            return None
        nodes = get_graph(await self.graph_store.read()).nodes
        solved, attempted, links = await self._practice(nodes)
        placed = placed_stations(entries, tree)
        ideas: dict[str | None, list[StationIdea]] = {}
        for node in nodes:
            points = [p for p in node.provenance if p.session_id == session_id]
            if not points:
                continue
            station = next(
                (placed[p.message_id] for p in points if p.message_id in placed), None
            )
            ideas.setdefault(station, []).append(
                StationIdea(
                    id=node.id,
                    name=node.name,
                    statement=node.statement,
                    solved=solved[node.id],
                )
            )
        by_id = {node.id: node for node in tree.nodes}
        stations = []
        for station_id in stations_in_order(tree):
            station_ideas = ideas.get(station_id, [])
            linked = links.get((session_id, station_id), [])
            status = station_status(station_ideas, attempted, bool(linked))
            stations.append(
                Station(
                    id=station_id,
                    title=by_id[station_id].title,
                    summary=by_id[station_id].summary,
                    status=status,
                    ideas=station_ideas,
                    resume_session_id=linked[0].id
                    if status == "in_progress" and linked
                    else None,
                )
            )
        return StationPlan(
            session_id=session_id,
            title=session.title,
            stations=stations,
            not_placed=ideas.get(None, []),
        )

    async def _practice(
        self, nodes: Sequence[GraphNode]
    ) -> tuple[Counter[str], set[str], dict[tuple[str, str], list[Session]]]:
        """Solved counts and attempted ideas over all Practice sessions, and each station's linked sessions (newest first)."""
        sessions = [s for s in await self.sessions_store.list() if s.kind == "practice"]
        deciding = await self.entries_store.deciding_entries(
            [s.id for s in sessions], (PRACTICE_PROBLEM_TOOL, PRACTICE_CONCLUDE_TOOL)
        )
        solved: Counter[str] = Counter()
        attempted: set[str] = set()
        links: dict[tuple[str, str], list[Session]] = {}
        for session in sessions:
            entries = deciding.get(session.id, [])
            session_solved, session_attempted = practice_outcomes(entries, nodes)
            solved.update(session_solved)
            attempted |= session_attempted
            if (link := linked_station(entries)) is not None:
                links.setdefault(link, []).append(session)
        return solved, attempted, links
