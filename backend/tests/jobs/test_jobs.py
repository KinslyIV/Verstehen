import asyncio
import json
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.wrapper import WrapperModel

from backend.tests.teaching.test_questions import ANSWER
from backend.tests.teaching.test_teaching_flow import probe_assessment
from verstehen.graph.extraction_service import ExtractionService
from verstehen.jobs.contracts import (
    PdfResult,
    ResearchResult,
    VisualResult,
    abort_text,
    steer_text,
)
from verstehen.jobs.markers import marker_id
from verstehen.jobs.runner import JobRunner
from verstehen.jobs.workers.admission import AdmittedModel, WorkerAdmission
from verstehen.providers.accounts import AccountsService
from verstehen.providers.credentials import CredentialsStore
from verstehen.providers.fake import FakeAccountAdapter, fake_model, script_role
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import ResolverService
from verstehen.session.cause import is_background_cause
from verstehen.session.events import Notifications
from verstehen.session.jobs import JobService
from verstehen.session.projection import to_llm_messages
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry
from verstehen.session.sessions import SessionService
from verstehen.session.titles import TitleService
from verstehen.session.turns import TurnInput, TurnService, TurnState
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.code_sessions import CodeAgentConversationsStore
from verstehen.store.database import Database, open_database
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    Entry,
    MarkerEntry,
    TextPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.graph import GraphStore
from verstehen.store.jobs import (
    SIDE_JOB_PREFIX,
    JobDelivery,
    JobPatch,
    JobRecord,
    JobsStore,
)
from verstehen.store.migrate import migrate
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import Settings, SettingsStore, ToolSettings
from verstehen.store.side_chats import (
    SideAnchor,
    SideChatsStore,
    SideExchange,
    SideThread,
)
from verstehen.store.usage import UsageStore
from verstehen.teaching.compaction import compaction_cut_index, serialize_for_summary
from verstehen.teaching.job_tools import ACKNOWLEDGEMENTS, JobDispatcher, job_tools

BRIEF = (
    "## Summary\nAnswer.\n\n## Findings\n1. **F** — x. [Doc](https://example.com/doc)"
)
HANDOFF = MarkerEntry(marker_type="probe-handoff", content="handoff")


def teacher(**reply) -> dict:
    return {"role": "teacher", **reply}


def worker(role: str = "researcher", **reply) -> dict:
    return {"role": role, "text": BRIEF, **reply}


def research_call(call_id: str = "r1") -> dict:
    return {
        "name": "research",
        "id": call_id,
        "arguments": {"question": "Why?", "context": "Lesson"},
    }


class Recorder(WrapperModel):
    """Keep the messages of every request, by model role."""

    def __init__(self, wrapped):
        super().__init__(wrapped)
        self.calls: list[tuple[str, list[ModelMessage]]] = []
        self.recorded_settings: list[tuple[str, dict | None]] = []

    async def request(self, messages, model_settings, model_request_parameters):
        self.calls.append((script_role.get(), list(messages)))
        self.recorded_settings.append(
            (script_role.get(), dict(model_settings) if model_settings else None)
        )
        return await super().request(messages, model_settings, model_request_parameters)

    @asynccontextmanager
    async def request_stream(
        self, messages, model_settings, model_request_parameters, run_context=None
    ):
        self.calls.append((script_role.get(), list(messages)))
        async with self.wrapped.request_stream(
            messages, model_settings, model_request_parameters, run_context
        ) as stream:
            yield stream

    def teacher_texts(self, index: int) -> str:
        messages = [m for role, m in self.calls if role == "teacher"][index]
        return "\n".join(
            str(part.content)
            for message in messages
            for part in message.parts
            if isinstance(part, UserPromptPart)
        )


@dataclass
class Stack:
    turn: TurnService
    sessions: SessionService
    session_id: str
    jobs: JobsStore
    runner: JobRunner
    recorder: Recorder
    settings_store: SettingsStore
    runtimes: RuntimeRegistry
    database: Database
    data_dir: Path

    @property
    def runtime(self):
        return self.runtimes.get(self.session_id)

    async def entries(self) -> list[Entry]:
        return await self.turn.entries_store.list(self.session_id)

    async def idle(self) -> None:
        for _ in range(250):
            await asyncio.sleep(0.02)
            if (
                self.runtime.run is None
                and not self.runner.live
                and self.runtime.compaction is None
            ):
                await asyncio.sleep(0.05)
                if self.runtime.run is None and not self.runner.live:
                    return
        raise AssertionError("stack never went idle")


def seed_entries() -> list[Entry]:
    return [
        UserEntry(text="Teach me orbits"),
        *probe_assessment(),
        HANDOFF,
        AssistantEntry(parts=[TextPart(text="Let us begin.")]),
    ]


