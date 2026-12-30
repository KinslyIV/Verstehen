import hashlib
import json
import re
from collections.abc import Iterator, Set
from dataclasses import replace
from pathlib import Path
from typing import Any, Literal

from verstehen.store.code_sessions import AgentConversation
from verstehen.store.external_conversations import (
    ConversationKey,
    NativeAgent,
)
from verstehen.store.external_conversations import (
    TranscriptMessage as TranscriptMessage,
)

CLI_ENVELOPE = re.compile(
    r"\s*(?:<(command-name|command-message|command-args|local-command-stdout"
    r"|local-command-stderr|local-command-caveat|session-start-hook|tick"
    r"|system-reminder|task-notification|bash-input|bash-stdout|bash-stderr)>"
    r".*?</\1>\s*)+",
    re.DOTALL,
)
INTERRUPTION_MARKERS = frozenset(
    {"[Request interrupted by user]", "[Request interrupted by user for tool use]"}
)


class TranscriptUnreadable(Exception):
    """A coding agent's transcript file is missing or not in the format the reader knows."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def read_claude_transcript(path: Path) -> list[TranscriptMessage]:
    """The learner's typed messages and the agent's text blocks, in file order."""
    messages = []
    for number, line in jsonl_objects(path):
        kind = line.get("type")
        if (
            kind not in ("user", "assistant")
            or line.get("isSidechain")
            or line.get("isMeta")
            or line.get("isCompactSummary")
        ):
            continue
        if kind == "user" and "toolUseResult" in line:
            continue
        message = line.get("message")
        if not isinstance(message, dict):
            raise TranscriptUnreadable("A message line has no message object")
        text = claude_text(message.get("content"), number)
        if not text or (kind == "user" and is_cli_record(text)):
            continue
        uuid = line.get("uuid")
        if not isinstance(uuid, str):
            raise TranscriptUnreadable(f"Line {number} is a message without a uuid")
        messages.append(
            TranscriptMessage(uuid, "learner" if kind == "user" else "agent", text)
        )
    return messages


def is_cli_record(text: str) -> bool:
    """Claude Code records slash commands, their output, and interruptions as `user` lines."""
    return text in INTERRUPTION_MARKERS or CLI_ENVELOPE.fullmatch(text) is not None


def claude_text(content: Any, number: int) -> str:
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, list):
        raise TranscriptUnreadable(f"Line {number} is a message without content")
    parts = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "text":
            if not isinstance(block.get("text"), str):
                raise TranscriptUnreadable(
                    f"Line {number} has a text block without text"
                )
            parts.append(block["text"].strip())
    return "\n\n".join(parts).strip()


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
        if not isinstance(payload.get("role"), str) or not isinstance(
            payload.get("content"), list
        ):
            raise TranscriptUnreadable(
                f"Line {number} is a message without a role or content"
            )
        if payload["role"] not in ("user", "assistant"):
            continue
        text = codex_text(payload["content"], number)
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


def read_pi_transcript(path: Path, conversation_id: str) -> list[TranscriptMessage]:
    """The text of every user and assistant message in file order, abandoned `/tree` branches included.
    Pi's entry ids are short and unique only within one file, so each is prefixed with the conversation.
    """
    messages = []
    for number, line in jsonl_objects(path):
        if number == 1:
            if line.get("type") != "session" or line.get("version") != 3:
                raise TranscriptUnreadable("The file is not a version 3 pi session")
            continue
        message = line.get("message")
        if line.get("type") != "message" or not isinstance(message, dict):
            continue
        role = message.get("role")
        if role not in ("user", "assistant"):
            continue
        text = claude_text(message.get("content"), number)
        entry_id = line.get("id")
        if not isinstance(entry_id, str):
            raise TranscriptUnreadable(f"Line {number} is a message without an id")
        if text:
            messages.append(
                TranscriptMessage(
                    f"{conversation_id}:{entry_id}",
                    "learner" if role == "user" else "agent",
                    text,
                )
            )
    return messages


def codex_text(content: list[Any], number: int) -> str:
    parts = []
    for block in content:
        if isinstance(block, dict) and block.get("type") in (
            "input_text",
            "output_text",
        ):
            if not isinstance(block.get("text"), str):
                raise TranscriptUnreadable(
                    f"Line {number} has a text block without text"
                )
            parts.append(block["text"].strip())
    return "\n\n".join(parts).strip()


def is_injected_context(text: str) -> bool:
    """Older rollouts mark nothing; Codex's own context and instructions are recognised by their envelope."""
    return text.startswith(("<environment_context>", "# AGENTS.md instructions")) or (
        text.startswith("<user_instructions>") and text.endswith("</user_instructions>")
    )


