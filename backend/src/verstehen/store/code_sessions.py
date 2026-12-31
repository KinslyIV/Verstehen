import json
from collections.abc import Collection, Sequence
from datetime import UTC, datetime
from typing import Literal

from aiosqlite import Connection
from pydantic import BaseModel, JsonValue

from verstehen.store.database import Database
from verstehen.store.external_conversations import ConversationKey, TranscriptMessage


class CodeSession(BaseModel):
    session_id: str
    folder: str
    layout: JsonValue | None = None


class CodeSessionsStore:
    """Keep each Code session's project folder and terminal layout. Never synced."""

    def __init__(self, database: Database):
        self.database = database

    async def create(
        self, connection: Connection, session_id: str, folder: str
    ) -> CodeSession:
        """Insert inside the transaction that inserts the session, so neither exists alone."""
        await connection.execute(
            "INSERT INTO code_sessions (session_id, folder) VALUES (?, ?)",
            (session_id, folder),
        )
        return CodeSession(session_id=session_id, folder=folder)

    async def get(self, session_id: str) -> CodeSession | None:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT session_id, folder, layout FROM code_sessions WHERE session_id = ?",
                (session_id,),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        return CodeSession(
            session_id=row[0],
            folder=row[1],
            layout=None if row[2] is None else json.loads(row[2]),
        )

    async def save_layout(self, session_id: str, layout: JsonValue) -> bool:
        async with self.database.transaction() as connection:
            async with connection.execute(
                "UPDATE code_sessions SET layout = ? WHERE session_id = ?",
                (json.dumps(layout), session_id),
            ) as cursor:
                return cursor.rowcount > 0

    async def recent_folders(self, limit: int) -> list[str]:
        """Distinct project folders, the one used by the newest session first."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT c.folder FROM code_sessions c "
                "JOIN sessions s ON s.id = c.session_id "
                "GROUP BY c.folder ORDER BY MAX(s.created_at) DESC, c.folder LIMIT ?",
                (limit,),
            ) as cursor:
                return [row[0] for row in await cursor.fetchall()]

    async def project_id(
        self, connection: Connection, kind: str, path: str
    ) -> int | None:
        async with connection.execute(
            "SELECT id FROM code_projects WHERE kind = ? AND path = ?",
            (kind, path),
        ) as cursor:
            row = await cursor.fetchone()
        return row[0] if row is not None else None

    async def project_session(
        self, connection: Connection, kind: str, path: str
    ) -> str | None:
        async with connection.execute(
            "SELECT session_id FROM code_projects WHERE kind = ? AND path = ?",
            (kind, path),
        ) as cursor:
            row = await cursor.fetchone()
        return row[0] if row is not None else None

    async def local_folders(
        self, connection: Connection, key: ConversationKey | None
    ) -> list[tuple[str, str]]:
        """Local Code sessions and folders, the one that had `key`'s conversation first."""
        async with connection.execute(
            "SELECT c.session_id, c.folder FROM code_sessions c "
            "JOIN sessions s ON s.id = c.session_id WHERE s.kind = 'code' "
            "ORDER BY EXISTS (SELECT 1 FROM code_agent_conversation_history h "
            "WHERE h.session_id = c.session_id AND h.agent = ? AND h.conversation_id = ?) DESC, "
            "s.created_at DESC, s.id",
            (key and key.agent, key and key.conversation_id),
        ) as cursor:
            return [(row[0], row[1]) for row in await cursor.fetchall()]

    async def bind_project(
        self, connection: Connection, kind: str, path: str, session_id: str
    ) -> int:
        async with connection.execute(
            "INSERT INTO code_projects (kind, path, session_id) VALUES (?, ?, ?) RETURNING id",
            (kind, path, session_id),
        ) as cursor:
            row = await cursor.fetchone()
        assert row is not None
        return row[0]


class AgentConversation(BaseModel):
    session_id: str
    pane_id: str
    agent: Literal["claude", "codex", "pi"]
    conversation_id: str
    transcript_path: str | None = None