@asynccontextmanager
async def stack(
    tmp_path: Path,
    replies: list[dict],
    *,
    seed: bool = True,
    threads: list[SideThread] | None = None,
    focused: bool = True,
):
    script = tmp_path / "script.json"
    script.write_text(json.dumps(replies))
    async with open_database(tmp_path / "test.db") as database:
        await migrate(database)
        settings_store = SettingsStore(database)
        adapter = FakeAccountAdapter(script)
        recorder = Recorder(fake_model(script))
        adapter.models_by_id["fake"] = recorder  # pyrefly: ignore
        pick = {"account": "fake", "model": "fake"}
        await settings_store.write(
            Settings.model_validate(
                {"models": {"strong": pick, "cheap": pick, "vision": pick}}
            )
        )
        resolver = ResolverService(settings_store, AccountsService([adapter]))
        policy = ProviderPolicy(settings_store)
        usage_store = UsageStore(database)
        sessions_store = SessionsStore(database)
        notifications = Notifications()
        runtimes = RuntimeRegistry()
        title_service = TitleService(
            resolver, policy, usage_store, sessions_store, notifications
        )
        jobs_store = JobsStore(database)

        async def wake_session(session_id: str) -> None:
            await turn.pump_deliveries(session_id)

        runner = JobRunner(
            jobs_store,
            settings_store,
            resolver,
            policy,
            usage_store,
            CredentialsStore(tmp_path),
            WorkerAdmission(settings_store),
            tmp_path,
            lambda configured: None,
            wake_session,
            lambda session_id: None,
        )
        entries_store = EntriesStore(database)

        async def side_threads(session_id: str) -> list[SideThread]:
            return [thread.model_copy(deep=True) for thread in threads or []]

        graph_store = GraphStore(database)
        extraction_service = ExtractionService(
            graph_store,
            sessions_store,
            EntriesStore(database),
            CodeAgentConversationsStore(database),
            settings_store,
            resolver,
            policy,
            usage_store,
            runner.admission.request,
            lambda: None,
            data_dir=tmp_path,
            prompt_edit_lock=asyncio.Lock(),
        )
        turn = TurnService(
            sessions_store,
            entries_store,
            settings_store,
            tmp_path,
            resolver,
            policy,
            usage_store,
            title_service,
            runtimes,
            notifications,
            runner,
            side_threads,
            extraction_service,
            graph_store,
            asyncio.Lock(),
        )
        sessions = SessionService(
            sessions_store,
            entries_store,
            runtimes,
            notifications,
            resolver,
            jobs_store,
            ArtifactViewsStore(database),
            tmp_path,
            extraction_service,
            graph_store,
            runner.images_lock,
        )
        session = await sessions_store.create("Test")
        if seed:
            await entries_store.append(session.id, seed_entries())
        if focused:
            turn.delivery_service.focus["test"] = (1, session.id)
        try:
            yield Stack(
                turn,
                sessions,
                session.id,
                jobs_store,
                runner,
                recorder,
                settings_store,
                runtimes,
                database,
                tmp_path,
            )
        finally:
            await extraction_service.close()
            await runner.close()
            await runtimes.close()
            await title_service.close()


async def start_turn(s: Stack, text: str = "Go on") -> None:
    result = await s.turn.start(s.session_id, TurnInput(type="text", text=text))
    assert isinstance(result, TurnState)


async def finished_job(
    s: Stack, call_id: str, result: ResearchResult | None = None
) -> JobRecord:
    job = await s.jobs.create(s.session_id, "research", call_id, {"question": "Q"})
    result = result or ResearchResult(brief=BRIEF)
    await s.jobs.update(
        job.id,
        JobPatch(
            status="done",
            result=result.model_dump(mode="json"),
            delivery=JobDelivery(kind="result", status="pending"),
        ),
    )
    return job


def markers(entries: list[Entry]) -> list[MarkerEntry]:
    return [
        e
        for e in entries
        if isinstance(e, MarkerEntry)
        and e.marker_type in ("subagent-steer", "subagent-abort")
    ]


def test_job_tool_returns_acknowledgement_at_once_and_turn_continues(tmp_path: Path):
    async def scenario():
        replies = [
            teacher(tool_calls=[research_call()]),
            teacher(text="Meanwhile, orbits."),
            worker(delay_ms=400),
            teacher(text="The brief is in."),
        ]
        async with stack(tmp_path, replies) as s:
            await start_turn(s)
            run = s.runtime.run
            assert run is not None and run.task is not None
            await asyncio.wait_for(asyncio.shield(run.task), 3)
            entries = await s.entries()
            result = next(
                e
                for e in entries
                if isinstance(e, ToolResultEntry) and e.tool_name == "research"
            )
            job = (await s.jobs.list(s.session_id))[0]
            assert (
                result.text
                == f"Dispatched (job {job.id}). {ACKNOWLEDGEMENTS['research']}"
            )
            assert any(
                isinstance(e, AssistantEntry)
                and e.parts[0].type == "text"
                and e.parts[0].text == "Meanwhile, orbits."
                for e in entries
            )
            assert job.status == "running" or job.result is not None
            await s.idle()

    asyncio.run(scenario())


def test_repeated_tool_call_id_creates_no_second_job(tmp_path: Path):
    async def scenario():
        async with stack(tmp_path, []) as s:
            started = []
            dispatcher = JobDispatcher(
                s.session_id, s.jobs, started.append, s.settings_store, tmp_path
            )
            first = await dispatcher.dispatch("research", "same", {"question": "Q"})
            second = await dispatcher.dispatch("research", "same", {"question": "Q"})
            assert first == second and len(started) == 1
            assert len(await s.jobs.list(s.session_id)) == 1

    asyncio.run(scenario())


def test_switched_off_tool_is_absent_and_prober_has_only_research_and_pdf(
    tmp_path: Path,
):
    async def scenario():
        async with stack(tmp_path, []) as s:
            dispatcher = JobDispatcher(
                s.session_id, s.jobs, lambda job_id: None, s.settings_store, tmp_path
            )

            def names(enabled: ToolSettings, prober: bool = False) -> set[str]:
                return {t.name for t in job_tools(dispatcher, enabled, prober=prober)}

            assert names(ToolSettings()) == {"research", "demo", "visual", "pdf"}
            assert names(ToolSettings(demo=False, pdf=False)) == {"research", "visual"}
            assert names(ToolSettings(), prober=True) == {"research", "pdf"}

    asyncio.run(scenario())


