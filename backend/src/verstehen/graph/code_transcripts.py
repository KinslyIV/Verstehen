import asyncio
import hashlib
import json
import re
import stat
from collections.abc import Iterator, Set
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from verstehen.store.code_sessions import (
    AgentConversation,
    CodeAgentConversationsStore,
)
from verstehen.store.evidence_query import EvidenceStopped, ShouldStop
from verstehen.store.external_conversations import (
    ConversationKey,
    ExternalConversationsStore,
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
STOP_CHECK_LINES = 64
INTERRUPTION_MARKERS = frozenset(
    {"[Request interrupted by user]", "[Request interrupted by user for tool use]"}
)


class TranscriptUnreadable(Exception):
    """A coding agent's transcript file is missing or not in the format the reader knows."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def read_claude_transcript(
    path: Path, should_stop: ShouldStop | None = None
) -> list[TranscriptMessage]:
    """The learner's typed messages and the agent's text blocks, in file order."""
    messages = []
    for number, line in jsonl_objects(path, should_stop):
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


def read_codex_transcript(
    path: Path, conversation_id: str, should_stop: ShouldStop | None = None
) -> list[TranscriptMessage]:
    """The learner's messages and the agent's `commentary` and `final_answer` messages, in file order.
    A message without an id is named after its line, within its conversation.
    """
    messages = []
    for number, line in jsonl_objects(path, should_stop):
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


def read_pi_transcript(
    path: Path, conversation_id: str, should_stop: ShouldStop | None = None
) -> list[TranscriptMessage]:
    """The text of every user and assistant message in file order, abandoned `/tree` branches included.
    Pi's entry ids are short and unique only within one file, so each is prefixed with the conversation.
    """
    messages = []
    header_read = False
    for number, line in jsonl_objects(path, should_stop):
        if not header_read:
            if number == 1 and line.get("type") == "title":  # Oh My Pi's title line
                continue
            if line.get("type") != "session" or line.get("version") != 3:
                raise TranscriptUnreadable("The file is not a version 3 pi session")
            header_read = True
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


def check_stopped(should_stop: ShouldStop | None) -> None:
    if should_stop is not None and should_stop():
        raise EvidenceStopped


def jsonl_objects(
    path: Path, should_stop: ShouldStop | None = None
) -> Iterator[tuple[int, dict[str, Any]]]:
    """Each JSON object line with its number, read as a stream of bytes.
    Only a last line without its newline may be half written, even mid-character.
    """
    check_stopped(should_stop)
    try:
        with path.open("rb") as file:
            for number, raw in enumerate(file, start=1):
                if number % STOP_CHECK_LINES == 0:
                    check_stopped(should_stop)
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
    agent: NativeAgent,
    path: Path,
    conversation_id: str,
    should_stop: ShouldStop | None = None,
) -> list[TranscriptMessage]:
    match agent:
        case "claude":
            return read_claude_transcript(path, should_stop)
        case "codex":
            return read_codex_transcript(path, conversation_id, should_stop)
        case "pi" | "omp":
            return read_pi_transcript(path, conversation_id, should_stop)


@dataclass(frozen=True)
class CodeSessionHistory:
    """A Code session's conversations, their retained prose, and which of them are paused."""

    conversations: list[AgentConversation]
    retained: dict[ConversationKey, list[TranscriptMessage]]
    paused: set[ConversationKey]


async def load_code_session_history(
    session_id: str,
    conversations_store: CodeAgentConversationsStore,
    external_store: ExternalConversationsStore,
    *,
    embedded_fallback: bool = False,
) -> CodeSessionHistory:
    """Read what SQLite holds of the session; `read_history` adds what is only on disk."""
    conversations = await conversations_store.history(session_id)
    external, paused = await external_store.history_with_pauses(
        session_id, embedded_fallback=embedded_fallback
    )
    embedded = await conversations_store.retained_messages(session_id)
    return CodeSessionHistory(conversations, merge_retained(external, embedded), paused)


async def read_code_session_messages(
    session_id: str,
    conversations_store: CodeAgentConversationsStore,
    external_store: ExternalConversationsStore,
) -> list[TranscriptMessage]:
    """All of a Code session's prose: retained, plus unpaused transcript files read off the loop.
    A conversation captured externally for another project's session is included too.
    """
    history = await load_code_session_history(
        session_id, conversations_store, external_store, embedded_fallback=True
    )
    messages, _ = await asyncio.to_thread(
        read_history, history.conversations, history.retained, history.paused
    )
    return messages


async def read_searchable_code_messages(
    session_id: str,
    should_stop: ShouldStop | None = None,
    *,
    conversations_store: CodeAgentConversationsStore,
    external_store: ExternalConversationsStore,
) -> tuple[list[TranscriptMessage | None], int]:
    """`read_code_session_messages` position for position, with paused conversations' prose as None.
    Also counts the conversations whose transcript could not be read.
    """
    history = await load_code_session_history(
        session_id, conversations_store, external_store, embedded_fallback=True
    )
    messages, unreadable = await asyncio.to_thread(
        read_history,
        history.conversations,
        history.retained,
        history.paused,
        should_stop,
        report_missing=True,
    )
    paused, _ = read_history(
        [], {key: history.retained.get(key, []) for key in history.paused}
    )
    hidden = {message.id for message in paused}
    searchable = [None if message.id in hidden else message for message in messages]
    return searchable, len(unreadable)


def merge_retained(
    primary: dict[ConversationKey, list[TranscriptMessage]],
    secondary: dict[ConversationKey, list[TranscriptMessage]],
) -> dict[ConversationKey, list[TranscriptMessage]]:
    """Each conversation's primary messages, then the secondary ones with other ids."""
    merged = {key: list(messages) for key, messages in primary.items()}
    for key, messages in secondary.items():
        target = merged.setdefault(key, [])
        seen = {message.id for message in target}
        target.extend(message for message in messages if message.id not in seen)
    return merged


def read_history(
    history: list[AgentConversation],
    retained: dict[ConversationKey, list[TranscriptMessage]] | None = None,
    paused: Set[ConversationKey] = frozenset(),
    should_stop: ShouldStop | None = None,
    *,
    report_missing: bool = False,
) -> tuple[list[TranscriptMessage], list[str]]:
    """Combine file-backed embedded history with each conversation's retained prose.
    Return errors from unreadable embedded files alongside the messages.
    """
    messages: list[TranscriptMessage] = []
    unreadable: list[str] = []
    remaining = dict(retained or {})
    for conversation in history:
        check_stopped(should_stop)
        key = ConversationKey(
            agent=conversation.agent, conversation_id=conversation.conversation_id
        )
        saved = remaining.pop(key, [])
        messages.extend(saved)
        if key in paused:
            continue
        if conversation.transcript_path is None:
            if report_missing and not saved:
                unreadable.append(
                    f"A {conversation.agent} conversation has no readable transcript."
                )
            continue
        path = Path(conversation.transcript_path)
        if report_missing:
            try:
                mode = path.stat().st_mode
            except FileNotFoundError:
                if not saved:
                    unreadable.append(
                        f"A {conversation.agent} conversation transcript is missing."
                    )
                continue
            except OSError as error:
                unreadable.append(
                    f"A {conversation.agent} conversation could not be read: {error}"
                )
                continue
            if not stat.S_ISREG(mode):
                unreadable.append(
                    f"A {conversation.agent} conversation transcript is not a regular file."
                )
                continue
        elif not path.is_file():
            continue
        try:
            retained_ids = {message.id for message in saved}
            messages.extend(
                message
                for message in read_transcript(
                    conversation.agent,
                    path,
                    conversation.conversation_id,
                    should_stop,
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
