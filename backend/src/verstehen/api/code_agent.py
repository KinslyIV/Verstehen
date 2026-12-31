import asyncio
import logging
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.responses import JSONResponse, Response

from verstehen.api.access import extract_bearer_token
from verstehen.api.code import CodeLayout, layout_panes
from verstehen.api.deps import (
    get_code_agent_conversations_store,
    get_code_sessions_store,
    get_extraction_service,
    get_session_service,
    get_terminal_service,
)
from verstehen.api.sessions import ApiError
from verstehen.graph.code_transcripts import TranscriptUnreadable, read_transcript
from verstehen.graph.extraction_service import ExtractionService
from verstehen.session.events import Notification
from verstehen.session.sessions import SessionService
from verstehen.store.code_sessions import (
    AgentConversation,
    CodeAgentConversationsStore,
    CodeSessionsStore,
)
from verstehen.store.external_conversations import NativeAgent
from verstehen.terminal.code_agent import AGENT_TURN_PATH
from verstehen.terminal.service import TerminalService
from verstehen.terminal.transcript_files import find_codex_rollout

logger = logging.getLogger(__name__)
router = APIRouter(responses={400: {"model": ApiError}, 401: {"model": ApiError}})

SessionServiceDependency = Annotated[SessionService, Depends(get_session_service)]
CodeSessionsStoreDependency = Annotated[
    CodeSessionsStore, Depends(get_code_sessions_store)
]
TerminalServiceDependency = Annotated[TerminalService, Depends(get_terminal_service)]
ExtractionServiceDependency = Annotated[
    ExtractionService, Depends(get_extraction_service)
]
ConversationsStoreDependency = Annotated[
    CodeAgentConversationsStore, Depends(get_code_agent_conversations_store)
]


class ClaudeStopHook(BaseModel):
    """The part of Claude Code's `Stop` hook input the app uses."""

    model_config = ConfigDict(extra="ignore")
    session_id: str = Field(min_length=1)
    transcript_path: str | None = None


class CodexNotification(BaseModel):
    """The part of Codex's `notify` argument the app uses; it has no transcript path."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    thread_id: str = Field(min_length=1, alias="thread-id")


class PiTurn(BaseModel):
    """What the generated pi extension posts when pi settles after a turn."""

    session_id: str = Field(min_length=1)
    session_file: str | None = None


@router.post(AGENT_TURN_PATH, status_code=204, response_class=Response)
async def agent_turn(
    request: Request,
    session_service: SessionServiceDependency,
    code_sessions_store: CodeSessionsStoreDependency,
    terminal_service: TerminalServiceDependency,
    conversations_store: ConversationsStoreDependency,
    extraction_service: ExtractionServiceDependency,
):
    """Record the conversation a Code agent pane just finished a turn of, then offer it to extraction.
    The token names the pane.
    """
    token = extract_bearer_token(request)
    terminal = None if token is None else terminal_service.pane_for_token(token)
    if token is None or terminal is None or terminal.pane_id is None:
        return _unauthorized()
    agent = terminal.pane_kind
    if agent == "shell":
        return JSONResponse({"error": "Not an agent pane"}, status_code=400)
    try:
        body = await request.body()
        if agent == "claude":
            hook = ClaudeStopHook.model_validate_json(body)
            conversation_id = hook.session_id
            transcript = checked_transcript_path(hook.transcript_path)
        elif agent == "pi":
            turn = PiTurn.model_validate_json(body)
            conversation_id = turn.session_id
            transcript = checked_transcript_path(turn.session_file)
        else:
            conversation_id = CodexNotification.model_validate_json(body).thread_id
            rollout = await asyncio.to_thread(find_codex_rollout, conversation_id)
            transcript = None if rollout is None else str(rollout)
    except ValidationError, ValueError:
        return JSONResponse({"error": "Invalid hook payload"}, status_code=400)
    async with session_service.runtimes.get(terminal.session_id).lock:
        if terminal_service.pane_for_token(token) is None:
            return _unauthorized()
        code_session = await code_sessions_store.get(terminal.session_id)
        if code_session is None or not _layout_has_pane(
            code_session.layout, terminal.pane_id
        ):
            return Response(status_code=204)
        await conversations_store.record(
            AgentConversation(
                session_id=terminal.session_id,
                pane_id=terminal.pane_id,
                agent=agent,
                conversation_id=conversation_id,
                transcript_path=transcript,
            )
        )
    if transcript is not None:
        await _retain_prose(
            conversations_store,
            terminal.session_id,
            agent,
            conversation_id,
            Path(transcript),
        )
    session_service.notifications.publish(
        Notification(type="chats-changed", session_id=terminal.session_id)
    )
    await extraction_service.trigger(terminal.session_id)
    return Response(status_code=204)


async def _retain_prose(
    conversations_store: CodeAgentConversationsStore,
    session_id: str,
    agent: NativeAgent,
    conversation_id: str,
    transcript: Path,
) -> None:
    """Keep the transcript's prose in case the agent later deletes the file. Holds no lock while
    reading it; an unreadable one is left to coverage to report.
    """
    try:
        messages = await asyncio.to_thread(
            read_transcript, agent, transcript, conversation_id
        )
    except TranscriptUnreadable as error:
        logger.info("No prose was retained for %s: %s", session_id, error.reason)
        return
    await conversations_store.save_messages(session_id, conversation_id, messages)


def checked_transcript_path(path: str | None) -> str | None:
    if path is not None and not (Path(path).is_absolute() and path.endswith(".jsonl")):
        raise ValueError("A transcript path must be an absolute .jsonl path")
    return path


def _unauthorized() -> JSONResponse:
    return JSONResponse(
        {"error": "A running Code agent pane's token is required."},
        status_code=401,
        headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
    )


def _layout_has_pane(layout: object, pane_id: str) -> bool:
    try:
        panes = layout_panes(CodeLayout.model_validate(layout))
    except ValidationError:
        return False
    return any(candidate == pane_id for candidate, _ in panes)