def test_result_status_and_pending_delivery_are_saved_together(tmp_path: Path):
    async def scenario():
        async with stack(tmp_path, [worker(), teacher(text="ok")]) as s:
            seen = []

            async def capture(session_id: str) -> None:
                seen.extend(await s.jobs.list(session_id))

            s.runner.wake_session = capture
            job = await s.jobs.create(s.session_id, "research", "c", {"question": "Q"})
            s.runner.start(job.id)
            await s.idle()
            [saved] = seen
            assert saved.status == "done" and saved.result is not None
            assert saved.delivery == JobDelivery(kind="result", status="pending")
            assert saved.usage is not None and saved.usage.steps == 1

    asyncio.run(scenario())


def test_dispatch_progress_and_terminal_changes_publish_shared_rows(
    tmp_path: Path,
):
    async def job_payloads(s: Stack) -> list[dict]:
        async with s.database.read() as connection:
            async with connection.execute(
                "SELECT payload FROM sync_log WHERE entity = 'job' ORDER BY change_seq"
            ) as cursor:
                return [json.loads(row[0]) for row in await cursor.fetchall()]

    async def scenario():
        async with stack(tmp_path, []) as s:
            job = await s.jobs.create(s.session_id, "research", "c", {"question": "Q"})
            assert await s.jobs.update_running(
                job.id, JobPatch(activity="reading"), worker=job, publish=False
            )
            [dispatch] = await job_payloads(s)
            assert dispatch["id"] == job.id and dispatch["activity"] == "starting"
            await s.jobs.publish_progress(job)
            settled = await finished_job(s, "d")
            assert not await s.jobs.update_running(settled.id, JobPatch(activity="x"))
            saved = await s.jobs.get(settled.id)
            _, progress, second_dispatch, payload = await job_payloads(s)
            assert progress["activity"] == "reading" and progress["revision"] == 1
            assert second_dispatch["status"] == "running"
            assert saved and payload == {
                "id": saved.id,
                "kind": "research",
                "input": {"question": "Q"},
                "status": "done",
                "activity": "starting",
                "result": saved.result,
                "error": None,
                "delivery_kind": "result",
                "usage": None,
                "created_at": saved.created_at.isoformat(),
                "updated_at": saved.updated_at.isoformat(),
                "owner_device_id": saved.owner_device_id,
                "attempt": 1,
                "revision": 1,
                "generation": 0,
            }
            assert [
                job.id for job in await s.jobs.pending_deliveries(s.session_id)
            ] == [settled.id]

    asyncio.run(scenario())


def test_job_exposes_its_model_before_the_first_worker_reply(tmp_path: Path):
    async def scenario():
        async with stack(tmp_path, [worker(delay_ms=500), teacher(text="ok")]) as s:
            job = await s.jobs.create(s.session_id, "research", "c", {"question": "Q"})
            s.runner.start(job.id)
            async with asyncio.timeout(2):
                while True:
                    saved = await s.jobs.get(job.id)
                    assert saved is not None
                    if saved.usage is not None:
                        break
                    await asyncio.sleep(0.01)
            assert saved.status == "running"
            assert saved.usage.account_kind == "fake"
            assert saved.usage.model == "fake"
            assert saved.usage.steps == 0
            await s.idle()

    asyncio.run(scenario())


def test_result_during_running_turn_is_injected_before_next_model_call_and_saved_once(
    tmp_path: Path,
):
    async def scenario():
        replies = [
            teacher(tool_calls=[research_call()]),
            teacher(tool_calls=[{"name": "ls", "arguments": {}}], delay_ms=300),
            worker(),
            teacher(text="Using the brief."),
        ]
        async with stack(tmp_path, replies) as s:
            await start_turn(s)
            await s.idle()
            entries = await s.entries()
            [marker] = markers(entries)
            job = (await s.jobs.list(s.session_id))[0]
            assert marker.entry_id == marker_id(job)
            assert (
                entries[-1].kind == "assistant"
                and entries.index(marker) == len(entries) - 2
            )
            assert BRIEF in s.recorder.teacher_texts(2)
            assert job.delivery == JobDelivery(kind="result", status="delivered")
            assert not s.runtime.delivery.updates

    asyncio.run(scenario())


def test_dispatch_acknowledgement_streams_with_its_response(tmp_path: Path):
    async def scenario():
        replies = [
            teacher(tool_calls=[research_call()]),
            teacher(text="Meanwhile."),
            worker(),
            teacher(text="Using the brief."),
        ]
        async with stack(tmp_path, replies) as s:
            await start_turn(s)
            run = s.runtime.run
            assert run is not None
            await s.idle()
            streamed = [
                result
                for event in run.log
                if event.type == "message_end"
                for result in event.results or []
            ]
            assert len(streamed) == 1
            assert streamed[0].tool_name == "research"
            assert streamed[0].tool_call_id == "r1"
            job = (await s.jobs.list(s.session_id))[0]
            assert streamed[0].text == (
                f"Dispatched (job {job.id}). {ACKNOWLEDGEMENTS['research']}"
            )

    asyncio.run(scenario())


