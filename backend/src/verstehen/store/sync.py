import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal
from uuid import uuid4

from aiosqlite import Connection, IntegrityError
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    Field,
    JsonValue,
    StrictBool,
    TypeAdapter,
    ValidationError,
)

from verstehen.store.database import Database, wait_for_completion
from verstehen.store.entries import (
    ENTRY,
    Entry,
    insert_entry,
)
from verstehen.store.file_mappings import (
    FileMapping,
    PortableAttachment,
    PortableAttachments,
    log_portable,
    prune_portable,
)
from verstehen.store.graph import SourcePlacement
from verstehen.store.jobs import (
    DeliveryKind,
    JobKind,
    JobLink,
    JobStatus,
    JobUsage,
    log_job,
)
from verstehen.store.rewinds import (
    RemovedContent,
    Rewind,
    decides_proposal,
    delete_content,
    discarded_tail,
    insert_rewind,
    outlives_rewind,
    read_entries,
    removal_of,
    rewind_content,
)
from verstehen.store.session_files import backfill_portable, read_portable
from verstehen.store.settings import Settings as AppSettings
from verstehen.store.settings import SettingsStore
from verstehen.store.side_chats import (
    SideAnchor,
    SideExchange,
    SideThread,
    insert_side_exchange,
    insert_side_thread,
    update_side_thread_share,
)
from verstehen.store.syllabi import (
    FolderSyllabus,
    filter_sessions_from_payload,
    prune_session_from_syllabi,
)
from verstehen.store.sync_log import (
    ACTIVE_SYNC_LOG_PREDICATE,
    GRAPH_LEDGER_TABLES,
    SYNCED_SETTINGS_KEYS,
    SyncOp,
    append_sync_log,
    is_code_session,
    is_tombstoned,
    local_device_id,
    prune_unlinked_jobs,
    record_tombstone,
    redact_rewound,
    utc_now,
)
from verstehen.store.usage import UsageRecord, insert_usage

SyncStatus = Literal[
    "disabled", "idle", "syncing", "offline", "update_required", "error"
]

NOT_A_CODE_SESSION = "NOT IN (SELECT id FROM sessions WHERE kind = 'code')"


class InvalidSyncPayloadError(ValueError):
    """Raised when an inbound sync change fails typed validation or ownership checks."""


class SyncState(BaseModel):
    device_id: str
    server_url: str | None = None
    last_pushed_seq: int = 0
    last_pulled_seq: int = 0
    status: SyncStatus = "disabled"
    last_error: str | None = None
    last_sync_at: datetime | None = None
    ssh_user: str | None = None
    ssh_port: int | None = None
    server_device_id: str | None = None


class SyncChange(BaseModel):
    change_seq: int
    entity: str
    op: SyncOp
    entity_id: str
    session_id: str | None = None
    payload: dict[str, Any]
    origin_device_id: str
    origin_seq: int
    created_at: str


class AcceptedChange(BaseModel):
    origin_seq: int
    server_seq: int


class ApplySummary(BaseModel):
    applied: int = 0
    skipped: int = 0
    chats_changed: set[str] = Field(default_factory=set)
    jobs_changed: set[str] = Field(default_factory=set)
    side_chats_changed: set[str] = Field(default_factory=set)
    graph_revision: int | None = None
    syllabi_changed: set[str] = Field(default_factory=set)
    folder_deleted: bool = False
    forked_sessions: list[str] = Field(default_factory=list)
    deferred_session_ids: list[str] = Field(default_factory=list)
    deleted_code_sessions: set[str] = Field(default_factory=set)
    rewound: dict[str, RemovedContent] = Field(default_factory=dict)
    accepted_changes: list[AcceptedChange] = Field(default_factory=list)
    prompt_changes: list[SyncChange] = Field(default_factory=list)


PromptApplyHook = Callable[[list[SyncChange]], Awaitable[dict[str, str | None]]]
PromptRollbackHook = Callable[[], Awaitable[None]]


