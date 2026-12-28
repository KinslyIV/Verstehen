import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import FunctionToolResultEvent, ModelResponse
from pydantic_ai.usage import UsageLimits

from verstehen.graph.extraction_service import ExtractionService
from verstehen.graph.model import get_graph
from verstehen.graph.proposal_tool import graph_proposal_tool
from verstehen.graph.snapshot import format_graph_propositions, format_graph_sessions
from verstehen.jobs.runner import JobRunner
from verstehen.plugins.service import PluginService
from verstehen.providers.antigravity.model import AntigravityModel
from verstehen.providers.events import log_provider_event
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import (
    NO_IMAGES_ERROR,
    ResolutionError,
    ResolvedModel,
    ResolverService,
)
from verstehen.providers.usage import UsageModel, response_usage
from verstehen.session.antigravity import AntigravityService
from verstehen.session.antigravity_turn import AgyTurn
from verstehen.session.cause import is_background_cause
from verstehen.session.compactions import CompactionService, TurnRole
from verstehen.session.context_updates import ContextEntry, ContextUpdates
from verstehen.session.delivery import DeliveryService, delivery_waits_for_learner
from verstehen.session.events import Notification, Notifications, TurnEvent
from verstehen.session.jobs import JobService, JobView
from verstehen.session.projection import (
    retry_drops,
    side_budget_retry_drops,
    to_llm_messages,
    withdraw_live_verdict,
)
from verstehen.session.results import Refused
from verstehen.session.runtime import (
    AttachedFilesState,
    RuntimeRegistry,
    SessionRuntime,
    TurnRun,
)
from verstehen.session.stations import linked_station
from verstehen.session.syllabi import (
    MARK_SYLLABUS_BLOCK_DONE_TOOL,
    SyllabusService,
    can_mark_syllabus_block_done,
    linked_syllabus_block,
    mark_syllabus_block_done_tool,
    syllabus_block_instructions,
)
from verstehen.session.titles import TitleService
from verstehen.session.tool_results import saved_tool_result
from verstehen.sidechat.delivery import (
    SIDE_CONTEXT_BUDGET_ERROR,
    side_context_fits,
    side_conversation_entries,
)
from verstehen.store.entries import (
    MAX_USER_IMAGES,
    MAX_USER_REFERENCES,
    AssistantEntry,
    EntriesStore,
    Entry,
    MarkerEntry,
    Reference,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolResultEntry,
    Transcript,
    UserEntry,
    UserImage,
)
from verstehen.store.graph import GraphStore
from verstehen.store.jobs import JobRecord
from verstehen.store.model_identity import ModelIdentity
from verstehen.store.rewinds import RemovedContent, RewindsStore, unused_id
from verstehen.store.session_files import AttachedPath, SessionFilesStore
from verstehen.store.sessions import Session, SessionKind, SessionsStore
from verstehen.store.settings import Settings, SettingsStore, ToolSettings
from verstehen.store.side_chats import SideThread
from verstehen.store.syllabi import SyllabusBlockLink, TeachingStyle
from verstehen.store.usage import UsageStore
from verstehen.teaching.chat import (
    PREPARE_SESSION_TOOL,
    PROPOSE_SETTINGS_TOOL,
    build_chat,
)
from verstehen.teaching.compaction import active_compaction
from verstehen.teaching.delivery import needs_send_to_user
from verstehen.teaching.files.read import image_blobs_exist
from verstehen.teaching.files.tools import file_tools
from verstehen.teaching.graph_tools import prober_graph_tools
from verstehen.teaching.handoff import HANDOFF_TEXT, handoff_text
from verstehen.teaching.images import show_image_tool
from verstehen.teaching.job_tools import ACKNOWLEDGEMENTS, JobDispatcher, job_tools
from verstehen.teaching.phases import (
    handoff_owed,
    has_probe_done,
    is_clean_probe_result,
)
from verstehen.teaching.plan.history import current_plan, plan_blocks_for
from verstehen.teaching.plan.tool import plan_tool
from verstehen.teaching.plan.tree import PlanTree
from verstehen.teaching.practice.ledger import (
    PRACTICE_V2_ADDENDUM,
    fold_practice_ledger,
)
from verstehen.teaching.practice.schemas import (
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
    PRACTICE_SUMMARY_TOOL,
    PracticeAction,
)
from verstehen.teaching.practice.state import (
    active_problem_of,
    concluded_by_dismissal_pair,
    new_next_message,
    new_thinking_message,
    new_wrap_up_message,
    pending_problem_dismissal_of,
)
from verstehen.teaching.practice.tools import build_practitioner, create_practice_gate
from verstehen.teaching.prober import build_prober
from verstehen.teaching.prompts import compose_instructions, folder_instructions_block
from verstehen.teaching.questions.corrections import correction_tool
from verstehen.teaching.questions.inputs import (
    DismissInput,
    QuestionAnswer,
    answer_appends,
    dismiss_appends,
    question_recovery_appends,
    validate_dismissal,
)
from verstehen.teaching.questions.pending import (
    has_unresolved_question,
    needs_continuation,
)
from verstehen.teaching.questions.tools import ConversationAgentConfig, QuestionAgent
from verstehen.teaching.session_evidence.tools import (
    SessionEvidenceService,
    session_evidence_tools,
)
from verstehen.teaching.teacher import build_teacher

EMPTY_LENGTH_ERROR = (
    "The model hit an output limit before this response produced a reply. "
    "Lower the thinking level if supported. If Retry isn't available, send a new message to continue."
)
STREAMED_RESULT_TOOLS = (
    "invalidate_assessment",
    "probe_done",
    "plan_init",
    "send_to_user",
    PRACTICE_PROBLEM_TOOL,
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_SUMMARY_TOOL,
    PREPARE_SESSION_TOOL,
    PROPOSE_SETTINGS_TOOL,
    "propose_graph_changes",
    "propose_syllabus",
    MARK_SYLLABUS_BLOCK_DONE_TOOL,
    *ACKNOWLEDGEMENTS,
)
logger = logging.getLogger(__name__)


def turn_busy() -> Refused:
    return Refused(409, {"error": "A turn is already running for this session"})