ASK = {"name": "ask_user_question", "id": "ask-1", "arguments": {"question": "Ready?"}}


def ask_answer() -> TurnInput:
    return TurnInput(
        type="answer",
        tool_call_id="ask-1",
        answer=ANSWER.model_copy(update={"kind": "ask", "tool": "ask_user_question"}),
    )


def test_result_while_question_is_pending_waits_and_rides_answer_turn(tmp_path: Path):
    async def scenario():
        replies = [
            teacher(tool_calls=[research_call(), ASK]),
            worker(delay_ms=100),
            teacher(text="Thanks, with the brief."),
        ]
        async with stack(tmp_path, replies) as s:
            await start_turn(s)
            await s.idle()
            await asyncio.sleep(0.3)
            job = (await s.jobs.list(s.session_id))[0]
            assert job.delivery == JobDelivery(kind="result", status="pending")
            assert not markers(await s.entries()) and s.runtime.run is None
            result = await s.turn.start(s.session_id, ask_answer())
            assert isinstance(result, TurnState)
            await s.idle()
            entries = await s.entries()
            [marker] = markers(entries)
            assert isinstance(entries[entries.index(marker) - 1], ToolResultEntry)
            assert BRIEF in s.recorder.teacher_texts(1)
            assert (await s.jobs.get(job.id)).delivery.status == "delivered"  # pyrefly: ignore

    asyncio.run(scenario())


def test_both_failures_reach_the_teacher_on_the_answer_turn(tmp_path: Path):
    async def scenario():
        replies = [
            teacher(tool_calls=[research_call("a"), research_call("b"), ASK]),
            worker(text=None, error="first limit"),
            worker(text=None, error="second limit"),
            teacher(text="Retrying."),
        ]
        async with stack(tmp_path, replies) as s:
            await start_turn(s)
            await s.idle()
            assert not markers(await s.entries())
            await s.turn.start(s.session_id, ask_answer())
            await s.idle()
            prompt = s.recorder.teacher_texts(1)
            assert prompt.count("first limit") == prompt.count("second limit") == 1

    asyncio.run(scenario())


def test_idle_result_starts_wake_turn_with_every_pending_marker(tmp_path: Path):
    async def scenario():
        async with stack(tmp_path, [teacher(text="Both noted.")]) as s:
            await finished_job(s, "a")
            await finished_job(s, "b")
            await s.turn.pump_deliveries(s.session_id)
            await s.idle()
            entries = await s.entries()
            assert len(markers(entries)) == 2
            assert entries[-1].kind == "assistant" and len(entries) == 8
            assert not await s.jobs.pending_deliveries(s.session_id)

    asyncio.run(scenario())


def test_wake_never_starts_during_compaction_dismissal_or_recovery(tmp_path: Path):
    async def scenario():
        async with stack(tmp_path, [teacher(text="unused")]) as s:
            await finished_job(s, "a")
            runtime = s.runtime
            runtime.compaction = asyncio.ensure_future(asyncio.sleep(5))
            await s.turn.delivery_service.restore(s.session_id)
            refused = await s.turn.start(s.session_id, TurnInput(type="steers"))
            assert isinstance(refused, Refused) and refused.status == 409
            await s.turn.pump_deliveries(s.session_id)
            runtime.compaction.cancel()
            runtime.compaction = None
            for details, is_error in (
                ({"dismissed": True}, False),
                ({"question_recovery": True}, True),
            ):
                await s.turn.entries_store.append(
                    s.session_id,
                    [
                        ToolResultEntry(
                            tool_call_id="q",
                            tool_name="probe",
                            text="x",
                            details=details,
                            is_error=is_error,
                        )
                    ],
                )
                await s.turn.pump_deliveries(s.session_id)
            await asyncio.sleep(0.1)
            assert not markers(await s.entries()) and runtime.run is None

    asyncio.run(scenario())


def test_answer_and_wake_collide_and_the_answer_wins_and_carries_the_markers(
    tmp_path: Path,
):
    async def scenario():
        async with stack(
            tmp_path, [teacher(tool_calls=[ASK]), teacher(text="Done.")]
        ) as s:
            await start_turn(s)
            await s.idle()
            await finished_job(s, "a")
            await asyncio.gather(
                s.turn.start(s.session_id, ask_answer()),
                s.turn.pump_deliveries(s.session_id),
            )
            await s.idle()
            entries = await s.entries()
            assert [e.kind for e in entries[-3:]] == [
                "tool_result",
                "marker",
                "assistant",
            ]
            assert len(markers(entries)) == 1
            assert not any(
                isinstance(e, AssistantEntry) and e.stop_reason == "error"
                for e in entries
            )

    asyncio.run(scenario())


def test_background_refusal_leaves_result_pending_and_injects_nothing(tmp_path: Path):
    async def scenario():
        replies = [
            teacher(tool_calls=[research_call()]),
            teacher(tool_calls=[{"name": "ls", "arguments": {}}], delay_ms=300),
            worker(),
            teacher(text="Without the brief."),
            teacher(text="Now with it."),
        ]
        async with stack(tmp_path, replies) as s:
            original = s.turn.provider_policy.admit

            async def admit(purpose, account):
                return purpose == "foreground"

            s.turn.provider_policy.admit = admit
            await start_turn(s)
            await s.idle()
            job = (await s.jobs.list(s.session_id))[0]
            assert not markers(await s.entries())
            assert job.delivery == JobDelivery(kind="result", status="pending")
            assert "background use is off" in job.error  # pyrefly: ignore
            s.turn.provider_policy.admit = original
            await s.turn.pump_deliveries(s.session_id)
            await s.idle()
            assert len(markers(await s.entries())) == 1
            assert (await s.jobs.get(job.id)).delivery.status == "delivered"  # pyrefly: ignore

    asyncio.run(scenario())


