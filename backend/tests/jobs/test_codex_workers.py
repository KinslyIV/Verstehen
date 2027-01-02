import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from backend.tests.jobs.test_jobs import BRIEF, research_call, stack, start_turn
from backend.tests.jobs.test_workers import SVG, make_pdf, source_access
from verstehen.jobs.contracts import DemoInput, PdfInput, ResearchInput, VisualInput
from verstehen.jobs.workers.admission import AdmittedModel, WorkerAdmission
from verstehen.jobs.workers.demo import run_demo_builder
from verstehen.jobs.workers.headless import DemoRunResult
from verstehen.jobs.workers.pdf import run_pdf_reader
from verstehen.jobs.workers.research import run_researcher
from verstehen.jobs.workers.visual import run_visual_maker
from verstehen.providers.fake import FakeAccountAdapter
from verstehen.store.database import open_database
from verstehen.store.migrate import migrate
from verstehen.store.settings import Settings, SettingsStore


def call(name: str, call_id: str, **args) -> dict:
    return {"calls": [{"id": call_id, "name": name, "args": args}]}


@asynccontextmanager
async def worker_model(tmp_path: Path, fake_codex, limit: int = 8):
    """A Codex model behind the worker request gate, entered as `JobRunner` does."""
    async with fake_codex.model() as model, open_database(tmp_path / "db") as database:
        await migrate(database)
        settings_store = SettingsStore(database)
        await settings_store.write(Settings(worker_request_concurrency=limit))
        admission = WorkerAdmission(settings_store)
        async with AdmittedModel(model, admission) as admitted:
            yield admitted
        assert not model.client.current.threads
        assert admission.active == 0


def run_worker(tmp_path: Path, fake_codex, work):
    async def scenario():
        async with worker_model(tmp_path, fake_codex) as model:
            return await asyncio.wait_for(work(model), 20)

    return asyncio.run(scenario())


def test_the_researcher_uses_codex_web_search(tmp_path: Path, fake_codex):
    fake_codex.script(
        {"item": "webSearch", "raw_items": [{"type": "web_search_call"}], "text": BRIEF}
    )
    result = run_worker(
        tmp_path,
        fake_codex,
        lambda model: run_researcher(
            ResearchInput(question="Why?"), model, search="native"
        ),
    )
    assert result.sources[0].url == "https://example.com/doc"
    request = fake_codex.model_requests()[0]
    assert request["web_search"] == "live"
    assert "web_search" not in request["tools"]


def test_the_demo_builder_runs_its_tools_on_one_thread(tmp_path: Path, fake_codex):
    fake_codex.script(
        call("write_demo", "a", html="<p>good</p>"),
        call("run_demo", "b"),
        {"text": "It works."},
    )

    async def runner(
        html: str,
        probe: str | None = None,
        sandboxed: bool = False,
        screenshot: bool = False,
    ) -> DemoRunResult:
        return DemoRunResult(ok=True)

    result = run_worker(
        tmp_path,
        fake_codex,
        lambda model: run_demo_builder(
            DemoInput(title="Demo", brief="x"), model, runner=runner
        ),
    )
    assert result.html == "<p>good</p>"
    assert len(fake_codex.requests("thread/start")) == 1


def test_the_visual_maker_is_shown_its_rendered_picture(tmp_path: Path, fake_codex):
    fake_codex.script(
        call("write_svg", "a", svg=SVG), call("render_svg", "b"), {"text": "A circle."}
    )
    result = run_worker(
        tmp_path,
        fake_codex,
        lambda model: run_visual_maker(VisualInput(brief="circle"), model),
    )
    assert result.svg == SVG
    assert "input_image" in str(fake_codex.model_requests()[-1]["items"])


def test_the_pdf_reader_is_shown_rendered_pages(tmp_path: Path, fake_codex):
    path = make_pdf(tmp_path / "document.pdf")
    fake_codex.script(
        call("pdf_render", "a", pages="1"),
        {"text": "Answer (p. 1).\nPages consulted: 1"},
    )
    result = run_worker(
        tmp_path,
        fake_codex,
        lambda model: run_pdf_reader(
            PdfInput(path=str(path), question="q"),
            model,
            access=source_access(tmp_path),
        ),
    )
    assert result.pages_read == [1]
    assert "input_image" in str(fake_codex.model_requests()[-1]["items"])


def test_cancelling_workers_frees_their_slot_and_stops_codex(
    tmp_path: Path, fake_codex
):
    fake_codex.script({"hang": True}, {"text": BRIEF})

    async def scenario():
        async with worker_model(tmp_path, fake_codex, limit=1) as model:

            def research():
                work = run_researcher(ResearchInput(question="q"), model)
                return asyncio.create_task(work)

            running = research()
            async with asyncio.timeout(5):
                while not fake_codex.model_requests():
                    await asyncio.sleep(0.01)
            waiting = research()
            await asyncio.sleep(0.05)
            assert len(fake_codex.model_requests()) == 1
            for task in (waiting, running):
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            result = await asyncio.wait_for(research(), 10)
            assert result.sources

    asyncio.run(scenario())
    assert len(fake_codex.requests("turn/interrupt")) == 1


def test_a_lesson_and_its_research_job_run_on_separate_codex_threads(
    tmp_path: Path, fake_codex
):
    fake_codex.script(
        {"when": "Research question", "text": BRIEF},
        call("research", "r1", **research_call()["arguments"]),
        {"text": "Meanwhile."},
        {"text": "The research says so."},
    )

    async def scenario():
        async with fake_codex.model() as model, stack(tmp_path, []) as s:
            adapter = s.turn.resolver_service.accounts_service.adapters[0]
            assert isinstance(adapter, FakeAccountAdapter)
            adapter.models_by_id["fake"] = model
            await start_turn(s)
            await s.idle()
            (job,) = await s.jobs.list(s.session_id)
            assert job.status == "done"
            assert list(model.pool.conversations) == [s.session_id]
            assert len(model.client.current.threads) == 1

    asyncio.run(scenario())
