"""What a Claude Code request sends to the SDK and what its stream becomes."""

import asyncio
import base64
import json
import re
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ProcessError, ResultError, ResultMessage, StreamEvent
from pydantic import BaseModel
from pydantic_ai import Agent, BinaryContent, Tool
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelTimeoutError,
    UserError,
)
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    SystemPromptPart,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.settings import ModelSettings
from pydantic_ai.tools import ToolDefinition

from verstehen.providers.claude_code import _transport
from verstehen.providers.claude_code.adapter import lockdown_options
from verstehen.providers.claude_code.model import ClaudeCodeModel

PNG = b"\x89PNG\r\n\x1a\nimage"
PDF = b"%PDF-1.7 document"
TEXT_EVENTS: list[dict[str, Any]] = [
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text"}},
    {
        "type": "content_block_delta",
        "index": 0,
        "delta": {"type": "text_delta", "text": "Hello"},
    },
    {"type": "content_block_stop", "index": 0},
]


def encoded(data: bytes) -> str:
    return base64.b64encode(data).decode()


class Sdk:
    """Stands in for the SDK's `query`: records what it is given and replays events."""

    def __init__(self) -> None:
        self.frames: list[dict[str, Any]] = []
        self.options: Any = None
        self.tools: list[Any] = []
        self.blocks = TEXT_EVENTS
        self.delta: dict[str, Any] = {"stop_reason": "end_turn"}
        self.usage: dict[str, Any] = {"input_tokens": 11, "output_tokens": 7}
        self.error: dict[str, Any] | None = None
        self.plan = "pro"

    async def inspect(self, _: object) -> dict[str, Any]:
        return {"account": {"apiProvider": "firstParty", "subscriptionType": self.plan}}

    async def query(self, prompt: Any, options: Any):
        self.options = options
        async for frame in prompt:
            self.frames.append(frame)
            if frame.get("shouldQuery") is False:
                yield self.result(turns=0)
        events = [
            {
                "type": "message_start",
                "message": {
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-haiku-4-5",
                    "content": [],
                    "usage": {"input_tokens": 5, "output_tokens": 0},
                },
            },
            *self.blocks,
            {"type": "message_delta", "delta": self.delta, "usage": {}},
            {"type": "message_stop"},
        ]
        if self.error is not None:
            events = [events[0], self.error]
        for event in events:
            yield StreamEvent(uuid="event", session_id="test", event=event)
        yield self.result(turns=1)

    def result(self, *, turns: int) -> ResultMessage:
        return ResultMessage(
            subtype="success",
            duration_ms=1,
            duration_api_ms=1,
            is_error=False,
            num_turns=turns,
            session_id="test",
            usage=self.usage,
        )

    @property
    def extra_body(self) -> dict[str, Any]:
        return json.loads(self.options.env["CLAUDE_CODE_EXTRA_BODY"])


@pytest.fixture
def sdk(monkeypatch: pytest.MonkeyPatch) -> Sdk:
    fake = Sdk()
    create_server = _transport.create_sdk_mcp_server

    def record_server(name: str, tools: list[Any]) -> Any:
        fake.tools = tools
        return create_server(name, tools=tools)

    monkeypatch.setattr(_transport, "inspect_cli", fake.inspect)
    monkeypatch.setattr(_transport, "_query", fake.query)
    monkeypatch.setattr(_transport, "create_sdk_mcp_server", record_server)
    return fake


@pytest.fixture
def model(tmp_path: Path) -> ClaudeCodeModel:
    options = lockdown_options(tmp_path / "claude", str(tmp_path), "low")
    return ClaudeCodeModel("haiku", sdk_options=options)


def run(
    model: ClaudeCodeModel,
    messages: list[ModelMessage],
    settings: ModelSettings | None = None,
    parameters: ModelRequestParameters | None = None,
) -> ModelResponse:
    async def request() -> ModelResponse:
        parameters_ = parameters or ModelRequestParameters()
        return await model.request(
            model.prepare_messages(messages, parameters_), settings, parameters_
        )

    return asyncio.run(request())


def hello() -> list[ModelMessage]:
    return [ModelRequest.user_text_prompt("Hello")]