def test_delivery_is_derived_from_the_saved_marker(
    tmp_path: Path,
):
    async def scenario():
        async with stack(tmp_path, []) as s:
            job = await finished_job(s, "a")
            await s.turn.delivery_service.restore(s.session_id)
            [pending] = s.runtime.delivery.pending_markers()
            assert (await s.jobs.get(job.id)).delivery.status == "pending"  # pyrefly: ignore
            await s.turn.entries_store.append(s.session_id, [pending])
            assert (await s.jobs.get(job.id)).delivery.status == "delivered"  # pyrefly: ignore

    asyncio.run(scenario())


def test_abort_delivers_abort_marker_and_a_finished_job_cannot_be_aborted(
    tmp_path: Path,
):
    async def scenario():
        replies = [worker(delay_ms=2000), teacher(text="Noted the abort.")]
        async with stack(tmp_path, replies) as s:
            job = await s.jobs.create(s.session_id, "research", "c", {"question": "Q"})
            s.runner.start(job.id)
            await asyncio.sleep(0.1)
            assert await s.runner.abort(job.id) == "aborted"
            await s.idle()
            saved = await s.jobs.get(job.id)
            assert (
                saved
                and saved.error == "Aborted by learner"
                and saved.status == "error"
            )
            [marker] = markers(await s.entries())
            assert marker.marker_type == "subagent-abort"
            assert marker.content == abort_text("research")
            assert await s.runner.abort(job.id) == "not_running"
            done = await finished_job(s, "d")
            assert await s.runner.abort(done.id) == "not_running"
            assert await s.runner.abort("missing") == "not_found"

    asyncio.run(scenario())


def test_worker_failure_still_delivers_its_failure_text(tmp_path: Path):
    async def scenario():
        replies = [worker(text=None, error="boom"), teacher(text="Understood.")]
        async with stack(tmp_path, replies) as s:
            job = await s.jobs.create(s.session_id, "research", "c", {"question": "Q"})
            s.runner.start(job.id)
            await s.idle()
            [marker] = markers(await s.entries())
            failure = ResearchResult(brief="Research failed: boom")
            assert marker.content == steer_text("research", failure)
            saved = await s.jobs.get(job.id)
            assert saved and saved.status == "error"

    asyncio.run(scenario())


def test_recovery_requeues_pending_deliveries_and_reruns_orphans_at_most_every_30_seconds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        replies = [teacher(text="Got it."), worker(), teacher(text="Second.")]
        async with stack(tmp_path, replies) as s:
            service = JobService(
                s.turn.sessions_store,
                s.jobs,
                s.runner,
                s.runtimes,
                s.turn.delivery_service,
            )
            clock = [1000.0]
            monkeypatch.setattr(
                "verstehen.session.jobs.time",
                SimpleNamespace(monotonic=lambda: clock[0]),
            )
            pending = await finished_job(s, "a")
            result = await service.list(s.session_id)
            assert not isinstance(result, Refused) and len(result.jobs) == 1
            await s.idle()
            assert (await s.jobs.get(pending.id)).delivery.status == "delivered"  # pyrefly: ignore
            orphan = await s.jobs.create(
                s.session_id, "research", "b", {"question": "Q"}
            )
            clock[0] += 10
            await service.list(s.session_id)
            assert not s.runner.is_live(orphan.id)
            clock[0] += 30
            await service.list(s.session_id)
            assert s.runner.is_live(orphan.id)
            await s.idle()

    asyncio.run(scenario())


def test_composer_steer_is_injected_at_the_next_model_request_and_refused_without_a_turn(
    tmp_path: Path,
):
    async def scenario():
        replies = [
            teacher(tool_calls=[{"name": "ls", "arguments": {}}], delay_ms=300),
            teacher(text="Heard you."),
        ]
        async with stack(tmp_path, replies) as s:
            refused = await s.turn.delivery_service.steer(s.session_id, "s1", "hi")
            assert isinstance(refused, Refused) and refused.status == 409
            await start_turn(s)
            await asyncio.sleep(0.1)
            assert (
                await s.turn.delivery_service.steer(s.session_id, "s1", "Wait!") is None
            )
            await s.idle()
            entries = await s.entries()
            steer = next(e for e in entries if e.entry_id == "s1")
            assert isinstance(steer, UserEntry) and steer.text == "Wait!"
            assert "Wait!" in s.recorder.teacher_texts(1)

    asyncio.run(scenario())


def test_stranded_composer_steer_rides_the_next_run(tmp_path: Path):
    async def scenario():
        replies = [teacher(text="One.", delay_ms=150), teacher(text="Two.")]
        async with stack(tmp_path, replies) as s:
            await start_turn(s)
            await asyncio.sleep(0.05)
            await s.turn.delivery_service.steer(s.session_id, "s1", "Late")
            await s.idle()
            assert not any(e.entry_id == "s1" for e in await s.entries())
            await start_turn(s, "Next")
            await s.idle()
            entries = await s.entries()
            assert [e.entry_id for e in entries[-3:-1]][1] == "s1"
            assert "Late" in s.recorder.teacher_texts(1)

    asyncio.run(scenario())