def _decoded(value: Any) -> Any:
    """Accept JSON kept as text as well as already decoded JSON."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError as error:
            raise ValueError("is not valid JSON") from error
    return value


def _not_text(value: Any) -> Any:
    if isinstance(value, str):
        raise ValueError("must be decoded JSON, not a string")
    return value


NonEmpty = Annotated[str, Field(min_length=1)]


class _SessionRow(BaseModel):
    id: NonEmpty
    title: NonEmpty
    kind: Literal["teach", "practice", "chat", "code"] = "teach"
    created_at: NonEmpty
    updated_at: NonEmpty
    model_account: str | None = None
    model_id: str | None = None
    thinking_level: str | None = None
    archived: bool = False


class _EntryRow(BaseModel):
    session_id: NonEmpty
    entry_id: NonEmpty
    kind: Literal["user", "assistant", "tool_result", "marker"]
    payload: Entry
    created_at: NonEmpty


class _ThreadRow(SideThread):
    id: NonEmpty
    session_id: NonEmpty
    anchor: Annotated[SideAnchor, BeforeValidator(_decoded)]
    created_at: datetime


class _ExchangeRow(SideExchange):
    id: NonEmpty
    thread_id: NonEmpty
    session_id: NonEmpty
    quotes: Annotated[list[str], BeforeValidator(_decoded)] = Field(
        default_factory=list
    )
    created_at: datetime


class _JobRow(BaseModel):
    id: NonEmpty
    kind: JobKind
    input: Annotated[Any, AfterValidator(_not_text)]
    status: JobStatus
    activity: str
    result: Annotated[Any, AfterValidator(_not_text)] = None
    error: str | None = None
    delivery_kind: DeliveryKind | None = None
    usage: JobUsage | None = None
    created_at: NonEmpty
    updated_at: NonEmpty
    owner_device_id: NonEmpty
    attempt: int = Field(ge=1)
    revision: int = Field(ge=0)
    generation: int = Field(default=0, ge=0)


class _ArtifactViewRow(BaseModel):
    entry_id: NonEmpty
    session_id: NonEmpty
    inverted: bool
    updated_at: str | None = None


class _RewindRow(Rewind):
    removed: Annotated[RemovedContent, BeforeValidator(_decoded)]


class _UsageRow(UsageRecord):
    request_id: NonEmpty
    session_id: NonEmpty
    role: NonEmpty
    account: NonEmpty
    model: NonEmpty
    created_at: datetime


class _PositionRow(BaseModel):
    id: NonEmpty
    x: float
    y: float
    updated_at: str | None = None


class _PlacementRow(BaseModel):
    id: NonEmpty
    payload: Annotated[SourcePlacement, BeforeValidator(_decoded)]
    updated_at: str | None = None


class _LedgerRow(BaseModel):
    sync_id: NonEmpty
    payload: Annotated[dict[str, Any], BeforeValidator(_decoded)]


class _SyllabusRow(BaseModel):
    folder_id: NonEmpty
    payload: Annotated[FolderSyllabus, BeforeValidator(_decoded)]
    updated_at: str | None = None


@dataclass(frozen=True)
class _TableSpec:
    table: str
    key: str
    model: type[BaseModel] | None = None
    lww: bool = False
    query: str = ""
    json_columns: tuple[str, ...] = ()
    bool_columns: tuple[str, ...] = ()
    update: tuple[str, ...] | None = None


_SESSION_COLUMNS = ", ".join(_SessionRow.model_fields)
_JOB_COLUMNS = ", ".join(_JobRow.model_fields)

_CONTENT = {
    "entry": _TableSpec(
        "entries",
        "entry_id",
        _EntryRow,
        query="SELECT session_id, entry_id, kind, payload, created_at FROM entries WHERE {scope} ORDER BY session_id, seq",
        json_columns=("payload",),
    ),
    "side_thread": _TableSpec(
        "side_threads",
        "id",
        _ThreadRow,
        lww=True,
        query="SELECT id, session_id, anchor, created_at, share_with_tutor FROM side_threads WHERE {scope} ORDER BY created_at, rowid",
        json_columns=("anchor",),
        bool_columns=("share_with_tutor",),
    ),
    "side_exchange": _TableSpec(
        "side_exchanges",
        "id",
        _ExchangeRow,
        query="SELECT e.id, e.thread_id, t.session_id, e.role, e.text, e.quotes, e.images, "
        "e.model, e.request_id, e.stopped, e.error, e.created_at "
        "FROM side_exchanges e JOIN side_threads t ON t.id = e.thread_id "
        "WHERE {scope} ORDER BY e.thread_id, e.seq",
        json_columns=("quotes", "images"),
        bool_columns=("stopped",),
    ),
    "session_job": _TableSpec(
        "session_jobs",
        "id",
        JobLink,
        query="SELECT * FROM session_jobs WHERE {scope} ORDER BY id",
        bool_columns=("legacy_delivered",),
        update=("cancelled_at",),
    ),
    "artifact_view": _TableSpec(
        "artifact_views",
        "entry_id",
        _ArtifactViewRow,
        lww=True,
        query="SELECT entry_id, session_id, inverted, updated_at FROM artifact_views WHERE {scope}",
        bool_columns=("inverted",),
    ),
    "rewind": _TableSpec(
        "session_rewinds",
        "id",
        _RewindRow,
        query=f"SELECT {', '.join(_RewindRow.model_fields)} FROM session_rewinds WHERE {{scope}} ORDER BY rowid",
        json_columns=("removed",),
    ),
    "usage": _TableSpec(
        "usage",
        "request_id",
        _UsageRow,
        query=f"SELECT {', '.join(_UsageRow.model_fields)} FROM usage WHERE job_id IS NULL AND {{scope}} ORDER BY created_at",
    ),
}

_TABLES = {
    "session": _TableSpec(
        "sessions",
        "id",
        _SessionRow,
        lww=True,
        query=f"SELECT {_SESSION_COLUMNS} FROM sessions ORDER BY created_at, id",
        bool_columns=("archived",),
        update=("title", "model_account", "model_id", "thinking_level", "archived"),
    ),
    "job": _TableSpec(
        "jobs",
        "id",
        _JobRow,
        query=f"SELECT {_JOB_COLUMNS} FROM jobs WHERE EXISTS "
        "(SELECT 1 FROM session_jobs WHERE job_id = jobs.id) ORDER BY created_at, id",
        json_columns=("input", "result", "usage"),
        update=(
            "status",
            "activity",
            "result",
            "error",
            "delivery_kind",
            "usage",
            "updated_at",
            "owner_device_id",
            "attempt",
            "revision",
            "generation",
        ),
    ),
    "job_usage": _TableSpec(
        "usage",
        "request_id",
        _UsageRow,
        query=f"SELECT {', '.join(_UsageRow.model_fields)} FROM usage WHERE job_id IS NOT NULL "
        "ORDER BY created_at, request_id",
    ),
    **_CONTENT,
    "setting": _TableSpec(
        "settings",
        "key",
        lww=True,
        query="SELECT key, value, updated_at FROM settings",
        json_columns=("value",),
    ),
    "file_mapping": _TableSpec("file_mappings", "id", FileMapping, lww=True),
    "portable_attachment": _TableSpec(
        "portable_attachments",
        "id",
        PortableAttachments,
        lww=True,
        query="SELECT id, attachments FROM portable_attachments",
        json_columns=("attachments",),
    ),
    "prompt_override": _TableSpec("sync_prompt_state", "path", lww=True),
    **{
        table: _TableSpec(
            table,
            "sync_id",
            _LedgerRow,
            update=(),
            query=f"SELECT sync_id, payload FROM {table} WHERE sync_id != '' ORDER BY seq",
            json_columns=("payload",),
        )
        for table in GRAPH_LEDGER_TABLES
    },
    "graph_source_placement": _TableSpec(
        "graph_source_placements",
        "id",
        _PlacementRow,
        lww=True,
        query=f"SELECT id, payload, updated_at FROM graph_source_placements WHERE id {NOT_A_CODE_SESSION}",
        json_columns=("payload",),
    ),
    "graph_position": _TableSpec(
        "graph_positions",
        "id",
        _PositionRow,
        lww=True,
        query="SELECT id, x, y, updated_at FROM graph_positions",
    ),
    "folder_syllabus": _TableSpec(
        "folder_syllabi",
        "folder_id",
        _SyllabusRow,
        lww=True,
        query="SELECT folder_id, payload, updated_at FROM folder_syllabi",
        json_columns=("payload",),
    ),
}


_AGENT_PROMPT_SWITCHES = TypeAdapter(dict[str, StrictBool])


def validate_prompt_rel_path(raw: str) -> PurePosixPath:
    pure = PurePosixPath(raw)
    if (
        "\0" in raw
        or "\\" in raw
        or pure.is_absolute()
        or pure.as_posix() != raw
        or ".." in pure.parts
        or pure.suffix != ".md"
    ):
        raise InvalidSyncPayloadError(f"Invalid prompt path: {raw!r}")
    return pure


def _invalid(entity: str, error: ValidationError) -> InvalidSyncPayloadError:
    return InvalidSyncPayloadError(
        f"Invalid payload for {entity}: {error.errors()[0]['msg']}"
    )


def _entity_key(change: SyncChange) -> str:
    return str(change.payload.get(_TABLES[change.entity].key, change.entity_id))


def _payload_entity_id(entity: str, payload: dict[str, Any]) -> str:
    if entity == "side_exchange":
        return f"{payload['thread_id']}:{payload['id']}"
    return str(payload[_TABLES[entity].key])


def _check_setting(change: SyncChange) -> None:
    key = _entity_key(change)
    if key not in SYNCED_SETTINGS_KEYS:
        raise InvalidSyncPayloadError(f"Setting {key!r} is not syncable.")
    if change.op != "upsert":
        return
    value = change.payload.get("value")
    if value is None:
        raise InvalidSyncPayloadError(
            f"Setting {key!r} upsert requires a non-null value."
        )
    if key == "agent.prompts":
        _AGENT_PROMPT_SWITCHES.validate_python(value)
    else:
        AppSettings.model_validate({key: value})


def _check_prompt_override(change: SyncChange) -> None:
    validate_prompt_rel_path(_entity_key(change))
    if change.op == "upsert" and not isinstance(change.payload.get("content"), str):
        raise InvalidSyncPayloadError("Prompt upsert requires string content.")


def validate_inbound_change(change: SyncChange) -> str | None:
    """Validate an inbound change strictly and return its derived session_id (or raise)."""
    entity = change.entity
    spec = _TABLES.get(entity)
    if spec is None:
        raise InvalidSyncPayloadError(f"Unsupported sync entity: {entity!r}")
    try:
        if entity == "setting":
            _check_setting(change)
        elif entity == "prompt_override":
            _check_prompt_override(change)
        elif change.op == "delete":
            if entity in _CONTENT:
                raise InvalidSyncPayloadError(f"{entity} only supports upsert.")
            key = change.payload.get(spec.key, change.entity_id)
            if not isinstance(key, str) or not key:
                raise InvalidSyncPayloadError(f"{entity} delete requires {spec.key}.")
            return key if entity == "session" else None
        else:
            assert spec.model is not None
            parsed = spec.model.model_validate(change.payload)
            if isinstance(parsed, PortableAttachments):
                prefix, _, identifier = parsed.id.partition(":")
                if (
                    parsed.id != change.entity_id
                    or prefix not in ("session", "folder")
                    or not identifier
                ):
                    raise InvalidSyncPayloadError(
                        "Invalid portable attachment identity."
                    )
                return identifier if prefix == "session" else None
            if isinstance(parsed, _UsageRow) and entity == "job_usage":
                if (
                    not parsed.job_id
                    or not parsed.job_attempt
                    or parsed.job_attempt < 1
                ):
                    raise InvalidSyncPayloadError(
                        "Job usage requires a job and attempt."
                    )
                return None
            return getattr(parsed, "id" if entity == "session" else "session_id", None)
    except ValidationError as error:
        raise _invalid(entity, error) from error
    return None


def incoming_rewinds(changes: Iterable[SyncChange]) -> list[Rewind]:
    try:
        return [
            _RewindRow.model_validate(change.payload)
            for change in changes
            if change.entity == "rewind" and change.op == "upsert"
        ]
    except ValidationError as error:
        raise _invalid("rewind", error) from error


class InboundPush:
    """Derive session IDs from validated payloads once, before taking session locks."""

    def __init__(self, changes: list[SyncChange]):
        if any(change.entity == "file_mapping" for change in changes):
            raise InvalidSyncPayloadError(
                "File mappings can only be issued by the server's management API."
            )
        self.changes = [
            change.model_copy(update={"session_id": validate_inbound_change(change)})
            for change in changes
        ]
        self.session_ids = {
            change.session_id
            for change in self.changes
            if change.session_id is not None
        }


async def _rollback_prompts(rollback: PromptRollbackHook) -> None:
    """Run the prompt rollback to completion, then re-raise a cancellation that arrived meanwhile."""
    restoring = asyncio.ensure_future(rollback())
    cancelled = await wait_for_completion(restoring)
    restoring.result()
    if cancelled:
        raise asyncio.CancelledError


async def _write_prompt_hashes(
    connection: Connection, prompt_hashes: dict[str, str | None] | None
) -> None:
    for rel_path, digest in (prompt_hashes or {}).items():
        if digest is None:
            await connection.execute(
                "DELETE FROM sync_prompt_state WHERE path = ?", (rel_path,)
            )
        else:
            await connection.execute(
                "INSERT INTO sync_prompt_state (path, sha256) VALUES (?, ?) "
                "ON CONFLICT(path) DO UPDATE SET sha256 = excluded.sha256",
                (rel_path, digest),
            )


@asynccontextmanager
async def _apply_transaction(
    database: Database,
    summary: ApplySummary,
    on_winners: PromptApplyHook | None,
    on_rollback: PromptRollbackHook | None,
) -> AsyncIterator[Connection]:
    """Keep the winning prompt files and their SQLite hashes in the same commit."""
    written = False
    try:
        async with database.transaction() as connection:
            yield connection
            if summary.prompt_changes and on_winners:
                hashes = await on_winners(summary.prompt_changes)
                written = True
                await _write_prompt_hashes(connection, hashes)
    except BaseException:
        if written and not database.last_tx_committed and on_rollback:
            await _rollback_prompts(on_rollback)
        raise


async def _scalar(
    connection: Connection, sql: str, params: Sequence[object] = ()
) -> Any:
    """The first column of the first row, or None without rows."""
    async with connection.execute(sql, params) as cursor:
        row = await cursor.fetchone()
    return None if row is None else row[0]


async def _changed(
    connection: Connection, sql: str, params: Sequence[object] = ()
) -> bool:
    """Run a write and report whether it changed a row."""
    async with connection.execute(sql, params) as cursor:
        return cursor.rowcount > 0


async def _fetch_dicts(
    connection: Connection,
    sql: str,
    params: Sequence[object] = (),
    *,
    json_columns: Iterable[str] = (),
    bool_columns: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Rows keyed by column name, JSON columns decoded and a missing updated_at stamped now."""
    async with connection.execute(sql, params) as cursor:
        names = [column[0] for column in cursor.description]
        rows = await cursor.fetchall()
    items = [dict(zip(names, row)) for row in rows]
    for item in items:
        for column in json_columns:
            if item[column] is not None:
                item[column] = json.loads(item[column])
        for column in bool_columns:
            item[column] = bool(item[column])
        if "updated_at" in item and item["updated_at"] is None:
            item["updated_at"] = utc_now()
    return items


