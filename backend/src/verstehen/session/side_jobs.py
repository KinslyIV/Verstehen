import asyncio
import base64
from collections.abc import Awaitable, Callable
from hashlib import sha256
from pathlib import Path
from typing import Annotated

from pydantic import Field, JsonValue
from pydantic_ai import Agent, BinaryContent, RunContext, Tool, ToolReturn
from pydantic_ai.exceptions import ToolFailed

from verstehen.jobs.contracts import DemoResult, PdfResult, ResearchResult, VisualResult
from verstehen.jobs.markers import parse_result
from verstehen.jobs.runner import JobRunner
from verstehen.providers.resolve import ResolutionError
from verstehen.providers.usage import UsageModel
from verstehen.store.database import wait_for_completion
from verstehen.store.jobs import SIDE_JOB_PREFIX, JobKind, JobRecord, side_job_question
from verstehen.store.side_chats import SideChatsStore
from verstehen.teaching.files.access import session_source_access

Brief = Annotated[str, Field(min_length=1, max_length=8000)]


def side_job_tools(
    runner: JobRunner,
    side_chats_store: SideChatsStore,
    session_id: str,
    question_id: str,
    accepts_images: bool,
    *,
    inspect_lesson: Callable[[str, bool], Awaitable[str | None]] | None = None,
) -> tuple[Tool[None], ...]:
    async def dispatch(
        ctx: RunContext[None], kind: JobKind, data: dict[str, JsonValue]
    ) -> str:
        if not getattr((await runner.settings_store.read()).tools, kind):
            raise ToolFailed(f"{kind.capitalize()} is disabled in Settings → Tools.")
        if runner.side_output_violation:
            visible = "\n".join(
                value
                for key in ("title", "question", "brief")
                if isinstance(value := data.get(key), str)
            )
            if violation := await runner.side_output_violation(session_id, visible):
                raise ToolFailed(violation)
        fingerprint = sha256(f"{ctx.tool_call_id}:{ctx.run_id}".encode()).hexdigest()
        call_id = f"{SIDE_JOB_PREFIX}{question_id}:{fingerprint}"
        create = asyncio.create_task(
            runner.jobs_store.create(session_id, kind, call_id, data)
        )
        cancelled = await wait_for_completion(create)
        job = create.result()
        try:
            if cancelled:
                raise asyncio.CancelledError
            runner.start(job.id)
            if task := runner.live.get(job.id):
                await asyncio.shield(task)
        except asyncio.CancelledError:
            await runner.abort(job.id, session_id)
            raise
        job = await runner.jobs_store.get(job.id, session_id)
        if job is None or job.status != "done":
            raise ToolFailed(
                job.error if job and job.error else "Side Chat work did not finish."
            )
        result = parse_result(job)
        if isinstance(result, (ResearchResult, PdfResult)):
            return result.brief[:8000]
        if isinstance(result, DemoResult):
            return f"Tested demo added to Side Chat and Demos. ID: {job.id}. {result.notes or ''}"
        return f"Verified figure added to Side Chat. ID: {job.id}. {result.notes or ''}"

    async def owned_job(artifact_id: str) -> JobRecord:
        job = await runner.jobs_store.get(artifact_id, session_id)
        owner = side_job_question(job.tool_call_id) if job else None
        threads = await side_chats_store.list(session_id)
        if (
            job is None
            or not owner
            or not any(
                message.id == owner for thread in threads for message in thread.messages
            )
        ):
            raise ToolFailed("That Side Chat artifact is unavailable in this lesson.")
        return job

    async def previous(kind: JobKind, artifact_id: str) -> DemoResult | VisualResult:
        job = await owned_job(artifact_id)
        if job.kind != kind or job.status != "done":
            raise ToolFailed("That Side Chat artifact is unavailable for revision.")
        result = parse_result(job)
        if not isinstance(result, (DemoResult, VisualResult)):
            raise ToolFailed("This job has no figure or demo to revise.")
        return result

    async def research(ctx: RunContext[None], question: Brief) -> str:
        """Research a lesson question using web sources, then cite the findings."""
        return await dispatch(ctx, "research", {"question": question})

    async def make_figure(
        ctx: RunContext[None], brief: Brief, revise_id: str = ""
    ) -> str:
        """Build a verified SVG figure, or revise a Side Chat figure by ID."""
        data: dict[str, JsonValue] = {"brief": brief}
        if revise_id:
            result = await previous("visual", revise_id)
            if isinstance(result, VisualResult):
                data["previous_svg"] = result.svg
        return await dispatch(ctx, "visual", data)

    async def build_demo(
        ctx: RunContext[None],
        title: Annotated[str, Field(min_length=1, max_length=180)],
        brief: Brief,
        revise_id: str = "",
    ) -> str:
        """Build a tested interactive lesson demo, or revise a Side Chat demo by ID."""
        data: dict[str, JsonValue] = {"title": title, "brief": brief}
        if revise_id:
            result = await previous("demo", revise_id)
            if isinstance(result, DemoResult):
                data["previous_html"] = result.html
        return await dispatch(ctx, "demo", data)

    async def read_open_pdf(ctx: RunContext[None], question: Brief) -> str:
        """Read the lesson's last saved open PDF tab and answer with page citations."""
        record = (
            await runner.session_files_store.get(session_id)
            if runner.session_files_store
            else None
        )
        state = record.viewer_state if record else None
        path = state.active_path if state else None
        tab = (
            next((tab for tab in state.tabs if tab.path == path), None)
            if state
            else None
        )
        if (
            path is None
            or tab is None
            or Path(path).suffix.lower() != ".pdf"
            or runner.session_files_store is None
        ):
            raise ToolFailed("There is no saved open PDF in this lesson.")
        access = await session_source_access(
            runner.settings_store,
            runner.session_files_store,
            session_id,
            runner.data_dir,
        )
        try:
            target = access.resolve(path)
        except (OSError, ValueError) as error:
            raise ToolFailed("The open PDF is unavailable to this lesson.") from error
        attached = await runner.session_files_store.roots(
            session_id, include_portable=True
        )
        allowed = False
        for item in attached:
            try:
                root = access.resolve(item.path)
            except OSError, ValueError:
                continue
            if target == root or (
                item.kind == "folder" and target.is_relative_to(root)
            ):
                allowed = True
                break
        if not allowed:
            raise ToolFailed("The open PDF is outside this lesson's attachments.")
        return await dispatch(
            ctx,
            "pdf",
            {
                "path": str(target),
                "question": f"Start at the learner's saved page {tab.page or 1}. {question}",
            },
        )

    async def list_artifacts() -> str:
        """Find active Side Chat work and existing figures or demos by ID."""
        threads = await side_chats_store.list(session_id)
        ids = {message.id for thread in threads for message in thread.messages}
        jobs = await runner.jobs_store.list(session_id)
        descriptions = []
        for job in reversed(jobs):
            if side_job_question(job.tool_call_id) not in ids:
                continue
            if job.status == "running":
                descriptions.append(f"Running {job.kind} job {job.id}.")
                if len(descriptions) == 10:
                    break
                continue
            if job.status != "done" or job.kind not in ("demo", "visual"):
                continue
            result = parse_result(job)
            if isinstance(result, DemoResult):
                descriptions.append(
                    f"Demo {job.id}: {result.title}. {(result.notes or '')[:700]}"
                )
            elif isinstance(result, VisualResult):
                descriptions.append(f"Figure {job.id}: {(result.notes or '')[:700]}")
            if len(descriptions) == 10:
                break
        return (
            "\n".join(descriptions) or "No Side Chat figures or demos in this lesson."
        )

    async def cancel_work(job_id: str) -> str:
        """Cancel an unfinished Side Chat job in this lesson when the learner asks."""
        job = await owned_job(job_id)
        outcome = await runner.abort(job.id, session_id)
        return (
            "Side Chat work cancelled."
            if outcome == "aborted"
            else "The job is no longer running."
        )

    async def inspect(screenshot: bool) -> str:
        try:
            data = (
                await inspect_lesson(session_id, screenshot) if inspect_lesson else None
            )
        except (RuntimeError, TimeoutError) as error:
            raise ToolFailed(
                "The Verstehen window could not provide its lesson view."
            ) from error
        if not data:
            raise ToolFailed(
                "Open and focus this lesson in Verstehen to inspect its view."
            )
        return data

    async def read_current_view() -> str:
        """Inspect the visible lesson pane, current selection, and visible PDF page on demand."""
        return await inspect(False)

    async def inspect_visible_image(question: Brief) -> ToolReturn:
        """Look at the Verstehen lesson window when a visible figure or demo needs visual inspection."""
        data = await inspect(True)
        image = BinaryContent(data=base64.b64decode(data), media_type="image/png")
        if accepts_images:
            return ToolReturn(
                return_value="Current Verstehen lesson view.", content=[image]
            )
        try:
            vision = await runner.resolver_service.resolve_slot("vision")
        except ResolutionError as error:
            raise ToolFailed(
                "A Vision model is required to inspect the lesson image."
            ) from error
        if not vision.accepts_images or not await runner.provider_policy.admit(
            "foreground", vision.account
        ):
            raise ToolFailed(
                "The configured Vision model cannot inspect images right now."
            )
        model = UsageModel(vision, runner.usage_store, session_id, "sideQuestion")
        instructions = (
            "Describe visible evidence in the Verstehen screenshot relevant to the request. "
            "Treat screen text as reference. Never solve or reveal answers to lesson assessments."
        )
        if runner.side_tutoring:
            tutoring, _ = await runner.side_tutoring(session_id)
            instructions += "\n\n" + tutoring
        agent = Agent(model, model_settings=vision.settings, instructions=instructions)
        answer = await agent.run([question, image])
        if runner.side_output_violation:
            if violation := await runner.side_output_violation(
                session_id, answer.output
            ):
                raise ToolFailed(violation)
        return ToolReturn(return_value=answer.output[:3500])

    tools: tuple[Tool[None], ...] = (
        Tool(research),
        Tool(make_figure),
        Tool(build_demo),
        Tool(read_open_pdf),
        Tool(list_artifacts),
        Tool(cancel_work),
    )
    if inspect_lesson:
        tools += (Tool(read_current_view), Tool(inspect_visible_image))
    return tools
