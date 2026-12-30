import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import List
from uuid import uuid4

from verstehen.session.context_updates import SessionDelivery
from verstehen.session.events import TurnEvent
from verstehen.store.entries import AssistantEntry, UserEntry
from verstehen.store.session_files import AttachedPath
from verstehen.teaching.questions.inputs import DismissInput

UPDATE_COOLDOWN_SECONDS = 0.025


class TurnRun:
    """Own one turn's task, cancellation state, and replayable event stream.
    Subscribers replay buffered events, then receive live updates until the run closes.
    """

    def __init__(self):
        self.id = uuid4().hex
        self.task: asyncio.Task[None] | None = None
        self.aborted = False
        self.started = False
        self.finishing = False
        self.log: List[TurnEvent] = []
        self.update_slot: int | None = None
        self.pending: TurnEvent | None = None
        self.timer: asyncio.TimerHandle | None = None
        self.subscribers: set[asyncio.Queue[TurnEvent | None]] = set()
        self.settled = False
        self.parked_dismissal: DismissInput | None = None
        self.accepts_images = True

    def abort(self) -> None:
        if self.aborted or self.finishing:
            return
        self.aborted = True
        if self.task and self.started:
            self.task.cancel()

    def publish(self, event: TurnEvent) -> None:
        if event.type == "message_update":
            if self.update_slot is None:
                self.update_slot = len(self.log)
                self.log.append(event)
            else:
                self.log[self.update_slot] = event
            self.pending = event
            if self.timer is None:
                self.flush()
                self.timer = asyncio.get_running_loop().call_later(
                    UPDATE_COOLDOWN_SECONDS, self.flush
                )
        else:
            self.flush()
            if event.type == "message_end":
                self.update_slot = None
            self.log.append(event)
            for queue in self.subscribers:
                queue.put_nowait(event)

    def publish_update(
        self, reply: AssistantEntry, completed: list[str] | None = None
    ) -> None:
        self.publish(
            TurnEvent(
                type="message_update",
                message=reply.model_copy(deep=True),
                completed_tool_call_ids=completed,
            )
        )

    def flush(self) -> None:
        if self.timer:
            self.timer.cancel()
            self.timer = None
        if self.pending:
            for queue in self.subscribers:
                queue.put_nowait(self.pending)
            self.pending = None

    def close(self) -> None:
        self.flush()
        self.settled = True
        for queue in self.subscribers:
            queue.put_nowait(None)

    async def closed(self) -> None:
        """Wait until the run has saved its reply and finished its follow-up."""
        async for _ in self.subscribe():
            pass

    async def subscribe(self) -> AsyncGenerator[TurnEvent]:
        queue: asyncio.Queue[TurnEvent | None] = asyncio.Queue()
        self.subscribers.add(queue)
        replay = list(self.log)
        settled = self.settled
        try:
            for event in replay:
                yield event
            if settled:
                return
            while (event := await queue.get()) is not None:
                yield event
        finally:
            self.subscribers.remove(queue)


@dataclass
class AttachedFilesState:
    """Live prefix snapshot for session file attachments so mid-session changes append only."""

    prefix_key: tuple[str, str | None]
    initial_roots: list[AttachedPath]
    announced_roots: list[AttachedPath]
    updates: list[tuple[str, bool, str]] = field(default_factory=list)


class SessionRuntime:
    """Hold one session's turn claim, compaction task, proposal apply, rewind, failure, and deletion state.
    Callers hold the lock for claims, question writes, snapshots, and deletion.
    """

    def __init__(self):
        self.lock = asyncio.Lock()
        self.run: TurnRun | None = None
        self.compaction: asyncio.Task[None] | None = None
        self.applying_proposal = False
        self.rewinding = False
        self.failure: str | None = None
        self.deleted = False
        self.handoff_ready = asyncio.Event()
        self.handoff_ready.set()
        self.delivery = SessionDelivery()
        self.attached_files: AttachedFilesState | None = None

    @property
    def turn_in_flight(self) -> bool:
        return self.run is not None or self.handoff_starting

    @property
    def reserved(self) -> bool:
        """Whether a proposal or a rewind owns the history, so no turn may start or write."""
        return self.applying_proposal or self.rewinding

    @property
    def handoff_starting(self) -> bool:
        return not self.handoff_ready.is_set()

    def begin_handoff(self) -> None:
        self.handoff_ready.clear()

    def end_handoff(self) -> None:
        self.handoff_ready.set()

    def can_claim_turn(self, *, for_handoff: bool = False) -> bool:
        return (
            self.run is None
            and self.compaction is None
            and not self.reserved
            and not self.deleted
            and (for_handoff or not self.handoff_starting)
        )

    def claim_turn(self, *, for_handoff: bool = False) -> TurnRun:
        """Claim after a successful can_claim_turn check under the same lock."""
        self.failure = None
        self.run = TurnRun()
        if for_handoff:
            self.end_handoff()
        return self.run

    def release_turn(self, run: TurnRun) -> None:
        if self.run is run:
            self.run = None

    def mark_deleted(self) -> None:
        self.deleted = True
        self.failure = None
        self.attached_files = None

    def remember_failure(self, error_text: str) -> None:
        self.failure = error_text


class RuntimeRegistry:
    """Retain per-session runtimes for the sidecar's lifetime.
    Shutdown cancels compactions, aborts turns, and awaits their tasks.
    """

    def __init__(self):
        self.closing = False
        self.runtimes: dict[str, SessionRuntime] = {}

    def get(self, session_id: str) -> SessionRuntime:
        runtime = self.runtimes.get(session_id)
        if runtime is None:
            runtime = self.runtimes[session_id] = SessionRuntime()
        return runtime

    @property
    def busy(self) -> bool:
        """Whether any session has a turn, compaction, proposal or rewind under way."""
        return any(
            runtime.turn_in_flight or runtime.compaction or runtime.reserved
            for runtime in self.runtimes.values()
        )

    def live_image_hashes(self) -> set[str]:
        """Image hashes of queued or in-flight steers, which no saved entry references yet."""
        return {
            image.sha256
            for runtime in self.runtimes.values()
            for update in runtime.delivery.updates
            if isinstance(update.entry, UserEntry)
            for image in update.entry.images
        }

    async def close(self) -> None:
        self.closing = True
        tasks = []
        for runtime in self.runtimes.values():
            if runtime.compaction is not None:
                runtime.compaction.cancel()
                tasks.append(runtime.compaction)
            if runtime.run and runtime.run.task:
                runtime.run.abort()
                tasks.append(runtime.run.task)
        await asyncio.gather(*tasks, return_exceptions=True)
