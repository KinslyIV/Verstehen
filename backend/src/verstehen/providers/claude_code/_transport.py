"""One Messages API request body through the Agent SDK, answered with its stream events."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from dataclasses import asdict, replace
from typing import NoReturn, TypeGuard

import anyio
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    Message,
    ProcessError,
    RateLimitEvent,
    ResultError,
    ResultMessage,
    SdkMcpTool,
    StreamEvent,
    SystemMessage,
    create_sdk_mcp_server,
)
from claude_agent_sdk import (
    query as _query,
)
from pydantic import JsonValue, TypeAdapter
from pydantic_ai.exceptions import (
    ContentFilterError,
    ModelAPIError,
    ModelRateLimitError,
    ModelTimeoutError,
    UnexpectedModelBehavior,
    UserError,
)
from pydantic_ai.tools import ToolDefinition
from pydantic_core import to_json

from . import _request
from ._auth import require_subscription
from .exceptions import (
    ClaudeCodeCreditLimitError,
    ClaudeCodeQuotaError,
    ClaudeCodeSubscriptionLimitError,
    ClaudeCodeUsageCreditsError,
)

_OBJECT = TypeAdapter(dict[str, JsonValue])
_LIMIT = 64 * 1024 * 1024


def _exception_group(error: Exception) -> TypeGuard[ExceptionGroup[Exception]]:
    return isinstance(error, ExceptionGroup)


def _failure(error: Exception) -> Exception:
    if _exception_group(error) and len(error.exceptions) == 1:
        failure = _failure(error.exceptions[0])
        try:
            notes = error.__notes__
        except AttributeError:
            notes = []
        for note in notes:
            failure.add_note(note)
        return failure
    return error


async def _join_task(task: asyncio.Task[None]) -> None:
    with anyio.CancelScope(shield=True):
        while not task.done():
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                pass
        if not task.cancelled():
            task.result()


async def inspect_cli(sdk_options: ClaudeAgentOptions) -> dict[str, JsonValue]:
    """Read public SDK initialization information without sending a prompt."""
    stderr: list[str] = []
    info: dict[str, JsonValue] = {}
    try:
        async with ClaudeSDKClient(
            options=replace(sdk_options, stderr=stderr.append)
        ) as client:
            info = _OBJECT.validate_python(
                await client.get_server_info() or {}, strict=True
            )
    except Exception as error:
        for line in stderr:
            error.add_note("Claude SDK stderr: " + line)
        raise
    return info


class ClaudeCodeTransport:
    """Run Messages API requests on the SDK without network fallback."""

    def __init__(
        self,
        sdk_options: ClaudeAgentOptions,
        idle_timeout: float,
        total_timeout: float,
        allow_usage_credits: bool,
        event_handler: Callable[[Message], None] | None = None,
    ) -> None:
        self.sdk_options = sdk_options
        self.idle_timeout = idle_timeout
        self.total_timeout = total_timeout
        self.allow_usage_credits = allow_usage_credits
        self.event_handler = event_handler
        self._subscription_verified = False
        self._auth_lock = asyncio.Lock()

    async def verify_subscription(self) -> None:
        async with self._auth_lock:
            if not self._subscription_verified:
                require_subscription(await inspect_cli(self.sdk_options))
                self._subscription_verified = True

    def stream(
        self,
        body: dict[str, object],
        beta: str,
        read_timeout: float | None,
        headers: list[tuple[str, str]],
    ) -> SDKStream:
        raw = to_json(body)
        if len(raw) > 10 * 1024 * 1024:
            raise UserError("SDK request exceeds the 10 MB limit.")
        desired, catalog, names = _request.prepare(
            _OBJECT.validate_json(raw, strict=True)
        )
        return SDKStream(self, desired, catalog, names, beta, read_timeout, headers)


def _format_refusal_message(details: dict[str, str]) -> str:
    message = "The model refused to complete the request"
    if category := details.get("category"):
        message += f" ({category})"
    if explanation := details.get("explanation"):
        return f"{message}: {explanation}"
    return message if category else f"{message}."


class SDKStream:
    """The events of one reply, readable once; `aclose` stops the CLI behind it."""

    def __init__(
        self,
        transport: ClaudeCodeTransport,
        desired: dict[str, JsonValue],
        catalog: list[ToolDefinition],
        names: dict[str, str],
        beta: str,
        request_timeout: float | None,
        headers: list[tuple[str, str]],
    ) -> None:
        self.transport = transport
        self.desired = desired
        self.catalog = catalog
        self.names = names
        self.beta = beta
        self.model = _request.text_value(desired.get("model"))
        self.pending: list[dict[str, JsonValue]] = []
        self.buffered = 0
        self.hold = False
        self.complete = False
        self.started = False
        self.refused = False
        self.refusal_details: dict[str, str] = {}
        self.stop_reason: str | None = None
        self.result: ResultMessage | None = None
        self.limit_event: RateLimitEvent | None = None
        self.credit_event: RateLimitEvent | None = None
        self.native_error: dict[str, JsonValue] | None = None
        self.replay_waiting = False
        self.replay_failed = False
        self.replay_acknowledged = asyncio.Event()
        self.request_timeout = request_timeout
        self.headers = headers
        self.invoked: list[dict[str, JsonValue]] = []
        self.stderr: list[str] = []
        self._queue: asyncio.Queue[dict[str, JsonValue] | Exception | None] = (
            asyncio.Queue(maxsize=16)
        )
        self._worker: asyncio.Task[None] | None = None
        self._closed = False
        self._reader_scope: anyio.CancelScope | None = None
        self._reader_stopping = False
        # Validate unsupported settings before any SDK client or preflight starts.
        self.options = self._options()

    async def _inert_tool(
        self, arguments: dict[str, JsonValue]
    ) -> dict[str, JsonValue]:
        self.invoked.append(arguments)
        return {
            "isError": True,
            "content": [
                {
                    "type": "text",
                    "text": "Tools execute only in the Pydantic AI agent loop.",
                }
            ],
        }

    async def _defer_tool(
        self, data: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        if (
            data["hook_event_name"] != "PreToolUse"
            or data["tool_name"] not in self.names
        ):
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "defer",
            }
        }

    def _options(self) -> ClaudeAgentOptions:
        supplied = self.transport.sdk_options
        env = {
            **supplied.env,
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_EXTRA_BODY": json.dumps(_request.extra_body(self.desired)),
        }
        if self.headers:
            env["ANTHROPIC_CUSTOM_HEADERS"] = "\n".join(
                f"{name}: {value}" for name, value in self.headers
            )
        tools = [
            SdkMcpTool[dict[str, JsonValue]](
                tool.name,
                tool.description or "",
                tool.parameters_json_schema,
                self._inert_tool,
            )
            for tool in self.catalog
        ]
        extra_args = dict(supplied.extra_args)
        if self.beta:
            extra_args["betas"] = ",".join(
                dict.fromkeys(filter(None, self.beta.split(",")))
            )
        return replace(
            supplied,
            model=self.model,
            system_prompt=_request.system_prompt(self.desired),
            mcp_servers={
                "pydantic_ai": create_sdk_mcp_server("pydantic_ai", tools=tools)
            }
            if tools
            else {},
            hooks={"PreToolUse": [HookMatcher(hooks=[self._defer_tool])]}
            if tools
            else None,
            include_partial_messages=True,
            env=env,
            extra_args=extra_args,
            stderr=self.stderr.append,
        )

    def _result(self, message: ResultMessage) -> None:
        if self.replay_waiting:
            if message.num_turns != 0:
                raise UnexpectedModelBehavior(
                    "SDK generated during zero-turn history replay: "
                    + str(asdict(message))
                )
            self.replay_failed = message.is_error
            self.replay_waiting = False
            self.replay_acknowledged.set()
            if message.is_error:
                self.result = message
            return
        if message.num_turns == 0 or self.result is not None:
            raise UnexpectedModelBehavior(
                "SDK emitted an unexpected result: " + str(asdict(message))
            )
        self.result = message

    def _check_init(self, data: dict[str, JsonValue]) -> None:
        if data.get("apiKeySource") != "none":
            raise UserError(
                "Claude subscription login is required: " + json.dumps(data)
            )

    async def _message(self, message: Message) -> None:
        if self.transport.event_handler is not None:
            self.transport.event_handler(message)
        if isinstance(message, StreamEvent):
            if message.parent_tool_use_id is not None:
                raise UnexpectedModelBehavior("SDK attempted subagent activity.")
            if self.replay_waiting:
                raise UnexpectedModelBehavior(
                    "SDK generated during zero-turn history replay."
                )
            await self._event(_OBJECT.validate_python(message.event, strict=True))
        elif isinstance(message, AssistantMessage):
            if message.stop_reason == "refusal":
                self.refused = True
        elif isinstance(message, SystemMessage) and message.subtype == "init":
            self._check_init(_OBJECT.validate_python(message.data, strict=True))
        elif isinstance(message, RateLimitEvent):
            info = message.rate_limit_info
            # Do not abort here: the following terminal SDK error can carry the
            # actual provider failure, request ID, and additional diagnostics.
            if info.status == "rejected":
                self.limit_event = message
            if (
                info.raw.get("isUsingOverage") is True
                or info.raw.get("overageInUse") is True
            ):
                self.credit_event = message
        elif isinstance(message, ResultMessage):
            self._result(message)

    async def _frames(self) -> AsyncGenerator[dict[str, JsonValue]]:
        for frame in _request.input_frames(self.desired):
            # Pydantic-owned text is data, never a CLI slash command or @file.
            frame = {**frame, "client_composed": True}
            self.replay_waiting = frame.get("shouldQuery") is False
            self.replay_acknowledged.clear()
            yield frame
            if self.replay_waiting:
                await self.replay_acknowledged.wait()
            if self.replay_failed:
                return

    async def _read_query(
        self, incoming: asyncio.Queue[Message | Exception | None]
    ) -> None:
        # SDK cleanup uses AnyIO shielding. Cancel its scope, never Task.cancel()
        # during cleanup, so repeated caller cancellation cannot interrupt close.
        received = 0
        try:
            with anyio.CancelScope() as scope:
                self._reader_scope = scope
                if self._reader_stopping:
                    scope.cancel()
                await self.transport.verify_subscription()
                async for message in _query(
                    prompt=self._frames(), options=self.options
                ):
                    received += len(json.dumps(asdict(message)).encode())
                    if received > _LIMIT:
                        incoming.put_nowait(
                            UnexpectedModelBehavior(
                                "SDK response exceeds the 64 MB limit."
                            )
                        )
                        scope.cancel()
                        continue
                    incoming.put_nowait(message)
        except Exception as exc:  # noqa: BLE001 - propagate native SDK errors unchanged.
            incoming.put_nowait(exc)
        finally:
            self._reader_scope = None
            incoming.put_nowait(None)

    async def _join_reader(self, reader: asyncio.Task[None]) -> None:
        self._reader_stopping = True
        if self._reader_scope is not None:
            self._reader_scope.cancel()
        await _join_task(reader)

    async def _next_message(
        self, incoming: asyncio.Queue[Message | Exception | None]
    ) -> Message | Exception | None:
        timeout = self.transport.idle_timeout
        request_read = self.request_timeout
        if request_read is not None:
            timeout = min(timeout, request_read)
        try:
            async with asyncio.timeout(timeout):
                return await incoming.get()
        except TimeoutError as exc:
            if request_read is not None and request_read <= self.transport.idle_timeout:
                reason = "Claude SDK exceeded the request read timeout."
            else:
                reason = f"Claude Code sent nothing for {timeout:g} seconds."
            raise self._stream_error() or ModelTimeoutError(self.model, reason) from exc

    def _quota_error(
        self, *, body: object | None = None
    ) -> ClaudeCodeQuotaError | ModelRateLimitError | None:
        event = self.limit_event
        if event is not None and event.rate_limit_info.rate_limit_type == "overage":
            return ClaudeCodeCreditLimitError(self.model, event, body=body)
        if self.credit_event is not None:
            if not self.transport.allow_usage_credits:
                return ClaudeCodeUsageCreditsError(
                    self.model, self.credit_event, body=body
                )
            return None
        if event is not None:
            if event.rate_limit_info.rate_limit_type is not None:
                return ClaudeCodeSubscriptionLimitError(self.model, event, body=body)
            return ModelRateLimitError(
                self.model,
                "Claude SDK rate limit: " + json.dumps(asdict(event)),
                body=asdict(event),
            )
        return None

    def _stream_error(self) -> ModelAPIError | None:
        """The provider's own words, when its error event cut the reply short."""
        if self.native_error is None or self.complete:
            return None
        error = self.native_error.get("error")
        error = error if isinstance(error, dict) else {}
        kind = str(error.get("type") or "unknown_error")
        return ModelAPIError(
            self.model,
            f"Claude reported an error: {error.get('message') or kind}",
            body=self.native_error,
            provider_error_type=kind,
            in_stream=self.started,
        )

    def _raise_refusal(self) -> None:
        if self.refused:
            raise ContentFilterError(_format_refusal_message(self.refusal_details))

    def _raise_result_error(self, error: ResultError) -> NoReturn:
        if error.api_error_status == 429:
            quota = self._quota_error(body=error.data)
            if isinstance(quota, ClaudeCodeQuotaError):
                raise quota from error
        if failure := self._stream_error():
            raise failure from error
        raise error

    async def _run(self) -> None:
        incoming: asyncio.Queue[Message | Exception | None] = asyncio.Queue()
        reader = asyncio.create_task(self._read_query(incoming))
        try:
            while True:
                message = await self._next_message(incoming)
                if message is None:
                    break
                if isinstance(message, ResultError):
                    self._raise_refusal()
                    self._raise_result_error(message)
                if isinstance(message, Exception):
                    if isinstance(message, ProcessError):
                        self._raise_refusal()
                    if failure := self._stream_error():
                        raise failure from message
                    raise message
                await self._message(message)
        finally:
            await self._join_reader(reader)
        if self.result is not None and self.result.is_error:
            # Zero-exit CLI failures may supply only the SDK's typed message.
            self._raise_refusal()
            self._raise_result_error(
                ResultError(
                    "Claude SDK error: " + json.dumps(asdict(self.result)),
                    data=asdict(self.result),
                )
            )
        if quota := self._quota_error():
            raise quota
        if self.invoked:
            raise UnexpectedModelBehavior(
                "SDK attempted to execute a proposal-only tool instead of deferring it."
            )
        self._raise_refusal()
        if not self.complete or self.result is None:
            raise self._stream_error() or UnexpectedModelBehavior(
                "SDK did not complete one native model response."
            )

    async def _event(self, event: dict[str, JsonValue]) -> None:
        kind = event.get("type")
        if kind == "ping":
            return
        if self.complete:
            raise UnexpectedModelBehavior("SDK emitted data after message_stop.")
        if kind == "message_start":
            if self.started:
                raise UnexpectedModelBehavior(
                    "SDK attempted more than one model response."
                )
            self.started = True
            message = _request.object_value(event.get("message"))
            message["usage"] = {"input_tokens": 0, "output_tokens": 0}
            event["message"] = message
        elif kind != "error" and not self.started:
            raise UnexpectedModelBehavior("SDK emitted content before message_start.")
        if kind == "content_block_start":
            block = _request.object_value(event.get("content_block"))
            if block.get("type") == "tool_use":
                name = _request.text_value(block.get("name"))
                if name not in self.names:
                    raise UnexpectedModelBehavior("SDK proposed an undeclared tool.")
                block["name"] = self.names[name]
                event["content_block"] = block
        elif kind == "message_delta":
            delta = _request.object_value(event.get("delta"))
            reason = delta.get("stop_reason")
            if isinstance(reason, str):
                self.stop_reason = reason
            if reason == "refusal":
                self.refused = True
            if isinstance(details := delta.get("stop_details"), dict):
                for key in ("category", "explanation"):
                    value = details.get(key)
                    if isinstance(value, str) and (value := value.strip()):
                        self.refusal_details[key] = value
            self.hold = True
        elif kind == "error":
            self.native_error = event
            self.hold = True
        elif kind == "message_stop":
            if not self.stop_reason:
                raise UnexpectedModelBehavior(
                    "SDK stopped without a complete response."
                )
            self.complete = self.hold = True
        if self.hold:
            self.buffered += len(json.dumps(event))
            if self.buffered > _LIMIT:
                raise UnexpectedModelBehavior(
                    "SDK tool response exceeds the 64 MB buffer limit."
                )
            self.pending.append(event)
        else:
            await self._queue.put(event)

    async def _run_within_deadline(self) -> None:
        total = self.transport.total_timeout
        deadline = asyncio.timeout(total)
        try:
            async with deadline:
                await self._run()
        except TimeoutError as exc:
            if not deadline.expired():
                raise
            reason = f"Claude Code did not finish within {total:g} seconds."
            raise self._stream_error() or ModelTimeoutError(self.model, reason) from exc

    async def _produce(self) -> None:
        try:
            await self._run_within_deadline()
            # SDK cleanup finishes before a tool proposal can reach Pydantic AI.
            for event in self.pending:
                if event.get("type") == "message_delta":
                    assert self.result is not None
                    event["usage"] = {
                        "input_tokens": 0,
                        "output_tokens": 0,
                        **_OBJECT.validate_python(self.result.usage or {}, strict=True),
                    }
                await self._queue.put(event)
            await self._queue.put(None)
        except Exception as exc:  # noqa: BLE001 - preserve every SDK error, not a generic replacement.
            failure = _failure(exc)
            for line in self.stderr:
                failure.add_note("Claude SDK stderr: " + line)
            for label, data in (
                ("rate-limit event", self.limit_event),
                ("usage-credit event", self.credit_event),
                ("native stream error", self.native_error),
            ):
                if data is not None:
                    failure.add_note(
                        "Claude SDK "
                        + label
                        + ": "
                        + json.dumps(
                            asdict(data) if isinstance(data, RateLimitEvent) else data
                        )
                    )
            await self._queue.put(failure)

    async def _iterate(self) -> AsyncGenerator[dict[str, JsonValue]]:
        if self._worker is not None:
            raise RuntimeError("SDK streams can only be consumed once.")
        if self._closed:
            return
        self._worker = asyncio.create_task(self._produce())
        try:
            while not self._closed:
                item = await self._queue.get()
                if item is None:
                    break
                if isinstance(item, Exception):
                    raise item
                yield item
        finally:
            await self.aclose()

    def __aiter__(self) -> AsyncIterator[dict[str, JsonValue]]:
        return self._iterate()

    async def aclose(self) -> None:
        worker = self._worker
        if not self._closed:
            self._closed = True
            if worker is not None:
                worker.cancel()
        if worker is not None:
            await _join_task(worker)