async def _upsert_row(
    connection: Connection, entity: str, payload: dict[str, Any]
) -> bool:
    """Write only declared columns; an empty update list makes the row append-only."""
    spec = _TABLES[entity]
    columns = (
        tuple(spec.model.model_fields) if spec.model else ("key", "value", "updated_at")
    )
    values = {column: payload.get(column) for column in columns}
    for column in spec.json_columns:
        value = values[column]
        if value is None and column in ("result", "usage"):
            continue
        if not isinstance(value, str) or entity == "setting":
            values[column] = json.dumps(value, separators=(",", ":"))
    for column in spec.bool_columns:
        values[column] = int(bool(values[column]))
    update = (
        spec.update
        if spec.update is not None
        else tuple(column for column in columns if column != spec.key)
    )
    conflict = (
        "DO UPDATE SET "
        + ", ".join(f"{column} = excluded.{column}" for column in update)
        if update
        else "DO NOTHING"
    )
    return await _changed(
        connection,
        f"INSERT INTO {spec.table} ({', '.join(columns)}) "
        f"VALUES ({', '.join('?' for _ in columns)}) ON CONFLICT({spec.key}) {conflict}",
        tuple(values.values()),
    )


async def _touch_session(connection: Connection, session_id: str, stamp: str) -> None:
    await connection.execute(
        "UPDATE sessions SET updated_at = MAX(updated_at, ?) WHERE id = ?",
        (stamp, session_id),
    )


async def get_schema_version(connection: Connection) -> int:
    return int(
        await _scalar(
            connection, "SELECT COALESCE(MAX(number), 0) FROM schema_migrations"
        )
    )


async def _should_apply_lww(
    connection: Connection, entity: str, entity_id: str, server_seq: int
) -> bool:
    return await _changed(
        connection,
        "INSERT INTO sync_versions (entity, entity_id, server_seq) VALUES (?, ?, ?) "
        "ON CONFLICT(entity, entity_id) DO UPDATE SET server_seq = excluded.server_seq "
        "WHERE excluded.server_seq > sync_versions.server_seq",
        (entity, entity_id, server_seq),
    )


async def _write_session(connection: Connection, payload: dict[str, Any]) -> None:
    await _upsert_row(connection, "session", {"kind": "teach", **payload})
    await _touch_session(connection, payload["id"], payload["updated_at"])


async def _write_job_link(connection: Connection, payload: dict[str, Any]) -> bool:
    link = JobLink.model_validate(payload)
    if link.id != f"{link.session_id}:{link.job_id}":
        raise InvalidSyncPayloadError(
            "Job link identity does not match its session and job."
        )
    if await is_tombstoned(connection, "job", link.job_id):
        return False
    return await _changed(
        connection,
        "INSERT INTO session_jobs (id, session_id, job_id, tool_call_id, cancelled_at, legacy_delivered) "
        "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(session_id, tool_call_id) DO UPDATE SET "
        "cancelled_at = excluded.cancelled_at WHERE session_jobs.id = excluded.id "
        "AND excluded.cancelled_at IS NOT NULL AND "
        "(session_jobs.cancelled_at IS NULL OR excluded.cancelled_at < session_jobs.cancelled_at)",
        (
            link.id,
            link.session_id,
            link.job_id,
            link.tool_call_id,
            link.cancelled_at,
            link.legacy_delivered,
        ),
    )


async def _apply_job(
    connection: Connection, change: SyncChange, summary: ApplySummary
) -> bool:
    if change.op != "upsert" or await is_tombstoned(
        connection, "job", change.entity_id
    ):
        return False
    try:
        job = _JobRow.model_validate(change.payload)
    except ValidationError as error:
        raise _invalid("job", error) from error
    if job.id != change.entity_id:
        raise InvalidSyncPayloadError("Job identity does not match its change.")
    rows = await connection.execute_fetchall(
        "SELECT generation, attempt, owner_device_id, status != 'running', revision, updated_at "
        "FROM jobs WHERE id = ?",
        (job.id,),
    )
    rank = (
        job.generation,
        job.attempt,
        job.owner_device_id,
        int(job.status != "running"),
        job.revision,
        job.updated_at,
    )
    if rows and rank <= tuple(next(iter(rows))):
        return False
    await _upsert_row(connection, "job", job.model_dump(mode="json"))
    summary.jobs_changed.update(
        row[0]
        for row in await connection.execute_fetchall(
            "SELECT session_id FROM session_jobs WHERE job_id = ?", (job.id,)
        )
    )
    return True


async def _write_content(
    connection: Connection, entity: str, payload: dict[str, Any], *, fork: bool = False
) -> bool:
    """Insert a session child for a pull, push or conflict copy. Entries also carry delivery information."""
    session_id = payload["session_id"]
    match entity:
        case "entry":
            entry = ENTRY.validate_python(payload["payload"])
            inserted = await insert_entry(connection, session_id, entry)
            if inserted and not fork:
                await _touch_session(
                    connection, session_id, entry.created_at.isoformat()
                )
            return inserted
        case "side_thread":
            thread = _ThreadRow.model_validate(payload)
            return await insert_side_thread(
                connection, session_id, thread
            ) or await update_side_thread_share(
                connection, session_id, thread.id, thread.share_with_tutor
            )
        case "side_exchange":
            return await insert_side_exchange(
                connection, payload["thread_id"], _ExchangeRow.model_validate(payload)
            )
        case "usage":
            return await insert_usage(connection, UsageRecord.model_validate(payload))
        case "session_job":
            return await _write_job_link(connection, payload)
        case "artifact_view":
            return await _upsert_row(connection, entity, payload)
        case _:
            raise ValueError(f"Unknown session content: {entity}")


async def _has_unpushed(connection: Connection, change: SyncChange) -> bool:
    """Whether this device changed the same row again and has not pushed that yet."""
    return bool(
        await _scalar(
            connection,
            "SELECT 1 FROM sync_log WHERE entity = ? AND entity_id = ? "
            "AND origin_device_id = ? AND pushed = 0 LIMIT 1",
            (change.entity, _entity_key(change), await local_device_id(connection)),
        )
    )


async def _confirm_pushed(
    connection: Connection,
    changes: list[SyncChange],
    accepted: list[AcceptedChange],
    summary: ApplySummary,
) -> None:
    """Mark accepted changes pushed, settle their mutable rows in the server's order, and hold
    the watermark before gaps. A row changed again since keeps its newer local value."""
    server_seqs = {item.origin_seq: item.server_seq for item in accepted}
    await connection.execute(
        "UPDATE sync_log SET pushed = 1 WHERE origin_device_id = ? "
        "AND origin_seq IN (SELECT value FROM json_each(?))",
        (await local_device_id(connection), json.dumps(list(server_seqs))),
    )
    for change in changes:
        server_seq = server_seqs.get(change.origin_seq)
        if server_seq is None or not _TABLES[change.entity].lww:
            continue
        if await _has_unpushed(connection, change):
            await _should_apply_lww(
                connection, change.entity, _entity_key(change), server_seq
            )
        else:
            await _apply_one(connection, change, server_seq, summary)
    await connection.execute(
        "UPDATE sync_state SET last_pushed_seq = COALESCE("
        f"(SELECT MIN(change_seq) - 1 FROM sync_log WHERE pushed = 0 AND {ACTIVE_SYNC_LOG_PREDICATE}), "
        "(SELECT MAX(change_seq) FROM sync_log WHERE pushed = 1), 0) WHERE id = 1"
    )


async def _unseen_conflicts(
    connection: Connection,
    changes: list[SyncChange],
    origin_device_id: str,
    pulled_seq: int,
) -> set[str]:
    """Sessions whose pushed history meets history the pushing device has not pulled yet.
    Only that device can resolve it, so its next pull must come first."""
    pushed = {
        change.session_id
        for change in changes
        if change.entity in ("entry", "side_exchange", "rewind")
    }
    rows = await connection.execute_fetchall(
        "SELECT DISTINCT session_id FROM sync_log WHERE change_seq > ? "
        "AND origin_device_id != ? AND session_id IN (SELECT value FROM json_each(?)) "
        "AND (entity IN ('entry', 'side_exchange', 'rewind') "
        "OR (entity = 'session' AND op = 'delete')) "
        f"AND {ACTIVE_SYNC_LOG_PREDICATE}",
        (pulled_seq, origin_device_id, json.dumps(sorted(s for s in pushed if s))),
    )
    return {row[0] for row in rows}


def _updated_at(change: SyncChange) -> str:
    return change.payload.get("updated_at") or change.created_at


async def _tombstone(
    connection: Connection, change: SyncChange, entity: str, entity_id: str
) -> None:
    await record_tombstone(
        connection,
        entity=entity,
        entity_id=entity_id,
        origin_device_id=change.origin_device_id,
        deleted_at=change.created_at,
    )


async def _is_rewound(connection: Connection, change: SyncChange) -> bool:
    """Whether a rewind deleted this row, or the entry or side thread it belongs to."""
    match change.entity:
        case "artifact_view":
            return await is_tombstoned(connection, "entry", change.payload["entry_id"])
        case "side_exchange" if await is_tombstoned(
            connection, "side_thread", change.payload["thread_id"]
        ):
            return True
        case "session_job":
            session_id = change.payload["session_id"]
            call_id = change.payload["tool_call_id"]
            if await is_tombstoned(connection, "job_call", f"{session_id}:{call_id}"):
                await _tombstone(connection, change, "session_job", change.entity_id)
                return True
            return await is_tombstoned(connection, "session_job", change.entity_id)
        case "entry" | "side_thread" | "side_exchange":
            return await is_tombstoned(connection, change.entity, change.entity_id)
        case _:
            return False


async def _unpushed_content(
    connection: Connection, session_id: str, device_id: str
) -> RemovedContent:
    """The session's own entries, threads, and exchanges the server has never seen."""
    rows = await connection.execute_fetchall(
        "SELECT entity, entity_id FROM sync_log WHERE session_id = ? AND pushed = 0 "
        "AND origin_device_id = ? AND op = 'upsert'",
        (session_id, device_id),
    )
    ids: dict[str, list[str]] = {"entry": [], "side_thread": [], "side_exchange": []}
    for entity, entity_id in rows:
        if entity in ids:
            ids[entity].append(entity_id)
    return RemovedContent(
        entries=ids["entry"],
        side_threads=ids["side_thread"],
        side_exchanges=ids["side_exchange"],
    )


