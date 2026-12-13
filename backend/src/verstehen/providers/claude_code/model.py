"""Claude Code model backed by the public Python Agent SDK."""

from __future__ import annotations

import math
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from functools import cached_property
from typing import ClassVar

import httpx2
from anthropic import APIConnectionError, AsyncAnthropic
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKError, Message
from pydantic_ai import RunContext
from pydantic_ai.exceptions import (
    ModelConnectionError,
    UnexpectedModelBehavior,
    UserError,
)
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import (
    ModelRequestParameters,
    StreamedResponse,
)
from pydantic_ai.models.anthropic import AnthropicModel
from pydantic_ai.native_tools import AbstractNativeTool
from pydantic_ai.profiles import ToolAdditionMode, ToolDeferralMode
from pydantic_ai.profiles.anthropic import AnthropicModelProfile
from pydantic_ai.providers.anthropic import AnthropicProvider
from pydantic_ai.settings import ModelSettingName, ModelSettings
from pydantic_ai.usage import RequestUsage

from ._request import application_headers
from ._transport import ClaudeCodeTransport


class ClaudeCodeModel(AnthropicModel):
    """Run the installed Claude Code through the SDK; Pydantic AI owns tools and history.
    `allow_usage_credits` accepts reported paid usage; it cannot prevent the first charge.
    """

    unsupported_settings: ClassVar[frozenset[ModelSettingName]] = (
        AnthropicModel.unsupported_settings
        | frozenset[ModelSettingName]({"max_retries"})
    )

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
        transport = ClaudeCodeTransport(
            sdk_options, idle_timeout, total_timeout, allow_usage_credits, event_handler
        )
        client = AsyncAnthropic(
            api_key="local-sdk-placeholder",
            base_url="https://claude-agent-sdk.invalid",
            max_retries=0,
            http_client=httpx2.AsyncClient(transport=transport, trust_env=False),
        )
        super().__init__(
            model_name, provider=AnthropicProvider(anthropic_client=client)
        )

    supported_tool_addition_modes: ClassVar[frozenset[ToolAdditionMode]] = frozenset()
    supported_tool_deferral_modes: ClassVar[frozenset[ToolDeferralMode]] = frozenset()

    @cached_property
    def profile(self) -> AnthropicModelProfile:
        # Use core's instruction/tool-availability fallback instead of claiming
        # API roles that Claude Code's streaming input cannot represent.
        return {
            **super().profile,
            "supports_inline_system_prompts": False,
            "supports_request_scoped_system_prompts": False,
            "supported_native_tools": frozenset(),
        }

    @property
    def system(self) -> str:
        return "claude-code"

    @classmethod
    def supported_native_tools(cls) -> frozenset[type[AbstractNativeTool]]:
        return frozenset()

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
        settings = model_settings or {}
        if headers := settings.get("extra_headers"):
            application_headers(headers.items())
        if settings.get("max_retries"):
            raise UserError(
                "Automatic transport retries are disabled for subscription-backed requests."
            )
        if model_request_parameters.native_tools:
            raise UserError("Only Pydantic AI function and output tools may execute.")
        try:
            async with super().request_stream(
                messages, model_settings, model_request_parameters, run_context
            ) as response:
                response.provider_details = {
                    **(response.provider_details or {}),
                    "transport": "claude-agent-sdk",
                    "upstream_http_metadata_available": False,
                }
                yield response
        except ModelConnectionError as exc:
            cause = exc.__cause__
            if isinstance(cause, APIConnectionError) and isinstance(
                cause.__cause__, (ClaudeSDKError, UserError, UnexpectedModelBehavior)
            ):
                raise cause.__cause__
            raise

    async def count_tokens(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> RequestUsage:
        raise UserError(
            "The Agent SDK does not expose a quota-free token counting endpoint."
        )
