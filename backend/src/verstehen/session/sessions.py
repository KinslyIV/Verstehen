import asyncio
import time
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import AsyncExitStack, aclosing, nullcontext
from dataclasses import dataclass
from pathlib import Path
from typing import List
from weakref import WeakValueDictionary

from verstehen.graph.context import GraphContext, graph_context_message
from verstehen.graph.coverage import SessionCoverage
from verstehen.graph.deletion import DeleteMode, delete_sources_traces
from verstehen.graph.extraction_service import ExtractionService
from verstehen.providers.resolve import ResolutionError, ResolverService
from verstehen.session.antigravity import AntigravityService
from verstehen.session.events import Notification, Notifications, TurnEvent
from verstehen.session.files import FILES_UNAVAILABLE, validate_attached_paths
from verstehen.session.projection import failed_response_at_end
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry
from verstehen.session.titles import title_from_prompt
from verstehen.sidechat.segments import SideSegments, side_segments
from verstehen.sidechat.service import SideChatService
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.entries import EntriesStore, Entry, MarkerEntry
from verstehen.store.graph import GraphLedger, GraphStore, SourcePlacement
from verstehen.store.jobs import JobsStore
from verstehen.store.rewinds import RewindsStore
from verstehen.store.session_files import (
    AttachedPath,
    SessionFilesStore,
    insert_session_files,
)
from verstehen.store.sessions import IMAGE_HASH, Session, SessionKind, SessionsStore
from verstehen.store.settings import ModelPick
from verstehen.store.syllabi import SyllabiStore
from verstehen.teaching.phases import handoff_owed
from verstehen.teaching.practice.schemas import (
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
)
from verstehen.teaching.practice.state import scan_problem
from verstehen.teaching.questions.pending import dangling_question_of
from verstehen.terminal.service import TerminalService


@dataclass
class ListedSession:
    session: Session
    busy: bool
    compacting: bool
    pending_question: bool = False
    pending_problem: bool = False


@dataclass
class SessionSnapshot:
    session: Session
    entries: list[Entry]
    turn_in_flight: bool
    turn_error: str | None
    compacting: bool
    artifact_views: dict[str, bool]
    side_segments: SideSegments
    coverage: SessionCoverage | None = None
    running_accepts_images: bool | None = None
    rewinds: int = 0
    awaiting_learner: bool = False
    folder_id: str | None = None


