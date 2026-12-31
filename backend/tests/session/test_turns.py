import asyncio
import json
from collections.abc import Callable
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import Literal
from unittest.mock import Mock

import pytest
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models.function import AgentInfo, DeltaThinkingPart, FunctionModel

from verstehen.api.sessions import notification_frames, turn_frames
from verstehen.graph.code_transcripts import (
    read_code_session_messages,
    read_searchable_code_messages,
)
from verstehen.graph.context import MAX_GRAPH_CONTEXT_PICKS
from verstehen.graph.extraction_service import ExtractionService
from verstehen.graph.model import nodes_and_chains
from verstehen.jobs.runner import JobRunner
from verstehen.jobs.workers.admission import WorkerAdmission
from verstehen.plugins.mcp_servers import read_mcp_access
from verstehen.plugins.service import PluginService
from verstehen.providers.accounts import AccountAdapter, AccountsService
from verstehen.providers.credentials import CredentialsStore
from verstehen.providers.fake import FakeAccountAdapter, fake_model
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import ResolverService
from verstehen.session.events import Notification, Notifications, TurnEvent
from verstehen.session.runtime import RuntimeRegistry, TurnRun
from verstehen.session.sessions import SessionService
from verstehen.session.titles import TitleService
from verstehen.session.turns import Refused, TurnInput, TurnService, TurnState
from verstehen.store.artifact_views import ArtifactViewsStore
from verstehen.store.code_sessions import CodeAgentConversationsStore
from verstehen.store.database import open_database
from verstehen.store.entries import (
    ENTRY,
    AssistantEntry,
    EntriesStore,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.external_conversations import ExternalConversationsStore
from verstehen.store.graph import GraphStore
from verstehen.store.jobs import JobsStore
from verstehen.store.migrate import migrate
from verstehen.store.session_evidence import SessionEvidenceStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import Settings, SettingsStore
from verstehen.store.sync import SyncChange, SyncStore
from verstehen.store.usage import UsageStore
from verstehen.teaching.chat import (
    ChatAccountCatalog,
    ChatAccountStatus,
    ChatSearchKeysStatus,
    chat_tools,
)
from verstehen.teaching.chat.session_search import SessionSearch
from verstehen.teaching.chat.tools import no_mcp_access
from verstehen.teaching.phases import has_probe_done


@asynccontextmanager
async def turn_service_context(
    tmp_path: Path,
    model=None,
    *,
    accounts: tuple[ChatAccountStatus, ...] = (),
    search_keys: ChatSearchKeysStatus | None = None,
    catalog: tuple[ChatAccountCatalog, ...] = (),
    plugin_service: PluginService | None = None,
    terminal_available: bool = False,
):
    async with open_database(tmp_path / "test.db") as database:
        await migrate(database)
        runtimes = RuntimeRegistry()
        settings_store = SettingsStore(database)
        adapters: list[AccountAdapter] = []
        if model is not None:
            path = tmp_path / "script.json"
            if not path.exists():
                path.write_text("[]")
            adapter = FakeAccountAdapter(path)
            adapter.models_by_id["fake"] = model
            adapters.append(adapter)
            await settings_store.write(
                Settings.model_validate(
                    {"models": {"strong": {"account": "fake", "model": "fake"}}}
                )
            )
        resolver_service = ResolverService(settings_store, AccountsService(adapters))
        policy = ProviderPolicy(settings_store)
        usage_store = UsageStore(database)
        sessions_store = SessionsStore(database)
        entries_store = EntriesStore(database)
        prompt_edit_lock = asyncio.Lock()
        notifications = Notifications()
        title_service = TitleService(
            resolver_service, policy, usage_store, sessions_store, notifications
        )
        jobs_store = JobsStore(database)
        job_runner = JobRunner(
            jobs_store,
            settings_store,
            resolver_service,
            policy,
            usage_store,
            CredentialsStore(tmp_path),
            WorkerAdmission(settings_store),
            tmp_path,
            lambda configured: None,
            lambda session_id: asyncio.sleep(0),
            lambda session_id: None,
        )
        graph_store = GraphStore(database)
        extraction_service = ExtractionService(
            graph_store,
            sessions_store,
            EntriesStore(database),
            CodeAgentConversationsStore(database),
            settings_store,
            resolver_service,
            policy,
            usage_store,
            job_runner.admission.request,
            lambda: None,
            data_dir=tmp_path,
            prompt_edit_lock=asyncio.Lock(),
        )
        turn_service = TurnService(
            sessions_store,
            entries_store,
            settings_store,
            tmp_path,
            resolver_service,
            policy,
            usage_store,
            title_service,
            runtimes,
            notifications,
            job_runner,
            lambda session_id: asyncio.sleep(0, []),
            extraction_service,
            graph_store,
            prompt_edit_lock,
            plugin_service=plugin_service,
            build_chat_tools=partial(
                chat_tools,
                settings_store=settings_store,
                data_dir=tmp_path,
                prompt_edit_lock=prompt_edit_lock,
                read_sessions=sessions_store.list,
                read_session_by_id=sessions_store.get,
                read_entries=entries_store.list,
                read_ledger=graph_store.read,
                derive_graph=nodes_and_chains,
                read_accounts_status=lambda: asyncio.sleep(0, accounts),
                read_search_keys_status=lambda: asyncio.sleep(
                    0, search_keys or ChatSearchKeysStatus(tavily=False, brave=False)
                ),
                read_catalog=lambda: asyncio.sleep(0, catalog),
                read_mcp_access=partial(read_mcp_access, plugin_service)
                if plugin_service is not None
                else no_mcp_access,
                max_proposition_picks=MAX_GRAPH_CONTEXT_PICKS,
                terminal_available=terminal_available,
                read_code_messages=partial(
                    read_code_session_messages,
                    conversations_store=CodeAgentConversationsStore(database),
                    external_store=ExternalConversationsStore(database),
                ),
                session_search=SessionSearch(
                    SessionEvidenceStore(database),
                    sessions_store.list,
                    entries_store.list,
                    partial(
                        read_searchable_code_messages,
                        conversations_store=CodeAgentConversationsStore(database),
                        external_store=ExternalConversationsStore(database),
                    ),
                ),
            ),
        )
        session = await turn_service.sessions_store.create("Test")
        try:
            yield turn_service, session.id
        finally:
            await extraction_service.close()
            await runtimes.close()
            await title_service.close()


def session_service_for(turn_service: TurnService) -> SessionService:
    return SessionService(
        turn_service.sessions_store,
        turn_service.entries_store,
        turn_service.runtimes,
        turn_service.notifications,
        turn_service.resolver_service,
        turn_service.jobs_store,
        ArtifactViewsStore(turn_service.sessions_store.database),
        Path("."),
        turn_service.extraction_service,
        turn_service.extraction_service.graph_store,
        asyncio.Lock(),
        restore_handoff=turn_service.delivery_service.restore_handoff,
    )


def scripted(tmp_path: Path, replies: list[dict]) -> FunctionModel:
    path = tmp_path / "script.json"
    path.write_text(json.dumps(replies))
    return fake_model(path)


async def start(
    turn_service: TurnService, session_id: str, type: Literal["text", "retry"] = "text"
):
    result = await turn_service.start(
        session_id, TurnInput(type=type, text="Teach me" if type == "text" else None)
    )
    assert isinstance(result, TurnState)
    assert result.run is not None
    return result.run


async def completed(run: TurnRun):
    assert run.task is not None
    await asyncio.wait_for(asyncio.shield(run.task), 3)


def test_input_is_saved_before_model_runs_and_reply_before_claim_release(
    tmp_path: Path,
):
    async def scenario():
        seen = []

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            assert {tool.name for tool in info.function_tools} == {
                "probe",
                "ask_user_question",
                "probe_done",
                "invalidate_assessment",
                "read",
                "ls",
                "find",
                "grep",
                "list_attached_files",
                "research",
                "pdf",
                "list_sessions",
                "list_propositions",
            }
            seen.extend(await turn_service.entries_store.list(session_id))
            yield "A reply"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (
            turn_service,
            session_id,
        ):
            finish = turn_service.finish

            async def check_before_release(
                state, *, apply_dismissal=True, reserve_handoff=False
            ):
                saved = await turn_service.entries_store.list(session_id)
                assert len(saved) == 2 and saved[-1].kind == "assistant"
                await finish(
                    state,
                    apply_dismissal=apply_dismissal,
                    reserve_handoff=reserve_handoff,
                )

            turn_service.finish = check_before_release
            run = await start(turn_service, session_id)
            await completed(run)
            assert seen[0].kind == "user"
            assert seen[0].text == "Teach me"
            saved = await turn_service.entries_store.list(session_id)
            assert isinstance(saved[-1], AssistantEntry)
            assert saved[-1].parts[0].type == "text"
            assert saved[-1].parts[0].text == "A reply"
            assert turn_service.runtimes.get(session_id).run is None

    asyncio.run(scenario())


def test_refusals_save_nothing_and_model_gate_has_lh_envelope(tmp_path: Path):
    async def scenario():
        async with turn_service_context(tmp_path) as (turn_service, session_id):
            for input, status in [
                (TurnInput(type="text", text=" "), 400),
                (TurnInput(type="retry"), 400),
                (TurnInput(type="text", text="hello"), 503),
            ]:
                result = await turn_service.start(session_id, input)
                assert isinstance(result, Refused) and result.status == status
                if status == 503:
                    assert result.reason == {
                        "error": "No model configured — set up your models first",
                        "code": "models_not_configured",
                        "missing": ["strong"],
                    }
                assert await turn_service.entries_store.list(session_id) == []
                assert turn_service.runtimes.get(session_id).run is None

    asyncio.run(scenario())


def test_second_turn_gets_409_and_stop_keeps_partial_thinking_and_text(tmp_path: Path):
    async def scenario():
        async def stream(messages: list[ModelMessage], info: AgentInfo):
            yield {0: DeltaThinkingPart(content="Consider this")}
            yield "A partial reply"
            await asyncio.Event().wait()

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (turn_service, session_id):
            run = await start(turn_service, session_id)
            result = await turn_service.start(
                session_id, TurnInput(type="text", text="Another")
            )
            assert isinstance(result, Refused) and result.status == 409
            async for event in run.subscribe():
                if (
                    event.type == "message_update"
                    and event.message
                    and any(p.type == "text" for p in event.message.parts)
                ):
                    run.abort()
                    break
            await completed(run)
            saved = await turn_service.entries_store.list(session_id)
            assert len(saved) == 2
            reply = saved[-1]
            assert isinstance(reply, AssistantEntry) and reply.stop_reason == "aborted"
            assert any(p.type == "thinking" and p.thinking for p in reply.parts)
            assert any(p.type == "text" and p.text for p in reply.parts)

    asyncio.run(scenario())


def test_signed_thinking_is_resent_to_the_same_model_next_turn(tmp_path: Path):
    async def scenario():
        calls = []

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            calls.append(messages)
            if len(calls) == 1:
                yield {0: DeltaThinkingPart(content="Plan", signature="sig")}
            yield "A reply"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (turn_service, session_id):
            await completed(await start(turn_service, session_id))
            reply = (await turn_service.entries_store.list(session_id))[-1]
            assert isinstance(reply, AssistantEntry)
            assert (reply.provider, reply.model) == ("function", "function::stream")
            await completed(await start(turn_service, session_id))
            resent = next(m for m in calls[1] if isinstance(m, ModelResponse))
            thinking = [p for p in resent.parts if p.part_kind == "thinking"]
            assert [(p.content, p.signature) for p in thinking] == [("Plan", "sig")]

    asyncio.run(scenario())


def test_error_then_retry_hides_failed_attempt_from_model(tmp_path: Path):
    async def scenario():
        calls = []

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            calls.append(messages)
            yield "partial" if len(calls) == 1 else "success"
            if len(calls) == 1:
                raise RuntimeError("provider failed")

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (
            turn_service,
            session_id,
        ):
            await completed(await start(turn_service, session_id))
            failed = (await turn_service.entries_store.list(session_id))[-1]
            assert isinstance(failed, AssistantEntry)
            assert (
                failed.stop_reason == "error" and failed.error_text == "provider failed"
            )
            await completed(await start(turn_service, session_id, "retry"))
            assert len(await turn_service.entries_store.list(session_id)) == 3
            assert not any(isinstance(message, ModelResponse) for message in calls[1])

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "response", [{}, {"thinking": "Reasoning only"}, {"text": " \n "}]
)
def test_empty_length_response_can_be_retried(tmp_path: Path, response: dict):
    async def scenario():
        model = scripted(
            tmp_path, [{**response, "stop_reason": "length"}, {"text": "A reply"}]
        )
        async with turn_service_context(tmp_path, model) as (service, session_id):
            run = await start(service, session_id)
            await completed(run)
            error = (
                "The model hit an output limit before this response produced a reply. "
                "Lower the thinking level if supported. If Retry isn't available, send a new message to continue."
            )
            sessions = session_service_for(service)
            snapshot = await sessions.get(session_id)
            assert not isinstance(snapshot, Refused)
            assert snapshot.turn_error == error
            assert isinstance(reply := snapshot.entries[-1], AssistantEntry)
            assert (reply.stop_reason, reply.error_text) == ("error", error)
            assert [
                event.message for event in run.log if event.type == "message_end"
            ] == [reply]

            await completed(await start(service, session_id, "retry"))
            entries = await service.entries_store.list(session_id)
            assert len(entries) == 3 and entries[1] == reply
            assert isinstance(recovered := entries[-1], AssistantEntry)
            assert recovered.stop_reason == "stop" and recovered.error_text is None

    asyncio.run(scenario())


