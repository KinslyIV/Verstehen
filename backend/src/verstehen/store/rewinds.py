import json
from collections.abc import Sequence
from datetime import UTC, datetime

from aiosqlite import Connection
from pydantic import BaseModel, Field

from verstehen.store.database import Database
from verstehen.store.entries import (
    ENTRY,
    AssistantEntry,
    Entry,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.store.jobs import SIDE_JOB_PREFIX, side_job_question
from verstehen.store.sync_log import (
    append_sync_log,
    prune_unlinked_jobs,
    record_tombstone,
    redact_rewound,
)


class RemovedContent(BaseModel):
    """The ids one rewind deletes; a side exchange is `thread_id:exchange_id`."""

    entries: list[str] = Field(default_factory=list)
    side_threads: list[str] = Field(default_factory=list)
    side_exchanges: list[str] = Field(default_factory=list)
    jobs: list[str] = Field(default_factory=list)
    job_calls: list[str] = Field(default_factory=list)

    def merged(self, other: RemovedContent) -> RemovedContent:
        return RemovedContent(
            **{
                field: list(dict.fromkeys([*getattr(self, field), *ids]))
                for field, ids in other
            }
        )

    def without(self, other: RemovedContent) -> RemovedContent:
        return RemovedContent(
            **{
                field: [i for i in getattr(self, field) if i not in set(ids)]
                for field, ids in other
            }
        )


class Rewind(BaseModel):
    """One confirmed rewind: the receipt that makes a retry safe and the change other devices apply."""

    id: str = Field(min_length=1)
    session_id: str = Field(min_length=1)
    removed: RemovedContent
    last_entry_id: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


def decides_proposal(entry: Entry, kept: Sequence[Entry]) -> bool:
    """Whether the entry is the learner's decision on a proposal that `kept` holds."""
    if (
        not isinstance(entry, MarkerEntry)
        or entry.marker_type
        not in (
            "settings-proposal-outcome",
            "graph-proposal-outcome",
            "syllabus-proposal-outcome",
        )
        or not isinstance(entry.details, dict)
    ):
        return False
    call_id = entry.details.get("tool_call_id")
    return any(
        isinstance(other, ToolResultEntry) and other.tool_call_id == call_id
        for other in kept
    )


def outlives_rewind(entry: Entry, kept: Sequence[Entry]) -> bool:
    """Whether a marker concerns only `kept` history: a checkpoint whose whole snapshot it holds,
    or the decision on a proposal it holds, which must not become open again."""
    if (
        isinstance(entry, MarkerEntry)
        and entry.marker_type == "compaction"
        and isinstance(entry.details, dict)
    ):
        last = entry.details.get("last_summarized_entry_id")
        return any(other.entry_id == last for other in kept)
    return decides_proposal(entry, kept)


def discarded_tail(entries: Sequence[Entry], first_id: str) -> list[Entry]:
    """Everything from `first_id` on, except markers that concern only the history before it."""
    start = next(i for i, entry in enumerate(entries) if entry.entry_id == first_id)
    kept = entries[:start]
    return [entry for entry in entries[start:] if not outlives_rewind(entry, kept)]


def unused_id(entry_id: str, removed: RemovedContent) -> str:
    """A derived entry id that no rewind retired: a removed id is never saved again."""
    retired, candidate, number = set(removed.entries), entry_id, 1
    while candidate in retired:
        number += 1
        candidate = f"{entry_id}_{number}"
    return candidate


def _tool_calls(entries: Sequence[Entry]) -> set[str]:
    return {
        part.tool_call_id
        for entry in entries
        if isinstance(entry, AssistantEntry)
        for part in entry.parts
        if isinstance(part, ToolCallPart)
    }


async def side_job_removal(
    connection: Connection, session_id: str, exchange_ids: Sequence[str]
) -> tuple[list[str], list[str]]:
    if not exchange_ids:
        return [], []
    doomed = set(exchange_ids)
    links = await connection.execute_fetchall(
        "SELECT job_id, tool_call_id FROM session_jobs WHERE session_id = ? "
        "AND tool_call_id GLOB ? ORDER BY job_id, tool_call_id",
        (session_id, SIDE_JOB_PREFIX + "*"),
    )
    owned = [(job, call) for job, call in links if side_job_question(call) in doomed]
    return list(dict.fromkeys(job for job, _ in owned)), [call for _, call in owned]


async def removal_of(
    connection: Connection,
    session_id: str,
    entries: Sequence[Entry],
    discarded: Sequence[Entry],
) -> RemovedContent:
    """The discarded entries with the side threads anchored to them and the jobs they dispatched."""
    ids = [entry.entry_id for entry in discarded]
    kept = [entry for entry in entries if entry.entry_id not in set(ids)]
    calls = _tool_calls(discarded) - _tool_calls(kept)
    job_calls = {
        part.tool_call_id
        for entry in discarded
        if isinstance(entry, AssistantEntry)
        for part in entry.parts
        if isinstance(part, ToolCallPart)
        and part.tool_name in ("research", "demo", "visual", "pdf")
        and part.tool_call_id in calls
    }
    threads = await connection.execute_fetchall(
        "SELECT id FROM side_threads WHERE session_id = ? AND "
        "json_extract(anchor, '$.entry_id') IN (SELECT value FROM json_each(?)) "
        "ORDER BY created_at, rowid",
        (session_id, json.dumps(ids)),
    )
    thread_ids = [row[0] for row in threads]
    exchanges = await connection.execute_fetchall(
        "SELECT thread_id, id FROM side_exchanges "
        "WHERE thread_id IN (SELECT value FROM json_each(?)) ORDER BY thread_id, seq",
        (json.dumps(thread_ids),),
    )
    jobs = await connection.execute_fetchall(
        "SELECT job_id FROM session_jobs WHERE session_id = ? "
        "AND tool_call_id IN (SELECT value FROM json_each(?)) ORDER BY job_id",
        (session_id, json.dumps(sorted(calls))),
    )
    side_jobs, side_calls = await side_job_removal(
        connection, session_id, [exchange_id for _, exchange_id in exchanges]
    )
    return RemovedContent(
        entries=ids,
        side_threads=thread_ids,
        side_exchanges=[
            f"{thread_id}:{exchange_id}" for thread_id, exchange_id in exchanges
        ],
        jobs=sorted({*(row[0] for row in jobs), *side_jobs}),
        job_calls=sorted(job_calls.union(side_calls)),
    )


async def read_entries(connection: Connection, session_id: str) -> list[Entry]:
    rows = await connection.execute_fetchall(
        "SELECT payload FROM entries WHERE session_id = ? ORDER BY seq", (session_id,)
    )
    return [ENTRY.validate_json(row[0]) for row in rows]


async def delete_content(
    connection: Connection,
    session_id: str,
    removed: RemovedContent,
    *,
    origin_device_id: str | None = None,
) -> None:
    """Delete the ids for good. A surviving job can deliver again when its marker goes."""
    entries = await read_entries(connection, session_id)
    gone = set(removed.entries)
    removed_calls = _tool_calls([entry for entry in entries if entry.entry_id in gone])
    removed_calls -= _tool_calls(
        [entry for entry in entries if entry.entry_id not in gone]
    )
    removed_calls.update(removed.job_calls)
    for sql, ids in (
        ("DELETE FROM entries WHERE session_id = ? AND entry_id", removed.entries),
        (
            "DELETE FROM artifact_views WHERE session_id = ? AND entry_id",
            removed.entries,
        ),
        (
            "DELETE FROM side_exchanges WHERE thread_id IN "
            "(SELECT id FROM side_threads WHERE session_id = ?) AND thread_id || ':' || id",
            removed.side_exchanges,
        ),
        ("DELETE FROM side_threads WHERE session_id = ? AND id", removed.side_threads),
    ):
        await connection.execute(
            f"{sql} IN (SELECT value FROM json_each(?))", (session_id, json.dumps(ids))
        )
    removed_job_rows = await connection.execute_fetchall(
        "DELETE FROM session_jobs WHERE session_id = ? AND job_id IN "
        "(SELECT value FROM json_each(?)) RETURNING job_id",
        (session_id, json.dumps(removed.jobs)),
    )
    removed_links = await connection.execute_fetchall(
        "DELETE FROM session_jobs WHERE session_id = ? AND tool_call_id IN "
        "(SELECT value FROM json_each(?)) RETURNING id, job_id",
        (session_id, json.dumps(sorted(removed_calls))),
    )
    for entity, ids in (
        ("entry", removed.entries),
        ("side_thread", removed.side_threads),
        ("side_exchange", removed.side_exchanges),
        (
            "session_job",
            [f"{session_id}:{job_id}" for job_id in removed.jobs]
            + [row[0] for row in removed_links],
        ),
        ("job_call", [f"{session_id}:{call_id}" for call_id in sorted(removed_calls)]),
    ):
        for entity_id in ids:
            await record_tombstone(
                connection,
                entity=entity,
                entity_id=entity_id,
                origin_device_id=origin_device_id,
            )
    await redact_rewound(connection, session_id)
    await prune_unlinked_jobs(
        connection,
        [
            *removed.jobs,
            *(str(row[0]) for row in removed_job_rows),
            *(str(row[1]) for row in removed_links),
        ],
    )


async def last_entry_id(connection: Connection, session_id: str) -> str | None:
    rows = list(
        await connection.execute_fetchall(
            "SELECT entry_id FROM entries WHERE session_id = ? ORDER BY seq DESC LIMIT 1",
            (session_id,),
        )
    )
    return rows[0][0] if rows else None


async def insert_rewind(connection: Connection, rewind: Rewind) -> bool:
    async with connection.execute(
        "INSERT INTO session_rewinds (id, session_id, removed, last_entry_id, created_at) "
        "VALUES (?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING",
        (
            rewind.id,
            rewind.session_id,
            rewind.removed.model_dump_json(),
            rewind.last_entry_id,
            rewind.created_at.isoformat(),
        ),
    ) as cursor:
        return cursor.rowcount > 0


async def rewind_content(
    connection: Connection, rewind_id: str, session_id: str, removed: RemovedContent
) -> None:
    """Delete the content, keep its receipt, and log the rewind as one synced change."""
    await delete_content(connection, session_id, removed)
    rewind = Rewind(
        id=rewind_id,
        session_id=session_id,
        removed=removed,
        last_entry_id=await last_entry_id(connection, session_id),
    )
    await insert_rewind(connection, rewind)
    await append_sync_log(
        connection,
        entity="rewind",
        op="upsert",
        entity_id=rewind.id,
        session_id=session_id,
        payload=rewind.model_dump(mode="json"),
    )
    await connection.execute(
        "UPDATE sessions SET updated_at = ? WHERE id = ?",
        (rewind.created_at.isoformat(), session_id),
    )


class RewindState(BaseModel):
    """How often a session was rewound, and whether it still waits for the learner since."""

    count: int
    awaiting_learner: bool


class RewindsStore:
    """Delete rewound content atomically and remember which ids are gone, never their content."""

    def __init__(self, database: Database):
        self.database = database

    async def applied(self, rewind_id: str, session_id: str) -> bool:
        async with self.database.read() as connection:
            return bool(
                await connection.execute_fetchall(
                    "SELECT 1 FROM session_rewinds WHERE id = ? AND session_id = ?",
                    (rewind_id, session_id),
                )
            )

    async def removal_of(
        self, session_id: str, entries: Sequence[Entry], discarded: Sequence[Entry]
    ) -> RemovedContent:
        async with self.database.read() as connection:
            return await removal_of(connection, session_id, entries, discarded)

    async def side_job_removal(
        self, session_id: str, exchange_ids: Sequence[str]
    ) -> tuple[list[str], list[str]]:
        async with self.database.read() as connection:
            return await side_job_removal(connection, session_id, exchange_ids)

    async def apply(
        self, rewind_id: str, session_id: str, removed: RemovedContent
    ) -> None:
        async with self.database.transaction() as connection:
            await rewind_content(connection, rewind_id, session_id, removed)
            self.database.mark_sync_dirty()

    async def removed(self, session_id: str) -> RemovedContent:
        """Every id any rewind of this session deleted."""
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall(
                "SELECT removed FROM session_rewinds WHERE session_id = ?",
                (session_id,),
            )
        content = RemovedContent()
        for (removed,) in rows:
            content = content.merged(RemovedContent.model_validate_json(removed))
        return content

    async def state(self, session_id: str) -> RewindState:
        """A lesson rewind holds automatic turns until the history has a new entry."""
        async with self.database.read() as connection:
            rows = list(
                await connection.execute_fetchall(
                    "SELECT last_entry_id, json_array_length(removed, '$.entries') "
                    "FROM session_rewinds WHERE session_id = ? ORDER BY rowid",
                    (session_id,),
                )
            )
            lesson = [last for last, entries in rows if entries]
            return RewindState(
                count=len(rows),
                awaiting_learner=bool(lesson)
                and lesson[-1] == await last_entry_id(connection, session_id),
            )
