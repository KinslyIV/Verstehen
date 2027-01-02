import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from verstehen.jobs.contracts import (
    DemoInput,
    DemoResult,
    JobResult,
    PdfInput,
    PdfResult,
    ResearchInput,
    ResearchResult,
    VisualInput,
    VisualResult,
    is_failure,
)
from verstehen.jobs.workers.admission import AdmittedModel, WorkerAdmission
from verstehen.jobs.workers.common import RequestUsage, add_usage, run_cpu
from verstehen.jobs.workers.demo import run_demo_builder
from verstehen.jobs.workers.headless import NO_BROWSER, DemoRunnerProvider
from verstehen.jobs.workers.pdf import run_pdf_reader
from verstehen.jobs.workers.pdf_figure import PdfFigureSource
from verstehen.jobs.workers.pdf_ops import probe_pdf
from verstehen.jobs.workers.research import run_researcher
from verstehen.jobs.workers.search import choose_search
from verstehen.jobs.workers.source_search import find_job_sources
from verstehen.jobs.workers.visual import run_visual_maker
from verstehen.memory import reclaim_pdf_memory
from verstehen.pdf.client import pdf_worker
from verstehen.providers.credentials import CredentialsStore
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import (
    ModelRole,
    ResolutionError,
    ResolvedModel,
    ResolverService,
)
from verstehen.providers.usage import UsageModel
from verstehen.store.database import wait_for_completion
from verstehen.store.jobs import (
    ABORTED as ABORTED,
)
from verstehen.store.jobs import (
    JobDelivery,
    JobKind,
    JobPatch,
    JobRecord,
    JobSource,
    JobsStore,
    JobUsage,
    side_job_question,
)
from verstehen.store.session_files import SessionFilesStore
from verstehen.store.settings import SettingsStore
from verstehen.store.sync import SyncStore
from verstehen.store.usage import UsageStore
from verstehen.teaching.files.access import (
    SourceAccess,
    session_source_access,
    unlinked,
)
from verstehen.teaching.files.read import save_attachment
from verstehen.teaching.files.tools import file_tools
from verstehen.teaching.images import (
    PreparedImage,
    check_learner_image,
    prepare_learner_image,
)
from verstehen.teaching.pdf_figure import check_pdf_page

logger = logging.getLogger(__name__)

KIND_ROLE: dict[JobKind, ModelRole] = {
    "research": "researcher",
    "demo": "demoBuilder",
    "visual": "visualMaker",
    "pdf": "pdfReader",
}
SIDE_ASSESSMENT_ACTIVITY: dict[JobKind, str] = {
    "research": "searching sources",
    "demo": "building demo",
    "visual": "building figure",
    "pdf": "reading PDF",
}
PROGRESS_INTERVAL = 5.0
AbortOutcome = Literal["aborted", "not_found", "not_running", "session_required"]


class MissingJobSource(ValueError):
    def __init__(self, path: str):
        super().__init__(f"Choose a readable replacement for {Path(path).name}.")
        self.path = path


def source_path(job: JobRecord) -> str | None:
    if not isinstance(job.input, dict):
        return None
    if job.kind == "pdf":
        path = job.input.get("path")
        return path.strip() if isinstance(path, str) and path.strip() else None
    if job.kind == "visual":
        pdf = job.input.get("pdf")
        path = job.input.get("image") or (
            pdf.get("path") if isinstance(pdf, dict) else None
        )
        return path if isinstance(path, str) and path.strip() else None
    return None


def failure_result(kind: JobKind, input: object, reason: str) -> JobResult:
    values = input if isinstance(input, dict) else {}
    if kind == "research":
        return ResearchResult(brief=f"Research failed: {reason}")
    if kind == "demo":
        title = values.get("title")
        return DemoResult(
            title=title.strip()
            if isinstance(title, str) and title.strip()
            else "Interactive demo",
            html="",
            notes=f"FAILED: {reason}",
        )
    if kind == "visual":
        return VisualResult(svg="", notes=f"FAILED: {reason}")
    path, question = values.get("path"), values.get("question")
    return PdfResult(
        path=path if isinstance(path, str) else "",
        question=question if isinstance(question, str) else "",
        brief=f"PDF failed: {reason}",
    )


