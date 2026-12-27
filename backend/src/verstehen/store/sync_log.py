import json
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Literal

from aiosqlite import Connection

SyncOp = Literal["upsert", "delete"]

SYNCED_SETTINGS_KEYS = frozenset(
    {
        "graph",
        "agent",
        "background",
        "tools",
        "worker_request_concurrency",
        "search_engine",
        "quizzing",
        "compaction_limit",
        "agent.prompts",
    }
)

SESSION_OWNED_ENTITIES = frozenset(
    {
        "session",
        "entry",
        "side_thread",
        "side_exchange",
        "session_job",
        "portable_attachment",
        "artifact_view",
        "rewind",
    }
)

REWOUND_SYNC_LOG_PREDICATE = (
    "(sync_log.entity IN "
    "('entry', 'side_thread', 'side_exchange', 'session_job', 'artifact_view') "
    "AND EXISTS (SELECT 1 FROM sync_tombstones t WHERE "
    "(t.entity = CASE sync_log.entity WHEN 'artifact_view' THEN 'entry' ELSE sync_log.entity END "
    "AND t.entity_id = sync_log.entity_id) "
    "OR (sync_log.entity = 'side_exchange' AND t.entity = 'side_thread' "
    "AND t.entity_id = substr(sync_log.entity_id, 1, instr(sync_log.entity_id, ':') - 1))))"
)
"""SQL that matches the stored changes of content a rewind deleted."""

ACTIVE_JOB_SYNC_LOG_PREDICATE = (
    "(sync_log.entity != 'job' OR ("
    "EXISTS (SELECT 1 FROM session_jobs sj WHERE sj.job_id = sync_log.entity_id) "
    "AND (json_extract(sync_log.payload, '$.result') IS NULL OR EXISTS ("
    "SELECT 1 FROM jobs j WHERE j.id = sync_log.entity_id "
    "AND COALESCE(json_extract(sync_log.payload, '$.generation'), 0) = j.generation "
    "AND json_extract(sync_log.payload, '$.attempt') = j.attempt "
    "AND json_extract(sync_log.payload, '$.owner_device_id') = j.owner_device_id "
    "AND json_extract(sync_log.payload, '$.status') = j.status "
    "AND json_extract(sync_log.payload, '$.revision') = j.revision))))"
)
"""SQL that hides unlinked jobs and superseded job results while keeping creation rows."""

ACTIVE_SYNC_LOG_PREDICATE = (
    "sync_log.entity != 'legacy_job' AND NOT (sync_log.entity IN "
    "('session', 'entry', 'side_thread', 'side_exchange', 'session_job', 'portable_attachment', 'artifact_view', 'rewind') "
    "AND NOT (sync_log.entity = 'session' AND sync_log.op = 'delete') "
    "AND sync_log.session_id IS NOT NULL "
    "AND EXISTS (SELECT 1 FROM sync_tombstones t "
    "WHERE t.entity = 'session' AND t.entity_id = sync_log.session_id)) "
    f"AND NOT {REWOUND_SYNC_LOG_PREDICATE} "
    f"AND {ACTIVE_JOB_SYNC_LOG_PREDICATE}"
)
"""SQL that hides rows of a deleted session or rewound content; they stay stored so origin sequences never repeat."""

GRAPH_LEDGER_TABLES = (
    "graph_nodes",
    "graph_node_links",
    "graph_chains",
    "graph_coverage",
    "graph_checkpoints",
    "graph_sources",
    "graph_source_folders",
)


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


async def local_device_id(connection: Connection) -> str:
    async with connection.execute(
        "SELECT device_id FROM sync_state WHERE id = 1"
    ) as cursor:
        row = await cursor.fetchone()
        assert row is not None
        return str(row[0])


async def next_origin_seq(connection: Connection, device_id: str) -> int:
    async with connection.execute(
        "SELECT COALESCE(MAX(origin_seq), 0) + 1 FROM sync_log WHERE origin_device_id = ?",
        (device_id,),
    ) as cursor:
        row = await cursor.fetchone()
        assert row is not None
        return int(row[0])


