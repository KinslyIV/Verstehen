"""Claude Code model backed by the public Python Agent SDK."""

from __future__ import annotations

import math
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing, asynccontextmanager
from typing import Any, ClassVar

import httpx2
from claude_agent_sdk import ClaudeAgentOptions, Message
from pydantic_ai import RunContext
from pydantic_ai.exceptions import UnexpectedModelBehavior, UserError
from pydantic_ai.messages import DocumentMediaType, ModelMessage, ModelResponse
from pydantic_ai.models import (
    Model,
    ModelRequestParameters,
    StreamedResponse,
    check_allow_model_requests,
)
from pydantic_ai.models._tool_choice import resolve_tool_choice, support_tool_forcing
from pydantic_ai.native_tools import AbstractNativeTool
from pydantic_ai.profiles import (
    ModelProfile,
    ToolAdditionMode,
    ToolDeferralMode,
    merge_profile,
)
from pydantic_ai.profiles.anthropic import (
    ANTHROPIC_THINKING_BUDGET_MAP,
    anthropic_model_profile,
)
from pydantic_ai.settings import ModelSettingName, ModelSettings
from pydantic_ai.usage import RequestUsage

from ._messages import wire_messages
from ._request import application_headers
from ._response import BASE_URL, PROVIDER, ClaudeCodeStreamedResponse
from ._schema import ToolSchemaTransformer
from ._transport import ClaudeCodeTransport

# The output limit, raised to leave this much room beyond a larger thinking budget.
MAX_TOKENS = 16384
TOKENS_AFTER_THINKING = 4096
SAMPLING_SETTINGS = ("temperature", "top_p", "top_k", "stop_sequences")
DOCUMENT_TYPES: frozenset[DocumentMediaType] = frozenset(
    {"application/pdf", "text/plain"}
)