def test_delete_unlinks_running_jobs_and_removes_unreferenced_images(
    tmp_path: Path,
):
    async def scenario():
        async with stack(tmp_path, []) as s:
            images = tmp_path / "images"
            images.mkdir()
            mine, shared = "a" * 64, "b" * 64
            for image_hash in (mine, shared):
                (images / f"{image_hash}.png").write_bytes(b"x")
            running = await s.jobs.create(s.session_id, "visual", "v", {"brief": "B"})
            active = await s.jobs.create(
                s.session_id, "visual", "still-running", {"brief": "B"}
            )
            visual = {"svg": "<svg/>", "image": {"path": "p", "snapshot_id": mine}}
            await s.jobs.update(running.id, JobPatch(status="done", result=visual))
            other = await s.turn.sessions_store.create("Other")
            await s.turn.entries_store.append(
                other.id,
                [
                    ToolResultEntry(
                        tool_call_id="t",
                        tool_name="show_image",
                        text="x",
                        details={"sha256": shared},
                    )
                ],
            )
            await s.turn.entries_store.append(
                s.session_id,
                [
                    ToolResultEntry(
                        tool_call_id="u",
                        tool_name="show_image",
                        text="x",
                        details={"sha256": shared},
                    )
                ],
            )
            await ArtifactViewsStore(s.database).set(s.session_id, "e1", True)
            assert await s.sessions.delete(s.session_id) is None
            assert not (images / f"{mine}.png").exists()
            assert (images / f"{shared}.png").exists()
            assert await s.jobs.list(s.session_id) == []
            assert await s.jobs.get(active.id) is None
            assert await ArtifactViewsStore(s.database).list(s.session_id) == {}

    asyncio.run(scenario())


def test_session_delete_waits_for_a_figure_being_published(tmp_path: Path):
    async def scenario():
        async with stack(tmp_path, []) as s:
            async with s.runner.images_lock:
                deleting = asyncio.create_task(s.sessions.delete(s.session_id))
                await asyncio.sleep(0.05)
                assert await s.turn.sessions_store.get(s.session_id) is not None
            assert await deleting is None
            assert await s.turn.sessions_store.get(s.session_id) is None

    asyncio.run(scenario())


def test_worker_requests_wait_in_the_fifo_gate_beyond_the_concurrency_limit(
    tmp_path: Path,
):
    async def scenario():
        async with stack(tmp_path, []) as s:
            await s.settings_store.write(
                Settings.model_validate({"worker_request_concurrency": 2})
            )
            admission = WorkerAdmission(s.settings_store)
            release = asyncio.Event()
            active = peak = 0
            order: list[int] = []

            async def respond(messages, info: AgentInfo) -> ModelResponse:
                nonlocal active, peak
                order.append(int(messages[0].parts[0].content))  # pyrefly: ignore
                active += 1
                peak = max(peak, active)
                await release.wait()
                active -= 1
                return ModelResponse(parts=[])

            model = AdmittedModel(FunctionModel(respond), admission)
            tasks = []
            for number in range(4):
                tasks.append(
                    asyncio.create_task(
                        model.request(
                            [ModelRequest.user_text_prompt(str(number))],
                            None,
                            ModelRequestParameters(),
                        )
                    )
                )
                await asyncio.sleep(0.02)
            await asyncio.sleep(0.05)
            assert peak == 2 and order == [0, 1]
            release.set()
            await asyncio.gather(*tasks)
            assert order == [0, 1, 2, 3]

    asyncio.run(scenario())


def marker_entry(
    kind: str = "subagent-steer", content: str = "RESULT TEXT"
) -> MarkerEntry:
    return MarkerEntry(marker_type=kind, content=content)  # pyrefly: ignore


def test_compaction_serializes_job_markers_as_system_notes_and_may_cut_at_them():
    entries: list[Entry] = [
        UserEntry(text="u" * 400),
        AssistantEntry(parts=[TextPart(text="a" * 400)]),
        marker_entry(content="m" * 100),
        AssistantEntry(parts=[TextPart(text="z" * 20)]),
    ]
    assert serialize_for_summary([marker_entry()]) == "[SYSTEM NOTE] RESULT TEXT"
    assert compaction_cut_index(entries, keep_recent_tokens=10) == 2


def test_job_markers_project_as_user_text_and_continuation_after_one_is_background():
    entries: list[Entry] = [
        UserEntry(text="hi"),
        marker_entry(),
        ToolResultEntry(tool_call_id="x", tool_name="ls", text="r"),
    ]
    messages = to_llm_messages(entries)
    assert [
        p.content  # pyrefly: ignore
        for m in messages
        for p in m.parts
    ] == ["hi", "RESULT TEXT"]
    assert is_background_cause(entries)
    assert not is_background_cause([UserEntry(text="hi")])


def test_jobs_api_lists_aborts_steers_and_stores_artifact_views(tmp_path: Path):
    from backend.tests.session.test_sessions_api import client_for

    with client_for(tmp_path, [teacher(text="unused")]) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        assert client.get("/api/jobs", params={"session": "nope"}).status_code == 404
        assert client.get("/api/jobs", params={"session": session_id}).json() == {
            "jobs": [],
            "turn_in_flight": False,
        }
        assert client.post("/api/jobs/missing/abort").status_code == 404
        steer = {"id": "s1", "text": "hi"}
        assert (
            client.post(f"/api/sessions/{session_id}/steer", json=steer).status_code
            == 409
        )
        refused = client.post(
            f"/api/sessions/{session_id}/input", json={"type": "steers"}
        )
        assert refused.status_code == 400
        view = client.put(
            f"/api/sessions/{session_id}/artifact-views/missing",
            json={"inverted": True},
        )
        assert view.status_code == 400
        assert client.get(f"/api/sessions/{session_id}").json()["artifact_views"] == {}