async def _known_rewinds(
    connection: Connection, session_id: str, device_id: str
) -> tuple[RemovedContent, RemovedContent]:
    """What this device's unpushed rewinds deleted, and what every other known rewind did."""
    pending, others = RemovedContent(), RemovedContent()
    for removed, unpushed in await connection.execute_fetchall(
        "SELECT r.removed, EXISTS (SELECT 1 FROM sync_log l WHERE l.entity = 'rewind' "
        "AND l.entity_id = r.id AND l.pushed = 0 AND l.origin_device_id = ?) "
        "FROM session_rewinds r WHERE r.session_id = ?",
        (device_id, session_id),
    ):
        content = RemovedContent.model_validate_json(removed)
        if unpushed:
            pending = pending.merged(content)
        else:
            others = others.merged(content)
    return pending, others


def _touches_thread(removed: RemovedContent, thread_id: str) -> bool:
    return any(item.startswith(f"{thread_id}:") for item in removed.side_exchanges)


@dataclass
class _PulledContinuations:
    """How pulled entries and side exchanges meet this device's unpushed rewinds.
    `set_aside` holds the change_seqs that continue history only the server still has, which it will
    copy itself. `sessions` and `threads` got a continuation that stays."""

    set_aside: set[int] = field(default_factory=set)
    sessions: set[str] = field(default_factory=set)
    threads: set[tuple[str, str]] = field(default_factory=set)


async def _pulled_continuations(
    connection: Connection, changes: list[SyncChange], device_id: str
) -> _PulledContinuations:
    found = _PulledContinuations()
    incoming: dict[str, RemovedContent] = {}
    for rewind in incoming_rewinds(changes):
        incoming[rewind.session_id] = incoming.get(
            rewind.session_id, RemovedContent()
        ).merged(rewind.removed)
    by_session: dict[str, list[SyncChange]] = {}
    for change in changes:
        if change.op != "upsert" or change.entity not in ("entry", "side_exchange"):
            continue
        if session_id := change.payload.get("session_id") or change.session_id:
            by_session.setdefault(session_id, []).append(change)
    for session_id, session_changes in by_session.items():
        own, others = await _known_rewinds(connection, session_id, device_id)
        pending = (
            own.without(others)
            .without(incoming.get(session_id, RemovedContent()))
            .without(await _unpushed_content(connection, session_id, device_id))
        )
        local = await read_entries(connection, session_id) if pending.entries else []
        for change in session_changes:
            if change.entity == "entry":
                if pending.entries and not outlives_rewind(
                    ENTRY.validate_python(change.payload["payload"]), local
                ):
                    found.set_aside.add(change.change_seq)
                else:
                    found.sessions.add(session_id)
                continue
            thread_id = change.payload["thread_id"]
            if _touches_thread(pending, thread_id):
                found.set_aside.add(change.change_seq)
            elif _touches_thread(own, thread_id):
                found.threads.add((session_id, thread_id))
    return found


async def _kept_decisions(
    connection: Connection,
    session_ids: set[str],
    changes: list[SyncChange],
    device_id: str,
) -> list[str]:
    """This device's unpushed decisions on proposals the server still has. They stay with their
    cards and fork nothing, unless the server already has its own decision."""
    gone = {i for rewind in incoming_rewinds(changes) for i in rewind.removed.entries}
    pulled = {change.entity_id for change in changes if change.entity == "entry"}
    kept: list[str] = []
    for session_id in sorted(session_ids):
        unpushed = set(
            (await _unpushed_content(connection, session_id, device_id)).entries
        )
        if not unpushed:
            continue
        entries = await read_entries(connection, session_id)
        synced = [e for e in entries if e.entry_id not in unpushed | gone]
        kept += [
            entry.entry_id
            for entry in entries
            if entry.entry_id in unpushed - pulled and decides_proposal(entry, synced)
        ]
    return kept


async def _move_last(connection: Connection, entry_ids: list[str]) -> None:
    """Put unpushed entries after the pulled ones, where the server will append them."""
    for entry_id in entry_ids:
        await connection.execute(
            "UPDATE entries SET seq = (SELECT MAX(e.seq) + 1 FROM entries e "
            "WHERE e.session_id = entries.session_id) WHERE entry_id = ?",
            (entry_id,),
        )


async def _copy_diverged_threads(
    connection: Connection,
    threads: set[tuple[str, str]],
    device_id: str,
    summary: ApplySummary,
) -> None:
    """Both devices rewound and then continued these side threads: move this device's unpushed
    exchanges to a conflict copy, so the original holds one continuation everywhere."""
    diverged: dict[str, RemovedContent] = {}
    for session_id, thread_id in sorted(threads):
        rows = await connection.execute_fetchall(
            "SELECT thread_id || ':' || id FROM side_exchanges WHERE thread_id = ? "
            "AND EXISTS (SELECT 1 FROM sync_log l WHERE l.session_id = ? AND l.pushed = 0 "
            "AND l.entity = 'side_exchange' AND l.origin_device_id = ? "
            "AND l.entity_id = side_exchanges.thread_id || ':' || side_exchanges.id) "
            "ORDER BY seq",
            (thread_id, session_id, device_id),
        )
        if ids := [row[0] for row in rows]:
            diverged[session_id] = diverged.get(session_id, RemovedContent()).merged(
                RemovedContent(side_exchanges=ids)
            )
    for session_id, own in diverged.items():
        fork_id = await _copy_session(
            connection, session_id, device_id, "Conflict copy"
        )
        assert fork_id is not None
        await delete_content(connection, session_id, own)
        summary.forked_sessions.append(fork_id)
        summary.chats_changed.add(fork_id)
        summary.side_chats_changed.add(session_id)
        summary.rewound[session_id] = own


async def _content_after(
    connection: Connection, session_id: str, removed: RemovedContent
) -> RemovedContent:
    """Everything this device holds from the rewound point on, including what the rewind never saw."""
    entries = await read_entries(connection, session_id)
    gone = set(removed.entries)
    first = next((e.entry_id for e in entries if e.entry_id in gone), None)
    content = await removal_of(
        connection,
        session_id,
        entries,
        discarded_tail(entries, first) if first is not None else [],
    )
    for thread_id, exchange_id in await connection.execute_fetchall(
        "SELECT e.thread_id, e.id FROM side_exchanges e "
        "JOIN side_threads t ON t.id = e.thread_id WHERE t.session_id = ? "
        "AND e.seq >= (SELECT MIN(f.seq) FROM side_exchanges f WHERE f.thread_id = e.thread_id "
        "AND f.thread_id || ':' || f.id IN (SELECT value FROM json_each(?))) "
        "ORDER BY e.thread_id, e.seq",
        (session_id, json.dumps(removed.side_exchanges)),
    ):
        content = content.merged(
            RemovedContent(side_exchanges=[f"{thread_id}:{exchange_id}"])
        )
    return content


async def _apply_rewind(
    connection: Connection,
    payload: dict[str, Any],
    change: SyncChange,
    summary: ApplySummary,
    *,
    on_server: bool,
) -> bool:
    """Delete what another device rewound. Work it never saw is copied to its own session first."""
    rewind = _RewindRow.model_validate(payload)
    session_id, device_id = rewind.session_id, await local_device_id(connection)
    if not await _scalar(
        connection, "SELECT 1 FROM sessions WHERE id = ?", (session_id,)
    ) or await _scalar(
        connection, "SELECT 1 FROM session_rewinds WHERE id = ?", (rewind.id,)
    ):
        return False
    unseen = (await _content_after(connection, session_id, rewind.removed)).without(
        rewind.removed
    )
    if not on_server:
        local = await _unpushed_content(connection, session_id, device_id)
        unseen = RemovedContent(
            entries=[i for i in unseen.entries if i in local.entries],
            side_threads=[i for i in unseen.side_threads if i in local.side_threads],
            side_exchanges=[
                i for i in unseen.side_exchanges if i in local.side_exchanges
            ],
            jobs=unseen.jobs,
            job_calls=unseen.job_calls,
        )
    if unseen.entries or unseen.side_exchanges:
        fork_id = await _copy_session(
            connection, session_id, device_id, "Conflict copy"
        )
        assert fork_id is not None
        summary.forked_sessions.append(fork_id)
        summary.chats_changed.add(fork_id)
    await delete_content(
        connection,
        session_id,
        rewind.removed,
        origin_device_id=change.origin_device_id,
    )
    await insert_rewind(connection, rewind)
    if unseen != RemovedContent():
        if on_server:
            await rewind_content(connection, uuid4().hex, session_id, unseen)
        else:
            await delete_content(connection, session_id, unseen)
    await _touch_session(connection, session_id, rewind.created_at.isoformat())
    summary.rewound[session_id] = (
        summary.rewound.get(session_id, RemovedContent())
        .merged(rewind.removed)
        .merged(unseen)
    )
    summary.chats_changed.add(session_id)
    summary.side_chats_changed.add(session_id)
    summary.jobs_changed.add(session_id)
    return True


