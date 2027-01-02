from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import List, Literal
from uuid import uuid4

from aiosqlite import Connection
from pydantic import BaseModel, Field, JsonValue, TypeAdapter

from verstehen.store.database import Database
from verstehen.store.sync_log import append_sync_log, local_device_id

JSON = TypeAdapter(JsonValue)
JobKind = Literal["research", "demo", "visual", "pdf"]
JobStatus = Literal["running", "done", "error"]
DeliveryKind = Literal["result", "abort", "failure"]
DeliveryStatus = Literal["pending", "delivered"]
ABORTED = "Aborted by learner"
SIDE_JOB_PREFIX = "verstehen-side:"


def side_job_question(call_id: str) -> str | None:
    if call_id.startswith(SIDE_JOB_PREFIX):
        return call_id.split(":", 2)[1] or None
    return None


class JobDelivery(BaseModel):
    kind: DeliveryKind
    status: DeliveryStatus


class JobUsage(BaseModel):
    """Token totals of one worker run, summed over its model calls."""

    account_kind: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    reasoning_tokens: int = 0
    steps: int = 0


class JobRecord(BaseModel):
    """A shared execution projected into one interested conversation."""

    id: str = Field(default_factory=lambda: uuid4().hex)
    session_id: str
    kind: JobKind
    tool_call_id: str
    input: JsonValue
    status: JobStatus = "running"
    activity: str = "starting"
    result: JsonValue | None = None
    error: str | None = None
    delivery: JobDelivery | None = None
    usage: JobUsage | None = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    owner_device_id: str | None = None
    attempt: int = 1
    revision: int = 0
    generation: int = 0


class JobSource(BaseModel):
    original: str
    replacement: str
    uploaded: bool = False


class JobPatch(BaseModel):
    """Fields to change; only the fields that were set are written."""

    status: JobStatus | None = None
    activity: str | None = None
    result: JsonValue | None = None
    error: str | None = None
    delivery: JobDelivery | None = None
    usage: JobUsage | None = None


class JobLink(BaseModel):
    id: str
    session_id: str
    job_id: str
    tool_call_id: str
    cancelled_at: str | None = None
    legacy_delivered: bool = False


JOB_COLUMNS = (
    "id",
    "kind",
    "input",
    "status",
    "activity",
    "result",
    "error",
    "delivery_kind",
    "usage",
    "created_at",
    "updated_at",
    "owner_device_id",
    "attempt",
    "revision",
    "generation",
)
JOB_QUERY = ", ".join(JOB_COLUMNS)
DELIVERED = """EXISTS (
    SELECT 1 FROM entries e WHERE e.session_id = l.session_id
    AND json_extract(e.payload, '$.marker_type') IN ('subagent-steer', 'subagent-abort')
    AND json_extract(e.payload, '$.details.job_id') = j.id
)"""
INTERESTED = "EXISTS (SELECT 1 FROM session_jobs WHERE job_id = jobs.id AND cancelled_at IS NULL)"
DETAILS = (
    f"SELECT j.*, l.session_id, l.tool_call_id, l.cancelled_at, "
    f"(l.legacy_delivered OR {DELIVERED}) AS delivered "
    "FROM jobs j JOIN session_jobs l ON l.job_id = j.id "
)


def encode(value: JsonValue | BaseModel | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, BaseModel):
        return value.model_dump_json()
    return JSON.dump_json(value).decode()


def job_payload(row: tuple) -> dict:
    values = dict(zip(JOB_COLUMNS, row, strict=True))
    for key in ("input", "result", "usage"):
        if values[key] is not None:
            values[key] = JSON.validate_json(values[key])
    return values


