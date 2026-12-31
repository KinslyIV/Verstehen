import asyncio
from contextlib import suppress

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from verstehen.api.access import deny_websocket, websocket_refusal
from verstehen.providers.codex.adapter import SIGN_IN_REASON, CodexAccountAdapter
from verstehen.providers.codex.errors import CodexError
from verstehen.providers.codex.live import CodexLiveCall
from verstehen.sidechat.service import SideChatService

router = APIRouter()


async def run_call(
    socket: WebSocket, call: CodexLiveCall, sdp: str, context: str
) -> None:
    voice = asyncio.create_task(call.run(sdp, context, socket.send_json))
    hangup = asyncio.create_task(socket.receive())
    try:
        await asyncio.wait((voice, hangup), return_when=asyncio.FIRST_COMPLETED)
        if voice.done():
            await voice
    finally:
        for task in (voice, hangup):
            if not task.done():
                task.cancel()
        await asyncio.gather(voice, hangup, return_exceptions=True)


async def conversation(socket: WebSocket, session_id: str) -> None:
    state = socket.app.state
    adapter: CodexAccountAdapter = state.codex_sign_in_service.adapter
    service: SideChatService = state.side_chat_service
    if state.settings.fake_model_script and not state.settings.codex_command:
        raise ValueError("Live voice requires Codex.")
    if not adapter.signed_in:
        raise ValueError(SIGN_IN_REASON)
    async with asyncio.timeout(15):
        offer = await socket.receive_json()
    if not isinstance(offer, dict) or offer.get("type") != "offer":
        raise ValueError("Expected a voice call offer.")
    sdp = offer.get("sdp")
    if not isinstance(sdp, str) or not 0 < len(sdp) <= 65536:
        raise ValueError("Invalid voice call offer.")
    share = offer.get("shareWithTutor")
    if not isinstance(share, bool):
        raise ValueError("Choose whether to share this side chat with your tutor.")
    lesson = await service.prepare_live(session_id, share_with_tutor=share)
    if offer.get("segmentId") != lesson.anchor.entry_id:
        raise ValueError(
            "The lesson has moved on. Open the current side chat to start Live."
        )
    call = CodexLiveCall(adapter.client)
    try:
        await run_call(socket, call, sdp, lesson.context)
    finally:
        if call.turns:
            await service.save_live(lesson, call.turns, share_with_tutor=share)


@router.websocket("/api/sessions/{session_id}/live")
async def live_voice(websocket: WebSocket, session_id: str) -> None:
    state = websocket.app.state
    refusal = websocket_refusal(websocket, state.settings)
    if refusal:
        await deny_websocket(websocket, *refusal)
        return
    with suppress(WebSocketDisconnect):
        await websocket.accept()
        try:
            if state.live_call_lock.locked():
                raise ValueError("End the current Live call first.")
            async with state.live_call_lock:
                await conversation(websocket, session_id)
        except ValueError as error:
            await websocket.send_json({"type": "error", "message": str(error)})
        except TimeoutError:
            await websocket.send_json({"type": "error", "message": "Live timed out."})
        except CodexError:
            await websocket.send_json(
                {
                    "type": "error",
                    "message": "Codex Live is unavailable. Check your connection, Codex version and voice access.",
                }
            )
        else:
            await websocket.send_json({"type": "closed"})
        await websocket.close()
