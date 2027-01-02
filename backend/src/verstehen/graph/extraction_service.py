import asyncio
import logging
import re
import time
from collections.abc import AsyncGenerator, Awaitable, Callable, Collection, Iterator
from contextlib import (
    AbstractAsyncContextManager,
    asynccontextmanager,
    contextmanager,
)
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from verstehen.graph.auditor import prepare_auditor_review, review_tool
from verstehen.graph.code_transcripts import (
    load_code_session_history,
    read_history,
)
from verstehen.graph.coverage import (
    Coverage,
    CoverageSlot,
    SessionCoverage,
    batch_runs,
    code_coverage_of,
    code_message_slot,
    coverage_of,
)
from verstehen.graph.errors import GraphRefused
from verstehen.graph.extractor import (
    findings_tool,
    run_submit_agent,
    source_digest,
)
from verstehen.graph.merge import EmissionStats, merge_findings
from verstehen.graph.model import get_graph
from verstehen.graph.organization import register_import
from verstehen.graph.prompts import AUDITOR_INSTRUCTIONS
from verstehen.providers.accounts import AccountUnavailable
from verstehen.providers.policy import ProviderPolicy, RequestPurpose
from verstehen.providers.resolve import (
    ModelRole,
    ResolutionError,
    ResolvedModel,
    ResolverService,
)
from verstehen.providers.usage import UsageModel
from verstehen.store.code_sessions import CodeAgentConversationsStore
from verstehen.store.entries import EntriesStore, Entry, EntryUsage
from verstehen.store.external_conversations import ExternalConversationsStore
from verstehen.store.graph import CoverageEntry, GraphStore, NotesSource, timestamp
from verstehen.store.sessions import Session, SessionsStore
from verstehen.store.settings import SettingsStore
from verstehen.store.usage import UsageStore
from verstehen.teaching.prompts import extraction_instructions

logger = logging.getLogger(__name__)
MAX_FAILURE_REASONS = 200


def format_extraction_error(error: object) -> str:
    if isinstance(error, ResolutionError):
        return str(error.envelope()["error"])
    if isinstance(error, AccountUnavailable):
        return error.reason
    if isinstance(error, GraphRefused) and error.code == "background_not_allowed":
        return "Extraction requires background use. Enable it for the selected connection in Providers."
    raw = str(error) if isinstance(error, (Exception, str)) else ""
    if re.search(
        r"background use (?:is off|disabled)|background_not_allowed", raw, re.I
    ):
        return "Extraction requires background use. Enable it for the selected connection in Providers."
    if re.search(r"never submitted findings", raw, re.I):
        return "The extractor did not submit findings. Try running extraction again."
    if re.search(r"never submitted a review", raw, re.I):
        return "The auditor did not submit a review. Try running extraction again."
    if re.search(r"429|rate.?limit|quota|usage limit", raw, re.I):
        return "Extraction was rate-limited by the provider. Try again later."
    if re.search(
        r"401|403|unauthorized|forbidden|authentication|invalid.?api.?key|expired|permission is missing|authorization could not be refreshed",
        raw,
        re.I,
    ):
        return "Extraction authentication failed. Check your provider credentials in Settings."
    if re.search(
        r"timeout|timed out|ETIMEDOUT|ECONNRESET|ECONNREFUSED|ENOTFOUND|network|fetch failed",
        raw,
        re.I,
    ):
        return "Extraction failed due to a network or provider timeout. Try again."
    if re.search(
        r"context.?length|context.?window|maximum context|too many tokens|prompt is too long",
        raw,
        re.I,
    ):
        return "Extraction exceeded the model's context limit. Try lowering the extraction chunk size."
    if re.search(r"Codex (?:keeps )?stopp(?:ed|ing)", raw):
        return "Codex stopped during extraction. Try running extraction again."
    if re.search(r"model.*not found|unknown model|catalog|unavailable", raw, re.I):
        return (
            "The selected extraction model is unavailable. Check your model settings."
        )
    return "Extraction failed. Try again."


def log_failure(task: asyncio.Task[EmissionStats]) -> None:
    if not task.cancelled() and (error := task.exception()) is not None:
        logger.error("Extraction failed: %s", error)


ExtractionKind = Literal["chat", "notes"]
ExtractionPhase = Literal["queued", "extracting", "waiting", "auditing", "merging"]


