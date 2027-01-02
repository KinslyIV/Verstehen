import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from hashlib import sha256
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from pydantic_ai import Agent, Tool

from verstehen.graph.context import (
    MAX_GRAPH_CONTEXT_PICKS,
    GraphContext,
    GraphContextPick,
)
from verstehen.graph.extraction_service import (
    ExtractionService,
    format_extraction_error,
)
from verstehen.graph.model import get_graph
from verstehen.providers.policy import ProviderPolicy, RequestPurpose
from verstehen.providers.resolve import ResolutionError, ResolverService
from verstehen.providers.usage import UsageModel
from verstehen.session.events import Notification, Notifications
from verstehen.session.results import Refused
from verstehen.session.sessions import SessionService
from verstehen.store.entries import Entry, MarkerEntry
from verstehen.store.graph import (
    GraphLedger,
    GraphStore,
    SourceOrganization,
    read_ledger,
)
from verstehen.store.sessions import Session, SessionKind, SessionsStore
from verstehen.store.syllabi import (
    BlockCoverage,
    BlockPriority,
    BlockStatus,
    CoverageReport,
    CoverageStatus,
    FolderSyllabus,
    ObjectiveCoverage,
    SyllabiStore,
    SyllabusBlock,
    SyllabusBlockLink,
    TeachingStyle,
    merge_syllabus_proposal,
    syllabus_structure_fingerprint,
    topological_order,
)
from verstehen.store.usage import UsageStore
from verstehen.teaching.chat.knowledge_tools import folder_paths, folder_subtree
from verstehen.teaching.chat.syllabus_tools import SyllabusProposal
from verstehen.teaching.tool_schema import TeachingToolSchema

logger = logging.getLogger(__name__)

MARK_SYLLABUS_BLOCK_DONE_TOOL = "mark_syllabus_block_done"
COVERAGE_SYSTEM_PROMPT = (
    "You check how well a learner's Knowledge Graph concepts cover a course syllabus. "
    "For each syllabus block and each listed objective, classify status as 'covered', "
    "'partial', or 'missing' based strictly on the provided concepts, with a concise "
    "one-line reason citing relevant concept names when present. Do not invent concepts. "
    "Return every listed objective of a block, identified by its number."
)


class ResolvedConcept(BaseModel):
    id: str
    name: str
    statement: str
    source: Literal["manual", "session"]


class ResolvedSession(BaseModel):
    id: str
    title: str
    kind: SessionKind
    updated_at: datetime


class SyllabusBlockView(SyllabusBlock):
    derived_concept_ids: list[str] = Field(default_factory=list)
    resolved_concepts: list[ResolvedConcept] = Field(default_factory=list)
    resolved_sessions: list[ResolvedSession] = Field(default_factory=list)


class FolderSyllabusView(BaseModel):
    folder_id: str
    folder_name: str
    title: str
    description: str | None = None
    exam_date: str | None = None
    teaching_style: TeachingStyle = "first_principles"
    blocks: list[SyllabusBlockView] = Field(default_factory=list)
    coverage: CoverageReport | None = None
    coverage_stale: bool = False
    updated_at: str


class SyllabusList(BaseModel):
    folder_ids: list[str]


class SyllabusSaveInput(BaseModel):
    title: str | None = None
    description: str | None = None
    exam_date: str | None = None
    teaching_style: TeachingStyle = "first_principles"
    blocks: list[SyllabusBlock] = Field(default_factory=list)


class SyllabusBlockPatch(BaseModel):
    title: str | None = None
    sources: str | None = None
    priority: BlockPriority | None = None
    target_date: str | None = None
    notes: str | None = None
    objectives: list[str] | None = None
    optional: bool | None = None
    depends_on: list[str] | None = None
    status: BlockStatus | None = None
    session_ids: list[str] | None = None
    concept_ids: list[str] | None = None
    link_session_id: str | None = None
    unlink_session_id: str | None = None
    link_concept_id: str | None = None
    unlink_concept_id: str | None = None


class SyllabusLaunchInput(BaseModel):
    kind: Literal["teach", "practice"] = "teach"
    objective: str | None = None


class SyllabusLaunchResult(BaseModel):
    session_id: str
    title: str
    kind: Literal["teach", "practice"]
    opening_prompt: str
    syllabus: FolderSyllabusView
    coverage_warning: str | None = None


class SyllabusBlockEvidence(BaseModel):
    title: str
    coverage: BlockCoverage | None = None
    coverage_stale: bool = False
    sessions: list[ResolvedSession] = Field(default_factory=list)


class SyllabusBlockBrief(BaseModel):
    folder_id: str
    folder_name: str
    block_id: str
    title: str
    sources: str | None = None
    objectives: list[str] = Field(default_factory=list)
    notes: str | None = None
    status: BlockStatus = "not_started"
    teaching_style: TeachingStyle = "first_principles"
    original_objective: str | None = None
    evidence: list[SyllabusBlockEvidence] = Field(default_factory=list)


class _DraftObjectiveCoverage(BaseModel):
    number: int
    status: CoverageStatus
    reason: str


class _DraftBlockCoverage(BaseModel):
    block_id: str
    status: CoverageStatus
    reason: str
    objectives: list[_DraftObjectiveCoverage] = Field(default_factory=list)


class _CoverageDraft(BaseModel):
    blocks: list[_DraftBlockCoverage] = Field(default_factory=list)


_COVERAGE_RETRY_WARNING = "Coverage could not be checked. Try Check coverage again."


