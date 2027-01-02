import asyncio
import json
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path

import pytest
import uvicorn
from pydantic_ai import RunContext
from pydantic_ai.messages import BinaryContent, ToolReturnPart
from pydantic_ai.toolsets import FunctionToolset

import verstehen.session.turns as turns_module
from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.session.antigravity_turn import mcp_result
from verstehen.session.turns import TurnInput, TurnState
from verstehen.store.entries import (
    AssistantEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.settings import ModelPick
from verstehen.teaching.compaction import new_compaction_marker
from verstehen.teaching.questions.tools import ConversationAgentConfig

TOKEN = "test-token-" * 8
PICK = ModelPick(account="antigravity", model="gemini-4-neon", thinking_level="low")


@asynccontextmanager
async def running_app(
    tmp_path: Path,
    command: Path,
    idle_seconds: float | None = None,
    mode: str = "desktop",
):
    """The app served over real HTTP, so the fake `agy` can call its MCP endpoint."""
    script = tmp_path / "script.json"
    script.write_text("[]")
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    app = create_app(
        Settings(
            data_dir,
            desktop=mode == "desktop",
            server=mode == "server",
            token=TOKEN,
            fake_model_script=script,
            agy_command=command,
        )
    )
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning")
    )
    serving = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(15):
            while not server.started:
                await asyncio.sleep(0.01)
        service = app.state.antigravity_service
        service.set_api_port(server.servers[0].sockets[0].getsockname()[1])
        if idle_seconds is not None:
            service.idle_seconds = idle_seconds
        yield app
    finally:
        server.should_exit = True
        await serving


async def new_chat(app, pick: ModelPick = PICK) -> str:
    session = await app.state.session_service.create("Chat", pick, kind="chat")
    return session.id


async def say(app, session_id: str, text: str, type: str = "text") -> None:
    result = await app.state.turn_service.start(
        session_id,
        TurnInput(type=type, text=text),  # type: ignore[arg-type]
    )
    assert isinstance(result, TurnState) and result.run is not None
    assert result.run.task is not None
    await asyncio.wait_for(asyncio.shield(result.run.task), 20)


async def entries(app, session_id: str):
    return await app.state.turn_service.entries_store.list(session_id)


def events(log: Path) -> list[dict]:
    return [json.loads(line) for line in log.read_text().splitlines()]


LONG = "x" * 120


async def eventually(condition, seconds: float = 10):
    async with asyncio.timeout(seconds):
        while not await condition():
            await asyncio.sleep(0.02)


def logged(tmp_path: Path, event: str) -> list[dict]:
    return [item for item in events(tmp_path / "agy.jsonl") if item["event"] == event]


def conversations_started(tmp_path: Path) -> list[dict]:
    """The `agy` sessions that got our MCP server, not the model-list probes."""
    return [item for item in logged(tmp_path, "new_session") if item["mcp"]]


def kinds(saved) -> list[str]:
    return [entry.kind for entry in saved]