def test_visible_length_response_keeps_partial_text(tmp_path: Path):
    async def scenario():
        model = scripted(
            tmp_path, [{"text": "A partial reply", "stop_reason": "length"}]
        )
        async with turn_service_context(tmp_path, model) as (service, session_id):
            await completed(await start(service, session_id))
            entries = await service.entries_store.list(session_id)
            assert isinstance(reply := entries[-1], AssistantEntry)
            assert reply.stop_reason == "length" and reply.error_text is None
            assert (
                reply.parts[0].type == "text"
                and reply.parts[0].text == "A partial reply"
            )

    asyncio.run(scenario())


def test_reattach_replays_log_then_continues_live_and_disconnect_does_not_stop(
    tmp_path: Path,
):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "abcdefghijklmnop", "delay_ms": 60}])
        ) as (turn_service, session_id):
            run = await start(turn_service, session_id)
            first = run.subscribe()
            async for event in first:
                if event.type == "message_update":
                    break
            await first.aclose()
            assert not run.aborted
            retained = list(run.log)
            second = turn_frames(
                session_service_for(turn_service).turn_events(session_id)
            )
            wire = [frame async for frame in second]
            assert wire[-1] == "data: [DONE]\n\n"
            received = [TurnEvent.model_validate_json(frame[6:]) for frame in wire[:-1]]
            assert received[: len(retained)] == retained
            assert received[-1].type == "message_end"
            assert received[-1].message is not None
            assert received[-1].message.parts[0].type == "text"
            assert received[-1].message.parts[0].text == "abcdefghijklmnop"
            assert (
                len([event for event in run.log if event.type == "message_update"]) == 1
            )
            await completed(run)

    asyncio.run(scenario())


