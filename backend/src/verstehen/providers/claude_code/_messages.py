"""Pydantic AI history as the Claude Messages API's `messages`, for histories Verstehen writes."""

from __future__ import annotations

import base64
import hashlib
import re
from typing import Any, assert_never

from pydantic_ai._file_input import registered_media_type
from pydantic_ai._thinking_part import (
    REDACTED_THINKING_PART_IDS,
    render_replayed_thinking,
)
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    ERROR_OUTCOMES,
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    SystemPromptPart,
    TextContent,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import Model

type Block = dict[str, Any]

# What Claude accepts as a tool call id.
_CALL_ID = re.compile(r"[a-zA-Z0-9_-]+")


def _call_id(call_id: str) -> str:
    """An id Claude accepts: its own unchanged, another provider's hashed the same way every time."""
    if _CALL_ID.fullmatch(call_id):
        return call_id
    return "call_" + hashlib.sha256(call_id.encode()).hexdigest()[:32]


def _text(text: str) -> Block:
    return {"type": "text", "text": text}


def _file(item: object) -> Block:
    if isinstance(item, BinaryContent):
        media_type = registered_media_type(item.media_type)
        data = base64.b64encode(item.data).decode()
        source = {"type": "base64", "media_type": media_type, "data": data}
        if item.is_image:
            return {"type": "image", "source": source}
        if media_type == "application/pdf":
            return {"type": "document", "source": source}
        if media_type == "text/plain":
            text = {"type": "text", "media_type": media_type}
            return {"type": "document", "source": {**text, "data": item.data.decode()}}
        raise NotImplementedError(f"Claude Code cannot read {media_type} content.")
    raise NotImplementedError(f"Claude Code cannot read {type(item).__name__} content.")


def _user_blocks(part: UserPromptPart) -> list[Block]:
    items = [part.content] if isinstance(part.content, str) else part.content
    blocks: list[Block] = []
    for item in items:
        if isinstance(item, str | TextContent):
            text = item if isinstance(item, str) else item.content
            if text:
                blocks.append(_text(text))
        else:
            blocks.append(_file(item))
    return blocks


def _tool_result(part: ToolReturnPart) -> Block:
    content = [
        _text(item) if isinstance(item, str) else _file(item)
        for item in part.content_items(mode="str", wrap_if_error=False)
    ]
    return {
        "type": "tool_result",
        "tool_use_id": _call_id(part.tool_call_id),
        "content": content or "",
        "is_error": part.outcome in ERROR_OUTCOMES,
    }


def _assistant_turns(model: Model, response: ModelResponse) -> list[Block]:
    """The reply's turn, preceded by a user turn for reasoning that can't be replayed natively."""
    blocks: list[Block] = []
    carried: list[Block] = []
    for part in response.parts:
        if isinstance(part, TextPart):
            if part.content:
                blocks.append(_text(part.content))
        elif isinstance(part, ToolCallPart):
            blocks.append(
                {
                    "type": "tool_use",
                    "id": _call_id(part.tool_call_id),
                    "name": part.tool_name,
                    "input": part.args_as_dict(),
                }
            )
        elif isinstance(part, ThinkingPart):
            if part.signature and model.accepts_stateless_artifacts(response, part):
                blocks.append(
                    {"type": "redacted_thinking", "data": part.signature}
                    if part.id in REDACTED_THINKING_PART_IDS
                    else {
                        "type": "thinking",
                        "thinking": part.content,
                        "signature": part.signature,
                    }
                )
            elif part.content:
                text, in_user_turn = render_replayed_thinking(
                    part.content, model.profile
                )
                (carried if in_user_turn else blocks).append(_text(text))
    turns: list[Block] = []
    if carried:
        turns.append({"role": "user", "content": carried})
    if blocks:
        turns.append({"role": "assistant", "content": blocks})
    return turns


def wire_messages(
    model: Model, messages: list[ModelMessage]
) -> tuple[list[str], list[Block]]:
    """The system prompts and messages of a history already through `prepare_messages`."""
    system: list[str] = []
    wire: list[Block] = []
    for message in messages:
        if isinstance(message, ModelResponse):
            wire.extend(_assistant_turns(model, message))
        elif isinstance(message, ModelRequest):
            blocks: list[Block] = []
            for part in message.parts:
                if isinstance(part, SystemPromptPart):
                    system.append(part.content)
                elif isinstance(part, UserPromptPart):
                    blocks.extend(_user_blocks(part))
                elif isinstance(part, ToolReturnPart):
                    blocks.append(_tool_result(part))
                else:
                    raise UserError(
                        f"Claude Code cannot send {type(part).__name__}; "
                        "prepare the history with `prepare_messages`."
                    )
            if blocks:
                wire.append({"role": "user", "content": blocks})
        else:
            assert_never(message)
    return system, wire