def test_a_turn_saves_replies_tool_results_and_usage(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(
                app,
                session_id,
                "THINK let me look\nSAY First.\n"
                'CALL prepare_session {"opening_prompt": "Learn graphs"}\n'
                f"SAY {LONG}",
            )
            saved = await entries(app, session_id)
            assert kinds(saved) == ["user", "assistant", "tool_result", "assistant"]
            first, result, last = saved[1:]
            assert isinstance(first, AssistantEntry) and isinstance(
                last, AssistantEntry
            )
            assert [part.type for part in first.parts] == [
                "thinking",
                "text",
                "tool_call",
            ]
            assert first.provider == "antigravity" and first.model == "gemini-4-neon"
            assert isinstance(result, ToolResultEntry)
            call = first.parts[2]
            assert isinstance(call, ToolCallPart)
            assert result.tool_call_id == call.tool_call_id
            assert isinstance(result.details, dict)
            assert result.details["opening_prompt"] == "Learn graphs"
            assert not result.is_error
            assert last.stop_reason == "stop"
            assert last.usage is not None
            assert last.usage.input_tokens > 0 and last.usage.output_tokens == 7
            usage = await app.state.turn_service.usage_store.list(session_id)
            assert [(row.account, row.model, row.role) for row in usage] == [
                ("antigravity", "gemini-4-neon", "chat")
            ]
            started = conversations_started(tmp_path)[0]
            assert "mainAgent: true" in started["agent"]
            assert started["mcp"][0]["url"].endswith("/api/antigravity/mcp")
            assert logged(tmp_path, "set_model")[0]["model"] == "gemini-4-neon-low"
            discovered = logged(tmp_path, "discovered")[0]
            assert "error" in discovered["discovery"]
            assert (
                discovered["initialized"]["result"]["protocolVersion"] == "2025-11-25"
            )
            assert "prepare_session" in discovered["tools"]
            [schema] = discovered["settings_schemas"]
            fields = schema["properties"]["items"]["items"]["properties"]
            assert (
                fields["folder_id"]["type"]
                == fields["instructions"]["type"]
                == "string"
            )

    asyncio.run(scenario())


def test_the_last_reply_records_the_context_size_as_its_input(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, f"SAY {LONG}")
            reply = (await entries(app, session_id))[-1]
            assert isinstance(reply, AssistantEntry) and reply.usage is not None
            assert (reply.usage.input_tokens, reply.usage.output_tokens) == (24, 7)

    asyncio.run(scenario())


def test_failed_and_invalid_tool_calls_are_saved_as_error_results(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(
                app,
                session_id,
                'CALL read_prompt {"path": "nope"}\nCALL read_prompt {}',
            )
            results = [
                entry
                for entry in await entries(app, session_id)
                if isinstance(entry, ToolResultEntry)
            ]
            assert [result.is_error for result in results] == [True, True]
            assert "Unknown prompt segment path" in results[0].text

    asyncio.run(scenario())


def test_parallel_identical_calls_each_get_their_own_result(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "PCALL list_prompts {}\nPCALL list_prompts {}")
            saved = await entries(app, session_id)
            assert kinds(saved)[:4] == [
                "user",
                "assistant",
                "tool_result",
                "tool_result",
            ]
            reply = saved[1]
            assert isinstance(reply, AssistantEntry)
            calls = [
                part.tool_call_id for part in reply.parts if part.type == "tool_call"
            ]
            assert len(calls) == 2
            assert sorted(entry.tool_call_id for entry in saved[2:4]) == sorted(calls)

    asyncio.run(scenario())


def test_a_tool_that_is_not_ours_is_denied_and_never_saved(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "FOREIGN run_shell_command\nSAY ok")
            saved = await entries(app, session_id)
            assert kinds(saved) == ["user", "assistant"]
            reply = saved[1]
            assert isinstance(reply, AssistantEntry)
            assert all(part.type != "tool_call" for part in reply.parts)

    asyncio.run(scenario())


def test_a_steer_reaches_agy_after_the_running_tool_and_is_saved_in_order(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch
):
    running = asyncio.Event()
    release = asyncio.Event()
    histories = []
    side_updates = turns_module.TurnService.side_updates

    async def track_side_updates(self, history, state, threads=None):
        if any(entry.kind == "tool_result" for entry in history):
            histories.append(kinds(history))
        return await side_updates(self, history, state, threads)

    monkeypatch.setattr(turns_module.TurnService, "side_updates", track_side_updates)

    async def hold() -> str:
        running.set()
        await release.wait()
        return "released"

    add_toolset(monkeypatch, FunctionToolset([hold]))

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id,
                TurnInput(type="text", text="SAY Before\nCALL hold {}"),
            )
            assert isinstance(result, TurnState) and result.run is not None
            run = result.run

            await asyncio.wait_for(running.wait(), 10)
            await app.state.turn_service.delivery_service.steer(
                session_id, "steer-1", "SAY Steered."
            )
            release.set()
            assert run.task is not None
            await asyncio.wait_for(asyncio.shield(run.task), 20)
            saved = await entries(app, session_id)
            assert kinds(saved) == [
                "user",
                "assistant",
                "tool_result",
                "user",
                "assistant",
            ]
            steer, reply = saved[3:]
            assert isinstance(steer, UserEntry) and steer.text == "SAY Steered."
            assert isinstance(reply, AssistantEntry)
            assert "Steered." in "".join(
                part.text for part in reply.parts if part.type == "text"
            )
            assert logged(tmp_path, "prompt")[1]["text"] == "SAY Steered."
            assert len(conversations_started(tmp_path)) == 1
            sequence = events(tmp_path / "agy.jsonl")
            steer_index = next(
                i
                for i, item in enumerate(sequence)
                if item["event"] == "prompt" and item["text"] == "SAY Steered."
            )
            result_index = next(
                i for i, item in enumerate(sequence) if item["event"] == "tool_result"
            )
            assert steer_index < result_index
            assert histories == [["user", "assistant", "tool_result", "user"]]

    asyncio.run(scenario())


def test_stop_during_text_saves_the_partial_reply_aborted_and_ends_the_process(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id, TurnInput(type="text", text="SAY partial\nSLEEP 30")
            )
            assert isinstance(result, TurnState) and result.run is not None
            run = result.run
            async for event in run.subscribe():
                if (
                    event.type == "message_update"
                    and event.message
                    and any(part.type == "text" for part in event.message.parts)
                ):
                    run.abort()
                    break
            assert run.task is not None
            await asyncio.wait_for(asyncio.shield(run.task), 20)
            reply = (await entries(app, session_id))[-1]
            assert isinstance(reply, AssistantEntry)
            assert reply.stop_reason == "aborted"
            assert isinstance(reply.parts[0], TextPart)
            assert "partial" in reply.parts[0].text
            assert logged(tmp_path, "cancel")
            assert app.state.antigravity_service.conversations == {}

    asyncio.run(scenario())


def test_stop_during_a_tool_saves_the_reply_aborted_and_ends_the_process(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch
):
    running = asyncio.Event()
    cancelled = asyncio.Event()
    cleaned = asyncio.Event()

    class SlowCleanup(FunctionToolset):
        async def __aexit__(self, *args):
            await asyncio.sleep(0.2)
            cleaned.set()

    async def hold() -> str:
        running.set()
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.set()
        return "done"

    add_toolset(monkeypatch, SlowCleanup([hold]))

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id, TurnInput(type="text", text="CALL hold {}")
            )
            assert isinstance(result, TurnState) and result.run is not None
            run = result.run
            await asyncio.wait_for(running.wait(), 10)
            run.abort()
            assert run.task is not None
            await asyncio.wait_for(asyncio.shield(run.task), 20)
            reply = (await entries(app, session_id))[1]
            assert isinstance(reply, AssistantEntry)
            assert reply.stop_reason == "aborted"
            assert app.state.antigravity_service.conversations == {}
            assert cancelled.is_set()
            assert cleaned.is_set()
            assert result.agy is not None
            assert not result.agy.handlers
            saved = await entries(app, session_id)
            assert len([entry for entry in saved if entry.kind == "tool_result"]) == 1

    asyncio.run(scenario())