def test_settlement_failure_is_retained_until_next_accepted_turn(tmp_path: Path):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "one"}, {"text": "two"}])
        ) as (turn_service, session_id):
            original = turn_service.entries_store.append

            async def append(session_id, entries):
                if entries[0].kind == "assistant":
                    raise OSError("save failed")
                await original(session_id, entries)

            turn_service.entries_store.append = append
            run = await start(turn_service, session_id)
            await completed(run)
            runtime = turn_service.runtimes.get(session_id)
            assert runtime.run is None and runtime.failure == "save failed"
            assert run.log[-1].type == "error"
            turn_service.entries_store.append = original
            run = await start(turn_service, session_id)
            assert runtime.failure is None
            await completed(run)

    asyncio.run(scenario())


def test_immediate_abort_settles_and_saves_entry(tmp_path: Path):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "one"}])
        ) as (
            turn_service,
            session_id,
        ):
            run = await start(turn_service, session_id)
            run.abort()
            await completed(run)
            reply = (await turn_service.entries_store.list(session_id))[-1]
            assert isinstance(reply, AssistantEntry)
            assert reply.stop_reason == "aborted"

    asyncio.run(scenario())


def update_event() -> TurnEvent:
    return TurnEvent(type="message_update", message=AssistantEntry(parts=[]))


