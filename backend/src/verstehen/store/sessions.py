import re
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from typing import List, Literal
from uuid import uuid4

from aiosqlite import Connection
from pydantic import BaseModel, Field

from verstehen.store.database import Database
from verstehen.store.graph import GraphLedger, GraphStore, read_ledger, write_ledger
from verstehen.store.settings import ModelPick, ThinkingLevel
from verstehen.store.syllabi import prune_session_from_syllabi
from verstehen.store.sync_log import (
    append_sync_log,
    prune_unlinked_jobs,
    record_tombstone,
)

SessionKind = Literal["teach", "practice", "chat", "code"]


class Session(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    title: str
    kind: SessionKind = "teach"
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    model_account: str | None = None
    model_id: str | None = None
    thinking_level: ThinkingLevel | None = None
    archived: bool = Field(default_factory=lambda: False)

    @property
    def model_pick(self) -> ModelPick | None:
        if self.model_account is None or self.model_id is None:
            return None
        return ModelPick(
            account=self.model_account,
            model=self.model_id,
            thinking_level=self.thinking_level,
        )


SYNC_PEERS = (
    "(EXISTS (SELECT 1 FROM sync_state WHERE server_url IS NOT NULL) "
    "OR EXISTS (SELECT 1 FROM devices WHERE revoked_at IS NULL))"
)

IMAGE_HASH = re.compile(r"[0-9a-f]{64}")


async def insert_session(connection: Connection, session: Session) -> None:
    await connection.execute(
        "INSERT INTO sessions (id, title, kind, created_at, updated_at, model_account, model_id, thinking_level, archived) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            session.id,
            session.title,
            session.kind,
            session.created_at.isoformat(),
            session.updated_at.isoformat(),
            session.model_account,
            session.model_id,
            session.thinking_level,
            int(session.archived),
        ),
    )


async def _log_session_upsert(connection: Connection, session: Session) -> None:
    await append_sync_log(
        connection,
        entity="session",
        op="upsert",
        entity_id=session.id,
        session_id=session.id,
        payload=session.model_dump(mode="json"),
    )


