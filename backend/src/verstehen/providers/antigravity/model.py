from __future__ import annotations

import asyncio
import base64
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Self

from pydantic_ai import RunContext
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    BinaryContent,
    InstructionPart,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelResponseStreamEvent,
    RetryPromptPart,
    SystemPromptPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.settings import ModelSettings, ThinkingEffort
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.usage import RequestUsage

from .adapter import agy_model_id
from .client import (
    ALWAYS_LOAD,
    TOOL_PREFIX,
    AgyError,
    AgyListener,
    AgyProcess,
    AgyToolCall,
    AgyUsage,
    McpHost,
    PromptResult,
)
from .render import render_prompt, split_tail

REQUEST_SECONDS = 600.0
BATCH_WAIT_SECONDS = 5.0
SYSTEM = "antigravity"
END = None
if TYPE_CHECKING:
    import mcp_types as types

    McpContent = types.TextContent | types.ImageContent

STOP_REASONS = {"end_turn": "stop", "max_tokens": "length"}
Chunk = tuple[str, str] | None
ToolEvent = tuple[str, str] | tuple[str, tuple[str, str, dict[str, Any]]] | None


def standing_prompts(messages: Sequence[ModelMessage]) -> list[SystemPromptPart]:
    prompts: list[SystemPromptPart] = []
    for message in messages:
        for part in message.parts:
            if not isinstance(part, SystemPromptPart):
                return prompts
            prompts.append(part)
    return prompts


def request_instructions(
    messages: Sequence[ModelMessage], parameters: ModelRequestParameters
) -> str:
    if parameters.instruction_parts:
        instructions = InstructionPart.join(parameters.instruction_parts)
    else:
        instructions = next(
            (
                message.instructions
                for message in reversed(messages)
                if isinstance(message, ModelRequest) and message.instructions
            ),
            None,
        )
    prompts = [part.content for part in standing_prompts(messages)]
    return "\n\n".join(text for text in (instructions, *prompts) if text)


def request_usage(usage: AgyUsage) -> RequestUsage:
    return RequestUsage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        output_reasoning_tokens=usage.reasoning_tokens,
    )


def append_mcp_items(content: list[McpContent], items: Sequence[object]) -> None:
    import mcp_types as types

    for item in items:
        if isinstance(item, str):
            if item:
                content.append(types.TextContent(type="text", text=item))
        elif isinstance(item, BinaryContent) and item.media_type.startswith("image/"):
            content.append(
                types.ImageContent(
                    data=base64.b64encode(item.data).decode(),
                    mime_type=item.media_type,
                )
            )


def tool_return_content(part: ToolReturnPart) -> list[McpContent]:
    import mcp_types as types

    content: list[McpContent] = []
    if part.files:
        append_mcp_items(content, part.content_items(mode="str", wrap_if_error=False))
    else:
        text = part.model_response_str(wrap_if_error=False)
        content.append(types.TextContent(type="text", text=text))
    return content or [types.TextContent(type="text", text="")]


class ChunkQueue(AgyListener):
    def __init__(self) -> None:
        self.chunks: asyncio.Queue[Chunk] = asyncio.Queue()

    def text(self, chunk: str) -> None:
        self.chunks.put_nowait(("text", chunk))

    def thought(self, chunk: str) -> None:
        self.chunks.put_nowait(("thought", chunk))


@dataclass
class AgyStreamedResponse(StreamedResponse):
    _model_name: str = ""
    _queue: ChunkQueue = field(default_factory=ChunkQueue)
    _prompt: asyncio.Task[PromptResult] | None = None
    _timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    async def _get_event_iterator(self) -> AsyncIterator[ModelResponseStreamEvent]:
        assert self._prompt is not None
        while (chunk := await self._queue.chunks.get()) is not END:
            kind, text = chunk
            if kind == "text":
                events = self._parts_manager.handle_text_delta(
                    vendor_part_id=None, content=text
                )
            else:
                events = self._parts_manager.handle_thinking_delta(
                    vendor_part_id=None, content=text
                )
            for event in events:
                yield event
        result = await self._prompt
        if result.usage is not None:
            self._add_usage(request_usage(result.usage), reported=True, cumulative=True)
        if result.stop_reason == "refusal":
            raise AgyError("Antigravity refused to answer.")
        if result.stop_reason not in STOP_REASONS:
            raise AgyError("Antigravity stopped before finishing.")
        self.finish_reason = STOP_REASONS[result.stop_reason]  # type: ignore[assignment]

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def provider_name(self) -> str:
        return SYSTEM

    @property
    def provider_url(self) -> str | None:
        return None

    @property
    def timestamp(self) -> datetime:
        return self._timestamp


