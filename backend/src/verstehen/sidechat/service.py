import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable, Iterable
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, List, Literal
from uuid import uuid4

from pydantic import BaseModel, Field
from pydantic_ai import Tool

from verstehen.providers.events import log_provider_event
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import (
    NO_IMAGES_ERROR,
    ResolutionError,
    ResolvedModel,
    ResolverService,
)
from verstehen.providers.usage import usage_record
from verstehen.sidechat.helper import (
    SideAnswerResult,
    compose_side_chat_instructions,
    stream_side_answer,
)
from verstehen.sidechat.inputs import SideAskInput, clip
from verstehen.sidechat.lesson import (
    side_chat_lesson_blocks,
    side_chat_lesson_delta,
    side_chat_lesson_document,
)
from verstehen.sidechat.live import (
    LIVE_BEING_REVERTED,
    LIVE_NO_LESSON,
    LIVE_NO_SEGMENT,
    LIVE_REWOUND,
    LiveLesson,
    live_context_bytes,
    live_lesson_context,
    recent_side_context,
)
from verstehen.sidechat.segments import segment_anchor, side_segment_id
from verstehen.sidechat.turns import (
    SideModelTurn,
    side_chat_lesson_instructions,
    side_chat_model_turns,
    side_chat_turn_extra,
)
from verstehen.store.entries import EntriesStore, Entry, Transcript
from verstehen.store.jobs import JobsStore, side_job_question
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import SettingsStore
from verstehen.store.side_chats import (
    SideChatsStore,
    SideExchange,
    SideThread,
)
from verstehen.teaching.compaction import (
    IMAGE_TOKEN_ESTIMATE,
    active_compaction,
    context_budget,
    text_chars,
)
from verstehen.teaching.files.read import image_blobs_exist

logger = logging.getLogger(__name__)
SIZE_ERROR = "This side conversation and lesson exceed the selected model's context window. Select a model with a larger context window."


@dataclass
class SideChatRefused:
    status: int
    reason: dict[str, object]
    busy: bool = False
    thread_id: str | None = None


class SideChatList(BaseModel):
    threads: list[SideThread]
    answering: dict[str, str]


class SideStreamEvent(BaseModel):
    type: Literal["thread", "text", "done", "error"]
    thread: SideThread | None = None
    text: str | None = None
    error: str | None = None


class SideRun:
    """Own one helper task and broadcast replaceable text to reattaching views."""

    def __init__(self, model: str, input: SideAskInput, question_id: str):
        self.usage_id = uuid4().hex
        self.answer_id = (
            input.request_id if input.retry and input.request_id else uuid4().hex
        )
        self.model = model
        self.request_id = input.request_id
        self.question_id = question_id
        self.text = ""
        self.updated_at = datetime.now(UTC)
        self.task: asyncio.Task[None] | None = None
        self.started = False
        self.finishing = False
        self.aborted = False
        self.discarded = False
        self.subscribers: set[asyncio.Queue[SideStreamEvent]] = set()

    def abort(self) -> None:
        if self.aborted or self.finishing:
            return
        self.aborted = True
        if self.task is not None and self.started:
            self.task.cancel()

    def publish(self, event: SideStreamEvent) -> None:
        for queue in self.subscribers:
            queue.put_nowait(event)

    def update(self, text: str) -> None:
        self.text = text
        self.updated_at = datetime.now(UTC)
        self.publish(SideStreamEvent(type="text", text=text))


@dataclass
class SideLessonSnapshot:
    """Frozen lesson prefix for one live side thread so follow-ups append deltas only."""

    lesson_doc: str
    compaction_id: str | None
    last_entry_id: str | None
    exchange_extras: dict[str, str] = field(default_factory=dict)
    exchange_deltas: dict[str, str] = field(default_factory=dict)


