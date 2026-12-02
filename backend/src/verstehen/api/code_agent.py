import asyncio
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from starlette.responses import JSONResponse, Response

from verstehen.api.access import extract_bearer_token
from verstehen.api.deps import get_code_agent_conversations_store, get_terminal_service
from verstehen.api.sessions import ApiError
from verstehen.store.code_sessions import AgentConversation, CodeAgentConversationsStore
from verstehen.terminal.code_agent import AGENT_TURN_PATH
from verstehen.terminal.service import TerminalService
from verstehen.terminal.transcript_files import find_codex_rollout

router = APIRouter(responses={400: {"model": ApiError}, 401: {"model": ApiError}})

TerminalServiceDependency = Annotated[TerminalService, Depends(get_terminal_service)]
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


@router.post(AGENT_TURN_PATH, status_code=204, response_class=Response)
async def agent_turn(
    request: Request,
    terminal_service: TerminalServiceDependency,
    conversations_store: ConversationsStoreDependency,
):
    """Record the conversation a Code agent pane just finished a turn of; the token names the pane."""
    token = extract_bearer_token(request)
    terminal = None if token is None else terminal_service.pane_for_token(token)
    if terminal is None or terminal.pane_id is None:
        return JSONResponse(
            {"error": "A running Code agent pane's token is required."},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
        )
    agent = terminal.pane_kind
    if agent == "shell":
        return JSONResponse({"error": "Not an agent pane"}, status_code=400)
    try:
        body = await request.body()
        if agent == "claude":
            hook = ClaudeStopHook.model_validate_json(body)
            conversation_id = hook.session_id
            transcript = hook.transcript_path
            if transcript is not None and not (
                Path(transcript).is_absolute() and transcript.endswith(".jsonl")
            ):
                raise ValueError("transcript_path must be an absolute .jsonl path")
        else:
            conversation_id = CodexNotification.model_validate_json(body).thread_id
            rollout = await asyncio.to_thread(find_codex_rollout, conversation_id)
            transcript = None if rollout is None else str(rollout)
    except ValidationError, ValueError:
        return JSONResponse({"error": "Invalid hook payload"}, status_code=400)
    await conversations_store.record(
        AgentConversation(
            session_id=terminal.session_id,
            pane_id=terminal.pane_id,
            agent=agent,
            conversation_id=conversation_id,
            transcript_path=transcript,
        )
    )
    return Response(status_code=204)