async def _apply_content(
    connection: Connection,
    change: SyncChange,
    server_seq: int,
    summary: ApplySummary,
    strict_ownership: bool,
) -> bool:
    entity, payload = change.entity, change.payload
    session_id = payload.get("session_id") or change.session_id
    if change.op != "upsert" or (
        session_id and await is_tombstoned(connection, "session", session_id)
    ):
        return False
    if entity == "rewind":
        return await _apply_rewind(
            connection, payload, change, summary, on_server=strict_ownership
        )
    if await _is_rewound(connection, change):
        if strict_ownership and session_id is not None:
            await redact_rewound(connection, session_id)
        return False
    if entity == "side_exchange":
        thread_id = payload["thread_id"]
        owner = await _scalar(
            connection, "SELECT session_id FROM side_threads WHERE id = ?", (thread_id,)
        )
        if owner is None or (session_id and owner != session_id):
            if strict_ownership:
                raise InvalidSyncPayloadError(
                    f"side_thread {thread_id!r} does not belong to session {session_id!r}."
                )
            return False
        session_id = owner
        payload = {**payload, "session_id": owner}
    elif entity in ("artifact_view", "side_thread"):
        if not await _should_apply_lww(
            connection, entity, _entity_key(change), server_seq
        ):
            return False
        if entity == "artifact_view":
            payload = {**payload, "updated_at": _updated_at(change)}
        elif not strict_ownership and await _has_unpushed(connection, change):
            return False
    assert session_id is not None
    if not await _write_content(connection, entity, payload):
        return False
    if entity in ("side_thread", "side_exchange"):
        summary.side_chats_changed.add(session_id)
    elif entity == "session_job":
        summary.jobs_changed.add(session_id)
    elif entity != "usage":
        summary.chats_changed.add(session_id)
    return True


async def _delete_graph_row(
    connection: Connection, summary: ApplySummary, table: str, column: str, key: str
) -> bool:
    deleted = await _changed(
        connection, f"DELETE FROM {table} WHERE {column} = ?", (key,)
    )
    if deleted:
        summary.graph_revision = 0
    return deleted


async def _apply_graph_ledger_row(
    connection: Connection, summary: ApplySummary, change: SyncChange
) -> bool:
    entity, payload = change.entity, change.payload
    sync_id = _entity_key(change)
    if change.op == "upsert":
        if await is_tombstoned(connection, entity, sync_id):
            return False
        inserted = await _upsert_row(
            connection, entity, {**payload, "sync_id": sync_id}
        )
        if inserted:
            summary.graph_revision = 0
        return inserted
    await _tombstone(connection, change, entity, sync_id)
    deleted = await _delete_graph_row(connection, summary, entity, "sync_id", sync_id)
    if entity == "graph_sources" and (source_id := payload.get("source_id")):
        await connection.execute(
            "DELETE FROM usage WHERE session_id = ?", (str(source_id),)
        )
    if entity == "graph_source_folders" and (
        isinstance(folder_id := payload.get("folder_id"), str) and folder_id
    ):
        await _tombstone(connection, change, "graph_source_folder_id", folder_id)
        if await _changed(
            connection, "DELETE FROM folder_syllabi WHERE folder_id = ?", (folder_id,)
        ):
            summary.syllabi_changed.add(folder_id)
        await connection.execute(
            "DELETE FROM portable_attachments WHERE id = ?", (f"folder:{folder_id}",)
        )
        summary.folder_deleted = True
    return deleted


async def _apply_one(
    connection: Connection,
    change: SyncChange,
    server_seq: int,
    summary: ApplySummary,
    *,
    strict_ownership: bool = False,
) -> bool:
    entity, payload = change.entity, change.payload
    spec = _TABLES.get(entity)
    if spec is None:
        return False
    if entity == "job":
        return await _apply_job(connection, change, summary)
    if entity == "job_usage":
        return change.op == "upsert" and await insert_usage(
            connection, _UsageRow.model_validate(payload)
        )
    if entity in _CONTENT:
        try:
            return await _apply_content(
                connection, change, server_seq, summary, strict_ownership
            )
        except ValidationError as error:
            raise _invalid(entity, error) from error
    if entity in GRAPH_LEDGER_TABLES:
        return await _apply_graph_ledger_row(connection, summary, change)

    key = _entity_key(change)
    if entity == "session":
        if change.op == "delete":
            await _tombstone(connection, change, entity, key)
            job_ids = [
                str(row[0])
                for row in await connection.execute_fetchall(
                    "SELECT DISTINCT job_id FROM session_jobs WHERE session_id = ?",
                    (key,),
                )
            ]
            if await is_code_session(connection, key):
                summary.deleted_code_sessions.add(key)
                await _delete_graph_row(
                    connection, summary, "graph_source_placements", "id", key
                )
            summary.jobs_changed.add(key)
            await connection.execute("DELETE FROM sessions WHERE id = ?", (key,))
            await prune_unlinked_jobs(
                connection, job_ids, origin_device_id=change.origin_device_id
            )
            await connection.execute(
                "DELETE FROM portable_attachments WHERE id = ?", (f"session:{key}",)
            )
            pruned = await prune_session_from_syllabi(connection, key)
            summary.syllabi_changed.update(pruned)
            summary.chats_changed.add(key)
            return True
        if await is_tombstoned(connection, entity, key):
            return False
    if entity == "setting" and key not in SYNCED_SETTINGS_KEYS:
        return False
    if not await _should_apply_lww(connection, entity, key, server_seq):
        return False

    match entity:
        case "session":
            await _write_session(connection, {**payload, "id": key})
            summary.chats_changed.add(key)
        case "setting":
            if change.op == "delete":
                await connection.execute("DELETE FROM settings WHERE key = ?", (key,))
            else:
                await _upsert_row(
                    connection,
                    entity,
                    {**payload, "key": key, "updated_at": _updated_at(change)},
                )
        case "file_mapping" | "portable_attachment":
            if entity == "portable_attachment":
                prefix, _, identifier = key.partition(":")
                if (
                    prefix == "session"
                    and await is_tombstoned(connection, "session", identifier)
                    or prefix == "folder"
                    and await is_tombstoned(
                        connection, "graph_source_folder_id", identifier
                    )
                ):
                    return False
            if change.op == "delete":
                await connection.execute(
                    f"DELETE FROM {spec.table} WHERE id = ?", (key,)
                )
                if entity == "file_mapping":
                    await prune_portable(connection, key, log_sync=False)
            else:
                assert spec.model is not None
                parsed = spec.model.model_validate({**payload, "id": key})
                await _upsert_row(connection, entity, parsed.model_dump(mode="json"))
                if isinstance(parsed, FileMapping):
                    await backfill_portable(connection, parsed)
            if entity == "portable_attachment" and key.startswith("session:"):
                summary.chats_changed.add(key.removeprefix("session:"))
        case "prompt_override":
            summary.prompt_changes.append(change)
        case "graph_position" | "graph_source_placement":
            if change.op == "delete":
                return await _delete_graph_row(
                    connection, summary, spec.table, spec.key, key
                )
            await _upsert_row(
                connection,
                entity,
                {**payload, "id": key, "updated_at": _updated_at(change)},
            )
            summary.graph_revision = 0
        case "folder_syllabus":
            if change.op == "delete":
                deleted = await _changed(
                    connection, "DELETE FROM folder_syllabi WHERE folder_id = ?", (key,)
                )
                if deleted:
                    summary.syllabi_changed.add(key)
                return deleted
            if await is_tombstoned(connection, "graph_source_folder_id", key):
                return False
            async with connection.execute(
                "SELECT entity_id FROM sync_tombstones WHERE entity = 'session'"
            ) as cursor:
                dead_sessions = {row[0] for row in await cursor.fetchall()}
            raw_payload = payload.get("payload")
            cleaned_payload = (
                filter_sessions_from_payload(raw_payload, dead_sessions)
                if isinstance(raw_payload, (str, dict)) and dead_sessions
                else raw_payload
            )
            await _upsert_row(
                connection,
                entity,
                {
                    **payload,
                    "payload": cleaned_payload,
                    "folder_id": key,
                    "updated_at": _updated_at(change),
                },
            )
            summary.syllabi_changed.add(key)
    return True


# Graph organization repair after folders are deleted on another device.


async def _bump_graph_revision(connection: Connection) -> int:
    await connection.execute("UPDATE graph_revision SET revision = revision + 1")
    return int(await _scalar(connection, "SELECT revision FROM graph_revision"))


async def _reconcile_synced_organization(connection: Connection) -> bool:
    """Clear parent or placement links targeting folders deleted by sync."""
    dead_ids = await _scalar(
        connection,
        "SELECT json_group_array(entity_id) FROM ("
        "SELECT entity_id FROM sync_tombstones WHERE entity = 'graph_source_folder_id' "
        "EXCEPT SELECT json_extract(payload, '$.id') FROM graph_source_folders)",
    )
    if dead_ids == "[]":
        return False
    repaired = False
    for table, link in (
        ("graph_source_folders", "parent_id"),
        ("graph_source_placements", "folder_id"),
    ):
        repaired |= await _changed(
            connection,
            f"UPDATE {table} SET payload = json_set(payload, '$.{link}', NULL) "
            f"WHERE json_extract(payload, '$.{link}') IN (SELECT value FROM json_each(?))",
            (dead_ids,),
        )
    return repaired


async def _reconcile_graph(connection: Connection, summary: ApplySummary) -> None:
    if summary.graph_revision is None and not summary.folder_deleted:
        return
    repaired = await _reconcile_synced_organization(connection)
    if summary.graph_revision is not None or repaired:
        summary.graph_revision = await _bump_graph_revision(connection)


