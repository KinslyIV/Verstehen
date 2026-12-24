import asyncio
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, ValidationError
from pydantic_ai import Agent, Tool

from verstehen.graph.context import (
    MAX_GRAPH_CONTEXT_PICKS,
    GraphContext,
    GraphContextPick,
)
from verstehen.graph.model import get_graph
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import ResolutionError, ResolverService
from verstehen.providers.usage import UsageModel
from verstehen.session.events import Notification, Notifications
from verstehen.session.results import Refused
from verstehen.session.sessions import SessionService
from verstehen.store.entries import Entry, MarkerEntry
from verstehen.store.graph import GraphLedger, GraphStore, SourceOrganization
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
    coverage_fingerprint,
    merge_syllabus_proposal,
    syllabus_structure_fingerprint,
    topological_order,
)
from verstehen.store.usage import UsageStore
from verstehen.teaching.chat.knowledge_tools import folder_paths, folder_subtree
from verstehen.teaching.chat.syllabus_tools import SyllabusProposal
from verstehen.teaching.tool_schema import TeachingToolSchema

MARK_SYLLABUS_BLOCK_DONE_TOOL = "mark_syllabus_block_done"
COVERAGE_SYSTEM_PROMPT = (
    "You check how well a learner's Knowledge Graph concepts cover a course syllabus. "
    "For each syllabus block and each listed objective, classify status as 'covered', "
    "'partial', or 'missing' based strictly on the provided concepts, with a concise "
    "one-line reason citing relevant concept names when present. Do not invent concepts."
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


class _DraftObjectiveCoverage(BaseModel):
    objective: str
    status: CoverageStatus
    reason: str


class _DraftBlockCoverage(BaseModel):
    block_id: str
    status: CoverageStatus
    reason: str
    objectives: list[_DraftObjectiveCoverage] = Field(default_factory=list)


class _CoverageDraft(BaseModel):
    blocks: list[_DraftBlockCoverage] = Field(default_factory=list)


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
            return SyllabusBlockLink(folder_id=folder_id, block_id=block_id)
    return None


def syllabus_block_instructions(
    brief: SyllabusBlockBrief | None,
    *,
    can_mark_done: bool = True,
    include_style: bool = True,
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
    if brief.objectives:
        lines.append("Objectives:")
        lines.extend(f"- {obj}" for obj in brief.objectives)
    if brief.notes:
        lines.append(f"Notes: {brief.notes}")
    if can_mark_done:
        lines.append(
            "When the learner has clearly completed this block's objectives, call "
            f"`{MARK_SYLLABUS_BLOCK_DONE_TOOL}` once to mark the block done."
        )
    return "\n".join(lines)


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
    if block.objectives:
        parts.append(
            "Objectives:\n" + "\n".join(f"- {obj}" for obj in block.objectives)
        )
    return "\n\n".join(parts)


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
    stale = (
        syllabus.coverage is not None
        and syllabus.coverage.fingerprint
        != coverage_fingerprint(syllabus, ledger.revision)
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


def _coverage_prompt(
    syllabus: FolderSyllabus, concepts: Sequence[tuple[str, str, str]]
) -> str:
    lines = [f"Syllabus: {syllabus.title}", "", "Blocks:"]
    for block in topological_order(syllabus.blocks):
        opt = " (optional)" if block.optional else ""
        lines.append(f"- [{block.id}] {block.title}{opt}")
        if block.sources:
            lines.append(f"  Sources: {block.sources}")
        for obj in block.objectives:
            lines.append(f"  Objective: {obj}")
    lines.extend(["", "Knowledge Graph concepts:"])
    if concepts:
        for cid, name, statement in concepts:
            lines.append(f"- [{cid}] {name}: {statement}")
    else:
        lines.append("- (none)")
    return "\n".join(lines)


def _normalize_coverage(
    syllabus: FolderSyllabus, draft: _CoverageDraft, fingerprint: str
) -> CoverageReport:
    by_block = {item.block_id: item for item in draft.blocks}
    blocks: list[BlockCoverage] = []
    for block in syllabus.blocks:
        found = by_block.get(block.id)
        if found is None:
            blocks.append(
                BlockCoverage(
                    block_id=block.id,
                    status="missing",
                    reason="No matching Knowledge Graph concept found.",
                    objectives=[
                        ObjectiveCoverage(
                            objective=obj,
                            status="missing",
                            reason="No matching Knowledge Graph concept found.",
                        )
                        for obj in block.objectives
                    ],
                )
            )
            continue
        obj_map = {item.objective.strip(): item for item in found.objectives}
        objectives = [
            ObjectiveCoverage(
                objective=obj,
                status=obj_map[obj].status if obj in obj_map else found.status,
                reason=obj_map[obj].reason if obj in obj_map else found.reason,
            )
            for obj in block.objectives
        ]
        blocks.append(
            BlockCoverage(
                block_id=block.id,
                status=found.status,
                reason=found.reason,
                objectives=objectives,
            )
        )
    return CoverageReport(
        checked_at=datetime.now(UTC).isoformat(),
        fingerprint=fingerprint,
        blocks=blocks,
    )


class SyllabusService:
    """Manage per-folder course syllabi, linked sessions/concepts, and coverage checks."""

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
        self.provider_events = provider_events
        self._lock = asyncio.Lock()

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

            def transform(
                existing: FolderSyllabus | None,
            ) -> FolderSyllabus | Refused:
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

            return await self._update_atomic_and_view(
                folder_id, folder_name, ledger, transform
            )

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
        session_id: str | None = None,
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
                idx = next(
                    (i for i, b in enumerate(existing.blocks) if b.id == block_id),
                    None,
                )
                if idx is None:
                    return Refused(404, {"error": "Syllabus block not found."})
                block = existing.blocks[idx]
                if session_id is not None and session_id not in block.session_ids:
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
            block_view = view.blocks[idx]
            picks = (
                [
                    GraphContextPick(
                        id=concept.id, name=concept.name, statement=concept.statement
                    )
                    for concept in block_view.resolved_concepts[
                        :MAX_GRAPH_CONTEXT_PICKS
                    ]
                ]
                if body.kind == "practice"
                else []
            )
            title = (
                f"Practice: {block.title}" if body.kind == "practice" else block.title
            )
            created = await self.session_service.create(
                title,
                graph_context=GraphContext(
                    propositions=picks,
                    syllabus_block=SyllabusBlockLink(
                        folder_id=folder_id, block_id=block_id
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
            )

    async def check_coverage(self, folder_id: str) -> FolderSyllabusView | Refused:
        async with self._lock:
            loaded = await self._load_existing(folder_id)
            if isinstance(loaded, Refused):
                return loaded
            folder_name, syllabus, ledger = loaded
        try:
            resolved = await self.resolver_service.resolve("syllabusCoverage")
        except ResolutionError as error:
            return Refused(error.status, error.envelope())
        if not await self.provider_policy.admit("foreground", resolved.account):
            return Refused(
                403,
                {
                    "error": "Provider policy does not allow this request",
                    "code": "background_not_allowed",
                },
            )
        subtree = folder_subtree(ledger.organization, folder_id)
        folder_session_ids = {
            sid
            for sid, placement in ledger.organization.placements.items()
            if placement.folder_id in subtree
        }
        manual_ids = {cid for block in syllabus.blocks for cid in block.concept_ids}
        concepts = [
            (node.id, node.name, node.statement)
            for node in get_graph(ledger).nodes
            if node.id in manual_ids
            or any(point.session_id in folder_session_ids for point in node.provenance)
        ]
        model = UsageModel(
            resolved,
            self.usage_store,
            f"syllabus:{folder_id}",
            "syllabusCoverage",
            self.provider_events,
        )
        prompt = _coverage_prompt(syllabus, concepts)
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
            return Refused(503, {"error": str(error)})
        fingerprint = coverage_fingerprint(syllabus, ledger.revision)
        report = _normalize_coverage(syllabus, result.output, fingerprint)
        async with self._lock:
            current_ledger = await self.graph_store.read()
            folder_name = _folder_name(current_ledger.organization, folder_id)
            if folder_name is None:
                return Refused(404, {"error": "Folder not found."})

            def transform(
                existing: FolderSyllabus | None,
            ) -> FolderSyllabus | Refused:
                if existing is None:
                    return Refused(404, {"error": "Syllabus not found."})
                return FolderSyllabus(
                    title=existing.title,
                    description=existing.description,
                    exam_date=existing.exam_date,
                    teaching_style=existing.teaching_style,
                    blocks=existing.blocks,
                    coverage=report,
                )

            return await self._update_atomic_and_view(
                folder_id, folder_name, current_ledger, transform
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
