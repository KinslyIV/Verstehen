import asyncio
import json
from typing import Annotated, Any

from fastapi import APIRouter, Depends, WebSocket, WebSocketDisconnect

from verstehen.api.access import deny_websocket, websocket_refusal
from verstehen.api.deps import get_terminal_service
from verstehen.terminal.agents import TerminalRefused
from verstehen.terminal.pty_process import (
    PtyProcess,
    SizedOutput,
    TerminalExit,
    TerminalLagged,
    TerminalOutput,
)
from verstehen.terminal.service import TerminalService

TerminalServiceDependency = Annotated[TerminalService, Depends(get_terminal_service)]

router = APIRouter()

NORMAL_CLOSE_CODE = 1000
LAGGED_CLOSE_CODE = 4001


def _silence_task_exception(task: asyncio.Task[Any]) -> None:
    if not task.cancelled():
        task.exception()


def _resize(terminal: PtyProcess, cols: int, rows: int) -> None:
    try:
        terminal.resize(rows=rows, cols=cols)
    except TerminalRefused:
        pass


def _resize_from_query(terminal: PtyProcess, websocket: WebSocket) -> None:
    try:
        cols = int(websocket.query_params.get("cols", ""))
        rows = int(websocket.query_params.get("rows", ""))
    except ValueError:
        return
    _resize(terminal, cols, rows)


async def _send_sized(
    websocket: WebSocket, outputs: list[SizedOutput], size: tuple[int, int]
) -> tuple[int, int]:
    """Send each output after a `replay-size` frame if its size is new; return the last size."""
    for output in outputs:
        if (output.cols, output.rows) != size:
            size = (output.cols, output.rows)
            await websocket.send_json(
                {"type": "replay-size", "cols": size[0], "rows": size[1]}
            )
        await websocket.send_bytes(output.data)
    return size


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
        _resize(terminal, cols, rows)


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
    _resize_from_query(terminal, websocket)
    try:
        subscription = terminal_service.attach(terminal_id)
    except TerminalRefused:
        try:
            await websocket.close(code=1008)
        except RuntimeError, WebSocketDisconnect:
            pass
        return
    outputs = subscription.sized_scrollback + subscription.sized_undelivered
    size = (
        (outputs[0].cols, outputs[0].rows)
        if outputs
        else (terminal.cols, terminal.rows)
    )
    with subscription:
        try:
            await websocket.send_json(
                {
                    "type": "replay-start",
                    "cols": size[0],
                    "rows": size[1],
                    "undelivered": bool(subscription.undelivered),
                }
            )
            size = await _send_sized(websocket, subscription.sized_scrollback, size)
            await websocket.send_json({"type": "replay-end"})
            if subscription.undelivered:
                await _send_sized(websocket, subscription.sized_undelivered, size)
                subscription.mark_delivered(subscription.undelivered_end)
                await websocket.send_json({"type": "replay-settled"})
        except RuntimeError, WebSocketDisconnect:
            return

        async def sender() -> int:
            while True:
                event = await subscription.receive()
                if isinstance(event, TerminalOutput):
                    if event.data:
                        await websocket.send_bytes(event.data)
                        subscription.mark_delivered(event.end_offset)
                elif isinstance(event, TerminalExit):
                    await websocket.send_json({"type": "exit", "code": event.exit_code})
                    return NORMAL_CLOSE_CODE
                elif isinstance(event, TerminalLagged):
                    return LAGGED_CLOSE_CODE

        async def receiver() -> None:
            try:
                while True:
                    message = await websocket.receive()
                    if message["type"] == "websocket.disconnect":
                        return
                    data = message.get("bytes")
                    if data:
                        terminal.write(data)
                        continue
                    text = message.get("text")
                    if text is not None:
                        _handle_text_frame(terminal, text)
            except WebSocketDisconnect:
                return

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
                await websocket.close(code=send_task.result())
            except RuntimeError, WebSocketDisconnect:
                pass
