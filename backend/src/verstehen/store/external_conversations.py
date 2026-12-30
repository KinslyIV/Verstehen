from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from aiosqlite import Connection
from pydantic import BaseModel, Field

from verstehen.store.database import Database

NativeAgent = Literal["claude", "codex", "pi", "omp"]
ExternalAgent = Literal["claude", "codex", "pi", "omp", "generic"]


class ConversationKey(BaseModel, frozen=True):
    agent: ExternalAgent
    conversation_id: str = Field(min_length=1)


@dataclass(frozen=True)
class TranscriptMessage:
    """One prose message with the transcript's own stable message id."""

    id: str
    role: Literal["learner", "agent"]
    text: str


@dataclass(frozen=True)
class ExternalConversation:
    id: int
    key: ConversationKey
    project_id: int
    project_kind: str
    project_path: str
    session_id: str
    active: bool
    generation: int


class ExternalConversationsStore:
    """Store external activation state and retained prose locally in SQLite."""

    def __init__(self, database: Database):
        self.database = database

    async def get(
        self, connection: Connection, key: ConversationKey
    ) -> ExternalConversation | None:
        async with connection.execute(
            "SELECT c.id, p.id, p.kind, p.path, p.session_id, c.active, c.generation "
            "FROM external_code_conversations c JOIN code_projects p ON p.id = c.project_id "
            "WHERE c.agent = ? AND c.conversation_id = ?",
            (key.agent, key.conversation_id),
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        return ExternalConversation(
            row[0], key, row[1], row[2], row[3], row[4], bool(row[5]), row[6]
        )

    async def activate(
        self, connection: Connection, key: ConversationKey, project_id: int
    ) -> ExternalConversation:
        await connection.execute(
            "INSERT INTO external_code_conversations (agent, conversation_id, project_id) "
            "VALUES (?, ?, ?) ON CONFLICT (agent, conversation_id) DO UPDATE SET "
            "active = 1, generation = generation + (1 - active)",
            (key.agent, key.conversation_id, project_id),
        )
        conversation = await self.get(connection, key)
        assert conversation is not None
        return conversation

    async def pause(
        self, connection: Connection, key: ConversationKey
    ) -> ExternalConversation | None:
        await connection.execute(
            "UPDATE external_code_conversations SET active = 0 "
            "WHERE agent = ? AND conversation_id = ?",
            (key.agent, key.conversation_id),
        )
        return await self.get(connection, key)

    async def save_messages(
        self,
        connection: Connection,
        conversation: ExternalConversation,
        messages: Sequence[TranscriptMessage],
    ) -> None:
        if conversation.key.agent == "generic":
            rows = await connection.execute_fetchall(
                "SELECT message_id, role, text FROM external_code_messages "
                "WHERE conversation = ?",
                (conversation.id,),
            )
            stored = {message_id: (role, text) for message_id, role, text in rows}
            new_messages = []
            for message in messages:
                previous = stored.get(message.id)
                if previous is None:
                    new_messages.append(message)
                elif previous != (message.role, message.text):
                    raise ValueError(
                        "Submitted message IDs must keep their original role and text"
                    )
            messages = new_messages
        await connection.executemany(
            "INSERT INTO external_code_messages (conversation, message_id, role, text) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (conversation, message_id) DO NOTHING",
            ((conversation.id, m.id, m.role, m.text) for m in messages),
        )

    async def history(
        self, session_id: str, *, embedded_fallback: bool = False
    ) -> dict[ConversationKey, list[TranscriptMessage]]:
        history, _ = await self.history_with_pauses(
            session_id, embedded_fallback=embedded_fallback
        )
        return history

    async def history_with_pauses(
        self, session_id: str, *, embedded_fallback: bool = False
    ) -> tuple[dict[ConversationKey, list[TranscriptMessage]], set[ConversationKey]]:
        """Read retained prose and pause state, including any paused embedded matches."""
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall(
                "WITH included(conversation) AS (SELECT c.id "
                "FROM code_projects p JOIN external_code_conversations c ON c.project_id = p.id "
                "WHERE p.session_id = ? UNION "
                "SELECT c.id FROM code_agent_conversation_history h "
                "JOIN external_code_conversations c "
                "ON c.agent = h.agent AND c.conversation_id = h.conversation_id "
                "WHERE h.session_id = ? AND (c.active = 0 OR ?)) "
                "SELECT c.agent, c.conversation_id, c.active, m.message_id, m.role, m.text "
                "FROM included i JOIN external_code_conversations c ON c.id = i.conversation "
                "LEFT JOIN external_code_messages m ON m.conversation = c.id "
                "ORDER BY c.id, m.id",
                (session_id, session_id, embedded_fallback),
            )
        history: dict[ConversationKey, list[TranscriptMessage]] = {}
        paused: set[ConversationKey] = set()
        for agent, conversation_id, active, message_id, role, text in rows:
            key = ConversationKey(agent=agent, conversation_id=conversation_id)
            if not active:
                paused.add(key)
            if message_id is not None:
                history.setdefault(key, []).append(
                    TranscriptMessage(message_id, role, text)
                )
        return history, paused

    async def shared_messages_by_other_source(
        self, session_id: str
    ) -> dict[str, list[TranscriptMessage]]:
        """Retained messages shared by this session and another session's copy of the conversation."""
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall(
                "WITH shared(owner, conversation) AS ("
                "SELECT h.session_id, c.id FROM code_projects p "
                "JOIN external_code_conversations c ON c.project_id = p.id "
                "JOIN code_agent_conversation_history h "
                "ON h.agent = c.agent AND h.conversation_id = c.conversation_id "
                "WHERE p.session_id = ? AND h.session_id != p.session_id "
                "UNION "
                "SELECT p.session_id, c.id FROM code_agent_conversation_history h "
                "JOIN external_code_conversations c "
                "ON c.agent = h.agent AND c.conversation_id = h.conversation_id "
                "JOIN code_projects p ON p.id = c.project_id "
                "WHERE h.session_id = ? AND p.session_id != h.session_id"
                ") SELECT s.owner, m.message_id, m.role, m.text FROM shared s "
                "JOIN external_code_messages m ON m.conversation = s.conversation",
                (session_id, session_id),
            )
        sources: dict[str, list[TranscriptMessage]] = {}
        for owner, message_id, role, text in rows:
            sources.setdefault(owner, []).append(
                TranscriptMessage(message_id, role, text)
            )
        return sources
