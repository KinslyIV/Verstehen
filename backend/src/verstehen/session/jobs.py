import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import List

from pydantic_ai.exceptions import AgentRunError

from verstehen.jobs.runner import AbortOutcome, JobRunner, MissingJobSource, source_path
from verstehen.session.delivery import DeliveryService, delivery_waits_for_learner
from verstehen.session.projection import failed_response_at_end
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry
from verstehen.store.database import wait_for_completion
from verstehen.store.devices import DevicesStore
from verstehen.store.jobs import JobRecord, JobSource, JobsStore, side_job_question
from verstehen.store.sessions import SessionsStore
from verstehen.store.side_chats import SideChatsStore
from verstehen.store.sync import SyncStore
from verstehen.teaching.practice.state import pending_problem_dismissal_of

SWEEP_INTERVAL_SECONDS = 30
RESTART_STALE_SECONDS = 60


class JobView(JobRecord):
    owner: str = "Other device"
    here: bool = False
    owner_connected: bool = False
    restart_after: datetime | None = None
    wait_reason: str | None = None


@dataclass
class SessionJobs:
    jobs: list[JobView]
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
        self.peer_connection: Callable[[str], tuple[bool, float, str]] | None = None

    async def list(self, session_id: str) -> SessionJobs | Refused:
        if await self.sessions_store.get(session_id) is None:
            return Refused(404, {"error": "Not found"})
        await self.delivery_service.restore_handoff(session_id)
        await self.sweep()
        await self.delivery_service.pump(session_id)
        return SessionJobs(
            await self.views(session_id),
            self.runtimes.get(session_id).turn_in_flight,
        )

    async def views(
        self, session_id: str, *, include_delivery_wait: bool = True
    ) -> List[JobView]:
        jobs = await self.jobs_store.list(session_id)
        if not jobs:
            return []
        if any(side_job_question(job.tool_call_id) for job in jobs):
            threads = await SideChatsStore(self.jobs_store.database).list(session_id)
            questions = {
                message.id for thread in threads for message in thread.messages
            }
            jobs = [
                job
                for job in jobs
                if (question := side_job_question(job.tool_call_id)) is None
                or question in questions
            ]
        owner = await SyncStore(self.jobs_store.database).device_id()
        peers = await DevicesStore(self.jobs_store.database).sync_peers()
        wait_reason = (
            await self.delivery_wait(session_id)
            if include_delivery_wait
            and any(
                side_job_question(job.tool_call_id) is None
                and job.delivery
                and job.delivery.status == "pending"
                for job in jobs
            )
            else None
        )
        views = []
        for job in jobs:
            here = job.owner_device_id == owner
            _, label = peers.get(job.owner_device_id or "", ("", "Other device"))
            connected, deadline, remote_label = self.reachability(job)
            if remote_label:
                label = remote_label
            may_restart = not here and job.status == "running"
            views.append(
                JobView(
                    **job.model_dump(),
                    owner="This device" if here else label,
                    here=here,
                    owner_connected=here or connected,
                    restart_after=max(
                        job.updated_at + timedelta(seconds=RESTART_STALE_SECONDS),
                        deadline,
                    )
                    if may_restart
                    else None,
                    wait_reason=wait_reason
                    if side_job_question(job.tool_call_id) is None
                    and job.delivery
                    and job.delivery.status == "pending"
                    else None,
                )
            )
        return views

    async def delivery_wait(self, session_id: str) -> str:
        service = self.delivery_service
        runtime = self.runtimes.get(session_id)
        entries = await service.entries_store.list(session_id)
        if delivery_waits_for_learner(entries) or pending_problem_dismissal_of(entries):
            return "Waiting for your answer or Continue"
        if runtime.failure or failed_response_at_end(entries):
            return "Waiting for Retry"
        if (await service.rewinds_store.state(session_id)).awaiting_learner:
            return "Waiting for your next message"
        if not runtime.can_claim_turn():
            return "Waiting for the lesson turn"
        if not service.focused(session_id):
            return "Waiting for the lesson to be active"
        return "Waiting for delivery or background consent"

    def reachability(self, job: JobRecord) -> tuple[bool, datetime, str]:
        now = datetime.now(UTC)
        if not self.peer_connection or not job.owner_device_id:
            return False, datetime.min.replace(tzinfo=UTC), ""
        connected, last_seen, label = self.peer_connection(job.owner_device_id)
        remaining = last_seen + RESTART_STALE_SECONDS - time.monotonic()
        deadline = (
            now + timedelta(seconds=remaining)
            if remaining > 0
            else datetime.min.replace(tzinfo=UTC)
        )
        return connected, deadline, label

    async def restart_candidate(
        self, job_id: str, session_id: str
    ) -> tuple[JobRecord, str] | Refused:
        job = await self.jobs_store.get(job_id, session_id)
        if job is None:
            return Refused(404, {"error": "Job not found."})
        owner = await SyncStore(self.jobs_store.database).device_id()
        if (
            job.owner_device_id == owner
            or job.status != "running"
            or not self.stale(job)
        ):
            return Refused(
                409,
                {
                    "error": "Restart requires an unreachable owner and 60 seconds without progress."
                },
            )
        return job, owner

    def stale(self, job: JobRecord) -> bool:
        connected, deadline, _ = self.reachability(job)
        return (
            not connected
            and datetime.now(UTC) >= deadline
            and datetime.now(UTC)
            >= job.updated_at + timedelta(seconds=RESTART_STALE_SECONDS)
        )

    async def restart(
        self,
        job_id: str,
        session_id: str,
        replacement: str | None,
        upload: bytes | None,
    ) -> None | Refused:
        candidate = await self.restart_candidate(job_id, session_id)
        if isinstance(candidate, Refused):
            return candidate
        job, owner = candidate
        original = source_path(job)
        if (replacement is not None or upload is not None) and not original:
            return Refused(400, {"error": "This job takes no file source."})
        source: JobSource | None = None
        previous = await self.jobs_store.source(job_id)
        landed = False
        runner = self.job_runner
        try:
            if original and upload is not None:
                source = await runner.upload_source(original, upload)
            elif original and replacement:
                source = JobSource(original=original, replacement=replacement)
            await runner.preflight(job, source)
            advance = asyncio.create_task(
                self.jobs_store.advance_attempt(
                    job,
                    owner,
                    "restarting on this device",
                    explicit=True,
                    guard=lambda: self.stale(job),
                    source=source,
                )
            )
            cancelled = await wait_for_completion(advance)
            landed = advance.result()
            if landed:
                runner.start(job_id)
                if source and previous and previous.uploaded:
                    await runner.remove_upload(previous.replacement)
                await runner.changed(job_id)
            if cancelled:
                raise asyncio.CancelledError
            if not landed:
                return Refused(
                    409,
                    {
                        "error": "The owner became reachable or the job changed during setup. Check its current status."
                    },
                )
        except MissingJobSource as error:
            return Refused(
                422, {"error": str(error), "code": "missing_source", "path": error.path}
            )
        except (OSError, ValueError) as error:
            return Refused(422, {"error": str(error)})
        finally:
            if not landed and source and source.uploaded:
                await runner.remove_upload(source.replacement)
        return None

    async def source_candidates(
        self, job_id: str, session_id: str, guidance: str
    ) -> List[str] | Refused:
        candidate = await self.restart_candidate(job_id, session_id)
        if isinstance(candidate, Refused):
            return candidate
        try:
            return await self.job_runner.search_sources(candidate[0], guidance)
        except (OSError, ValueError, AgentRunError) as error:
            return Refused(422, {"error": str(error)})

    async def sweep(self) -> None:
        """Deliver saved results and re-run workers that died with the process."""
        now = time.monotonic()
        if now - self.last_sweep < SWEEP_INTERVAL_SECONDS:
            return
        self.last_sweep = now
        await self.job_runner.clean_sources()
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