def test_first_update_is_live_at_once_and_later_updates_coalesce_at_25_ms(
    monkeypatch: pytest.MonkeyPatch,
):
    async def scenario():
        timers: list[tuple[float, Callable[[], None]]] = []

        def call_later(delay: float, callback: Callable[[], None]) -> Mock:
            timers.append((delay, callback))
            return Mock(spec=asyncio.TimerHandle)

        monkeypatch.setattr(asyncio.get_running_loop(), "call_later", call_later)
        run = TurnRun()
        queue: asyncio.Queue[TurnEvent | None] = asyncio.Queue()
        run.subscribers.add(queue)
        updates = [update_event() for _ in range(100)]
        for update in updates:
            run.publish(update)
        assert len(run.log) == 1
        assert queue.qsize() == 1 and queue.get_nowait() is updates[0]
        assert [delay for delay, _ in timers] == [0.025]
        timers[0][1]()
        assert queue.qsize() == 1 and queue.get_nowait() is updates[-1]
        assert run.timer is None and len(timers) == 1
        run.publish(update_event())
        assert queue.qsize() == 1
        assert [delay for delay, _ in timers] == [0.025, 0.025]
        trailing = update_event()
        run.publish(trailing)
        assert queue.qsize() == 1
        end = TurnEvent(type="message_end", message=AssistantEntry(parts=[]))
        run.publish(end)
        run.close()
        assert run.log == [trailing, end]
        assert [queue.get_nowait() for _ in range(4)][-3:] == [trailing, end, None]

    asyncio.run(scenario())


def test_close_flushes_the_trailing_update_and_cancels_the_cooldown_timer():
    async def scenario():
        run = TurnRun()
        queue: asyncio.Queue[TurnEvent | None] = asyncio.Queue()
        run.subscribers.add(queue)
        run.publish(update_event())
        run.publish(update_event())
        assert queue.qsize() == 1 and run.timer is not None
        run.close()
        assert run.timer is None and run.pending is None
        assert queue.qsize() == 3
        assert queue.get_nowait() is not None and queue.get_nowait() is not None
        assert queue.get_nowait() is None

    asyncio.run(scenario())