def test_history_reaches_the_sdk_as_native_messages(sdk: Sdk, model: ClaudeCodeModel):
    history: list[ModelMessage] = [
        ModelRequest(
            parts=[
                SystemPromptPart("System rule."),
                UserPromptPart(
                    [
                        "Look",
                        BinaryContent(PNG, media_type="image/png"),
                        BinaryContent(PDF, media_type="application/pdf"),
                        BinaryContent(b"notes", media_type="text/plain"),
                    ]
                ),
            ]
        ),
        ModelResponse(
            parts=[
                ThinkingPart("Saved.", signature="sig", provider_name="claude-code"),
                ThinkingPart(
                    "",
                    id="redacted_thinking",
                    signature="opaque",
                    provider_name="claude-code",
                ),
                TextPart("Answer."),
                TextPart(""),
                ToolCallPart("read", {"path": "a"}, "toolu_1"),
                ToolCallPart("look", '{"page": 2}', "toolu_2"),
                ToolCallPart("fail", None, "toolu_3"),
            ],
            model_name="haiku",
            provider_name="claude-code",
        ),
        ModelRequest(
            parts=[
                ToolReturnPart("read", {"text": "contents"}, "toolu_1"),
                ToolReturnPart(
                    "look",
                    ["The page", BinaryContent(PNG, media_type="image/png")],
                    "toolu_2",
                ),
                ToolReturnPart("fail", "It broke.", "toolu_3", outcome="failed"),
                UserPromptPart("Next."),
            ],
            instructions="Teach.",
        ),
    ]
    run(model, history)

    image = {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/png", "data": encoded(PNG)},
    }
    assert [frame["type"] for frame in sdk.frames] == ["user", "assistant", "user"]
    assert [frame.get("shouldQuery") for frame in sdk.frames] == [False, None, None]
    first, assistant, last = [frame["message"]["content"] for frame in sdk.frames]
    assert first == [
        {"type": "text", "text": "Look"},
        image,
        {
            "type": "document",
            "source": {
                "type": "base64",
                "media_type": "application/pdf",
                "data": encoded(PDF),
            },
        },
        {
            "type": "document",
            "source": {"type": "text", "media_type": "text/plain", "data": "notes"},
        },
    ]
    assert assistant == [
        {"type": "thinking", "thinking": "Saved.", "signature": "sig"},
        {"type": "redacted_thinking", "data": "opaque"},
        {"type": "text", "text": "Answer."},
        {
            "type": "tool_use",
            "id": "toolu_1",
            "name": "mcp__pydantic_ai__read",
            "input": {"path": "a"},
        },
        {
            "type": "tool_use",
            "id": "toolu_2",
            "name": "mcp__pydantic_ai__look",
            "input": {"page": 2},
        },
        {
            "type": "tool_use",
            "id": "toolu_3",
            "name": "mcp__pydantic_ai__fail",
            "input": {},
            "cache_control": {"type": "ephemeral", "ttl": "1h"},
        },
    ]
    assert last == [
        {
            "type": "tool_result",
            "tool_use_id": "toolu_1",
            "content": [{"type": "text", "text": '{"text":"contents"}'}],
            "is_error": False,
        },
        {
            "type": "tool_result",
            "tool_use_id": "toolu_2",
            "content": [{"type": "text", "text": "The page"}, image],
            "is_error": False,
        },
        {
            "type": "tool_result",
            "tool_use_id": "toolu_3",
            "content": [{"type": "text", "text": "It broke."}],
            "is_error": True,
        },
        {"type": "text", "text": "Next."},
    ]
    assert sdk.options.system_prompt == "System rule.\nTeach."


def test_ids_claude_rejects_are_rewritten_alike_for_a_call_and_its_result(
    sdk: Sdk, model: ClaudeCodeModel
):
    # Imported ids (ChatGPT's "call|item") differ only after the sign Claude rejects.
    ids = ["call_a|fc_1", "call_a|fc_2", "call_a_fc_1", "call:3.x"]
    calls = [ToolCallPart("read", {}, call_id) for call_id in ids]
    history: list[ModelMessage] = [
        ModelRequest.user_text_prompt("Hi"),
        ModelResponse(parts=list(calls)),
        ModelRequest(parts=[ToolReturnPart("read", "ok", call_id) for call_id in ids]),
    ]
    run(model, history)
    first = [frame["message"]["content"] for frame in sdk.frames]
    sdk.frames.clear()
    run(model, history)

    assert [frame["message"]["content"] for frame in sdk.frames] == first
    called = [block["id"] for block in first[1]]
    assert called == [block["tool_use_id"] for block in first[2]]
    assert all(re.fullmatch(r"[a-zA-Z0-9_-]+", call_id) for call_id in called)
    assert len(set(called)) == len(ids)
    assert called[2] == "call_a_fc_1"
    assert [call.tool_call_id for call in calls] == ids


