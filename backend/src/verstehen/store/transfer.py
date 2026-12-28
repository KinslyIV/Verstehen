import asyncio
import json
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from pathlib import Path

import aiosqlite
from aiosqlite import Connection

from verstehen.store.artifact_views import ArtifactViewsStore, set_inverted
from verstehen.store.database import Database
from verstehen.store.entries import EntriesStore, Entry
from verstehen.store.graph import GraphLedger, GraphStore, read_ledger, write_ledger
from verstehen.store.jobs import JobRecord, JobsStore, insert_job, log_job, log_job_link
from verstehen.store.session_notes import SessionNotesState, SessionNotesStore
from verstehen.store.sessions import Session, SessionsStore
from verstehen.store.settings import SettingsStore
from verstehen.store.side_chats import (
    SideChatsStore,
    SideThread,
    insert_side_exchange,
    insert_side_thread,
    side_thread_payload,
)
from verstehen.store.sync_log import append_sync_log, utc_now
from verstehen.store.usage import UsageRecord, UsageStore, record_usage


@dataclass
class SessionContents:
    session: Session
    entries: list[Entry] = field(default_factory=list)
    jobs: list[JobRecord] = field(default_factory=list)
    inverted_artifacts: dict[str, bool] = field(default_factory=dict)
    side_threads: list[SideThread] = field(default_factory=list)


@dataclass
class StoreContents:
    sessions: list[SessionContents] = field(default_factory=list)
    usage: list[UsageRecord] = field(default_factory=list)
    ledger: GraphLedger = field(default_factory=GraphLedger)


async def snapshot(database: Database) -> StoreContents:
    contents = StoreContents(ledger=await GraphStore(database).read())
    for session in await SessionsStore(database).list():
        contents.sessions.append(
            SessionContents(
                session,
                await EntriesStore(database).list(session.id),
                await JobsStore(database).list(session.id),
                await ArtifactViewsStore(database).list(session.id),
                await SideChatsStore(database).list(session.id),
            )
        )
        contents.usage.extend(await UsageStore(database).list(session.id))
    known = {row.request_id for row in contents.usage}
    contents.usage.extend(
        row
        for row in await UsageStore(database).list_graph()
        if row.request_id not in known
    )
    return contents


async def paired(connection: Connection) -> bool:
    for query in (
        "SELECT 1 FROM sync_state WHERE server_url IS NOT NULL",
        "SELECT 1 FROM devices WHERE revoked_at IS NULL LIMIT 1",
    ):
        if await connection.execute_fetchall(query):
            return True
    return False


async def append_contents(
    database: Database, connection: Connection, contents: StoreContents
) -> None:
    existing = {
        row[0] for row in await connection.execute_fetchall("SELECT id FROM sessions")
    }
    job_ids = {
        row[0] for row in await connection.execute_fetchall("SELECT id FROM jobs")
    }
    for item in contents.sessions:
        sid = item.session.id
        if sid not in existing:
            await SessionsStore(database).insert(connection, item.session)
        await EntriesStore(database).append_in_transaction(
            connection, sid, item.entries
        )
        for job in item.jobs:
            if job.id not in job_ids:
                link = await insert_job(connection, job)
                await log_job_link(connection, link)
                await log_job(connection, job.id)
                job_ids.add(job.id)
        for entry_id, inverted in item.inverted_artifacts.items():
            if not await connection.execute_fetchall(
                "SELECT 1 FROM artifact_views WHERE entry_id = ?", (entry_id,)
            ):
                updated_at = await set_inverted(connection, sid, entry_id, inverted)
                await append_sync_log(
                    connection,
                    entity="artifact_view",
                    op="upsert",
                    entity_id=entry_id,
                    session_id=sid,
                    payload={
                        "entry_id": entry_id,
                        "session_id": sid,
                        "inverted": inverted,
                        "updated_at": updated_at,
                    },
                )
        for thread in item.side_threads:
            if await insert_side_thread(connection, sid, thread):
                await append_sync_log(
                    connection,
                    entity="side_thread",
                    op="upsert",
                    entity_id=thread.id,
                    session_id=sid,
                    payload=side_thread_payload(sid, thread),
                )
            for exchange in thread.messages:
                if await insert_side_exchange(connection, thread.id, exchange):
                    await append_sync_log(
                        connection,
                        entity="side_exchange",
                        op="upsert",
                        entity_id=f"{thread.id}:{exchange.id}",
                        session_id=sid,
                        payload={
                            **exchange.model_dump(mode="json", exclude={"pending"}),
                            "thread_id": thread.id,
                            "session_id": sid,
                        },
                    )
    bucket_columns = "session_id, role, created_at, model, input_tokens, output_tokens, cache_read_tokens, cache_write_tokens, reasoning_tokens"
    existing_buckets = Counter(
        (row[0], row[1], datetime.fromisoformat(row[2]), *row[3:])
        for row in await connection.execute_fetchall(
            f"SELECT {bucket_columns} FROM usage WHERE role IN ('extractor','auditor')"
        )
    )
    existing_job_calls = Counter(
        row[0]
        for row in await connection.execute_fetchall(
            "SELECT job_id FROM usage WHERE job_id IS NOT NULL"
        )
    )
    incoming_buckets = Counter()
    for record in contents.usage:
        if record.job_id is not None and record.request_id.startswith(
            record.job_id + "#"
        ):
            ordinal = record.request_id.rsplit("#", 1)[-1]
            if ordinal.isdigit() and int(ordinal) <= existing_job_calls[record.job_id]:
                continue
        if record.request_id.endswith("#1") and await connection.execute_fetchall(
            "SELECT 1 FROM usage WHERE request_id = ? AND session_id = ?",
            (record.request_id[:-2], record.session_id),
        ):
            continue
        if record.role in ("extractor", "auditor"):
            bucket = (
                record.session_id,
                record.role,
                record.created_at,
                record.model,
                record.input_tokens,
                record.output_tokens,
                record.cache_read_tokens,
                record.cache_write_tokens,
                record.reasoning_tokens,
            )
            incoming_buckets[bucket] += 1
            if incoming_buckets[bucket] <= existing_buckets[bucket]:
                continue
        await record_usage(connection, record)
    previous = await read_ledger(connection)
    contents.ledger.revision = previous.revision
    if contents.ledger != previous:
        contents.ledger.revision += 1
        await write_ledger(connection, contents.ledger, previous, log_sync=True)
    database.mark_sync_dirty()


