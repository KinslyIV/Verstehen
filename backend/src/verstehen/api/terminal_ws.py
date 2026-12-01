import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from verstehen.api.access import deny_websocket, websocket_refusal
from verstehen.api.deps import get_terminal_service
from verstehen.terminal.agents import TerminalRefused
from verstehen.terminal.pty_process import PtyProcess, TerminalExit, TerminalOutput
from verstehen.terminal.service import TerminalService

TerminalServiceDependency = Annotated[TerminalService, Depends(get_terminal_service)]

router = APIRouter()


def _silence_task_exception(task: asyncio.Task[bool]) -> None:
    if not task.cancelled():
        task.exception()


def _handle_text_frame(terminal: PtyProcess, text: str) -> None:
    try:
        payload = json.loads(text)
    except ValueError:
        return
    if not isinstance(payload, dict) or payload.get("type") != "resize":
        return
    cols = payload.get("cols")
    rows = payload.get("rows")
    if (
        isinstance(cols, int)
        and not isinstance(cols, bool)
        and isinstance(rows, int)
        and not isinstance(rows, bool)
    ):
        try:
            terminal.resize(rows=rows, cols=cols)
        except TerminalRefused:
            pass


@router.websocket("/api/terminals/{terminal_id}/ws")
async def terminal_websocket(
    websocket: WebSocket,
    terminal_id: str,
    terminal_service: TerminalServiceDependency,
) -> None:
    """Stream PTY output and accept input/resize frames after verifying WebSocket access."""
    refusal = websocket_refusal(websocket, websocket.app.state.settings)
    if refusal is not None:
        await deny_websocket(websocket, refusal[0], refusal[1])
        return
    terminal = terminal_service.get(terminal_id)
    if terminal is None:
        await deny_websocket(websocket, 404, "Not found")
        return
    try:
        await websocket.accept()
    except WebSocketDisconnect:
        return
    try:
        subscription = terminal_service.attach(terminal_id)
    except TerminalRefused:
        try:
            await websocket.close(code=1008)
        except RuntimeError, WebSocketDisconnect:
            pass
        return
    with subscription:
        try:
            if subscription.scrollback:
                await websocket.send_bytes(subscription.scrollback)
        except RuntimeError, WebSocketDisconnect:
            return

        async def sender() -> bool:
            while True:
                event = await subscription.receive()
                if isinstance(event, TerminalOutput):
                    if event.data:
                        await websocket.send_bytes(event.data)
                elif isinstance(event, TerminalExit):
                    await websocket.send_json({"type": "exit", "code": event.exit_code})
                    return True

        async def receiver() -> bool:
            try:
                while True:
                    message = await websocket.receive()
                    if message["type"] == "websocket.disconnect":
                        return False
                    data = message.get("bytes")
                    if data:
                        terminal.write(data)
                        continue
                    text = message.get("text")
                    if text is not None:
                        _handle_text_frame(terminal, text)
            except WebSocketDisconnect:
                return False

        send_task = asyncio.create_task(sender())
        recv_task = asyncio.create_task(receiver())
        send_task.add_done_callback(_silence_task_exception)
        recv_task.add_done_callback(_silence_task_exception)
        try:
            done, _ = await asyncio.wait(
                {send_task, recv_task}, return_when=asyncio.FIRST_COMPLETED
            )
        finally:
            for task in (send_task, recv_task):
                if not task.done():
                    task.cancel()
        if (
            send_task in done
            and not send_task.cancelled()
            and send_task.exception() is None
        ):
            try:
                await websocket.close()
            except RuntimeError, WebSocketDisconnect:
                pass