def test_foreign_thinking_is_replayed_as_text_and_a_retry_as_an_error(
    sdk: Sdk, model: ClaudeCodeModel
):
    history: list[ModelMessage] = [
        ModelRequest.user_text_prompt("Hi"),
        ModelResponse(
            parts=[
                ThinkingPart("Elsewhere.", signature="x", provider_name="codex"),
                ToolCallPart("read", {}, "toolu_1"),
            ],
            provider_name="codex",
        ),
        ModelRequest(
            parts=[ToolReturnPart("read", "Bad path.", "toolu_1", outcome="retried")]
        ),
    ]
    run(model, history)

    contents = [frame["message"]["content"] for frame in sdk.frames]
    assert [frame["type"] for frame in sdk.frames] == ["user", "assistant", "user"]
    text = json.dumps(contents)
    assert "Elsewhere." in text and '"signature"' not in text
    assert contents[-1][0]["type"] == "tool_result"
    assert contents[-1][0]["is_error"] is True
    assert "Bad path." in contents[-1][0]["content"][0]["text"]


def test_a_file_the_model_cannot_read_becomes_a_note(sdk: Sdk, model: ClaudeCodeModel):
    audio = BinaryContent(b"sound", media_type="audio/wav")
    markdown = BinaryContent(b"# notes", media_type="text/markdown")
    history: list[ModelMessage] = [
        ModelRequest.user_text_prompt("Hi"),
        ModelResponse(parts=[ToolCallPart("listen", {}, "toolu_1")]),
        ModelRequest(parts=[ToolReturnPart("listen", [audio, markdown], "toolu_1")]),
    ]
    run(model, history)

    (result,) = sdk.frames[-1]["message"]["content"][:1]
    assert result["type"] == "tool_result"
    assert [block["type"] for block in result["content"]] == ["text", "text"]
    assert "audio" in result["content"][0]["text"]
    assert "markdown" in result["content"][1]["text"]


class Draft(BaseModel):
    title: str


def read(path: str, limit: int = 5) -> str:
    """Read a file."""
    return path


@pytest.mark.parametrize(
    ("thinking", "body"),
    [
        (None, {"max_tokens": 16384, "tool_choice": {"type": "auto"}}),
        ("low", {"max_tokens": 16384, "tool_choice": {"type": "auto"}}),
        ("max", {"max_tokens": 36864, "tool_choice": {"type": "auto"}}),
    ],
)
def test_tools_and_token_limit_reach_the_sdk(
    sdk: Sdk, model: ClaudeCodeModel, thinking, body
):
    agent = Agent(model, tools=[Tool(read)])
    settings: ModelSettings = {} if thinking is None else {"thinking": thinking}
    asyncio.run(agent.run("Hello", model_settings=settings))

    assert sdk.extra_body == {"stream": True, **body}
    (tool,) = sdk.tools
    assert tool.name == "read"
    assert tool.description == "Read a file."
    assert tool.input_schema == {
        "additionalProperties": False,
        "properties": {
            "path": {"type": "string"},
            "limit": {"default": 5, "type": "integer"},
        },
        "required": ["path"],
        "type": "object",
    }
    assert sdk.options.extra_args == {"no-session-persistence": None}
    assert "ANTHROPIC_CUSTOM_HEADERS" not in sdk.options.env


def test_generic_settings_and_application_headers_reach_the_sdk(
    sdk: Sdk, model: ClaudeCodeModel
):
    run(
        model,
        hello(),
        {
            "max_tokens": 100,
            "temperature": 0.5,
            "stop_sequences": ["END"],
            "extra_headers": {"X-App-Name": "study", "anthropic-beta": "b,a"},
            "extra_body": {"custom": 1},
        },
    )
    assert sdk.extra_body == {
        "max_tokens": 100,
        "stream": True,
        "temperature": 0.5,
        "stop_sequences": ["END"],
        "custom": 1,
    }
    assert sdk.options.env["ANTHROPIC_CUSTOM_HEADERS"] == "x-app-name: study"
    assert sdk.options.extra_args["betas"] == "a,b"