def test_artifact_view_is_kept_beside_the_log_for_demo_and_figure_markers(
    tmp_path: Path,
):
    async def scenario():
        async with stack(tmp_path, []) as s:
            demo = MarkerEntry(
                marker_type="subagent-steer", content="c", details={"kind": "demo"}
            )
            research = MarkerEntry(
                marker_type="subagent-steer", content="c", details={"kind": "research"}
            )
            await s.turn.entries_store.append(s.session_id, [demo, research])
            refused = await s.sessions.set_artifact_view(
                s.session_id, research.entry_id, True
            )
            assert isinstance(refused, Refused) and refused.status == 400
            assert (
                await s.sessions.set_artifact_view(s.session_id, demo.entry_id, True)
                is None
            )
            snapshot = await s.sessions.get(s.session_id)
            assert not isinstance(snapshot, Refused)
            assert snapshot.artifact_views == {demo.entry_id: True}
            assert not any(
                "inverted" in str(e.details)
                for e in snapshot.entries
                if isinstance(e, MarkerEntry)
            )

    asyncio.run(scenario())


def test_runner_cleans_up_early_cancellation_and_ignores_progress_write_errors(
    tmp_path: Path,
):
    async def scenario():
        async with stack(tmp_path, [worker("researcher")]) as s:
            store = s.runner.jobs_store
            job = await store.create(
                s.session_id, "research", "c1", {"question": "Why?"}
            )
            s.runner.start(job.id)
            await s.runner.close()
            assert not s.runner.is_live(job.id)
            assert job.id not in s.runner.aborted

            s.runner.closing = False
            original_update = store.update

            async def flaky_update(job_id, patch, **kwargs):
                if patch.activity == "researching":
                    raise RuntimeError("transient sqlite busy")
                return await original_update(job_id, patch, **kwargs)

            store.update = flaky_update  # type: ignore[method-assign]
            s.runner.start(job.id)
            await s.runner.live[job.id]
            done = await store.get(job.id)
            assert done is not None and done.status == "done"
            assert not s.runner.is_live(job.id)

    asyncio.run(scenario())


def test_pdf_and_visual_jobs_run_without_reading_full_settings(tmp_path: Path):
    class FileAccessOnly(SettingsStore):
        async def read(self):
            raise AssertionError("pdf and visual jobs need only file access")

    async def scenario():
        async with stack(tmp_path, [worker("visualMaker")]) as s:
            s.runner.settings_store = FileAccessOnly(s.database)
            pdf = await s.jobs.create(
                s.session_id, "pdf", "p1", {"path": str(tmp_path / "missing.pdf")}
            )
            visual = await s.jobs.create(
                s.session_id, "visual", "v1", {"brief": "A number line"}
            )
            for job in (pdf, visual):
                s.runner.start(job.id)
                await s.runner.live[job.id]
            pdf_done, visual_done = (
                await s.jobs.get(pdf.id),
                await s.jobs.get(visual.id),
            )
            assert pdf_done is not None and visual_done is not None
            brief = PdfResult.model_validate(pdf_done.result).brief
            assert brief.startswith("PDF failed:")
            assert "only file access" not in brief
            assert VisualResult.model_validate(visual_done.result).notes == (
                f"FAILED: the maker never wrote an SVG. ({BRIEF[:300]})"
            )

    asyncio.run(scenario())


def test_workers_receive_the_configured_thinking_level(tmp_path: Path):
    import pymupdf

    from verstehen.jobs.workers.headless import DemoRunResult

    pdf_path = tmp_path / "notes.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "Hello PDF")
    doc.save(str(pdf_path))
    doc.close()

    async def fake_demo_runner(
        html: str,
        probe: str | None = None,
        sandboxed: bool = False,
        screenshot: bool = False,
    ) -> DemoRunResult:
        return DemoRunResult(ok=True)

    async def scenario():
        replies = [
            worker("researcher"),
            worker("demoBuilder"),
            worker("visualMaker"),
            worker("pdfReader"),
            worker("pdfReader"),
        ]
        async with stack(tmp_path, replies) as s:
            s.runner.demo_runner_provider = lambda configured: fake_demo_runner
            await s.settings_store.write(
                Settings.model_validate(
                    {
                        "models": {
                            "strong": {"account": "fake", "model": "fake"},
                            "cheap": {
                                "account": "fake",
                                "model": "fake",
                                "thinking_level": "high",
                            },
                            "vision": {
                                "account": "fake",
                                "model": "fake",
                                "thinking_level": "low",
                            },
                        },
                        "file_access": {"restricted": True, "folders": [str(tmp_path)]},
                    }
                )
            )
            jobs = [
                await s.jobs.create(
                    s.session_id, "research", "r1", {"question": "Why?"}
                ),
                await s.jobs.create(
                    s.session_id, "demo", "d1", {"title": "Orb", "brief": "Show orbit"}
                ),
                await s.jobs.create(
                    s.session_id, "visual", "v1", {"brief": "Number line"}
                ),
                await s.jobs.create(
                    s.session_id, "pdf", "p1", {"path": str(pdf_path), "question": "?"}
                ),
            ]
            for job in jobs:
                s.runner.start(job.id)
                await s.runner.live[job.id]

            by_role = dict(s.recorder.recorded_settings)
            assert by_role["researcher"] == {"thinking": "high"}
            assert by_role["demoBuilder"] == {"thinking": "high"}
            assert by_role["visualMaker"] == {"thinking": "low"}
            assert by_role["pdfReader"] == {"thinking": "low"}

    asyncio.run(scenario())


