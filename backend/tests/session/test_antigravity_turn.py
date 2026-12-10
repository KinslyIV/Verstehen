import asyncio
import json
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import uvicorn

from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.session.antigravity_turn import AgyTurn
from verstehen.session.turns import Continue, TurnInput
from verstehen.store.entries import (
    AssistantEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.settings import ModelPick

TOKEN = "test-token-" * 8
PICK = ModelPick(account="antigravity", model="gemini-4-neon", thinking_level="low")


@asynccontextmanager
async def running_app(tmp_path: Path, command: Path, idle_seconds: float | None = None):
    """The app served over real HTTP, so the fake `agy` can call its MCP endpoint."""
    script = tmp_path / "script.json"
    script.write_text("[]")
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    app = create_app(
        Settings(
            data_dir,
            desktop=True,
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
    assert isinstance(result, Continue) and result.state.run is not None
    assert result.state.run.task is not None
    await asyncio.wait_for(asyncio.shield(result.state.run.task), 20)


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
    tmp_path: Path, fake_agy
):
    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id,
                TurnInput(
                    type="text", text="SAY Before\nSLEEP 1\nCALL list_prompts {}"
                ),
            )
            assert isinstance(result, Continue) and result.state.run is not None
            run = result.state.run

            async def prompted():
                return bool(logged(tmp_path, "prompt"))

            await eventually(prompted)
            await app.state.turn_service.delivery_service.steer(
                session_id, "steer-1", "SAY Steered."
            )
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
            assert isinstance(result, Continue) and result.state.run is not None
            run = result.state.run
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
    execute = AgyTurn.execute

    async def slow(self, *args, **kwargs):
        running.set()
        await asyncio.sleep(30)
        return await execute(self, *args, **kwargs)

    monkeypatch.setattr(AgyTurn, "execute", slow)

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            session_id = await new_chat(app)
            result = await app.state.turn_service.start(
                session_id, TurnInput(type="text", text="CALL list_prompts {}")
            )
            assert isinstance(result, Continue) and result.state.run is not None
            run = result.state.run
            await asyncio.wait_for(running.wait(), 10)
            run.abort()
            assert run.task is not None
            await asyncio.wait_for(asyncio.shield(run.task), 20)
            reply = (await entries(app, session_id))[1]
            assert isinstance(reply, AssistantEntry)
            assert reply.stop_reason == "aborted"
            assert app.state.antigravity_service.conversations == {}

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
            await app.state.session_service.set_model(session_id, other)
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
            await say(app, session_id, "SAY one")
            service = app.state.antigravity_service
            conversation = service.conversations[session_id]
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