def request_tokens(instructions: str, turns: list[SideModelTurn]) -> int:
    """Estimated tokens of one helper request: its text plus a flat estimate per image."""
    chars = text_chars(instructions) + sum(text_chars(turn.text) for turn in turns)
    images = sum(len(turn.images) for turn in turns)
    return (chars + 3) // 4 + IMAGE_TOKEN_ESTIMATE * images


@dataclass(frozen=True)
class SideReservation:
    """The side threads a running rewind owns: the named ones, or all not anchored to `kept` entries."""

    threads: frozenset[str] = frozenset()
    kept: frozenset[str] | None = None

    def covers(self, thread: SideThread) -> bool:
        return thread.id in self.threads or (
            self.kept is not None and thread.anchor.entry_id not in self.kept
        )


class SideChatService:
    """Own durable helper conversations and live runs, independently of teacher turns.
    The app supplies compaction waits, session locks, and change notifications.
    """

    def __init__(
        self,
        sessions_store: SessionsStore,
        entries_store: EntriesStore,
        side_chats_store: SideChatsStore,
        settings_store: SettingsStore,
        resolver_service: ResolverService,
        provider_policy: ProviderPolicy,
        data_dir: Path,
        before_ask: Callable[[str], Awaitable[None]],
        announce: Callable[[str], None],
        session_lock: Callable[[str], asyncio.Lock],
        provider_events: bool = False,
        prompt_edit_lock: asyncio.Lock | None = None,
        images_lock: asyncio.Lock | None = None,
        job_tools: Callable[[str, str, bool], tuple[Tool[None], ...]] | None = None,
        jobs_store: JobsStore | None = None,
    ):
        self.images_lock = images_lock or asyncio.Lock()
        self.sessions_store = sessions_store
        self.entries_store = entries_store
        self.side_chats_store = side_chats_store
        self.settings_store = settings_store
        self.resolver_service = resolver_service
        self.provider_policy = provider_policy
        self.data_dir = data_dir
        self.before_ask = before_ask
        self.announce = announce
        self.session_lock = session_lock
        self.provider_events = provider_events
        self.prompt_edit_lock = prompt_edit_lock or asyncio.Lock()
        self.job_tools = job_tools
        self.jobs_store = jobs_store
        self.runs: dict[tuple[str, str], SideRun] = {}
        self.snapshots: dict[tuple[str, str], SideLessonSnapshot] = {}
        self.reservations: dict[str, SideReservation] = {}
        self.live_revisions: dict[str, int] = {}
        self.closing = False

    def prepare_snapshot(
        self,
        key: tuple[str, str],
        entries: list[Entry],
        exchange_id: str,
        working: str | None,
    ) -> SideLessonSnapshot:
        """Reuse the thread's frozen lesson prefix when intact, else snapshot anew."""
        compaction = active_compaction(entries)
        compaction_id = compaction.entry_id if compaction is not None else None
        latest_id = entries[-1].entry_id if entries else None
        existing = self.snapshots.get(key)
        after_index: int | None = None
        if existing is not None and existing.compaction_id == compaction_id:
            if existing.last_entry_id is None:
                after_index = -1
            else:
                after_index = next(
                    (
                        i
                        for i, entry in enumerate(entries)
                        if entry.entry_id == existing.last_entry_id
                    ),
                    None,
                )
        if existing is None or after_index is None:
            extras: dict[str, str] = {}
            if extra := side_chat_turn_extra("", working):
                extras[exchange_id] = extra
            return SideLessonSnapshot(
                lesson_doc=side_chat_lesson_document(entries),
                compaction_id=compaction_id,
                last_entry_id=latest_id,
                exchange_extras=extras,
            )
        new_delta = (
            side_chat_lesson_delta(entries, after_index)
            if after_index < len(entries) - 1
            else ""
        )
        deltas = dict(existing.exchange_deltas)
        combined = "\n\n".join(
            part for part in (deltas.get(exchange_id, ""), new_delta) if part
        )
        if combined:
            deltas[exchange_id] = combined
        extras = dict(existing.exchange_extras)
        if extra := side_chat_turn_extra(combined, working):
            extras[exchange_id] = extra
        else:
            extras.pop(exchange_id, None)
        return SideLessonSnapshot(
            lesson_doc=existing.lesson_doc,
            compaction_id=compaction_id,
            last_entry_id=latest_id,
            exchange_extras=extras,
            exchange_deltas=deltas,
        )

    async def list(self, session_id: str) -> SideChatList | SideChatRefused:
        async with self.session_lock(session_id):
            if await self.sessions_store.get(session_id) is None:
                return SideChatRefused(404, {"error": "Unknown chat"})
            threads = await self.side_chats_store.list(session_id)
            return SideChatList(
                threads=threads,
                answering={
                    thread.id: run.text
                    for thread in threads
                    if (run := self.runs.get((session_id, thread.id))) is not None
                },
            )

    async def set_share_with_tutor(
        self, session_id: str, thread_id: str, share_with_tutor: bool
    ) -> SideThread | SideChatRefused:
        async with self.session_lock(session_id):
            if await self.sessions_store.get(session_id) is None:
                return SideChatRefused(404, {"error": "Unknown chat"})
            thread = await self.side_chats_store.set_share_with_tutor(
                session_id, thread_id, share_with_tutor
            )
            if thread is None:
                return SideChatRefused(404, {"error": "Unknown side conversation"})
            self.announce(session_id)
            return thread

    async def prepare_live(
        self, session_id: str, *, share_with_tutor: bool = True
    ) -> LiveLesson:
        """Read the redacted lesson for a live call, anchored at the current teaching segment."""
        await self.before_ask(session_id)
        async with self.session_lock(session_id):
            if self.closing or await self.sessions_store.get(session_id) is None:
                raise ValueError(LIVE_NO_LESSON)
            if session_id in self.reservations:
                raise ValueError(LIVE_BEING_REVERTED)
            entries = await self.entries_store.list(session_id)
            segment = side_segment_id(entries)
            if segment is None:
                raise ValueError(LIVE_NO_SEGMENT)
            if not share_with_tutor:
                existing = await self.side_chats_store.for_segment(session_id, segment)
                if existing and existing.share_with_tutor:
                    raise ValueError(
                        "This side chat is shared. Turn off Send to main before starting a private call."
                    )
            return LiveLesson(
                session_id,
                segment_anchor(entries, segment),
                live_lesson_context(entries),
                self.live_revisions.setdefault(session_id, 0),
            )

    async def live_position(
        self, previous: LiveLesson, cache: Transcript | None = None
    ) -> LiveLesson:
        """Refresh the call's lesson snapshot, keeping its step while Main writes."""
        async with self.session_lock(previous.session_id):
            if previous.revision != self.live_revisions.get(previous.session_id, 0):
                raise ValueError(LIVE_REWOUND)
            known = cache.entries if cache else None
            entries = await self.entries_store.list(previous.session_id, reuse=cache)
            if not self.closing and entries is known:
                return previous
            if self.closing or not any(
                entry.entry_id == previous.anchor.entry_id for entry in entries
            ):
                raise ValueError(LIVE_NO_LESSON)
            segment = side_segment_id(entries) or previous.anchor.entry_id
            anchor = (
                previous.anchor
                if segment == previous.anchor.entry_id
                else segment_anchor(entries, segment)
            )
            return LiveLesson(
                previous.session_id,
                anchor,
                live_lesson_context(entries),
                previous.revision,
            )

    async def live_start_context(self, lesson: LiveLesson) -> str:
        threads = await self.side_chats_store.list(lesson.session_id)
        side = recent_side_context(threads, lesson.anchor.entry_id)
        return "\n\n".join(
            filter(
                None,
                (
                    live_context_bytes(lesson.context, 14000),
                    live_context_bytes(side, 11000),
                ),
            )
        )

    def tools(
        self, session_id: str, question_id: str, accepts_images: bool
    ) -> tuple[Tool[None], ...]:
        async def read_side_history(
            search: Annotated[str, Field(max_length=250)] = "",
            before: str = "",
        ) -> str:
            """Read up to eight earlier Side Chat messages in this lesson, including private threads."""
            async with self.session_lock(session_id):
                threads = await self.side_chats_store.list(session_id)
                messages = sorted(
                    (
                        message
                        for thread in threads
                        if not self.reserved(session_id, thread)
                        for message in thread.messages
                    ),
                    key=lambda message: message.created_at,
                )
            if before:
                index = next(
                    (i for i, message in enumerate(messages) if message.id == before),
                    None,
                )
                if index is None:
                    return "That history cursor is no longer available."
                messages = messages[:index]
            matches = [
                message
                for message in messages
                if message.id != question_id
                and search.casefold() in message.text.casefold()
            ][-8:]
            return (
                "\n\n".join(
                    f"[{message.id}] {message.role}: {clip(message.text, 750)}"
                    for message in matches
                )
                or "No matching Side Chat messages."
            )

        async def read_lesson(
            search: Annotated[str, Field(max_length=250)] = "",
        ) -> str:
            """Read recent or matching visible lesson passages with open answer keys removed."""
            async with self.session_lock(session_id):
                entries = await self.entries_store.list(session_id)
            blocks = side_chat_lesson_blocks(entries, include_earlier=True)
            matches = [
                block for block in blocks if search.casefold() in block.casefold()
            ][-8:]
            return (
                "\n\n".join(clip(block, 750) for block in matches)
                or "No matching lesson passages."
            )

        jobs = (
            self.job_tools(session_id, question_id, accepts_images)
            if self.job_tools
            else ()
        )
        return (Tool(read_side_history), Tool(read_lesson), *jobs)

    async def save_live(
        self,
        lesson: LiveLesson,
        turns: List[tuple[Literal["user", "assistant"], str]],
        *,
        share_with_tutor: bool = True,
        explicit_sharing: bool = False,
    ) -> None:
        """Save completed speech, applying any explicit sharing choice made in the call."""
        session_id = lesson.session_id
        exchanges = [
            SideExchange(role=role, text=text, model="codex-live")
            for role, text in turns
            if text.strip()
        ]
        if not exchanges:
            return
        async with self.session_lock(session_id):
            if lesson.revision != self.live_revisions.get(session_id, 0):
                raise ValueError(LIVE_REWOUND)
            entries = [] if self.closing else await self.entries_store.list(session_id)
            if (
                not any(
                    entry.entry_id == lesson.anchor.entry_id
                    and entry.kind == "assistant"
                    for entry in entries
                )
                or await self.sessions_store.get(session_id) is None
            ):
                raise ValueError(LIVE_NO_LESSON)
            thread = await self.side_chats_store.for_segment(
                session_id, lesson.anchor.entry_id
            ) or SideThread(
                id=f"side_{lesson.anchor.entry_id}",
                anchor=lesson.anchor,
                share_with_tutor=share_with_tutor,
            )
            if (
                thread.share_with_tutor
                and not share_with_tutor
                and not explicit_sharing
            ):
                raise ValueError(
                    "Sharing changed during Live. The private transcript was not saved."
                )
            if self.reserved(session_id, thread):
                raise ValueError(LIVE_BEING_REVERTED)
            if explicit_sharing and thread.share_with_tutor != share_with_tutor:
                await self.side_chats_store.set_share_with_tutor(
                    session_id, thread.id, share_with_tutor
                )
            await self.side_chats_store.append_many(session_id, thread, exchanges)
            if await self.side_chats_store.get(session_id, thread.id) is None:
                raise ValueError(LIVE_NO_LESSON)
            self.announce(session_id)

    async def ask(
        self,
        session_id: str,
        input: SideAskInput,
        *,
        live_revision: int | None = None,
        live_share: Callable[[], bool] | None = None,
    ) -> SideThread | SideChatRefused:
        await self.before_ask(session_id)
        session = await self.sessions_store.get(session_id)
        if session is None:
            return SideChatRefused(404, {"error": "Unknown chat"})
        try:
            resolved = await self.resolver_service.resolve("sideQuestion", session)
        except ResolutionError as error:
            return SideChatRefused(503, error.envelope())
        if input.images and not resolved.accepts_images:
            return SideChatRefused(400, {"error": NO_IMAGES_ERROR})
        if input.images and not image_blobs_exist(input.images, self.data_dir):
            return SideChatRefused(400, {"error": "An attached image was not found"})
        instructions = await compose_side_chat_instructions(
            self.settings_store, self.data_dir, self.prompt_edit_lock
        )
        async with self.session_lock(session_id):
            if self.closing or await self.sessions_store.get(session_id) is None:
                return SideChatRefused(404, {"error": "Unknown chat"})
            if live_revision is not None and live_revision != self.live_revisions.get(
                session_id, 0
            ):
                return SideChatRefused(409, {"error": LIVE_REWOUND})
            entries = await self.entries_store.list(session_id)
            target = None
            new_thread = False
            if input.thread_id:
                target = await self.side_chats_store.get(session_id, input.thread_id)
                if target is None:
                    return SideChatRefused(404, {"error": "Unknown side conversation"})
            if target is None and input.anchor:
                segment = side_segment_id(entries, input.anchor.entry_id)
                if segment is None:
                    return SideChatRefused(
                        400,
                        {
                            "error": "The source is not a teaching segment in this session"
                        },
                    )
                target = await self.side_chats_store.for_segment(session_id, segment)
                if target is None:
                    new_thread = True
                    target = SideThread(
                        id=f"side_{segment}",
                        anchor=segment_anchor(entries, segment),
                        share_with_tutor=input.share_with_tutor,
                    )
            if target is None:
                return SideChatRefused(
                    400, {"error": "A teaching segment or threadId is required"}
                )
            key = (session_id, target.id)
            if self.reserved(session_id, target):
                return SideChatRefused(
                    409, {"error": "This side conversation is being reverted"}
                )
            active = self.runs.get(key)
            if input.request_id and (
                (active and active.request_id == input.request_id)
                or any(
                    message.id == input.request_id
                    or message.request_id == input.request_id
                    for message in target.messages
                )
            ):
                return target
            if active:
                return SideChatRefused(
                    409,
                    {"error": "This side conversation is still being answered"},
                    busy=True,
                    thread_id=target.id,
                )
            question = None
            thread = model_thread = target
            if input.retry:
                last = target.messages[-1] if target.messages else None
                if last and last.role == "assistant" and last.error is not None:
                    users = [
                        (index, message)
                        for index, message in enumerate(target.messages)
                        if message.role == "user" and message.model != "codex-live"
                    ]
                    last_user = next(
                        (
                            index
                            for index, message in users
                            if message.id == last.request_id
                        ),
                        None,
                    )
                    if last_user is None and users:
                        last_user = users[-1][0]
                    if last_user is None:
                        return SideChatRefused(409, {"error": "Nothing to retry"})
                    model_thread = target.model_copy(
                        update={"messages": target.messages[: last_user + 1]}
                    )
                elif last is None or last.role != "user" or last.model == "codex-live":
                    return SideChatRefused(409, {"error": "Nothing to retry"})
            else:
                question = SideExchange(
                    id=input.request_id or uuid4().hex,
                    role="user",
                    text=input.text,
                    quotes=input.quotes,
                    images=input.images,
                )
                thread = model_thread = target.model_copy(
                    update={"messages": [*target.messages, question]}
                )
            active_id = model_thread.messages[-1].id
            snapshot = self.prepare_snapshot(key, entries, active_id, input.working)
            helper_instructions = side_chat_lesson_instructions(
                instructions, snapshot.lesson_doc
            )
            turns = side_chat_model_turns(
                model_thread,
                accepts_images=resolved.accepts_images,
                exchange_extras=snapshot.exchange_extras,
            )
            tokens = request_tokens(helper_instructions, turns)
            if resolved.context_limit is not None and tokens > context_budget(
                resolved.context_limit
            ):
                return SideChatRefused(400, {"error": SIZE_ERROR})
            async with self.images_lock if input.images else nullcontext():
                if input.images and not image_blobs_exist(input.images, self.data_dir):
                    return SideChatRefused(
                        400, {"error": "An attached image was not found"}
                    )
                if new_thread and live_share is not None:
                    target.share_with_tutor = thread.share_with_tutor = live_share()
                await self.side_chats_store.append(session_id, target, question)
            self.snapshots[key] = snapshot
            run = SideRun(f"{resolved.kind}:{resolved.pick.model}", input, active_id)
            self.runs[key] = run
            run.task = asyncio.create_task(
                self.answer(
                    session_id,
                    thread,
                    run,
                    resolved,
                    helper_instructions,
                    turns,
                    question_id=active_id,
                )
            )
            self.announce(session_id)
            return thread

    async def answer(
        self,
        session_id: str,
        thread: SideThread,
        run: SideRun,
        resolved: ResolvedModel,
        instructions: str,
        turns: List[SideModelTurn],
        *,
        question_id: str,
    ) -> None:
        run.started = True
        try:
            result = SideAnswerResult("", "aborted")
            if not run.aborted:
                try:
                    if await self.provider_policy.admit("foreground", resolved.account):
                        result = await stream_side_answer(
                            resolved,
                            instructions,
                            turns,
                            run.update,
                            self.data_dir,
                            session_id=session_id,
                            tools=self.tools(
                                session_id, question_id, resolved.accepts_images
                            ),
                        )
                    else:
                        result = SideAnswerResult(
                            "", "error", "Provider policy does not allow side questions"
                        )
                except asyncio.CancelledError:
                    result = SideAnswerResult(run.text, "aborted")
            run.finishing = True
            answer = SideExchange(
                id=run.answer_id,
                role="assistant",
                text=result.text,
                stopped=result.outcome == "aborted",
                error=result.error,
                model=run.model,
                request_id=run.question_id,
            )
            usage = []
            for index, response in enumerate(result.responses):
                request_id = (
                    run.usage_id if index == 0 else f"{run.usage_id}#{index + 1}"
                )
                usage.append(
                    usage_record(
                        request_id, session_id, "sideQuestion", resolved, response
                    )
                )
                log_provider_event(self.provider_events, response)
            async with self.session_lock(session_id):
                if await self.sessions_store.get(session_id) is None:
                    run.publish(
                        SideStreamEvent(type="error", error="The session is gone.")
                    )
                    return
                await self.side_chats_store.append(
                    session_id, thread, None if run.discarded else answer, usage
                )
                latest = await self.side_chats_store.get(session_id, thread.id)
                run.publish(SideStreamEvent(type="done", thread=latest))
        except Exception:
            logger.exception("Side answer failed to save for session %s", session_id)
            run.publish(
                SideStreamEvent(
                    type="error", error="The side answer could not be saved."
                )
            )
        finally:
            self.runs.pop((session_id, thread.id), None)
            self.announce(session_id)

    async def stream(
        self, session_id: str, thread_id: str
    ) -> AsyncGenerator[SideStreamEvent] | SideChatRefused:
        async with self.session_lock(session_id):
            if await self.sessions_store.get(session_id) is None:
                return SideChatRefused(404, {"error": "Unknown chat"})
            thread = await self.side_chats_store.get(session_id, thread_id)
            if thread is None:
                return SideChatRefused(404, {"error": "Unknown side conversation"})
            run = self.runs.get((session_id, thread_id))
            queue: asyncio.Queue[SideStreamEvent] = asyncio.Queue()
            queue.put_nowait(SideStreamEvent(type="thread", thread=thread))
            if run:
                queue.put_nowait(SideStreamEvent(type="text", text=run.text))
                run.subscribers.add(queue)
            else:
                queue.put_nowait(SideStreamEvent(type="done", thread=thread))
            return self.events(queue, run)

    async def events(
        self, queue: asyncio.Queue[SideStreamEvent], run: SideRun | None
    ) -> AsyncGenerator[SideStreamEvent]:
        try:
            while True:
                event = await queue.get()
                yield event
                if event.type in ("done", "error"):
                    return
        finally:
            if run:
                run.subscribers.discard(queue)

    async def snapshot(self, session_id: str) -> List[SideThread]:
        threads = [
            thread
            for thread in await self.side_chats_store.list(session_id)
            if not self.reserved(session_id, thread)
        ]
        if self.jobs_store:
            owners = {
                message.id: thread for thread in threads for message in thread.messages
            }
            for job in await self.jobs_store.list(session_id):
                if (
                    (owner := side_job_question(job.tool_call_id))
                    and (thread := owners.get(owner))
                    and job.status != "running"
                ):
                    label = {
                        "research": "Web research",
                        "demo": "Demo builder",
                        "visual": "Figure maker",
                        "pdf": "PDF reader",
                    }[job.kind]
                    thread.messages.append(
                        SideExchange(
                            id=f"activity_{job.id}",
                            role="assistant",
                            text=f"{label} {job.activity}.",
                            model="side-activity",
                            created_at=job.updated_at,
                        )
                    )
        for thread in threads:
            if run := self.runs.get((session_id, thread.id)):
                thread.messages.append(
                    SideExchange(
                        id=run.answer_id,
                        role="assistant",
                        text=run.text,
                        model=run.model,
                        request_id=run.question_id,
                        pending=True,
                        created_at=run.updated_at,
                    )
                )
        return threads

    def stop(self, session_id: str, thread_id: str) -> bool:
        run = self.runs.get((session_id, thread_id))
        if run is None:
            return False
        run.abort()
        return True

    def discard(self, session_id: str, thread_ids: Iterable[str]) -> None:
        """Stop these threads' answers without saving them, and forget their lesson snapshots."""
        for thread_id in thread_ids:
            if run := self.runs.get((session_id, thread_id)):
                run.discarded = not run.finishing
                run.abort()
            self.snapshots.pop((session_id, thread_id), None)

    def reserve(self, session_id: str, reservation: SideReservation) -> None:
        """Keep questions out of these threads, and the threads out of tutor updates, until released.
        Hold the session lock."""
        self.reservations[session_id] = reservation
        self.invalidate_live(session_id)

    def invalidate_live(self, session_id: str) -> None:
        if session_id in self.live_revisions:
            self.live_revisions[session_id] += 1

    def release(self, session_id: str) -> None:
        self.reservations.pop(session_id, None)

    def reserved(self, session_id: str, thread: SideThread) -> bool:
        reservation = self.reservations.get(session_id)
        return reservation is not None and reservation.covers(thread)

    def stop_all(self, session_id: str) -> None:
        for (owner, _), run in self.runs.items():
            if owner == session_id:
                run.abort()
        for key in [k for k in self.snapshots if k[0] == session_id]:
            del self.snapshots[key]

    async def settled(self, session_id: str, thread_id: str) -> None:
        if (run := self.runs.get((session_id, thread_id))) and run.task:
            await asyncio.shield(run.task)

    @property
    def busy(self) -> bool:
        return bool(self.runs)

    async def close(self) -> None:
        self.closing = True
        tasks = []
        for run in self.runs.values():
            run.abort()
            if run.task:
                tasks.append(run.task)
        await asyncio.gather(*tasks, return_exceptions=True)
