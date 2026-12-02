import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from verstehen.store.code_sessions import AgentConversation


class TranscriptUnreadable(Exception):
    """A coding agent's transcript file is missing or not in the format the reader knows."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class TranscriptMessage:
    """One prose message of a coding conversation; `id` is the transcript's own message id."""

    id: str
    role: Literal["learner", "agent"]
    text: str


def read_claude_transcript(path: Path) -> list[TranscriptMessage]:
    """The learner's typed messages and the agent's text blocks, in file order."""
    messages = []
    for _, line in jsonl_objects(path):
        kind = line.get("type")
        if (
            kind not in ("user", "assistant")
            or line.get("isSidechain")
            or line.get("isMeta")
        ):
            continue
        if kind == "user" and "toolUseResult" in line:
            continue
        message = line.get("message")
        if not isinstance(message, dict):
            raise TranscriptUnreadable("A message line has no message object")
        text = claude_text(message.get("content"))
        if text and isinstance(line.get("uuid"), str):
            messages.append(
                TranscriptMessage(
                    line["uuid"], "learner" if kind == "user" else "agent", text
                )
            )
    return messages


def claude_text(content: Any) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        return ""
    blocks = (block for block in content if isinstance(block, dict))
    return "\n\n".join(
        block["text"].strip()
        for block in blocks
        if block.get("type") == "text" and isinstance(block.get("text"), str)
    ).strip()


def read_codex_transcript(path: Path, conversation_id: str) -> list[TranscriptMessage]:
    """The learner's messages and the agent's `commentary` and `final_answer` messages, in file order.
    A message without an id is named after its line, within its conversation.
    """
    messages = []
    for number, line in jsonl_objects(path):
        payload = line.get("payload")
        if line.get("type") != "response_item" or not isinstance(payload, dict):
            continue
        if payload.get("type") != "message":
            continue
        text = codex_text(payload.get("content"))
        role: Literal["learner", "agent"]
        match payload.get("role"):
            case "user" if text and typed_by_learner(payload, text):
                role = "learner"
            case "assistant" if text:
                role = "agent"
            case _:
                continue
        messages.append(
            TranscriptMessage(
                str(payload.get("id") or f"{conversation_id}:line-{number}"),
                role,
                text,
            )
        )
    return messages


def codex_text(content: Any) -> str:
    if not isinstance(content, list):
        return ""
    blocks = (block for block in content if isinstance(block, dict))
    return "\n\n".join(
        block["text"].strip()
        for block in blocks
        if block.get("type") in ("input_text", "output_text")
        and isinstance(block.get("text"), str)
    ).strip()


def typed_by_learner(payload: dict[str, Any], text: str) -> bool:
    """Codex also saves its own context (environment, instructions) as `user` messages."""
    passthrough = payload.get("internal_chat_message_metadata_passthrough")
    items = (
        passthrough.get("content_item_metadata")
        if isinstance(passthrough, dict)
        else None
    )
    if not isinstance(items, list):
        return not text.startswith("<environment_context>")
    return any(
        isinstance(item, dict)
        and isinstance(item.get("provenance"), dict)
        and item["provenance"].get("type") == "user"
        for item in items
    )


def jsonl_objects(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Each JSON object line with its number, read as a stream. Only a last line without its newline may be half written."""
    try:
        with path.open(encoding="utf-8", newline="\n") as file:
            for number, line in enumerate(file, start=1):
                if not line.strip():
                    continue
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as error:
                    if not line.endswith("\n"):
                        return
                    raise TranscriptUnreadable(f"Line {number} is not JSON") from error
                if not isinstance(value, dict):
                    raise TranscriptUnreadable(f"Line {number} is not a JSON object")
                yield number, value
    except (OSError, UnicodeDecodeError) as error:
        raise TranscriptUnreadable(f"The transcript cannot be read: {error}") from error


def read_history(
    history: list[AgentConversation],
) -> tuple[list[TranscriptMessage], list[str]]:
    """The prose of each conversation whose transcript file exists, in history order.
    A missing file is skipped silently; an unreadable one is skipped and its reason returned.
    """
    messages: list[TranscriptMessage] = []
    unreadable: list[str] = []
    for conversation in history:
        if conversation.transcript_path is None:
            continue
        path = Path(conversation.transcript_path)
        if not path.is_file():
            continue
        try:
            messages.extend(
                read_claude_transcript(path)
                if conversation.agent == "claude"
                else read_codex_transcript(path, conversation.conversation_id)
            )
        except TranscriptUnreadable as error:
            unreadable.append(
                f"A {conversation.agent} conversation could not be read: {error.reason}"
            )
    return messages, unreadable
