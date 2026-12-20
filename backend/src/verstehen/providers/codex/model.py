import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator, Iterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import TracebackType
from typing import Any, Self

from pydantic_ai import RunContext
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    ModelResponseStreamEvent,
)
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.native_tools import AbstractNativeTool, WebSearchTool
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.settings import ModelSettings, ThinkingEffort
from pydantic_ai.usage import RequestUsage

from verstehen.providers.codex.client import (
    STOPPED_EVENT,
    TOOL_CALL,
    CodexClient,
    Message,
)
from verstehen.providers.codex.conversations import (
    CodexConversationPool,
    CodexRequest,
    Conversation,
    ConversationKey,
)
from verstehen.providers.codex.errors import CodexError, CodexStopped
from verstehen.providers.codex.render import (
    base_instructions,
    dynamic_tool,
    history_items,
    history_keys,
    response_key,
    split_history,
    user_input,
)
from verstehen.providers.images import image_bytes, trim_images_to_budget
from verstehen.store.model_identity import CODEX_PROVIDER

IDLE_SECONDS = 300.0
UNMATCHED_CALL_SECONDS = 5.0
OWN_RUN = "run"
UNSUPPORTED_VERSION = "This Codex version is not supported by Verstehen."
ITEM_TYPES = frozenset({"userMessage", "agentMessage", "reasoning", "dynamicToolCall"})
RAW_ITEM_TYPES = frozenset(
    {
        "message",
        "reasoning",
        "function_call",
        "function_call_output",
        "configuration_update",
    }
)
COMPACTION_TYPES = frozenset({"contextCompaction", "compaction", "context_compaction"})


def turn_error(error: dict[str, Any]) -> CodexError:
    """Codex's failure in plain words; a refused request carries the service's JSON as its message."""
    info = error.get("codexErrorInfo")
    code = next(iter(info)) if isinstance(info, dict) else info
    if code == "unauthorized":
        return CodexError(
            "Codex sign-in expired. Sign out and sign in again in Settings → Accounts.",
            "unauthorized",
        )
    message = str(error.get("message") or "Codex failed.")
    try:
        message = json.loads(message)["error"]["message"]
    except ValueError, KeyError, TypeError:
        pass
    return CodexError(message, code)


