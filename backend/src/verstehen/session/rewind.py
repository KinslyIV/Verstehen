import asyncio
import hashlib
import json
import os
from collections.abc import Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from weakref import WeakValueDictionary

from pydantic import BaseModel, Field

from verstehen.graph.extraction_service import ExtractionService
from verstehen.jobs.runner import JobRunner
from verstehen.session.antigravity import AntigravityService
from verstehen.session.events import Notification, Notifications
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry, SessionRuntime, TurnRun
from verstehen.sidechat.service import SideChatService
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    Entry,
    MarkerEntry,
    ToolResultEntry,
    UserEntry,
    UserImage,
    learner_images,
)
from verstehen.store.rewinds import RemovedContent, RewindsStore, discarded_tail
from verstehen.store.sessions import SessionsStore
from verstehen.teaching.practice.state import pending_problem_dismissal_of
from verstehen.teaching.questions.inputs import QUESTION_KINDS

LEARNER_MARKERS = ("practice-thinking", "practice-next", "problem-dismissed")


class RewindTarget(BaseModel):
    """The learner action to undo: a lesson entry (or queued steer), or a side question."""

    entry_id: str = Field(min_length=1)
    thread_id: str | None = None


class RewindPreview(BaseModel):
    """What reverting deletes; `version` names exactly that, so a changed history needs a new look."""

    version: str
    messages: int = 0
    questions: int = 0
    side_threads: int = 0
    side_messages: int = 0
    jobs: int = 0
    queued: int = 0
    stops_reply: bool = False


@dataclass
class StaleRewind:
    preview: RewindPreview


@dataclass
class Affected:
    """One rewind's content, as the session stands now. `run` is the lesson turn it stops."""

    preview: RewindPreview
    removed: RemovedContent = field(default_factory=RemovedContent)
    images: list[UserImage] = field(default_factory=list)
    run: TurnRun | None = None
    queued: bool = False


def threads_of(removed: RemovedContent) -> set[str]:
    """The side threads a rewind deletes or shortens."""
    return {
        *removed.side_threads,
        *(item.partition(":")[0] for item in removed.side_exchanges),
    }


def is_question_answer(entry: Entry) -> bool:
    """A submitted or dismissed question, not the learner's request for a replacement."""
    return (
        isinstance(entry, ToolResultEntry)
        and entry.tool_name in QUESTION_KINDS
        and not entry.is_error
        and isinstance(entry.details, dict)
        and "kind" in entry.details
    )


def is_learner_action(entry: Entry) -> bool:
    return (
        isinstance(entry, UserEntry)
        or (isinstance(entry, MarkerEntry) and entry.marker_type in LEARNER_MARKERS)
        or is_question_answer(entry)
    )


def rewind_start(entries: Sequence[Entry], target_id: str) -> str | None:
    """The first entry the action saved: its own, or the conclude pair saved just before it."""
    index = next(
        (i for i, entry in enumerate(entries) if entry.entry_id == target_id), None
    )
    if index is None or not is_learner_action(entries[index]):
        return None
    if index >= 2 and pending_problem_dismissal_of(entries[: index - 2]) is not None:
        pose = entries[index - 2]
        if isinstance(pose, AssistantEntry) and pose.provider == "synthetic":
            return pose.entry_id
    return target_id


def live_entries(run: TurnRun) -> list[Entry]:
    """What a running turn has streamed so far, which the saved history does not hold yet."""
    entries: dict[str, Entry] = {}
    for event in run.log:
        for entry in (event.message, *(event.entries or ()), *(event.results or ())):
            if entry is not None:
                entries[entry.entry_id] = entry
    return list(entries.values())