def test_a_crashed_process_ends_the_reply_with_an_error_and_retry_reseeds(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "SAY Hi\nCRASH")
            reply = (await entries(app, session_id))[-1]
            assert isinstance(reply, AssistantEntry)
            assert reply.stop_reason == "error" and reply.error_text
            assert app.state.antigravity_service.conversations == {}
            await say(app, session_id, "", type="retry")
            assert len(conversations_started(tmp_path)) == 2

    asyncio.run(scenario())


def test_the_next_turn_continues_the_same_process_with_only_the_new_message(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "SAY one")
            await say(app, session_id, "SAY two")
            prompts = logged(tmp_path, "prompt")
            assert "Earlier in this conversation" not in prompts[0]["text"]
            assert prompts[1]["text"] == "SAY two"
            assert len(conversations_started(tmp_path)) == 1
            assert len({item["pid"] for item in prompts}) == 1

    asyncio.run(scenario())


def test_a_changed_model_starts_a_new_process_seeded_with_the_history(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "SAY one")
            other = ModelPick(
                account="antigravity", model="gemini-4-carbon", thinking_level="high"
            )
            await app.state.session_service.update(
                session_id, None, other, has_title=False
            )
            await say(app, session_id, "SAY two")
            second = logged(tmp_path, "prompt")[1]["text"]
            assert second.startswith("Earlier in this conversation")
            assert "User:\nSAY one" in second or "User: SAY one" in second
            assert second.endswith("The new message:\n\nSAY two")
            assert [item["model"] for item in logged(tmp_path, "set_model")] == [
                "gemini-4-neon-low",
                "gemini-4-carbon-high",
            ]
            assert len(app.state.antigravity_service.conversations) == 1

    asyncio.run(scenario())