class SessionService:
    """Coordinate session operations across saved records, live runtimes, and notifications.
    API routes use this service for snapshots, management, and turn stream access.
    """

    def __init__(
        self,
        sessions_store: SessionsStore,
        entries_store: EntriesStore,
        runtimes: RuntimeRegistry,
        notifications: Notifications,
        resolver_service: ResolverService,
        jobs_store: JobsStore,
        artifact_views_store: ArtifactViewsStore,
        data_dir: Path,
        extraction_service: ExtractionService,
        graph_store: GraphStore,
        images_lock: asyncio.Lock,
        side_chat_service: SideChatService | None = None,
        terminal_service: TerminalService | None = None,
        session_files_store: SessionFilesStore | None = None,
        files_available: bool = False,
        pinned_image_hashes: Callable[[], set[str]] | None = None,
        restore_handoff: Callable[[str], Awaitable[None]] | None = None,
        antigravity_service: AntigravityService | None = None,
        syllabi_store: SyllabiStore | None = None,
    ):
        self.antigravity_service = antigravity_service
        self.syllabi_store = syllabi_store
        self.sessions_store = sessions_store
        self.entries_store = entries_store
        self.rewinds_store = RewindsStore(entries_store.database)
        self.runtimes = runtimes
        self.notifications = notifications
        self.resolver_service = resolver_service
        self.jobs_store = jobs_store
        self.artifact_views_store = artifact_views_store
        self.data_dir = data_dir
        self.side_chat_service = side_chat_service
        self.terminal_service = terminal_service
        self.session_files_store = session_files_store
        self.files_available = files_available
        self.extraction_service = extraction_service
        self.graph_store = graph_store
        self.images_lock = images_lock
        self.pinned_image_hashes = pinned_image_hashes
        self.restore_handoff = restore_handoff
        self._create_locks: WeakValueDictionary[str, asyncio.Lock] = (
            WeakValueDictionary()
        )

    async def list(self) -> List[ListedSession]:
        sessions = await self.sessions_store.list()
        windows = await self.entries_store.since_last_assistant(
            [session.id for session in sessions]
        )
        return [await self.listed(session, windows[session.id]) for session in sessions]

    async def item(self, session_id: str) -> ListedSession | None:
        """One sidebar row, built exactly as `list` builds it; None once the session is gone."""
        session = await self.sessions_store.get(session_id)
        if session is None:
            return None
        windows = await self.entries_store.since_last_assistant([session_id])
        return await self.listed(session, windows[session_id])

    async def listed(self, session: Session, window: List[Entry]) -> ListedSession:
        """`window` runs from the newest assistant entry, which decides the pending question."""
        runtime = self.runtimes.get(session.id)
        return ListedSession(
            session,
            runtime.turn_in_flight,
            runtime.compaction is not None,
            pending_question=dangling_question_of(window) is not None,
            pending_problem=session.kind == "practice"
            and await self.has_active_problem(session.id),
        )

    async def has_active_problem(self, session_id: str) -> bool:
        """Scan only the entries that can decide the problem state, not the transcript."""
        entries = await self.entries_store.problem_entries(
            session_id, (PRACTICE_PROBLEM_TOOL, PRACTICE_CONCLUDE_TOOL)
        )
        return scan_problem(entries).problem is not None

    async def create(
        self,
        title: str | None,
        pick: ModelPick | None = None,
        graph_context: GraphContext | None = None,
        kind: SessionKind = "teach",
        folder_id: str | None = None,
        client_request_id: str | None = None,
        attached_paths: List[str] | None = None,
    ) -> Session | Refused:
        request_id = (client_request_id or "").strip() or None
        lock = (
            self._create_locks.setdefault(request_id, asyncio.Lock())
            if request_id is not None
            else nullcontext()
        )
        async with lock:
            if request_id is not None:
                existing = await self.sessions_store.get_by_create_request(request_id)
                if existing is not None:
                    return existing
            return await self._create_once(
                title, pick, graph_context, kind, folder_id, request_id, attached_paths
            )

    async def _create_once(
        self,
        title: str | None,
        pick: ModelPick | None,
        graph_context: GraphContext | None,
        kind: SessionKind,
        folder_id: str | None,
        client_request_id: str | None,
        attached_paths: List[str] | None,
    ) -> Session | Refused:
        attachments: List[AttachedPath] = []
        if attached_paths:
            if not self.files_available:
                return Refused(404, {"error": FILES_UNAVAILABLE})
            validated = await asyncio.to_thread(
                validate_attached_paths, attached_paths, self.data_dir
            )
            if isinstance(validated, Refused):
                return validated
            attachments = validated
        if pick is not None:
            try:
                pick = await self.resolver_service.normalize(pick, kind)
            except ResolutionError as error:
                return Refused(error.status, error.envelope())
        else:
            pick = (await self.resolver_service.settings_store.read()).models.strong
        title = title_from_prompt(title or "") or "Untitled session"
        context_marker = (
            await graph_context_message(graph_context, self.graph_store)
            if graph_context is not None
            and (graph_context.propositions or graph_context.syllabus_block is not None)
            else None
        )
        session = self.sessions_store.new_session(title, pick, kind)
        async with AsyncExitStack() as transaction:
            if folder_id is None:
                connection = await transaction.enter_async_context(
                    self.sessions_store.database.transaction()
                )
            else:
                connection, ledger = await transaction.enter_async_context(
                    self.graph_store.transaction_with_connection()
                )
                if not any(f.id == folder_id for f in ledger.organization.folders):
                    return Refused(400, {"error": "Folder no longer exists."})
                ledger.organization.placements[session.id] = SourcePlacement(
                    folder_id=folder_id
                )
            await self.sessions_store.insert(
                connection, session, client_request_id=client_request_id
            )
            if context_marker is not None:
                await self.entries_store.append_in_transaction(
                    connection, session.id, [context_marker]
                )
            if attachments:
                await insert_session_files(connection, session.id, attachments)
            syllabus_linked = False
            if (
                graph_context is not None
                and graph_context.syllabus_block is not None
                and self.syllabi_store is not None
            ):
                link = graph_context.syllabus_block
                syllabus_linked = await self.syllabi_store.link_session_in_transaction(
                    connection, link.folder_id, link.block_id, session.id
                )
        if (
            syllabus_linked
            and graph_context is not None
            and graph_context.syllabus_block is not None
        ):
            self.notifications.publish(
                Notification(
                    type="syllabus-changed",
                    folder_id=graph_context.syllabus_block.folder_id,
                )
            )
        self.notifications.publish(
            Notification(type="chats-changed", session_id=session.id)
        )
        return session

    async def get(self, session_id: str) -> SessionSnapshot | Refused:
        snapshot = await self._read_snapshot(session_id)
        if (
            self.restore_handoff is not None
            and isinstance(snapshot, SessionSnapshot)
            and snapshot.session.kind == "teach"
            and not snapshot.turn_in_flight
            and not snapshot.compacting
            and snapshot.turn_error is None
            and handoff_owed(snapshot.entries)
        ):
            await self.restore_handoff(session_id)
            return await self._read_snapshot(session_id)
        return snapshot

    async def _read_snapshot(self, session_id: str) -> SessionSnapshot | Refused:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            session = await self.sessions_store.get(session_id)
            if session is None:
                return Refused(404, {"error": "Not found"})
            entries = await self.entries_store.list(session_id)
            rewind = await self.rewinds_store.state(session_id)
            folder_id = await self.graph_store.folder_id_for_session(session_id)
            failed = (
                failed_response_at_end(entries) if not runtime.turn_in_flight else None
            )
            return SessionSnapshot(
                session,
                entries,
                runtime.turn_in_flight,
                runtime.failure or (failed.error_text if failed else None),
                runtime.compaction is not None,
                await self.artifact_views_store.list(session_id),
                side_segments(entries),
                None
                if session.kind != "teach"
                else await self.extraction_service.coverage(session_id, entries),
                runtime.run.accepts_images if runtime.run is not None else None,
                rewind.count,
                rewind.awaiting_learner,
                folder_id,
            )

    async def coverage(self, session_id: str) -> SessionCoverage | None | Refused:
        """Coverage alone, for refreshes that need no transcript; Practice and Chat sessions have none."""
        session = await self.sessions_store.get(session_id)
        if session is None:
            return Refused(404, {"error": "Not found"})
        if session.kind == "code":
            return await self.extraction_service.code_coverage(session_id)
        if session.kind != "teach":
            return None
        return await self.extraction_service.coverage(session_id)

    async def set_artifact_view(
        self, session_id: str, entry_id: str, inverted: bool
    ) -> None | Refused:
        if await self.sessions_store.get(session_id) is None:
            return Refused(404, {"error": "Not found"})
        entries = await self.entries_store.list(session_id)
        if not any(
            isinstance(entry, MarkerEntry)
            and entry.entry_id == entry_id
            and entry.marker_type == "subagent-steer"
            and isinstance(entry.details, dict)
            and entry.details.get("kind") in ("demo", "visual")
            for entry in entries
        ):
            return Refused(400, {"error": "No demo/figure steer with that message id"})
        await self.artifact_views_store.set(session_id, entry_id, inverted)
        return None

    async def update(
        self,
        session_id: str,
        title: str | None = None,
        pick: ModelPick | None = None,
        has_title: bool = False,
        archived: bool | None = None,
    ) -> Session | Refused:
        session = await self.sessions_store.get(session_id)
        if session is None:
            return Refused(404, {"error": "Not found"})
        if has_title or (pick is None and archived is None):
            title = (title or "").strip()
            if not title:
                return Refused(400, {"error": "title must be a non-empty string"})
        else:
            title = None
        if pick is not None:
            if "thinking_level" not in pick.model_fields_set:
                pick = pick.model_copy(
                    update={"thinking_level": session.thinking_level}
                )
            try:
                pick = await self.resolver_service.normalize(pick, session.kind)
            except ResolutionError as error:
                return Refused(error.status, error.envelope())
        updated = await self.sessions_store.update(
            session_id, title=title, pick=pick, archived=archived
        )
        if updated is None:
            return Refused(404, {"error": "Not found"})
        self.notifications.publish(
            Notification(type="chats-changed", session_id=session_id)
        )
        return updated

    async def delete(
        self, session_id: str, mode: DeleteMode = "preserve-graph"
    ) -> None | Refused:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            session = await self.sessions_store.get(session_id)
            if session is None:
                return Refused(404, {"error": "Not found"})
            if runtime.applying_proposal:
                return Refused(
                    409,
                    {
                        "error": "Settings changes are being applied in this session — try again when they finish",
                        "code": "turn_in_flight",
                    },
                )
            if runtime.turn_in_flight or runtime.rewinding:
                return Refused(
                    409,
                    {
                        "error": "A turn is running in this session — try again when it finishes",
                        "code": "turn_in_flight",
                    },
                )
            if running := await self.jobs_store.running(session_id):
                return Refused(
                    409,
                    {
                        "error": "Background jobs are still running in this session — try again when they finish",
                        "code": "jobs_running",
                        "job_ids": [job.id for job in running],
                    },
                )
            async with self.extraction_service.deleting_source(
                session_id
            ) as wound_down:
                if not wound_down:
                    return Refused(
                        503,
                        {
                            "error": "The session's extraction is still winding down — try again in a moment",
                            "code": "extraction_winding_down",
                        },
                    )

                def mutate_graph(ledger: GraphLedger) -> None:
                    delete_sources_traces(ledger, {session_id}, mode)
                    ledger.organization.placements.pop(session_id, None)

                pruned_syllabi: list[str] = []
                async with self.images_lock:
                    orphaned = await self.sessions_store.delete_with_graph(
                        session_id,
                        self.graph_store,
                        mutate_graph,
                        pruned_syllabi=pruned_syllabi,
                    )
                    orphaned -= self.runtimes.live_image_hashes()
                    if self.pinned_image_hashes is not None:
                        orphaned -= self.pinned_image_hashes()
                    await asyncio.to_thread(remove_images, self.data_dir, orphaned)
                await self.release(session_id, session.kind)
        for folder_id in pruned_syllabi:
            self.notifications.publish(
                Notification(type="syllabus-changed", folder_id=folder_id)
            )
        self.notifications.publish(
            Notification(type="chats-changed", session_id=session_id)
        )
        return None

    async def release(self, session_id: str, kind: str) -> None:
        """Stop everything live that belonged to a session whose row is gone."""
        runtime = self.runtimes.get(session_id)
        if self.side_chat_service is not None:
            self.side_chat_service.stop_all(session_id)
        if kind == "code" and self.terminal_service is not None:
            await self.terminal_service.close_session(session_id)
        if self.antigravity_service is not None:
            await self.antigravity_service.close_session(session_id)
        self.extraction_service.forget_failure(session_id)
        runtime.mark_deleted()
        runtime.delivery.clear()

    async def release_deleted_code_sessions(self, session_ids: set[str]) -> None:
        """Cleanup after sync deleted Code sessions here: wind down extraction, then release them."""
        for session_id in sorted(session_ids):
            async with self.extraction_service.deleting_source(session_id):
                await self.release(session_id, "code")

    async def abort(self, session_id: str) -> None | Refused:
        if await self.sessions_store.get(session_id) is None:
            return Refused(404, {"error": "Not found"})
        run = self.runtimes.get(session_id).run
        if run is None:
            return Refused(409, {"ok": False, "reason": "not_running"})
        run.abort()
        return None

    async def stream(self, session_id: str) -> AsyncGenerator[TurnEvent] | Refused:
        if await self.sessions_store.get(session_id) is None:
            return Refused(404, {"error": "Not found"})
        return self.turn_events(session_id)

    async def turn_events(self, session_id: str) -> AsyncGenerator[TurnEvent]:
        runtime = self.runtimes.get(session_id)
        if runtime.run is None and runtime.handoff_starting:
            await runtime.handoff_ready.wait()
        run = runtime.run
        if run is None:
            if runtime.failure is not None:
                yield TurnEvent(type="error", error_text=runtime.failure)
            yield TurnEvent(type="turn-settled")
        else:
            async with aclosing(run.subscribe()) as events:
                async for event in events:
                    yield event

    def subscribe(self) -> AsyncGenerator[Notification | None]:
        return self.notifications.subscribe()


def remove_images(data_dir: Path, hashes: set[str]) -> None:
    for image_hash in hashes:
        for path in (data_dir / "images").glob(f"{image_hash}.*"):
            path.unlink(missing_ok=True)


def prune_stale_unreferenced_images(
    data_dir: Path, referenced_hashes: set[str], max_age_seconds: float = 24 * 60 * 60
) -> None:
    """Delete image blobs nothing references and nobody touched for `max_age_seconds` (abandoned drafts)."""
    cutoff = time.time() - max_age_seconds
    for path in (data_dir / "images").glob("*.*"):
        if (
            IMAGE_HASH.fullmatch(path.stem)
            and path.stem not in referenced_hashes
            and path.is_file()
            and not path.is_symlink()
            and path.stat().st_mtime < cutoff
        ):
            path.unlink(missing_ok=True)
