import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Annotated, Any, List, Literal
from uuid import uuid4

from aiosqlite import Connection
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    TypeAdapter,
    ValidationError,
    field_validator,
)

from verstehen.store.database import Database
from verstehen.store.sync_log import append_sync_log, is_tombstoned
from verstehen.store.usage import UsageRecord, record_usage


class TextPart(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    type: Literal["text"] = "text"
    text: str


class ThinkingPart(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    type: Literal["thinking"] = "thinking"
    thinking: str
    id: str | None = None
    signature: str | None = None
    redacted: bool = False


class ToolCallPart(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    type: Literal["tool_call"] = "tool_call"
    tool_call_id: str
    tool_name: str
    arguments: JsonValue


class EntryBase(BaseModel):
    model_config = ConfigDict(revalidate_instances="always")

    entry_id: str = Field(default_factory=lambda: uuid4().hex)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


MAX_USER_REFERENCES = 5
MAX_USER_IMAGES = 5
MAX_REFERENCE_QUOTE_CHARS = 4_000


def trimmed_quote(quote: str | None) -> str | None:
    quote = quote.strip() if quote else None
    if not quote:
        return None
    units = len(quote.encode("utf-16-le", errors="surrogatepass")) // 2
    if units > MAX_REFERENCE_QUOTE_CHARS:
        raise ValueError(
            f"quote must be at most {MAX_REFERENCE_QUOTE_CHARS} characters"
        )
    return quote


class FileReference(BaseModel):
    """A passage of an attached file the learner quoted into a message."""

    model_config = ConfigDict(revalidate_instances="always")

    path: str = Field(min_length=1)
    name: str = Field(min_length=1)
    page: int | None = Field(default=None, ge=1)
    quote: str | None = None

    @field_validator("quote")
    @classmethod
    def trimmed(cls, quote: str | None) -> str | None:
        return trimmed_quote(quote)


class LessonReference(BaseModel):
    """A passage of an earlier tutor message the learner quoted into a message."""

    model_config = ConfigDict(revalidate_instances="always")

    entry_id: str = Field(min_length=1)
    quote: str

    @field_validator("quote")
    @classmethod
    def trimmed(cls, quote: str) -> str:
        if (trimmed := trimmed_quote(quote)) is None:
            raise ValueError("quote must not be empty")
        return trimmed


Reference = FileReference | LessonReference
REFERENCES = TypeAdapter(list[Reference])


def format_references(references: Sequence[Reference]) -> str:
    """The quoted passages as the blocks written above the learner's words; empty without references."""
    blocks = []
    for reference in references:
        if isinstance(reference, LessonReference):
            blocks.append(
                f'[Quoted from an earlier tutor message]\n"{reference.quote}"'
            )
            continue
        label = f"[Referenced file: {reference.path}"
        if reference.page is not None:
            label += f", p. {reference.page}"
        block = label + "]"
        if reference.quote:
            block += f'\n"{reference.quote}"'
        blocks.append(block)
    return "\n\n".join(blocks)


class UserImage(BaseModel):
    """A normalized image the learner attached, stored as `<data_dir>/images/<sha256>.<extension>`."""

    model_config = ConfigDict(revalidate_instances="always")

    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    extension: Literal["png", "jpeg"]
    width: int = Field(ge=1)
    height: int = Field(ge=1)


class UserEntry(EntryBase):
    kind: Literal["user"] = "user"
    text: str
    references: list[Reference] = Field(
        default_factory=list, max_length=MAX_USER_REFERENCES, exclude_if=lambda v: not v
    )
    images: list[UserImage] = Field(
        default_factory=list, max_length=MAX_USER_IMAGES, exclude_if=lambda v: not v
    )


def image_count_note(count: int) -> str:
    """Text standing in for attached images where only text is shown."""
    if count <= 0:
        return ""
    return "[Attached image]" if count == 1 else f"[{count} attached images]"


def omitted_images_note(
    count: int, reason: str = "current model does not support images"
) -> str:
    """Text standing in for attached images left out of a model request."""
    if count <= 0:
        return ""
    subject = "Attached image" if count == 1 else f"{count} attached images"
    return f"[{subject} omitted: {reason}.]"


def format_user_entry_text(
    entry: UserEntry, *, include_image_note: bool = False
) -> str:
    """The learner's text with quoted file references (and optionally an image note) written above it."""
    blocks = [format_references(entry.references)] if entry.references else []
    if include_image_note and entry.images:
        blocks.append(image_count_note(len(entry.images)))
    if not blocks:
        return entry.text
    if entry.text:
        blocks.append(entry.text)
    return "\n\n".join(blocks)


class EntryUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0

    @property
    def total_input_tokens(self) -> int:
        """Prompt tokens under Pydantic AI's inclusive buckets, tolerating legacy disjoint rows."""
        cached = self.cache_read_tokens + self.cache_write_tokens
        if self.input_tokens < cached:
            return self.input_tokens + cached
        return self.input_tokens

    @property
    def context_tokens(self) -> int:
        """Total context tokens; Pydantic AI's `input_tokens` already includes cached tokens."""
        return self.total_input_tokens + self.output_tokens


class AssistantEntry(EntryBase):
    kind: Literal["assistant"] = "assistant"
    parts: List[
        Annotated[TextPart | ThinkingPart | ToolCallPart, Field(discriminator="type")]
    ]
    stop_reason: Literal["stop", "length", "aborted", "error"] = "stop"
    error_text: str | None = None
    provider: str | None = None
    model: str | None = None
    usage: EntryUsage | None = None


class ToolResultEntry(EntryBase):
    kind: Literal["tool_result"] = "tool_result"
    tool_call_id: str
    tool_name: str
    text: str
    is_error: bool = False
    details: JsonValue = None


class MarkerEntry(EntryBase):
    kind: Literal["marker"] = "marker"
    marker_type: Literal[
        "graph-context",
        "probe-handoff",
        "subagent-steer",
        "subagent-abort",
        "plan-block",
        "practice-thinking",
        "practice-next",
        "practice-wrap-up",
        "problem-dismissed",
        "compaction",
        "side-question",
        "side-question-told",
        "settings-proposal-outcome",
        "graph-proposal-outcome",
        "syllabus-proposal-outcome",
    ]
    content: str
    details: JsonValue = None
    display: bool = True


Entry = Annotated[
    UserEntry | AssistantEntry | ToolResultEntry | MarkerEntry,
    Field(discriminator="kind"),
]
ENTRY = TypeAdapter(Entry)
JOB_MARKER_TYPES = ("subagent-steer", "subagent-abort")
USER_IMAGES = TypeAdapter(list[UserImage])


def learner_images(entry: Entry) -> list[UserImage]:
    """Images the learner attached to a message, a question answer, or practice thinking."""
    if isinstance(entry, UserEntry):
        return entry.images
    if isinstance(entry, ToolResultEntry) or (
        isinstance(entry, MarkerEntry) and entry.marker_type == "practice-thinking"
    ):
        details = entry.details
        if isinstance(details, dict) and details.get("images"):
            try:
                return USER_IMAGES.validate_python(details["images"])
            except ValidationError:
                return []
    return []


def delivered_job_id(entry: Entry) -> str | None:
    """The shared job a saved delivery marker represents."""
    if (
        isinstance(entry, MarkerEntry)
        and entry.marker_type in JOB_MARKER_TYPES
        and isinstance(entry.details, dict)
        and isinstance(job_id := entry.details.get("job_id"), str)
    ):
        return job_id
    return None


LOCAL_ONLY_SYNC_PLACEHOLDER = "[Local Code conversation excerpt omitted from sync.]"


def sync_entry_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """The entry as it may leave this device: a local-only tool result loses its text."""
    details = payload.get("details")
    if (
        payload.get("kind") == "tool_result"
        and isinstance(details, dict)
        and details.get("local_only") is True
    ):
        return {
            **payload,
            "text": LOCAL_ONLY_SYNC_PLACEHOLDER,
            "details": {"local_only": True},
        }
    return payload


async def insert_entry(connection: Connection, session_id: str, entry: Entry) -> bool:
    """Append the entry at the session's next sequence number; false when its id exists or was rewound."""
    if await is_tombstoned(connection, "entry", entry.entry_id):
        return False
    cursor = await connection.execute(
        "INSERT INTO entries (session_id, seq, entry_id, kind, payload, created_at) "
        "SELECT ?, COALESCE(MAX(seq), 0) + 1, ?, ?, ?, ? "
        "FROM entries WHERE session_id = ? "
        "ON CONFLICT(entry_id) DO NOTHING",
        (
            session_id,
            entry.entry_id,
            entry.kind,
            ENTRY.dump_json(entry).decode(),
            entry.created_at.isoformat(),
            session_id,
        ),
    )
    inserted = cursor.rowcount > 0
    await cursor.close()
    return inserted


@dataclass
class Transcript:
    """One session's history, reused only during preparation of one turn."""

    version: tuple[int, int] | None = None
    entries: list[Entry] = field(default_factory=list)


class EntriesStore:
    """Append validated entries in session order; repeated entry ids are harmless."""

    def __init__(self, database: Database):
        self.database = database

    async def append(self, session_id: str, entries: List[Entry]) -> None:
        await self._append(session_id, entries)

    async def append_compaction(self, marker: MarkerEntry, usage: UsageRecord) -> None:
        await self._append(usage.session_id, [marker], usage)

    async def append_in_transaction(
        self,
        connection: Connection,
        session_id: str,
        entries: List[Entry],
        usage: UsageRecord | None = None,
    ) -> None:
        validated = [ENTRY.validate_python(entry) for entry in entries]
        inserted = False
        for entry in validated:
            did_insert = await insert_entry(connection, session_id, entry)
            if did_insert:
                inserted = True
                await append_sync_log(
                    connection,
                    entity="entry",
                    op="upsert",
                    entity_id=entry.entry_id,
                    session_id=session_id,
                    payload={
                        "session_id": session_id,
                        "entry_id": entry.entry_id,
                        "kind": entry.kind,
                        "payload": sync_entry_payload(
                            json.loads(ENTRY.dump_json(entry).decode())
                        ),
                        "created_at": entry.created_at.isoformat(),
                    },
                )
        if inserted:
            await connection.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?",
                (datetime.now(UTC).isoformat(), session_id),
            )
            if usage is not None:
                await record_usage(connection, usage)
            self.database.mark_sync_dirty()

    async def _append(
        self, session_id: str, entries: List[Entry], usage: UsageRecord | None = None
    ) -> None:
        async with self.database.transaction() as connection:
            await self.append_in_transaction(connection, session_id, entries, usage)

    async def list(
        self, session_id: str, *, reuse: Transcript | None = None
    ) -> List[Entry]:
        """Check local writes and other connections' commits before reusing a turn's history."""
        version = None
        async with self.database.read() as connection:
            if reuse is not None:
                (row,) = await connection.execute_fetchall("PRAGMA data_version")
                version = connection.total_changes, row[0]
                if reuse.version == version:
                    return reuse.entries
            rows = await connection.execute_fetchall(
                "SELECT payload FROM entries WHERE session_id = ? ORDER BY seq",
                (session_id,),
            )
        entries = [ENTRY.validate_json(row[0]) for row in rows]
        if reuse is not None:
            reuse.version, reuse.entries = version, entries
        return entries

    async def since_last_assistant(
        self, session_ids: Sequence[str]
    ) -> dict[str, List[Entry]]:
        """Read the latest assistant entry and any following tool results."""
        starts = (
            "SELECT ids.value AS session_id, (SELECT a.seq FROM entries a "
            "WHERE a.session_id = ids.value AND a.kind = 'assistant' "
            "ORDER BY a.seq DESC LIMIT 1) AS start FROM json_each(?) ids"
        )
        async with self.database.read() as connection:
            async with connection.execute(
                f"WITH starts AS ({starts}) SELECT e.session_id, e.payload "
                "FROM starts JOIN entries e ON e.session_id = starts.session_id "
                "AND e.seq >= starts.start "
                "WHERE e.seq = starts.start OR e.kind = 'tool_result' "
                "ORDER BY e.session_id, e.seq",
                (json.dumps(session_ids),),
            ) as cursor:
                rows = await cursor.fetchall()
        windows: dict[str, List[Entry]] = {session_id: [] for session_id in session_ids}
        for session_id, payload in rows:
            windows[session_id].append(ENTRY.validate_json(payload))
        return windows

    async def coverage_entries(self, session_id: str) -> tuple[int, List[Entry]]:
        """The entry count and the replies, prose deliveries and corrections used in extraction."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT COUNT(*) FROM entries WHERE session_id = ?", (session_id,)
            ) as cursor:
                row = await cursor.fetchone()
            async with connection.execute(
                "SELECT payload FROM entries WHERE session_id = ? AND (kind = 'assistant' "
                "OR (kind = 'tool_result' AND json_extract(payload, '$.tool_name') IN ('send_to_user', 'invalidate_assessment'))) "
                "ORDER BY seq",
                (session_id,),
            ) as cursor:
                rows = await cursor.fetchall()
        assert row is not None
        return row[0], [ENTRY.validate_json(item[0]) for item in rows]

    async def planned_session_ids(self) -> set[str]:
        """The teaching sessions with a successful `plan_init` result, without reading transcripts."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT DISTINCT e.session_id FROM entries e "
                "JOIN sessions s ON s.id = e.session_id AND s.kind = 'teach' "
                "WHERE e.kind = 'tool_result' "
                "AND json_extract(e.payload, '$.tool_name') = 'plan_init' "
                "AND json_extract(e.payload, '$.is_error') = 0 "
                "AND json_extract(e.payload, '$.details.ok') = 1"
            ) as cursor:
                return {row[0] for row in await cursor.fetchall()}

    async def problem_entries(
        self, session_id: str, tool_names: Sequence[str]
    ) -> List[Entry]:
        """Only the entries that decide a practice problem: see `deciding_entries`."""
        return (await self.deciding_entries([session_id], tool_names)).get(
            session_id, []
        )

    async def deciding_entries(
        self, session_ids: Sequence[str], tool_names: Sequence[str]
    ) -> dict[str, List[Entry]]:
        """Per session, only the practice-deciding entries: the graph-context marker, dismissals, calls to `tool_names`, their results."""
        calls = (
            "SELECT a.session_id, a.seq, json_extract(p.value, '$.tool_call_id') AS call_id "
            "FROM entries a, json_each(a.payload, '$.parts') p "
            "WHERE a.session_id IN (SELECT value FROM json_each(?)) AND a.kind = 'assistant' "
            "AND json_extract(p.value, '$.tool_name') IN (SELECT value FROM json_each(?))"
        )
        async with self.database.read() as connection:
            async with connection.execute(
                f"WITH calls AS MATERIALIZED ({calls}) SELECT e.session_id, e.payload FROM entries e "
                "WHERE e.session_id IN (SELECT value FROM json_each(?)) AND ("
                "(e.kind = 'marker' AND json_extract(e.payload, '$.marker_type') "
                "IN ('problem-dismissed', 'graph-context')) "
                "OR (e.session_id, e.seq) IN (SELECT session_id, seq FROM calls) "
                "OR (e.kind = 'tool_result' AND (e.session_id, json_extract(e.payload, '$.tool_call_id')) "
                "IN (SELECT session_id, call_id FROM calls))"
                ") ORDER BY e.session_id, e.seq",
                (
                    json.dumps(list(session_ids)),
                    json.dumps(list(tool_names)),
                    json.dumps(list(session_ids)),
                ),
            ) as cursor:
                rows = await cursor.fetchall()
        grouped: dict[str, List[Entry]] = {}
        for session_id, payload in rows:
            grouped.setdefault(session_id, []).append(ENTRY.validate_json(payload))
        return grouped