def test_a_restarted_app_seeds_a_new_process_from_the_saved_history(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "SAY one")
        async with running_app(tmp_path, fake_agy()) as app:
            await say(app, session_id, "SAY two")
            second = logged(tmp_path, "prompt")[1]["text"]
            assert second.startswith("Earlier in this conversation")
            assert second.endswith("The new message:\n\nSAY two")
            assert len(conversations_started(tmp_path)) == 2

    asyncio.run(scenario())


def test_an_idle_conversation_is_closed(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy(), idle_seconds=0.2) as app:
            session_id = await new_chat(app)
            service = app.state.antigravity_service
            started = []
            start = service.start

            async def recording(*args, **kwargs):
                started.append(await start(*args, **kwargs))
                return started[-1]

            service.start = recording
            await say(app, session_id, "SAY one")
            (conversation,) = started
            await eventually(lambda: asyncio.sleep(0, not service.conversations))
            assert conversation.agy.process is not None
            await asyncio.wait_for(conversation.agy.process.wait(), 5)

    asyncio.run(scenario())


def test_deleting_the_session_closes_its_conversation(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "SAY one")
            await app.state.session_service.delete(session_id, "preserve-graph")
            assert app.state.antigravity_service.conversations == {}

    asyncio.run(scenario())


def post(url: str, token: str | None) -> int:
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode()
    request = urllib.request.Request(url, data=body, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as error:
        error.close()
        return error.code


def test_the_mcp_endpoint_accepts_only_the_token_of_a_running_turn(
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "SAY one")
            started = conversations_started(tmp_path)[0]
            url = started["mcp"][0]["url"]
            token = started["mcp"][0]["headers"][0]["value"].removeprefix("Bearer ")
            assert await asyncio.to_thread(post, url, token) == 401
            assert await asyncio.to_thread(post, url, "wrong") == 401
            assert await asyncio.to_thread(post, url, None) == 401

    asyncio.run(scenario())


def add_toolset(monkeypatch: pytest.MonkeyPatch, toolset: FunctionToolset) -> None:
    build = turns_module.build_chat

    def with_tools(config: ConversationAgentConfig, **kwargs):
        return build(replace(config, toolsets=(*config.toolsets, toolset)), **kwargs)

    monkeypatch.setattr(turns_module, "build_chat", with_tools)


@pytest.mark.parametrize("mode", ["server", "browser"])
def test_mcp_discovery_and_calls_work_without_code_sessions(
    tmp_path: Path, fake_agy, mode: str
):
    async def scenario():
        async with running_app(tmp_path, fake_agy(), mode=mode) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "CALL list_prompts {}")
            results = [
                entry
                for entry in await entries(app, session_id)
                if entry.kind == "tool_result"
            ]
            assert len(results) == 1 and not results[0].is_error
            started = conversations_started(tmp_path)[0]
            assert (
                await asyncio.to_thread(post, started["mcp"][0]["url"], "wrong") == 401
            )

    asyncio.run(scenario())


def test_one_toolset_run_preserves_state_and_owns_its_cleanup(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch
):
    lifecycle = []
    calls = []

    class StatefulTools(FunctionToolset):
        async def for_run(self, ctx):
            lifecycle.append(("run", asyncio.current_task()))
            return self

        async def __aenter__(self):
            lifecycle.append(("enter", asyncio.current_task()))
            return self

        async def __aexit__(self, *args):
            lifecycle.append(("exit", asyncio.current_task()))

    def count() -> str:
        calls.append(len(calls) + 1)
        return str(calls[-1])

    add_toolset(monkeypatch, StatefulTools([count]))

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "CALL count {}\nCALL count {}")
            results = [
                entry.text
                for entry in await entries(app, session_id)
                if entry.kind == "tool_result"
            ]
            assert results == ["1", "2"]
            assert [event for event, task in lifecycle] == ["run", "enter", "exit"]
            assert (
                len({task for event, task in lifecycle if event in ("enter", "exit")})
                == 1
            )

    asyncio.run(scenario())


