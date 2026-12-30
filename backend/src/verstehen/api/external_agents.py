"""Activated native sessions and explicitly submitted transcripts share one extraction path."""

import asyncio
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from verstehen.graph.code_transcripts import TranscriptUnreadable
from verstehen.graph.extraction_service import ExtractionService
from verstehen.session.events import Notification, Notifications
from verstehen.session.external_conversations import (
    ConversationKey,
    ExternalConversationService,
    NativeTranscript,
    SubmittedMessage,
    SubmittedTranscript,
)
from verstehen.store.external_conversations import NativeAgent
from verstehen.terminal.transcript_files import find_codex_rollout

router = APIRouter()


class AgentHook(BaseModel):
    agent: NativeAgent
    action: Literal["start", "prompt", "stop", "on", "off", "status"]
    session_id: str = Field(min_length=1, max_length=512)
    cwd: Path | None = None
    transcript_path: Path | None = None

    async def transcript(self) -> NativeTranscript:
        path = self.transcript_path
        if (
            path is None
            and self.agent == "codex"
            and self.session_id.replace("-", "").isalnum()
        ):
            path = await asyncio.to_thread(find_codex_rollout, self.session_id)
        if self.action == "on" and (
            path is None
            or (path.is_absolute() and path.suffix == ".jsonl" and not path.exists())
        ):
            return NativeTranscript(None)
        if (
            path is None
            or not path.is_absolute()
            or path.suffix != ".jsonl"
            or not path.is_file()
        ):
            raise ValueError("Missing transcript")
        return NativeTranscript(path)


class HookResult(BaseModel):
    active: bool
    instructions: str = ""
    notice: str = ""


class ExternalAgents:
    def __init__(
        self,
        conversations: ExternalConversationService,
        instructions: Callable[[], Awaitable[str]],
        notifications: Notifications,
        extraction: ExtractionService,
    ) -> None:
        self.conversations = conversations
        self.instructions = instructions
        self.notifications = notifications
        self.extraction = extraction
        self.last_instructions: dict[ConversationKey, str] = {}

    async def imported(self, session_id: str) -> None:
        self.notifications.publish(
            Notification(type="chats-changed", session_id=session_id)
        )
        await self.extraction.trigger(session_id)

    async def submit(
        self, conversation_id: str, cwd: Path, messages: list[SubmittedMessage]
    ) -> str:
        saved = await self.conversations.activate(
            ConversationKey(agent="generic", conversation_id=conversation_id),
            cwd,
            SubmittedTranscript(messages),
        )
        await self.imported(saved.session_id)
        return saved.session_id

    async def handle(self, hook: AgentHook) -> HookResult:
        key = ConversationKey(agent=hook.agent, conversation_id=hook.session_id)
        if hook.action in {"start", "off", "on"}:
            self.last_instructions.pop(key, None)
        notice = ""
        if hook.action == "on":
            if hook.cwd is None or not hook.cwd.is_absolute():
                raise ValueError("Missing local project directory")
            transcript = await hook.transcript()
            saved = await self.conversations.activate(key, hook.cwd, transcript)
            await self.imported(saved.session_id)
            notice = (
                "Verstehen is on. The entire available conversation was imported."
                if transcript.path is not None
                else "Verstehen is on. The full conversation will be imported when the transcript is available."
            )
        elif hook.action == "off":
            await self.conversations.pause(key)
            return HookResult(
                active=False,
                notice="Verstehen is off. Reactivating imports the entire conversation, including this pause.",
            )
        else:
            saved = await self.conversations.status(key)
            if hook.action == "stop" and saved and saved.active:
                saved = await self.conversations.capture(key, await hook.transcript())
                if saved and saved.active:
                    await self.imported(saved.session_id)
        active = saved is not None and saved.active
        if hook.action == "status":
            notice = "Verstehen is on." if active else "Verstehen is off."
        instructions = ""
        if active and hook.action in {"on", "prompt"}:
            instructions = await self.instructions()
            if hook.agent in {"claude", "codex"}:
                if instructions == self.last_instructions.get(key):
                    instructions = ""
                else:
                    self.last_instructions[key] = instructions
        return HookResult(active=active, instructions=instructions, notice=notice)


@router.post("/api/code/external/hook", include_in_schema=False)
async def agent_hook(request: Request, hook: AgentHook) -> HookResult:
    agents: ExternalAgents = request.app.state.external_agents
    try:
        return await agents.handle(hook)
    except (ValueError, OSError, TranscriptUnreadable) as error:
        raise HTTPException(400, "Could not import the local conversation.") from error