class CodexStep:
    """One model request on a Codex thread: from sending what is new until Codex waits or finishes.
    Fails the request on anything that shows Codex acting beyond our instructions and tools.
    """

    def __init__(self, client: CodexClient, request: CodexRequest, *, live: bool):
        self.client = client
        self.request = request
        self.live = live
        self.conversation: Conversation | None = None
        self.calls: set[str] = set()
        self.output_shown = False
        self.response_completed = False
        self.reasoning_rejected = False
        self.finished = False
        self.cut_short = False

    async def begin(self, previous: Conversation | None) -> None:
        self.conversation = previous
        if previous is not None:
            if (parts := previous.unseen(self.request)) is not None:
                await previous.send(parts, self.request.effort)
                return
            await self.close()
        await self.start_thread()

    async def start_thread(self) -> None:
        """Start a thread from the saved history, without reasoning once Codex refused it."""
        request = self.request
        messages = trim_images_to_budget(request.messages)
        history, new = split_history(messages)
        thread = await self.client.start_thread(
            request.key.model,
            request.key.instructions,
            request.tools,
            native_web_search=request.key.native_web_search,
        )
        self.conversation = Conversation(
            request.key, thread, request.effort, image_bytes=image_bytes(messages)
        )
        if items := history_items(history, reasoning=not self.reasoning_rejected):
            await thread.inject(items)
        await self.conversation.start_turn(user_input(new), request.effort)

    async def next_message(self, conversation: Conversation) -> Message:
        unmatched = conversation.held.keys() - self.calls
        try:
            async with asyncio.timeout(
                UNMATCHED_CALL_SECONDS if unmatched else IDLE_SECONDS
            ):
                return await conversation.thread.events.get()
        except TimeoutError:
            raise CodexError(
                UNSUPPORTED_VERSION if unmatched else "Codex stopped responding."
            ) from None

    async def messages(self) -> AsyncGenerator[Message]:
        """This step's events, until Codex waits on our tools or its turn ends."""
        while not self.finished:
            conversation = self.conversation
            assert conversation is not None
            message = await self.next_message(conversation)
            if message is STOPPED_EVENT:
                raise CodexStopped
            method, params = message["method"], message["params"]
            turn = params.get("turn") or {}
            if (params.get("turnId") or turn.get("id")) != conversation.turn_id:
                continue
            if method == TOOL_CALL:
                self.check_tool(params["tool"], params.get("namespace"))
                conversation.held[params["callId"]] = message["id"]
            elif "id" in message:
                raise CodexError("Codex asked for something Verstehen does not allow.")
            elif method == "item/started":
                self.check_item(params["item"]["type"], ITEM_TYPES, "webSearch")
            elif method == "item/agentMessage/delta":
                self.output_shown = self.output_shown or self.live
            elif method == "rawResponseItem/completed":
                self.take_raw_item(params["item"])
            elif method == "rawResponse/completed":
                self.response_completed = True
            elif method == "error" and params.get("willRetry"):
                self.check_retry()
            elif method == "turn/completed":
                await self.end_turn(conversation, turn)
            yield message
            if (
                self.response_completed
                and self.calls
                and self.calls <= conversation.held.keys()
            ):
                self.finished = True

    def is_ours(self, item: dict[str, Any]) -> bool:
        return item["type"] == "function_call" and item.get("namespace") is None

    def check_tool(self, name: str, namespace: str | None) -> None:
        ours = namespace is None and name in {
            tool["name"] for tool in self.request.tools
        }
        search = self.request.key.native_web_search and namespace == "web"
        if not ours and not search:
            raise CodexError(f"Codex used a tool Verstehen did not give it: {name}.")

    def check_item(self, kind: str, allowed: frozenset[str], search: str) -> None:
        if kind in COMPACTION_TYPES:
            raise CodexError(
                "The conversation no longer fits the model's context window.",
                "contextWindowExceeded",
            )
        if kind in allowed or (kind == search and self.request.key.native_web_search):
            return
        raise CodexError(f"Codex did something Verstehen does not allow: {kind}.")

    def take_raw_item(self, item: dict[str, Any]) -> None:
        self.check_item(item["type"], RAW_ITEM_TYPES, "web_search_call")
        if item["type"] == "function_call":
            self.check_tool(item["name"], item.get("namespace"))
        if self.is_ours(item):
            self.calls.add(item["call_id"])
            self.response_completed = False
        elif item["type"] == "message" and item["role"] == "assistant":
            self.output_shown = self.output_shown or self.live

    def check_retry(self) -> None:
        """Codex repeats a dropped reply from the start, so one already shown can't continue."""
        if self.output_shown or self.calls:
            raise CodexError("The connection to Codex dropped during the reply.")

    async def end_turn(self, conversation: Conversation, turn: dict[str, Any]) -> None:
        conversation.turn_id = None
        if turn["status"] == "completed":
            if not self.response_completed:
                raise CodexError(UNSUPPORTED_VERSION)
            self.finished = True
            return
        error = turn.get("error") or {}
        message = str(error.get("message"))
        if "invalid_encrypted_content" in message and not self.reasoning_rejected:
            self.reasoning_rejected = True
            await self.close()
            await self.start_thread()
        elif "max_output_tokens" in message:
            self.finished = self.cut_short = True
        elif turn["status"] == "interrupted":
            raise CodexError("Codex stopped before finishing its reply.")
        else:
            raise turn_error(error)

    async def close(self) -> None:
        conversation, self.conversation = self.conversation, None
        if conversation is not None:
            await conversation.close()


