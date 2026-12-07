import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from pathlib import Path

from verstehen.jobs.markers import delivery_marker
from verstehen.providers.resolve import NO_IMAGES_ERROR
from verstehen.session.events import Notifications
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry, TurnRun
from verstehen.store.entries import EntriesStore, FileReference, UserEntry, UserImage
from verstehen.store.jobs import JobsStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.sync import SyncStore
from verstehen.teaching.files.read import image_blobs_exist
from verstehen.teaching.phases import handoff_owed
from verstehen.teaching.practice import pending_problem_dismissal_of
from verstehen.teaching.questions.pending import (
    ends_in_dismissal,
    ends_in_question_recovery,
    has_unresolved_question,
)

logger = logging.getLogger(__name__)


class DeliveryService:
    """Restore saved job deliveries into session queues and wake idle sessions with them.
    A wake waits for events instead of retrying: turn end, compaction end, answers, consent.
    """

    def __init__(
        self,
        sessions_store: SessionsStore,
        entries_store: EntriesStore,
        jobs_store: JobsStore,
        runtimes: RuntimeRegistry,
        notifications: Notifications,
        start_wake: Callable[[str], Awaitable[object]],
        start_handoff: Callable[[str, TurnRun | None], Awaitable[None]],
        data_dir: Path,
        images_lock: asyncio.Lock | None = None,
    ):
        self.images_lock = images_lock or asyncio.Lock()
        self.sessions_store = sessions_store
        self.entries_store = entries_store
        self.jobs_store = jobs_store
        self.runtimes = runtimes
        self.notifications = notifications
        self.start_wake = start_wake
        self.start_handoff = start_handoff
        self.data_dir = data_dir
        self.watcher: asyncio.Task[None] | None = None
        self._held_handoffs: set[str] = set()

    def hold_handoff(self, session_id: str) -> None:
        self._held_handoffs.add(session_id)

    def clear_held_handoff(self, session_id: str) -> None:
        self._held_handoffs.discard(session_id)

    async def _local_device_id(self) -> str:
        return await SyncStore(self.jobs_store.database).device_id()

    async def restore(self, session_id: str) -> None:
        runtime = self.runtimes.get(session_id)
        if runtime.deleted:
            return
        owner = await self._local_device_id()
        for job in await self.jobs_store.pending_deliveries(
            session_id, owner_device_id=owner
        ):
            if marker := delivery_marker(job):
                runtime.delivery.add("job_result", marker)

    async def pump(self, session_id: str) -> None:
        """Queue pending deliveries; start a wake turn when the session is idle and allows it."""
        runtime = self.runtimes.get(session_id)
        if self.runtimes.closing or runtime.deleted:
            return
        await self.restore(session_id)
        if not runtime.delivery.pending_markers():
            return
        async with runtime.lock:
            if (
                runtime.turn_in_flight
                or runtime.compaction is not None
                or runtime.applying_proposal
            ):
                return
            entries = await self.entries_store.list(session_id)
        if (
            has_unresolved_question(entries)
            or ends_in_dismissal(entries)
            or pending_problem_dismissal_of(entries) is not None
            or ends_in_question_recovery(entries)
        ):
            return
        if handoff_owed(entries):
            await self.restore_handoff(session_id)
            return
        result = await self.start_wake(session_id)
        if isinstance(result, Refused) and result.status not in (403, 409):
            logger.warning("Wake for session %s refused: %s", session_id, result.reason)

    async def restore_handoff(self, session_id: str) -> None:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            if runtime.deleted:
                self._held_handoffs.discard(session_id)
                return
            if (
                self.runtimes.closing
                or runtime.turn_in_flight
                or runtime.compaction is not None
                or runtime.applying_proposal
                or runtime.failure is not None
            ):
                return
            session = await self.sessions_store.get(session_id)
            if session is None or session.kind != "teach":
                self._held_handoffs.discard(session_id)
                return
            entries = await self.entries_store.list(session_id)
            if (
                not handoff_owed(entries)
                or has_unresolved_question(entries)
                or ends_in_dismissal(entries)
                or ends_in_question_recovery(entries)
            ):
                self._held_handoffs.discard(session_id)
                return
            runtime.begin_handoff()
        await self.start_handoff(session_id, None)

    async def pump_all(self) -> None:
        owner = await self._local_device_id()
        for job in await self.jobs_store.unfinished(owner_device_id=owner):
            if job.delivery is not None:
                await self.pump(job.session_id)
        for session_id in list(self._held_handoffs):
            await self.restore_handoff(session_id)

    async def steer(
        self,
        session_id: str,
        steer_id: str,
        text: str,
        references: list[FileReference] | None = None,
        images: list[UserImage] | None = None,
    ) -> None | Refused:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            if runtime.deleted or await self.sessions_store.get(session_id) is None:
                return Refused(404, {"error": "unknown session"})
            images = images or []
            if not steer_id or not (text.strip() or images):
                return Refused(
                    400,
                    {
                        "error": "steer input requires an id and non-empty text or images"
                    },
                )
            async with self.images_lock if images else nullcontext():
                run = runtime.run
                if run is None or run.finishing:
                    return Refused(409, {"error": "no live turn to steer"})
                if images and not run.accepts_images:
                    return Refused(400, {"error": NO_IMAGES_ERROR})
                if images and not image_blobs_exist(images, self.data_dir):
                    return Refused(400, {"error": "An attached image was not found"})
                runtime.delivery.add(
                    "composer_steer",
                    UserEntry(
                        entry_id=steer_id,
                        text=text,
                        references=references or [],
                        images=images,
                    ),
                )
        return None

    def start_watching(self) -> None:
        self.watcher = asyncio.create_task(self.watch())

    async def watch(self) -> None:
        async for event in self.notifications.subscribe():
            if event is None or event.from_sync:
                continue
            ended_compaction = (
                event.type == "compaction-changed" and event.running is False
            )
            if ended_compaction or event.type == "chats-changed":
                try:
                    await self.pump(event.session_id)
                except Exception:
                    logger.exception("Delivery pump failed for %s", event.session_id)

    async def close(self) -> None:
        if self.watcher is not None:
            self.watcher.cancel()
            await asyncio.gather(self.watcher, return_exceptions=True)