def test_notifications_follow_durable_settlement(tmp_path: Path):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "one"}])
        ) as (
            turn_service,
            session_id,
        ):
            seen = []
            original = turn_service.notifications.publish

            def publish(event: Notification):
                seen.append(
                    (event.type, turn_service.runtimes.get(session_id).run is not None)
                )
                original(event)

            turn_service.notifications.publish = publish
            await completed(await start(turn_service, session_id))
            assert seen[0] == ("turn-started", True)
            assert seen[-1] == ("turn-settled", False)

    asyncio.run(scenario())


def test_late_attach_delivers_retained_failure_before_settled(tmp_path: Path):

    async def scenario():
        async with turn_service_context(tmp_path) as (turn_service, session_id):
            turn_service.runtimes.get(session_id).remember_failure("Could not save")
            frames = [
                frame
                async for frame in turn_frames(
                    session_service_for(turn_service).turn_events(session_id)
                )
            ]
            assert json.loads(frames[0][6:]) == {
                "type": "error",
                "error_text": "Could not save",
            }
            assert json.loads(frames[1][6:]) == {"type": "turn-settled"}
            assert frames[2] == "data: [DONE]\n\n"

    asyncio.run(scenario())


def test_repeated_abort_during_settlement_does_not_cancel_save(tmp_path: Path):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "one"}])
        ) as (
            turn_service,
            session_id,
        ):
            original = turn_service.entries_store.append
            saving = asyncio.Event()
            proceed = asyncio.Event()

            async def append(session_id, entries):
                if entries[0].kind == "assistant":
                    saving.set()
                    await proceed.wait()
                await original(session_id, entries)

            turn_service.entries_store.append = append
            run = await start(turn_service, session_id)
            await asyncio.wait_for(saving.wait(), 3)
            run.abort()
            run.abort()
            proceed.set()
            await completed(run)
            assert len(await turn_service.entries_store.list(session_id)) == 2
            assert turn_service.runtimes.get(session_id).run is None

    asyncio.run(scenario())


def test_settlement_during_slow_replay_still_delivers_live_tail(tmp_path: Path):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "one", "delay_ms": 20}])
        ) as (turn_service, session_id):
            run = await start(turn_service, session_id)
            await asyncio.sleep(0)
            subscriber = run.subscribe()
            assert (await anext(subscriber)).type == "message_start"
            await completed(run)
            tail = [event async for event in subscriber]
            assert tail[-1].type == "message_end"

    asyncio.run(scenario())


def test_fake_script_error_is_saved_and_retry_uses_next_reply(tmp_path: Path):
    async def scenario():
        async with turn_service_context(
            tmp_path,
            scripted(
                tmp_path,
                [
                    {"text": "Partial", "error": "scripted failure"},
                    {"text": "Recovered"},
                ],
            ),
        ) as (turn_service, session_id):
            await completed(await start(turn_service, session_id))
            failed = (await turn_service.entries_store.list(session_id))[-1]
            assert isinstance(failed, AssistantEntry)
            assert (
                failed.stop_reason == "error"
                and failed.error_text == "scripted failure"
            )
            await completed(await start(turn_service, session_id, "retry"))
            reply = (await turn_service.entries_store.list(session_id))[-1]
            assert isinstance(reply, AssistantEntry) and reply.stop_reason == "stop"

    asyncio.run(scenario())


def test_notification_sse_detach_keeps_other_window_subscribed(tmp_path: Path):
    async def scenario():
        async with turn_service_context(tmp_path) as (turn_service, session_id):
            first = notification_frames(session_service_for(turn_service).subscribe())
            second = notification_frames(session_service_for(turn_service).subscribe())
            assert await anext(first) == await anext(second) == ": ping\n\n"
            a = asyncio.create_task(anext(first))
            b = asyncio.create_task(anext(second))
            await asyncio.sleep(0)
            turn_service.notifications.publish(
                Notification(type="turn-started", session_id=session_id)
            )
            expected = (
                f'event: turn-started\ndata: {{"session_id": "{session_id}"}}\n\n'
            )
            assert await a == expected
            assert await b == expected
            await first.aclose()
            assert len(turn_service.notifications.subscribers) == 1
            tail = asyncio.create_task(anext(second))
            await asyncio.sleep(0)
            turn_service.notifications.publish(
                Notification(type="turn-settled", session_id=session_id)
            )
            assert (await tail).startswith("event: turn-settled\n")
            await second.aclose()
            assert not turn_service.notifications.subscribers

    asyncio.run(scenario())