@dataclass
class CodexStreamedResponse(StreamedResponse):
    """Turns a step's events into response parts.
    A live one shows deltas as they come; otherwise only output Codex finished counts.
    """

    _step: CodexStep
    _timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))
    _streamed_items: dict[str, int] = field(default_factory=dict)
    _unfinished: list[dict[str, Any]] = field(default_factory=list)
    _usage_received: bool | None = field(default=False, init=False)

    async def _get_event_iterator(self) -> AsyncIterator[ModelResponseStreamEvent]:
        async for message in self._step.messages():
            for event in self._events(message["method"], message["params"]):
                yield event
        for event in self._finished_items():
            yield event
        if self._step.cut_short:
            self.finish_reason = "length"
        else:
            self.finish_reason = "tool_call" if self._step.calls else "stop"

    def _events(
        self, method: str, params: dict[str, Any]
    ) -> Iterator[ModelResponseStreamEvent]:
        if method == "rawResponseItem/completed":
            if self._step.live:
                yield from self._item_events(params["item"])
            else:
                self._unfinished.append(params["item"])
        elif method == "rawResponse/completed":
            yield from self._finished_items()
            self.provider_response_id = params.get("responseId")
            self._count(params.get("usage"))
        elif method == "error":
            self._unfinished.clear()
        elif self._step.live and method == "item/agentMessage/delta":
            self._streamed_items[params["itemId"]] = 0
            yield from self._parts_manager.handle_text_delta(
                vendor_part_id=params["itemId"], content=params["delta"]
            )
        elif self._step.live and method == "item/reasoning/summaryTextDelta":
            yield from self._thinking_delta(
                params["itemId"], params["summaryIndex"], params["delta"]
            )

    def _thinking_delta(
        self, item_id: str, section: int, delta: str
    ) -> Iterator[ModelResponseStreamEvent]:
        previous = self._streamed_items.get(item_id, section)
        self._streamed_items[item_id] = section
        yield from self._parts_manager.handle_thinking_delta(
            vendor_part_id=item_id,
            content=delta if section == previous else f"\n\n{delta}",
            id=item_id,
            provider_name=CODEX_PROVIDER,
        )

    def _finished_items(self) -> Iterator[ModelResponseStreamEvent]:
        for item in self._unfinished:
            yield from self._item_events(item)
        self._unfinished.clear()

    def _item_events(self, item: dict[str, Any]) -> Iterator[ModelResponseStreamEvent]:
        streamed = item.get("id") in self._streamed_items
        if item["type"] == "reasoning":
            summary = "\n\n".join(part["text"] for part in item.get("summary") or [])
            yield from self._parts_manager.handle_thinking_delta(
                vendor_part_id=item["id"],
                content=None if streamed else summary,
                id=item["id"],
                signature=item.get("encrypted_content"),
                provider_name=CODEX_PROVIDER,
            )
        elif item["type"] == "message" and item["role"] == "assistant" and not streamed:
            yield from self._parts_manager.handle_text_delta(
                vendor_part_id=item["id"],
                content="".join(part.get("text", "") for part in item["content"]),
            )
        elif self._step.is_ours(item):
            yield self._parts_manager.handle_tool_call_part(
                vendor_part_id=item["call_id"],
                tool_name=item["name"],
                args=item["arguments"],
                tool_call_id=item["call_id"],
            )

    def _count(self, usage: dict[str, int] | None) -> None:
        """Add one model reply's tokens; Codex's own web search can take several replies."""
        if usage is None:
            return
        self._add_usage(
            RequestUsage(
                input_tokens=usage["inputTokens"],
                output_tokens=usage["outputTokens"],
                cache_read_tokens=usage["cachedInputTokens"],
                cache_write_tokens=usage.get("cacheWriteInputTokens", 0),
                output_reasoning_tokens=usage["reasoningOutputTokens"],
            ),
            reported=True,
        )

    async def close_stream(self) -> None:
        conversation = self._step.conversation
        await self._step.close()
        if conversation is not None:
            conversation.thread.events.put_nowait(STOPPED_EVENT)

    def get_stream_cancel_errors(self) -> tuple[type[BaseException], ...]:
        return (CodexError,)

    @property
    def model_name(self) -> str:
        return self._step.request.key.model

    @property
    def provider_name(self) -> str:
        return CODEX_PROVIDER

    @property
    def provider_url(self) -> str | None:
        return None

    @property
    def timestamp(self) -> datetime:
        return self._timestamp