class AgyToolRun(AgyListener):
    """Hold one `agy` process open across Pydantic AI tool turns by pausing MCP `tools/call`."""

    def __init__(self, definitions: list[ToolDefinition], mcp_host: McpHost):
        self.definitions = definitions
        self.tool_names = {tool.name for tool in definitions}
        self.mcp_host = mcp_host
        self.mcp_token: str | None = None
        self.agy: AgyProcess | None = None
        self.prompt_task: asyncio.Task[PromptResult] | None = None
        self.events: asyncio.Queue[ToolEvent] = asyncio.Queue()
        self.announced: list[tuple[str, str]] = []
        self.held: dict[str, asyncio.Future[types.CallToolResult]] = {}
        self.next_call = 0
        self.closing = False
        self.finished = False

    def mcp_tools(self) -> list[types.Tool]:
        import mcp_types as types

        return [
            types.Tool(
                name=tool.name,
                description=tool.description or "",
                inputSchema=tool.parameters_json_schema,
                _meta=ALWAYS_LOAD,
            )
            for tool in self.definitions
        ]

    def text(self, chunk: str) -> None:
        self.events.put_nowait(("text", chunk))

    def thought(self, chunk: str) -> None:
        self.events.put_nowait(("thought", chunk))

    def tool_started(self, call: AgyToolCall) -> None:
        if call.name.startswith(TOOL_PREFIX):
            name = call.name.removeprefix(TOOL_PREFIX)
            if name in self.tool_names:
                self.announced.append((call.id, name))

    async def permit(self, call: AgyToolCall) -> bool:
        return (
            call.name.startswith(TOOL_PREFIX)
            and call.name.removeprefix(TOOL_PREFIX) in self.tool_names
        )

    async def mcp_call(
        self, name: str, arguments: dict[str, Any]
    ) -> types.CallToolResult:
        import mcp_types as types

        if self.closing or name not in self.tool_names:
            return types.CallToolResult(
                content=[types.TextContent(type="text", text="Unknown tool.")],
                is_error=True,
            )
        call_id = self.take_announced(name)
        future: asyncio.Future[types.CallToolResult] = (
            asyncio.get_running_loop().create_future()
        )
        self.held[call_id] = future
        self.events.put_nowait(("tool_call", (call_id, name, arguments)))
        return await future

    def take_announced(self, name: str) -> str:
        for index, (call_id, announced_name) in enumerate(self.announced):
            if announced_name == name:
                self.announced.pop(index)
                return call_id
        self.next_call += 1
        return f"agy_call_{self.next_call}"

    async def start(
        self,
        command: Path,
        instructions: str,
        model_id: str,
        messages: Sequence[ModelMessage],
    ) -> None:
        mcp = self.mcp_host.register_mcp(self)
        self.mcp_token = mcp.token
        try:
            self.agy = await AgyProcess.start(
                command, instructions, self, mcp, model_id=model_id
            )
            history, new = split_tail(messages)
            self.prompt_task = asyncio.create_task(
                self.agy.prompt(render_prompt(history, new))
            )
            self.prompt_task.add_done_callback(lambda _: self.events.put_nowait(END))
        except BaseException:
            await self.close()
            raise

    def answer_held(self, messages: Sequence[ModelMessage]) -> bool:
        if not self.held or not messages or not isinstance(messages[-1], ModelRequest):
            return False
        import mcp_types as types

        answers: dict[str, tuple[list[McpContent], bool]] = {}
        last_tool_id: str | None = None
        for part in messages[-1].parts:
            if isinstance(part, ToolReturnPart):
                last_tool_id = part.tool_call_id
                if part.tool_call_id in self.held:
                    answers[part.tool_call_id] = (
                        tool_return_content(part),
                        part.outcome in ("failed", "interrupted"),
                    )
            elif isinstance(part, RetryPromptPart) and part.tool_call_id:
                last_tool_id = part.tool_call_id
                if part.tool_call_id in self.held:
                    answers[part.tool_call_id] = (
                        [types.TextContent(type="text", text=part.model_response())],
                        True,
                    )
            elif isinstance(part, UserPromptPart) and last_tool_id in answers:
                items = (
                    [part.content] if isinstance(part.content, str) else part.content
                )
                append_mcp_items(answers[last_tool_id][0], items)
        if set(answers) != set(self.held):
            return False
        for call_id, (content, is_error) in answers.items():
            future = self.held.pop(call_id)
            if not future.done():
                future.set_result(
                    types.CallToolResult(content=content, is_error=is_error)
                )
        return True

    async def close(self) -> None:
        self.closing = True
        if self.held:
            import mcp_types as types

            for future in list(self.held.values()):
                if not future.done():
                    future.set_result(
                        types.CallToolResult(
                            content=[
                                types.TextContent(type="text", text="Run closed.")
                            ],
                            is_error=True,
                        )
                    )
            self.held.clear()
        if self.prompt_task is not None and not self.prompt_task.done():
            if self.agy is not None:
                self.agy.kill()
            self.prompt_task.cancel()
        if self.agy is not None:
            agy, self.agy = self.agy, None
            await asyncio.shield(agy.close())
        if self.mcp_token is not None:
            token, self.mcp_token = self.mcp_token, None
            self.mcp_host.unregister_mcp(token)
        if self.prompt_task is not None:
            await asyncio.gather(self.prompt_task, return_exceptions=True)