def version_of(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def touch_images(data_dir: Path, images: Iterable[UserImage]) -> None:
    """Restart the age limit of images that only the restored draft mentions now."""
    for image in images:
        with suppress(FileNotFoundError):
            os.utime(data_dir / "images" / f"{image.sha256}.{image.extension}")


@dataclass(eq=False, repr=False)
class RewindService:
    """Preview a learner action's consequences, then return the session to just before it.
    It stops only work that depends on the deleted history, and never calls a model."""

    sessions_store: SessionsStore
    entries_store: EntriesStore
    runtimes: RuntimeRegistry
    notifications: Notifications
    side_chat_service: SideChatService
    job_runner: JobRunner
    extraction_service: ExtractionService
    data_dir: Path
    images_lock: asyncio.Lock
    antigravity_service: AntigravityService | None = None
    rewinds_store: RewindsStore = field(init=False)
    _locks: WeakValueDictionary[str, asyncio.Lock] = field(
        init=False, default_factory=WeakValueDictionary
    )

    def __post_init__(self) -> None:
        self.rewinds_store = RewindsStore(self.entries_store.database)

    async def preview(
        self, session_id: str, target: RewindTarget
    ) -> RewindPreview | Refused:
        async with self.runtimes.get(session_id).lock:
            affected = await self.affected(session_id, target)
            return affected if isinstance(affected, Refused) else affected.preview

    async def rewind(
        self, session_id: str, request_id: str, target: RewindTarget, version: str
    ) -> None | StaleRewind | Refused:
        """Apply a confirmed rewind once; repeating its `request_id` succeeds without deleting more."""
        runtime = self.runtimes.get(session_id)
        lock = self._locks.setdefault(session_id, asyncio.Lock())
        async with lock:
            if await self.rewinds_store.applied(request_id, session_id):
                return None
            while True:
                await self.settled(runtime)
                async with runtime.lock:
                    if runtime.compaction is not None or runtime.handoff_starting:
                        continue
                    affected = await self.affected(session_id, target)
                    if isinstance(affected, Refused):
                        return affected
                    if affected.preview.version != version:
                        return StaleRewind(affected.preview)
                    if runtime.applying_proposal:
                        return Refused(
                            409,
                            {
                                "error": "Changes are being applied — try again in a moment"
                            },
                        )
                    if affected.queued:
                        runtime.delivery.discard([target.entry_id])
                        await self.save(session_id, request_id, affected)
                        return None
                    runtime.rewinding = target.thread_id is None
                    break
            try:
                result = await self.apply(session_id, request_id, target, affected)
            finally:
                runtime.rewinding = False
                self.announce(session_id)
            return result

    async def settled(self, runtime: SessionRuntime) -> None:
        """Wait for a compaction or a starting handoff; neither is safe to interrupt."""
        if runtime.compaction is not None:
            await asyncio.wait([runtime.compaction])
        await runtime.handoff_ready.wait()

    async def apply(
        self, session_id: str, request_id: str, target: RewindTarget, affected: Affected
    ) -> None | Refused:
        """Wind down what depends on the history, then delete it in one transaction."""
        runtime, threads = (
            self.runtimes.get(session_id),
            threads_of(affected.removed),
        )
        if target.thread_id is not None:
            async with self.side_chat_service.reverting(session_id, threads):
                await self.stop_side_answers(session_id, threads)
                async with runtime.lock:
                    await self.finish(session_id, request_id, target, affected)
            return None
        async with (
            self.extraction_service.deleting_source(session_id) as wound_down,
            self.side_chat_service.reverting(session_id, threads),
        ):
            if not wound_down:
                return Refused(
                    503,
                    {
                        "error": "The session's extraction is still winding down — try again in a moment"
                    },
                )
            if affected.run is not None:
                affected.run.abort()
                await affected.run.closed()
            await self.stop_side_answers(session_id, threads)
            async with runtime.lock:
                await self.finish(session_id, request_id, target, affected)
        if self.antigravity_service is not None:
            await self.antigravity_service.close_session(session_id)
        return None

    async def stop_side_answers(self, session_id: str, threads: set[str]) -> None:
        self.side_chat_service.discard(session_id, threads)
        for thread_id in threads:
            await self.side_chat_service.settled(session_id, thread_id)

    async def finish(
        self, session_id: str, request_id: str, target: RewindTarget, before: Affected
    ) -> None:
        """Delete the confirmed content with everything the stopped work saved while it ended."""
        now = await self.affected(session_id, target)
        if not isinstance(now, Refused):
            before.removed = before.removed.merged(now.removed)
        self.forget(session_id, before.removed)
        await self.save(session_id, request_id, before)

    async def save(self, session_id: str, request_id: str, affected: Affected) -> None:
        async with self.images_lock:
            await asyncio.to_thread(touch_images, self.data_dir, affected.images)
            await self.rewinds_store.apply(request_id, session_id, affected.removed)

    def forget(self, session_id: str, removed: RemovedContent) -> None:
        """Drop live state built on deleted content; also used when the rewind came from sync."""
        runtime = self.runtimes.get(session_id)
        gone = set(removed.entries)
        self.job_runner.discard(removed.jobs)
        self.side_chat_service.discard(session_id, threads_of(removed))
        if not gone:
            return
        runtime.failure = None
        runtime.delivery.clear()
        files = runtime.attached_files
        if files is not None and any(anchor in gone for anchor, _, _ in files.updates):
            runtime.attached_files = None

    def announce(self, session_id: str) -> None:
        for kind in ("chats-changed", "side-chats-changed", "jobs-changed"):
            self.notifications.publish(Notification(type=kind, session_id=session_id))

    async def affected(
        self, session_id: str, target: RewindTarget
    ) -> Affected | Refused:
        """Read what the rewind deletes. Hold the session lock."""
        session = await self.sessions_store.get(session_id)
        if session is None or session.kind == "code":
            return Refused(404, {"error": "Not found"})
        found = await (
            self.affected_lesson(session_id, target.entry_id)
            if target.thread_id is None
            else self.affected_side(session_id, target.thread_id, target.entry_id)
        )
        return found or Refused(
            404, {"error": "This is no longer in the session. Nothing was deleted."}
        )

    async def affected_side(
        self, session_id: str, thread_id: str, exchange_id: str
    ) -> Affected | None:
        thread = await self.side_chat_service.side_chats_store.get(
            session_id, thread_id
        )
        messages = thread.messages if thread is not None else []
        start = next(
            (
                i
                for i, message in enumerate(messages)
                if message.id == exchange_id and message.role == "user"
            ),
            None,
        )
        if start is None:
            return None
        ids = [message.id for message in messages[start:]]
        answer = self.side_chat_service.runs.get((session_id, thread_id))
        if answer is not None and answer.answer_id not in ids:
            ids.append(answer.answer_id)
        return Affected(
            RewindPreview(
                version=version_of("side", ids),
                side_messages=len(ids),
                stops_reply=answer is not None,
            ),
            RemovedContent(side_exchanges=[f"{thread_id}:{item}" for item in ids]),
            messages[start].images,
        )

    async def affected_lesson(self, session_id: str, entry_id: str) -> Affected | None:
        runtime = self.runtimes.get(session_id)
        steers = [
            update
            for update in runtime.delivery.updates
            if update.kind == "composer_steer"
        ]
        steer = next((u for u in steers if u.entry.entry_id == entry_id), None)
        if steer is not None and steer.holder is None:
            return Affected(
                RewindPreview(version=version_of("queued", entry_id), queued=1),
                images=learner_images(steer.entry),
                queued=True,
            )
        saved = await self.entries_store.list(session_id)
        known = {entry.entry_id for entry in saved}
        run = runtime.run
        live = live_entries(run) if run is not None else []
        entries = [*saved, *(entry for entry in live if entry.entry_id not in known)]
        first = rewind_start(entries, entry_id)
        if first is None:
            return None
        tail = discarded_tail(entries, first)
        removed = await self.rewinds_store.removal_of(session_id, entries, tail)
        answers = [
            answer.answer_id
            for thread_id in removed.side_threads
            if (answer := self.side_chat_service.runs.get((session_id, thread_id)))
        ]
        queued = [u.entry.entry_id for u in steers if u.entry.entry_id not in known]
        return Affected(
            RewindPreview(
                version=version_of(
                    "lesson",
                    [item for item in removed.entries if item in known],
                    run.id if run is not None else None,
                    removed.side_exchanges,
                    removed.side_threads,
                    answers,
                    removed.jobs,
                    queued,
                ),
                messages=sum(is_message(entry) for entry in tail),
                questions=sum(is_question_answer(entry) for entry in tail),
                side_threads=len(removed.side_threads),
                side_messages=len(removed.side_exchanges) + len(answers),
                jobs=len(removed.jobs),
                queued=len([item for item in queued if item not in removed.entries]),
                stops_reply=run is not None,
            ),
            removed,
            [
                image
                for entry in tail
                if is_learner_action(entry)
                for image in learner_images(entry)
            ],
            run,
        )


def is_message(entry: Entry) -> bool:
    """A learner message or a tutor reply; a synthetic conclude call is neither."""
    if isinstance(entry, AssistantEntry):
        return entry.provider != "synthetic"
    return isinstance(entry, UserEntry) or (
        isinstance(entry, MarkerEntry) and entry.marker_type in LEARNER_MARKERS
    )