class ExtractionPart(BaseModel):
    i: int
    n: int


class StageUsage(BaseModel):
    model: str
    account: str
    steps: list[EntryUsage] = Field(default_factory=list)


class RunningExtraction(BaseModel):
    id: str
    session_id: str
    kind: ExtractionKind
    title: str
    part: ExtractionPart | None = None
    phase: ExtractionPhase = "extracting"
    started_at: int
    usage: dict[str, StageUsage] = Field(default_factory=dict)


@dataclass
class BatchResults:
    """What a source's batches produced so far; kept when a later batch is cancelled."""

    stats: EmissionStats = field(default_factory=EmissionStats)
    succeeded: int = 0
    errors: list[str] = field(default_factory=list)


class NotesImportError(Exception):
    def __init__(
        self,
        outcome: Literal["failed", "partial", "aborted", "busy"],
        stats: EmissionStats,
        detail: str,
    ):
        super().__init__(detail)
        self.outcome, self.stats = outcome, stats


def chunk_notes(text: str, budget: int) -> list[str]:
    if not text.strip():
        return []
    chunks = []
    current = ""
    for line in text.split("\n"):
        candidate = current + "\n" + line if current else line
        if current and (len(candidate.encode("utf-16-le")) + 7) // 8 > budget:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current.strip():
        chunks.append(current)
    return chunks


