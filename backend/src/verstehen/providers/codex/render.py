import base64
import hashlib
import json
from collections.abc import Sequence
from typing import Any

from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    BinaryContent,
    InstructionPart,
    ModelMessage,
    ModelRequest,
    ModelRequestPart,
    ModelResponse,
    SystemPromptPart,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.tools import ToolDefinition

from verstehen.store.model_identity import CODEX_PROVIDER

FAILED_OUTCOMES = ("failed", "retried")
Item = dict[str, Any]
HistoryKey = tuple[object, ...]
Content = str | BinaryContent


def data_url(image: BinaryContent) -> str:
    return f"data:{image.media_type};base64,{base64.b64encode(image.data).decode()}"


def checked_content(content: Sequence[object]) -> list[Content]:
    for item in content:
        if not isinstance(item, str) and not (
            isinstance(item, BinaryContent) and item.is_image
        ):
            raise UserError("Codex accepts only text and inline images here.")
    return [item for item in content if isinstance(item, str | BinaryContent)]


def standing_prompts(messages: Sequence[ModelMessage]) -> list[SystemPromptPart]:
    """The system prompts before any other input, which Codex takes as its base instructions."""
    prompts: list[SystemPromptPart] = []
    for message in messages:
        for part in message.parts:
            if not isinstance(part, SystemPromptPart):
                return prompts
            prompts.append(part)
    return prompts


def base_instructions(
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


def dynamic_tool(tool: ToolDefinition) -> Item:
    return {
        "type": "function",
        "name": tool.name,
        "description": tool.description or "",
        "inputSchema": tool.parameters_json_schema,
    }


def user_content(part: ModelRequestPart) -> list[Content]:
    """What a part that answers no tool call says, as text and images."""
    if isinstance(part, UserPromptPart):
        whole = isinstance(part.content, str)
        return checked_content([part.content] if whole else part.content)
    if isinstance(part, SystemPromptPart):
        return [part.content]
    raise UserError(f"Codex can't be sent a {part.part_kind} part.")


def user_input(parts: Sequence[ModelRequestPart]) -> list[Item]:
    """New input for `turn/start` and `turn/steer`."""
    return [
        {"type": "text", "text": item}
        if isinstance(item, str)
        else {"type": "image", "url": data_url(item)}
        for part in parts
        for item in user_content(part)
    ]


def result_content(part: ToolReturnPart) -> list[Content]:
    if part.files:
        return checked_content(part.content_items(mode="str", wrap_if_error=False))
    return [part.model_response_str(wrap_if_error=False)]


def is_success(part: ToolReturnPart) -> bool:
    return part.outcome not in FAILED_OUTCOMES


def tool_result(part: ToolReturnPart) -> Item:
    """The answer to an `item/tool/call` that Codex is waiting on."""
    return {
        "success": is_success(part),
        "contentItems": [
            {"type": "inputText", "text": item}
            if isinstance(item, str)
            else {"type": "inputImage", "imageUrl": data_url(item)}
            for item in result_content(part)
        ],
    }


def injected_content(content: Sequence[Content]) -> list[Item]:
    return [
        {"type": "input_text", "text": item}
        if isinstance(item, str)
        else {"type": "input_image", "image_url": data_url(item)}
        for item in content
    ]


def request_item(part: ModelRequestPart) -> Item:
    if isinstance(part, ToolReturnPart):
        return {
            "type": "function_call_output",
            "call_id": part.tool_call_id,
            "output": injected_content(result_content(part)),
        }
    return {
        "type": "message",
        "role": "user",
        "content": injected_content(user_content(part)),
    }


def response_items(response: ModelResponse, *, reasoning: bool) -> list[Item]:
    items: list[Item] = []
    for part in response.parts:
        if isinstance(part, TextPart) and part.content:
            content = [{"type": "output_text", "text": part.content}]
            items.append({"type": "message", "role": "assistant", "content": content})
        elif isinstance(part, ToolCallPart):
            items.append(
                {
                    "type": "function_call",
                    "name": part.tool_name,
                    "arguments": part.args_as_json_str(),
                    "call_id": part.tool_call_id,
                }
            )
        elif (
            reasoning
            and isinstance(part, ThinkingPart)
            and part.provider_name == CODEX_PROVIDER
            and part.signature
        ):
            summary = [{"type": "summary_text", "text": part.content}]
            items.append(
                {
                    "type": "reasoning",
                    "id": part.id,
                    "summary": summary if part.content else [],
                    "encrypted_content": part.signature,
                }
            )
    return items


def history_items(
    messages: Sequence[ModelMessage], *, reasoning: bool = True
) -> list[Item]:
    """Saved history as the model items `thread/inject_items` takes, after the standing prompts."""
    standing = len(standing_prompts(messages))
    items: list[Item] = []
    for message in messages:
        if isinstance(message, ModelResponse):
            items.extend(response_items(message, reasoning=reasoning))
            continue
        for part in message.parts:
            if standing:
                standing -= 1
            else:
                items.append(request_item(part))
    return items


def split_history(
    messages: Sequence[ModelMessage],
) -> tuple[list[ModelMessage], list[ModelRequestPart]]:
    """What already happened, with the last reply's results, and the new input to start a turn with."""
    replies = [
        index
        for index, message in enumerate(messages)
        if isinstance(message, ModelResponse)
    ]
    start = replies[-1] + 1 if replies else 0
    tail: list[ModelRequestPart] = [
        part
        for message in messages[start:]
        if isinstance(message, ModelRequest)
        for part in message.parts
    ]
    if not replies:
        tail = tail[len(standing_prompts(messages)) :]
    results = [part for part in tail if isinstance(part, ToolReturnPart)]
    history = list(messages[:start])
    if results:
        history.append(ModelRequest(parts=results))
    return history, [part for part in tail if not isinstance(part, ToolReturnPart)]


def digest(content: Sequence[Content]) -> str:
    sums = [
        item
        if isinstance(item, str)
        else [item.media_type, hashlib.sha256(item.data).hexdigest()]
        for item in content
    ]
    return hashlib.sha256(json.dumps(sums).encode()).hexdigest()


def response_key(response: ModelResponse) -> HistoryKey:
    """A reply's text and call ids; call arguments are left out because saving normalizes them."""
    text = "".join(
        part.content for part in response.parts if isinstance(part, TextPart)
    )
    calls = [
        part.tool_call_id for part in response.parts if isinstance(part, ToolCallPart)
    ]
    return ("response", text, *calls)


def request_key(part: ModelRequestPart) -> HistoryKey:
    """What Codex was shown for one request part; a result's text tells a placeholder from its answer."""
    if isinstance(part, ToolReturnPart):
        text = [item for item in result_content(part) if isinstance(item, str)]
        return ("return", part.tool_call_id, is_success(part), digest(text))
    return ("user", digest(user_content(part)))


def history_keys(messages: Sequence[ModelMessage]) -> list[HistoryKey]:
    keys: list[HistoryKey] = []
    for message in messages:
        if isinstance(message, ModelResponse):
            keys.append(response_key(message))
        else:
            keys.extend(request_key(part) for part in message.parts)
    return keys


def unseen_parts(
    messages: Sequence[ModelMessage], seen: int
) -> list[ModelRequestPart] | None:
    """The request parts after the first `seen` keys; None if they include a reply Codex never saw."""
    unseen: list[ModelRequestPart] = []
    for message in messages:
        if isinstance(message, ModelResponse):
            if seen <= 0:
                return None
            seen -= 1
            continue
        for part in message.parts:
            if seen <= 0:
                unseen.append(part)
            seen -= 1
    return unseen
