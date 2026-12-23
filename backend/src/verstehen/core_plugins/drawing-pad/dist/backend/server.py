import asyncio
import base64
import hmac
import json
import mimetypes
import secrets
import socket
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, get_args

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Route

from .storage import (
    MAX_DRAWING_BYTES,
    MAX_LIBRARY_BYTES,
    MAX_PREFS_BYTES,
    PadContentStore,
)

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_IMAGE_BYTES = 25 * 1024 * 1024
ACK_TIMEOUT_SECONDS = 15.0
UPLOAD_TIMEOUT_SECONDS = 20.0
KEEPALIVE_SECONDS = 15.0

DrawingTarget = Literal["lesson", "side-chat", "notes"]


def _drawing_target(request: Request) -> DrawingTarget:
    supplied = request.headers.get("x-drawing-pad-target")
    return next((name for name in get_args(DrawingTarget) if name == supplied), "lesson")


@dataclass
class PendingDrawing:
    id: str
    filename: str
    data: bytes
    target: DrawingTarget
    future: asyncio.Future[dict[str, Any]]


class DrawingPadServer:
    """In-process LAN HTTP server for the Excalidraw pad.
    It receives the pad's PNG uploads and streams desktop figures to every open pad.
    """

    def __init__(
        self,
        pad_dir: Path,
        content_store: PadContentStore,
        emit: Callable[[str, Any], None],
        bind_host: str = "0.0.0.0",
    ) -> None:
        self.pad_dir = pad_dir
        self.content_store = content_store
        self.emit = emit
        self.bind_host = bind_host
        self.token = self.content_store.get_or_create_token()
        self.port = 0
        self.received_count = 0
        self.last_received_at: str | None = None
        self._socket: socket.socket | None = None
        self._uvicorn: uvicorn.Server | None = None
        self._task: asyncio.Task[None] | None = None
        self._pending: dict[str, PendingDrawing] = {}
        self._subscribers: set[asyncio.Queue[str | None]] = set()
        self._last_item_id = 0

    @property
    def client_count(self) -> int:
        return len(self._subscribers)

    def rotate_token(self) -> str:
        self.token = self.content_store.save_token(secrets.token_urlsafe(24))
        self._close_subscribers(expired=True)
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
                Route("/api/events", self._stream_items, methods=["GET"]),
                Route("/api/send", self._receive_drawing, methods=["POST"]),
                Route("/api/state", self._get_state, methods=["GET"]),
                Route("/api/prefs", self._save_prefs, methods=["PUT"]),
                Route("/api/library", self._save_library, methods=["PUT"]),
                Route("/api/drawings", self._list_drawings, methods=["GET"]),
                Route("/api/drawings", self._create_drawing, methods=["POST"]),
                Route("/api/drawings/{drawing_id}", self._get_saved_drawing, methods=["GET"]),
                Route("/api/drawings/{drawing_id}", self._update_saved_drawing, methods=["PUT"]),
                Route("/api/drawings/{drawing_id}", self._delete_saved_drawing, methods=["DELETE"]),
                Route("/{path:path}", self._serve_asset, methods=["GET"]),
            ]
        )

    async def _serve_index(self, request: Request) -> Response:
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

    async def _read_json_body(
        self, request: Request, max_bytes: int
    ) -> tuple[dict[str, Any] | None, Response | None]:
        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > max_bytes:
                return None, JSONResponse(
                    {"ok": False, "error": "Payload is too large."}, status_code=413
                )
            chunks.append(chunk)
        try:
            parsed = json.loads(b"".join(chunks).decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None, JSONResponse(
                {"ok": False, "error": "Expected a JSON object."}, status_code=400
            )
        if not isinstance(parsed, dict):
            return None, JSONResponse(
                {"ok": False, "error": "Expected a JSON object."}, status_code=400
            )
        return parsed, None

    async def _get_state(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        prefs, library_items, drawings = await asyncio.to_thread(
            lambda: (
                self.content_store.get_prefs(),
                self.content_store.get_library(),
                self.content_store.list_drawings(),
            )
        )
        return JSONResponse(
            {
                "ok": True,
                "prefs": prefs,
                "libraryItems": library_items,
                "drawings": drawings,
            },
            headers={"Cache-Control": "no-store"},
        )

    async def _save_prefs(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        body, error = await self._read_json_body(request, MAX_PREFS_BYTES)
        if error is not None or body is None:
            return error or JSONResponse({"ok": False, "error": "Invalid payload."}, status_code=400)
        saved = await asyncio.to_thread(self.content_store.save_prefs, body)
        return JSONResponse({"ok": True, "prefs": saved})

    async def _save_library(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        body, error = await self._read_json_body(request, MAX_LIBRARY_BYTES)
        if error is not None or body is None:
            return error or JSONResponse({"ok": False, "error": "Invalid payload."}, status_code=400)
        items = body.get("libraryItems")
        if not isinstance(items, list):
            return JSONResponse(
                {"ok": False, "error": "Expected a libraryItems array."}, status_code=400
            )
        await asyncio.to_thread(self.content_store.save_library, items)
        return JSONResponse({"ok": True})

    async def _list_drawings(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        drawings = await asyncio.to_thread(self.content_store.list_drawings)
        return JSONResponse(
            {"ok": True, "drawings": drawings},
            headers={"Cache-Control": "no-store"},
        )

    async def _create_drawing(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        body, error = await self._read_json_body(request, MAX_DRAWING_BYTES)
        if error is not None or body is None:
            return error or JSONResponse({"ok": False, "error": "Invalid payload."}, status_code=400)
        elements = body.get("elements")
        if not isinstance(elements, list):
            return JSONResponse(
                {"ok": False, "error": "Expected an elements array."}, status_code=400
            )
        app_state = body.get("appState")
        files = body.get("files")
        summary = await asyncio.to_thread(
            self.content_store.create_drawing,
            body.get("name"),
            elements,
            app_state if isinstance(app_state, dict) else {},
            files if isinstance(files, dict) else {},
        )
        return JSONResponse({"ok": True, "drawing": summary}, status_code=201)

    async def _get_saved_drawing(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        drawing_id = request.path_params.get("drawing_id", "")
        drawing = await asyncio.to_thread(self.content_store.get_drawing, drawing_id)
        if drawing is None:
            return JSONResponse({"ok": False, "error": "Drawing not found."}, status_code=404)
        return JSONResponse(
            {"ok": True, "drawing": drawing},
            headers={"Cache-Control": "no-store"},
        )

    async def _update_saved_drawing(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        drawing_id = request.path_params.get("drawing_id", "")
        body, error = await self._read_json_body(request, MAX_DRAWING_BYTES)
        if error is not None or body is None:
            return error or JSONResponse({"ok": False, "error": "Invalid payload."}, status_code=400)
        elements = body.get("elements")
        if elements is not None and not isinstance(elements, list):
            return JSONResponse(
                {"ok": False, "error": "Expected an elements array."}, status_code=400
            )
        app_state = body.get("appState")
        files = body.get("files")
        summary = await asyncio.to_thread(
            self.content_store.update_drawing,
            drawing_id,
            name=body.get("name") if "name" in body else None,
            elements=elements,
            app_state=app_state if isinstance(app_state, dict) else None,
            files=files if isinstance(files, dict) else None,
        )
        if summary is None:
            return JSONResponse({"ok": False, "error": "Drawing not found."}, status_code=404)
        return JSONResponse({"ok": True, "drawing": summary})

    async def _delete_saved_drawing(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        drawing_id = request.path_params.get("drawing_id", "")
        deleted = await asyncio.to_thread(self.content_store.delete_drawing, drawing_id)
        if not deleted:
            return JSONResponse({"ok": False, "error": "Drawing not found."}, status_code=404)
        return JSONResponse({"ok": True})

    async def _stream_items(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse({"ok": False, "error": "Invalid token."}, status_code=403)
        return StreamingResponse(
            self._item_frames(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store"},
        )

    async def _item_frames(self) -> AsyncIterator[str]:
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        self._subscribers.add(queue)
        self.emit("pad-clients-changed", {"connectedPads": len(self._subscribers)})
        try:
            yield ": connected\n\n"
            while True:
                try:
                    frame = await asyncio.wait_for(queue.get(), KEEPALIVE_SECONDS)
                except TimeoutError:
                    frame = ": keepalive\n\n"
                if frame is None:
                    return
                yield frame
        finally:
            self._subscribers.discard(queue)
            self.emit("pad-clients-changed", {"connectedPads": len(self._subscribers)})

    def _close_subscribers(self, *, expired: bool = False) -> None:
        for queue in self._subscribers:
            if expired:
                queue.put_nowait("event: expired\ndata: {}\n\n")
            queue.put_nowait(None)

    def push_item(self, item: dict[str, Any]) -> int:
        """Send an item to every open pad and return how many there are."""
        self._last_item_id += 1
        frame = f"data: {json.dumps({**item, 'id': self._last_item_id})}\n\n"
        for queue in self._subscribers:
            queue.put_nowait(frame)
        return len(self._subscribers)

    async def _receive_drawing(self, request: Request) -> Response:
        if not self._valid_token(request):
            return JSONResponse(
                {"ok": False, "error": "Link expired. Scan the QR code in Verstehen again."},
                status_code=403,
            )
        async def read_body() -> bytes | None:
            chunks: list[bytes] = []
            total = 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > MAX_IMAGE_BYTES:
                    return None
                chunks.append(chunk)
            return b"".join(chunks)

        try:
            data = await asyncio.wait_for(read_body(), timeout=UPLOAD_TIMEOUT_SECONDS)
        except TimeoutError:
            return JSONResponse(
                {
                    "ok": False,
                    "error": "Upload timed out. Check your connection and try again.",
                },
                status_code=408,
            )
        if data is None:
            return JSONResponse(
                {"ok": False, "error": "Drawing is larger than 25 MB."}, status_code=413
            )
        if not data.startswith(PNG_MAGIC):
            return JSONResponse(
                {"ok": False, "error": "Expected a PNG image."}, status_code=400
            )
        drawing_id = secrets.token_urlsafe(12)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        filename = f"drawing-{stamp}.png"
        loop = asyncio.get_running_loop()
        future: asyncio.Future[dict[str, Any]] = loop.create_future()
        target = _drawing_target(request)
        self._pending[drawing_id] = PendingDrawing(drawing_id, filename, data, target, future)
        try:
            self.emit(
                "drawing-received",
                {"id": drawing_id, "filename": filename, "target": target},
            )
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

    def list_pending(self) -> list[dict[str, str]]:
        return [
            {"id": item.id, "filename": item.filename, "target": item.target}
            for item in self._pending.values()
            if not item.future.done()
        ]

    def get_drawing(self, drawing_id: str) -> dict[str, str] | None:
        item = self._pending.get(drawing_id)
        if item is None:
            return None
        return {
            "id": item.id,
            "filename": item.filename,
            "target": item.target,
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
        self._close_subscribers()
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