class CodexModel(Model):
    """A Codex model whose thread stays open between requests, waiting on our unanswered tool calls.
    `async with` gives one run its own threads and closes them; other runs share `pool` by conversation.
    """

    def __init__(
        self,
        client: CodexClient,
        pool: CodexConversationPool,
        model: str,
        thinking_level: ThinkingEffort | None,
        *,
        context_limit: int | None = None,
        accepts_images: bool = True,
    ):
        profile = ModelProfile(
            supports_thinking=True,
            supports_image_input=accepts_images,
            supports_document_input=False,
            supports_audio_file_input=False,
            supports_video_input=False,
            supported_native_tools=self.supported_native_tools(),
        )
        if context_limit is not None:
            profile["context_window"] = context_limit
        super().__init__(profile=profile)
        self.client = client
        self.pool = pool
        self.model = model
        self.thinking_level = thinking_level
        self.run_pool: CodexConversationPool | None = None
        self.entered = 0

    @property
    def model_name(self) -> str:
        return self.model

    @property
    def system(self) -> str:
        return CODEX_PROVIDER

    @classmethod
    def supported_native_tools(cls) -> frozenset[type[AbstractNativeTool]]:
        return frozenset({WebSearchTool})

    async def __aenter__(self) -> Self:
        self.entered += 1
        if self.run_pool is None:
            self.run_pool = CodexConversationPool()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.entered -= 1
        if self.entered == 0 and self.run_pool is not None:
            run_pool, self.run_pool = self.run_pool, None
            await run_pool.close()

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        async with self.step(
            messages, model_settings, model_request_parameters, None, live=False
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
    ) -> AsyncGenerator[StreamedResponse]:
        async with self.step(
            messages,
            model_settings,
            model_request_parameters,
            run_context,
            live=self.run_pool is None,
        ) as response:
            yield response

    @asynccontextmanager
    async def step(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None,
        *,
        live: bool,
    ) -> AsyncGenerator[CodexStreamedResponse]:
        """Run one step, keeping its thread for the conversation's next one only if it succeeds."""
        _, parameters = self.prepare_request(model_settings, model_request_parameters)
        request = self.codex_request(messages, parameters)
        pool, conversation_id = self.owner(run_context)
        step = CodexStep(self.client, request, live=live)
        kept = False
        try:
            await step.begin(pool.take(conversation_id) if pool is not None else None)
            response = CodexStreamedResponse(parameters, step)
            yield response
            if step.finished and not step.cut_short and pool is not None:
                assert step.conversation is not None
                reply = response_key(response.get())
                step.conversation.seen = [*request.history, reply]
                kept = True
                await pool.put(conversation_id, step.conversation)
        finally:
            if not kept:
                await step.close()

    def owner(
        self, run_context: RunContext[Any] | None
    ) -> tuple[CodexConversationPool | None, str]:
        """Who keeps the thread between requests; without an owner it closes after one."""
        if self.run_pool is not None:
            return self.run_pool, OWN_RUN
        if run_context is not None and run_context.conversation_id:
            return self.pool, run_context.conversation_id
        return None, ""

    def codex_request(
        self, messages: list[ModelMessage], parameters: ModelRequestParameters
    ) -> CodexRequest:
        definitions = [*parameters.function_tools, *parameters.output_tools]
        tools = [dynamic_tool(tool) for tool in definitions]
        key = ConversationKey(
            self.model,
            base_instructions(messages, parameters),
            json.dumps(tools),
            bool(parameters.native_tools),
        )
        return CodexRequest(
            messages, history_keys(messages), key, tools, self.thinking_level
        )