@pytest.mark.parametrize("cancelled", [False, True], ids=["error", "cancelled"])
def test_interrupted_preparation_closes_stream_and_releases_claim(
    tmp_path: Path, cancelled: bool
):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "one"}])
        ) as (
            turn_service,
            session_id,
        ):
            building = asyncio.Event()
            proceed = asyncio.Event()

            async def fail(state):
                building.set()
                await proceed.wait()
                raise OSError("Could not build teacher")

            turn_service.build_agent = fail
            request = asyncio.create_task(
                turn_service.start(session_id, TurnInput(type="text", text="Hello"))
            )
            await building.wait()
            frames = turn_frames(
                session_service_for(turn_service).turn_events(session_id)
            )
            reading = asyncio.create_task(anext(frames))
            await asyncio.sleep(0)
            if cancelled:
                request.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await request
            else:
                proceed.set()
                result = await request
                assert isinstance(result, Refused) and result.status == 500
                assert (
                    json.loads((await reading)[6:])["error_text"]
                    == "Could not build teacher"
                )
                reading = asyncio.create_task(anext(frames))
            assert await asyncio.wait_for(reading, 1) == "data: [DONE]\n\n"
            runtime = turn_service.runtimes.get(session_id)
            assert runtime.run is None
            assert runtime.failure == (None if cancelled else "Could not build teacher")

    asyncio.run(scenario())


def test_stop_clears_pending_cancellation_before_settlement(tmp_path: Path):
    async def scenario():
        streaming = asyncio.Event()
        settled = []

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            yield "partial"
            streaming.set()
            await asyncio.Event().wait()

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (
            turn_service,
            session_id,
        ):
            original = turn_service.settle

            async def settle(state, entries):
                task = asyncio.current_task()
                assert task is not None
                settled.append(task.cancelling())
                return await original(state, entries)

            turn_service.settle = settle
            run = await start(turn_service, session_id)
            await asyncio.wait_for(streaming.wait(), 3)
            run.abort()
            run.abort()
            await completed(run)
            assert settled == [0]
            reply = (await turn_service.entries_store.list(session_id))[-1]
            assert isinstance(reply, AssistantEntry) and reply.stop_reason == "aborted"

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["append", "sync-replace", "other-connection"])
def test_retry_recheck_refuses_stale_input_before_claim_without_remembering_failure(
    tmp_path: Path,
    change: str,
):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "unused"}])
        ) as (
            turn_service,
            session_id,
        ):
            store = turn_service.entries_store
            await store.append(
                session_id,
                [
                    UserEntry(text="Hello"),
                    AssistantEntry(parts=[], stop_reason="error"),
                ],
            )
            runtime = turn_service.runtimes.get(session_id)
            original = turn_service.model_gate

            async def model_gate(state):
                result = await original(state)
                if change == "other-connection":
                    async with open_database(tmp_path / "test.db") as other:
                        await EntriesStore(other).append(
                            session_id, [AssistantEntry(parts=[])]
                        )
                elif change == "sync-replace":
                    entries = [UserEntry(text="Remote turn"), AssistantEntry(parts=[])]
                    changes = [
                        SyncChange(
                            change_seq=seq,
                            entity="entry",
                            op="upsert",
                            entity_id=entry.entry_id,
                            session_id=session_id,
                            payload={
                                "session_id": session_id,
                                "payload": entry.model_dump(mode="json"),
                            },
                            origin_device_id="peer",
                            origin_seq=seq,
                            created_at=entry.created_at.isoformat(),
                        )
                        for seq, entry in enumerate(entries, 1)
                    ]
                    summary = await SyncStore(store.database).apply_pulled_changes(
                        changes
                    )
                    assert len(summary.forked_sessions) == 1
                else:
                    await store.append(session_id, [AssistantEntry(parts=[])])
                return result

            turn_service.model_gate = model_gate
            result = await turn_service.start(session_id, TurnInput(type="retry"))
            assert isinstance(result, Refused) and result.status == 400
            assert result.reason == {
                "error": "retry input requires a failed turn to retry"
            }
            assert runtime.run is None and runtime.failure is None
            assert len(await store.list(session_id)) == (
                2 if change == "sync-replace" else 3
            )

    asyncio.run(scenario())


def test_unchanged_turn_prepares_and_validates_history_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "Ready."}])
        ) as (service, session_id):
            store = service.entries_store
            await store.append(
                session_id, [UserEntry(text="Hello"), AssistantEntry(parts=[])]
            )
            validate = Mock(wraps=ENTRY.validate_json)
            prepare = Mock(wraps=TurnService.history_appends)
            phase = Mock(wraps=has_probe_done)
            monkeypatch.setattr(ENTRY, "validate_json", validate)
            monkeypatch.setattr(TurnService, "history_appends", staticmethod(prepare))
            monkeypatch.setattr("verstehen.session.turns.has_probe_done", phase)
            run = await start(service, session_id)
            assert validate.call_count == 2
            prepare.assert_called_once()
            phase.assert_called_once()
            await completed(run)

    asyncio.run(scenario())