async def record_prompt(connection: Connection, key: str, content: str) -> None:
    digest = sha256(content.encode()).hexdigest()
    await connection.execute(
        "INSERT INTO sync_prompt_state (path, sha256) VALUES (?, ?) ON CONFLICT(path) DO UPDATE SET sha256=excluded.sha256",
        (key, digest),
    )
    await append_sync_log(
        connection,
        entity="prompt_override",
        op="upsert",
        entity_id=key,
        payload={
            "path": key,
            "content": content,
            "sha256": digest,
            "updated_at": utc_now(),
        },
    )


async def append_note_paths(
    connection: Connection, paths: dict[str, list[Path]]
) -> None:
    """Open each session's imported notes, showing the first one."""
    for sid, added in paths.items():
        rows = list(
            await connection.execute_fetchall(
                "SELECT state FROM session_notes WHERE session_id=?", (sid,)
            )
        )
        state = (
            SessionNotesState.model_validate_json(rows[0][0])
            if rows
            else SessionNotesState()
        )
        for path in added:
            if str(path) not in state.paths:
                state.paths.append(str(path))
        state.active_path = str(added[0])
        await connection.execute(
            "INSERT INTO session_notes (session_id,state,updated_at) VALUES (?,?,CURRENT_TIMESTAMP) ON CONFLICT(session_id) DO UPDATE SET state=excluded.state,updated_at=excluded.updated_at",
            (sid, state.model_dump_json()),
        )


async def set_prompt_switches(
    database: Database, connection: Connection, selected: dict[str, bool]
) -> None:
    rows = list(
        await connection.execute_fetchall(
            "SELECT value FROM settings WHERE key='agent.prompts'"
        )
    )
    switches = json.loads(rows[0][0]) if rows else {}
    switches.update(selected)
    await SettingsStore(database).set("agent.prompts", switches, connection)


async def transfer_version(database: Database) -> tuple[int, int]:
    async with database.read() as connection:
        rows = list(await connection.execute_fetchall("PRAGMA data_version"))
        return connection.total_changes, rows[0][0]


async def retired_ids(database: Database) -> frozenset[tuple[str, str]]:
    async with database.read() as connection:
        rows = await connection.execute_fetchall(
            "SELECT entity, entity_id FROM sync_tombstones"
        )
        return frozenset((str(row[0]), str(row[1])) for row in rows)


async def verify_transfer_histories(
    connection: Connection, histories: dict[str, tuple[str, ...] | None]
) -> None:
    for sid, expected in histories.items():
        sessions = await connection.execute_fetchall(
            "SELECT 1 FROM sessions WHERE id=?", (sid,)
        )
        if expected is None:
            if sessions:
                raise ValueError("A destination session appeared. Reload the preview.")
            continue
        rows = await connection.execute_fetchall(
            "SELECT entry_id FROM entries WHERE session_id=? ORDER BY seq", (sid,)
        )
        if not sessions or tuple(row[0] for row in rows) != expected:
            raise ValueError("A selected history changed. Reload the preview.")
        running = await connection.execute_fetchall(
            "SELECT 1 FROM jobs j JOIN session_jobs l ON l.job_id=j.id WHERE l.session_id=? AND j.status='running' LIMIT 1",
            (sid,),
        )
        if running:
            raise ValueError("A selected session has running jobs. Reload the preview.")


async def verify_transfer_version(
    connection: Connection, expected: tuple[int, int]
) -> None:
    rows = list(await connection.execute_fetchall("PRAGMA data_version"))
    if (connection.total_changes, rows[0][0]) != expected:
        raise ValueError("Verstehen changed. Reload the preview.")


@dataclass
class TransferSnapshot:
    contents: StoreContents
    switches: dict[str, bool]
    notes_states: dict[str, SessionNotesState]
    notes_root: Path
    retired: frozenset[tuple[str, str]]
    is_paired: bool


async def _read_transfer_snapshot(path: Path, data_dir: Path) -> TransferSnapshot:
    async with aiosqlite.connect(
        f"{path.resolve().as_uri()}?mode=ro", uri=True
    ) as connection:
        await connection.execute("BEGIN")
        database = Database(connection)
        contents = await snapshot(database)
        settings = SettingsStore(database)
        switches = await settings.get("agent.prompts") or {}
        if not isinstance(switches, dict):
            raise ValueError("Invalid prompt switches")
        states = {
            item.session.id: await SessionNotesStore(database).get(item.session.id)
            for item in contents.sessions
        }
        root = Path(await settings.read_notes_dir() or data_dir / "notes")
        retired = await retired_ids(database)
        return TransferSnapshot(
            contents,
            {key: value for key, value in switches.items() if isinstance(value, bool)},
            states,
            root,
            retired,
            await paired(connection),
        )


def read_transfer_snapshot(path: Path, data_dir: Path) -> TransferSnapshot:
    """Read and decode one pinned read-only SQLite snapshot inside the transfer worker."""
    return asyncio.run(_read_transfer_snapshot(path, data_dir))
