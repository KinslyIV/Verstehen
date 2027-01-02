import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from verstehen.graph.code_transcripts import read_transcript
from verstehen.store.code_projects import (
    CodeProject,
    bind_code_project,
    find_project_session,
    project_candidates,
    resolve_code_project,
)
from verstehen.store.code_sessions import CodeSessionsStore
from verstehen.store.database import Database
from verstehen.store.external_conversations import (
    ConversationKey as ConversationKey,
)
from verstehen.store.external_conversations import (
    ExternalConversation,
    ExternalConversationsStore,
    TranscriptMessage,
)
from verstehen.store.sessions import SessionsStore


class SubmittedMessage(BaseModel):
    id: str = Field(min_length=1)
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class NativeTranscript:
    path: Path | None


@dataclass(frozen=True)
class SubmittedTranscript:
    messages: list[SubmittedMessage]


TranscriptSnapshot = NativeTranscript | SubmittedTranscript


@dataclass(frozen=True)
class ConversationState:
    key: ConversationKey
    session_id: str
    active: bool
    source: Literal["native", "submitted"]

    @classmethod
    def from_record(cls, conversation: ExternalConversation) -> "ConversationState":
        return cls(
            conversation.key,
            conversation.session_id,
            conversation.active,
            "submitted" if conversation.key.agent == "generic" else "native",
        )


class ExternalConversationService:
    """Group external conversations by local project and import their prose on demand."""

    def __init__(self, database: Database):
        self.database = database
        self.conversations_store = ExternalConversationsStore(database)
        self.sessions_store = SessionsStore(database)
        self.code_sessions_store = CodeSessionsStore(database)

    async def activate(
        self, key: ConversationKey, cwd: Path, snapshot: TranscriptSnapshot
    ) -> ConversationState:
        """Save the complete snapshot with activation, including any turns since pausing."""
        messages = await asyncio.to_thread(snapshot_messages, key, snapshot)
        project = None
        while True:
            async with self.database.read() as connection:
                before = await self.conversations_store.get(connection, key)
            if project is None and (before is None or key.agent == "generic"):
                project = await asyncio.to_thread(resolve_code_project, cwd)
            candidates = (
                await project_candidates(project, key, self.code_sessions_store)
                if before is None and project is not None
                else None
            )
            async with self.database.transaction() as connection:
                existing = await self.conversations_store.get(connection, key)
                if existing is None:
                    if project is None:
                        continue
                    project_id = await bind_code_project(
                        connection,
                        project,
                        key,
                        candidates,
                        self.sessions_store,
                        self.code_sessions_store,
                    )
                    if project_id is None:
                        continue
                else:
                    if (
                        key.agent == "generic"
                        and project is not None
                        and (project.kind, str(project.path))
                        != (existing.project_kind, existing.project_path)
                    ):
                        raise ValueError(
                            "This submitted conversation ID belongs to another project"
                        )
                    project_id = existing.project_id
                conversation = await self.conversations_store.activate(
                    connection, key, project_id
                )
                await self.conversations_store.save_messages(
                    connection, conversation, messages
                )
            return ConversationState.from_record(conversation)

    async def find_project(self, cwd: Path) -> tuple[CodeProject, str | None]:
        """The project containing `cwd` and the session it has or would join; writes nothing."""
        project = await asyncio.to_thread(resolve_code_project, cwd)
        return project, await find_project_session(project, self.code_sessions_store)

    async def project_session(self, cwd: Path) -> str:
        """The Code session of the project containing `cwd`; the first use of a project creates it."""
        project = await asyncio.to_thread(resolve_code_project, cwd)
        while True:
            async with self.database.read() as connection:
                bound = await self.code_sessions_store.project_session(
                    connection, project.kind, str(project.path)
                )
            if bound is not None:
                return bound
            candidates = await project_candidates(
                project, None, self.code_sessions_store
            )
            async with self.database.transaction() as connection:
                await bind_code_project(
                    connection,
                    project,
                    None,
                    candidates,
                    self.sessions_store,
                    self.code_sessions_store,
                )

    async def capture(
        self, key: ConversationKey, snapshot: TranscriptSnapshot
    ) -> ConversationState | None:
        """Save a fresh snapshot only if the same activation is still active."""
        async with self.database.read() as connection:
            existing = await self.conversations_store.get(connection, key)
        if existing is None or not existing.active:
            return ConversationState.from_record(existing) if existing else None

        messages = await asyncio.to_thread(snapshot_messages, key, snapshot)
        async with self.database.transaction() as connection:
            current = await self.conversations_store.get(connection, key)
            if current == existing:
                await self.conversations_store.save_messages(
                    connection, existing, messages
                )
        return ConversationState.from_record(current) if current else None

    async def pause(self, key: ConversationKey) -> ConversationState | None:
        async with self.database.transaction() as connection:
            conversation = await self.conversations_store.pause(connection, key)
        return ConversationState.from_record(conversation) if conversation else None

    async def status(self, key: ConversationKey) -> ConversationState | None:
        async with self.database.read() as connection:
            conversation = await self.conversations_store.get(connection, key)
        return ConversationState.from_record(conversation) if conversation else None


def snapshot_messages(
    key: ConversationKey, snapshot: TranscriptSnapshot
) -> list[TranscriptMessage]:
    if key.agent == "generic" and isinstance(snapshot, SubmittedTranscript):
        messages = [
            TranscriptMessage(
                message.id,
                "learner" if message.role == "user" else "agent",
                message.text.strip(),
            )
            for message in snapshot.messages
            if message.text.strip()
        ]
        if len({message.id for message in messages}) != len(messages):
            raise ValueError("Submitted messages require unique, stable IDs")
        return messages
    if key.agent != "generic" and isinstance(snapshot, NativeTranscript):
        if snapshot.path is None:
            return []
        return read_transcript(key.agent, snapshot.path, key.conversation_id)
    raise ValueError(
        "Generic conversations require submitted prose; native agents require a transcript"
    )