def record_from_row(row: tuple) -> JobRecord:
    values = job_payload(row[: len(JOB_COLUMNS)])
    session_id, tool_call_id, cancelled_at, delivered = row[len(JOB_COLUMNS) :]
    kind = values.pop("delivery_kind")
    if cancelled_at is not None:
        values.update(status="error", activity="aborted", error=ABORTED, result=None)
        kind = "abort"
    return JobRecord(
        **values,
        session_id=session_id,
        tool_call_id=tool_call_id,
        delivery=None
        if kind is None
        else JobDelivery(kind=kind, status="delivered" if delivered else "pending"),
    )


async def log_job(connection: Connection, job_id: str) -> None:
    rows = list(
        await connection.execute_fetchall(
            f"SELECT {JOB_QUERY} FROM jobs WHERE id = ?", (job_id,)
        )
    )
    if not rows:
        return
    await append_sync_log(
        connection,
        entity="job",
        op="upsert",
        entity_id=job_id,
        payload=job_payload(tuple(rows[0])),
    )


async def log_job_link(connection: Connection, link: JobLink) -> None:
    await append_sync_log(
        connection,
        entity="session_job",
        op="upsert",
        entity_id=link.id,
        session_id=link.session_id,
        payload=link.model_dump(mode="json"),
    )


async def insert_job(connection: Connection, job: JobRecord) -> JobLink:
    values = job.model_dump(
        mode="json", exclude={"delivery", "session_id", "tool_call_id"}
    )
    values.update(
        delivery_kind=None if job.delivery is None else job.delivery.kind,
        created_at=job.created_at.isoformat(),
        updated_at=job.updated_at.isoformat(),
        owner_device_id=job.owner_device_id or await local_device_id(connection),
    )
    for key in ("input", "result", "usage"):
        values[key] = encode(getattr(job, key))
    await connection.execute(
        f"INSERT INTO jobs ({JOB_QUERY}) VALUES ({', '.join('?' for _ in JOB_COLUMNS)})",
        tuple(values[key] for key in JOB_COLUMNS),
    )
    link = JobLink(
        id=f"{job.session_id}:{job.id}",
        session_id=job.session_id,
        job_id=job.id,
        tool_call_id=job.tool_call_id,
        legacy_delivered=job.delivery is not None
        and job.delivery.status == "delivered"
        and not bool(
            await connection.execute_fetchall(
                f"SELECT 1 FROM (SELECT ? AS session_id) AS l, (SELECT ? AS id) AS j WHERE {DELIVERED}",
                (job.session_id, job.id),
            )
        ),
    )
    await connection.execute(
        "INSERT INTO session_jobs (id, session_id, job_id, tool_call_id, legacy_delivered) "
        "VALUES (?, ?, ?, ?, ?)",
        (
            link.id,
            link.session_id,
            link.job_id,
            link.tool_call_id,
            link.legacy_delivered,
        ),
    )
    return link