class ExtractionService:
    """Own app-wide source runs, serial source batches, and the FIFO audit/merge gate.
    Routes and turn settlement share its registry, cancellation, usage, and notifications.
    """

    def __init__(
        self,
        graph_store: GraphStore,
        sessions_store: SessionsStore,
        entries_store: EntriesStore,
        conversations_store: CodeAgentConversationsStore,
        settings_store: SettingsStore,
        resolver_service: ResolverService,
        provider_policy: ProviderPolicy,
        usage_store: UsageStore,
        admission: Callable[[], AbstractAsyncContextManager[None]],
        changed: Callable[[], None],
        provider_events: bool = False,
        *,
        data_dir: Path,
        prompt_edit_lock: asyncio.Lock,
    ):
        self.graph_store, self.sessions_store, self.entries_store = (
            graph_store,
            sessions_store,
            entries_store,
        )
        self.conversations_store = conversations_store
        self.external_conversations_store = ExternalConversationsStore(
            conversations_store.database
        )
        self.settings_store, self.resolver_service, self.provider_policy = (
            settings_store,
            resolver_service,
            provider_policy,
        )
        self.usage_store, self.admission, self.changed = usage_store, admission, changed
        self.data_dir = data_dir
        self.prompt_edit_lock = prompt_edit_lock
        self.provider_events = provider_events
        self.tasks: dict[str, asyncio.Task[Any]] = {}
        self.runs: dict[str, RunningExtraction] = {}
        self.failure_reasons: dict[str, str] = {}
        self.audit_lock = asyncio.Lock()
        self.deleting: set[str] = set()
        self.skipped_triggers: set[str] = set()
        self.rechecks: set[asyncio.Task[None]] = set()
        self.graph_deletions = 0
        self.closing = False
        self.last_started_at = 0

    @property
    def busy(self) -> bool:
        return bool(self.tasks or self.rechecks)

    def running(self, source: str | None = None) -> bool:
        return source in self.tasks if source is not None else bool(self.tasks)

    def statuses(self) -> list[RunningExtraction]:
        return sorted(self.runs.values(), key=lambda r: r.started_at)

    async def coverage(
        self, session_id: str, messages: list[Entry] | None = None
    ) -> SessionCoverage:
        """Coverage of the saved entries; reads only what coverage needs unless the caller passes them."""
        coverage_rows = await self.graph_store.read_coverage(session_id)
        if messages is None:
            cov, total = await self.lesson_coverage(session_id, coverage_rows)
        else:
            cov, total = coverage_of(messages, coverage_rows, session_id), len(messages)
        return self.session_coverage(session_id, cov, total, coverage_rows)

    async def code_coverage(self, session_id: str) -> SessionCoverage:
        """Coverage of the prose in the Code session's conversations whose transcripts can be read."""
        coverage_rows = await self.graph_store.read_coverage(session_id)
        cov, total, unreadable = await self.code_session_coverage(
            session_id, coverage_rows
        )
        return self.session_coverage(session_id, cov, total, coverage_rows, unreadable)

    def coverage_for(self, session: Session) -> Awaitable[SessionCoverage]:
        if session.kind == "code":
            return self.code_coverage(session.id)
        return self.coverage(session.id)

    async def lesson_coverage(
        self, session_id: str, coverage_rows: list[CoverageEntry]
    ) -> tuple[Coverage, int]:
        """The coverage of a lesson's teacher prose, and its entry count."""
        total, messages = await self.entries_store.coverage_entries(session_id)
        return coverage_of(messages, coverage_rows, session_id), total

    async def uncovered_entries(
        self, session_id: str, entries: list[Entry]
    ) -> set[str]:
        """The entries whose teacher prose no extraction has folded into the graph."""
        cov = coverage_of(
            entries, await self.graph_store.read_coverage(session_id), session_id
        )
        return {cov.slots[i].message_id for i in cov.uncovered}

    async def code_session_coverage(
        self, session_id: str, coverage_rows: list[CoverageEntry]
    ) -> tuple[Coverage, int, list[str]]:
        """The coverage of a Code session's readable transcripts, their message count, and why any was unreadable."""
        history = await load_code_session_history(
            session_id, self.conversations_store, self.external_conversations_store
        )
        messages, unreadable = await asyncio.to_thread(
            read_history, history.conversations, history.retained, history.paused
        )
        inherited: set[str] = set()
        if messages:
            owners = (
                await self.external_conversations_store.shared_messages_by_other_source(
                    session_id
                )
            )
            for owner, shared_messages in owners.items():
                previously_covered = {
                    row.fp for row in await self.graph_store.read_coverage(owner)
                }
                overlap = await asyncio.to_thread(
                    lambda: {
                        code_message_slot(message).fp for message in shared_messages
                    }
                )
                inherited.update(overlap.intersection(previously_covered))
        cov = await asyncio.to_thread(
            code_coverage_of, messages, coverage_rows, session_id, inherited
        )
        return cov, len(messages), unreadable

    def session_coverage(
        self,
        session_id: str,
        cov: Coverage,
        total: int,
        coverage_rows: list[CoverageEntry],
        unreadable: list[str] | None = None,
    ) -> SessionCoverage:
        return SessionCoverage(
            total_messages=total,
            covered_count=cov.covered_count,
            uncovered_count=cov.uncovered_count,
            covered_tokens=cov.covered_tokens,
            uncovered_tokens=cov.uncovered_tokens,
            running=self.running(session_id),
            last_folded_at=max(
                (c.folded_at for c in coverage_rows),
                default=None,
            ),
            failure_reason=self.failure_reasons.get(session_id),
            unreadable_reason="; ".join(unreadable or ()) or None,
        )

    async def ready(self, purpose: RequestPurpose) -> None:
        for role in ("extractor", "auditor"):
            await self.admitted(role, purpose)

    async def admitted(self, role: ModelRole, purpose: RequestPurpose) -> ResolvedModel:
        """The model resolved for a role, refused when provider policy forbids this purpose."""
        resolved = await self.resolver_service.resolve(role)
        if not await self.provider_policy.admit(purpose, resolved.account):
            raise GraphRefused(
                "Provider policy does not allow this request",
                403,
                "background_not_allowed",
            )
        return resolved

    def refuse_launch(self, source: str) -> None:
        if self.closing or source in self.deleting:
            raise GraphRefused("Extraction is shutting down", 503)
        if self.graph_deletions:
            raise GraphRefused("Graph deletion is in progress", 409, "graph_deleting")
        if self.running(source):
            raise GraphRefused(
                "An extraction run is already in flight for this session", 409
            )

    def track(
        self,
        key: str,
        source: str,
        kind: ExtractionKind,
        title: str,
        phase: ExtractionPhase,
        part: ExtractionPart | None = None,
    ) -> RunningExtraction:
        self.last_started_at = max(int(time.time() * 1000), self.last_started_at + 1)
        run = RunningExtraction(
            id=key,
            session_id=source,
            kind=kind,
            title=title,
            part=part,
            phase=phase,
            started_at=self.last_started_at,
        )
        self.runs[key] = run
        return run

    def launch(
        self, source: str, body: Callable[[], Awaitable[EmissionStats]]
    ) -> asyncio.Task[EmissionStats]:
        async def run() -> EmissionStats:
            try:
                return await body()
            finally:
                self.tasks.pop(source, None)
                self.changed()

        self.refuse_launch(source)
        task = asyncio.create_task(run())
        self.tasks[source] = task

        def cleanup(finished: asyncio.Task[EmissionStats]) -> None:
            if self.tasks.get(source) is finished:
                self.tasks.pop(source, None)
                self.runs.pop(source, None)
                self.changed()

        task.add_done_callback(cleanup)
        self.changed()
        return task

    async def start(
        self, session_id: str, purpose: RequestPurpose = "foreground"
    ) -> asyncio.Task[EmissionStats] | None:
        if self.running(session_id):
            raise GraphRefused(
                "An extraction run is already in flight for this session", 409
            )
        session = await self.sessions_store.get(session_id)
        if session is None:
            raise GraphRefused("Not found", 404)
        if session.kind not in ("teach", "code"):
            raise GraphRefused(
                f"{session.kind.capitalize()} sessions do not run graph extraction", 400
            )
        self.refuse_launch(session_id)
        self.track(session_id, session_id, "chat", session.title, "queued")

        async def prepare() -> SessionCoverage | None:
            """The current coverage, once the roles are ready if anything is uncovered; None once deleted."""
            current = await self.sessions_store.get(session_id)
            cov = None if current is None else await self.coverage_for(current)
            if cov is None or cov.uncovered_count == 0:
                return cov
            await self.ready(purpose)
            current = await self.sessions_store.get(session_id)
            return None if current is None else await self.coverage_for(current)

        prep: asyncio.Task[SessionCoverage | None] = asyncio.create_task(prepare())
        self.tasks[session_id] = prep

        def cleanup_prep(finished: asyncio.Task[Any]) -> None:
            if finished.cancelled():
                self.skipped_triggers.discard(session_id)
            if (
                finished.cancelled() or finished.exception() is not None
            ) and self.tasks.get(session_id) is finished:
                self.tasks.pop(session_id, None)
                self.runs.pop(session_id, None)
                self.changed()

        prep.add_done_callback(cleanup_prep)
        self.changed()
        handed_off = False
        try:
            try:
                cov = await prep
            except asyncio.CancelledError:
                if (caller := asyncio.current_task()) and caller.cancelling():
                    raise
                return None
            if cov is None or self.closing or session_id in self.deleting:
                return None
            self.failure_reasons.pop(session_id, None)
            if cov.uncovered_count == 0:
                return None
            self.tasks.pop(session_id, None)
            task = self.launch(
                session_id, lambda: self.run_session(session_id, purpose)
            )
            handed_off = True
            task.add_done_callback(log_failure)
            task.add_done_callback(
                lambda finished: self.recheck_skipped(session_id, finished)
            )
            return task
        finally:
            if not handed_off:
                if self.tasks.get(session_id) is prep:
                    self.tasks.pop(session_id, None)
                self.runs.pop(session_id, None)
                self.changed()
                if prep.done() and not prep.cancelled() and prep.exception():
                    self.recheck_deferred(session_id)

    async def extract_remaining(self, session_id: str) -> None:
        """After any run in flight, extract the rest in the background, whatever the chunk size.
        Does nothing with extraction off; raises like `start` when it is refused."""
        while True:
            await self.settled(session_id)
            if not (await self.settings_store.read()).graph.enabled:
                logger.info("Extraction is off; %s was not extracted", session_id)
                return
            try:
                run = await self.start(session_id, "background")
                break
            except GraphRefused:
                if not self.running(session_id):
                    raise
        if run:
            await asyncio.wait([run])

    async def extract_entries(
        self, session_id: str, entry_ids: Collection[str]
    ) -> None:
        """Fold these lesson entries into the graph, after any run already in flight; never retries.
        Raises GraphRefused unless all are covered at the end. Cancelling it stops only its own run."""
        while True:
            failure = await self.settled(session_id)
            session = await self.sessions_store.get(session_id)
            if session is None or not await self.still_uncovered(session_id, entry_ids):
                return
            if failure is not None:
                raise GraphRefused(failure, 409)
            await self.check_ready()
            if not self.running(session_id):
                break
        self.refuse_launch(session_id)
        self.failure_reasons.pop(session_id, None)
        self.track(session_id, session_id, "chat", session.title, "queued")
        run = self.launch(
            session_id, lambda: self.run_session(session_id, "foreground", entry_ids)
        )
        try:
            await asyncio.wait([run])
        finally:
            run.cancel()
        if run.cancelled():
            raise GraphRefused("Extraction was stopped.", 409)
        if error := run.exception():
            raise GraphRefused(format_extraction_error(error), 409)
        if await self.still_uncovered(session_id, entry_ids):
            reason = self.failure_reasons.get(session_id)
            raise GraphRefused(reason or format_extraction_error(None), 409)

    async def settled(self, session_id: str) -> str | None:
        """Wait for the run in flight, and return why its batches failed, if any did."""
        failure = None
        while task := self.tasks.get(session_id):
            await asyncio.wait([task])
            finished = not task.cancelled() and task.exception() is None
            failure = self.failure_reasons.get(session_id) if finished else None
        return failure

    async def check_ready(self) -> None:
        """Raise GraphRefused, with a message for the learner, when extraction cannot run now."""
        try:
            await self.ready("foreground")
        except Exception as error:
            raise GraphRefused(format_extraction_error(error), 409) from error

    async def still_uncovered(
        self, session_id: str, entry_ids: Collection[str]
    ) -> set[str]:
        _, entries = await self.entries_store.coverage_entries(session_id)
        return (await self.uncovered_entries(session_id, entries)) & set(entry_ids)

    def recheck_skipped(
        self, session_id: str, finished: asyncio.Task[EmissionStats]
    ) -> None:
        """A Code turn that arrived during a run gets its threshold checked once when the run settles."""
        if finished.cancelled():
            self.skipped_triggers.discard(session_id)
        else:
            self.recheck_deferred(session_id)

    def recheck_deferred(self, session_id: str) -> None:
        if session_id not in self.skipped_triggers:
            return
        self.skipped_triggers.discard(session_id)
        if self.closing:
            return
        recheck = asyncio.create_task(self.trigger(session_id))
        self.rechecks.add(recheck)
        recheck.add_done_callback(self.rechecks.discard)

    async def trigger(self, session_id: str) -> None:
        session: Session | None = None
        try:
            settings = await self.settings_store.read()
            session = await self.sessions_store.get(session_id)
            if (
                session is not None
                and session.kind == "code"
                and self.running(session_id)
            ):
                self.skipped_triggers.add(session_id)
                return
            if (
                self.closing
                or self.graph_deletions
                or self.running(session_id)
                or session is None
                or session.kind not in ("teach", "code")
                or not settings.graph.enabled
            ):
                return
            cov = await self.coverage_for(session)
            if cov.uncovered_tokens >= settings.graph.extraction_chunk_tokens:
                await self.start(session_id, "background")
        except ResolutionError, GraphRefused:
            logger.info("Automatic extraction skipped for %s", session_id)
        except Exception as error:
            logger.exception("Extraction trigger failed for %s", session_id)
            if session is not None and session_id not in self.failure_reasons:
                self.record_failure(session_id, format_extraction_error(error))

    def record_failure(self, session_id: str, reason: str) -> None:
        self.failure_reasons.pop(session_id, None)
        self.failure_reasons[session_id] = reason
        while len(self.failure_reasons) > MAX_FAILURE_REASONS:
            self.failure_reasons.pop(next(iter(self.failure_reasons)))
        self.changed()

    async def run_session(
        self,
        session_id: str,
        purpose: RequestPurpose,
        entry_ids: Collection[str] | None = None,
    ) -> EmissionStats:
        """Extract the session's uncovered prose, or only that of `entry_ids`."""
        try:
            session = await self.sessions_store.get(session_id)
            if session is None:
                return EmissionStats()
            code = session.kind == "code"
            instructions = await extraction_instructions(
                self.settings_store,
                self.data_dir,
                "extraction/30-code-sessions.md"
                if code
                else "extraction/10-lessons.md",
                self.prompt_edit_lock,
            )
            coverage_rows = await self.graph_store.read_coverage(session_id)
            if code:
                cov, _, _ = await self.code_session_coverage(session_id, coverage_rows)
            else:
                cov, _ = await self.lesson_coverage(session_id, coverage_rows)
            budget = (await self.settings_store.read()).graph.extraction_chunk_tokens
            uncovered = [
                i
                for i in cov.uncovered
                if entry_ids is None or cov.slots[i].message_id in entry_ids
            ]
            batches = batch_runs(cov.slots, uncovered, budget)

            async def extract(
                batch: list[CoverageSlot], part: ExtractionPart | None
            ) -> EmissionStats:
                prose = "\n\n".join(line for slot in batch for line in slot.lines)
                return await self.run_batch(
                    session_id,
                    session.title,
                    f"# {session.title}\n\n{prose}",
                    purpose,
                    instructions,
                    part=part,
                    slots=batch,
                    code=code,
                )

            results = BatchResults()
            try:
                await self.run_batches(
                    session_id, batches, extract, results, format_extraction_error
                )
            finally:
                await self.record_batch_failures(session_id, len(batches), results)
            return results.stats
        except asyncio.CancelledError:
            raise
        except Exception as error:
            if await self.sessions_store.get(session_id) is not None:
                self.record_failure(session_id, format_extraction_error(error))
            raise
        finally:
            self.runs.pop(session_id, None)
            self.changed()

    async def record_batch_failures(
        self, session_id: str, total: int, results: BatchResults
    ) -> None:
        if not results.errors or await self.sessions_store.get(session_id) is None:
            return
        last_error = results.errors[-1]
        self.record_failure(
            session_id,
            f"Partial extraction: {len(results.errors)} of {total} batches failed. {last_error}"
            if results.succeeded
            else last_error,
        )

    async def run_batches[T](
        self,
        source: str,
        batches: list[T],
        run: Callable[[T, ExtractionPart | None], Awaitable[EmissionStats]],
        results: BatchResults,
        format_error: Callable[[Exception], str],
    ) -> None:
        """Run a source's batches in order; a failed batch stays uncovered and the rest still run."""
        for i, batch in enumerate(batches):
            part = ExtractionPart(i=i + 1, n=len(batches)) if len(batches) > 1 else None
            try:
                results.stats.add(await run(batch, part))
                results.succeeded += 1
            except asyncio.CancelledError:
                raise
            except Exception as error:
                logger.exception(
                    "Extraction batch failed for %s; remains uncovered", source
                )
                results.errors.append(format_error(error))

    async def import_notes(
        self,
        file_path: str,
        text: str,
        folder_id: str | None = None,
        *,
        create_folders: bool = True,
    ) -> EmissionStats:
        source = "src_" + sha256(file_path.encode()).hexdigest()[:12]
        if self.running(source):
            raise NotesImportError(
                "busy",
                EmissionStats(),
                "This file is already being imported. Try again when it finishes.",
            )
        return await self.launch(
            source,
            lambda: self.run_notes(
                source, file_path, text, folder_id, create_folders=create_folders
            ),
        )

    async def run_notes(
        self,
        source: str,
        file_path: str,
        text: str,
        folder_id: str | None = None,
        *,
        create_folders: bool = True,
    ) -> EmissionStats:
        instructions = await extraction_instructions(
            self.settings_store,
            self.data_dir,
            "extraction/20-notes.md",
            self.prompt_edit_lock,
        )
        results = BatchResults()
        self.track(source, source, "notes", file_path, "queued")
        self.changed()
        try:
            await self.ready("foreground")
            now = timestamp()
            async with self.graph_store.transaction() as ledger:
                register_import(
                    ledger, file_path, folder_id, create_folders=create_folders
                )
                ledger.sources = [s for s in ledger.sources if s.id != source]
                ledger.sources.append(
                    NotesSource(id=source, file_path=file_path, imported_at=now)
                )
            budget = (await self.settings_store.read()).graph.extraction_chunk_tokens

            async def extract(chunk: str, part: ExtractionPart | None) -> EmissionStats:
                suffix = f" (part {part.i}/{part.n})" if part else ""
                return await self.run_batch(
                    source,
                    file_path,
                    f"SOURCE (the author's personal notes): {file_path}{suffix}\n\n{chunk}",
                    "foreground",
                    instructions,
                    part=part,
                    folded_at=now,
                )

            await self.run_batches(
                source, chunk_notes(text, budget), extract, results, str
            )
            if results.errors:
                raise NotesImportError(
                    "partial" if results.succeeded else "failed",
                    results.stats,
                    "; ".join(results.errors) or "Notes import did not complete",
                )
            return results.stats
        except asyncio.CancelledError as error:
            raise NotesImportError(
                "aborted", results.stats, "Notes import aborted"
            ) from error
        finally:
            self.runs.pop(source, None)
            self.changed()

    async def run_batch(
        self,
        source: str,
        title: str,
        view: str,
        purpose: RequestPurpose,
        instructions: str,
        *,
        part: ExtractionPart | None = None,
        slots: list[CoverageSlot] | None = None,
        folded_at: str | None = None,
        code: bool = False,
    ) -> EmissionStats:
        key = f"{source}#{part.i}" if part else source
        if key != source:
            self.runs.pop(source, None)
        run = self.track(
            key,
            source,
            "chat" if slots is not None else "notes",
            title + (f" · {part.i}/{part.n}" if part else ""),
            "extracting",
            part,
        )
        self.changed()

        def set_phase(phase: ExtractionPhase) -> None:
            run.phase = phase
            self.changed()

        try:
            graph = get_graph(await self.graph_store.read())
            digest = source_digest(graph, source)
            prompt = digest + "\n\n" + view if digest else view
            findings = await self.call_stage(
                run,
                "extractor",
                instructions,
                prompt,
                findings_tool(
                    {n.id for n in graph.nodes},
                    {s.message_id for s in slots} if slots is not None else None,
                    code,
                ),
                purpose,
            )
            set_phase("waiting")
            async with self.audit_lock:
                set_phase("auditing")
                prompt, tools = await prepare_auditor_review(
                    self.graph_store, self.sessions_store, findings
                )
                verdicts = await self.call_stage(
                    run,
                    "auditor",
                    AUDITOR_INSTRUCTIONS,
                    prompt,
                    review_tool(),
                    purpose,
                    tools,
                )
                set_phase("merging")
                now = timestamp()
                coverage = (
                    [
                        CoverageEntry(
                            session_id=source, fp=s.fp, tokens=s.tokens, folded_at=now
                        )
                        for s in slots
                    ]
                    if slots is not None
                    else None
                )
                return await merge_findings(
                    self.graph_store,
                    source,
                    findings,
                    verdicts,
                    folded_at or now,
                    coverage,
                )
        finally:
            self.runs.pop(key, None)
            self.changed()

    async def call_stage(
        self, run, role, instructions, prompt, submit, purpose, tools=None
    ):
        resolved = await self.admitted(role, purpose)
        usage = StageUsage(model=resolved.pick.model, account=resolved.account.id)
        run.usage[role] = usage
        model = UsageModel(
            resolved, self.usage_store, run.session_id, role, self.provider_events
        )

        def on_usage(step: EntryUsage) -> None:
            usage.steps.append(step)
            self.changed()

        async with model:
            return await run_submit_agent(
                resolved,
                model,
                self.admission,
                role,
                instructions,
                prompt,
                submit,
                tools,
                on_usage=on_usage,
            )

    def abort(self, source: str) -> bool:
        task = self.tasks.get(source)
        if task is None:
            return False
        if not task.cancelling():
            task.cancel()
        return True

    @asynccontextmanager
    async def deleting_source(
        self, source: str, timeout: float = 10
    ) -> AsyncGenerator[bool]:
        self.deleting.add(source)
        try:
            if task := self.tasks.get(source):
                self.abort(source)
                done, _ = await asyncio.wait([task], timeout=timeout)
                yield bool(done)
            else:
                yield True
        finally:
            self.deleting.discard(source)

    @contextmanager
    def deleting_graph(self, message: str) -> Iterator[None]:
        """Refuse if any extraction is running and block new launches while deleting."""
        if self.running():
            raise GraphRefused(message, 409, "extraction_running")
        self.graph_deletions += 1
        try:
            yield
        finally:
            self.graph_deletions -= 1

    def forget_failure(self, session_id: str) -> None:
        self.failure_reasons.pop(session_id, None)

    async def close(self) -> None:
        self.closing = True
        tasks = [*self.tasks.values(), *self.rechecks]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
