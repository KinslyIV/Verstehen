import json
from collections.abc import Sequence
from datetime import datetime
from typing import Literal, get_args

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
    MissClass,
    ProblemMode,
    Rung,
)

StationStatus = Literal["upcoming", "ready", "in_progress", "completed"]
ConcludedOutcome = Literal["solved", "solvedWithHints", "movedOn", "surrendered"]
SOLVED_OUTCOMES = ("solved", "solvedWithHints")
ATTEMPTED_OUTCOMES = ("movedOn", "surrendered")


class ModeCounts(BaseModel):
    recall: int
    discrimination: int
    composition: int


class StationIdea(BaseModel):
    id: str
    name: str
    statement: str
    solved: int
    modes: ModeCounts
    independent: int
    with_hints: int
    last_practiced: datetime | None


class Station(BaseModel):
    id: str
    title: str
    summary: str | None
    status: StationStatus
    ideas: list[StationIdea]
    resume_session_id: str | None
    problems: int
    last_practiced: datetime | None


class PracticeAttempt(BaseModel):
    """One concluded practice problem; `problem_entry_id` is the teacher message that posed it."""

    session_id: str
    problem_entry_id: str
    concluded_at: datetime
    mode: ProblemMode | None
    outcome: ConcludedOutcome
    rung: Rung | None
    miss_class: MissClass | None
    targets: list[str]


class StationPlan(BaseModel):
    session_id: str
    title: str
    folder_id: str | None
    stations: list[Station]
    not_placed: list[StationIdea]
    attempts: list[PracticeAttempt]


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


def _choice[T](value: JsonValue, allowed: tuple[T, ...]) -> T | None:
    return next((a for a in allowed if a == value), None)


def practice_attempts(
    session_id: str, entries: Sequence[Entry], nodes: Sequence[GraphNode]
) -> list[PracticeAttempt]:
    """The concluded problems of one practice session, from its deciding entries; dismissed and voided ones are left out."""
    calls: dict[str, tuple[str, ToolCallPart]] = {}
    posed: tuple[str, dict[str, JsonValue], list[str]] | None = None
    attempts: list[PracticeAttempt] = []
    for entry in entries:
        if isinstance(entry, MarkerEntry) and entry.marker_type == "problem-dismissed":
            posed = None
        elif isinstance(entry, AssistantEntry):
            calls.update(
                {
                    p.tool_call_id: (entry.entry_id, p)
                    for p in entry.parts
                    if isinstance(p, ToolCallPart)
                }
            )
        elif isinstance(entry, ToolResultEntry) and not entry.is_error:
            if (found := calls.get(entry.tool_call_id)) is None:
                continue
            message_id, call = found
            arguments = _arguments(call)
            if call.tool_name == PRACTICE_PROBLEM_TOOL:
                named = arguments.get("target")
                resolved = (
                    (resolve_target_id(t, nodes) for t in named if isinstance(t, str))
                    if isinstance(named, list)
                    else ()
                )
                targets = list(dict.fromkeys(t for t in resolved if t))
                posed = (message_id, arguments, targets)
            elif call.tool_name == PRACTICE_CONCLUDE_TOOL:
                outcome = _choice(arguments.get("outcome"), get_args(ConcludedOutcome))
                if posed is not None and outcome is not None:
                    problem_entry_id, problem, targets = posed
                    attempts.append(
                        PracticeAttempt(
                            session_id=session_id,
                            problem_entry_id=problem_entry_id,
                            concluded_at=entry.created_at,
                            mode=_choice(problem.get("mode"), get_args(ProblemMode)),
                            outcome=outcome,
                            rung=_choice(arguments.get("rung"), get_args(Rung)),
                            miss_class=_choice(
                                arguments.get("missClass"), get_args(MissClass)
                            ),
                            targets=targets,
                        )
                    )
                posed = None
    return attempts


def idea_practice(idea: StationIdea, attempts: Sequence[PracticeAttempt]) -> None:
    """Fill the idea's counts and last practice from the attempts that target it."""
    for attempt in attempts:
        if idea.id not in attempt.targets:
            continue
        if attempt.mode is not None:
            setattr(idea.modes, attempt.mode, getattr(idea.modes, attempt.mode) + 1)
        idea.independent += attempt.outcome == "solved"
        idea.with_hints += attempt.outcome == "solvedWithHints"
        idea.solved += attempt.outcome in SOLVED_OUTCOMES
        if idea.last_practiced is None or attempt.concluded_at > idea.last_practiced:
            idea.last_practiced = attempt.concluded_at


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


def station_status(ideas: Sequence[StationIdea], linked: bool) -> StationStatus:
    if not ideas:
        return "upcoming"
    if all(idea.solved for idea in ideas):
        return "completed"
    if linked or any(idea.last_practiced is not None for idea in ideas):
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
        ledger = await self.graph_store.read()
        nodes = get_graph(ledger).nodes
        attempts, links = await self._practice(nodes)
        placed = placed_stations(entries, tree)
        ideas: dict[str | None, list[StationIdea]] = {}
        for node in nodes:
            points = [p for p in node.provenance if p.session_id == session_id]
            if not points:
                continue
            station = next(
                (placed[p.message_id] for p in points if p.message_id in placed), None
            )
            idea = StationIdea(
                id=node.id,
                name=node.name,
                statement=node.statement,
                solved=0,
                modes=ModeCounts(recall=0, discrimination=0, composition=0),
                independent=0,
                with_hints=0,
                last_practiced=None,
            )
            idea_practice(idea, attempts)
            ideas.setdefault(station, []).append(idea)
        by_id = {node.id: node for node in tree.nodes}
        stations = []
        for station_id in stations_in_order(tree):
            station_ideas = ideas.get(station_id, [])
            linked = links.get((session_id, station_id), [])
            status = station_status(station_ideas, bool(linked))
            idea_ids = {idea.id for idea in station_ideas}
            practiced = [a for a in attempts if idea_ids.intersection(a.targets)]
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
                    problems=len(practiced),
                    last_practiced=max(
                        (a.concluded_at for a in practiced), default=None
                    ),
                )
            )
        shown = {idea.id for group in ideas.values() for idea in group}
        placement = ledger.organization.placements.get(session_id)
        return StationPlan(
            session_id=session_id,
            title=session.title,
            folder_id=placement.folder_id if placement else None,
            stations=stations,
            not_placed=ideas.get(None, []),
            attempts=sorted(
                (a for a in attempts if shown.intersection(a.targets)),
                key=lambda a: a.concluded_at,
                reverse=True,
            ),
        )

    async def _practice(
        self, nodes: Sequence[GraphNode]
    ) -> tuple[list[PracticeAttempt], dict[tuple[str, str], list[Session]]]:
        """Concluded attempts over all Practice sessions, and each station's linked sessions (newest first)."""
        sessions = [s for s in await self.sessions_store.list() if s.kind == "practice"]
        deciding = await self.entries_store.deciding_entries(
            [s.id for s in sessions], (PRACTICE_PROBLEM_TOOL, PRACTICE_CONCLUDE_TOOL)
        )
        attempts: list[PracticeAttempt] = []
        links: dict[tuple[str, str], list[Session]] = {}
        for session in sessions:
            entries = deciding.get(session.id, [])
            attempts += practice_attempts(session.id, entries, nodes)
            if (link := linked_station(entries)) is not None:
                links.setdefault(link, []).append(session)
        return attempts, links
