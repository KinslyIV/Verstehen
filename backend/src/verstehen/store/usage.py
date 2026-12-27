from datetime import UTC, datetime
from typing import List

from aiosqlite import Connection
from pydantic import BaseModel, Field

from verstehen.store.database import Database
from verstehen.store.sync_log import append_sync_log


class UsageRecord(BaseModel):
    request_id: str
    session_id: str
    role: str
    account: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    reasoning_tokens: int
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    job_id: str | None = None
    job_attempt: int | None = None


USAGE_COLUMNS = (
    "request_id, session_id, role, account, model, input_tokens, output_tokens, "
    "cache_read_tokens, cache_write_tokens, reasoning_tokens, created_at, job_id, job_attempt"
)


class UsageStore:
    def __init__(self, database: Database):
        self.database = database

    async def append(self, record: UsageRecord) -> None:
        async with self.database.transaction() as connection:
            if await record_usage(connection, record):
                self.database.mark_sync_dirty()

    async def list(self, session_id: str) -> list[UsageRecord]:
        return await self._select(
            "CASE WHEN job_id IS NULL THEN session_id ELSE "
            "COALESCE((SELECT l.session_id FROM session_jobs l WHERE l.job_id = usage.job_id "
            "AND l.session_id = usage.session_id), "
            "(SELECT MIN(l.session_id) FROM session_jobs l WHERE l.job_id = usage.job_id), "
            "usage.session_id) END = ?",
            (session_id,),
        )

    async def list_graph(self) -> List[UsageRecord]:
        return await self._select("role IN ('extractor', 'auditor')", ())

    async def _select(self, where: str, params: tuple[str, ...]) -> List[UsageRecord]:
        async with self.database.read() as connection:
            async with connection.execute(
                f"SELECT {USAGE_COLUMNS} FROM usage WHERE {where} ORDER BY created_at",
                params,
            ) as cursor:
                return [
                    UsageRecord.model_validate(dict(zip(UsageRecord.model_fields, row)))
                    for row in await cursor.fetchall()
                ]


async def insert_usage(connection: Connection, record: UsageRecord) -> bool:
    cursor = await connection.execute(
        f"INSERT INTO usage ({USAGE_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(request_id) DO NOTHING",
        tuple(record.model_dump(mode="json").values()),
    )
    inserted = cursor.rowcount > 0
    await cursor.close()
    return inserted


async def record_usage(connection: Connection, record: UsageRecord) -> bool:
    """Insert a locally made usage record and log it for sync; False if already stored."""
    if not await insert_usage(connection, record):
        return False
    await append_sync_log(
        connection,
        entity="usage" if record.job_id is None else "job_usage",
        op="upsert",
        entity_id=record.request_id,
        session_id=record.session_id if record.job_id is None else None,
        payload=record.model_dump(mode="json"),
    )
    return True