class SessionsStore:
    def __init__(self, database: Database):
        self.database = database

    def new_session(
        self,
        title: str,
        pick: ModelPick | None = None,
        kind: SessionKind = "teach",
    ) -> Session:
        return Session(
            title=title,
            kind=kind,
            model_account=pick.account if pick else None,
            model_id=pick.model if pick else None,
            thinking_level=pick.thinking_level if pick else None,
        )

    async def insert(
        self,
        connection: Connection,
        session: Session,
        client_request_id: str | None = None,
    ) -> None:
        """Insert and sync-log a session inside a transaction the caller holds."""
        await insert_session(connection, session)
        if client_request_id:
            await connection.execute(
                "INSERT INTO session_create_requests (request_id, session_id) VALUES (?, ?)",
                (client_request_id, session.id),
            )
        await _log_session_upsert(connection, session)
        self.database.mark_sync_dirty()

    async def create(
        self,
        title: str,
        pick: ModelPick | None = None,
        kind: SessionKind = "teach",
        client_request_id: str | None = None,
    ) -> Session:
        session = self.new_session(title, pick, kind)
        async with self.database.transaction() as connection:
            await self.insert(connection, session, client_request_id=client_request_id)
        return session

    async def get_by_create_request(self, request_id: str) -> Session | None:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT s.id, s.title, s.kind, s.created_at, s.updated_at, "
                "s.model_account, s.model_id, s.thinking_level, s.archived "
                "FROM session_create_requests r "
                "JOIN sessions s ON s.id = r.session_id "
                "WHERE r.request_id = ?",
                (request_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        return Session.model_validate(dict(zip(Session.model_fields, row)))

    async def get(self, session_id: str) -> Session | None:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT id, title, kind, created_at, updated_at, model_account, model_id, thinking_level, archived FROM sessions WHERE id = ?",
                (session_id,),
            ) as cursor:
                row = await cursor.fetchone()
        return (
            None
            if row is None
            else Session.model_validate(dict(zip(Session.model_fields, row)))
        )

    async def existing_ids(self, session_ids: Iterable[str]) -> set[str]:
        """Which of `session_ids` are sessions."""
        wanted = sorted(set(session_ids))
        found: set[str] = set()
        async with self.database.read() as connection:
            for start in range(0, len(wanted), 500):
                chunk = wanted[start : start + 500]
                marks = ",".join("?" * len(chunk))
                async with connection.execute(
                    f"SELECT id FROM sessions WHERE id IN ({marks})", chunk
                ) as cursor:
                    found.update(row[0] for row in await cursor.fetchall())
        return found

    async def list(self) -> List[Session]:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT id, title, kind, created_at, updated_at, model_account, model_id, thinking_level, archived FROM sessions ORDER BY updated_at DESC"
            ) as cursor:
                return [
                    Session.model_validate(dict(zip(Session.model_fields, row)))
                    for row in await cursor.fetchall()
                ]

    async def rename(
        self, session_id: str, title: str, *, while_entry: str | None = None
    ) -> bool:
        """Rename the session; with `while_entry`, only if it still holds that entry."""
        renamed = await self.update(session_id, title=title, while_entry=while_entry)
        return renamed is not None

    async def update(
        self,
        session_id: str,
        *,
        title: str | None = None,
        pick: ModelPick | None = None,
        archived: bool | None = None,
        while_entry: str | None = None,
    ) -> Session | None:
        fields: dict[str, str | int | None] = {}
        if title is not None:
            title = title.strip()
            if not title:
                raise ValueError("Session title must not be empty")
            fields["title"] = title
        if pick is not None:
            fields.update(
                model_account=pick.account,
                model_id=pick.model,
                thinking_level=pick.thinking_level,
            )
        if archived is not None:
            fields["archived"] = int(archived)
        if not fields:
            raise ValueError("Session update needs a title, model, or archived state")
        assignments = ", ".join(f"{field} = ?" for field in fields)
        columns = ", ".join(Session.model_fields)
        async with self.database.transaction() as connection:
            async with connection.execute(
                f"UPDATE sessions SET {assignments} WHERE id = ? AND (? IS NULL OR EXISTS "
                "(SELECT 1 FROM entries WHERE session_id = sessions.id AND entry_id = ?)) "
                f"RETURNING {columns}",
                (*fields.values(), session_id, while_entry, while_entry),
            ) as cursor:
                row = await cursor.fetchone()
            if row is None:
                return None
            session = Session.model_validate(dict(zip(Session.model_fields, row)))
            await _log_session_upsert(connection, session)
            self.database.mark_sync_dirty()
            return session

    async def delete(self, session_id: str) -> bool:
        async with self.database.transaction() as connection:
            job_ids = [
                str(row[0])
                for row in await connection.execute_fetchall(
                    "SELECT DISTINCT job_id FROM session_jobs WHERE session_id = ?",
                    (session_id,),
                )
            ]
            async with connection.execute(
                "DELETE FROM sessions WHERE id = ?", (session_id,)
            ) as cursor:
                deleted = cursor.rowcount > 0
            if deleted:
                await prune_unlinked_jobs(connection, job_ids)
                await connection.execute(
                    "DELETE FROM portable_attachments WHERE id = ?",
                    (f"session:{session_id}",),
                )
                await prune_session_from_syllabi(connection, session_id, log_sync=True)
                await record_tombstone(
                    connection, entity="session", entity_id=session_id
                )
                await append_sync_log(
                    connection,
                    entity="session",
                    op="delete",
                    entity_id=session_id,
                    session_id=session_id,
                    payload={"id": session_id},
                )
                self.database.mark_sync_dirty()
            return deleted

    async def delete_with_graph(
        self,
        session_id: str,
        graph_store: GraphStore,
        mutate_graph: Callable[[GraphLedger], None],
        *,
        pruned_syllabi: List[str] | None = None,
    ) -> set[str]:
        """Delete a session and update the graph ledger in one SQLite transaction."""
        assert graph_store.database is self.database
        changed = False
        revision = 0
        async with self.database.transaction() as connection:
            ledger = await read_ledger(connection)
            revision = ledger.revision
            previous = ledger.model_copy(deep=True)
            mutate_graph(ledger)
            if ledger != previous:
                revision += 1
                ledger.revision = revision
                await write_ledger(connection, ledger, previous, log_sync=True)
                changed = True
                self.database.mark_sync_dirty()
            job_ids = [
                str(row[0])
                for row in await connection.execute_fetchall(
                    "SELECT DISTINCT job_id FROM session_jobs WHERE session_id = ?",
                    (session_id,),
                )
            ]
            orphaned = await find_unreferenced_image_hashes(connection, session_id)
            async with connection.execute(
                "DELETE FROM sessions WHERE id = ?", (session_id,)
            ) as cursor:
                deleted = cursor.rowcount > 0
            await connection.execute(
                "DELETE FROM portable_attachments WHERE id = ?",
                (f"session:{session_id}",),
            )
            if deleted:
                await prune_unlinked_jobs(connection, job_ids)
                affected = await prune_session_from_syllabi(
                    connection, session_id, log_sync=True
                )
                if pruned_syllabi is not None:
                    pruned_syllabi.extend(sorted(affected))
                await record_tombstone(
                    connection, entity="session", entity_id=session_id
                )
                await append_sync_log(
                    connection,
                    entity="session",
                    op="delete",
                    entity_id=session_id,
                    session_id=session_id,
                    payload={"id": session_id},
                )
                self.database.mark_sync_dirty()
        if changed and graph_store.changed is not None:
            graph_store.changed(revision)
        return orphaned

    async def list_referenced_image_hashes(self) -> set[str]:
        """Every image hash any session's entries, jobs, or side chats mention."""
        async with (
            self.database.read() as connection,
            connection.execute(
                "SELECT payload FROM entries "
                "UNION ALL SELECT result FROM jobs j WHERE result IS NOT NULL "
                f"AND ({SYNC_PEERS} OR EXISTS (SELECT 1 FROM session_jobs WHERE job_id = j.id)) "
                "UNION ALL SELECT images FROM side_exchanges"
            ) as cursor,
        ):
            return image_hashes_in(await cursor.fetchall())

    async def unreferenced_image_hashes(self, session_id: str) -> set[str]:
        """Image hashes this session's entries, jobs, or side chats mention that no other session does."""
        async with self.database.read() as connection:
            return await find_unreferenced_image_hashes(connection, session_id)


