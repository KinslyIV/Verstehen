import asyncio
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    InstructionPart,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelResponseStreamEvent,
)
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.settings import ModelSettings, ThinkingEffort
from pydantic_ai.usage import RequestUsage

from .adapter import agy_model_id
from .client import AgyError, AgyListener, AgyProcess, AgyUsage, PromptResult
from .render import render_prompt, split_tail

REQUEST_SECONDS = 600.0
SYSTEM = "antigravity"
END = None
STOP_REASONS = {"end_turn": "stop", "max_tokens": "length"}
Chunk = tuple[str, str] | None


def request_instructions(
    messages: Sequence[ModelMessage], parameters: ModelRequestParameters
) -> str:
    if parameters.instruction_parts:
        return InstructionPart.join(parameters.instruction_parts) or ""
    for message in reversed(messages):
        if isinstance(message, ModelRequest) and message.instructions:
            return message.instructions
    return ""


def request_usage(usage: AgyUsage) -> RequestUsage:
    return RequestUsage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_tokens,
        cache_write_tokens=usage.cache_write_tokens,
        output_reasoning_tokens=usage.reasoning_tokens,
    )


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


class AntigravityModel(Model):
    """Identify an Antigravity model and answer requests that carry no tools, each in a fresh process.
    A request with tools raises: in Chat, `agy` runs the agent loop and calls our tools itself.
    """

    def __init__(
        self,
        command: Path,
        base_model: str,
        thinking_level: ThinkingEffort | None,
        *,
        context_limit: int | None = None,
    ):
        profile = ModelProfile(supports_image_input=True)
        if context_limit is not None:
            profile["context_window"] = context_limit
        super().__init__(profile=profile)
        self.command = command
        self.base_model = base_model
        self.thinking_level = thinking_level

    @property
    def model_name(self) -> str:
        return self.base_model

    @property
    def system(self) -> str:
        return SYSTEM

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
        if (
            model_request_parameters.function_tools
            or model_request_parameters.output_tools
        ):
            raise UserError(
                "Antigravity models run their own agent loop and cannot be given tools here."
            )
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
