"""The installed `codex` against a local mock Responses API: the behavior our Codex model relies on."""

import asyncio
import io
import json
import threading
from collections.abc import Iterator
from compression import zstd
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pydantic_ai import BinaryContent
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    SystemPromptPart,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.native_tools import WebSearchTool
from pydantic_ai.tools import ToolDefinition

from backend.tests.providers.test_codex import ask, called, opening, result, user
from verstehen.providers.codex.binary import MIN_VERSION, read_version, resolve_binary
from verstehen.providers.codex.catalog import MODEL_PATCH
from verstehen.providers.codex.client import TOOL_CALL, CodexClient
from verstehen.providers.codex.conversations import CodexConversationPool
from verstehen.providers.codex.errors import CodexError
from verstehen.providers.codex.model import CodexModel

CODEX = resolve_binary()
pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(CODEX is None, reason="the Codex CLI is not installed"),
]
PARAMETERS = ModelRequestParameters(
    function_tools=[
        ToolDefinition(
            name=name, parameters_json_schema={"type": "object", "properties": {}}
        )
        for name in ("look", "ask")
    ]
)
CONFIG = """model_provider = "mock"
[model_providers.mock]
name = "mock"
base_url = "http://127.0.0.1:{port}/v1"
wire_api = "responses"
requires_openai_auth = false
"""


def message(text: str) -> dict[str, Any]:
    content = [{"type": "output_text", "text": text}]
    return {"type": "message", "role": "assistant", "id": "msg", "content": content}


def function_call(name: str, call_id: str) -> dict[str, Any]:
    fields = {"id": f"fc_{call_id}", "name": name, "arguments": "{}"}
    return {"type": "function_call", "call_id": call_id, **fields}


class MockResponses(ThreadingHTTPServer):
    """Answers each model request with the next scripted output, and keeps the request bodies.
    A script item that is a string is refused with HTTP 400 and that message.
    """

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), MockHandler)
        self.bodies: list[dict[str, Any]] = []
        self.script: list[list[dict[str, Any]] | str] = []
        self.input_tokens = 10