class CodeAgentConversationsStore:
    """Remember each Code agent pane's conversation (the row a restart resumes), every conversation
    a Code session has had, and the prose retained from them. Never synced.
    """

    def __init__(self, database: Database):
        self.database = database

    async def get(self, session_id: str, pane_id: str) -> AgentConversation | None:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT agent, conversation_id, transcript_path "
                "FROM code_agent_conversations WHERE session_id = ? AND pane_id = ?",
                (session_id, pane_id),
            ) as cursor:
                row = await cursor.fetchone()
        if row is None:
            return None
        return AgentConversation(
            session_id=session_id,
            pane_id=pane_id,
            agent=row[0],
            conversation_id=row[1],
            transcript_path=row[2],
        )

    async def record(self, conversation: AgentConversation) -> None:
        """Save the pane's conversation id, replacing an earlier one; a missing path keeps the old path.
        The conversation is also added to the session's history, which closing a pane never changes.
        """
        now = datetime.now(UTC).isoformat()
        async with self.database.transaction() as connection:
            await connection.execute(
                "INSERT INTO code_agent_conversation_history "
                "(session_id, conversation_id, agent, pane_id, transcript_path, recorded_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (session_id, conversation_id) DO UPDATE SET "
                "agent = excluded.agent, pane_id = excluded.pane_id, "
                "transcript_path = COALESCE(excluded.transcript_path, transcript_path), "
                "updated_at = excluded.updated_at",
                (
                    conversation.session_id,
                    conversation.conversation_id,
                    conversation.agent,
                    conversation.pane_id,
                    conversation.transcript_path,
                    now,
                    now,
                ),
            )
            await connection.execute(
                "INSERT INTO code_agent_conversations "
                "(session_id, pane_id, agent, conversation_id, transcript_path, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (session_id, pane_id) DO UPDATE SET "
                "agent = excluded.agent, "
                "transcript_path = CASE WHEN excluded.conversation_id = conversation_id "
                "THEN COALESCE(excluded.transcript_path, transcript_path) "
                "ELSE excluded.transcript_path END, "
                "conversation_id = excluded.conversation_id, "
                "updated_at = excluded.updated_at",
                (
                    conversation.session_id,
                    conversation.pane_id,
                    conversation.agent,
                    conversation.conversation_id,
                    conversation.transcript_path,
                    now,
                ),
            )

    async def history(self, session_id: str) -> list[AgentConversation]:
        """Every conversation the session has had, the earliest first."""
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT pane_id, agent, conversation_id, transcript_path "
                "FROM code_agent_conversation_history WHERE session_id = ? "
                "ORDER BY recorded_at, conversation_id",
                (session_id,),
            ) as cursor:
                rows = await cursor.fetchall()
        return [
            AgentConversation(
                session_id=session_id,
                pane_id=row[0],
                agent=row[1],
                conversation_id=row[2],
                transcript_path=row[3],
            )
            for row in rows
        ]

    async def save_messages(
        self,
        session_id: str,
        conversation_id: str,
        messages: Sequence[TranscriptMessage],
    ) -> None:
        """Retain new prose of a conversation in the session's history, unless it is paused externally.
        The pause is checked by the insert itself, so one made while the file was read still applies.
        """
        async with self.database.transaction() as connection:
            await connection.executemany(
                "INSERT INTO code_agent_messages "
                "(session_id, conversation_id, message_id, role, text) "
                "SELECT h.session_id, h.conversation_id, ?, ?, ? "
                "FROM code_agent_conversation_history h "
                "WHERE h.session_id = ? AND h.conversation_id = ? AND NOT EXISTS ("
                "SELECT 1 FROM external_code_conversations c WHERE c.agent = h.agent "
                "AND c.conversation_id = h.conversation_id AND c.active = 0) "
                "ON CONFLICT (session_id, conversation_id, message_id) DO NOTHING",
                ((m.id, m.role, m.text, session_id, conversation_id) for m in messages),
            )

    async def retained_messages(
        self, session_id: str
    ) -> dict[ConversationKey, list[TranscriptMessage]]:
        """The prose retained for the session, the earliest conversation first."""
        async with self.database.read() as connection:
            rows = await connection.execute_fetchall(
                "SELECT h.agent, h.conversation_id, m.message_id, m.role, m.text "
                "FROM code_agent_messages m JOIN code_agent_conversation_history h "
                "ON h.session_id = m.session_id AND h.conversation_id = m.conversation_id "
                "WHERE m.session_id = ? "
                "ORDER BY h.recorded_at, h.conversation_id, m.id",
                (session_id,),
            )
        retained: dict[ConversationKey, list[TranscriptMessage]] = {}
        for agent, conversation_id, message_id, role, text in rows:
            key = ConversationKey(agent=agent, conversation_id=conversation_id)
            retained.setdefault(key, []).append(
                TranscriptMessage(message_id, role, text)
            )
        return retained

    async def delete_pane(self, session_id: str, pane_id: str) -> None:
        async with self.database.transaction() as connection:
            await connection.execute(
                "DELETE FROM code_agent_conversations "
                "WHERE session_id = ? AND pane_id = ?",
                (session_id, pane_id),
            )

    async def delete_other_panes(self, session_id: str, keep: Collection[str]) -> None:
        """Delete the session's conversations of every pane not in `keep`."""
        marks = ", ".join("?" for _ in keep)
        async with self.database.transaction() as connection:
            await connection.execute(
                "DELETE FROM code_agent_conversations "
                f"WHERE session_id = ? AND pane_id NOT IN ({marks})",
                (session_id, *keep),
            )
