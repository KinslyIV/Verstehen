import time
from dataclasses import dataclass

from verstehen.jobs.runner import AbortOutcome, JobRunner
from verstehen.session.delivery import DeliveryService
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry
from verstehen.store.jobs import JobRecord, JobsStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.sync import SyncStore

SWEEP_INTERVAL_SECONDS = 30


@dataclass
class SessionJobs:
    jobs: list[JobRecord]
    turn_in_flight: bool


class JobService:
    """List a session's jobs and recover orphaned work, at most once per sweep interval."""

    def __init__(
        self,
        sessions_store: SessionsStore,
        jobs_store: JobsStore,
        job_runner: JobRunner,
        runtimes: RuntimeRegistry,
        delivery_service: DeliveryService,
    ):
        self.sessions_store = sessions_store
        self.jobs_store = jobs_store
        self.job_runner = job_runner
        self.runtimes = runtimes
        self.delivery_service = delivery_service
        self.last_sweep = float("-inf")

    async def list(self, session_id: str) -> SessionJobs | Refused:
        if await self.sessions_store.get(session_id) is None:
            return Refused(404, {"error": "Not found"})
        await self.delivery_service.restore_handoff(session_id)
        await self.sweep()
        await self.delivery_service.pump(session_id)
        return SessionJobs(
            await self.jobs_store.list(session_id),
            self.runtimes.get(session_id).turn_in_flight,
        )

    async def sweep(self) -> None:
        """Deliver saved results and re-run workers that died with the process."""
        now = time.monotonic()
        if now - self.last_sweep < SWEEP_INTERVAL_SECONDS:
            return
        self.last_sweep = now
        owner = await SyncStore(self.jobs_store.database).device_id()
        grouped: dict[str, list[JobRecord]] = {}
        for job in await self.jobs_store.unfinished(owner_device_id=owner):
            grouped.setdefault(job.id, []).append(job)
        for job_id, links in grouped.items():
            if self.job_runner.is_live(job_id) or any(
                self.runtimes.get(link.session_id).turn_in_flight for link in links
            ):
                continue
            if await self.jobs_store.advance_attempt(
                links[0], owner, "recovering: re-running"
            ):
                self.job_runner.start(job_id)
                await self.job_runner.changed(job_id)

    async def abort(self, job_id: str, session_id: str | None = None) -> AbortOutcome:
        return await self.job_runner.abort(job_id, session_id)