def image_hashes_in(rows: Iterable[Sequence[str]]) -> set[str]:
    return {found for row in rows for found in IMAGE_HASH.findall(row[0])}


async def find_unreferenced_image_hashes(
    connection: Connection, session_id: str
) -> set[str]:
    async with connection.execute(
        "SELECT payload FROM entries WHERE session_id = ? "
        "UNION ALL SELECT j.result FROM jobs j JOIN session_jobs l ON l.job_id = j.id "
        "WHERE l.session_id = ? AND j.result IS NOT NULL "
        "UNION ALL SELECT e.images FROM side_exchanges e "
        "JOIN side_threads t ON t.id = e.thread_id WHERE t.session_id = ?",
        (session_id, session_id, session_id),
    ) as cursor:
        mentioned = image_hashes_in(await cursor.fetchall())
    unreferenced = set()
    for image_hash in mentioned:
        async with connection.execute(
            "SELECT 1 FROM entries WHERE session_id != ? AND payload LIKE ? "
            "UNION ALL SELECT 1 FROM jobs j JOIN session_jobs l ON l.job_id = j.id "
            "WHERE l.session_id != ? AND j.result LIKE ? "
            "UNION ALL SELECT 1 FROM jobs j WHERE j.result LIKE ? "
            f"AND NOT EXISTS (SELECT 1 FROM session_jobs l WHERE l.job_id = j.id) AND {SYNC_PEERS} "
            "UNION ALL SELECT 1 FROM side_exchanges e JOIN side_threads t ON t.id = e.thread_id "
            "WHERE t.session_id != ? AND e.images LIKE ? LIMIT 1",
            (
                session_id,
                f"%{image_hash}%",
                session_id,
                f"%{image_hash}%",
                f"%{image_hash}%",
                session_id,
                f"%{image_hash}%",
            ),
        ) as cursor:
            if await cursor.fetchone() is None:
                unreferenced.add(image_hash)
    return unreferenced