@dataclass
class AgyToolStreamedResponse(StreamedResponse):
    _model_name: str = ""
    _run: AgyToolRun | None = None
    _timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))

    async def _get_event_iterator(self) -> AsyncIterator[ModelResponseStreamEvent]:
        assert self._run is not None and self._run.prompt_task is not None
        yielded_calls = 0
        while True:
            if yielded_calls > 0 and self._run.events.empty():
                if not self._run.announced:
                    self.finish_reason = "tool_call"
                    return
                try:
                    event = await asyncio.wait_for(
                        self._run.events.get(), timeout=BATCH_WAIT_SECONDS
                    )
                except TimeoutError:
                    self._run.announced.clear()
                    self.finish_reason = "tool_call"
                    return
            else:
                event = await self._run.events.get()
            if event is END:
                if yielded_calls > 0:
                    self.finish_reason = "tool_call"
                    return
                result = await self._run.prompt_task
                if result.usage is not None:
                    self._add_usage(
                        request_usage(result.usage), reported=True, cumulative=True
                    )
                if result.stop_reason == "refusal":
                    raise AgyError("Antigravity refused to answer.")
                if result.stop_reason not in STOP_REASONS:
                    raise AgyError("Antigravity stopped before finishing.")
                self._run.finished = True
                self.finish_reason = STOP_REASONS[result.stop_reason]  # type: ignore[assignment]
                return
            kind, payload = event
            if kind == "text":
                assert isinstance(payload, str)
                for item in self._parts_manager.handle_text_delta(
                    vendor_part_id=None, content=payload
                ):
                    yield item
            elif kind == "thought":
                assert isinstance(payload, str)
                for item in self._parts_manager.handle_thinking_delta(
                    vendor_part_id=None, content=payload
                ):
                    yield item
            elif kind == "tool_call":
                assert isinstance(payload, tuple)
                call_id, name, args = payload
                yield self._parts_manager.handle_tool_call_part(
                    vendor_part_id=call_id,
                    tool_name=name,
                    args=args,
                    tool_call_id=call_id,
                )
                yielded_calls += 1

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def provider_name(self) -> str:
        return SYSTEM

    @property
    def provider_url(self) -> str | None:
        return None

    @property
    def timestamp(self) -> datetime:
        return self._timestamp


