import asyncio
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_turns import (
    completed,
    session_service_for,
    turn_service_context,
)
from backend.tests.teaching.test_teaching_flow import probe_assessment
from verstehen.session.jobs import JobService
from verstehen.session.results import Refused
from verstehen.session.turns import TurnInput, TurnState
from verstehen.store.entries import (
    AssistantEntry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.store.jobs import JobDelivery, JobPatch
from verstehen.teaching.phases import LEGACY_PROBE_DONE_ACK, handoff_owed


@pytest.mark.parametrize("trigger", ["session read", "job list", "job wake"])
def test_idle_probe_handoff_recovers_once(tmp_path: Path, trigger: str):
    async def scenario():
        started = asyncio.Event()
        finish = asyncio.Event()
        requests = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal requests
            requests += 1
            assert "plan_init" in {tool.name for tool in info.function_tools}
            started.set()
            await finish.wait()
            yield "The teacher is ready."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            await service.entries_store.append(session_id, probe_assessment())
            sessions = session_service_for(service)
            delivery = service.delivery_service
            jobs = JobService(
                service.sessions_store,
                service.jobs_store,
                service.job_runner,
                service.runtimes,
                delivery,
            )
            if trigger == "job wake":
                delivery.focus["open-lesson"] = (1, session_id)
                job = await service.jobs_store.create(
                    session_id, "research", "research-call", {"question": "Why?"}
                )
                await service.jobs_store.update(
                    job.id,
                    JobPatch(
                        status="done",
                        delivery=JobDelivery(kind="abort", status="pending"),
                    ),
                )
                await asyncio.gather(
                    delivery.pump(session_id), delivery.pump(session_id)
                )
            elif trigger == "job list":
                result = await jobs.list(session_id)
                assert not isinstance(result, Refused) and result.turn_in_flight
            else:
                result = await sessions.get(session_id)
                assert not isinstance(result, Refused) and result.turn_in_flight

            await asyncio.wait_for(started.wait(), 3)
            run = service.runtimes.get(session_id).run
            assert run is not None
            await asyncio.gather(
                sessions.get(session_id),
                jobs.list(session_id),
                delivery.pump(session_id),
            )
            assert service.runtimes.get(session_id).run is run
            finish.set()
            await completed(run)

            await sessions.get(session_id)
            await jobs.list(session_id)
            await delivery.pump(session_id)
            entries = await service.entries_store.list(session_id)
            markers = [
                entry.marker_type for entry in entries if isinstance(entry, MarkerEntry)
            ]
            assert markers == (
                ["probe-handoff", "subagent-abort"]
                if trigger == "job wake"
                else ["probe-handoff"]
            )
            assert requests == 1

    asyncio.run(scenario())


def test_probe_handoff_waits_for_background_consent_and_starts_once_when_enabled(
    tmp_path: Path,
):
    async def scenario():
        requests = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal requests
            requests += 1
            assert "plan_init" in {tool.name for tool in info.function_tools}
            yield "The teacher is ready."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            allow_background = False

            async def admit(purpose, account):
                del account
                return purpose != "background" or allow_background

            service.provider_policy.admit = admit
            await service.entries_store.append(session_id, probe_assessment())
            sessions = session_service_for(service)
            delivery = service.delivery_service
            jobs = JobService(
                service.sessions_store,
                service.jobs_store,
                service.job_runner,
                service.runtimes,
                delivery,
            )

            events: list[str] = []
            original_publish = service.notifications.publish

            def capture(event):
                events.append(event.type)
                original_publish(event)

            service.notifications.publish = capture

            await sessions.get(session_id)
            await jobs.list(session_id)
            await delivery.pump_all()
            assert requests == 0
            assert "turn-settled" not in events
            assert service.runtimes.get(session_id).failure is None
            assert handoff_owed(await service.entries_store.list(session_id))

            allow_background = True
            await delivery.pump_all()
            run = service.runtimes.get(session_id).run
            assert run is not None
            await completed(run)
            await delivery.pump_all()
            assert requests == 1
            assert not handoff_owed(await service.entries_store.list(session_id))

    asyncio.run(scenario())


def test_legacy_send_to_user_closing_recovers_probe_handoff(tmp_path: Path):
    async def scenario():
        requests = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal requests
            requests += 1
            assert "plan_init" in {tool.name for tool in info.function_tools}
            yield "The teacher is ready."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            owner, ack = probe_assessment()
            assert isinstance(ack, ToolResultEntry)
            legacy_ack = ack.model_copy(update={"text": LEGACY_PROBE_DONE_ACK})
            entries = [
                owner,
                legacy_ack,
                AssistantEntry(
                    parts=[
                        ToolCallPart(
                            tool_call_id="send-1",
                            tool_name="send_to_user",
                            arguments={"message": "Handing off to teaching now."},
                        )
                    ]
                ),
                ToolResultEntry(
                    tool_call_id="send-1",
                    tool_name="send_to_user",
                    text="Delivered.",
                ),
                AssistantEntry(
                    parts=[
                        ToolCallPart(
                            tool_call_id="send-2",
                            tool_name="send_to_user",
                            arguments={"message": "Ready to plan."},
                        )
                    ]
                ),
                ToolResultEntry(
                    tool_call_id="send-2",
                    tool_name="send_to_user",
                    text="Delivered.",
                ),
                AssistantEntry(parts=[]),
            ]
            assert handoff_owed(entries)
            await service.entries_store.append(session_id, entries)
            sessions = session_service_for(service)
            result = await sessions.get(session_id)
            assert not isinstance(result, Refused) and result.turn_in_flight
            run = service.runtimes.get(session_id).run
            assert run is not None
            await completed(run)
            assert requests == 1
            assert not handoff_owed(await service.entries_store.list(session_id))

    asyncio.run(scenario())


def test_pump_all_does_not_start_unopened_lesson_handoffs(tmp_path: Path):
    async def scenario():
        requests = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal requests
            requests += 1
            yield "The teacher is ready."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            await service.entries_store.append(session_id, probe_assessment())
            await service.delivery_service.pump_all()
            assert requests == 0
            assert service.runtimes.get(session_id).run is None
            assert handoff_owed(await service.entries_store.list(session_id))

    asyncio.run(scenario())


def test_legacy_length_truncated_closing_recovers_probe_handoff(tmp_path: Path):
    async def scenario():
        requests = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal requests
            requests += 1
            assert "plan_init" in {tool.name for tool in info.function_tools}
            yield "The teacher is ready."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            owner, ack = probe_assessment()
            assert isinstance(ack, ToolResultEntry)
            legacy_ack = ack.model_copy(update={"text": LEGACY_PROBE_DONE_ACK})
            entries = [
                owner,
                legacy_ack,
                AssistantEntry(
                    parts=[TextPart(text="Handing off to the teacher now...")],
                    stop_reason="length",
                ),
            ]
            assert handoff_owed(entries)
            await service.entries_store.append(session_id, entries)
            result = await session_service_for(service).get(session_id)
            assert not isinstance(result, Refused) and result.turn_in_flight
            run = service.runtimes.get(session_id).run
            assert run is not None
            await completed(run)
            assert requests == 1
            assert not handoff_owed(await service.entries_store.list(session_id))

    asyncio.run(scenario())


def test_retry_after_failed_legacy_closing_saves_handoff_marker(tmp_path: Path):
    async def scenario():
        requests = 0

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            nonlocal requests
            requests += 1
            assert "plan_init" in {tool.name for tool in info.function_tools}
            yield "The teacher is ready."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):
            owner, ack = probe_assessment()
            assert isinstance(ack, ToolResultEntry)
            legacy_ack = ack.model_copy(update={"text": LEGACY_PROBE_DONE_ACK})
            entries = [
                owner,
                legacy_ack,
                AssistantEntry(
                    parts=[],
                    stop_reason="error",
                    error_message="Network drop",
                ),
            ]
            await service.entries_store.append(session_id, entries)
            result = await service.start(session_id, TurnInput(type="retry"))
            assert isinstance(result, TurnState) and result.run is not None
            await completed(result.run)
            saved = await service.entries_store.list(session_id)
            markers = [
                entry.marker_type for entry in saved if isinstance(entry, MarkerEntry)
            ]
            assert markers == ["probe-handoff"]
            assert requests == 1
            assert not handoff_owed(saved)

    asyncio.run(scenario())


def test_deleted_session_is_removed_from_held_handoffs(tmp_path: Path):
    async def scenario():
        async def stream(messages: list[ModelMessage], info: AgentInfo):
            yield "The teacher is ready."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, session_id):

            async def deny(purpose, account):
                del account
                return purpose != "background"

            service.provider_policy.admit = deny
            await service.entries_store.append(session_id, probe_assessment())
            await session_service_for(service).get(session_id)
            assert session_id in service.delivery_service._held_handoffs

            service.runtimes.get(session_id).deleted = True
            await service.delivery_service.pump_all()
            assert session_id not in service.delivery_service._held_handoffs

    asyncio.run(scenario())