def typed_by_learner(payload: dict[str, Any], text: str) -> bool:
    """Codex also saves its own context (environment, instructions) as `user` messages."""
    passthrough = payload.get("internal_chat_message_metadata_passthrough")
    items = (
        passthrough.get("content_item_metadata")
        if isinstance(passthrough, dict)
        else None
    )
    if not isinstance(items, list):
        return not is_injected_context(text)
    return any(
        isinstance(item, dict)
        and isinstance(item.get("provenance"), dict)
        and item["provenance"].get("type") == "user"
        for item in items
    )


def jsonl_objects(path: Path) -> Iterator[tuple[int, dict[str, Any]]]:
    """Each JSON object line with its number, read as a stream of bytes.
    Only a last line without its newline may be half written, even mid-character.
    """
    try:
        with path.open("rb") as file:
            for number, raw in enumerate(file, start=1):
                complete = raw.endswith(b"\n")
                try:
                    line = raw.decode("utf-8")
                    value = json.loads(line) if line.strip() else None
                except (UnicodeDecodeError, json.JSONDecodeError) as error:
                    if not complete:
                        return
                    problem = (
                        "not valid UTF-8"
                        if isinstance(error, UnicodeDecodeError)
                        else "not JSON"
                    )
                    raise TranscriptUnreadable(f"Line {number} is {problem}") from error
                if value is None:
                    continue
                if not isinstance(value, dict):
                    raise TranscriptUnreadable(f"Line {number} is not a JSON object")
                yield number, value
    except OSError as error:
        raise TranscriptUnreadable(f"The transcript cannot be read: {error}") from error


def read_transcript(
    agent: NativeAgent, path: Path, conversation_id: str
) -> list[TranscriptMessage]:
    match agent:
        case "claude":
            return read_claude_transcript(path)
        case "codex":
            return read_codex_transcript(path, conversation_id)
        case "pi" | "omp":
            return read_pi_transcript(path, conversation_id)


def read_history(
    history: list[AgentConversation],
    retained: dict[ConversationKey, list[TranscriptMessage]] | None = None,
    paused: Set[ConversationKey] = frozenset(),
) -> tuple[list[TranscriptMessage], list[str]]:
    """Combine file-backed embedded history with each conversation's retained prose.
    Return errors from unreadable embedded files alongside the messages.
    """
    messages: list[TranscriptMessage] = []
    unreadable: list[str] = []
    remaining = dict(retained or {})
    for conversation in history:
        key = ConversationKey(
            agent=conversation.agent, conversation_id=conversation.conversation_id
        )
        saved = remaining.pop(key, [])
        messages.extend(saved)
        if key in paused or conversation.transcript_path is None:
            continue
        path = Path(conversation.transcript_path)
        if not path.is_file():
            continue
        try:
            retained_ids = {message.id for message in saved}
            messages.extend(
                message
                for message in read_transcript(
                    conversation.agent, path, conversation.conversation_id
                )
                if message.id not in retained_ids
            )
        except TranscriptUnreadable as error:
            unreadable.append(
                f"A {conversation.agent} conversation could not be read: {error.reason}"
            )
    for key, saved in remaining.items():
        if key.agent in ("omp", "generic"):
            messages.extend(
                replace(message, id=external_message_id(key, message.id))
                for message in saved
            )
        else:
            messages.extend(saved)
    return messages, unreadable


def external_message_id(key: ConversationKey, message_id: str) -> str:
    data = json.dumps([key.agent, key.conversation_id, message_id]).encode()
    return f"external:{hashlib.sha256(data).hexdigest()}"