def test_phase_change_during_preparation_resolves_again_outside_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async def stream(messages: list[ModelMessage], info: AgentInfo):
            assert "plan_init" in {tool.name for tool in info.function_tools}
            yield "The teacher is ready."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            runtime = service.runtimes.get(session_id)
            resolve = service.resolver_service.resolve
            roles = []

            async def resolve_model(role, session=None):
                if role in ("prober", "teacher") and len(roles) < 2:
                    assert not runtime.lock.locked()
                    roles.append(role)
                return await resolve(role, session)

            async def finish_probe(*args):
                async with runtime.lock:
                    await service.entries_store.append(
                        session_id,
                        [
                            AssistantEntry(
                                parts=[
                                    ToolCallPart(
                                        tool_call_id="done",
                                        tool_name="probe_done",
                                        arguments={},
                                    )
                                ]
                            ),
                            ToolResultEntry(
                                tool_call_id="done",
                                tool_name="probe_done",
                                text="Assessment saved.",
                            ),
                            MarkerEntry(marker_type="probe-handoff", content="Teach"),
                        ],
                    )

            service.resolver_service.resolve = resolve_model
            monkeypatch.setattr(
                service.compaction_service, "ensure_compacted", finish_probe
            )
            await completed(await start(service, session_id))
            assert roles == ["prober", "teacher"]
            entries = await service.entries_store.list(session_id)
            assert isinstance(entries[-1], AssistantEntry)
            part = entries[-1].parts[0]
            assert part.type == "text" and part.text == "The teacher is ready."

    asyncio.run(scenario())


def test_wake_compaction_counts_jobs_queued_during_model_admission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with turn_service_context(
            tmp_path, scripted(tmp_path, [{"text": "Both results received."}])
        ) as (service, session_id):
            from verstehen.jobs.markers import marker_id
            from verstehen.store.jobs import JobDelivery, JobPatch

            service.delivery_service.focus["open-lesson"] = (1, session_id)

            async def finish_job(call_id: str) -> str:
                job = await service.jobs_store.create(
                    session_id, "research", call_id, {}
                )
                await service.jobs_store.update(
                    job.id,
                    JobPatch(
                        status="error",
                        delivery=JobDelivery(kind="abort", status="pending"),
                    ),
                )
                return marker_id(job)

            first = await finish_job("first")
            gate = service.model_gate
            cargo = []
            later = []

            async def add_result_during_admission(state):
                result = await gate(state)
                later.append(await finish_job("second"))
                await service.delivery_service.restore(session_id)
                return result

            async def record_cargo(
                session_id, role, resolved, pending, omitted, transcript
            ):
                cargo.extend(entry.entry_id for entry in pending)
                later.append(await finish_job("third"))
                await service.delivery_service.restore(session_id)

            service.model_gate = add_result_during_admission
            monkeypatch.setattr(
                service.compaction_service, "ensure_compacted", record_cargo
            )
            result = await service.start(session_id, TurnInput(type="steers"))
            assert isinstance(result, TurnState) and result.run is not None
            await completed(result.run)
            second, third = later
            assert cargo == [first, second]
            saved = await service.entries_store.list(session_id)
            assert [entry.entry_id for entry in saved[:3]] == [first, second, third]

    asyncio.run(scenario())


def test_unexpected_error_before_claim_is_500_and_not_remembered(tmp_path: Path):
    async def scenario():
        async with turn_service_context(tmp_path) as (turn_service, session_id):

            async def fail(state, *, for_handoff):
                raise ValueError("Unexpected validation failure")

            turn_service.validate = fail
            result = await turn_service.start(
                session_id, TurnInput(type="text", text="Hello")
            )
            assert isinstance(result, Refused) and result.status == 500
            assert result.reason == {"error": "Unexpected validation failure"}
            runtime = turn_service.runtimes.get(session_id)
            assert runtime.run is None and runtime.failure is None
            assert await turn_service.entries_store.list(session_id) == []

    asyncio.run(scenario())


def test_notification_stream_subscribes_before_its_first_frame(tmp_path: Path):
    async def scenario():
        async with turn_service_context(tmp_path) as (turn_service, session_id):
            stream = notification_frames(session_service_for(turn_service).subscribe())
            assert await anext(stream) == ": ping\n\n"
            turn_service.notifications.publish(
                Notification(type="turn-started", session_id=session_id)
            )
            assert (await anext(stream)).startswith("event: turn-started\n")
            await stream.aclose()
            assert not turn_service.notifications.subscribers

    asyncio.run(scenario())