def test_an_mcp_timeout_gets_one_error_result_and_cancels_the_execution(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch
):
    cancelled = asyncio.Event()

    async def hold() -> str:
        try:
            await asyncio.sleep(30)
        finally:
            cancelled.set()
        return "done"

    add_toolset(monkeypatch, FunctionToolset([hold]))

    async def scenario():
        async with running_app(tmp_path, fake_agy("--tool-timeout", "0.1")) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "CALL hold {}")
            results = [
                entry
                for entry in await entries(app, session_id)
                if entry.kind == "tool_result"
            ]
            assert len(results) == 1 and results[0].is_error
            assert cancelled.is_set()

    asyncio.run(scenario())


def test_a_tool_deadline_cancels_execution_and_later_plugin_tools_still_run(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch
):
    import verstehen.session.antigravity_turn as turn_module

    cancelled = asyncio.Event()
    side_effects = []

    async def hold() -> str:
        try:
            await asyncio.sleep(30)
            side_effects.append("late")
        finally:
            cancelled.set()
        return "done"

    async def next_tool() -> str:
        assert cancelled.is_set()
        side_effects.append("next")
        return "next tool ran"

    monkeypatch.setattr(turn_module, "TOOL_TIMEOUT_SECONDS", 0.1)
    add_toolset(monkeypatch, FunctionToolset([hold, next_tool]))

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "CALL hold {}\nCALL next_tool {}")
            saved = await entries(app, session_id)
            results = [entry for entry in saved if entry.kind == "tool_result"]
            assert len(results) == 2
            assert results[0].is_error and "took too long" in results[0].text
            assert not results[1].is_error and results[1].text == "next tool ran"
            assert side_effects == ["next"]
            responses = logged(tmp_path, "tool_result")
            assert responses[0]["response"]["result"]["isError"]
            assert "error" not in responses[0]["response"]

    asyncio.run(scenario())


def test_a_tool_waiting_behind_another_until_its_deadline_never_runs(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch
):
    import verstehen.session.antigravity_turn as turn_module

    side_effects = []

    async def waited() -> str:
        side_effects.append("ran")
        return "ran"

    add_toolset(monkeypatch, FunctionToolset([waited]))
    monkeypatch.setattr(turn_module, "TOOL_TIMEOUT_SECONDS", -1)

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "CALL waited {}")
            saved = await entries(app, session_id)
            result = next(entry for entry in saved if entry.kind == "tool_result")
            assert result.is_error and "took too long" in result.text
            assert side_effects == []

    asyncio.run(scenario())


def test_a_fatal_tool_error_reaches_the_turn_and_gets_one_result(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch
):
    def crash() -> str:
        raise RuntimeError("tool execution broke")

    add_toolset(monkeypatch, FunctionToolset([crash]))

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "CALL crash {}")
            saved = await entries(app, session_id)
            results = [entry for entry in saved if entry.kind == "tool_result"]
            assert len(results) == 1 and results[0].is_error
            reply = next(entry for entry in saved if entry.kind == "assistant")
            assert (
                reply.stop_reason == "error"
                and "tool execution broke" in reply.error_text
            )

    asyncio.run(scenario())


def test_a_lone_binary_tool_return_is_an_mcp_image():
    image = BinaryContent(data=b"image", media_type="image/png")
    part = ToolReturnPart("image", image, "c1")
    entry = ToolResultEntry(tool_call_id="c1", tool_name="image", text="image")
    result = mcp_result(entry, part)
    assert result.content[1].type == "image"
    assert result.content[1].data == "aW1hZ2U="


