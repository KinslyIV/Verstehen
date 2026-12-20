from collections.abc import Iterator, Sequence
from dataclasses import replace
from typing import Any

from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelRequestPart,
    ToolReturnPart,
    UserPromptPart,
)

IMAGE_BYTE_BUDGET = 30 * 1024 * 1024
OMITTED_IMAGE_NOTE = "[Image omitted to stay within request size limit.]"


def encoded_size(image: BinaryContent) -> int:
    """The image's size once base64-encoded in a request."""
    return ((len(image.data) + 2) // 3) * 4


def content_blocks(part: ModelRequestPart) -> Sequence[Any]:
    if isinstance(part, UserPromptPart | ToolReturnPart) and isinstance(
        part.content, list | tuple
    ):
        return part.content
    return ()


def inline_images(messages: Sequence[ModelMessage]) -> Iterator[BinaryContent]:
    for message in messages:
        if isinstance(message, ModelRequest):
            for part in message.parts:
                for block in content_blocks(part):
                    if isinstance(block, BinaryContent) and block.is_image:
                        yield block


def image_bytes(messages: Sequence[ModelMessage]) -> int:
    """The encoded size of every inline image in the messages."""
    return sum(encoded_size(image) for image in inline_images(messages))


def trim_images_to_budget(
    messages: list[ModelMessage], max_bytes: int = IMAGE_BYTE_BUDGET
) -> list[ModelMessage]:
    """Keep a newest-first suffix of inline images within `max_bytes` without mutating inputs."""
    used_bytes = 0
    budget_exceeded = False
    any_changed = False
    out = list(messages)
    for i in range(len(messages) - 1, -1, -1):
        message = messages[i]
        if not isinstance(message, ModelRequest):
            continue
        msg_changed = False
        next_parts = list(message.parts)
        for j in range(len(message.parts) - 1, -1, -1):
            part: Any = message.parts[j]
            part_changed = False
            next_content: list[Any] = list(content_blocks(part))
            for k in range(len(next_content) - 1, -1, -1):
                block = next_content[k]
                if not isinstance(block, BinaryContent) or not block.is_image:
                    continue
                size = encoded_size(block)
                if not budget_exceeded and used_bytes + size <= max_bytes:
                    used_bytes += size
                    continue
                budget_exceeded = True
                part_changed = True
                next_content[k] = OMITTED_IMAGE_NOTE
            if part_changed:
                msg_changed = True
                next_parts[j] = replace(part, content=next_content)
        if msg_changed:
            any_changed = True
            out[i] = replace(message, parts=next_parts)
    return out if any_changed else messages