def _parents_first(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order folder rows so a parent precedes its children in the initial snapshot."""
    by_id = {row["payload"].get("id"): row for row in rows}
    ordered: list[dict[str, Any]] = []
    placed: set[str] = set()

    def place(row: dict[str, Any]) -> None:
        if row["sync_id"] in placed:
            return
        placed.add(row["sync_id"])
        if parent := by_id.get(row["payload"].get("parent_id")):
            place(parent)
        ordered.append(row)

    for row in rows:
        place(row)
    return ordered


async def _snapshot_rows(
    connection: Connection, fork_session: str | None = None
) -> AsyncIterator[tuple[str, dict[str, Any]]]:
    """Read all synced rows, or only a fork's children, in dependency order. Usage moves instead of being copied."""
    tables = _CONTENT if fork_session is not None else _TABLES
    scope = (
        "session_id = ?"
        if fork_session is not None
        else f"session_id {NOT_A_CODE_SESSION}"
    )
    for entity, spec in tables.items():
        if not spec.query or (
            fork_session is not None and entity in ("usage", "rewind")
        ):
            continue
        rows = await _fetch_dicts(
            connection,
            spec.query.format(scope=scope),
            (fork_session,) if fork_session is not None else (),
            json_columns=spec.json_columns,
            bool_columns=spec.bool_columns,
        )
        if entity == "graph_source_folders":
            rows = _parents_first(rows)
        for row in rows:
            if entity != "setting" or row["key"] in SYNCED_SETTINGS_KEYS:
                yield entity, row


async def _log_upsert(
    connection: Connection, entity: str, payload: dict[str, Any], device_id: str
) -> str:
    entity_id = _payload_entity_id(entity, payload)
    await append_sync_log(
        connection,
        entity=entity,
        op="upsert",
        entity_id=entity_id,
        session_id=(
            None
            if entity == "job_usage"
            else payload["id"]
            if entity == "session"
            else payload["id"].removeprefix("session:")
            if entity == "portable_attachment" and payload["id"].startswith("session:")
            else payload.get("session_id")
        ),
        payload=payload,
        origin_device_id=device_id,
    )
    return entity_id


# Fork on conflict: copy the laptop's own timeline into a new session, then drop it from the original.

_FORK_ID_FIELDS = ("entry", "side_thread")
_FORKED_MARKER_LINKS = (
    "first_kept_entry_id",
    "last_summarized_entry_id",
    "thread_id",
)


def _relinked(
    values: dict[str, Any], keys: Iterable[str], new_ids: dict[str, str]
) -> dict[str, Any]:
    return {
        key: new_ids[value]
        if key in keys and isinstance(value, str) and value in new_ids
        else value
        for key, value in values.items()
    }


def _copy_for_fork(
    entity: str, payload: dict[str, Any], fork_id: str, new_ids: dict[str, str]
) -> dict[str, Any] | None:
    """The payload re-keyed into the fork; None when the row points at something not copied."""
    copied = {**payload, "session_id": fork_id}
    if entity == "entry":
        entry = {**payload["payload"], "entry_id": new_ids[payload["entry_id"]]}
        if entry.get("kind") == "marker" and isinstance(entry.get("details"), dict):
            entry["details"] = _relinked(
                entry["details"], _FORKED_MARKER_LINKS, new_ids
            )
        copied.update(entry_id=entry["entry_id"], payload=entry)
    elif entity == "side_thread":
        copied.update(
            id=new_ids[payload["id"]],
            anchor=_relinked(payload["anchor"], ("entry_id",), new_ids),
        )
    elif entity == "side_exchange":
        copied["thread_id"] = new_ids[payload["thread_id"]]
    elif entity == "session_job":
        copied["id"] = f"{fork_id}:{payload['job_id']}"
    elif entity == "artifact_view":
        if payload["entry_id"] not in new_ids:
            return None
        copied["entry_id"] = new_ids[payload["entry_id"]]
    return copied


async def _strip_unpushed_side_threads(
    connection: Connection, unpushed_scope: str, scope_params: tuple[str, ...]
) -> None:
    """Drop threads left without exchanges. A thread that keeps some was pushed before,
    so only its Send to main choice is unpushed; it stays, like a title edit."""
    await connection.execute(
        "DELETE FROM side_threads WHERE id IN (SELECT entity_id FROM sync_log "
        f"WHERE entity = 'side_thread' AND {unpushed_scope}) "
        "AND id NOT IN (SELECT thread_id FROM side_exchanges)",
        scope_params,
    )


async def _copy_session(
    connection: Connection, session_id: str, device_id: str, label: str
) -> str | None:
    """Clone this device's timeline as '<Title> (<label>)', logged for every other device."""
    sessions = await _fetch_dicts(
        connection,
        f"SELECT {_SESSION_COLUMNS} FROM sessions WHERE id = ?",
        (session_id,),
        bool_columns=_TABLES["session"].bool_columns,
    )
    if not sessions:
        return None
    fork_id = uuid4().hex
    fork = {
        **sessions[0],
        "id": fork_id,
        "title": f"{sessions[0]['title']} ({label})",
        "updated_at": utc_now(),
    }
    content = [row async for row in _snapshot_rows(connection, session_id)]
    new_ids = {
        _payload_entity_id(entity, payload): uuid4().hex
        for entity, payload in content
        if entity in _FORK_ID_FIELDS
    }

    await _write_session(connection, fork)
    await _log_upsert(connection, "session", fork, device_id)
    await log_portable(
        connection,
        f"session:{fork_id}",
        [
            PortableAttachment(path=item.path, kind=item.kind)
            for item in await read_portable(connection, f"session:{session_id}")
        ],
    )
    for entity, payload in content:
        copied = _copy_for_fork(entity, payload, fork_id, new_ids)
        if copied is not None:
            if entity == "session_job":
                await log_job(connection, copied["job_id"])
            await _write_content(connection, entity, copied, fork=True)
            await _log_upsert(connection, entity, copied, device_id)
    return fork_id


async def _fork_session_in_transaction(
    connection: Connection,
    session_id: str,
    device_id: str,
    kept_entries: list[str],
) -> str | None:
    """Copy a session's local timeline to '<Title> (Laptop copy)' and strip its unpushed rows.
    The original keeps its unpushed title, model, rewinds, and `kept_entries`, so devices converge."""
    fork_id = await _copy_session(connection, session_id, device_id, "Laptop copy")
    if fork_id is None:
        return None
    unpushed_scope = (
        "pushed = 0 AND session_id = ? AND origin_device_id = ? "
        "AND entity NOT IN ('session', 'rewind', 'portable_attachment') "
        "AND NOT (entity = 'entry' AND entity_id IN (SELECT value FROM json_each(?)))"
    )
    scope_params = (session_id, device_id, json.dumps(kept_entries))
    for row in await _fetch_dicts(
        connection,
        f"SELECT entity, entity_id FROM sync_log WHERE {unpushed_scope}",
        scope_params,
    ):
        entity, entity_id = row["entity"], row["entity_id"]
        if entity == "usage":
            moved = await _fetch_dicts(
                connection,
                f"UPDATE usage SET session_id = ? WHERE session_id = ? AND request_id = ? RETURNING {', '.join(_UsageRow.model_fields)}",
                (fork_id, session_id, entity_id),
            )
            if moved:
                await _log_upsert(connection, "usage", moved[0], device_id)
        elif entity == "side_exchange":
            thread_id, _, exchange_id = entity_id.partition(":")
            await connection.execute(
                "DELETE FROM side_exchanges WHERE thread_id = ? AND id = ?",
                (thread_id, exchange_id),
            )
        elif entity == "session_job":
            continue
        elif entity != "side_thread" and (spec := _CONTENT.get(entity)):
            await connection.execute(
                f"DELETE FROM {spec.table} WHERE session_id = ? AND {spec.key} = ?",
                (session_id, entity_id),
            )
    await connection.execute(
        "UPDATE session_jobs SET cancelled_at = NULL WHERE id IN (SELECT entity_id FROM sync_log "
        f"WHERE entity = 'session_job' AND {unpushed_scope} "
        "AND json_extract(payload, '$.cancelled_at') IS NOT NULL)",
        scope_params,
    )
    await connection.execute(
        "DELETE FROM session_jobs WHERE id IN (SELECT entity_id FROM sync_log "
        f"WHERE entity = 'session_job' AND {unpushed_scope} "
        "AND json_extract(payload, '$.cancelled_at') IS NULL) AND NOT EXISTS ("
        "SELECT 1 FROM sync_log WHERE entity = 'session_job' AND pushed = 1 "
        "AND entity_id = session_jobs.id)",
        scope_params,
    )
    await _strip_unpushed_side_threads(connection, unpushed_scope, scope_params)
    await connection.execute(
        f"DELETE FROM sync_log WHERE {unpushed_scope} AND NOT (entity = 'side_thread' "
        "AND entity_id IN (SELECT id FROM side_threads))",
        scope_params,
    )
    return fork_id


async def _reset_server_sync_metadata(connection: Connection) -> None:
    """Drop cursors, per-entity server versions, and pushed flags tied to one server."""
    await connection.execute("DELETE FROM file_mappings")
    await connection.execute("DELETE FROM portable_attachments")
    await connection.execute(
        "UPDATE sync_state SET last_pushed_seq = 0, last_pulled_seq = 0, "
        "last_sync_at = NULL WHERE id = 1"
    )
    await connection.execute("DELETE FROM sync_versions")
    await connection.execute("DELETE FROM sync_prompt_state")
    await connection.execute("UPDATE sync_log SET pushed = 0")


def _blank_to_none(value: str | None) -> str | None:
    return (value or "").strip() or None


async def _select_changes(
    connection: Connection, where: str, params: Sequence[object], limit: int
) -> list[SyncChange]:
    rows = await _fetch_dicts(
        connection,
        f"SELECT {', '.join(SyncChange.model_fields)} FROM sync_log "
        f"WHERE {where} AND {ACTIVE_SYNC_LOG_PREDICATE} ORDER BY change_seq ASC LIMIT ?",
        (*params, limit),
        json_columns=("payload",),
    )
    return [SyncChange.model_validate(row) for row in rows]


async def _revive_linked_jobs(
    connection: Connection,
    changes: Sequence[SyncChange],
    *,
    excluded_sessions: set[str] | None = None,
) -> None:
    """Clear a job tombstone when a live conversation link arrives with the job in the same batch."""
    excluded = excluded_sessions or set()
    job_upserts = {
        change.entity_id
        for change in changes
        if change.entity == "job" and change.op == "upsert"
    }
    if not job_upserts:
        return
    for change in changes:
        if change.entity != "session_job" or change.op != "upsert":
            continue
        job_id = str(change.payload["job_id"])
        session_id = change.payload.get("session_id") or change.session_id
        if (
            job_id not in job_upserts
            or session_id in excluded
            or (session_id and await is_tombstoned(connection, "session", session_id))
            or await _is_rewound(connection, change)
        ):
            continue
        await connection.execute(
            "DELETE FROM sync_tombstones WHERE entity = 'job' AND entity_id = ?",
            (job_id,),
        )


async def _job_sessions(
    connection: Connection, job_ids: set[str]
) -> dict[str, set[str]]:
    linked: dict[str, set[str]] = {}
    if job_ids:
        for job_id, session_id in await connection.execute_fetchall(
            "SELECT job_id, session_id FROM session_jobs WHERE job_id IN "
            "(SELECT value FROM json_each(?))",
            (json.dumps(sorted(job_ids)),),
        ):
            linked.setdefault(job_id, set()).add(session_id)
    return linked


class SyncStore:
    """Own sync state, changelog queries, tombstones, and idempotent remote apply."""

    def __init__(self, database: Database):
        self.database = database
        self.configure_committed = False

    async def schema_version(self) -> int:
        async with self.database.read() as connection:
            return await get_schema_version(connection)

    async def device_id(self) -> str:
        async with self.database.read() as connection:
            return await local_device_id(connection)

    async def read_state(self) -> SyncState:
        async with self.database.read() as connection:
            rows = await _fetch_dicts(
                connection,
                f"SELECT {', '.join(SyncState.model_fields)} FROM sync_state WHERE id = 1",
            )
        return SyncState.model_validate(rows[0])

    async def configure(
        self,
        server_url: str,
        *,
        ssh_user: str | None = None,
        ssh_port: int | None = None,
        server_device_id: str | None = None,
    ) -> SyncState:
        """Save the server; a different server starts from clean sync metadata."""
        cleaned = server_url.strip().rstrip("/")
        entered = False
        try:
            async with self.database.transaction() as connection:
                entered = True
                known_url = await _scalar(
                    connection, "SELECT server_url FROM sync_state WHERE id = 1"
                )
                if known_url != cleaned:
                    await _reset_server_sync_metadata(connection)
                await connection.execute(
                    "UPDATE sync_state SET server_url = ?, status = 'idle', last_error = NULL, "
                    "ssh_user = ?, ssh_port = ?, server_device_id = ? "
                    "WHERE id = 1",
                    (
                        cleaned,
                        _blank_to_none(ssh_user),
                        ssh_port,
                        _blank_to_none(server_device_id),
                    ),
                )
        finally:
            self.configure_committed = entered and self.database.last_tx_committed
        return await self.read_state()

    async def update_ssh_meta(
        self,
        ssh_user: str | None,
        ssh_port: int | None,
        server_device_id: str | None = None,
    ) -> SyncState:
        """Save SSH details; a given server_device_id replaces the stored one."""
        async with self.database.transaction() as connection:
            await connection.execute(
                "UPDATE sync_state SET ssh_user = ?, ssh_port = ?, "
                "server_device_id = COALESCE(?, server_device_id) WHERE id = 1",
                (_blank_to_none(ssh_user), ssh_port, server_device_id),
            )
        return await self.read_state()

    async def clear_config(self) -> SyncState:
        """Forget the server and everything learned from it; local data stays."""
        async with self.database.transaction() as connection:
            await _reset_server_sync_metadata(connection)
            await connection.execute(
                "UPDATE sync_state SET server_url = NULL, status = 'disabled', "
                "last_error = NULL, ssh_user = NULL, ssh_port = NULL, "
                "server_device_id = NULL WHERE id = 1"
            )
        return await self.read_state()

    async def update_state(
        self,
        *,
        status: SyncStatus | None = None,
        last_error: str | None = None,
        clear_error: bool = False,
        last_sync_at: datetime | None = None,
        last_pushed_seq: int | None = None,
        last_pulled_seq: int | None = None,
    ) -> None:
        async with self.database.transaction() as connection:
            await connection.execute(
                "UPDATE sync_state SET status = COALESCE(?,status), "
                "last_error = CASE WHEN ? THEN NULL ELSE COALESCE(?,last_error) END, "
                "last_sync_at = COALESCE(?,last_sync_at), "
                "last_pushed_seq = COALESCE(?,last_pushed_seq), "
                "last_pulled_seq = COALESCE(?,last_pulled_seq) WHERE id = 1",
                (
                    status,
                    clear_error,
                    last_error,
                    last_sync_at.isoformat() if last_sync_at else None,
                    last_pushed_seq,
                    last_pulled_seq,
                ),
            )

    async def count_pending_push(self) -> int:
        async with self.database.read() as connection:
            return int(
                await _scalar(
                    connection,
                    "SELECT COUNT(*) FROM sync_log WHERE pushed = 0 "
                    "AND origin_device_id = (SELECT device_id FROM sync_state WHERE id = 1) "
                    f"AND {ACTIVE_SYNC_LOG_PREDICATE}",
                )
            )

    async def job_sessions(self, changes: Iterable[SyncChange]) -> dict[str, set[str]]:
        ids = {change.entity_id for change in changes if change.entity == "job"}
        async with self.database.read() as connection:
            return await _job_sessions(connection, ids)

    async def list_pending_push(
        self,
        *,
        exclude_sessions: set[str] | None = None,
        limit: int = 500,
    ) -> list[SyncChange]:
        async with self.database.read() as connection:
            return await _select_changes(
                connection,
                "pushed = 0 AND origin_device_id = ? AND (session_id IS NULL "
                "OR session_id NOT IN (SELECT value FROM json_each(?2))) "
                "AND NOT (entity IN ('job', 'session_job') AND EXISTS ("
                "SELECT 1 FROM session_jobs WHERE session_id IN (SELECT value FROM json_each(?2)) "
                "AND job_id = CASE entity WHEN 'job' THEN entity_id ELSE json_extract(payload, '$.job_id') END))",
                (
                    await local_device_id(connection),
                    json.dumps(sorted(exclude_sessions or ())),
                ),
                limit,
            )

    async def mark_pushed_and_reconcile(
        self,
        pushed_changes: list[SyncChange],
        accepted: list[AcceptedChange],
        *,
        on_prompt_winners: PromptApplyHook | None = None,
        on_prompt_rollback: PromptRollbackHook | None = None,
    ) -> ApplySummary:
        """Record the server's answer to a push."""
        summary = ApplySummary()
        async with _apply_transaction(
            self.database, summary, on_prompt_winners, on_prompt_rollback
        ) as connection:
            await _confirm_pushed(connection, pushed_changes, accepted, summary)
            if summary.graph_revision is not None and (
                await _reconcile_synced_organization(connection)
            ):
                summary.graph_revision = await _bump_graph_revision(connection)
        return summary

    async def tombstoned_sessions(self, session_ids: Iterable[str]) -> set[str]:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT entity_id FROM sync_tombstones WHERE entity = 'session' "
                "AND entity_id IN (SELECT value FROM json_each(?))",
                (json.dumps(sorted(set(session_ids))),),
            ) as cursor:
                return {str(row[0]) for row in await cursor.fetchall()}

    async def list_changes_since(
        self,
        since: int,
        *,
        exclude_device_id: str | None = None,
        limit: int = 500,
    ) -> tuple[list[SyncChange], int, bool]:
        async with self.database.read() as connection:
            latest_seq = int(
                await _scalar(
                    connection, "SELECT COALESCE(MAX(change_seq), 0) FROM sync_log"
                )
            )
            rows = await _select_changes(
                connection,
                "change_seq > ? AND (? IS NULL OR origin_device_id != ?)",
                (since, exclude_device_id, exclude_device_id),
                limit + 1,
            )
        has_more = len(rows) > limit
        changes = rows[:limit]
        page_seq = changes[-1].change_seq if has_more else latest_seq
        return changes, page_seq, has_more

    async def list_accepted(
        self, device_id: str, since: int, until: int
    ) -> list[AcceptedChange]:
        """What this server accepted from the device, so a lost push response is made up for."""
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall(
                "SELECT origin_seq, change_seq FROM sync_log "
                "WHERE origin_device_id = ? AND change_seq > ? AND change_seq <= ? "
                "ORDER BY change_seq",
                (device_id, since, until),
            )
        return [AcceptedChange(origin_seq=row[0], server_seq=row[1]) for row in rows]

    async def apply_server_push(
        self,
        changes: list[SyncChange] | InboundPush,
        *,
        origin_device_id: str,
        pulled_seq: int = 0,
        busy_sessions: set[str] | None = None,
        on_prompt_winners: PromptApplyHook | None = None,
        on_prompt_rollback: PromptRollbackHook | None = None,
    ) -> tuple[int, int, int, ApplySummary]:
        """Validate and apply pushed changes on the server idempotently.
        Defers new changes of a session whose history moved on after the device's `pulled_seq`."""
        summary = ApplySummary()
        push = changes if isinstance(changes, InboundPush) else InboundPush(changes)
        busy = busy_sessions or set()
        deferred_seen: set[str] = set()
        try:
            async with _apply_transaction(
                self.database, summary, on_prompt_winners, on_prompt_rollback
            ) as connection:
                unseen = await _unseen_conflicts(
                    connection, push.changes, origin_device_id, pulled_seq
                )
                linked = await _job_sessions(
                    connection, {c.entity_id for c in push.changes if c.entity == "job"}
                )
                await _revive_linked_jobs(
                    connection, push.changes, excluded_sessions=busy | unseen
                )
                for change in push.changes:
                    if change.entity == "job" and (
                        blocked := linked.get(change.entity_id, set()) & busy
                    ):
                        deferred_seen.update(blocked)
                        continue
                    derived_sid = change.session_id
                    if derived_sid is not None and derived_sid in busy:
                        deferred_seen.add(derived_sid)
                        continue
                    server_seq = await _scalar(
                        connection,
                        "SELECT change_seq FROM sync_log WHERE origin_device_id = ? AND origin_seq = ?",
                        (origin_device_id, change.origin_seq),
                    )
                    if server_seq is None and derived_sid in unseen:
                        deferred_seen.add(derived_sid)
                        continue
                    applied = False
                    if server_seq is None:
                        if (
                            change.entity == "session_job"
                            and change.op == "upsert"
                            and not (
                                derived_sid
                                and await is_tombstoned(
                                    connection, "session", derived_sid
                                )
                            )
                            and not await _is_rewound(connection, change)
                        ):
                            job_id = str(change.payload["job_id"])
                            if not await is_tombstoned(
                                connection, "job", job_id
                            ) and await _scalar(
                                connection,
                                "SELECT 1 FROM jobs WHERE id = ? "
                                "AND NOT EXISTS (SELECT 1 FROM session_jobs WHERE job_id = ?)",
                                (job_id, job_id),
                            ):
                                await log_job(connection, job_id)
                        change.origin_device_id = origin_device_id
                        server_seq = await append_sync_log(
                            connection,
                            origin_device_id=origin_device_id,
                            entity=change.entity,
                            op=change.op,
                            entity_id=change.entity_id,
                            session_id=derived_sid,
                            payload=change.payload,
                            origin_seq=change.origin_seq,
                            created_at=change.created_at,
                        )
                        if server_seq is None:
                            raise InvalidSyncPayloadError(
                                "Code sessions are not synced."
                            )
                        applied = await _apply_one(
                            connection,
                            change,
                            server_seq,
                            summary,
                            strict_ownership=True,
                        )
                        if (
                            not applied
                            and change.entity == "job"
                            and await is_tombstoned(connection, "job", change.entity_id)
                        ):
                            await connection.execute(
                                "UPDATE sync_log SET payload = '{}' WHERE change_seq = ?",
                                (server_seq,),
                            )
                    summary.accepted_changes.append(
                        AcceptedChange(
                            origin_seq=change.origin_seq, server_seq=server_seq
                        )
                    )
                    if applied:
                        summary.applied += 1
                        self.database.mark_sync_dirty()
                    else:
                        summary.skipped += 1
                await _reconcile_graph(connection, summary)
                latest_seq = int(
                    await _scalar(
                        connection, "SELECT COALESCE(MAX(change_seq), 0) FROM sync_log"
                    )
                )
        except IntegrityError as error:
            raise InvalidSyncPayloadError(
                f"Sync batch violated database constraints: {error}"
            ) from error
        summary.deferred_session_ids = sorted(deferred_seen)
        return summary.applied, summary.skipped, latest_seq, summary

    async def seed_initial_snapshot(self, *, keep_prompt_changes: bool = False) -> int:
        """Rebuild a dependency-ordered baseline in sync_log before first push."""
        added = 0
        async with self.database.transaction() as connection:
            device_id = await local_device_id(connection)
            if await _scalar(
                connection, "SELECT last_pushed_seq FROM sync_state WHERE id = 1"
            ) or await _scalar(
                connection, "SELECT 1 FROM sync_log WHERE pushed = 1 LIMIT 1"
            ):
                return 0

            prompt_filter = (
                " AND entity != 'prompt_override'" if keep_prompt_changes else ""
            )
            saved_deletes = await _fetch_dicts(
                connection,
                "SELECT entity, op, entity_id, session_id, payload, created_at "
                "FROM sync_log WHERE origin_device_id = ? AND op = 'delete'"
                f"{prompt_filter} ORDER BY change_seq",
                (device_id,),
                json_columns=("payload",),
            )
            await connection.execute(
                "DELETE FROM sync_log WHERE origin_device_id = ? AND pushed = 0"
                f"{prompt_filter}",
                (device_id,),
            )

            live_keys: set[tuple[str, str]] = set()
            async for entity, payload in _snapshot_rows(connection):
                entity_id = await _log_upsert(connection, entity, payload, device_id)
                live_keys.add((entity, entity_id))
                added += 1

            for deleted in saved_deletes:
                if (deleted["entity"], deleted["entity_id"]) in live_keys:
                    continue
                await append_sync_log(
                    connection,
                    entity=deleted["entity"],
                    op=deleted["op"],
                    entity_id=deleted["entity_id"],
                    session_id=deleted["session_id"],
                    payload=deleted["payload"],
                    origin_device_id=device_id,
                    created_at=deleted["created_at"],
                )
                added += 1

            if added:
                self.database.mark_sync_dirty()
        return added

    async def apply_pulled_changes(
        self,
        changes: list[SyncChange],
        *,
        advance_pulled_seq: int | None = None,
        accepted: list[AcceptedChange] | None = None,
        on_prompt_winners: PromptApplyHook | None = None,
        on_prompt_rollback: PromptRollbackHook | None = None,
    ) -> ApplySummary:
        """Apply remote changes on the laptop in one transaction with fork-on-conflict.
        `accepted` confirms earlier pushes first, so synced work is never taken for a conflict."""
        summary = ApplySummary()
        async with _apply_transaction(
            self.database, summary, on_prompt_winners, on_prompt_rollback
        ) as connection:
            device_id = await local_device_id(connection)
            remote = [c for c in changes if c.origin_device_id != device_id]
            summary.skipped += len(changes) - len(remote)
            if accepted:
                unconfirmed = await _select_changes(
                    connection,
                    "pushed = 0 AND origin_device_id = ? "
                    "AND origin_seq IN (SELECT value FROM json_each(?))",
                    (device_id, json.dumps([item.origin_seq for item in accepted])),
                    len(accepted),
                )
                await _confirm_pushed(connection, unconfirmed, accepted, summary)

            deleted_sessions = {
                _entity_key(c)
                for c in remote
                if c.entity == "session" and c.op == "delete"
            }
            pulled = await _pulled_continuations(connection, remote, device_id)
            decisions = await _kept_decisions(
                connection, pulled.sessions - deleted_sessions, remote, device_id
            )
            candidates = deleted_sessions | pulled.sessions
            if candidates:
                conflicts = await connection.execute_fetchall(
                    "SELECT DISTINCT session_id FROM sync_log WHERE pushed = 0 AND entity = 'entry' "
                    "AND origin_device_id = ? AND session_id IN (SELECT value FROM json_each(?)) "
                    "AND entity_id NOT IN (SELECT value FROM json_each(?)) "
                    f"AND {ACTIVE_SYNC_LOG_PREDICATE} ORDER BY session_id",
                    (
                        device_id,
                        json.dumps(sorted(candidates)),
                        json.dumps(decisions),
                    ),
                )
                for (session_id,) in conflicts:
                    fork_id = await _fork_session_in_transaction(
                        connection, session_id, device_id, decisions
                    )
                    if fork_id:
                        summary.forked_sessions.append(fork_id)
                        summary.chats_changed.add(fork_id)
                        self.database.mark_sync_dirty()
            await _copy_diverged_threads(connection, pulled.threads, device_id, summary)
            if deleted_sessions:
                await connection.execute(
                    "UPDATE sync_log SET pushed = 1 WHERE pushed = 0 AND origin_device_id = ? "
                    "AND session_id IN (SELECT value FROM json_each(?))",
                    (device_id, json.dumps(sorted(deleted_sessions))),
                )

            await _revive_linked_jobs(
                connection,
                [c for c in remote if c.change_seq not in pulled.set_aside],
            )
            for change in remote:
                if change.change_seq not in pulled.set_aside and await _apply_one(
                    connection, change, change.change_seq, summary
                ):
                    summary.applied += 1
                else:
                    summary.skipped += 1
            await _move_last(connection, decisions)

            await _reconcile_graph(connection, summary)
            if advance_pulled_seq is not None:
                await connection.execute(
                    "UPDATE sync_state SET last_pulled_seq = ? "
                    "WHERE id = 1 AND last_pulled_seq < ?",
                    (advance_pulled_seq, advance_pulled_seq),
                )
        return summary

    async def sync_prompt_snapshot(
        self,
        current: dict[str, tuple[str, str]],
        *,
        skipped_all: bool = False,
        skipped_paths: frozenset[str] = frozenset(),
        setting: tuple[str, JsonValue] | None = None,
    ) -> list[str]:
        """Diff confirmed on-disk prompt overrides against sync_prompt_state.
        A `setting` is stored in the same transaction, so both reach the outbox or neither does.
        """
        if skipped_all and setting is None:
            return []
        async with self.database.transaction() as connection:
            if setting is not None:
                await SettingsStore(self.database).set(*setting, connection)
            if skipped_all:
                return []
            return await self._diff_prompts(connection, current, skipped_paths)

    async def _diff_prompts(
        self,
        connection: Connection,
        current: dict[str, tuple[str, str]],
        skipped_paths: frozenset[str],
    ) -> list[str]:
        async with connection.execute(
            "SELECT path, sha256 FROM sync_prompt_state"
        ) as cursor:
            previous = {row[0]: row[1] for row in await cursor.fetchall()}
        hashes: dict[str, str | None] = {
            path: digest
            for path, (_, digest) in sorted(current.items())
            if previous.get(path) != digest
        }
        for path in sorted(previous.keys() - current.keys()):
            if not any(
                path == prefix or path.startswith(f"{prefix}/")
                for prefix in skipped_paths
            ):
                hashes[path] = None
        await _write_prompt_hashes(connection, hashes)
        now = utc_now()
        for path, digest in hashes.items():
            payload: dict[str, object] = {"path": path}
            if digest is None:
                await record_tombstone(
                    connection, entity="prompt_override", entity_id=path
                )
            else:
                payload.update(content=current[path][0], sha256=digest, updated_at=now)
            await append_sync_log(
                connection,
                entity="prompt_override",
                op="delete" if digest is None else "upsert",
                entity_id=path,
                payload=payload,
            )
        if hashes:
            self.database.mark_sync_dirty()
        return list(hashes)