@pytest.mark.parametrize("with_usage", [True, False])
def test_context_size_is_published_before_message_end(
    tmp_path: Path, fake_agy, with_usage: bool
):
    async def scenario():
        async with running_app(
            tmp_path, fake_agy(*(() if with_usage else ("--no-usage",)))
        ) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id, TurnInput(type="text", text=f"SAY {LONG}")
            )
            assert isinstance(result, TurnState) and result.run is not None
            ended = []
            async for event in result.run.subscribe():
                if event.type == "message_end":
                    ended.append(event.message)
            reply = ended[-1]
            assert isinstance(reply, AssistantEntry) and reply.usage is not None
            assert reply.usage.context_tokens == 31
            assert reply.usage.output_tokens == (7 if with_usage else 0)
            saved = (await entries(app, session_id))[-1]
            assert saved.usage == reply.usage

    asyncio.run(scenario())


def test_turn_cache_tokens_do_not_inflate_reply_context_size(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(
            tmp_path,
            fake_agy("--cache-read-tokens", "500", "--cache-write-tokens", "40"),
        ) as app:
            session_id = await new_chat(app)
            await say(app, session_id, f"SAY {LONG}")
            saved = (await entries(app, session_id))[-1]
            assert isinstance(saved, AssistantEntry) and saved.usage is not None
            assert saved.usage.context_tokens == 31
            assert saved.usage.cache_read_tokens == 0
            assert saved.usage.cache_write_tokens == 0
            records = await app.state.turn_service.usage_store.list(session_id)
            assert len(records) == 1
            assert records[0].cache_read_tokens == 500
            assert records[0].cache_write_tokens == 40

    asyncio.run(scenario())


@pytest.mark.parametrize("stop_reason", ["end_turn", "max_tokens"])
def test_a_final_tool_reply_publishes_final_usage_and_stop_reason(
    tmp_path: Path, fake_agy, stop_reason: str
):
    async def scenario():
        async with running_app(
            tmp_path, fake_agy("--tool-result-only", "--stop-reason", stop_reason)
        ) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id,
                TurnInput(type="text", text=f"SAY {LONG}\nCALL list_prompts {{}}"),
            )
            assert isinstance(result, TurnState) and result.run is not None
            ended = []
            async for event in result.run.subscribe():
                if event.type == "message_end":
                    ended.append(event.message)
            assert len(ended) == 1
            reply = ended[0]
            assert isinstance(reply, AssistantEntry) and reply.usage is not None
            assert reply.usage.context_tokens == 31
            assert reply.usage.output_tokens == 7
            assert reply.usage.reasoning_tokens == 3
            assert reply.stop_reason == (
                "length" if stop_reason == "max_tokens" else "stop"
            )
            saved = (await entries(app, session_id))[1]
            assert saved == reply

    asyncio.run(scenario())


def test_compaction_reseeds_the_conversation_with_the_summary(tmp_path: Path, fake_agy):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            await say(app, session_id, "SAY old")
            saved = await entries(app, session_id)
            checkpoint = new_compaction_marker(
                "A compacted history.",
                saved[-1],
                saved[0],
                50,
                "antigravity:gemini-4-neon",
            )
            await app.state.turn_service.entries_store.append(session_id, [checkpoint])
            await say(app, session_id, "SAY next")
            assert len(conversations_started(tmp_path)) == 2
            prompt = logged(tmp_path, "prompt")[-1]["text"]
            assert "A compacted history." in prompt
            assert prompt.endswith("The new message:\n\nSAY next")

    asyncio.run(scenario())


def test_stop_bounds_a_blocked_cancel_writer_and_revokes_the_token_first(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch
):
    import verstehen.session.antigravity_turn as turn_module
    from verstehen.providers.antigravity.client import AgyProcess

    cancelling = asyncio.Event()

    async def blocked_cancel(self):
        cancelling.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(AgyProcess, "cancel", blocked_cancel)
    monkeypatch.setattr(turn_module, "CANCEL_GRACE_SECONDS", 0.1)

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id, TurnInput(type="text", text="SAY Partial\nSLEEP 30")
            )
            assert isinstance(result, TurnState) and result.run is not None
            run = result.run
            async for event in run.subscribe():
                if (
                    event.type == "message_update"
                    and event.message
                    and event.message.parts
                ):
                    run.abort()
                    break
            await asyncio.wait_for(cancelling.wait(), 5)
            conversation = app.state.antigravity_service.conversations[session_id]
            assert (
                app.state.antigravity_service.tools_for_token(conversation.token)
                is None
            )
            assert run.task is not None
            await asyncio.wait_for(asyncio.shield(run.task), 2)
            assert conversation.agy.process.returncode is not None
            assert conversation.agy.directory is None
            assert app.state.antigravity_service.conversations == {}

    asyncio.run(scenario())