class MockHandler(BaseHTTPRequestHandler):
    @property
    def api(self) -> MockResponses:
        assert isinstance(self.server, MockResponses)
        return self.server

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        self.reply(404, "application/json", b"{}")

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["content-length"]))
        if self.headers.get("content-encoding") == "zstd":
            body = zstd.decompress(body)
        self.api.bodies.append(json.loads(body))
        script = self.api.script
        output = script.pop(0) if script else [message("done")]
        if isinstance(output, str):
            error = {"error": {"message": output, "code": output}}
            self.reply(400, "application/json", json.dumps(error).encode())
            return
        stream = "".join(
            f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"
            for event in self.events(output)
        )
        self.reply(200, "text/event-stream", stream.encode())

    def events(self, output: list[dict[str, Any]]) -> Iterator[dict[str, Any]]:
        yield {"type": "response.created", "response": {"id": "resp"}}
        for index, item in enumerate(output):
            for step in ("added", "done"):
                event = {"output_index": index, "item": item}
                yield {"type": f"response.output_item.{step}", **event}
        tokens = self.api.input_tokens
        usage = {
            "input_tokens": tokens,
            "input_tokens_details": {"cached_tokens": 4},
            "output_tokens": 5,
            "output_tokens_details": {"reasoning_tokens": 0},
            "total_tokens": tokens + 5,
        }
        response = {"id": "resp", "output": output, "usage": usage}
        yield {"type": "response.completed", "response": response}

    def reply(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[MockResponses]:
    """The mock API; a dead proxy keeps Codex from reaching anything else."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://127.0.0.1:9")
        monkeypatch.setenv(name.lower(), "http://127.0.0.1:9")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "127.0.0.1")
    with MockResponses() as server:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        yield server
        server.shutdown()
        thread.join()


@asynccontextmanager
async def real_model(api: MockResponses, home: Path):
    home.mkdir()
    (home / "config.toml").write_text(CONFIG.format(port=api.server_port))
    client = CodexClient(home, lambda: CODEX)
    pool = CodexConversationPool()
    try:
        slug = (await client.catalog()).models[0].id
        yield CodexModel(client, pool, slug, "low")
    finally:
        await pool.close()
        await client.close()


def run(api: MockResponses, tmp_path: Path, scenario):
    async def with_model():
        assert CODEX is not None
        version = await read_version(CODEX)
        if version is None or version < MIN_VERSION:
            pytest.skip("the installed Codex is older than Verstehen supports")
        async with real_model(api, tmp_path / "codex-home") as model:
            return await asyncio.wait_for(scenario(model), 60)

    return asyncio.run(with_model())


def said(body: dict[str, Any], *roles: str) -> list[str]:
    return [
        block["text"]
        for item in body["input"]
        if item["type"] == "message" and item["role"] in roles
        for block in item["content"]
        if "text" in block
    ]


def test_the_model_gets_only_our_instructions_and_tools_with_parallel_calls(
    api: MockResponses, tmp_path: Path
):
    reply = run(
        api, tmp_path, lambda model: ask(model, [opening()], parameters=PARAMETERS)
    )
    assert reply.text == "done"
    assert (reply.usage.input_tokens, reply.usage.cache_read_tokens) == (10, 4)
    (body,) = api.bodies
    assert [tool.get("name") or tool["type"] for tool in body["tools"]] == [
        "look",
        "ask",
    ]
    assert body["parallel_tool_calls"] is True
    assert body["reasoning"]["effort"] == "low"
    instructions = [body.get("instructions") or "", *said(body, "developer", "system")]
    assert "".join(instructions) == "Be a tutor."
    assert said(body, "user") == ["Hello"]


def test_parallel_calls_are_held_then_answered_after_steered_text(
    api: MockResponses, tmp_path: Path
):
    api.script = [[function_call("look", "a"), function_call("ask", "b")]]

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history, parameters=PARAMETERS))
        assert called(history[-1]) == ["a", "b"]
        await asyncio.sleep(0.5)
        assert len(api.bodies) == 1
        parts = [result("one", "a"), result("two", "b"), UserPromptPart("And this")]
        history.append(ModelRequest(parts=parts))
        assert (await ask(model, history, parameters=PARAMETERS)).text == "done"

    run(api, tmp_path, scenario)
    assert len(api.bodies) == 2
    items = api.bodies[1]["input"]
    outputs = {
        item["call_id"]: str(item["output"])
        for item in items
        if item["type"] == "function_call_output"
    }
    assert "one" in outputs["a"] and "two" in outputs["b"]
    assert said(api.bodies[1], "user") == ["Hello", "And this"]
    assert items[-1]["type"] == "message"


def test_an_injected_result_is_continued_by_a_turn_without_input(
    api: MockResponses, tmp_path: Path
):
    api.script = [[function_call("look", "a")]]
    png = io.BytesIO()
    Image.new("RGB", (10, 10), "white").save(png, format="PNG")
    picture = BinaryContent(png.getvalue(), media_type="image/png")

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history, parameters=PARAMETERS))
        await model.pool.close()
        history.append(ModelRequest(parts=[result(["late", picture], "a")]))
        assert (await ask(model, history, parameters=PARAMETERS)).text == "done"

    run(api, tmp_path, scenario)
    assert len(api.bodies) == 2
    last = api.bodies[1]["input"][-1]
    assert last["type"] == "function_call_output"
    assert "late" in str(last["output"]) and "input_image" in str(last["output"])
    assert said(api.bodies[1], "user") == ["Hello"]


@pytest.mark.parametrize(
    ("window", "compacts"),
    [(272_000, True), (872_000, False), (1_000_000_000, False)],
)
def test_the_raised_window_prevents_compaction(
    api: MockResponses, tmp_path: Path, monkeypatch, window, compacts
):
    monkeypatch.setitem(MODEL_PATCH, "context_window", window)
    monkeypatch.setitem(MODEL_PATCH, "max_context_window", window)
    api.input_tokens = 300_000

    async def scenario(model):
        history: list[ModelMessage] = [opening()]
        history.append(await ask(model, history, parameters=PARAMETERS))
        history.append(user("More"))
        if compacts:
            with pytest.raises(CodexError, match="context window"):
                await ask(model, history, parameters=PARAMETERS)
        else:
            await ask(model, history, parameters=PARAMETERS)
            assert len(api.bodies) == 2
            assert said(api.bodies[1], "user") == ["Hello", "More"]

    run(api, tmp_path, scenario)


def test_the_raw_events_arrive_in_the_order_we_rely_on(
    api: MockResponses, tmp_path: Path
):
    api.script = [[message("Look:"), function_call("look", "a")]]
    tool = {
        "type": "function",
        "name": "look",
        "description": "",
        "inputSchema": {"type": "object", "properties": {}},
    }

    async def scenario(model):
        thread = await model.client.start_thread(model.model, "Base", [tool])
        await thread.start_turn([{"type": "text", "text": "Hi"}], model.model, "low")
        seen = []
        async with asyncio.timeout(10):
            while TOOL_CALL not in seen or "rawResponse/completed" not in seen:
                event = await thread.events.get()
                item = event["params"].get("item") or {}
                if event["method"] == TOOL_CALL:
                    assert event["params"]["callId"] == "a"
                if item.get("type") == "function_call":
                    assert item["call_id"] == "a"
                seen.append(
                    f"raw {item['type']}"
                    if event["method"] == "rawResponseItem/completed"
                    else event["method"]
                )
        await thread.unsubscribe()
        thread.forget()
        return seen

    seen = run(api, tmp_path, scenario)
    raw = ["turn/started", "raw message", "raw function_call"]
    assert [seen.index(name) for name in raw] == sorted(map(seen.index, raw))
    assert [
        name
        for name in seen
        if name in {"raw function_call", "rawResponse/completed", TOOL_CALL}
    ] in (
        ["raw function_call", "rawResponse/completed", TOOL_CALL],
        ["raw function_call", TOOL_CALL, "rawResponse/completed"],
    )


def test_a_tool_codex_was_not_given_fails_the_request(
    api: MockResponses, tmp_path: Path
):
    api.script = [[function_call("shell", "a")]]
    with pytest.raises(CodexError, match="did not give it: shell"):
        run(api, tmp_path, lambda model: ask(model, [opening()]))


def test_a_refused_reasoning_item_is_recognised_and_dropped(
    api: MockResponses, tmp_path: Path
):
    api.script = ["invalid_encrypted_content"]
    assert run(api, tmp_path, lambda model: ask(model, [opening()])).text == "done"
    assert len(api.bodies) == 2


def test_web_search_is_offered_only_on_request(api: MockResponses, tmp_path: Path):
    parameters = ModelRequestParameters(
        function_tools=PARAMETERS.function_tools, native_tools=[WebSearchTool()]
    )
    search = {"type": "web_search_call", "id": "ws", "status": "completed"}
    api.script = [
        [{**search, "action": {"type": "search", "query": "x"}}, message("Found")]
    ]
    history = [ModelRequest(parts=[SystemPromptPart("Base"), UserPromptPart("Hi")])]

    reply = run(api, tmp_path, lambda model: ask(model, history, parameters=parameters))
    assert reply.text == "Found"
    tools = [tool.get("name") or tool["type"] for tool in api.bodies[0]["tools"]]
    assert tools == ["look", "ask", "web_search"]