def failure_reason(result: JobResult) -> str:
    if isinstance(result, ResearchResult | PdfResult):
        return result.brief
    return result.notes or "the worker failed"


def refusal_reason(error: ResolutionError) -> str:
    envelope = error.envelope()
    reason = str(envelope["error"])
    return (
        f"{reason} (missing: {', '.join(error.missing)})" if error.missing else reason
    )


class JobRunner:
    """Run owned attempts with fresh role models and notify every linked conversation."""

    def __init__(
        self,
        jobs_store: JobsStore,
        settings_store: SettingsStore,
        resolver_service: ResolverService,
        provider_policy: ProviderPolicy,
        usage_store: UsageStore,
        credentials_store: CredentialsStore,
        admission: WorkerAdmission,
        data_dir: Path,
        demo_runner_provider: DemoRunnerProvider,
        wake_session: Callable[[str], Awaitable[None]],
        notify_changed: Callable[[str], None],
        provider_events: bool = False,
        session_files_store: SessionFilesStore | None = None,
        side_tutoring: Callable[[str], Awaitable[tuple[str, bool]]] | None = None,
        side_output_violation: Callable[[str, str], Awaitable[str | None]]
        | None = None,
    ):
        self.session_files_store = session_files_store
        self.side_tutoring = side_tutoring
        self.side_output_violation = side_output_violation
        self.jobs_store = jobs_store
        self.settings_store = settings_store
        self.resolver_service = resolver_service
        self.provider_policy = provider_policy
        self.usage_store = usage_store
        self.credentials_store = credentials_store
        self.admission = admission
        self.data_dir = data_dir
        self.demo_runner_provider = demo_runner_provider
        self.wake_session = wake_session
        self.notify_changed = notify_changed
        self.provider_events = provider_events
        self.live: dict[str, asyncio.Task[None]] = {}
        self.aborted: set[str] = set()
        self.workers: dict[str, JobRecord] = {}
        self.progress: dict[str, asyncio.Task[None]] = {}
        self.last_progress: dict[str, float] = {}
        self.figures: dict[str, PreparedImage] = {}
        self.images_lock = asyncio.Lock()
        self.closing = False

    @property
    def busy(self) -> bool:
        return bool(self.live)

    def is_live(self, job_id: str) -> bool:
        return job_id in self.live

    def start(self, job_id: str) -> None:
        if self.closing or job_id in self.live:
            return
        task = asyncio.create_task(self.run(job_id))
        self.live[job_id] = task
        task.add_done_callback(lambda done: self.cleanup(job_id, done))

    def cleanup(self, job_id: str, task: asyncio.Task[None]) -> None:
        if self.live.get(job_id) is task:
            self.live.pop(job_id, None)
        self.aborted.discard(job_id)
        self.workers.pop(job_id, None)
        self.last_progress.pop(job_id, None)
        if trailing := self.progress.pop(job_id, None):
            trailing.cancel()

    async def close(self) -> None:
        self.closing = True
        tasks = [*self.live.values(), *self.progress.values()]
        for task in tasks:
            if not task.cancelling():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def abort(self, job_id: str, session_id: str | None = None) -> AbortOutcome:
        if session_id is None and len(await self.jobs_store.sessions(job_id)) > 1:
            return "session_required"
        job = await self.jobs_store.get(job_id, session_id)
        if job is None:
            return "not_found"
        async with self.images_lock:
            landed = await self.jobs_store.cancel(job)
        if not landed:
            return "not_running"
        await self.reconcile(check_sources=True)
        self.notify_changed(job.session_id)
        if not side_job_question(job.tool_call_id):
            await self.wake_session(job.session_id)
        return "aborted"

    async def reconcile(self, check_sources: bool = False) -> None:
        """Stop an execution when its attempt changes or every link goes away."""
        stopped = False
        for job_id, worker in list(self.workers.items()):
            if await self.is_current(worker):
                continue
            if (task := self.live.get(job_id)) is not None and not task.cancelling():
                self.aborted.add(job_id)
                task.cancel()
                stopped = True
        if stopped or check_sources:
            await self.clean_sources()

    async def is_current(self, worker: JobRecord) -> bool:
        current = await self.jobs_store.get(worker.id)
        return (
            current is not None
            and current.status == "running"
            and (current.generation, current.attempt, current.owner_device_id)
            == (worker.generation, worker.attempt, worker.owner_device_id)
        )

    async def changed(self, job_id: str, *, wake: bool = False) -> None:
        for session_id in await self.jobs_store.sessions(job_id):
            self.notify_changed(session_id)
            if wake:
                await self.wake_session(session_id)

    async def run(self, job_id: str) -> None:
        """Run the job to a stored result, or stop quietly when it was aborted."""
        job: JobRecord | None = None
        try:
            job = await self.jobs_store.get(job_id)
            owner = await SyncStore(self.jobs_store.database).device_id()
            if job is None or job.status != "running" or job.owner_device_id != owner:
                return
            self.workers[job_id] = job
            self.last_progress[job_id] = asyncio.get_running_loop().time()
            await self.changed(job_id)
            result = await self.work(job)
            if result is not None:
                await self.finish(job, result)
        except asyncio.CancelledError:
            if job_id not in self.aborted and not self.closing:
                raise
        except Exception as error:
            logger.exception("Job %s crashed", job_id)
            if job is not None:
                await self.finish(
                    job, failure_result(job.kind, job.input, str(error)), str(error)
                )
        finally:
            self.figures.pop(job_id, None)
            if job is not None and job.kind in ("pdf", "visual") and not self.closing:
                await run_cpu(reclaim_pdf_memory)

    async def work(self, job: JobRecord) -> JobResult | None:
        role = KIND_ROLE[job.kind]
        try:
            resolved = await self.resolve_worker(job)
        except ValueError as error:
            return await self.refuse(job, str(error))
        model = AdmittedModel(
            UsageModel(
                resolved,
                self.usage_store,
                job.session_id,
                role,
                self.provider_events,
                job=(job.id, job.attempt),
            ),
            self.admission,
        )
        usage = JobUsage(account_kind=resolved.kind, model=resolved.pick.model)
        await self.save_progress(job, JobPatch(usage=usage))
        await self.changed(job.id)

        side_job = side_job_question(job.tool_call_id) is not None

        async def on_activity(activity: str) -> None:
            if side_job and self.side_tutoring:
                _, assessment_open = await self.side_tutoring(job.session_id)
                if assessment_open:
                    activity = SIDE_ASSESSMENT_ACTIVITY[job.kind]
            if await self.save_progress(job, JobPatch(activity=activity)):
                await self.changed(job.id)

        async def on_usage(request: RequestUsage) -> None:
            add_usage(usage, request)
            await self.save_progress(job, JobPatch(usage=usage.model_copy()))

        callbacks: dict[str, Any] = {
            "on_activity": on_activity,
            "on_usage": on_usage,
            "model_settings": resolved.settings,
        }
        if side_job and self.side_tutoring:
            instructions, _ = await self.side_tutoring(job.session_id)
            callbacks["tutoring_instructions"] = instructions
        async with model:
            match job.kind:
                case "research":
                    settings = await self.settings_store.read()
                    keys = {
                        engine: key
                        for engine, key in self.credentials_store.search_keys().items()
                        if key
                    }
                    result = await run_researcher(
                        ResearchInput.model_validate(job.input),
                        model,
                        search=choose_search(
                            settings.search_engine, resolved.kind, keys
                        ),
                        keys=keys,
                        **callbacks,
                    )
                case "demo":
                    settings = await self.settings_store.read()
                    result = await run_demo_builder(
                        DemoInput.model_validate(job.input),
                        model,
                        runner=self.demo_runner_provider(settings.demo_browser),
                        **callbacks,
                    )
                case "visual":
                    result = await self.run_visual(job, model, resolved, callbacks)
                case "pdf":
                    access = await self.source_access(job)
                    result = await run_pdf_reader(
                        PdfInput.model_validate(job.input),
                        model,
                        access=access,
                        **callbacks,
                    )

        if side_job and self.side_output_violation:
            match result:
                case ResearchResult(brief=brief, sources=sources):
                    output = "\n".join([brief, *(source.title for source in sources)])
                case PdfResult(brief=brief):
                    output = brief
                case VisualResult(notes=notes, svg=svg):
                    output = "\n".join(filter(None, (notes, svg)))
                case DemoResult(notes=notes, html=html, title=title):
                    output = "\n".join(filter(None, (notes, html, title)))
            if violation := await self.side_output_violation(job.session_id, output):
                return await self.refuse(job, violation)
        return result

    async def resolve_worker(self, job: JobRecord) -> ResolvedModel:
        try:
            resolved = await self.resolver_service.resolve(KIND_ROLE[job.kind])
        except ResolutionError as error:
            raise ValueError(refusal_reason(error)) from error
        if not await self.provider_policy.admit("background", resolved.account):
            raise ValueError(
                f"{resolved.account.label} background use is off in this app. "
                "Enable it in Providers to run this work. No API-key fallback was used."
            )
        return resolved

    async def preflight(self, job: JobRecord, source: JobSource | None) -> None:
        settings = await self.settings_store.read()
        if not getattr(settings.tools, job.kind):
            raise ValueError(
                f"{job.kind.capitalize()} is disabled in Tools on this device."
            )
        await self.resolve_worker(job)
        if (
            job.kind == "demo"
            and self.demo_runner_provider(settings.demo_browser) is None
        ):
            raise ValueError(NO_BROWSER)
        await self.check_source(job, source)

    async def check_source(self, job: JobRecord, source: JobSource | None) -> None:
        if not (path := source_path(job)):
            return
        try:
            access = await self.source_access(job, source)
            if job.kind == "pdf":
                await pdf_worker.run(probe_pdf, access.resolve(path))
            else:
                visual = VisualInput.model_validate(job.input)
                if visual.pdf:
                    await pdf_worker.run(check_pdf_page, path, visual.pdf.page, access)
                else:
                    await run_cpu(check_learner_image, path, access)
        except (OSError, ValueError, RuntimeError) as error:
            raise MissingJobSource(path) from error

    async def search_sources(self, job: JobRecord, guidance: str) -> list[str]:
        if not (original := source_path(job)):
            return []
        try:
            resolved = await self.resolver_service.resolve("noteEdit")
        except ResolutionError as error:
            raise ValueError(refusal_reason(error)) from error
        tools = file_tools(
            self.settings_store,
            self.data_dir,
            accepts_images=False,
            session_files_store=self.session_files_store,
            session_id=job.session_id,
        )
        model = AdmittedModel(
            UsageModel(
                resolved,
                self.usage_store,
                job.session_id,
                "noteEdit",
                self.provider_events,
            ),
            self.admission,
        )
        candidates = await find_job_sources(
            model, resolved.settings, tools, Path(original).name, guidance
        )
        matches = []
        for candidate in dict.fromkeys(candidates):
            try:
                await self.check_source(
                    job, JobSource(original=original, replacement=candidate)
                )
            except MissingJobSource:
                continue
            matches.append(candidate)
        return matches

    async def upload_source(self, original: str, data: bytes) -> JobSource:
        root = self.data_dir / "job-sources"
        name = Path(original).name
        if name in ("", ".", ".."):
            raise ValueError("This job has no usable source filename.")
        replacement = root / uuid4().hex / name

        def write() -> None:
            unlinked(root).mkdir(mode=0o700, exist_ok=True)
            unlinked(replacement.parent).mkdir(mode=0o700)
            with replacement.open("xb") as file:
                file.write(data)

        try:
            await run_cpu(write)
        except BaseException:
            await self.remove_upload(str(replacement))
            raise
        return JobSource(original=original, replacement=str(replacement), uploaded=True)

    async def remove_upload(self, path: str) -> bool:
        def remove() -> None:
            target = Path(path)
            root = self.data_dir / "job-sources"
            if (
                target.parent.parent != root
                or UUID(target.parent.name).hex != target.parent.name
            ):
                raise ValueError("Invalid temporary job source path.")
            unlinked(target.parent)
            target.unlink(missing_ok=True)
            if target.parent.exists():
                target.parent.rmdir()

        try:
            await run_cpu(remove)
        except OSError, ValueError:
            logger.exception("Could not remove a temporary job source")
            return False
        return True

    async def clean_sources(self) -> None:
        owner = await SyncStore(self.jobs_store.database).device_id()
        await self.jobs_store.clear_inactive_sources(owner, self.remove_upload)

    async def save_progress(self, job: JobRecord, patch: JobPatch) -> bool:
        """Store worker progress while the job runs; a failed write never stops the worker."""
        try:
            changed = await self.jobs_store.update_running(
                job.id, patch, worker=job, publish=False
            )
            if changed and job.id not in self.progress:
                self.progress[job.id] = asyncio.create_task(self.flush_progress(job))
            return changed
        except Exception:
            logger.exception("Job %s progress write failed", job.id)
            return False

    async def flush_progress(self, job: JobRecord) -> None:
        loop = asyncio.get_running_loop()
        try:
            delay = self.last_progress[job.id] + PROGRESS_INTERVAL - loop.time()
            await asyncio.sleep(max(0, delay))
            self.last_progress[job.id] = loop.time()
            # Release the slot before taking the DB lock so a concurrent write can queue a trail.
            self.progress.pop(job.id, None)
            await self.jobs_store.publish_progress(job)
        except Exception:
            logger.exception("Job %s progress publish failed", job.id)

    async def run_visual(
        self, job: JobRecord, model: AdmittedModel, resolved: ResolvedModel, callbacks
    ) -> VisualResult:
        """Run the maker on the photo or PDF page, saving the annotated picture only if it made a figure."""
        input = VisualInput.model_validate(job.input)
        image: PreparedImage | None = None
        pdf: PdfFigureSource | None = None
        if input.image or input.pdf:
            access = await self.source_access(job)
            if input.image:
                image = await asyncio.to_thread(
                    prepare_learner_image, input.image, access
                )
            if input.pdf:
                pdf = await PdfFigureSource.load(input.pdf.path, input.pdf.page, access)
        result = await run_visual_maker(
            input, model, learner_image=image, pdf=pdf, **callbacks
        )
        annotated: PreparedImage | None = image
        if pdf and result.image:
            annotated = pdf.image_for(result.image.snapshot_id)
        if annotated and result.svg:
            self.figures[job.id] = annotated
        if result.image and (path := source_path(job)):
            result.image.path = path
        return result

    async def source_access(
        self, job: JobRecord, source: JobSource | None = None
    ) -> SourceAccess:
        access = await session_source_access(
            self.settings_store,
            self.session_files_store,
            job.session_id,
            self.data_dir,
        )
        source = source or await self.jobs_store.source(job.id)
        if source:
            replacement = (
                Path(source.replacement)
                if source.uploaded
                else access.resolve(source.replacement)
            )
            access.source_override = (source.original, replacement, source.uploaded)
        return access

    async def refuse(self, job: JobRecord, reason: str) -> JobResult:
        await self.save_progress(job, JobPatch(error=reason))
        return failure_result(job.kind, job.input, reason)

    async def finish(
        self, job: JobRecord, result: JobResult, error: str | None = None
    ) -> None:
        failed = is_failure(job.kind, result)
        patch = JobPatch(
            result=result.model_dump(mode="json"),
            status="error" if failed else "done",
            activity="failed" if failed else "finished",
            delivery=None
            if side_job_question(job.tool_call_id)
            else JobDelivery(kind="result", status="pending"),
        )
        if failed:
            patch.error = error or failure_reason(result)
        figure = None if failed else self.figures.get(job.id)
        async with self.images_lock:
            publish = asyncio.ensure_future(self.publish(job, patch, figure))
            cancelled = await wait_for_completion(publish)
        if cancelled:
            raise asyncio.CancelledError
        if not publish.result():
            return
        await self.clean_sources()
        self.workers.pop(job.id, None)
        await self.changed(job.id, wake=side_job_question(job.tool_call_id) is None)

    async def publish(
        self, job: JobRecord, patch: JobPatch, figure: PreparedImage | None
    ) -> bool:
        """Save the figure if the job is still running, then store the patch; abort waits for this."""
        if figure and await self.is_current(job):
            await asyncio.to_thread(
                save_attachment, figure.data, figure.extension, self.data_dir
            )
        return await self.jobs_store.update_running(job.id, patch, worker=job)