class JobsStore:
    """Persist shared executions and each lesson's independent interest and delivery."""

    def __init__(self, database: Database):
        self.database = database

    async def create(
        self, session_id: str, kind: JobKind, tool_call_id: str, input: JsonValue
    ) -> JobRecord:
        async with self.database.transaction() as connection:
            rows = await connection.execute_fetchall(
                DETAILS + "WHERE l.session_id = ? AND l.tool_call_id = ?",
                (session_id, tool_call_id),
            )
            if rows:
                return record_from_row(tuple(next(iter(rows))))
            job = JobRecord(
                session_id=session_id,
                kind=kind,
                tool_call_id=tool_call_id,
                input=input,
                owner_device_id=await local_device_id(connection),
            )
            link = await insert_job(connection, job)
            await log_job_link(connection, link)
            await log_job(connection, job.id)
            self.database.mark_sync_dirty()
        return job

    async def select(
        self, where: str, parameters: tuple, *, order: str = "j.created_at, j.id, l.id"
    ) -> List[JobRecord]:
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall(
                DETAILS + where + f" ORDER BY {order}", parameters
            )
            return [record_from_row(tuple(row)) for row in rows]

    async def get(self, job_id: str, session_id: str | None = None) -> JobRecord | None:
        rows = await self.select(
            "WHERE j.id = ? AND (? IS NULL OR l.session_id = ?)",
            (job_id, session_id, session_id),
            order="l.cancelled_at IS NOT NULL, l.rowid LIMIT 1",
        )
        return rows[0] if rows else None

    async def find(self, session_id: str, tool_call_id: str) -> JobRecord | None:
        rows = await self.select(
            "WHERE l.session_id = ? AND l.tool_call_id = ?", (session_id, tool_call_id)
        )
        return rows[0] if rows else None

    async def list(self, session_id: str) -> List[JobRecord]:
        return await self.select("WHERE l.session_id = ?", (session_id,))

    async def running(self, session_id: str) -> List[JobRecord]:
        return await self.select(
            "WHERE l.session_id = ? AND j.status = 'running' AND l.cancelled_at IS NULL",
            (session_id,),
        )

    async def pending_deliveries(self, session_id: str) -> List[JobRecord]:
        return await self.select(
            "WHERE l.session_id = ? AND (j.delivery_kind IS NOT NULL OR l.cancelled_at IS NOT NULL) "
            f"AND NOT l.legacy_delivered AND NOT {DELIVERED}",
            (session_id,),
        )

    async def unfinished(self, *, owner_device_id: str) -> List[JobRecord]:
        return await self.select(
            "WHERE j.status = 'running' AND j.owner_device_id = ? AND l.cancelled_at IS NULL",
            (owner_device_id,),
        )

    async def sessions(self, job_id: str) -> List[str]:
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall(
                "SELECT session_id FROM session_jobs WHERE job_id = ? ORDER BY session_id",
                (job_id,),
            )
            return [row[0] for row in rows]

    async def advance_attempt(
        self,
        expected: JobRecord,
        owner: str,
        activity: str,
        *,
        explicit: bool = False,
        guard: Callable[[], bool] | None = None,
        source: JobSource | None = None,
    ) -> bool:
        """Replace only the still-current attempt while the initiating link is waiting."""
        async with self.database.transaction() as connection:
            if guard and not guard():
                return False
            rows = await connection.execute_fetchall(
                "UPDATE jobs SET generation = generation + ?, attempt = attempt + 1, revision = 0, "
                "owner_device_id = ?, activity = ?, error = NULL, usage = NULL, updated_at = ? "
                "WHERE id = ? AND status = 'running' AND generation = ? AND attempt = ? "
                "AND owner_device_id = ? AND revision = ? "
                "AND EXISTS (SELECT 1 FROM session_jobs WHERE job_id = jobs.id "
                "AND session_id = ? AND cancelled_at IS NULL) RETURNING id",
                (
                    int(explicit),
                    owner,
                    activity,
                    datetime.now(UTC).isoformat(),
                    expected.id,
                    expected.generation,
                    expected.attempt,
                    expected.owner_device_id,
                    expected.revision,
                    expected.session_id,
                ),
            )
            if rows:
                if source is not None:
                    await connection.execute(
                        "INSERT INTO job_sources VALUES (?, ?, ?, ?) ON CONFLICT(job_id) DO UPDATE "
                        "SET original = excluded.original, replacement = excluded.replacement, "
                        "uploaded = excluded.uploaded",
                        (
                            expected.id,
                            source.original,
                            source.replacement,
                            source.uploaded,
                        ),
                    )
                await log_job(connection, expected.id)
                self.database.mark_sync_dirty()
        return bool(rows)

    async def source(self, job_id: str) -> JobSource | None:
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall(
                "SELECT original, replacement, uploaded FROM job_sources WHERE job_id = ?",
                (job_id,),
            )
        return (
            JobSource.model_validate(
                dict(zip(JobSource.model_fields, next(iter(rows))))
            )
            if rows
            else None
        )

    async def clear_inactive_sources(
        self, owner: str, remove_upload: Callable[[str], Awaitable[bool]]
    ) -> None:
        async with self.database.transaction() as connection:
            rows = await connection.execute_fetchall(
                "SELECT job_id, replacement, uploaded FROM job_sources WHERE NOT EXISTS ("
                "SELECT 1 FROM jobs WHERE jobs.id = job_sources.job_id AND status = 'running' "
                f"AND owner_device_id = ? AND {INTERESTED})",
                (owner,),
            )
            for job_id, path, uploaded in rows:
                if not uploaded or await remove_upload(path):
                    await connection.execute(
                        "DELETE FROM job_sources WHERE job_id = ?", (job_id,)
                    )

    async def update(
        self,
        job_id: str,
        patch: JobPatch,
        *,
        only_if: str | None = None,
        worker: JobRecord | None = None,
        publish: bool = True,
    ) -> bool:
        columns: list[str] = []
        values: list = []
        for field in sorted(patch.model_fields_set):
            value = getattr(patch, field)
            if field == "delivery":
                columns.append("delivery_kind = ?")
                values.append(None if value is None else value.kind)
            else:
                columns.append(f"{field} = ?")
                values.append(
                    value if field in {"status", "activity", "error"} else encode(value)
                )
        columns.extend(("updated_at = ?", "revision = revision + 1"))
        values.extend((datetime.now(UTC).isoformat(), job_id))
        condition = f" AND {only_if}" if only_if else ""
        if worker is not None:
            condition += f" AND generation = ? AND attempt = ? AND owner_device_id = ? AND {INTERESTED}"
            values.extend((worker.generation, worker.attempt, worker.owner_device_id))
        async with self.database.transaction() as connection:
            rows = await connection.execute_fetchall(
                f"UPDATE jobs SET {', '.join(columns)} WHERE id = ?{condition} RETURNING id",
                values,
            )
            if rows and publish:
                await log_job(connection, job_id)
                self.database.mark_sync_dirty()
        return bool(rows)

    async def update_running(
        self,
        job_id: str,
        patch: JobPatch,
        *,
        worker: JobRecord | None = None,
        publish: bool = True,
    ) -> bool:
        return await self.update(
            job_id,
            patch,
            only_if="status = 'running'",
            worker=worker,
            publish=publish,
        )

    async def publish_progress(self, worker: JobRecord) -> None:
        async with self.database.transaction() as connection:
            rows = await connection.execute_fetchall(
                "SELECT 1 FROM jobs WHERE id = ? AND status = 'running' "
                f"AND generation = ? AND attempt = ? AND owner_device_id = ? AND {INTERESTED} AND NOT EXISTS ("
                "SELECT 1 FROM sync_log WHERE entity = 'job' AND entity_id = jobs.id "
                "AND COALESCE(json_extract(payload, '$.generation'), 0) = jobs.generation "
                "AND json_extract(payload, '$.attempt') = jobs.attempt "
                "AND json_extract(payload, '$.owner_device_id') = jobs.owner_device_id "
                "AND json_extract(payload, '$.revision') = jobs.revision)",
                (worker.id, worker.generation, worker.attempt, worker.owner_device_id),
            )
            if rows:
                await log_job(connection, worker.id)
                self.database.mark_sync_dirty()

    async def cancel(self, job: JobRecord) -> bool:
        async with self.database.transaction() as connection:
            rows = await connection.execute_fetchall(
                "UPDATE session_jobs SET cancelled_at = ? WHERE job_id = ? AND session_id = ? "
                "AND cancelled_at IS NULL AND EXISTS "
                "(SELECT 1 FROM jobs WHERE id = job_id AND status = 'running') "
                "RETURNING id, session_id, job_id, tool_call_id, cancelled_at, legacy_delivered",
                (datetime.now(UTC).isoformat(), job.id, job.session_id),
            )
            if rows:
                await log_job_link(
                    connection,
                    JobLink.model_validate(
                        dict(zip(JobLink.model_fields, next(iter(rows))))
                    ),
                )
                self.database.mark_sync_dirty()
        return bool(rows)