def linked_syllabus_block(entries: Sequence[Entry]) -> SyllabusBlockLink | None:
    """The (folder, block) linked by a session's opening graph-context marker."""
    for entry in entries:
        if (
            isinstance(entry, MarkerEntry)
            and entry.marker_type == "graph-context"
            and isinstance(entry.details, dict)
            and isinstance(link := entry.details.get("syllabus_block"), dict)
            and isinstance(folder_id := link.get("folder_id"), str)
            and isinstance(block_id := link.get("block_id"), str)
            and folder_id
            and block_id
        ):
            objective = link.get("objective")
            return SyllabusBlockLink(
                folder_id=folder_id,
                block_id=block_id,
                objective=objective if isinstance(objective, str) else None,
            )
    return None


def can_mark_syllabus_block_done(role: str, objective: str | None) -> bool:
    return objective is None and role in ("teacher", "practice")


def syllabus_block_instructions(
    brief: SyllabusBlockBrief | None,
    *,
    can_mark_done: bool = True,
    include_style: bool = True,
    has_session_tools: bool = False,
) -> str:
    """Compact prompt section describing the syllabus block this session teaches or practices."""
    if brief is None:
        return ""
    mode_note = (
        " (mode: problem-first / exam prep)"
        if include_style and brief.teaching_style == "problem_first"
        else ""
    )
    lines = [
        "\n\n---\n\n## Syllabus block",
        f"This session is linked to **{brief.title}** in folder **{brief.folder_name}** (status: `{brief.status}`){mode_note}.",
    ]
    if brief.sources:
        lines.append(f"Sources: {brief.sources}")
    if brief.original_objective is not None:
        lines.extend(
            [
                f"Selected objective: {brief.original_objective}",
                "Keep the lesson focused on the selected objective. Revisit only "
                "the prerequisites needed for it. Other objectives are background.",
            ]
        )
    objectives = [obj for obj in brief.objectives if obj != brief.original_objective]
    if objectives:
        lines.append(
            "Background objectives:" if brief.original_objective else "Objectives:"
        )
        lines.extend(f"- {obj}" for obj in objectives)
    if brief.notes:
        lines.append(f"Notes: {brief.notes}")
    lines.extend(_syllabus_evidence_lines(brief.evidence, has_session_tools))
    if can_mark_done:
        lines.append(
            "When the learner has clearly completed this block's objectives, call "
            f"`{MARK_SYLLABUS_BLOCK_DONE_TOOL}` once to mark the block done."
        )
    return "\n".join(lines)


def _syllabus_evidence_lines(
    evidence: Sequence[SyllabusBlockEvidence], has_session_tools: bool
) -> list[str]:
    if not evidence:
        return []
    lines = [
        "### Earlier work",
        "Coverage describes material addressed. Use it and the available graph context "
        "to decide what to verify. Judge understanding from the learner's reasoning and attempts.",
    ]
    if has_session_tools and any(item.sessions for item in evidence):
        lines.append(
            "Use `query_sessions` or `grep_sessions` to inspect relevant attempts "
            "in the linked sessions below."
        )
    for index, item in enumerate(evidence):
        scope = "Current block" if index == 0 else "Direct prerequisite"
        lines.append(f"- {scope}: {item.title}")
        if item.coverage is None:
            lines.append("  - No coverage report.")
        else:
            coverage = item.coverage
            stale = " (outdated)" if item.coverage_stale else ""
            lines.append(f"  - Coverage{stale}: {coverage.status} — {coverage.reason}")
            lines.extend(
                f"    - {row.objective}: {row.status} — {row.reason}"
                for row in coverage.objectives
            )
        lines.extend(
            f"  - Earlier {session.kind} session [{session.id}]: {session.title}"
            for session in item.sessions
        )
    return lines


def mark_syllabus_block_done_tool(
    on_done: Callable[[], Awaitable[str]],
) -> Tool[None]:
    async def mark_syllabus_block_done() -> str:
        return await on_done()

    return Tool(
        mark_syllabus_block_done,
        name=MARK_SYLLABUS_BLOCK_DONE_TOOL,
        description=(
            "Mark the syllabus block linked to this session as done once its "
            "objectives have been covered."
        ),
        schema_generator=TeachingToolSchema,
    )


def _folder_name(org: SourceOrganization, folder_id: str) -> str | None:
    return folder_paths(org).get(folder_id)


def _opening_prompt(
    block: SyllabusBlock,
    kind: Literal["teach", "practice"],
    objective: str | None,
) -> str:
    cleaned_objective = objective.strip() if objective and objective.strip() else None
    verb = (
        f"Let's learn the objective '{cleaned_objective}' from"
        if kind == "teach" and cleaned_objective
        else "Let's learn"
        if kind == "teach"
        else f"Let's practice the objective '{cleaned_objective}' from"
        if cleaned_objective
        else "Let's practice"
    )
    parts = [f"{verb} **{block.title}**."]
    if block.sources:
        parts.append(f"Sources: {block.sources}.")
    if block.objectives and cleaned_objective is None:
        parts.append(
            "Objectives:\n" + "\n".join(f"- {obj}" for obj in block.objectives)
        )
    return "\n\n".join(parts)


def _lesson_picks(
    block: SyllabusBlock, blocks: Sequence[SyllabusBlockView]
) -> list[GraphContextPick]:
    by_id = {item.id: item for item in blocks}
    picks: dict[str, GraphContextPick] = {}
    for block_id in (block.id, *block.depends_on):
        source_block = by_id[block_id]
        for concept in source_block.resolved_concepts:
            origin = f"{source_block.title}, {'manual link' if concept.source == 'manual' else 'linked session'}"
            if concept.id in picks:
                pick = picks[concept.id]
                assert pick.origins is not None
                pick.origins.append(origin)
            elif len(picks) < MAX_GRAPH_CONTEXT_PICKS:
                picks[concept.id] = GraphContextPick(
                    id=concept.id,
                    name=concept.name,
                    statement=concept.statement,
                    origins=[origin],
                )
    return list(picks.values())


