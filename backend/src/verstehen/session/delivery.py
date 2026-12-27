import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from pathlib import Path

from verstehen.jobs.markers import delivery_marker
from verstehen.providers.resolve import NO_IMAGES_ERROR
from verstehen.session.events import Notifications
from verstehen.session.projection import failed_response_at_end
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry, TurnRun
from verstehen.store.entries import (
    EntriesStore,
    Entry,
    Reference,
    UserEntry,
    UserImage,
)
from verstehen.store.jobs import JobsStore
from verstehen.store.rewinds import RewindsStore, unused_id
from verstehen.store.sessions import SessionsStore
from verstehen.teaching.files.read import image_blobs_exist
from verstehen.teaching.phases import handoff_owed
from verstehen.teaching.practice.state import pending_problem_dismissal_of
from verstehen.teaching.questions.pending import (
    ends_in_dismissal,
    ends_in_question_recovery,
    has_unresolved_question,
)

logger = logging.getLogger(__name__)
DEFAULT_SYNCED_WAKE_DELAY = 0.3


def delivery_waits_for_learner(entries: list[Entry]) -> bool:
    return (
        has_unresolved_question(entries)
        or ends_in_dismissal(entries)
        or ends_in_question_recovery(entries)
    )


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
        self.rewinds_store = RewindsStore(jobs_store.database)
        self.runtimes = runtimes
        self.notifications = notifications
        self.start_wake = start_wake
        self.start_handoff = start_handoff
        self.data_dir = data_dir
        self.watcher: asyncio.Task[None] | None = None
        self._held_handoffs: set[str] = set()
        self.focus: dict[str, tuple[int, str | None]] = {}
        self.pull_before_wake: Callable[[], Awaitable[object]] | None = None
        self.synced_wake_wait: Callable[[], Awaitable[None]] = (
            self._default_synced_wake_wait
        )
        self._synced_wakes: dict[str, asyncio.Task[None]] = {}

    async def _default_synced_wake_wait(self) -> None:
        await asyncio.sleep(DEFAULT_SYNCED_WAKE_DELAY)

    def hold_handoff(self, session_id: str) -> None:
        self._held_handoffs.add(session_id)

    def clear_held_handoff(self, session_id: str) -> None:
        self._held_handoffs.discard(session_id)

    def focused(self, session_id: str) -> bool:
        return any(focused == session_id for _, focused in self.focus.values())

    async def set_focus(
        self, client: str, sequence: int, session_id: str | None
    ) -> None:
        current = self.focus.get(client)
        if current is None or sequence <= current[0]:
            return
        self.focus[client] = (sequence, session_id)
        if session_id is not None:
            await self.pump(session_id)

    async def restore(self, session_id: str) -> None:
        runtime = self.runtimes.get(session_id)
        if runtime.deleted:
            return
        removed = await self.rewinds_store.removed(session_id)
        jobs = await self.jobs_store.pending_deliveries(session_id)
        markers = []
        for job in jobs:
            if marker := delivery_marker(job):
                marker.entry_id = unused_id(marker.entry_id, removed)
                markers.append(marker)
        runtime.delivery.reconcile_jobs(markers)

    async def pump(self, session_id: str) -> None:
        """Queue pending deliveries; start a wake turn when the session is idle and allows it."""
        runtime = self.runtimes.get(session_id)
        if self.runtimes.closing or runtime.deleted:
            return
        await self.restore(session_id)
        if self.focused(session_id) and runtime.delivery.pending_markers():
            await self._resume(session_id, handoff_only=False)

    async def restore_handoff(self, session_id: str) -> None:
        await self._resume(session_id, handoff_only=True)

    async def _resume(self, session_id: str, *, handoff_only: bool) -> None:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            if runtime.deleted:
                self.clear_held_handoff(session_id)
                return
            if self.runtimes.closing or not runtime.can_claim_turn():
                return
            if (await self.rewinds_store.state(session_id)).awaiting_learner:
                return
            entries = await self.entries_store.list(session_id)
            if not handoff_only:
                if (
                    not self.focused(session_id)
                    or pending_problem_dismissal_of(entries) is not None
                ):
                    return
                if runtime.failure is not None or failed_response_at_end(entries):
                    return
            owed = handoff_owed(entries)
            waiting = delivery_waits_for_learner(entries)
            if handoff_only or (owed and not waiting):
                if runtime.failure is not None:
                    return
                session = await self.sessions_store.get(session_id) if owed else None
                if session is None or session.kind != "teach" or waiting:
                    self.clear_held_handoff(session_id)
                    return
                runtime.begin_handoff()
            elif waiting:
                return
        if owed:
            await self.start_handoff(session_id, None)
            return
        result = await self.start_wake(session_id)
        if isinstance(result, Refused) and result.status not in (403, 409):
            logger.warning("Wake for session %s refused: %s", session_id, result.reason)

    async def pump_all(self) -> None:
        for session_id in {sid for _, sid in self.focus.values() if sid is not None}:
            await self.pump(session_id)
        for session_id in list(self._held_handoffs):
            await self.restore_handoff(session_id)

    async def steer(
        self,
        session_id: str,
        steer_id: str,
        text: str,
        references: list[Reference] | None = None,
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
                if run is None or run.finishing or runtime.rewinding:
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

    def start_watching(
        self, reconcile_workers: Callable[[bool], Awaitable[None]]
    ) -> None:
        self.watcher = asyncio.create_task(self.watch(reconcile_workers))

    async def _synced_job_wake(self, session_id: str) -> None:
        """Wait briefly and pull once more before waking on a synced job change."""
        try:
            await self.synced_wake_wait()
            runtime = self.runtimes.get(session_id)
            if self.runtimes.closing or runtime.deleted or not self.focused(session_id):
                return
            if self.pull_before_wake is not None:
                try:
                    await self.pull_before_wake()
                except Exception:
                    logger.warning(
                        "Pre-wake pull failed for %s; checking local state",
                        session_id,
                        exc_info=True,
                    )
            await self.pump(session_id)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Synced delivery wake failed for %s", session_id)
        finally:
            if self._synced_wakes.get(session_id) is asyncio.current_task():
                self._synced_wakes.pop(session_id, None)

    async def watch(self, reconcile_workers: Callable[[bool], Awaitable[None]]) -> None:
        async for event in self.notifications.subscribe():
            if event is None:
                continue
            ended_compaction = (
                event.type == "compaction-changed" and event.running is False
            )
            if ended_compaction or event.type in ("chats-changed", "jobs-changed"):
                try:
                    if event.type != "compaction-changed":
                        await reconcile_workers(
                            event.type == "jobs-changed" and event.from_sync
                        )
                    if not event.from_sync:
                        await self.pump(event.session_id)
                    elif (
                        event.type == "jobs-changed"
                        and self.pull_before_wake is not None
                    ):
                        await self.restore(event.session_id)
                        runtime = self.runtimes.get(event.session_id)
                        if (
                            self.focused(event.session_id)
                            and runtime.delivery.pending_markers()
                            and event.session_id not in self._synced_wakes
                        ):
                            self._synced_wakes[event.session_id] = asyncio.create_task(
                                self._synced_job_wake(event.session_id)
                            )
                    elif event.type == "jobs-changed":
                        await self.pump(event.session_id)
                    else:
                        await self.restore(event.session_id)
                except Exception:
                    logger.exception("Delivery pump failed for %s", event.session_id)

    async def close(self) -> None:
        tasks = [
            *(task for task in (self.watcher,) if task is not None),
            *self._synced_wakes.values(),
        ]
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
