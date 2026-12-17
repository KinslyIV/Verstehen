import asyncio
import base64
import hmac
import mimetypes
import secrets
import socket
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_IMAGE_BYTES = 25 * 1024 * 1024
ACK_TIMEOUT_SECONDS = 15.0


@dataclass
class PendingDrawing:
    id: str
    filename: str
    data: bytes
    future: asyncio.Future[dict[str, Any]]


class DrawingPadServer:
    """In-process LAN HTTP server serving the Excalidraw pad and receiving PNG uploads."""

    def __init__(
        self,
        pad_dir: Path,
        emit: Callable[[str, Any], None],
        bind_host: str = "0.0.0.0",
    ) -> None:
        self.pad_dir = pad_dir
        self.emit = emit
        self.bind_host = bind_host
        self.token = secrets.token_urlsafe(24)
        self.port = 0
        self.received_count = 0
        self.last_received_at: str | None = None
        self._socket: socket.socket | None = None
        self._uvicorn: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        self._pending: dict[str, PendingDrawing] = {}

    def rotate_token(self) -> str:
        self.token = secrets.token_urlsafe(24)
        return self.token

    def _valid_token(self, request: Request) -> bool:
        supplied = request.headers.get("x-drawing-pad-token") or request.query_params.get(
            "token", ""
        )
        return bool(supplied) and hmac.compare_digest(supplied, self.token)

    def _build_app(self) -> Starlette:
        return Starlette(
            routes=[
                Route("/", self._serve_index, methods=["GET"]),
                Route("/api/health", self._health, methods=["GET"]),
                Route("/api/send", self._receive_drawing, methods=["POST"]),
                Route("/{path:path}", self._serve_asset, methods=["GET"]),
            ]
        )

    async def _serve_index(self, request: Request) -> Response:
        if not self._valid_token(request):
            return PlainTextResponse(
                "Invalid or expired drawing pad link. Scan the QR code in Verstehen again.",
                status_code=403,
            )
        index = self.pad_dir / "index.html"
        if not index.is_file():
            return PlainTextResponse(
                "Drawing pad web assets are not built yet.", status_code=503
            )
        return FileResponse(index, headers={"Cache-Control": "no-store"})

    async def _serve_asset(self, request: Request) -> Response:
        rel = request.path_params.get("path", "")
        if not rel or rel == "index.html":
            return PlainTextResponse("Not found.", status_code=404)
        root = self.pad_dir.resolve()
        candidate = (root / rel).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            return PlainTextResponse("Not found.", status_code=404)
        media_type, _ = mimetypes.guess_type(candidate.name)
        return FileResponse(candidate, media_type=media_type or "application/octet-stream")

    async def _health(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        return JSONResponse({"ok": True})

    async def _receive_drawing(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse(
                {"ok": False, "error": "Link expired. Scan the QR code in Verstehen again."},
                status_code=403,
            )
        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_IMAGE_BYTES:
                return JSONResponse(
                    {"ok": False, "error": "Drawing is larger than 25 MB."}, status_code=413
                )
            chunks.append(chunk)
        data = b"".join(chunks)
        if not data.startswith(PNG_MAGIC):
            return JSONResponse(
                {"ok": False, "error": "Expected a PNG image."}, status_code=400
            )
        drawing_id = secrets.token_urlsafe(12)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        filename = f"drawing-{stamp}.png"
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        self._pending[drawing_id] = PendingDrawing(drawing_id, filename, data, future)
        try:
            self.emit("drawing-received", {"id": drawing_id, "filename": filename})
            result = await asyncio.wait_for(future, timeout=ACK_TIMEOUT_SECONDS)
        except TimeoutError:
            return JSONResponse(
                {
                    "ok": False,
                    "error": "Verstehen did not respond. Make sure the desktop app is open.",
                },
                status_code=504,
            )
        except asyncio.CancelledError:
            return JSONResponse(
                {"ok": False, "error": "Drawing pad server stopped."}, status_code=503
            )
        finally:
            self._pending.pop(drawing_id, None)

        if result.get("ok"):
            self.received_count += 1
            self.last_received_at = datetime.now(UTC).isoformat()
            return JSONResponse({"ok": True, "target": result.get("target", "composer")})
        return JSONResponse(
            {"ok": False, "error": str(result.get("reason") or "Could not attach drawing.")},
            status_code=409,
        )

    def get_drawing(self, drawing_id: str) -> dict[str, str] | None:
        item = self._pending.get(drawing_id)
        if item is None:
            return None
        return {
            "id": item.id,
            "filename": item.filename,
            "base64": base64.b64encode(item.data).decode("ascii"),
        }

    def ack_drawing(
        self, drawing_id: str, ok: bool, target: str | None = None, reason: str | None = None
    ) -> bool:
        item = self._pending.get(drawing_id)
        if item is None or item.future.done():
            return False
        item.future.set_result({"ok": ok, "target": target, "reason": reason})
        return True

    async def start(self, port: int = 0) -> int:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((self.bind_host, port))
            sock.listen(64)
            sock.setblocking(False)
        except OSError:
            sock.close()
            raise
        actual_port = int(sock.getsockname()[1])
        config = uvicorn.Config(
            self._build_app(),
            host=self.bind_host,
            port=actual_port,
            log_config=None,
        )
        server = uvicorn.Server(config)
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        task = asyncio.create_task(server.serve(sockets=[sock]))
        self._socket = sock
        self._uvicorn = server
        self._task = task
        self.port = actual_port

        deadline = asyncio.get_running_loop().time() + 5.0
        while not server.started:
            if task.done():
                exc = task.exception()
                await self.stop()
                raise RuntimeError(f"Drawing pad server failed to start: {exc}")
            if asyncio.get_running_loop().time() >= deadline:
                await self.stop()
                raise RuntimeError("Drawing pad server timed out starting.")
            await asyncio.sleep(0.01)
        return actual_port

    async def stop(self) -> None:
        for item in list(self._pending.values()):
            if not item.future.done():
                item.future.cancel()
        self._pending.clear()
        if self._uvicorn is not None:
            self._uvicorn.should_exit = True
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=3.0)
            except (TimeoutError, asyncio.CancelledError):
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    pass
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
        self._socket = None
        self._uvicorn = None
        self._task = None
        self.port = 0

    async def restart(self, port: int = 0) -> int:
        await self.stop()
        return await self.start(port)