class TurnInput(BaseModel):
    type: Literal[
        "text",
        "retry",
        "answer",
        "continue",
        "retry-question",
        "handoff",
        "steers",
        "thinking",
        "next",
        "wrap_up",
    ]
    text: str | None = None
    references: list[Reference] = Field(
        default_factory=list, max_length=MAX_USER_REFERENCES
    )
    images: list[UserImage] = Field(default_factory=list, max_length=MAX_USER_IMAGES)
    tool_call_id: str | None = None
    answer: QuestionAnswer | None = None
    message_id: str | None = None
    content_index: int | None = None
    problem_call_id: str | None = None
    action: PracticeAction | None = None

    @property
    def attached_images(self) -> list[UserImage]:
        """Images on the input itself, or inside the answer it carries."""
        return self.images or (self.answer.images if self.answer else [])


@dataclass
class ReplyProgress:
    """The reply being built and the results of its tool calls so far, read by the turn's failure paths."""

    reply: AssistantEntry | None = None
    results: list[ToolResultEntry] = field(default_factory=list)


@dataclass
class TurnState:
    """Carry one input through turn stages and its background run.
    Entries, the claimed run, and the agent are filled as preparation advances.
    """

    session_id: str
    input: TurnInput
    runtime: SessionRuntime
    transcript: Transcript = field(default_factory=Transcript)
    session: Session | None = None
    resolved: ResolvedModel | None = None
    run: TurnRun | None = None
    agent: QuestionAgent | None = None
    agy: AgyTurn | None = None
    response: AssistantEntry | None = None
    saved: list[Entry] = field(default_factory=list)
    removed: RemovedContent = field(default_factory=RemovedContent)
    dropped: set[str] = field(default_factory=set)
    first_appended_id: str | None = None
    role: TurnRole = "prober"
    done_block: SyllabusBlockLink | None = None

    @property
    def session_kind(self) -> SessionKind:
        return self.session.kind if self.session is not None else "teach"

    @property
    def entries(self) -> list[Entry]:
        return self.transcript.entries

    def update_role(self) -> None:
        kind = self.session_kind
        if kind in ("practice", "chat"):
            self.role = kind
        else:
            self.role = "teacher" if has_probe_done(self.entries) else "prober"


def with_updates(
    input: TurnInput, appends: Sequence[Entry], updates: list[MarkerEntry]
) -> list[Entry]:
    """Place side updates after an answer's result, and before any other input."""
    if input.type in ("answer", "retry-question"):
        return [*appends, *updates]
    return [*updates, *appends]


def background_job_state(job: JobRecord) -> str:
    if job.status == "running":
        if isinstance(job, JobView) and not job.here:
            state = (
                "running remotely"
                if job.owner_connected
                else "remote owner not connected"
            )
            return f"{state}, last activity: {job.activity}"
        return job.activity
    return f"{job.status}, awaiting delivery"