def _enrich_view(
    folder_id: str,
    folder_name: str,
    syllabus: FolderSyllabus,
    updated_at: str,
    ledger: GraphLedger,
    sessions_by_id: dict[str, Session],
) -> FolderSyllabusView:
    nodes_by_id = {node.id: node for node in get_graph(ledger).nodes}
    nodes_by_session: dict[str, list[str]] = {}
    for node in nodes_by_id.values():
        for point in node.provenance:
            if point.session_id:
                bucket = nodes_by_session.setdefault(point.session_id, [])
                if node.id not in bucket:
                    bucket.append(node.id)
    blocks_out: list[SyllabusBlockView] = []
    for block in syllabus.blocks:
        manual_set = set(block.concept_ids)
        derived_ids: list[str] = []
        seen_derived: set[str] = set()
        for sid in block.session_ids:
            for nid in nodes_by_session.get(sid, ()):
                if nid not in manual_set and nid not in seen_derived:
                    seen_derived.add(nid)
                    derived_ids.append(nid)
        resolved_concepts: list[ResolvedConcept] = []
        for cid in block.concept_ids:
            node = nodes_by_id.get(cid)
            if node is not None:
                resolved_concepts.append(
                    ResolvedConcept(
                        id=node.id,
                        name=node.name,
                        statement=node.statement,
                        source="manual",
                    )
                )
        for cid in derived_ids:
            node = nodes_by_id.get(cid)
            if node is not None:
                resolved_concepts.append(
                    ResolvedConcept(
                        id=node.id,
                        name=node.name,
                        statement=node.statement,
                        source="session",
                    )
                )
        resolved_sessions = [
            ResolvedSession(
                id=sess.id,
                title=sess.title,
                kind=sess.kind,
                updated_at=sess.updated_at,
            )
            for sid in block.session_ids
            if (sess := sessions_by_id.get(sid)) is not None
        ]
        blocks_out.append(
            SyllabusBlockView(
                **block.model_dump(),
                derived_concept_ids=derived_ids,
                resolved_concepts=resolved_concepts,
                resolved_sessions=resolved_sessions,
            )
        )
    stale = syllabus.coverage is not None and bool(
        stale_coverage_ids(folder_id, syllabus, ledger)
    )
    return FolderSyllabusView(
        folder_id=folder_id,
        folder_name=folder_name,
        title=syllabus.title,
        description=syllabus.description,
        exam_date=syllabus.exam_date,
        teaching_style=syllabus.teaching_style,
        blocks=blocks_out,
        coverage=syllabus.coverage,
        coverage_stale=stale,
        updated_at=updated_at,
    )


def _coverage_inputs(
    folder_id: str, syllabus: FolderSyllabus, ledger: GraphLedger
) -> tuple[str, dict[str, str]]:
    subtree = folder_subtree(ledger.organization, folder_id)
    folder_session_ids = {
        sid
        for sid, placement in ledger.organization.placements.items()
        if placement.folder_id in subtree
    }
    folder_concepts: list[str] = []
    other_concepts: list[tuple[str, str, set[str]]] = []
    for node in sorted(get_graph(ledger).nodes, key=lambda node: node.id):
        evidence = f"- [{node.id}] {node.name}: {node.statement}"
        session_ids = {point.session_id for point in node.provenance}
        if session_ids & folder_session_ids:
            folder_concepts.append(evidence)
        else:
            other_concepts.append((node.id, evidence, session_ids))

    shared = "\n".join(
        [
            f"Syllabus: {syllabus.title}",
            "",
            "Knowledge Graph concepts available to all blocks:",
            *(folder_concepts or ["- (none)"]),
        ]
    )
    blocks: dict[str, str] = {}
    for block in topological_order(syllabus.blocks):
        opt = " (optional)" if block.optional else ""
        lines = [f"- [{block.id}] {block.title}{opt}"]
        if block.sources:
            lines.append(f"  Sources: {block.sources}")
        if block.depends_on:
            lines.append(f"  Prerequisite IDs: {', '.join(block.depends_on)}")
        lines.extend(
            f"  Objective {number}: {obj}"
            for number, obj in enumerate(block.objectives, 1)
        )
        manual_ids = set(block.concept_ids)
        linked_sessions = set(block.session_ids)
        evidence = [
            line
            for cid, line, session_ids in other_concepts
            if cid in manual_ids or session_ids & linked_sessions
        ]
        if evidence:
            lines.append("  Additional Knowledge Graph concepts for this block:")
            lines.extend(f"  {line}" for line in evidence)
        blocks[block.id] = "\n".join(lines)
    return shared, blocks


def _coverage_fingerprints(shared: str, blocks: dict[str, str]) -> dict[str, str]:
    common = sha256(f"{COVERAGE_SYSTEM_PROMPT}\n{shared}\n".encode())
    fingerprints = {}
    for block_id, block in blocks.items():
        digest = common.copy()
        digest.update(block.encode())
        fingerprints[block_id] = digest.hexdigest()
    return fingerprints


def _stale_coverage_ids(
    syllabus: FolderSyllabus, fingerprints: dict[str, str]
) -> set[str]:
    covered = {
        block.block_id: block.input_fingerprint
        for block in (syllabus.coverage.blocks if syllabus.coverage else [])
    }
    return {
        block_id
        for block_id, fingerprint in fingerprints.items()
        if covered.get(block_id) != fingerprint
    }