def output_tool_parameters() -> ModelRequestParameters:
    return ModelRequestParameters(
        output_mode="auto",
        allow_text_output=False,
        output_tools=[
            ToolDefinition(
                name="final_result",
                parameters_json_schema=Draft.model_json_schema(),
                kind="output",
            )
        ],
        output_object=None,
    )


def test_structured_output_forces_the_output_tool_without_thinking(
    sdk: Sdk, model: ClaudeCodeModel
):
    sdk.blocks = [
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "mcp__pydantic_ai__final_result",
                "input": {},
            },
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "input_json_delta", "partial_json": '{"title": "A"}'},
        },
        {"type": "content_block_stop", "index": 0},
    ]
    sdk.delta = {"stop_reason": "tool_use"}
    result = asyncio.run(Agent(model, output_type=Draft).run("Draft it"))

    assert result.output == Draft(title="A")
    assert sdk.extra_body["tool_choice"] == {"type": "any"}
    assert [tool.name for tool in sdk.tools] == ["final_result"]


def test_structured_output_is_prompted_while_thinking(sdk: Sdk, model: ClaudeCodeModel):
    sdk.blocks = [
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text"}},
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": '{"title": "B"}'},
        },
        {"type": "content_block_stop", "index": 0},
    ]
    agent = Agent(model, output_type=Draft, instructions="Draft.")
    result = asyncio.run(agent.run("Draft it", model_settings={"thinking": "medium"}))

    assert result.output == Draft(title="B")
    assert sdk.tools == []
    assert "tool_choice" not in sdk.extra_body
    assert sdk.options.system_prompt.startswith("Draft.")
    assert "JSON object" in sdk.options.system_prompt
    assert '"title"' in sdk.options.system_prompt


def test_the_stream_becomes_parts_usage_and_metadata(sdk: Sdk, model: ClaudeCodeModel):
    sdk.blocks = [
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "thinking", "thinking": "", "signature": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "thinking_delta", "thinking": "Plan."},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "signature_delta", "signature": "sig"},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "content_block_start",
            "index": 1,
            "content_block": {"type": "redacted_thinking", "data": "opaque"},
        },
        {"type": "content_block_stop", "index": 1},
        {
            "type": "content_block_start",
            "index": 2,
            "content_block": {"type": "text", "text": "He"},
        },
        {
            "type": "content_block_delta",
            "index": 2,
            "delta": {"type": "text_delta", "text": "llo"},
        },
        {"type": "content_block_stop", "index": 2},
        {
            "type": "content_block_start",
            "index": 3,
            "content_block": {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "mcp__pydantic_ai__read",
                "input": {},
            },
        },
        {
            "type": "content_block_delta",
            "index": 3,
            "delta": {"type": "input_json_delta", "partial_json": '{"path": "a"}'},
        },
        {"type": "content_block_stop", "index": 3},
    ]
    sdk.delta = {"stop_reason": "max_tokens"}
    sdk.usage = {
        "input_tokens": 11,
        "output_tokens": 7,
        "cache_read_input_tokens": 3,
        "cache_creation_input_tokens": 2,
        "output_tokens_details": {"thinking_tokens": 4},
    }
    response = run(
        model,
        hello(),
        None,
        ModelRequestParameters(function_tools=[ToolDefinition(name="read")]),
    )

    thinking, redacted, text, call = response.parts
    assert isinstance(thinking, ThinkingPart)
    assert (thinking.content, thinking.signature) == ("Plan.", "sig")
    assert isinstance(redacted, ThinkingPart)
    assert (redacted.id, redacted.signature) == ("redacted_thinking", "opaque")
    assert thinking.provider_name == redacted.provider_name == response.provider_name
    assert isinstance(text, TextPart) and text.content == "Hello"
    assert isinstance(call, ToolCallPart)
    assert (call.tool_name, call.tool_call_id) == ("read", "toolu_1")
    assert call.args_as_dict() == {"path": "a"}
    assert response.finish_reason == "length"
    assert response.model_name == "claude-haiku-4-5"
    assert response.provider_name == "anthropic"
    assert response.provider_response_id == "msg_1"
    assert response.provider_details == {
        "transport": "claude-agent-sdk",
        "upstream_http_metadata_available": False,
        "finish_reason": "max_tokens",
    }
    usage = response.usage
    assert (usage.input_tokens, usage.output_tokens) == (16, 7)
    assert (usage.cache_read_tokens, usage.cache_write_tokens) == (3, 2)
    assert usage.output_reasoning_tokens == 4