@dataclass(eq=False, repr=False)
class TurnService:
    """Coordinate turn preparation, background inference, and reply settlement.
    Use stores for durable entries, runtimes for claims, and notifications for session changes.
    """

    sessions_store: SessionsStore
    entries_store: EntriesStore
    settings_store: SettingsStore
    data_dir: Path
    resolver_service: ResolverService
    provider_policy: ProviderPolicy
    usage_store: UsageStore
    title_service: TitleService
    runtimes: RuntimeRegistry
    notifications: Notifications
    job_runner: JobRunner
    side_threads: Callable[[str], Awaitable[list[SideThread]]]
    extraction_service: ExtractionService
    graph_store: GraphStore
    prompt_edit_lock: asyncio.Lock
    provider_events: bool = False
    plugin_service: PluginService | None = None
    build_chat_tools: Callable[[], Awaitable[tuple[Tool[None], ...]]] | None = None
    session_files_store: SessionFilesStore | None = None
    session_evidence_service: SessionEvidenceService | None = None
    images_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    antigravity_service: AntigravityService | None = None
    syllabus_service: SyllabusService | None = None
    job_service: JobService | None = field(init=False, default=None)
    delivery_service: DeliveryService = field(init=False)
    compaction_service: CompactionService = field(init=False)

    def __post_init__(self) -> None:
        self.jobs_store = self.job_runner.jobs_store
        self.rewinds_store = RewindsStore(self.entries_store.database)
        self.delivery_service = DeliveryService(
            self.sessions_store,
            self.entries_store,
            self.jobs_store,
            self.runtimes,
            self.notifications,
            lambda session_id: self.start(session_id, TurnInput(type="steers")),
            self.start_reserved_handoff,
            self.data_dir,
            self.images_lock,
        )
        self.compaction_service = CompactionService(
            self.sessions_store,
            self.entries_store,
            self.settings_store,
            self.resolver_service,
            self.provider_policy,
            self.runtimes,
            self.notifications,
            self.provider_events,
            self.turn_instructions,
        )

    @staticmethod
    def input_appends(
        state: TurnState, *, probe_handoff_text: str = HANDOFF_TEXT
    ) -> list[Entry]:
        input = state.input
        if input.references and input.type not in ("text", "thinking"):
            raise ValueError("references are only accepted on text and thinking input")
        if input.images and input.type not in ("text", "thinking"):
            raise ValueError("images are only accepted on text and thinking input")
        if input.action is not None and input.type != "thinking":
            raise ValueError("action is only accepted on thinking input")
        if input.type == "text" and not (
            (input.text and input.text.strip()) or input.images
        ):
            raise ValueError("text input requires non-empty text or images")
        if input.type == "thinking":
            if not input.problem_call_id or not input.problem_call_id.strip():
                raise ValueError("thinking input requires problemCallId")
            action = input.action or "submit"
            has_text = bool(input.text and input.text.strip())
            if action == "submit" and not has_text and not input.images:
                raise ValueError("thinking input requires non-empty text or images")
            if action == "ask" and not has_text:
                raise ValueError("ask requires non-empty text")
        return TurnService.history_appends(state, probe_handoff_text=probe_handoff_text)

    @staticmethod
    def history_appends(
        state: TurnState,
        before_compaction: list[Entry] | None = None,
        *,
        probe_handoff_text: str = HANDOFF_TEXT,
    ) -> list[Entry]:
        input = state.input
        dismissed_id = pending_problem_dismissal_of(state.entries)
        dismissal: list[Entry] = []
        if dismissed_id:
            dismissal.extend(concluded_by_dismissal_pair(dismissed_id))
        match input.type:
            case "text":
                return [
                    *dismissal,
                    UserEntry(
                        text=input.text or "",
                        references=input.references,
                        images=input.images,
                    ),
                ]
            case "continue":
                return dismissal
            case "thinking":
                assert input.problem_call_id is not None
                active = active_problem_of(state.entries)
                if active is None or active.tool_call_id != input.problem_call_id:
                    raise ValueError("thinking input targets no active problem")
                return [
                    *dismissal,
                    new_thinking_message(
                        input.problem_call_id,
                        input.text or "",
                        input.references,
                        input.images,
                        action=input.action or "submit",
                    ),
                ]
            case "next":
                if state.session_kind != "practice":
                    raise ValueError("next input is a practice-session affordance")
                if active_problem_of(state.entries) is not None:
                    raise ValueError("next input requires no active problem")
                return [
                    *dismissal,
                    new_next_message(
                        ledger=fold_practice_ledger([*state.entries, *dismissal])
                    ),
                ]
            case "wrap_up":
                if state.session_kind != "practice":
                    raise ValueError("wrap_up input is a practice-session affordance")
                if active_problem_of(state.entries) is not None:
                    raise ValueError("wrap_up input requires no active problem")
                return [
                    *dismissal,
                    new_wrap_up_message(
                        ledger=fold_practice_ledger([*state.entries, *dismissal])
                    ),
                ]
            case "handoff":
                if state.session_kind != "teach" or not handoff_owed(state.entries):
                    raise ValueError("No probe handoff is owed")
                if has_unresolved_question(state.entries):
                    raise ValueError("A question is still pending")
                return [
                    MarkerEntry(
                        entry_id=unused_id(
                            f"steer_probe_{state.session_id}", state.removed
                        ),
                        marker_type="probe-handoff",
                        content=probe_handoff_text,
                        details={"chatId": state.session_id},
                    )
                ]
            case "steers":
                markers = state.runtime.delivery.pending_markers()
                if not markers:
                    raise ValueError("No job results are waiting for delivery")
                if dismissed_id is not None or delivery_waits_for_learner(
                    state.entries
                ):
                    raise ValueError("The session is waiting for the learner")
                if state.session_kind == "teach" and handoff_owed(state.entries):
                    raise ValueError("The probe handoff is waiting for delivery")
                return list(markers)
            case "retry":
                state.dropped = (
                    side_budget_retry_drops(before_compaction, state.entries)
                    if before_compaction is not None
                    and len(state.entries) > len(before_compaction)
                    else None
                ) or retry_drops(state.entries)
                remaining = [
                    entry
                    for entry in state.entries
                    if entry.entry_id not in state.dropped
                ]
                if (
                    state.session_kind == "teach"
                    and not has_unresolved_question(remaining)
                    and handoff_owed(remaining)
                ):
                    return [
                        MarkerEntry(
                            marker_type="probe-handoff",
                            content=probe_handoff_text,
                        )
                    ]
                return []
            case "answer":
                return answer_appends(state.entries, input.tool_call_id, input.answer)
            case "retry-question":
                return question_recovery_appends(
                    state.entries,
                    input.message_id,
                    input.content_index,
                    input.tool_call_id,
                )
        return []

    @staticmethod
    def should_save_without_turn(state: TurnState, appends: list[Entry]) -> bool:
        return (
            state.input.type == "answer"
            and has_unresolved_question([*state.entries, *appends])
        ) or (state.input.type == "continue" and not needs_continuation(state.entries))

    async def save_without_turn(self, state: TurnState, appends: list[Entry]) -> None:
        if appends and state.input.type != "continue":
            await self.entries_store.append(state.session_id, appends)
            self.notify_changed(state.session_id)

    def images_guard(
        self, images: list[UserImage]
    ) -> AbstractAsyncContextManager[None]:
        """Hold `images_lock` while images are attached, so a blob check and its save are atomic."""
        return self.images_lock if images else nullcontext()

    async def validate(
        self, state: TurnState, *, for_handoff: bool
    ) -> Refused | list[Entry] | None:
        """Return the input appends for preparation, or None when handled without a turn."""
        save_later = False
        async with state.runtime.lock, self.images_guard(state.input.attached_images):
            session = await self.sessions_store.get(state.session_id)
            if session is None:
                return Refused(404, {"error": "Unknown session"})
            if session.kind == "code":
                return Refused(400, {"error": "Code sessions do not run turns"})
            if state.runtime.handoff_starting and not for_handoff:
                return turn_busy()
            state.session = session
            await self.entries_store.list(state.session_id, reuse=state.transcript)
            state.removed = await self.rewinds_store.removed(state.session_id)
            state.update_role()
            if state.input.type == "steers":
                if not self.delivery_service.focused(state.session_id):
                    return turn_busy()
                await self.delivery_service.restore(state.session_id)
            if state.input.type == "continue" and (
                (await self.rewinds_store.state(state.session_id)).awaiting_learner
            ):
                return None
            if (
                state.input.type == "retry"
                and state.runtime.failure
                and session.kind == "teach"
                and handoff_owed(state.entries)
            ):
                state.input = TurnInput(type="handoff")
            probe_handoff_text = await self._probe_handoff_text(state)
            try:
                appends = self.input_appends(
                    state, probe_handoff_text=probe_handoff_text
                )
            except ValueError as error:
                return Refused(400, {"error": str(error)})
            if missing := self.missing_images(state):
                return missing
            if (
                state.runtime.run is not None
                or state.runtime.reserved
                or (
                    state.input.type == "steers"
                    and state.runtime.compaction is not None
                )
            ):
                return turn_busy()
            if self.should_save_without_turn(state, appends):
                if state.runtime.compaction is not None:
                    return turn_busy()
                if not state.input.attached_images:
                    await self.save_without_turn(state, appends)
                    return None
                save_later = True
        if save_later:
            if refused := await self.resolve_model(state):
                return refused
            async with (
                state.runtime.lock,
                self.images_guard(state.input.attached_images),
            ):
                if (
                    state.runtime.run is not None
                    or state.runtime.reserved
                    or state.runtime.compaction is not None
                ):
                    return turn_busy()
                await self.entries_store.list(state.session_id, reuse=state.transcript)
                probe_handoff_text = await self._probe_handoff_text(state)
                try:
                    appends = self.input_appends(
                        state, probe_handoff_text=probe_handoff_text
                    )
                except ValueError as error:
                    return Refused(400, {"error": str(error)})
                if missing := self.missing_images(state):
                    return missing
                if self.should_save_without_turn(state, appends):
                    await self.save_without_turn(state, appends)
                    return None
        return appends

    async def resolve_model(self, state: TurnState) -> Refused | None:
        """Resolve the role's model, refusing attached images it cannot read."""
        assert state.session is not None
        try:
            state.resolved = await self.resolver_service.resolve(
                state.role, state.session
            )
        except ResolutionError as error:
            return Refused(503, error.envelope())
        if state.input.attached_images and not state.resolved.accepts_images:
            return Refused(400, {"error": NO_IMAGES_ERROR})
        return None

    async def model_gate(self, state: TurnState) -> Refused | None:
        if refused := await self.resolve_model(state):
            return refused
        assert state.resolved is not None
        purpose = (
            "background"
            if state.input.type in ("steers", "handoff")
            or (state.input.type == "continue" and is_background_cause(state.entries))
            else "foreground"
        )
        if not await self.provider_policy.admit(purpose, state.resolved.account):
            return Refused(
                403,
                {
                    "error": "Provider policy does not allow this request",
                    "code": "background_not_allowed",
                },
            )
        return None

    async def compaction_gate(self, state: TurnState, appends: list[Entry]) -> None:
        assert state.resolved is not None
        cargo = await self.request_cargo(state, appends)
        await self.compaction_service.ensure_compacted(
            state.session_id,
            state.role,
            state.resolved,
            cargo,
            state.dropped,
            state.transcript,
        )

    async def request_cargo(
        self, state: TurnState, appends: Sequence[Entry]
    ) -> list[Entry]:
        if state.input.type == "steers":
            appends = state.runtime.delivery.pending_markers()
            if not appends:
                return []
        updates = await self.side_updates([*state.entries, *appends], state)
        if (
            not updates
            and state.input.type != "steers"
            and not state.input.attached_images
        ):
            return []
        return with_updates(state.input, appends, updates)

    async def side_updates(
        self,
        entries: list[Entry],
        state: TurnState,
        threads: list[SideThread] | None = None,
    ) -> list[MarkerEntry]:
        if has_unresolved_question(entries):
            return []
        if threads is None:
            threads = await self.side_threads(state.session_id)
        removed = await self.rewinds_store.removed(state.session_id)
        return side_conversation_entries(entries, threads, removed)

    async def fits_side_context(self, state: TurnState, entries: list[Entry]) -> bool:
        assert state.resolved is not None
        instructions = await self.turn_instructions(
            state.session_id, state.role, entries=entries
        )
        compaction_limit = await self.settings_store.read_compaction_limit()
        request = [entry for entry in entries if entry.entry_id not in state.dropped]
        return side_context_fits(
            request,
            instructions,
            state.resolved.context_limit,
            compaction_limit,
            state.resolved.identity,
        )

    async def side_appends(
        self, state: TurnState, appends: list[Entry], threads: list[SideThread]
    ) -> Refused | list[Entry]:
        updates = await self.side_updates([*state.entries, *appends], state, threads)
        if not updates:
            return appends
        ordered = with_updates(state.input, appends, updates)
        if await self.fits_side_context(state, [*state.entries, *ordered]):
            return ordered
        if state.input.type == "steers":
            return Refused(400, {"error": SIDE_CONTEXT_BUDGET_ERROR})
        return appends

    async def write_ahead(
        self, state: TurnState, appends: list[Entry], *, for_handoff: bool
    ) -> Refused | None:
        """Take `images_lock` last so the blob check and write are atomic with image cleanup."""
        async with self.images_guard(state.input.attached_images):
            if missing := self.missing_images(state):
                return missing
            assert state.resolved is not None
            state.run = state.runtime.claim_turn(for_handoff=for_handoff)
            state.run.accepts_images = state.resolved.accepts_images
            self.notifications.publish(
                Notification(type="turn-started", session_id=state.session_id)
            )
            if not appends:
                return None
            state.first_appended_id = appends[0].entry_id
            await self.entries_store.append(state.session_id, appends)
            opening = appends[0]
            if (
                isinstance(opening, UserEntry)
                and opening.text.strip()
                and not any(isinstance(entry, UserEntry) for entry in state.entries)
                and linked_station(state.entries) is None
                and linked_syllabus_block(state.entries) is None
            ):
                self.title_service.start(state.session_id, opening)
            state.entries.extend(appends)
            state.runtime.delivery.discard(entry.entry_id for entry in appends)
            self.notify_changed(state.session_id)
        return None

    def missing_images(self, state: TurnState) -> Refused | None:
        images = state.input.attached_images
        if images and not image_blobs_exist(images, self.data_dir):
            return Refused(400, {"error": "An attached image was not found"})
        return None

    async def claim_and_write_ahead(
        self,
        state: TurnState,
        appends: list[Entry],
        *,
        for_handoff: bool,
        before_compaction: list[Entry],
    ) -> Refused | None:
        prepared_entries = before_compaction
        while True:
            resolved_role = state.role
            threads = await self.side_threads(state.session_id)
            async with state.runtime.lock:
                if state.runtime.deleted:
                    return Refused(404, {"error": "Not found"})
                if not state.runtime.can_claim_turn(for_handoff=for_handoff):
                    return turn_busy()
                entries = await self.entries_store.list(
                    state.session_id, reuse=state.transcript
                )
                changed = entries is not prepared_entries
                if changed:
                    prepared_entries = entries
                    state.removed = await self.rewinds_store.removed(state.session_id)
                    state.update_role()
                if state.input.type == "steers":
                    if not self.delivery_service.focused(state.session_id):
                        return turn_busy()
                    await self.delivery_service.restore(state.session_id)
                if changed or state.input.type == "steers":
                    probe_handoff_text = await self._probe_handoff_text(state)
                    try:
                        appends = self.history_appends(
                            state,
                            before_compaction,
                            probe_handoff_text=probe_handoff_text,
                        )
                    except ValueError as error:
                        return Refused(400, {"error": str(error)})
                    if self.should_save_without_turn(state, appends):
                        await self.save_without_turn(state, appends)
                        return None
                if state.role == resolved_role:
                    with_side = await self.side_appends(state, appends, threads)
                    if isinstance(with_side, Refused):
                        return with_side
                    return await self.write_ahead(
                        state, with_side, for_handoff=for_handoff
                    )
            session = await self.sessions_store.get(state.session_id)
            if session is None:
                return Refused(404, {"error": "Unknown session"})
            state.session = session
            if gated := await self.model_gate(state):
                return gated

    async def build_agent(self, state: TurnState) -> None:
        assert state.resolved is not None
        role = state.role
        await self.sync_attached_files(state)
        instructions = await self.turn_instructions(
            state.session_id, role, entries=state.entries
        )
        jobs = (
            await self.job_service.views(state.session_id, include_delivery_wait=False)
            if self.job_service
            else await self.jobs_store.list(state.session_id)
        )
        waiting = [
            job
            for job in jobs
            if job.status == "running"
            or (job.delivery and job.delivery.status == "pending")
        ]
        if waiting:
            instructions += (
                "\n\nBackground jobs in this lesson (delivery is handled by the app):\n"
                + "\n".join(
                    f"- {job.kind} (job {job.id}, attempt {job.attempt}): "
                    + background_job_state(job)
                    for job in waiting
                )
            )
        settings = await self.settings_store.read()
        model = UsageModel(
            state.resolved,
            self.usage_store,
            state.session_id,
            role,
            self.provider_events,
            turn_id=state.run.id if state.run else None,
        )
        plugins = (
            await self.plugin_service.toolset_for(role, state.session_id)
            if self.plugin_service
            else None
        )
        config = ConversationAgentConfig(
            model=model,
            instructions=instructions,
            settings=state.resolved.session_settings(state.session_id),
            toolsets=(plugins,) if plugins is not None else (),
            capabilities=()
            if state.resolved.kind == "antigravity"
            else (
                ContextUpdates(
                    lambda: self.take_context_updates(state),
                    self.data_dir,
                    accepts_images=state.resolved.accepts_images,
                ),
            ),
        )
        state.agent = await self.build_role_agent(state, config, settings)
        if state.resolved.kind == "antigravity":
            assert self.antigravity_service is not None
            assert isinstance(state.resolved.model, AntigravityModel)
            state.agy = AgyTurn(
                self,
                state,
                state.agent,
                self.antigravity_service,
                state.resolved.model,
            )

    async def sync_attached_files(self, state: TurnState) -> None:
        """Keep the turn's initial attached files in instructions; append mid-session changes."""
        roots = (
            await self.session_files_store.roots(
                state.session_id, include_portable=True
            )
            if self.session_files_store
            else []
        )
        compaction = active_compaction(state.entries)
        key = (state.role, compaction.entry_id if compaction is not None else None)
        current = state.runtime.attached_files
        if current is None or current.prefix_key != key:
            state.runtime.attached_files = AttachedFilesState(
                prefix_key=key,
                initial_roots=list(roots),
                announced_roots=list(roots),
            )
            return
        prev_keys = {(item.kind, item.path) for item in current.announced_roots}
        next_keys = {(item.kind, item.path) for item in roots}
        added = [item for item in roots if (item.kind, item.path) not in prev_keys]
        removed = [
            item
            for item in current.announced_roots
            if (item.kind, item.path) not in next_keys
        ]
        if not added and not removed:
            current.announced_roots = list(roots)
            return
        sections = ["[Attached session files updated]"]
        if added:
            sections.append(
                "Added (inspect read-only with ls, read, find, grep, pdf and visual):\n"
                + "\n".join(
                    f"- {item.kind.capitalize()}: {item.path}" for item in added
                )
            )
        if removed:
            sections.append(
                "Removed (no longer attached to this session):\n"
                + "\n".join(
                    f"- {item.kind.capitalize()}: {item.path}" for item in removed
                )
            )
        if state.first_appended_id is not None:
            anchor_id: str | None = state.first_appended_id
            before = True
        else:
            anchor_id = next(
                (
                    entry.entry_id
                    for entry in reversed(state.entries)
                    if entry.entry_id not in state.dropped
                ),
                None,
            )
            before = False
        if anchor_id is not None:
            current.updates.append((anchor_id, before, "\n".join(sections)))
        current.announced_roots = list(roots)

    async def turn_instructions(
        self,
        session_id: str,
        role: TurnRole,
        *,
        entries: Sequence[Entry] | None = None,
    ) -> str:
        """The role's prompt, then attached files, folder instructions, and any linked syllabus block."""
        brief = None
        if self.syllabus_service is not None and role in (
            "prober",
            "teacher",
            "practice",
        ):
            history = (
                entries
                if entries is not None
                else await self.entries_store.list(session_id)
            )
            if (link := linked_syllabus_block(history)) is not None:
                brief = await self.syllabus_service.block_brief(
                    link.folder_id,
                    link.block_id,
                    session_id=session_id,
                    original_objective=link.objective,
                )
        teaching_style = (
            brief.teaching_style
            if brief is not None and role in ("prober", "teacher")
            else "first_principles"
        )
        instructions = await compose_instructions(
            self.settings_store,
            self.data_dir,
            role,
            self.prompt_edit_lock,
            has_session_tools=self.session_evidence_service is not None,
            teaching_style=teaching_style,
        )
        if role == "practice":
            instructions += PRACTICE_V2_ADDENDUM
        pinned = self.runtimes.get(session_id).attached_files
        roots = (
            pinned.initial_roots
            if pinned is not None and pinned.prefix_key[0] == role
            else None
        )
        instructions += await self.attached_files_block(session_id, roots=roots)
        instructions += folder_instructions_block(
            await self.graph_store.folder_instructions(session_id)
        )
        if brief is not None:
            instructions += syllabus_block_instructions(
                brief,
                can_mark_done=can_mark_syllabus_block_done(
                    role, brief.original_objective
                ),
                include_style=role != "practice",
                has_session_tools=self.session_evidence_service is not None
                and (await self.settings_store.read_agent()).session_tools,
            )
        return instructions

    async def _probe_handoff_text(self, state: TurnState) -> str:
        if (
            state.session_kind != "teach"
            or state.input.type not in ("handoff", "retry")
            or self.syllabus_service is None
            or (link := linked_syllabus_block(state.entries)) is None
        ):
            return HANDOFF_TEXT
        brief = await self.syllabus_service.block_brief(
            link.folder_id, link.block_id, session_id=state.session_id
        )
        return handoff_text(brief.teaching_style) if brief else HANDOFF_TEXT

    async def attached_files_block(
        self, session_id: str, *, roots: Sequence[AttachedPath] | None = None
    ) -> str:
        """The session's attached paths for the agent; empty when none, so prompts stay cached."""
        if roots is None:
            roots = (
                await self.session_files_store.roots(session_id, include_portable=True)
                if self.session_files_store
                else []
            )
        if not roots:
            return ""
        lines = [f"- {item.kind.capitalize()}: {item.path}" for item in roots]
        return (
            "\n\n---\n\n## Attached session files\n"
            "These local paths are attached to this session. Inspect them read-only "
            "with ls, read, find, grep, pdf and visual.\n" + "\n".join(lines)
        )

    async def build_role_agent(
        self,
        state: TurnState,
        config: ConversationAgentConfig,
        settings: Settings,
    ) -> QuestionAgent:
        assert state.resolved is not None
        role = state.role
        files = file_tools(
            self.settings_store,
            self.data_dir,
            accepts_images=config.model.profile.get("supports_image_input", True),
            session_files_store=self.session_files_store,
            session_id=state.session_id,
        )
        dispatcher = JobDispatcher(
            state.session_id,
            self.jobs_store,
            self.job_runner.start,
            self.settings_store,
            self.data_dir,
            self.session_files_store,
        )
        jobs = job_tools(
            dispatcher,
            ToolSettings() if role == "practice" else settings.tools,
            prober=role != "teacher",
        )
        if role == "chat":
            assert self.build_chat_tools is not None
            return build_chat(
                config,
                extra_tools=(
                    *await self.build_chat_tools(),
                    graph_proposal_tool(self.extraction_service, state.session_id),
                    *files,
                    *jobs,
                ),
            )

        async def list_sessions() -> str:
            return format_graph_sessions(
                await self.graph_store.read(), await self.sessions_store.list()
            )

        async def list_propositions(session: str) -> str:
            return format_graph_propositions(await self.graph_store.read(), session)

        graph_tools = (
            prober_graph_tools(list_sessions, list_propositions)
            if role in ("practice", "prober")
            and settings.graph.enabled
            and settings.agent.graph_tools
            else ()
        )
        session_tools = (
            session_evidence_tools(self.session_evidence_service)
            if self.session_evidence_service and settings.agent.session_tools
            else ()
        )
        resolved = state.resolved
        if role == "prober":

            def question_pending() -> bool:
                return (
                    has_unresolved_question(state.entries)
                    or (
                        state.response is not None
                        and has_unresolved_question([state.response])
                    )
                    or (state.agy is not None and state.agy.question_announced())
                )

            return build_prober(
                config,
                quizzing=settings.quizzing,
                question_pending=question_pending,
                extra_tools=(
                    *files,
                    *graph_tools,
                    *session_tools,
                    *jobs,
                    correction_tool(state.entries),
                ),
                deliver_prose=needs_send_to_user(resolved.kind, resolved.pick.model),
            )

        show_image = show_image_tool(
            self.settings_store,
            self.data_dir,
            self.session_files_store,
            state.session_id,
            can_annotate=role == "teacher",
        )
        syllabus_tools: tuple[Tool[None], ...] = ()
        teaching_style: TeachingStyle = "first_principles"
        if (
            role in ("teacher", "practice")
            and self.syllabus_service is not None
            and (link := linked_syllabus_block(state.entries)) is not None
            and (
                brief := await self.syllabus_service.block_brief(
                    link.folder_id, link.block_id, session_id=state.session_id
                )
            )
            is not None
        ):
            teaching_style = brief.teaching_style
            if can_mark_syllabus_block_done(role, link.objective):
                syllabus_service = self.syllabus_service
                session_id = state.session_id

                async def mark_done() -> str:
                    state.done_block = link
                    result = await syllabus_service.mark_block_done(
                        link.folder_id, link.block_id, session_id=session_id
                    )
                    if isinstance(result, Refused):
                        state.done_block = None
                        raise ToolFailed(
                            str(
                                result.reason.get(
                                    "error", "Could not mark syllabus block done."
                                )
                            )
                        )
                    return f"Marked syllabus block {link.block_id!r} as done."

                syllabus_tools = (mark_syllabus_block_done_tool(mark_done),)
        if role == "practice":

            async def graph_nodes():
                return get_graph(await self.graph_store.read()).nodes

            return build_practitioner(
                config,
                gate=create_practice_gate(state.entries),
                graph_nodes=graph_nodes,
                extra_tools=(
                    *files,
                    show_image,
                    *graph_tools,
                    *session_tools,
                    *syllabus_tools,
                    *jobs,
                ),
            )

        tree = current_plan(state.entries)

        def remember_plan(next_tree: PlanTree) -> None:
            nonlocal tree
            tree = next_tree

        def node_ids() -> list[str]:
            return [node.id for node in tree.nodes] if tree else []

        return build_teacher(
            config,
            quizzing=settings.quizzing,
            plan_nodes=node_ids,
            extra_tools=(
                *files,
                plan_tool(remember_plan, teaching_style=teaching_style),
                correction_tool(state.entries),
                show_image,
                *session_tools,
                *syllabus_tools,
                *jobs,
            ),
            deliver_prose=needs_send_to_user(resolved.kind, resolved.pick.model),
        )

    async def take_context_updates(
        self,
        state: TurnState,
        *,
        pending_entries: Sequence[Entry] = (),
        before_save: Callable[[], None] | None = None,
    ) -> list[ContextEntry]:
        assert state.run is not None and state.resolved is not None
        delivery = state.runtime.delivery
        if (
            state.input.type == "answer" and not state.saved
        ) or delivery.pending_markers():
            await self.delivery_service.restore(state.session_id)
        history = [*state.entries, *state.saved, *pending_entries]
        jobs_allowed = bool(delivery.pending_markers()) and (
            await self.provider_policy.admit("background", state.resolved.account)
        )
        taken = delivery.take(
            state.run,
            jobs_allowed=jobs_allowed,
            question_pending=has_unresolved_question(history),
        )
        side_question = await self.side_updates([*history, *taken], state)
        if side_question and not await self.fits_side_context(
            state, [*history, *taken, *side_question]
        ):
            delivery.release(state.run)
            raise ValueError(SIDE_CONTEXT_BUDGET_ERROR)
        taken.extend(side_question)
        if taken:
            if before_save is not None:
                before_save()
            state.saved.extend(taken)
            state.run.publish(TurnEvent(type="context_update", entries=taken))
        return taken

    async def start(
        self, session_id: str, input: TurnInput, *, for_handoff: bool = False
    ) -> Refused | TurnState:
        state = TurnState(session_id, input, self.runtimes.get(session_id))
        try:
            appends = await self.validate(state, for_handoff=for_handoff)
            if isinstance(appends, Refused):
                return appends
            if appends is None:
                return state
            if refused := await self.model_gate(state):
                return refused
            before_compaction = state.entries
            await self.compaction_gate(state, appends)
            if refused := await self.claim_and_write_ahead(
                state,
                appends,
                for_handoff=for_handoff,
                before_compaction=before_compaction,
            ):
                return refused
            if state.run is None:
                return state
            await self.build_agent(state)
            state.run.task = asyncio.create_task(self.run(state))
            return state
        except Exception as error:
            if state.run is not None:
                self.record_failure(state, error)
            return Refused(500, {"error": str(error)})
        finally:
            if state.run is not None and state.run.task is None:
                try:
                    await self.finish(state)
                finally:
                    state.run.close()

    async def run_agent(self, state: TurnState, progress: ReplyProgress) -> None:
        """The Pydantic AI loop: each model request is a reply, each tool batch its results."""
        assert state.run is not None and state.agent is not None
        run = state.run
        entries = state.saved
        results = progress.results
        reply = progress.reply
        assert state.resolved is not None
        model = state.resolved.identity
        file_updates = (
            tuple(state.runtime.attached_files.updates)
            if state.runtime.attached_files is not None
            else ()
        )
        history = to_llm_messages(
            state.entries,
            model=model,
            drops=state.dropped,
            data_dir=self.data_dir,
            accepts_images=state.resolved.accepts_images,
            file_updates=file_updates,
        )
        async with state.agent.iter(
            message_history=history,
            usage_limits=UsageLimits(request_limit=None),
            conversation_id=state.session_id,
        ) as agent_run:
            async for node in agent_run:
                if Agent.is_model_request_node(node):
                    if reply is not None:
                        self.end_response(run, entries, reply, results)
                    reply = self.start_response(run)
                    state.response = reply
                    results = []
                    progress.reply = reply
                    progress.results = results
                    async with node.stream(agent_run.ctx) as stream:
                        async for event in stream:
                            log_provider_event(self.provider_events, event)
                            update_response(reply, stream.response, model)
                            run.publish_update(reply)
                        update_response(reply, stream.response, model)
                    if reply.stop_reason == "length" and not any(
                        isinstance(part, ToolCallPart)
                        or (isinstance(part, TextPart) and part.text.strip())
                        for part in reply.parts
                    ):
                        reply.stop_reason = "error"
                        reply.error_text = EMPTY_LENGTH_ERROR
                        break
                elif Agent.is_call_tools_node(node):
                    assert reply is not None
                    update_response(reply, node.model_response, model)
                    completed_ids: list[str] = []
                    run.publish_update(reply)
                    run.flush()
                    async with node.stream(agent_run.ctx) as events:
                        async for event in events:
                            if isinstance(event, FunctionToolResultEvent):
                                result = saved_tool_result(event.part)
                                if result is not None:
                                    if (
                                        result.tool_name == "invalidate_assessment"
                                        and not result.is_error
                                    ):
                                        withdraw_live_verdict(
                                            history, state.entries, result
                                        )
                                    results.append(result)
                                    completed_ids.append(result.tool_call_id)
                                    run.publish_update(reply, list(completed_ids))
                                    run.flush()
                    update_response(reply, node.model_response, model)
                    if state.role == "prober" and any(
                        is_clean_probe_result(result) for result in results
                    ):
                        break

    async def run(self, state: TurnState) -> None:
        assert state.run is not None and state.agent is not None
        run = state.run
        run.started = True
        progress = ReplyProgress()
        try:
            if run.aborted:
                raise asyncio.CancelledError
            if state.agy is not None:
                await state.agy.run(progress)
            else:
                await self.run_agent(state, progress)
        except asyncio.CancelledError:
            task = asyncio.current_task()
            if task is not None:
                task.uncancel()
            progress.reply = progress.reply or self.start_response(run)
            progress.reply.stop_reason = "aborted"
        except Exception as error:
            progress.reply = progress.reply or self.start_response(run)
            progress.reply.stop_reason = "error"
            progress.reply.error_text = str(error)
        run.finishing = True
        try:
            if progress.reply is not None:
                if run.aborted:
                    progress.reply.stop_reason = "aborted"
                self.end_response(run, state.saved, progress.reply, progress.results)
            await self.settle(state, state.saved)
        except Exception as error:
            self.record_failure(state, error)
            await self.finish(state, apply_dismissal=False)
        finally:
            self.refresh_done_block(state)
            run.close()

    def refresh_done_block(self, state: TurnState) -> None:
        """Once the turn that finished a block has ended; a rewind's discarded turn is skipped."""
        link = state.done_block
        if link and self.syllabus_service and not state.runtime.rewinding:
            self.syllabus_service.refresh_done_block(link.folder_id, link.block_id)

    @staticmethod
    def start_response(run: TurnRun) -> AssistantEntry:
        reply = AssistantEntry(parts=[])
        run.publish(
            TurnEvent(type="message_start", message=reply.model_copy(deep=True))
        )
        return reply

    @staticmethod
    def end_response(
        run: TurnRun,
        entries: list[Entry],
        reply: AssistantEntry,
        results: list[ToolResultEntry],
    ) -> None:
        reply.created_at = datetime.now(UTC)
        call_order = {
            part.tool_call_id: index
            for index, part in enumerate(reply.parts)
            if isinstance(part, ToolCallPart)
        }
        ordered = sorted(results, key=lambda result: call_order[result.tool_call_id])
        run.publish(
            TurnEvent(
                type="message_end",
                message=reply.model_copy(deep=True),
                results=[
                    result
                    for result in ordered
                    if result.is_error or result.tool_name in STREAMED_RESULT_TOOLS
                ]
                or None,
            )
        )
        entries.extend([reply, *ordered])

    def notify_changed(self, session_id: str) -> None:
        self.notifications.publish(
            Notification(type="chats-changed", session_id=session_id)
        )

    async def dismiss(self, session_id: str, input: DismissInput) -> Refused | bool:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            if await self.sessions_store.get(session_id) is None:
                return Refused(404, {"error": "Unknown session"})
            try:
                validate_dismissal(input)
                if runtime.rewinding:
                    return turn_busy()
                if runtime.run is not None:
                    runtime.run.parked_dismissal = input
                    return True
            except ValueError as error:
                return Refused(400, {"error": str(error)})
            return await self.save_dismissal(session_id, input) or False

    async def save_dismissal(
        self, session_id: str, input: DismissInput
    ) -> Refused | None:
        try:
            entries = await self.entries_store.list(session_id)
            appends = dismiss_appends(entries, input)
        except ValueError as error:
            return Refused(400, {"error": str(error)})
        await self.entries_store.append(session_id, appends)
        self.notify_changed(session_id)
        return None

    async def settle(self, state: TurnState, entries: list[Entry]) -> None:
        markers = plan_blocks_for(state.entries, entries)
        images = [
            image
            for entry in entries
            if isinstance(entry, UserEntry)
            for image in entry.images
        ]
        async with self.images_guard(images):
            await self.entries_store.append(state.session_id, [*entries, *markers])
            state.runtime.delivery.discard(entry.entry_id for entry in entries)
        self.notify_changed(state.session_id)
        history = [*state.entries, *entries]
        reserve_handoff = (
            not self.runtimes.closing
            and not state.runtime.rewinding
            and state.session_kind == "teach"
            and handoff_owed(history)
            and not has_unresolved_question(history)
        )
        await self.finish(state, reserve_handoff=reserve_handoff)
        if reserve_handoff:
            await self.start_reserved_handoff(state.session_id, state.run)
        await self.compaction_service.kick(state.session_id, state.role)
        await self.pump_deliveries(state.session_id)
        if not self.runtimes.closing and not state.runtime.rewinding:
            await self.extraction_service.trigger(state.session_id)

    async def start_reserved_handoff(
        self, session_id: str, probe_run: TurnRun | None = None
    ) -> None:
        runtime = self.runtimes.get(session_id)
        error_text: str | None = None
        notify = True
        try:
            await self.delivery_service.restore(session_id)
            result = await self.start(
                session_id, TurnInput(type="handoff"), for_handoff=True
            )
            if (
                isinstance(result, Refused)
                and result.status == 403
                and result.reason.get("code") == "background_not_allowed"
            ):
                self.delivery_service.hold_handoff(session_id)
                notify = probe_run is not None
            else:
                self.delivery_service.clear_held_handoff(session_id)
                if isinstance(result, Refused):
                    error_text = (
                        str(result.reason.get("error", "")) or "Probe handoff failed"
                    )
        except Exception as error:
            error_text = str(error)
        finally:
            async with runtime.lock:
                reserved = runtime.handoff_starting
                if reserved:
                    if error_text is not None:
                        runtime.remember_failure(error_text)
                        if probe_run is not None:
                            probe_run.publish(
                                TurnEvent(type="error", error_text=error_text)
                            )
                    runtime.end_handoff()
            if reserved and notify:
                self.notifications.publish(
                    Notification(
                        type="turn-settled", session_id=session_id, kind="teach"
                    )
                )

    async def pump_deliveries(self, session_id: str) -> None:
        try:
            await self.delivery_service.pump(session_id)
        except Exception:
            logger.exception("Delivery pump failed for session %s", session_id)

    def record_failure(self, state: TurnState, error: Exception) -> None:
        assert state.run is not None
        error_text = str(error)
        state.runtime.remember_failure(error_text)
        state.run.publish(TurnEvent(type="error", error_text=error_text))

    async def finish(
        self,
        state: TurnState,
        *,
        apply_dismissal: bool = True,
        reserve_handoff: bool = False,
    ) -> None:
        assert state.run is not None
        async with state.runtime.lock:
            if (
                apply_dismissal
                and state.run.parked_dismissal is not None
                and not state.runtime.rewinding
            ):
                await self.save_dismissal(state.session_id, state.run.parked_dismissal)
            state.runtime.delivery.release(state.run)
            state.runtime.release_turn(state.run)
            if reserve_handoff:
                state.runtime.begin_handoff()
        if not reserve_handoff:
            self.notifications.publish(
                Notification(
                    type="turn-settled",
                    session_id=state.session_id,
                    kind=state.session_kind,
                )
            )


def update_response(
    reply: AssistantEntry, response: ModelResponse, model: ModelIdentity
) -> None:
    parts: list[TextPart | ThinkingPart | ToolCallPart] = []
    for part in response.parts:
        if part.part_kind == "text":
            parts.append(TextPart(text=part.content))
        elif part.part_kind == "thinking":
            parts.append(
                ThinkingPart(
                    thinking=part.content, id=part.id, signature=part.signature
                )
            )
        elif part.part_kind == "tool-call":
            parts.append(
                ToolCallPart(
                    tool_call_id=part.tool_call_id,
                    tool_name=part.tool_name,
                    arguments=part.args,
                )
            )
    reply.parts = parts
    reply.provider = model.provider
    reply.model = model.model
    reply.usage = response_usage(response)
    if response.finish_reason == "length":
        reply.stop_reason = "length"