def stale_coverage_ids(
    folder_id: str, syllabus: FolderSyllabus, ledger: GraphLedger
) -> set[str]:
    """Return blocks with legacy or outdated saved coverage."""
    if syllabus.coverage is None:
        return set()
    return {block.block_id for block in syllabus.coverage.blocks} & _stale_coverage_ids(
        syllabus, _coverage_fingerprints(*_coverage_inputs(folder_id, syllabus, ledger))
    )


def _merge_coverage(
    syllabus: FolderSyllabus, draft: _CoverageDraft, fingerprints: dict[str, str]
) -> tuple[CoverageReport | None, set[str]]:
    by_block = {item.block_id: item for item in draft.blocks}
    previous = {
        item.block_id: item
        for item in (syllabus.coverage.blocks if syllabus.coverage else [])
    }
    incomplete = set(fingerprints)
    for block in syllabus.blocks:
        found = by_block.get(block.id)
        if block.id not in fingerprints or found is None:
            continue
        assessed = {item.number: item for item in found.objectives}
        if set(range(1, len(block.objectives) + 1)) - assessed.keys():
            continue
        objectives = [
            ObjectiveCoverage(
                objective=obj,
                status=assessed[number].status,
                reason=assessed[number].reason,
            )
            for number, obj in enumerate(block.objectives, 1)
        ]
        previous[block.id] = BlockCoverage(
            block_id=block.id,
            status=found.status,
            reason=found.reason,
            objectives=objectives,
            input_fingerprint=fingerprints[block.id],
        )
        incomplete.remove(block.id)
    if incomplete and incomplete == fingerprints.keys():
        return None, incomplete
    blocks = [previous[block.id] for block in syllabus.blocks if block.id in previous]
    fingerprint = sha256(
        "\n".join(block.input_fingerprint or "" for block in blocks).encode()
    ).hexdigest()
    report = CoverageReport(
        checked_at=datetime.now(UTC).isoformat(),
        fingerprint=fingerprint,
        blocks=blocks,
    )
    return report, incomplete