class AntigravityModel(Model):
    """Run Antigravity requests: one-shot without tools, or held MCP tool turns across a run."""

    def __init__(
        self,
        command: Path,
        base_model: str,
        thinking_level: ThinkingEffort | None,
        *,
        context_limit: int | None = None,
        mcp_host: McpHost | None = None,
    ):
        profile = ModelProfile(supports_image_input=True)
        if context_limit is not None:
            profile["context_window"] = context_limit
        super().__init__(profile=profile)
        self.command = command
        self.base_model = base_model
        self.thinking_level = thinking_level
        self.mcp_host = mcp_host
        self._active_run: AgyToolRun | None = None
        self._entered = 0

    @property
    def model_name(self) -> str:
        return self.base_model

    @property
    def system(self) -> str:
        return SYSTEM

    async def __aenter__(self) -> Self:
        self._entered += 1
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self._entered -= 1
        if self._entered == 0:
            await self.close_active()

    async def close_active(self) -> None:
        run, self._active_run = self._active_run, None
        if run is not None:
            await run.close()

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        async with self.request_stream(
            messages, model_settings, model_request_parameters
        ) as response:
            async for _ in response:
                pass
            return response.get()

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncIterator[StreamedResponse]:
        definitions = [
            *model_request_parameters.function_tools,
            *model_request_parameters.output_tools,
        ]
        if not definitions:
            async with self.request_plain(messages, model_request_parameters) as stream:
                yield stream
            return
        if self.mcp_host is None:
            raise UserError(
                "Antigravity models require the app's MCP server to run tools."
            )
        async with asyncio.timeout(REQUEST_SECONDS):
            run = await self.acquire_run(
                messages, model_request_parameters, definitions
            )
            failed = False
            try:
                yield AgyToolStreamedResponse(
                    model_request_parameters, self.base_model, run
                )
            except BaseException:
                failed = True
                raise
            finally:
                if failed or run.finished or (not run.held and self._entered == 0):
                    if self._active_run is run:
                        self._active_run = None
                    await asyncio.shield(run.close())

    async def acquire_run(
        self,
        messages: Sequence[ModelMessage],
        parameters: ModelRequestParameters,
        definitions: list[ToolDefinition],
    ) -> AgyToolRun:
        assert self.mcp_host is not None
        if (
            self._active_run is not None
            and not self._active_run.finished
            and self._active_run.answer_held(messages)
        ):
            return self._active_run
        await self.close_active()
        run = AgyToolRun(definitions, self.mcp_host)
        await run.start(
            self.command,
            request_instructions(messages, parameters),
            agy_model_id(self.base_model, self.thinking_level),
            messages,
        )
        self._active_run = run
        return run

    @asynccontextmanager
    async def request_plain(
        self,
        messages: Sequence[ModelMessage],
        model_request_parameters: ModelRequestParameters,
    ) -> AsyncIterator[StreamedResponse]:
        async with asyncio.timeout(REQUEST_SECONDS):
            queue = ChunkQueue()
            agy = await AgyProcess.start(
                self.command,
                request_instructions(messages, model_request_parameters),
                queue,
                model_id=agy_model_id(self.base_model, self.thinking_level),
            )
            prompt: asyncio.Task[PromptResult] | None = None
            try:
                history, new = split_tail(messages)
                prompt = asyncio.create_task(agy.prompt(render_prompt(history, new)))
                prompt.add_done_callback(lambda _: queue.chunks.put_nowait(END))
                yield AgyStreamedResponse(
                    model_request_parameters, self.base_model, queue, prompt
                )
            finally:
                if prompt is not None and not prompt.done():
                    agy.kill()
                    prompt.cancel()
                await asyncio.shield(agy.close())
                if prompt is not None:
                    await asyncio.gather(prompt, return_exceptions=True)
