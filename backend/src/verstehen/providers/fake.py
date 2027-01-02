import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, JsonValue, RootModel, model_validator
from pydantic_ai import RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ThinkingPart,
    ToolCallPart,
)
from pydantic_ai.models import ModelRequestParameters, StreamedResponse
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import RequestUsage

from verstehen.providers.accounts import Account
from verstehen.providers.catalog import CatalogModel, default_thinking_level
from verstehen.store.entries import EntryUsage
from verstehen.store.settings import ModelPick

if TYPE_CHECKING:
    from pydantic_ai.models.function import FunctionModel

script_role: ContextVar[str] = ContextVar("script_role", default="teacher")


class ScriptToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    id: str | None = None
    arguments: dict[str, JsonValue] | str


class ScriptReply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str | None = None
    text: str | None = None
    title: str | None = None
    thinking: str | None = None
    thinking_signature: str | None = None
    error: str | None = None
    delay_ms: int = 0
    stop_reason: Literal["length"] | None = None
    tool_calls: list[ScriptToolCall] | None = None
    usage: EntryUsage | None = None

    @model_validator(mode="after")
    def require_content(self) -> Self:
        if (
            self.text is None
            and not self.tool_calls
            and self.thinking is None
            and self.error is None
            and self.stop_reason != "length"
        ):
            raise ValueError(
                "A reply needs text, thinking, an error, or at least one tool call."
            )
        return self


class ReplyScript(RootModel[list[ScriptReply]]):
    pass


def request_usage(usage: EntryUsage) -> RequestUsage:
    counts = RequestUsage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        output_reasoning_tokens=usage.reasoning_tokens,
    )
    if not counts.has_values():
        counts.unmeasured_requests = 1
    return counts


def load_script(path: Path) -> list[ScriptReply]:
    try:
        return ReplyScript.model_validate_json(path.read_text()).root
    except (OSError, ValueError) as error:
        raise ValueError(f"Invalid fake-model script {path}: {error}") from error


