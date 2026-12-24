import json
import re
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from hashlib import sha256
from typing import Literal

from aiosqlite import Connection
from pydantic import BaseModel, Field, field_validator, model_validator

from verstehen.store.database import Database
from verstehen.store.sync_log import append_sync_log

BlockPriority = Literal["high", "medium", "low"]
BlockStatus = Literal["not_started", "in_progress", "done", "skipped"]
CoverageStatus = Literal["covered", "partial", "missing"]
TeachingStyle = Literal["first_principles", "problem_first"]
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _check_iso_date(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not ISO_DATE_RE.fullmatch(cleaned):
        raise ValueError(f"Date must be YYYY-MM-DD, got {value!r}")
    try:
        date.fromisoformat(cleaned)
    except ValueError as error:
        raise ValueError(f"Invalid calendar date: {value!r}") from error
    return cleaned


class SyllabusBlockLink(BaseModel):
    folder_id: str = Field(min_length=1)
    block_id: str = Field(min_length=1)


class ObjectiveCoverage(BaseModel):
    objective: str
    status: CoverageStatus
    reason: str


class BlockCoverage(BaseModel):
    block_id: str
    status: CoverageStatus
    reason: str
    objectives: list[ObjectiveCoverage] = Field(default_factory=list)


class CoverageReport(BaseModel):
    checked_at: str
    fingerprint: str
    blocks: list[BlockCoverage] = Field(default_factory=list)


class SyllabusBlock(BaseModel):
    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    sources: str | None = None
    priority: BlockPriority | None = None
    target_date: str | None = None
    notes: str | None = None
    objectives: list[str] = Field(default_factory=list)
    optional: bool = False
    depends_on: list[str] = Field(default_factory=list)
    status: BlockStatus = "not_started"
    session_ids: list[str] = Field(default_factory=list)
    concept_ids: list[str] = Field(default_factory=list)

    @field_validator("target_date")
    @classmethod
    def valid_target_date(cls, value: str | None) -> str | None:
        return _check_iso_date(value)

    @field_validator("depends_on", "session_ids", "concept_ids")
    @classmethod
    def dedupe_ids(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(item.strip() for item in value if item.strip()))

    @field_validator("objectives")
    @classmethod
    def clean_objectives(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item.strip()]


class ProposedSyllabusBlock(BaseModel):
    """Block fields proposed by Chat; status and links stay owned by the syllabus."""

    id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    sources: str | None = None
    priority: BlockPriority | None = None
    target_date: str | None = None
    notes: str | None = None
    objectives: list[str] = Field(default_factory=list)
    optional: bool = False
    depends_on: list[str] = Field(default_factory=list)

    @field_validator("target_date")
    @classmethod
    def valid_target_date(cls, value: str | None) -> str | None:
        return _check_iso_date(value)

    @field_validator("depends_on")
    @classmethod
    def dedupe_depends(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(item.strip() for item in value if item.strip()))

    @field_validator("objectives")
    @classmethod
    def clean_objectives(cls, value: list[str]) -> list[str]:
        return [item.strip() for item in value if item.strip()]


def block_structure(block: SyllabusBlock | ProposedSyllabusBlock) -> dict[str, object]:
    """The editable structure fields compared when previewing proposals."""
    return {
        "title": block.title,
        "sources": block.sources,
        "priority": block.priority,
        "target_date": block.target_date,
        "notes": block.notes,
        "objectives": block.objectives,
        "optional": block.optional,
        "depends_on": block.depends_on,
    }


def validate_blocks_dag(
    blocks: Sequence[SyllabusBlock | ProposedSyllabusBlock],
) -> None:
    """Reject duplicate block IDs, unknown prerequisites, and dependency cycles."""
    by_id: dict[str, SyllabusBlock | ProposedSyllabusBlock] = {}
    for block in blocks:
        if block.id in by_id:
            raise ValueError(f"Duplicate block ID: {block.id!r}")
        by_id[block.id] = block
    for block in blocks:
        for dep in block.depends_on:
            if dep == block.id:
                raise ValueError(f"Block {block.id!r} cannot depend on itself.")
            if dep not in by_id:
                raise ValueError(
                    f"Block {block.id!r} depends on unknown block ID: {dep!r}"
                )
    state: dict[str, int] = {}

    def visit(block_id: str) -> None:
        state[block_id] = 1
        for dep in by_id[block_id].depends_on:
            dep_state = state.get(dep, 0)
            if dep_state == 1:
                raise ValueError(
                    f"Syllabus blocks contain a dependency cycle involving {block_id!r}."
                )
            if dep_state == 0:
                visit(dep)
        state[block_id] = 2

    for block in blocks:
        if state.get(block.id, 0) == 0:
            visit(block.id)


def topological_order(blocks: Sequence[SyllabusBlock]) -> list[SyllabusBlock]:
    """Order blocks prerequisites-first while preserving declared order among ready blocks."""
    needs = {block.id: set(block.depends_on) for block in blocks}
    remaining = list(blocks)
    ordered: list[SyllabusBlock] = []
    placed: set[str] = set()
    while remaining:
        ready = next(
            (block for block in remaining if needs[block.id] <= placed), remaining[0]
        )
        ordered.append(ready)
        placed.add(ready.id)
        remaining.remove(ready)
    return ordered


class FolderSyllabus(BaseModel):
    title: str = Field(min_length=1)
    description: str | None = None
    exam_date: str | None = None
    teaching_style: TeachingStyle = "first_principles"
    blocks: list[SyllabusBlock] = Field(default_factory=list)
    coverage: CoverageReport | None = None

    @field_validator("exam_date")
    @classmethod
    def valid_exam_date(cls, value: str | None) -> str | None:
        return _check_iso_date(value)

    @model_validator(mode="after")
    def valid_dag(self) -> FolderSyllabus:
        validate_blocks_dag(self.blocks)
        return self


class SyllabusRecord(BaseModel):
    folder_id: str
    syllabus: FolderSyllabus
    updated_at: str


def coverage_fingerprint(syllabus: FolderSyllabus, graph_revision: int) -> str:
    """Hash the syllabus structure, linked concepts, and graph revision for staleness checks."""
    canonical = {
        "graph_revision": graph_revision,
        "blocks": [
            {
                "id": block.id,
                "title": block.title,
                "sources": block.sources,
                "objectives": block.objectives,
                "optional": block.optional,
                "depends_on": block.depends_on,
                "concept_ids": sorted(set(block.concept_ids)),
            }
            for block in syllabus.blocks
        ],
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return sha256(encoded).hexdigest()


def syllabus_structure_fingerprint(syllabus: FolderSyllabus | None) -> str:
    """Hash the structural state of a folder's syllabus so outdated proposals are detected."""
    if syllabus is None:
        return "none"
    canonical: dict[str, object] = {
        "title": syllabus.title,
        "description": syllabus.description,
        "exam_date": syllabus.exam_date,
        "blocks": [
            {"id": block.id, **block_structure(block)} for block in syllabus.blocks
        ],
    }
    if syllabus.teaching_style != "first_principles":
        canonical["teaching_style"] = syllabus.teaching_style
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode()
    return sha256(encoded).hexdigest()


def filter_sessions_from_payload(
    raw_payload: str | dict[str, object], removed: set[str]
) -> str | dict[str, object]:
    """Strip tombstoned session IDs from a FolderSyllabus JSON string or dict payload."""
    if not removed:
        return raw_payload
    syllabus = (
        FolderSyllabus.model_validate_json(raw_payload)
        if isinstance(raw_payload, str)
        else FolderSyllabus.model_validate(raw_payload)
    )
    changed = False
    blocks: list[SyllabusBlock] = []
    for block in syllabus.blocks:
        kept = [sid for sid in block.session_ids if sid not in removed]
        if len(kept) != len(block.session_ids):
            changed = True
            blocks.append(block.model_copy(update={"session_ids": kept}))
        else:
            blocks.append(block)
    if not changed:
        return raw_payload
    updated = syllabus.model_copy(update={"blocks": blocks})
    return (
        updated.model_dump_json()
        if isinstance(raw_payload, str)
        else updated.model_dump(mode="json")
    )


def merge_syllabus_proposal(
    existing: FolderSyllabus | None,
    *,
    title: str,
    description: str | None,
    exam_date: str | None,
    teaching_style: TeachingStyle | None = None,
    blocks: Sequence[SyllabusBlock | ProposedSyllabusBlock],
) -> FolderSyllabus:
    """Apply a proposed syllabus while preserving status and links for matching block IDs."""
    validate_blocks_dag(blocks)
    by_id = {block.id: block for block in existing.blocks} if existing else {}
    merged: list[SyllabusBlock] = []
    for block in blocks:
        prev = by_id.get(block.id)
        merged.append(
            SyllabusBlock(
                id=block.id,
                title=block.title,
                sources=block.sources,
                priority=block.priority,
                target_date=block.target_date,
                notes=block.notes,
                objectives=list(block.objectives),
                optional=block.optional,
                depends_on=list(block.depends_on),
                status=prev.status if prev is not None else "not_started",
                session_ids=list(prev.session_ids) if prev is not None else [],
                concept_ids=list(prev.concept_ids) if prev is not None else [],
            )
        )
    resolved_style: TeachingStyle = (
        teaching_style
        if teaching_style is not None
        else existing.teaching_style
        if existing is not None
        else "first_principles"
    )
    return FolderSyllabus(
        title=title,
        description=description,
        exam_date=exam_date,
        teaching_style=resolved_style,
        blocks=merged,
        coverage=existing.coverage if existing is not None else None,
    )


def _now() -> str:
    return datetime.now(UTC).isoformat()


async def delete_folder_syllabi(
    connection: Connection, folder_ids: set[str], *, log_sync: bool = False
) -> set[str]:
    """Delete syllabi inside the transaction that removes their folders."""
    deleted: set[str] = set()
    for folder_id in folder_ids:
        async with connection.execute(
            "DELETE FROM folder_syllabi WHERE folder_id = ?", (folder_id,)
        ) as cursor:
            if cursor.rowcount > 0:
                deleted.add(folder_id)
                if log_sync:
                    await append_sync_log(
                        connection,
                        entity="folder_syllabus",
                        op="delete",
                        entity_id=folder_id,
                        payload={"folder_id": folder_id},
                    )
    return deleted


async def prune_session_from_syllabi(
    connection: Connection, session_id: str, *, log_sync: bool = False
) -> set[str]:
    """Remove a deleted session ID from every syllabus block inside the caller's transaction."""
    async with connection.execute(
        "SELECT folder_id, payload FROM folder_syllabi WHERE payload LIKE ?",
        (f"%{session_id}%",),
    ) as cursor:
        rows = await cursor.fetchall()
    changed: set[str] = set()
    now = _now()
    for folder_id, raw_payload in rows:
        syllabus = FolderSyllabus.model_validate_json(raw_payload)
        touched = False
        for block in syllabus.blocks:
            if session_id in block.session_ids:
                block.session_ids = [
                    sid for sid in block.session_ids if sid != session_id
                ]
                touched = True
        if not touched:
            continue
        encoded = syllabus.model_dump_json()
        await connection.execute(
            "UPDATE folder_syllabi SET payload = ?, updated_at = ? WHERE folder_id = ?",
            (encoded, now, folder_id),
        )
        changed.add(str(folder_id))
        if log_sync:
            await append_sync_log(
                connection,
                entity="folder_syllabus",
                op="upsert",
                entity_id=str(folder_id),
                payload={
                    "folder_id": str(folder_id),
                    "payload": syllabus.model_dump(mode="json"),
                    "updated_at": now,
                },
            )
    return changed


class SyllabiStore:
    """Keep each sidebar folder's optional course syllabus. Synced across paired devices."""

    def __init__(self, database: Database):
        self.database = database

    async def list_folder_ids(self) -> list[str]:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT folder_id FROM folder_syllabi ORDER BY folder_id"
            ) as cursor:
                return [str(row[0]) for row in await cursor.fetchall()]

    async def get(self, folder_id: str) -> FolderSyllabus | None:
        record = await self.get_record(folder_id)
        return record.syllabus if record is not None else None

    async def get_record(self, folder_id: str) -> SyllabusRecord | None:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT folder_id, payload, updated_at FROM folder_syllabi WHERE folder_id = ?",
                (folder_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        return SyllabusRecord(
            folder_id=str(row[0]),
            syllabus=FolderSyllabus.model_validate_json(row[1]),
            updated_at=str(row[2]),
        )

    async def save(
        self, folder_id: str, syllabus: FolderSyllabus, *, log_sync: bool = True
    ) -> bool:
        """Save the syllabus; false when the folder is not in the source organization."""
        now = _now()
        encoded = syllabus.model_dump_json()
        async with self.database.transaction() as connection:
            async with connection.execute(
                "INSERT INTO folder_syllabi (folder_id, payload, updated_at) "
                "SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM graph_source_folders "
                "WHERE json_extract(payload, '$.id') = ?) "
                "ON CONFLICT(folder_id) DO UPDATE SET "
                "payload = excluded.payload, updated_at = excluded.updated_at",
                (folder_id, encoded, now, folder_id),
            ) as cursor:
                saved = cursor.rowcount > 0
            if saved and log_sync:
                await append_sync_log(
                    connection,
                    entity="folder_syllabus",
                    op="upsert",
                    entity_id=folder_id,
                    payload={
                        "folder_id": folder_id,
                        "payload": syllabus.model_dump(mode="json"),
                        "updated_at": now,
                    },
                )
                self.database.mark_sync_dirty()
            return saved

    async def save_in_transaction(
        self,
        connection: Connection,
        folder_id: str,
        syllabus: FolderSyllabus,
        *,
        log_sync: bool = True,
    ) -> bool:
        now = _now()
        encoded = syllabus.model_dump_json()
        async with connection.execute(
            "INSERT INTO folder_syllabi (folder_id, payload, updated_at) "
            "SELECT ?, ?, ? WHERE EXISTS (SELECT 1 FROM graph_source_folders "
            "WHERE json_extract(payload, '$.id') = ?) "
            "ON CONFLICT(folder_id) DO UPDATE SET "
            "payload = excluded.payload, updated_at = excluded.updated_at",
            (folder_id, encoded, now, folder_id),
        ) as cursor:
            saved = cursor.rowcount > 0
        if saved and log_sync:
            await append_sync_log(
                connection,
                entity="folder_syllabus",
                op="upsert",
                entity_id=folder_id,
                payload={
                    "folder_id": folder_id,
                    "payload": syllabus.model_dump(mode="json"),
                    "updated_at": now,
                },
            )
            self.database.mark_sync_dirty()
        return saved

    async def update_atomic[R](
        self,
        folder_id: str,
        transform: Callable[[FolderSyllabus | None], FolderSyllabus | R],
        *,
        log_sync: bool = True,
    ) -> tuple[bool, FolderSyllabus | R]:
        """Read, transform, and persist one folder syllabus inside a single transaction."""
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT payload FROM folder_syllabi WHERE folder_id = ?",
                (folder_id,),
            ) as cursor:
                row = await cursor.fetchone()
            existing = FolderSyllabus.model_validate_json(row[0]) if row else None
            outcome = transform(existing)
            if not isinstance(outcome, FolderSyllabus):
                return False, outcome
            saved = await self.save_in_transaction(
                connection, folder_id, outcome, log_sync=log_sync
            )
            return saved, outcome

    async def link_session_in_transaction(
        self,
        connection: Connection,
        folder_id: str,
        block_id: str,
        session_id: str,
    ) -> bool:
        """Append a created session to a syllabus block inside the caller's transaction."""
        async with connection.execute(
            "SELECT payload FROM folder_syllabi WHERE folder_id = ?",
            (folder_id,),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return False
        existing = FolderSyllabus.model_validate_json(row[0])
        idx = next(
            (i for i, block in enumerate(existing.blocks) if block.id == block_id),
            None,
        )
        if idx is None or session_id in existing.blocks[idx].session_ids:
            return False
        blocks = list(existing.blocks)
        block = blocks[idx]
        next_status: BlockStatus = (
            "in_progress" if block.status == "not_started" else block.status
        )
        blocks[idx] = block.model_copy(
            update={
                "session_ids": [*block.session_ids, session_id],
                "status": next_status,
            }
        )
        updated = existing.model_copy(update={"blocks": blocks})
        return await self.save_in_transaction(connection, folder_id, updated)

    async def delete(self, folder_id: str, *, log_sync: bool = True) -> bool:
        async with self.database.transaction() as connection:
            async with connection.execute(
                "DELETE FROM folder_syllabi WHERE folder_id = ?", (folder_id,)
            ) as cursor:
                deleted = cursor.rowcount > 0
            if deleted and log_sync:
                await append_sync_log(
                    connection,
                    entity="folder_syllabus",
                    op="delete",
                    entity_id=folder_id,
                    payload={"folder_id": folder_id},
                )
                self.database.mark_sync_dirty()
            return deleted
