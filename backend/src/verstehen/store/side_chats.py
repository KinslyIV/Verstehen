import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import List, Literal
from uuid import uuid4

from aiosqlite import Connection
from pydantic import BaseModel, Field

from verstehen.store.database import Database
from verstehen.store.entries import MAX_USER_IMAGES, UserImage
from verstehen.store.sync_log import append_sync_log, is_tombstoned
from verstehen.store.usage import UsageRecord, record_usage


class SideAnchor(BaseModel):
    entry_id: str
    block_text: str = ""


class SideExchange(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    role: Literal["user", "assistant"]
    text: str
    quotes: list[str] = Field(default_factory=list)
    images: list[UserImage] = Field(default_factory=list, max_length=MAX_USER_IMAGES)
    model: str | None = None
    request_id: str | None = None
    stopped: bool = False
    error: str | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    pending: bool = False


class SideThread(BaseModel):
    id: str
    anchor: SideAnchor
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    messages: list[SideExchange] = Field(default_factory=list)
    share_with_tutor: bool = True


def side_thread_payload(session_id: str, thread: SideThread) -> dict[str, object]:
    return {
        **thread.model_dump(mode="json", exclude={"messages", "created_at"}),
        "session_id": session_id,
        "created_at": thread.created_at.isoformat(),
    }


async def insert_side_thread(
    connection: Connection, session_id: str, thread: SideThread
) -> bool:
    if await is_tombstoned(connection, "side_thread", thread.id):
        return False
    cursor = await connection.execute(
        "INSERT INTO side_threads (id, session_id, anchor, created_at, share_with_tutor) "
        "VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(id) DO NOTHING",
        (
            thread.id,
            session_id,
            thread.anchor.model_dump_json(),
            thread.created_at.isoformat(),
            thread.share_with_tutor,
        ),
    )
    inserted = cursor.rowcount > 0
    await cursor.close()
    return inserted


async def update_side_thread_share(
    connection: Connection, session_id: str, thread_id: str, share_with_tutor: bool
) -> bool:
    """Change the thread's Send to main choice; False when nothing changed."""
    cursor = await connection.execute(
        "UPDATE side_threads SET share_with_tutor = ? "
        "WHERE id = ? AND session_id = ? AND share_with_tutor != ?",
        (share_with_tutor, thread_id, session_id, share_with_tutor),
    )
    changed = cursor.rowcount > 0
    await cursor.close()
    return changed


async def insert_side_exchange(
    connection: Connection, thread_id: str, exchange: SideExchange
) -> bool:
    """Append the exchange; false when it exists, or it or its thread was rewound."""
    if await is_tombstoned(connection, "side_thread", thread_id) or await is_tombstoned(
        connection, "side_exchange", f"{thread_id}:{exchange.id}"
    ):
        return False
    cursor = await connection.execute(
        "INSERT INTO side_exchanges (id, thread_id, seq, role, text, quotes, images, model, request_id, stopped, error, created_at) "
        "SELECT ?, ?, COALESCE(MAX(seq), 0) + 1, ?, ?, ?, ?, ?, ?, ?, ?, ? "
        "FROM side_exchanges WHERE thread_id = ? ON CONFLICT(thread_id, id) DO NOTHING",
        (
            exchange.id,
            thread_id,
            exchange.role,
            exchange.text,
            json.dumps(exchange.quotes),
            json.dumps([image.model_dump(mode="json") for image in exchange.images]),
            exchange.model,
            exchange.request_id,
            exchange.stopped,
            exchange.error,
            exchange.created_at.isoformat(),
            thread_id,
        ),
    )
    inserted = cursor.rowcount > 0
    await cursor.close()
    return inserted


class SideChatsStore:
    """Persist segment threads and append-only exchanges, removed with their session."""

    def __init__(self, database: Database):
        self.database = database

    async def list(self, session_id: str) -> list[SideThread]:
        return await self._threads("t.session_id = ?", (session_id,))

    async def get(self, session_id: str, thread_id: str) -> SideThread | None:
        threads = await self._threads(
            "t.session_id = ? AND t.id = ?", (session_id, thread_id)
        )
        return threads[0] if threads else None

    async def for_segment(self, session_id: str, entry_id: str) -> SideThread | None:
        """The earliest thread anchored to this teaching segment, whatever its id."""
        threads = await self._threads(
            "t.session_id = ? AND json_extract(t.anchor, '$.entry_id') = ?",
            (session_id, entry_id),
        )
        return threads[0] if threads else None

    async def _threads(self, where: str, params: tuple[str, ...]) -> List[SideThread]:
        """Matching threads in creation order with their exchanges, in one query."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT t.id, t.anchor, t.created_at, e.id, e.role, e.text, e.quotes, "
                "e.model, e.request_id, e.stopped, e.error, e.created_at, e.images, "
                "t.share_with_tutor "
                "FROM side_threads t LEFT JOIN side_exchanges e ON e.thread_id = t.id "
                f"WHERE {where} ORDER BY t.created_at, t.rowid, e.seq",
                params,
            ) as cursor:
                rows = await cursor.fetchall()
        threads: dict[str, SideThread] = {}
        for row in rows:
            thread = threads.get(row[0])
            if thread is None:
                thread = threads[row[0]] = SideThread(
                    id=row[0],
                    anchor=SideAnchor.model_validate_json(row[1]),
                    created_at=row[2],
                    share_with_tutor=bool(row[13]),
                )
            if row[3] is not None:
                thread.messages.append(
                    SideExchange(
                        id=row[3],
                        role=row[4],
                        text=row[5],
                        quotes=json.loads(row[6]),
                        model=row[7],
                        request_id=row[8],
                        stopped=bool(row[9]),
                        error=row[10],
                        created_at=row[11],
                        images=json.loads(row[12]),
                    )
                )
        return list(threads.values())

    async def set_share_with_tutor(
        self, session_id: str, thread_id: str, share_with_tutor: bool
    ) -> SideThread | None:
        thread = await self.get(session_id, thread_id)
        if thread is None:
            return None
        thread.share_with_tutor = share_with_tutor
        async with self.database.transaction() as connection:
            if await update_side_thread_share(
                connection, session_id, thread_id, share_with_tutor
            ):
                await append_sync_log(
                    connection,
                    entity="side_thread",
                    op="upsert",
                    entity_id=thread_id,
                    session_id=session_id,
                    payload=side_thread_payload(session_id, thread),
                )
                self.database.mark_sync_dirty()
        return thread

    async def append(
        self,
        session_id: str,
        thread: SideThread,
        exchange: SideExchange | None,
        usage: Sequence[UsageRecord] = (),
    ) -> None:
        await self.append_many(
            session_id, thread, [] if exchange is None else [exchange], usage
        )

    async def append_many(
        self,
        session_id: str,
        thread: SideThread,
        exchanges: Sequence[SideExchange],
        usage: Sequence[UsageRecord] = (),
    ) -> None:
        """Save the thread if new and the exchanges in order, all in one transaction."""
        async with self.database.transaction() as connection:
            dirty = False
            if await insert_side_thread(connection, session_id, thread):
                await append_sync_log(
                    connection,
                    entity="side_thread",
                    op="upsert",
                    entity_id=thread.id,
                    session_id=session_id,
                    payload=side_thread_payload(session_id, thread),
                )
                dirty = True
            for exchange in exchanges:
                if await insert_side_exchange(connection, thread.id, exchange):
                    await append_sync_log(
                        connection,
                        entity="side_exchange",
                        op="upsert",
                        entity_id=f"{thread.id}:{exchange.id}",
                        session_id=session_id,
                        payload={
                            **exchange.model_dump(
                                mode="json", exclude={"pending", "created_at"}
                            ),
                            "thread_id": thread.id,
                            "session_id": session_id,
                            "created_at": exchange.created_at.isoformat(),
                        },
                    )
                    dirty = True
            for record in usage:
                if await record_usage(connection, record):
                    dirty = True
            if dirty:
                self.database.mark_sync_dirty()