class ClaudeCodeModel(Model):
    """Run the installed Claude Code through the SDK; Pydantic AI owns tools and history.
    `allow_usage_credits` accepts reported paid usage; it cannot prevent the first charge.
    """

    unsupported_settings: ClassVar[frozenset[ModelSettingName]] = frozenset(
        {
            "frequency_penalty",
            "logit_bias",
            "max_retries",
            "presence_penalty",
            "seed",
            "service_tier",
        }
    )
    supported_tool_addition_modes: ClassVar[frozenset[ToolAdditionMode]] = frozenset()
    supported_tool_deferral_modes: ClassVar[frozenset[ToolDeferralMode]] = frozenset()

    def __init__(
        self,
        model_name: str,
        *,
        sdk_options: ClaudeAgentOptions,
        event_handler: Callable[[Message], None] | None = None,
        idle_timeout: float = 300,
        total_timeout: float = 1800,
        allow_usage_credits: bool = False,
    ) -> None:
        for timeout in (idle_timeout, total_timeout):
            if not math.isfinite(timeout) or timeout <= 0:
                raise UserError("Claude SDK timeouts must be finite positive seconds.")
        super().__init__()
        self._model_name = model_name
        self._transport = ClaudeCodeTransport(
            sdk_options, idle_timeout, total_timeout, allow_usage_credits, event_handler
        )

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def system(self) -> str:
        return "claude-code"

    @property
    def canonical_system(self) -> str:
        return PROVIDER

    @property
    def base_url(self) -> str:
        return BASE_URL

    def _provider_model_profile(self) -> ModelProfile:
        # Use core's instruction/tool-availability fallback instead of claiming
        # API roles that Claude Code's streaming input cannot represent.
        return merge_profile(
            anthropic_model_profile(self._model_name),
            ModelProfile(
                json_schema_transformer=ToolSchemaTransformer,
                supports_inline_system_prompts=False,
                supported_document_media_types=DOCUMENT_TYPES,
                supports_audio_file_input=False,
                supports_video_input=False,
                rejects_unpaired_tool_calls=True,
            ),
        )

    @classmethod
    def supported_native_tools(cls) -> frozenset[type[AbstractNativeTool]]:
        return frozenset()

    def _default_structured_output_mode(
        self,
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ):
        # Thinking rejects the forced tool choice that tool output relies on.
        thinking = model_request_parameters.thinking
        if thinking is None:
            thinking = (model_settings or {}).get("thinking")
        if model_request_parameters.output_tools and thinking:
            return "prompted"
        return super()._default_structured_output_mode(
            model_settings, model_request_parameters
        )

    def _tools(
        self, settings: ModelSettings, parameters: ModelRequestParameters
    ) -> dict[str, Any]:
        """The request's `tools` and `tool_choice`."""
        tools = parameters.declared_tool_defs
        resolved = resolve_tool_choice(settings, parameters)
        names = None
        if isinstance(resolved, tuple):
            resolved, names = resolved
        forced = resolved == "required" and support_tool_forcing(
            self.model_name,
            settings,
            "Extended thinking doesn't support forcing tool use. Disable thinking or use "
            "`tool_choice='auto'`."
            if parameters.thinking
            else None,
        )
        choice: dict[str, Any] = {"type": resolved}
        if resolved == "required":
            choice = {"type": "any" if forced else "auto"}
        if names is not None:
            if forced and len(names) == 1:
                choice = {"type": "tool", "name": next(iter(names))}
            else:
                tools = {name: tool for name, tool in tools.items() if name in names}
        if not tools:
            return {}
        if "parallel_tool_calls" in settings and choice["type"] != "none":
            choice["disable_parallel_tool_use"] = not settings["parallel_tool_calls"]
        return {
            "tools": [
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "input_schema": tool.parameters_json_schema,
                }
                for tool in tools.values()
            ],
            "tool_choice": choice,
        }

    def _body(
        self,
        messages: list[ModelMessage],
        settings: ModelSettings,
        parameters: ModelRequestParameters,
    ) -> dict[str, object]:
        """The Messages API request that the SDK transport carries."""
        system, wire = wire_messages(self, messages)
        joined = "\n\n".join(system)
        prompt: object = joined
        if instructions := self._get_instruction_parts(messages, parameters):
            texts = [joined] if joined else []
            texts += [part.content for part in instructions]
            prompt = [{"type": "text", "text": text} for text in texts]
        thinking = parameters.thinking
        budget = ANTHROPIC_THINKING_BUDGET_MAP[thinking] if thinking else 0
        body: dict[str, object] = {
            "model": self.model_name,
            "messages": wire,
            "stream": True,
            "max_tokens": settings.get(
                "max_tokens", max(MAX_TOKENS, budget + TOKENS_AFTER_THINKING)
            ),
            **self._tools(settings, parameters),
        }
        if prompt:
            body["system"] = prompt
        body |= {key: settings[key] for key in SAMPLING_SETTINGS if key in settings}
        extra = settings.get("extra_body")
        if isinstance(extra, dict):
            body |= extra
        return body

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
            result = response.get()
        return result

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[object] | None = None,
    ) -> AsyncGenerator[StreamedResponse]:
        check_allow_model_requests()
        supplied = model_settings or {}
        headers = application_headers(supplied.get("extra_headers", {}).items())
        if supplied.get("max_retries"):
            raise UserError(
                "Automatic transport retries are disabled for subscription-backed requests."
            )
        if model_request_parameters.native_tools:
            raise UserError("Only Pydantic AI function and output tools may execute.")
        prepared, parameters = self.prepare_request(
            model_settings, model_request_parameters
        )
        settings = prepared or {}
        lowered = [(name.lower(), value) for name, value in headers]
        betas = ",".join(
            value for name, value in lowered if name == "anthropic-beta"
        ).split(",")
        timeout = settings.get("timeout")
        stream = self._transport.stream(
            self._body(messages, settings, parameters),
            ",".join(sorted({beta.strip() for beta in betas if beta.strip()})),
            timeout.read if isinstance(timeout, httpx2.Timeout) else timeout,
            [header for header in lowered if header[0] != "anthropic-beta"],
        )
        async with aclosing(stream):
            events = aiter(stream)
            # Failures before the reply starts are raised on entering, not mid-stream.
            first = await anext(events, None)
            if first is None or first.get("type") != "message_start":
                raise UnexpectedModelBehavior("Claude Code returned no response.")
            response = ClaudeCodeStreamedResponse(
                parameters, first=first, events=events, close=stream.aclose
            )
            response.canonical_system = PROVIDER
            response.provider_details = {
                "transport": "claude-agent-sdk",
                "upstream_http_metadata_available": False,
            }
            yield response

    async def count_tokens(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> RequestUsage:
        raise UserError(
            "The Agent SDK does not expose a quota-free token counting endpoint."
        )