def fake_model(script_path: Path) -> FunctionModel:
    # Imported here: only the fake model needs it, and every server start would pay for it.
    from pydantic_ai.models.function import (
        AgentInfo,
        DeltaThinkingCalls,
        DeltaThinkingPart,
        DeltaToolCall,
        DeltaToolCalls,
        FunctionModel,
    )

    replies = load_script(script_path)
    request_number = 0
    reply_lock = Lock()

    def next_reply() -> ScriptReply:
        nonlocal request_number
        with reply_lock:
            request_number += 1
            selected = next(
                (
                    index
                    for index, reply in enumerate(replies)
                    if reply.role is None or reply.role == script_role.get()
                ),
                None,
            )
            if selected is None:
                raise RuntimeError(
                    f"Fake-model script {script_path} has no reply for request {request_number}."
                )
            return replies.pop(selected)

    async def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        reply = next_reply()
        await asyncio.sleep(reply.delay_ms / 1000)
        if reply.error is not None:
            raise RuntimeError(reply.error)
        parts: list[TextPart | ThinkingPart | ToolCallPart] = []
        if reply.thinking is not None:
            parts.append(
                ThinkingPart(reply.thinking, signature=reply.thinking_signature)
            )
        if reply.text is not None:
            parts.append(TextPart(reply.text))
        for index, call in enumerate(reply.tool_calls or []):
            parts.append(
                ToolCallPart(
                    call.name,
                    call.arguments,
                    call.id or f"call-{request_number}-{index}",
                )
            )
        response = ModelResponse(parts=parts, finish_reason=reply.stop_reason)
        if reply.usage is not None:
            response.usage = request_usage(reply.usage)
        return response

    async def stream(
        reply: ScriptReply, number: int, messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls | DeltaThinkingCalls]:
        if (
            reply.stop_reason == "length"
            and reply.thinking is None
            and not reply.text
            and not reply.tool_calls
            and reply.error is None
        ):
            yield {}
        if reply.thinking is not None:
            size = max(1, len(reply.thinking) // 3)
            for start in range(0, max(1, len(reply.thinking)), size):
                await asyncio.sleep(reply.delay_ms / 1000)
                yield {
                    -1: DeltaThinkingPart(
                        content=reply.thinking[start : start + size],
                        signature=reply.thinking_signature if start == 0 else None,
                    )
                }
        if reply.text is not None:
            size = max(1, len(reply.text) // 3)
            for start in range(0, len(reply.text), size):
                await asyncio.sleep(reply.delay_ms / 1000)
                yield reply.text[start : start + size]
        if reply.error is not None:
            raise RuntimeError(reply.error)
        for index, call in enumerate(reply.tool_calls or []):
            arguments = (
                call.arguments
                if isinstance(call.arguments, str)
                else json.dumps(call.arguments)
            )
            size = (
                max(1, len(arguments) // 3)
                if reply.delay_ms
                else max(len(arguments), 1)
            )
            for start in range(0, max(1, len(arguments)), size):
                await asyncio.sleep(reply.delay_ms / 1000)
                yield {
                    index: DeltaToolCall(
                        name=call.name if start == 0 else None,
                        json_args=arguments[start : start + size],
                        tool_call_id=(
                            call.id or f"call-{number}-{index}" if start == 0 else None
                        ),
                    )
                }

    class ScriptedModel(FunctionModel):
        @asynccontextmanager
        async def request_stream(
            self,
            messages: list[ModelMessage],
            model_settings: ModelSettings | None,
            model_request_parameters: ModelRequestParameters,
            run_context: RunContext[Any] | None = None,
        ) -> AsyncIterator[StreamedResponse]:
            reply = next_reply()
            number = request_number
            response: StreamedResponse

            async def scripted_stream(messages: list[ModelMessage], info: AgentInfo):
                async for part in stream(reply, number, messages, info):
                    yield part
                if reply.usage is not None:
                    response._add_usage(
                        request_usage(reply.usage), reported=True, cumulative=True
                    )

            model = FunctionModel(
                stream_function=scripted_stream,
                model_name=self.model_name,
            )
            async with model.request_stream(
                messages, model_settings, model_request_parameters, run_context
            ) as result:
                response = result
                response.finish_reason = reply.stop_reason
                yield response

    return ScriptedModel(respond)


class FakeAccountAdapter:
    """Expose one test account with scripted lessons, workers, and independent titles.
    Installed only when a fake-model script was supplied at launch.
    """

    def __init__(self, script_path: Path):
        self.script_path = script_path
        self.models_by_id: dict[str, FunctionModel] = {}

    async def accounts(self) -> list[Account]:
        return [Account(id="fake", kind="fake", label="Scripted model")]

    async def models(self, account: Account) -> list[CatalogModel]:
        return [
            CatalogModel(
                id="fake",
                name="Scripted teacher",
                accepts_images=True,
                thinking_levels=["low", "medium", "high"],
                default_thinking_level=default_thinking_level(
                    ["low", "medium", "high"]
                ),
            ),
            CatalogModel(
                id="fake-claude",
                name="Scripted Claude",
                accepts_images=True,
                thinking_levels=["low", "medium", "high"],
                default_thinking_level=default_thinking_level(
                    ["low", "medium", "high"]
                ),
            ),
            CatalogModel(
                id="fake-title",
                name="Scripted title",
                thinking_levels=["low"],
                default_thinking_level=default_thinking_level(["low"]),
            ),
        ]

    async def build_model(self, account: Account, pick: ModelPick) -> FunctionModel:
        from pydantic_ai.models.function import AgentInfo, FunctionModel

        if pick.model not in self.models_by_id:
            if pick.model == "fake-title":

                async def title_text() -> str:
                    reply = load_script(self.script_path)[0]
                    await asyncio.sleep(reply.delay_ms / 1000)
                    if reply.title is None:
                        raise RuntimeError("No title reply scripted")
                    return reply.title

                workers = fake_model(self.script_path)

                async def title(
                    messages: list[ModelMessage], info: AgentInfo
                ) -> ModelResponse:
                    if script_role.get() != "teacher":
                        return await workers.request(
                            messages, info.model_settings, info.model_request_parameters
                        )
                    return ModelResponse(parts=[TextPart(await title_text())])

                async def title_stream(
                    messages: list[ModelMessage], info: AgentInfo
                ) -> AsyncIterator[str]:
                    yield await title_text()

                class TitleModel(FunctionModel):
                    """Scripted workers stream their own replies; titles stream the title."""

                    @asynccontextmanager
                    async def request_stream(
                        self,
                        messages: list[ModelMessage],
                        model_settings: ModelSettings | None,
                        model_request_parameters: ModelRequestParameters,
                        run_context: RunContext[Any] | None = None,
                    ) -> AsyncIterator[StreamedResponse]:
                        request = (
                            super().request_stream
                            if script_role.get() == "teacher"
                            else workers.request_stream
                        )
                        async with request(
                            messages,
                            model_settings,
                            model_request_parameters,
                            run_context,
                        ) as response:
                            yield response

                self.models_by_id[pick.model] = TitleModel(
                    title, stream_function=title_stream
                )
            else:
                self.models_by_id[pick.model] = fake_model(self.script_path)
        return self.models_by_id[pick.model]

    def forget_models(self) -> None:
        pass

    async def context_limit(self, account: Account, model: str) -> int | None:
        return None
