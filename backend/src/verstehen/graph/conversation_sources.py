from collections import Counter
from collections.abc import Set

from pydantic import BaseModel

from verstehen.graph.code_transcripts import read_history
from verstehen.store.code_sessions import AgentConversation
from verstehen.store.external_conversations import (
    ConversationKey,
    TranscriptMessage,
)


class SourceMessage(BaseModel):
    role: str
    text: str
    matched: bool


class ConversationSource(BaseModel):
    excerpts: list[list[SourceMessage]]
    missing_count: int


def conversation_source(
    message_ids: set[str],
    embedded: list[AgentConversation],
    retained: dict[ConversationKey, list[TranscriptMessage]],
    paused: Set[ConversationKey] = frozenset(),
) -> ConversationSource:
    if not message_ids:
        return ConversationSource(excerpts=[], missing_count=0)

    conversations = []
    remaining = dict(retained)
    for conversation in embedded:
        key = ConversationKey(
            agent=conversation.agent, conversation_id=conversation.conversation_id
        )
        messages, _ = read_history(
            [conversation], {key: remaining.pop(key, [])}, paused
        )
        conversations.append(messages)
    for key, saved in remaining.items():
        messages, _ = read_history([], {key: saved})
        conversations.append(messages)

    counts = Counter(
        message.id
        for messages in conversations
        for message in messages
        if message.id in message_ids
    )
    matched = {id for id, count in counts.items() if count == 1}
    excerpts = [
        excerpt
        for messages in conversations
        for excerpt in source_excerpts(messages, matched)
    ]
    return ConversationSource(
        excerpts=excerpts, missing_count=len(message_ids - matched)
    )


def source_excerpts(
    messages: list[TranscriptMessage], matched: set[str]
) -> list[list[SourceMessage]]:
    excerpts: list[list[SourceMessage]] = []
    included = {
        neighbor
        for index, message in enumerate(messages)
        if message.id in matched
        for neighbor in (index - 1, index, index + 1)
    }
    for index, message in enumerate(messages):
        if index not in included:
            continue
        if index == 0 or index - 1 not in included:
            excerpts.append([])
        excerpts[-1].append(
            SourceMessage(
                role=message.role, text=message.text, matched=message.id in matched
            )
        )
    return excerpts
