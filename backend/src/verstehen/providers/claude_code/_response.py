"""The SDK's Claude stream events as a Pydantic AI streamed response."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import FinishReason, ModelResponseStreamEvent
from pydantic_ai.models import StreamedResponse
from pydantic_ai.usage import RequestUsage

BASE_URL = "https://claude-agent-sdk.invalid"
# Thinking signatures are Anthropic's, whichever transport produced them.
PROVIDER = "anthropic"
TOKEN_KEYS = (
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
)
FINISH_REASONS: dict[str, FinishReason] = {
    "end_turn": "stop",
    "stop_sequence": "stop",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "tool_use": "tool_call",
    "refusal": "content_filter",
}


def request_usage(model_name: str, usage: dict[str, Any]) -> RequestUsage:
    details = {
        key: value for key in TOKEN_KEYS if isinstance(value := usage.get(key), int)
    }
    thinking = (usage.get("output_tokens_details") or {}).get("thinking_tokens")
    if thinking:
        details["thinking_tokens"] = thinking
    result = RequestUsage.extract(
        {"model": model_name, "usage": details},
        provider=PROVIDER,
        provider_url=BASE_URL,
        provider_fallback=PROVIDER,
        details=details,
    )
    if thinking:
        result.output_reasoning_tokens = thinking
    return result


@dataclass
class ClaudeCodeStreamedResponse(StreamedResponse):
    """One reply; `first` is the already received `message_start`, `events` the rest."""

    first: dict[str, Any]
    events: AsyncIterator[dict[str, Any]]
    close: Callable[[], Awaitable[None]]
    opened_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    async def _get_event_iterator(self) -> AsyncIterator[ModelResponseStreamEvent]:
        message = self.first["message"]
        self.provider_response_id = message.get("id")
        self._usage = request_usage(self.model_name, message.get("usage") or {})
        async for event in self.events:
            for part_event in self._map_event(event):
                yield part_event

    def _map_event(self, event: dict[str, Any]) -> Iterator[ModelResponseStreamEvent]:
        parts = self._parts_manager
        index = event.get("index")
        match event.get("type"):
            case "content_block_start":
                block = event["content_block"]
                match block.get("type"):
                    case "text" if block.get("text"):
                        yield from parts.handle_text_delta(
                            vendor_part_id=index, content=block["text"]
                        )
                    case "thinking":
                        yield from parts.handle_thinking_delta(
                            vendor_part_id=index,
                            content=block.get("thinking"),
                            signature=block.get("signature"),
                            provider_name=PROVIDER,
                        )
                    case "redacted_thinking":
                        yield from parts.handle_thinking_delta(
                            vendor_part_id=index,
                            id="redacted_thinking",
                            signature=block["data"],
                            provider_name=PROVIDER,
                        )
                    case "tool_use":
                        yield from parts.handle_tool_call_delta_events(
                            vendor_part_id=index,
                            tool_name=block["name"],
                            args=block.get("input") or None,
                            tool_call_id=block["id"],
                        )
            case "content_block_delta":
                delta = event["delta"]
                match delta.get("type"):
                    case "text_delta":
                        yield from parts.handle_text_delta(
                            vendor_part_id=index, content=delta["text"]
                        )
                    case "thinking_delta":
                        yield from parts.handle_thinking_delta(
                            vendor_part_id=index,
                            content=delta["thinking"],
                            provider_name=PROVIDER,
                        )
                    case "signature_delta":
                        yield from parts.handle_thinking_delta(
                            vendor_part_id=index,
                            signature=delta["signature"],
                            provider_name=PROVIDER,
                        )
                    case "input_json_delta":
                        yield from parts.handle_tool_call_delta_events(
                            vendor_part_id=index, args=delta["partial_json"]
                        )
            case "message_delta":
                self._usage = request_usage(self.model_name, event.get("usage") or {})
                if reason := event["delta"].get("stop_reason"):
                    self.provider_details = {
                        **(self.provider_details or {}),
                        "finish_reason": reason,
                    }
                    self.finish_reason = FINISH_REASONS.get(reason)
                    if reason == "pause_turn":
                        self.state = "suspended"
            case "error":
                raise ModelAPIError(self.model_name, str(event), body=event)

    async def close_stream(self) -> None:
        await self.close()

    @property
    def model_name(self) -> str:
        return self.first["message"]["model"]

    @property
    def provider_name(self) -> str:
        return PROVIDER

    @property
    def provider_url(self) -> str:
        return BASE_URL

    @property
    def timestamp(self) -> datetime:
        return self.opened_at