def test_a_turn_has_no_request_cap(tmp_path: Path):
    async def scenario():
        from pydantic_ai.models.function import DeltaToolCall

        calls = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal calls
            calls += 1
            if calls <= 55:
                yield {
                    0: DeltaToolCall(
                        name="list_propositions",
                        json_args='{"session": "s"}',
                        tool_call_id=f"tc-{calls}",
                    )
                }
            else:
                yield "Done"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (turn_service, session_id):
            run = await start(turn_service, session_id)
            assert run.task is not None
            await asyncio.wait_for(asyncio.shield(run.task), 30)
            saved = await turn_service.entries_store.list(session_id)
            last = saved[-1]
            assert isinstance(last, AssistantEntry)
            assert last.parts[-1].type == "text" and last.parts[-1].text == "Done"
            assert calls == 56

    asyncio.run(scenario())


def test_tool_call_flushes_message_update_before_tool_finishes(tmp_path: Path):
    async def scenario():
        from pydantic_ai.models.function import DeltaToolCall

        calls = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal calls
            calls += 1
            if calls == 1:
                yield {
                    0: DeltaToolCall(
                        name="list_propositions",
                        json_args='{"session": "s"}',
                        tool_call_id="tc-1",
                    )
                }
            else:
                yield "Done"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (turn_service, session_id):
            entered = asyncio.Event()
            release = asyncio.Event()
            original_read = turn_service.graph_store.read

            async def slow_read():
                entered.set()
                await release.wait()
                return await original_read()

            turn_service.graph_store.read = slow_read
            run = await start(turn_service, session_id)
            await asyncio.wait_for(entered.wait(), 3)

            seen_types: list[str] = []
            async for event in run.subscribe():
                seen_types.append(event.type)
                if (
                    event.type == "message_update"
                    and event.message
                    and any(
                        part.type == "tool_call"
                        and part.tool_name == "list_propositions"
                        for part in event.message.parts
                    )
                ):
                    break
            assert "results" not in seen_types
            assert run.pending is None
            release.set()
            await completed(run)

    asyncio.run(scenario())


def test_assistant_created_at_is_stamped_when_response_ends(tmp_path: Path):
    async def scenario():
        from datetime import UTC, datetime

        from pydantic_ai.models.function import DeltaToolCall

        calls = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal calls
            calls += 1
            if calls == 1:
                yield {
                    0: DeltaToolCall(
                        name="list_propositions",
                        json_args='{"session": "s"}',
                        tool_call_id="tc-1",
                    )
                }
            else:
                yield "Finished"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (turn_service, session_id):
            tool_entered = asyncio.Event()
            release_tool = asyncio.Event()
            original_read = turn_service.graph_store.read

            async def gated_read():
                tool_entered.set()
                await release_tool.wait()
                return await original_read()

            turn_service.graph_store.read = gated_read
            run = await start(turn_service, session_id)
            await asyncio.wait_for(tool_entered.wait(), 3)
            after_start = datetime.now(UTC)
            release_tool.set()
            await completed(run)

            saved = await turn_service.entries_store.list(session_id)
            reply = saved[-1]
            assert isinstance(reply, AssistantEntry)
            assert reply.created_at is not None
            assert reply.created_at >= after_start

    asyncio.run(scenario())


def test_completed_tool_call_id_flushes_while_sibling_tool_is_still_running(
    tmp_path: Path,
):
    async def scenario():
        from pydantic_ai.models.function import DeltaToolCall

        calls = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal calls
            calls += 1
            if calls == 1:
                yield {
                    0: DeltaToolCall(
                        name="ls",
                        json_args="{}",
                        tool_call_id="tc-fast",
                    ),
                    1: DeltaToolCall(
                        name="list_propositions",
                        json_args='{"session": "s"}',
                        tool_call_id="tc-slow",
                    ),
                }
            else:
                yield "Done"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (turn_service, session_id):
            entered = asyncio.Event()
            release = asyncio.Event()
            original_read = turn_service.graph_store.read

            async def slow_read():
                entered.set()
                await release.wait()
                return await original_read()

            turn_service.graph_store.read = slow_read
            run = await start(turn_service, session_id)
            await asyncio.wait_for(entered.wait(), 3)

            seen_types: list[str] = []

            async def wait_for_fast():
                async for event in run.subscribe():
                    seen_types.append(event.type)
                    if event.type == "message_update" and "tc-fast" in (
                        event.completed_tool_call_ids or []
                    ):
                        assert "tc-slow" not in (event.completed_tool_call_ids or [])
                        return
                raise AssertionError("stream ended before tc-fast completed")

            await asyncio.wait_for(wait_for_fast(), 3)
            assert "results" not in seen_types
            release.set()
            await completed(run)

    asyncio.run(scenario())
