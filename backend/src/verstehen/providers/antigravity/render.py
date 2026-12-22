import base64
import hashlib
import json
from collections.abc import Sequence
from typing import Any

from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

Block = dict[str, Any]
RESTORED_HEADER = (
    "Earlier in this conversation (restored because your session was reset; "
    "the tool calls below already ran):"
)
NEW_MESSAGE_HEADER = "The new message:"


def add_text(blocks: list[Block], text: str) -> None:
    if not text:
        return
    if blocks and blocks[-1]["type"] == "text":
        blocks[-1]["text"] += text
    else:
        blocks.append({"type": "text", "text": text})


def add_content(blocks: list[Block], content: object) -> None:
    items = [content] if isinstance(content, str) else list(content)  # type: ignore[call-overload]
    saw_text = False
    for item in items:
        if isinstance(item, str):
            if item:
                add_text(blocks, f"\n{item}" if saw_text else item)
                saw_text = True
        elif isinstance(item, BinaryContent) and item.media_type.startswith("image/"):
            saw_text = False
            blocks.append(
                {
                    "type": "image",
                    "mimeType": item.media_type,
                    "data": base64.b64encode(item.data).decode(),
                }
            )


def render_messages(
    messages: Sequence[ModelMessage], *, labelled: bool = True
) -> list[Block]:
    """Messages as ACP content blocks; labelled ones read as a transcript, others as plain input."""
    blocks: list[Block] = []
    for message in messages:
        if isinstance(message, ModelRequest):
            for part in message.parts:
                if isinstance(part, UserPromptPart):
                    add_text(blocks, "User:\n" if labelled else "")
                    add_content(blocks, part.content)
                    add_text(blocks, "\n\n")
                elif isinstance(part, ToolReturnPart):
                    add_text(blocks, f"Result of {part.tool_name} ({part.outcome}):\n")
                    add_content(blocks, part.content)
                    add_text(blocks, "\n\n")
                elif isinstance(part, RetryPromptPart):
                    add_text(blocks, f"{part.model_response()}\n\n")
        elif isinstance(message, ModelResponse):
            for part in message.parts:
                if isinstance(part, TextPart):
                    add_text(blocks, f"Assistant:\n{part.content}\n\n")
                elif isinstance(part, ToolCallPart):
                    arguments = json.dumps(part.args_as_dict(), ensure_ascii=False)
                    add_text(
                        blocks,
                        f"Assistant called {part.tool_name} with {arguments}\n\n",
                    )
    return blocks


def split_tail(
    messages: Sequence[ModelMessage],
) -> tuple[Sequence[ModelMessage], Sequence[ModelMessage]]:
    """Split off the messages after the last response: the new input `agy` hasn't answered."""
    start = next(
        (
            index + 1
            for index in range(len(messages) - 1, -1, -1)
            if isinstance(messages[index], ModelResponse)
        ),
        0,
    )
    return messages[:start], messages[start:]


def render_prompt(
    history: Sequence[ModelMessage], new: Sequence[ModelMessage]
) -> list[Block]:
    """The prompt for a fresh `agy` session: the restored history, then the new message."""
    blocks: list[Block] = []
    if history:
        add_text(blocks, f"{RESTORED_HEADER}\n\n")
        blocks.extend(render_messages(history))
        add_text(blocks, f"{NEW_MESSAGE_HEADER}\n\n")
    blocks.extend(render_messages(new, labelled=False))
    return strip_trailing_newlines(blocks) or [{"type": "text", "text": "Continue."}]


def strip_trailing_newlines(blocks: list[Block]) -> list[Block]:
    if blocks and blocks[-1]["type"] == "text":
        blocks[-1]["text"] = blocks[-1]["text"].rstrip()
        if not blocks[-1]["text"]:
            blocks.pop()
    return blocks


def message_key(message: ModelMessage) -> str:
    """A stable fingerprint of what `agy` is shown for the message, images by hash."""
    blocks = render_messages([message])
    return json.dumps(
        [
            block
            if block["type"] == "text"
            else {**block, "data": hashlib.sha1(block["data"].encode()).hexdigest()}
            for block in blocks
        ]
    )


def seen_messages(messages: Sequence[ModelMessage]) -> list[ModelMessage]:
    """Fingerprint individual returns; unanswered stand-ins have never been shown to `agy`."""
    seen: list[ModelMessage] = []
    for message in messages:
        if isinstance(message, ModelRequest):
            seen.extend(
                ModelRequest(parts=[part])
                for part in message.parts
                if not isinstance(part, ToolReturnPart) or part.outcome != "interrupted"
            )
        else:
            seen.append(message)
    return seen