def test_unfocused_lesson_wakes_on_activation_without_another_job_change(
    tmp_path: Path,
):
    async def scenario():
        async with stack(
            tmp_path, [teacher(text="The result is ready.")], focused=False
        ) as s:
            delivery = s.turn.delivery_service
            await finished_job(s, "demo")
            await delivery.pump(s.session_id)
            assert not markers(await s.entries())
            delivery.focus["connected"] = (0, None)
            await delivery.set_focus("connected", 2, s.session_id)
            await delivery.set_focus("connected", 1, None)
            assert delivery.focused(s.session_id)
            await s.idle()
            assert len(markers(await s.entries())) == 1
            delivery.focus.pop("connected")
            await finished_job(s, "another")
            await delivery.pump(s.session_id)
            assert len(markers(await s.entries())) == 1
            assert len(await s.jobs.pending_deliveries(s.session_id)) == 1

    asyncio.run(scenario())


def test_progress_trails_once_with_the_latest_value_and_old_worker_is_guarded(
    tmp_path: Path, monkeypatch
):
    async def scenario():
        monkeypatch.setattr("verstehen.jobs.runner.PROGRESS_INTERVAL", 0)
        async with stack(tmp_path, [], focused=False) as s:
            release = asyncio.Event()
            flush = s.runner.flush_progress

            async def trailing(worker: JobRecord) -> None:
                await release.wait()
                await flush(worker)

            monkeypatch.setattr(s.runner, "flush_progress", trailing)
            job = await s.jobs.create(s.session_id, "research", "c", {})
            s.runner.last_progress[job.id] = asyncio.get_running_loop().time()
            for activity in ("first", "second", "latest"):
                assert await s.runner.save_progress(job, JobPatch(activity=activity))
            release.set()
            await s.runner.progress[job.id]
            async with s.database.read() as connection:
                rows = await connection.execute_fetchall(
                    "SELECT json_extract(payload, '$.activity') FROM sync_log WHERE entity = 'job' "
                    "AND entity_id = ? ORDER BY change_seq",
                    (job.id,),
                )
            assert rows == [("starting",), ("latest",)]

            assert job.owner_device_id
            progressed = await s.jobs.get(job.id)
            assert progressed is not None
            assert await s.jobs.advance_attempt(
                progressed, job.owner_device_id, "recovered"
            )
            assert not await s.runner.save_progress(job, JobPatch(activity="stale"))
            await s.runner.finish(job, ResearchResult(brief=BRIEF))
            current = await s.jobs.get(job.id)
            assert current and current.attempt == 2 and current.activity == "recovered"
            assert current.status == "running" and current.result is None

    asyncio.run(scenario())


def test_retry_replays_a_saved_job_delivery_after_the_answer_reply_failed(
    tmp_path: Path,
):
    async def scenario():
        replies = [
            teacher(tool_calls=[ASK]),
            teacher(error="brief outage"),
            teacher(text="Recovered."),
        ]
        async with stack(tmp_path, replies) as s:
            await start_turn(s)
            await s.idle()
            await finished_job(s, "reply")
            answer = await s.turn.start(s.session_id, ask_answer())
            assert isinstance(answer, TurnState)
            await s.idle()
            before = await s.entries()
            [marker] = markers(before)
            assert (
                isinstance(before[-1], AssistantEntry)
                and before[-1].stop_reason == "error"
            )
            assert await s.jobs.pending_deliveries(s.session_id) == []
            retry = await s.turn.start(s.session_id, TurnInput(type="retry"))
            assert isinstance(retry, TurnState)
            await s.idle()
            assert markers(await s.entries()) == [marker]
            assert s.recorder.teacher_texts(-1).count(marker.content) == 1

    asyncio.run(scenario())


def test_cancelled_side_chat_job_has_no_main_delivery_wait_reason(tmp_path: Path):
    async def scenario():
        async with stack(tmp_path, [teacher(tool_calls=[ASK])]) as s:
            await start_turn(s)
            await s.idle()
            entries = await s.entries()
            anchor = next(e for e in reversed(entries) if isinstance(e, AssistantEntry))
            thread = SideThread(
                id="side_wait_test",
                anchor=SideAnchor(entry_id=anchor.entry_id),
            )
            await SideChatsStore(s.database).append(
                s.session_id,
                thread,
                SideExchange(id="q_side", role="user", text="Help"),
            )
            job = await s.jobs.create(
                s.session_id,
                "research",
                f"{SIDE_JOB_PREFIX}q_side:call1",
                {"question": "Background"},
            )
            assert await s.runner.abort(job.id, s.session_id) == "aborted"
            service = JobService(
                s.turn.sessions_store,
                s.jobs,
                s.runner,
                s.runtimes,
                s.turn.delivery_service,
            )
            [view] = await service.views(s.session_id)
            assert view.delivery is not None and view.delivery.kind == "abort"
            assert view.wait_reason is None

    asyncio.run(scenario())