def test_an_error_event_fails_the_request_and_is_reported(
    sdk: Sdk, model: ClaudeCodeModel
):
    sdk.error = {"type": "error", "error": {"type": "api_error", "message": "No."}}
    with pytest.raises(ModelAPIError) as caught:
        run(model, hello())
    assert str(caught.value) == "Claude reported an error: No."
    assert json.dumps(sdk.error) in caught.value.__notes__[-1]


OVERLOADED: dict[str, Any] = {
    "type": "error",
    "error": {"type": "overloaded_error", "message": "Overloaded"},
    "request_id": "req_private",
}
STARTED: dict[str, Any] = {
    "type": "message_start",
    "message": {"id": "msg_1", "model": "claude-haiku-4-5", "content": []},
}


def script(
    monkeypatch: pytest.MonkeyPatch,
    events: list[dict[str, Any]],
    ending: ResultMessage | Exception | None,
) -> None:
    """Stream `events`, then end with `ending`; without one the CLI goes silent."""

    async def query(prompt: Any, options: Any):
        async for _ in prompt:
            pass
        for event in events:
            yield StreamEvent(uuid="event", session_id="private", event=event)
        if isinstance(ending, Exception):
            raise ending
        if ending is None:
            await asyncio.sleep(60)
        else:
            yield ending

    monkeypatch.setattr(_transport, "_query", query)


@pytest.mark.parametrize("before", [[], [STARTED]], ids=["before_start", "mid_message"])
@pytest.mark.parametrize(
    "ending",
    [
        "result",
        "failed_result",
        ResultError("Claude Code returned an error result: success", data={}),
        ProcessError("Command failed", exit_code=1),
        None,
    ],
    ids=["result", "failed_result", "result_error", "process_error", "silence"],
)
def test_an_error_event_that_cuts_the_reply_short_shows_the_providers_message(
    sdk: Sdk,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    before: list[dict[str, Any]],
    ending: str | Exception | None,
):
    if isinstance(ending, str):
        result = sdk.result(turns=1)
        result.is_error = ending == "failed_result"
        script(monkeypatch, [*before, OVERLOADED], result)
    else:
        script(monkeypatch, [*before, OVERLOADED], ending)
    options = lockdown_options(tmp_path / "claude", str(tmp_path), "low")
    model = ClaudeCodeModel("haiku", sdk_options=options, idle_timeout=0.2)
    with pytest.raises(ModelAPIError) as caught:
        run(model, hello())
    assert str(caught.value) == "Claude reported an error: Overloaded"


@pytest.mark.parametrize("before", [[], [STARTED]], ids=["before_start", "mid_message"])
@pytest.mark.parametrize(
    ("idle", "total", "message"),
    [
        (0.2, 60, "Claude Code sent nothing for 0.2 seconds."),
        (60, 0.2, "Claude Code did not finish within 0.2 seconds."),
    ],
    ids=["idle", "total"],
)
def test_a_timeout_says_which_deadline_passed(
    sdk: Sdk,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    before: list[dict[str, Any]],
    idle: float,
    total: float,
    message: str,
):
    script(monkeypatch, before, None)
    options = lockdown_options(tmp_path / "claude", str(tmp_path), "low")
    model = ClaudeCodeModel(
        "haiku", sdk_options=options, idle_timeout=idle, total_timeout=total
    )
    with pytest.raises(ModelTimeoutError) as caught:
        run(model, hello())
    assert str(caught.value) == message


def test_a_failure_before_the_first_event_is_raised_on_entering_the_stream(
    sdk: Sdk, model: ClaudeCodeModel
):
    sdk.plan = "free"
    entered = []

    async def request() -> None:
        async with model.request_stream(hello(), None, ModelRequestParameters()):
            entered.append(True)

    with pytest.raises(UserError, match="subscription"):
        asyncio.run(request())
    assert not entered and not sdk.frames


@pytest.mark.parametrize(
    "settings",
    [
        {"max_retries": 1},
        {"extra_headers": {"authorization": "x"}},
        {"extra_headers": {"x-ok": "a\nb"}},
    ],
)
def test_settings_the_cli_owns_are_refused(
    sdk: Sdk, model: ClaudeCodeModel, settings: ModelSettings
):
    with pytest.raises(UserError):
        run(model, hello(), settings)
    assert sdk.options is None