async def append_sync_log(
    connection: Connection,
    *,
    entity: str,
    op: SyncOp,
    entity_id: str,
    payload: dict[str, object],
    session_id: str | None = None,
    origin_device_id: str | None = None,
    origin_seq: int | None = None,
    created_at: str | None = None,
) -> int | None:
    """Append one change inside the caller's transaction; only a Code session's own row is logged, never what is keyed to it."""
    if (
        entity != "session"
        and session_id is not None
        and await is_code_session(connection, session_id)
    ):
        return None
    device_id = origin_device_id or await local_device_id(connection)
    seq = (
        origin_seq
        if origin_seq is not None
        else await next_origin_seq(connection, device_id)
    )
    stamp = created_at or utc_now()
    cursor = await connection.execute(
        "INSERT INTO sync_log "
        "(entity, op, entity_id, session_id, payload, origin_device_id, origin_seq, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            entity,
            op,
            entity_id,
            session_id,
            json.dumps(payload, separators=(",", ":")),
            device_id,
            seq,
            stamp,
        ),
    )
    change_seq = cursor.lastrowid
    await cursor.close()
    assert change_seq is not None
    return int(change_seq)


async def redact_rewound(connection: Connection, session_id: str) -> None:
    """Empty the stored payloads of rewound content. The rows stay, so sequences and retries still work."""
    await connection.execute(
        "UPDATE sync_log SET payload = '{}' WHERE session_id = ? AND payload != '{}' "
        f"AND {REWOUND_SYNC_LOG_PREDICATE}",
        (session_id,),
    )


async def prune_unlinked_jobs(
    connection: Connection,
    job_ids: Iterable[str],
    *,
    origin_device_id: str | None = None,
) -> list[str]:
    """Delete jobs left without links, redact their log payloads, and record tombstones."""
    ids = sorted(set(job_ids))
    if not ids:
        return []
    rows = await connection.execute_fetchall(
        "SELECT value FROM json_each(?) "
        "WHERE NOT EXISTS (SELECT 1 FROM session_jobs WHERE job_id = value)",
        (json.dumps(ids),),
    )
    unlinked = [str(row[0]) for row in rows]
    if not unlinked:
        return []
    encoded = json.dumps(unlinked)
    await connection.execute(
        "DELETE FROM jobs WHERE id IN (SELECT value FROM json_each(?))",
        (encoded,),
    )
    await connection.execute(
        "UPDATE sync_log SET payload = '{}' "
        "WHERE entity = 'job' AND payload != '{}' "
        "AND entity_id IN (SELECT value FROM json_each(?))",
        (encoded,),
    )
    for job_id in unlinked:
        await record_tombstone(
            connection,
            entity="job",
            entity_id=job_id,
            origin_device_id=origin_device_id,
        )
    return unlinked


async def is_code_session(connection: Connection, session_id: str) -> bool:
    async with connection.execute(
        "SELECT 1 FROM sessions WHERE id = ? AND kind = 'code'", (session_id,)
    ) as cursor:
        return await cursor.fetchone() is not None


async def record_tombstone(
    connection: Connection,
    *,
    entity: str,
    entity_id: str,
    origin_device_id: str | None = None,
    deleted_at: str | None = None,
) -> None:
    device_id = origin_device_id or await local_device_id(connection)
    await connection.execute(
        "INSERT INTO sync_tombstones (entity, entity_id, deleted_at, origin_device_id) "
        "VALUES (?, ?, ?, ?) ON CONFLICT(entity, entity_id) DO NOTHING",
        (entity, entity_id, deleted_at or utc_now(), device_id),
    )


async def is_tombstoned(connection: Connection, entity: str, entity_id: str) -> bool:
    async with connection.execute(
        "SELECT 1 FROM sync_tombstones WHERE entity = ? AND entity_id = ?",
        (entity, entity_id),
    ) as cursor:
        return await cursor.fetchone() is not None