@pytest.mark.parametrize("expired_batch", [False, True])
def test_calls_arriving_during_execution_share_the_next_tool_batch(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch, expired_batch: bool
):
    running = asyncio.Event()
    release = asyncio.Event()
    steps = {}

    async def hold(ctx: RunContext[None], value: int) -> str:
        steps[value] = ctx.run_step
        if value == 0:
            running.set()
            await release.wait()
        return str(value)

    add_toolset(monkeypatch, FunctionToolset([hold]))
    from verstehen.session.antigravity_turn import AgyTurn

    mcp_call = AgyTurn.mcp_call

    async def arrive_during_execution(self, name, arguments):
        if arguments["value"] != 0:
            await running.wait()
        return await mcp_call(self, name, arguments)

    monkeypatch.setattr(AgyTurn, "mcp_call", arrive_during_execution)

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id,
                TurnInput(
                    type="text",
                    text='PCALL hold {"value": 0}\nPCALL hold {"value": 1}\nPCALL hold {"value": 2}\nSLEEP 0.1\nSAY Done',
                ),
            )
            assert (
                isinstance(result, TurnState)
                and result.agy is not None
                and result.run is not None
            )
            agy = result.agy
            await asyncio.wait_for(running.wait(), 10)
            await eventually(lambda: asyncio.sleep(0, len(agy.handlers) == 3))
            assert steps == {0: steps[0]}
            if expired_batch:
                for call in list(agy.calls.values())[1:]:
                    agy.tool_update(call.id, "failed")
                await eventually(
                    lambda: asyncio.sleep(
                        0, all(call.done for call in list(agy.calls.values())[1:])
                    )
                )
            release.set()
            assert result.run.task is not None
            await asyncio.wait_for(asyncio.shield(result.run.task), 10)
            if expired_batch:
                assert steps == {0: steps[0]}
            else:
                assert steps[1] == steps[2] > steps[0]
            saved = await entries(app, session_id)
            results = [entry for entry in saved if entry.kind == "tool_result"]
            assert len(results) == 3
            assert sum(entry.is_error for entry in results) == (
                2 if expired_batch else 0
            )
            assert all(
                entry.stop_reason == "stop"
                for entry in saved
                if entry.kind == "assistant"
            )

    asyncio.run(scenario())


def test_antigravity_chat_can_propose_graph_edits_that_only_apply_writes(
    tmp_path, fake_agy
):
    from verstehen.session.proposals import ProposalOutcome
    from verstehen.store.graph import GraphNode

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            graph = app.state.extraction_service.graph_store
            async with graph.transaction() as ledger:
                ledger.nodes.append(
                    GraphNode(id="n_a", name="Original", statement="A true statement.")
                )
            sid = await new_chat(app)
            arguments = json.dumps(
                {
                    "summary": "Clarify the label",
                    "items": [
                        {"kind": "edit_idea", "node_id": "n_a", "name": "Clear label"}
                    ],
                }
            )
            await say(
                app,
                sid,
                f"CALL propose_graph_changes {arguments}\nSAY Review the card.",
            )
            result = next(
                e for e in await entries(app, sid) if isinstance(e, ToolResultEntry)
            )
            assert result.tool_name == "propose_graph_changes" and not result.is_error
            assert (await graph.read()).nodes[0].name == "Original"
            outcome = await app.state.graph_proposal_service.apply(
                sid, result.tool_call_id, ["item-1"]
            )
            assert (
                isinstance(outcome, ProposalOutcome)
                and outcome.items[0].status == "applied"
            )
            assert (await graph.read()).nodes[0].name == "Clear label"

    asyncio.run(scenario())