class SyllabusService:
    """Manage per-folder course syllabi, linked sessions/concepts, and coverage checks.
    Owns the background refreshes of finished blocks, which `close` cancels."""

    def __init__(
        self,
        syllabi_store: SyllabiStore,
        graph_store: GraphStore,
        sessions_store: SessionsStore,
        session_service: SessionService,
        resolver_service: ResolverService,
        provider_policy: ProviderPolicy,
        usage_store: UsageStore,
        notifications: Notifications,
        extraction_service: ExtractionService,
        provider_events: bool = False,
    ):
        self.syllabi_store = syllabi_store
        self.graph_store = graph_store
        self.sessions_store = sessions_store
        self.session_service = session_service
        self.resolver_service = resolver_service
        self.provider_policy = provider_policy
        self.usage_store = usage_store
        self.notifications = notifications
        self.extraction_service = extraction_service
        self.provider_events = provider_events
        self._lock = asyncio.Lock()
        self.refreshes: set[asyncio.Task[None]] = set()
        self.closing = False

    async def list_folder_ids(self) -> SyllabusList:
        return SyllabusList(folder_ids=await self.syllabi_store.list_folder_ids())

    async def get(self, folder_id: str) -> FolderSyllabusView | None | Refused:
        ledger = await self.graph_store.read()
        folder_name = _folder_name(ledger.organization, folder_id)
        if folder_name is None:
            return Refused(404, {"error": "Folder not found."})
        record = await self.syllabi_store.get_record(folder_id)
        if record is None:
            return None
        sessions = {s.id: s for s in await self.sessions_store.list()}
        return _enrich_view(
            folder_id,
            folder_name,
            record.syllabus,
            record.updated_at,
            ledger,
            sessions,
        )

    async def block_brief(
        self,
        folder_id: str,
        block_id: str,
        *,
        session_id: str | None = None,
        original_objective: str | None = None,
    ) -> SyllabusBlockBrief | None:
        ledger = await self.graph_store.read()
        folder_name = _folder_name(ledger.organization, folder_id)
        if folder_name is None:
            return None
        syllabus = await self.syllabi_store.get(folder_id)
        if syllabus is None:
            return None
        block = next((b for b in syllabus.blocks if b.id == block_id), None)
        if block is None:
            return None
        if session_id is not None and session_id not in block.session_ids:
            return None
        by_id = {item.id: item for item in syllabus.blocks}
        coverage = (
            {item.block_id: item for item in syllabus.coverage.blocks}
            if syllabus.coverage is not None
            else {}
        )
        stale = stale_coverage_ids(folder_id, syllabus, ledger) if coverage else set()
        sessions = {session.id: session for session in await self.sessions_store.list()}
        return SyllabusBlockBrief(
            folder_id=folder_id,
            folder_name=folder_name,
            block_id=block.id,
            title=block.title,
            sources=block.sources,
            objectives=list(block.objectives),
            notes=block.notes,
            status=block.status,
            teaching_style=syllabus.teaching_style,
            original_objective=original_objective,
            evidence=[
                SyllabusBlockEvidence(
                    title=by_id[item_id].title,
                    coverage=coverage.get(item_id),
                    coverage_stale=item_id in stale,
                    sessions=[
                        ResolvedSession(
                            id=session.id,
                            title=session.title,
                            kind=session.kind,
                            updated_at=session.updated_at,
                        )
                        for sid in by_id[item_id].session_ids
                        if sid != session_id
                        and (session := sessions.get(sid)) is not None
                        and session.kind in ("teach", "practice")
                    ],
                )
                for item_id in (block.id, *block.depends_on)
            ],
        )

    async def save(
        self, folder_id: str, body: SyllabusSaveInput
    ) -> FolderSyllabusView | Refused:
        async with self._lock:
            ledger = await self.graph_store.read()
            folder_name = _folder_name(ledger.organization, folder_id)
            if folder_name is None:
                return Refused(404, {"error": "Folder not found."})
            existing = await self.syllabi_store.get(folder_id)
            title = (body.title or "").strip() or folder_name
            try:
                syllabus = FolderSyllabus(
                    title=title,
                    description=body.description,
                    exam_date=body.exam_date,
                    teaching_style=body.teaching_style,
                    blocks=body.blocks,
                    coverage=existing.coverage if existing is not None else None,
                )
            except (ValueError, ValidationError) as error:
                return Refused(400, {"error": str(error)})
            return await self._persist_and_view(
                folder_id, folder_name, syllabus, ledger
            )

    async def delete(self, folder_id: str) -> None | Refused:
        async with self._lock:
            ledger = await self.graph_store.read()
            if _folder_name(ledger.organization, folder_id) is None:
                return Refused(404, {"error": "Folder not found."})
            if await self.syllabi_store.delete(folder_id):
                self._notify(folder_id)
            return None

    async def upsert_block(
        self, folder_id: str, block: SyllabusBlock
    ) -> FolderSyllabusView | Refused:
        async with self._lock:
            ledger = await self.graph_store.read()
            folder_name = _folder_name(ledger.organization, folder_id)
            if folder_name is None:
                return Refused(404, {"error": "Folder not found."})

            def transform(
                existing: FolderSyllabus | None,
            ) -> FolderSyllabus | Refused:
                if existing is None:
                    return Refused(404, {"error": "Syllabus not found."})
                blocks = list(existing.blocks)
                idx = next((i for i, b in enumerate(blocks) if b.id == block.id), None)
                if idx is None:
                    blocks.append(block)
                else:
                    blocks[idx] = block
                try:
                    updated = existing.model_copy(update={"blocks": blocks})
                    FolderSyllabus.model_validate(updated.model_dump())
                    return updated
                except (ValueError, ValidationError) as error:
                    return Refused(400, {"error": str(error)})

            return await self._update_atomic_and_view(
                folder_id, folder_name, ledger, transform
            )

    async def update_block(
        self, folder_id: str, block_id: str, patch: SyllabusBlockPatch
    ) -> FolderSyllabusView | Refused:
        async with self._lock:
            ledger = await self.graph_store.read()
            folder_name = _folder_name(ledger.organization, folder_id)
            if folder_name is None:
                return Refused(404, {"error": "Folder not found."})
            link_sid = patch.link_session_id.strip() if patch.link_session_id else ""
            if link_sid and await self.sessions_store.get(link_sid) is None:
                return Refused(404, {"error": "Session not found."})
            link_cid = patch.link_concept_id.strip() if patch.link_concept_id else ""
            if link_cid:
                known_nodes = {node.id for node in get_graph(ledger).nodes}
                if link_cid not in known_nodes:
                    return Refused(404, {"error": "Knowledge graph concept not found."})

            became_done = False

            def transform(
                existing: FolderSyllabus | None,
            ) -> FolderSyllabus | Refused:
                nonlocal became_done
                if existing is None:
                    return Refused(404, {"error": "Syllabus not found."})
                idx = next(
                    (i for i, b in enumerate(existing.blocks) if b.id == block_id), None
                )
                if idx is None:
                    return Refused(404, {"error": "Syllabus block not found."})
                current = existing.blocks[idx]
                data = current.model_dump()
                for field_name in (
                    "title",
                    "sources",
                    "priority",
                    "target_date",
                    "notes",
                    "objectives",
                    "optional",
                    "depends_on",
                    "status",
                    "session_ids",
                    "concept_ids",
                ):
                    if field_name in patch.model_fields_set:
                        value = getattr(patch, field_name)
                        if (
                            field_name
                            in (
                                "title",
                                "objectives",
                                "optional",
                                "depends_on",
                                "status",
                                "session_ids",
                                "concept_ids",
                            )
                            and value is None
                        ):
                            return Refused(
                                400, {"error": f"{field_name} cannot be null."}
                            )
                        data[field_name] = value
                session_ids = list(data["session_ids"])
                if link_sid and link_sid not in session_ids:
                    session_ids.append(link_sid)
                if patch.unlink_session_id:
                    sid = patch.unlink_session_id.strip()
                    session_ids = [item for item in session_ids if item != sid]
                data["session_ids"] = session_ids

                concept_ids = list(data["concept_ids"])
                if link_cid and link_cid not in concept_ids:
                    concept_ids.append(link_cid)
                if patch.unlink_concept_id:
                    cid = patch.unlink_concept_id.strip()
                    concept_ids = [item for item in concept_ids if item != cid]
                data["concept_ids"] = concept_ids

                try:
                    next_block = SyllabusBlock.model_validate(data)
                    became_done = (
                        current.status != "done" and next_block.status == "done"
                    )
                    blocks = list(existing.blocks)
                    blocks[idx] = next_block
                    return FolderSyllabus(
                        title=existing.title,
                        description=existing.description,
                        exam_date=existing.exam_date,
                        teaching_style=existing.teaching_style,
                        blocks=blocks,
                        coverage=existing.coverage,
                    )
                except (ValueError, ValidationError) as error:
                    return Refused(400, {"error": str(error)})

            view = await self._update_atomic_and_view(
                folder_id, folder_name, ledger, transform
            )
            if became_done and not isinstance(view, Refused):
                self.refresh_done_block(folder_id, block_id)
            return view

    async def delete_block(
        self, folder_id: str, block_id: str
    ) -> FolderSyllabusView | Refused:
        async with self._lock:
            ledger = await self.graph_store.read()
            folder_name = _folder_name(ledger.organization, folder_id)
            if folder_name is None:
                return Refused(404, {"error": "Folder not found."})

            def transform(
                existing: FolderSyllabus | None,
            ) -> FolderSyllabus | Refused:
                if existing is None:
                    return Refused(404, {"error": "Syllabus not found."})
                if not any(b.id == block_id for b in existing.blocks):
                    return Refused(404, {"error": "Syllabus block not found."})
                blocks = [
                    b.model_copy(
                        update={
                            "depends_on": [d for d in b.depends_on if d != block_id]
                        }
                    )
                    for b in existing.blocks
                    if b.id != block_id
                ]
                return FolderSyllabus(
                    title=existing.title,
                    description=existing.description,
                    exam_date=existing.exam_date,
                    teaching_style=existing.teaching_style,
                    blocks=blocks,
                    coverage=existing.coverage,
                )

            return await self._update_atomic_and_view(
                folder_id, folder_name, ledger, transform
            )

    async def set_block_status(
        self, folder_id: str, block_id: str, status: BlockStatus
    ) -> FolderSyllabusView | Refused:
        return await self.update_block(
            folder_id, block_id, SyllabusBlockPatch(status=status)
        )

    async def link_session(
        self, folder_id: str, block_id: str, session_id: str
    ) -> FolderSyllabusView | Refused:
        return await self.update_block(
            folder_id, block_id, SyllabusBlockPatch(link_session_id=session_id)
        )

    async def unlink_session(
        self, folder_id: str, block_id: str, session_id: str
    ) -> FolderSyllabusView | Refused:
        return await self.update_block(
            folder_id, block_id, SyllabusBlockPatch(unlink_session_id=session_id)
        )

    async def link_concept(
        self, folder_id: str, block_id: str, concept_id: str
    ) -> FolderSyllabusView | Refused:
        return await self.update_block(
            folder_id, block_id, SyllabusBlockPatch(link_concept_id=concept_id)
        )

    async def unlink_concept(
        self, folder_id: str, block_id: str, concept_id: str
    ) -> FolderSyllabusView | Refused:
        return await self.update_block(
            folder_id, block_id, SyllabusBlockPatch(unlink_concept_id=concept_id)
        )

    async def mark_block_done(
        self,
        folder_id: str,
        block_id: str,
        *,
        session_id: str,
    ) -> FolderSyllabusView | Refused:
        async with self._lock:
            ledger = await self.graph_store.read()
            folder_name = _folder_name(ledger.organization, folder_id)
            if folder_name is None:
                return Refused(404, {"error": "Folder not found."})
            session = await self.sessions_store.get(session_id)
            link = linked_syllabus_block(
                await self.session_service.entries_store.list(session_id)
            )
            if (
                session is None
                or link is None
                or (link.folder_id, link.block_id) != (folder_id, block_id)
                or not can_mark_syllabus_block_done(
                    "teacher" if session.kind == "teach" else session.kind,
                    link.objective,
                )
            ):
                return Refused(
                    409,
                    {"error": "Only a whole-block lesson can mark this block done."},
                )

            def transform(
                existing: FolderSyllabus | None,
            ) -> FolderSyllabus | Refused:
                if existing is None:
                    return Refused(404, {"error": "Syllabus not found."})
                idx = next(
                    (i for i, b in enumerate(existing.blocks) if b.id == block_id),
                    None,
                )
                if idx is None:
                    return Refused(404, {"error": "Syllabus block not found."})
                block = existing.blocks[idx]
                if session_id not in block.session_ids:
                    return Refused(
                        409,
                        {
                            "error": "Session is no longer linked to this syllabus block."
                        },
                    )
                blocks = list(existing.blocks)
                blocks[idx] = block.model_copy(update={"status": "done"})
                return existing.model_copy(update={"blocks": blocks})

            saved, outcome = await self.syllabi_store.update_atomic(
                folder_id, transform
            )
            if isinstance(outcome, Refused):
                return outcome
            if not saved:
                return Refused(404, {"error": "Folder not found."})
            self._notify(folder_id)
            record = await self.syllabi_store.get_record(folder_id)
            sessions = {s.id: s for s in await self.sessions_store.list()}
            return _enrich_view(
                folder_id,
                folder_name,
                outcome,
                record.updated_at if record else datetime.now(UTC).isoformat(),
                ledger,
                sessions,
            )

    async def apply_proposal(
        self, folder_id: str, proposal: SyllabusProposal
    ) -> FolderSyllabusView | Refused:
        async with self._lock:
            ledger = await self.graph_store.read()
            folder_name = _folder_name(ledger.organization, folder_id)
            if folder_name is None:
                return Refused(404, {"error": "Folder not found."})

            def transform(
                existing: FolderSyllabus | None,
            ) -> FolderSyllabus | Refused:
                if (
                    proposal.base_fingerprint is not None
                    and syllabus_structure_fingerprint(existing)
                    != proposal.base_fingerprint
                ):
                    return Refused(
                        409,
                        {
                            "error": "Syllabus changed since this proposal was created.",
                            "stale": True,
                        },
                    )
                try:
                    return merge_syllabus_proposal(
                        existing,
                        title=proposal.title,
                        description=proposal.description,
                        exam_date=proposal.exam_date,
                        teaching_style=proposal.teaching_style,
                        blocks=proposal.blocks,
                    )
                except (ValueError, ValidationError) as error:
                    return Refused(400, {"error": str(error)})

            saved, outcome = await self.syllabi_store.update_atomic(
                folder_id, transform
            )
            if isinstance(outcome, Refused):
                return outcome
            if not saved:
                return Refused(404, {"error": "Folder not found."})
            self._notify(folder_id)
            record = await self.syllabi_store.get_record(folder_id)
            sessions = {s.id: s for s in await self.sessions_store.list()}
            return _enrich_view(
                folder_id,
                folder_name,
                outcome,
                record.updated_at if record else datetime.now(UTC).isoformat(),
                ledger,
                sessions,
            )

    async def launch_block_session(
        self, folder_id: str, block_id: str, body: SyllabusLaunchInput
    ) -> SyllabusLaunchResult | Refused:
        coverage_warning = await self._refresh_launch_coverage(
            folder_id, block_id, body
        )
        async with self._lock:
            loaded = await self._load_existing(folder_id)
            if isinstance(loaded, Refused):
                return loaded
            folder_name, syllabus, ledger = loaded
            idx = next(
                (i for i, b in enumerate(syllabus.blocks) if b.id == block_id), None
            )
            if idx is None:
                return Refused(404, {"error": "Syllabus block not found."})
            block = syllabus.blocks[idx]
            sessions = {s.id: s for s in await self.sessions_store.list()}
            view = _enrich_view(folder_id, folder_name, syllabus, "", ledger, sessions)
            picks = _lesson_picks(block, view.blocks)
            title = (
                f"Practice: {block.title}" if body.kind == "practice" else block.title
            )
            created = await self.session_service.create(
                title,
                graph_context=GraphContext(
                    propositions=picks,
                    syllabus_block=SyllabusBlockLink(
                        folder_id=folder_id,
                        block_id=block_id,
                        objective=(body.objective or "").strip() or None,
                    ),
                ),
                kind=body.kind,
                folder_id=folder_id,
            )
            if isinstance(created, Refused):
                return created
            record = await self.syllabi_store.get_record(folder_id)
            updated_syllabus = record.syllabus if record is not None else syllabus
            updated_at = (
                record.updated_at
                if record is not None
                else datetime.now(UTC).isoformat()
            )
            updated_ledger = await self.graph_store.read()
            sessions = {s.id: s for s in await self.sessions_store.list()}
            saved_view = _enrich_view(
                folder_id,
                folder_name,
                updated_syllabus,
                updated_at,
                updated_ledger,
                sessions,
            )
            return SyllabusLaunchResult(
                session_id=created.id,
                title=created.title,
                kind=body.kind,
                opening_prompt=_opening_prompt(block, body.kind, body.objective),
                syllabus=saved_view,
                coverage_warning=coverage_warning,
            )

    async def _refresh_launch_coverage(
        self, folder_id: str, block_id: str, body: SyllabusLaunchInput
    ) -> str | None:
        loaded = await self._load_existing(folder_id)
        if isinstance(loaded, Refused):
            return None
        _, syllabus, _ = loaded
        block = next((block for block in syllabus.blocks if block.id == block_id), None)
        if block is None or (
            block.status != "not_started" and not (body.objective or "").strip()
        ):
            return None
        refused = await self._refresh_coverage(
            folder_id, block_id, with_prerequisites=True
        )
        return _COVERAGE_RETRY_WARNING if refused else None

    async def _refresh_coverage(
        self, folder_id: str, block_id: str, *, with_prerequisites: bool
    ) -> Refused | None:
        """Assess stale coverage automatically, once more if its inputs changed meanwhile."""
        refused = None
        for _attempt in range(2):
            loaded = await self._load_existing(folder_id)
            if isinstance(loaded, Refused):
                return None
            _, syllabus, ledger = loaded
            block = next((b for b in syllabus.blocks if b.id == block_id), None)
            if block is None:
                return None
            shared, blocks = _coverage_inputs(folder_id, syllabus, ledger)
            fingerprints = _coverage_fingerprints(shared, blocks)
            scope = {block_id, *(block.depends_on if with_prerequisites else ())}
            selected = _stale_coverage_ids(syllabus, fingerprints) & scope
            if not selected:
                return None
            result = await self._check_coverage(
                folder_id,
                shared,
                {key: value for key, value in blocks.items() if key in selected},
                automatic_inputs={key: fingerprints[key] for key in scope},
            )
            refused = result if isinstance(result, Refused) else None
            if refused is None or refused.status != 409:
                break
        return refused

    def refresh_done_block(self, folder_id: str, block_id: str) -> None:
        """In the background, extract a finished block's lessons, then recheck its coverage."""
        if self.closing:
            return
        task = asyncio.create_task(self._refresh_done_block(folder_id, block_id))
        self.refreshes.add(task)
        task.add_done_callback(self.refreshes.discard)

    async def _refresh_done_block(self, folder_id: str, block_id: str) -> None:
        try:
            syllabus = await self.syllabi_store.get(folder_id)
            blocks = syllabus.blocks if syllabus else []
            block = next((b for b in blocks if b.id == block_id), None)
            if block is None or block.status != "done":
                return
            await self._extract_lessons(block.session_ids)
            await self._refresh_coverage(folder_id, block_id, with_prerequisites=False)
        except Exception as error:
            logger.warning(
                "Coverage refresh failed for folder %s block %s: %s",
                folder_id,
                block_id,
                type(error).__name__,
            )

    async def _extract_lessons(self, session_ids: Sequence[str]) -> None:
        for session_id in session_ids:
            session = await self.sessions_store.get(session_id)
            if session is None or session.kind != "teach":
                continue
            try:
                await self.extraction_service.extract_remaining(session_id)
            except Exception as error:
                logger.warning(
                    "Lesson %s was not extracted before its coverage check: %s",
                    session_id,
                    format_extraction_error(error),
                )

    @property
    def busy(self) -> bool:
        return bool(self.refreshes)

    async def close(self) -> None:
        self.closing = True
        tasks = [*self.refreshes]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def check_coverage(self, folder_id: str) -> FolderSyllabusView | Refused:
        loaded = await self._load_existing(folder_id)
        if isinstance(loaded, Refused):
            return loaded
        _, syllabus, ledger = loaded
        return await self._check_coverage(
            folder_id,
            *_coverage_inputs(folder_id, syllabus, ledger),
        )

    async def _check_coverage(
        self,
        folder_id: str,
        shared: str,
        blocks: dict[str, str],
        *,
        automatic_inputs: dict[str, str] | None = None,
    ) -> FolderSyllabusView | Refused:
        purpose: RequestPurpose = (
            "background" if automatic_inputs is not None else "foreground"
        )
        try:
            resolved = await self.resolver_service.resolve("syllabusCoverage")
        except ResolutionError as error:
            logger.warning("Coverage for folder %s has no model: %s", folder_id, error)
            return Refused(error.status, error.envelope())
        if not await self.provider_policy.admit(purpose, resolved.account):
            logger.warning(
                "Coverage for folder %s was refused by provider policy (%s)",
                folder_id,
                purpose,
            )
            return Refused(
                403,
                {
                    "error": "Provider policy does not allow this request",
                    "code": "background_not_allowed",
                },
            )
        model = UsageModel(
            resolved,
            self.usage_store,
            f"syllabus:{folder_id}",
            "syllabusCoverage",
            self.provider_events,
        )
        prompt = "\n".join([shared, "", "Blocks to assess:", *blocks.values()])
        try:
            async with model:
                result = await Agent(
                    model,
                    instructions=COVERAGE_SYSTEM_PROMPT,
                    output_type=_CoverageDraft,
                    model_settings=resolved.settings,
                    retries=1,
                ).run(prompt)
        except Exception as error:
            logger.warning(
                "Coverage model call failed for folder %s: %s",
                folder_id,
                type(error).__name__,
            )
            return Refused(503, {"error": _COVERAGE_RETRY_WARNING})
        fingerprints = _coverage_fingerprints(shared, blocks)
        incomplete = Refused(
            503, {"error": "Coverage was incomplete. Try Check coverage again."}
        )
        async with self._lock:
            async with self.syllabi_store.database.transaction() as connection:
                current_ledger = await read_ledger(connection)
                folder_name = _folder_name(current_ledger.organization, folder_id)
                if folder_name is None:
                    return Refused(404, {"error": "Folder not found."})
                existing = await self.syllabi_store.get_in_transaction(
                    connection, folder_id
                )
                if existing is None:
                    return Refused(404, {"error": "Syllabus not found."})
                current = _coverage_fingerprints(
                    *_coverage_inputs(folder_id, existing, current_ledger)
                )
                if automatic_inputs is None:
                    changed = current != fingerprints
                else:
                    changed = any(
                        current.get(block_id) != digest
                        for block_id, digest in automatic_inputs.items()
                    )
                if changed:
                    logger.warning(
                        "Coverage inputs changed during the check of folder %s",
                        folder_id,
                    )
                    return Refused(
                        409, {"error": "Coverage inputs changed during the check."}
                    )
                coverage, missing = _merge_coverage(
                    existing, result.output, fingerprints
                )
                if missing:
                    logger.warning(
                        "Coverage for folder %s is incomplete for blocks: %s",
                        folder_id,
                        ", ".join(sorted(missing)),
                    )
                if coverage is None:
                    return incomplete
                updated = existing.model_copy(update={"coverage": coverage})
                await self.syllabi_store.save_in_transaction(
                    connection, folder_id, updated
                )
            self._notify(folder_id)
            if missing:
                return incomplete
            record = await self.syllabi_store.get_record(folder_id)
            sessions = {s.id: s for s in await self.sessions_store.list()}
            return _enrich_view(
                folder_id,
                folder_name,
                updated,
                record.updated_at if record else "",
                current_ledger,
                sessions,
            )

    async def _update_atomic_and_view(
        self,
        folder_id: str,
        folder_name: str,
        ledger: GraphLedger,
        transform: Callable[[FolderSyllabus | None], FolderSyllabus | Refused],
    ) -> FolderSyllabusView | Refused:
        saved, outcome = await self.syllabi_store.update_atomic(folder_id, transform)
        if isinstance(outcome, Refused):
            return outcome
        if not saved:
            return Refused(404, {"error": "Folder not found."})
        self._notify(folder_id)
        record = await self.syllabi_store.get_record(folder_id)
        updated_at = record.updated_at if record is not None else ""
        sessions = {s.id: s for s in await self.sessions_store.list()}
        return _enrich_view(
            folder_id, folder_name, outcome, updated_at, ledger, sessions
        )

    async def _load_existing(
        self, folder_id: str
    ) -> tuple[str, FolderSyllabus, GraphLedger] | Refused:
        ledger = await self.graph_store.read()
        folder_name = _folder_name(ledger.organization, folder_id)
        if folder_name is None:
            return Refused(404, {"error": "Folder not found."})
        syllabus = await self.syllabi_store.get(folder_id)
        if syllabus is None:
            return Refused(404, {"error": "Syllabus not found."})
        return folder_name, syllabus, ledger

    async def _persist_and_view(
        self,
        folder_id: str,
        folder_name: str,
        syllabus: FolderSyllabus,
        ledger: GraphLedger,
    ) -> FolderSyllabusView | Refused:
        if not await self.syllabi_store.save(folder_id, syllabus):
            return Refused(404, {"error": "Folder not found."})
        self._notify(folder_id)
        record = await self.syllabi_store.get_record(folder_id)
        updated_at = record.updated_at if record is not None else ""
        sessions = {s.id: s for s in await self.sessions_store.list()}
        return _enrich_view(
            folder_id, folder_name, syllabus, updated_at, ledger, sessions
        )

    def _notify(self, folder_id: str) -> None:
        self.notifications.publish(
            Notification(type="syllabus-changed", folder_id=folder_id)
        )
