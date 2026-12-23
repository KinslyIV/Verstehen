import asyncio
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from pydantic.alias_generators import to_camel

from .network import detect_lan_hosts, pad_url, render_qr_svg
from .server import DrawingPadServer
from .settings import PadSettings, PadSettingsStore
from .storage import PadContentStore


class AckDrawing(BaseModel):
    id: str
    ok: bool
    target: str | None = None
    reason: str | None = None


DataUrl = Annotated[str, Field(pattern=r"^data:image/")]


class PadFigure(BaseModel):
    """What every figure pushed from the desktop to the pad may carry."""

    model_config = ConfigDict(alias_generator=to_camel)

    width: float | None = Field(default=None, gt=0)
    height: float | None = Field(default=None, gt=0)
    label: str | None = None


class PadImage(PadFigure):
    kind: Literal["image"]
    mime_type: str = Field(pattern=r"^image/")
    data_url: DataUrl


class PadMermaid(PadFigure):
    kind: Literal["mermaid"]
    source: str
    svg_data_url: DataUrl


PAD_ITEM: TypeAdapter[PadImage | PadMermaid] = TypeAdapter(
    Annotated[PadImage | PadMermaid, Field(discriminator="kind")]
)


def _error_message(error: ValueError) -> str:
    if isinstance(error, ValidationError):
        return error.errors(include_input=False)[0]["msg"].removeprefix("Value error, ")
    return str(error)


async def activate(ctx: Any) -> Any:
    """Start the local Excalidraw LAN server and expose QR/settings helpers."""
    store = PadSettingsStore(ctx.data_directory / "settings.json")
    content_store = PadContentStore(ctx.data_directory)
    server = DrawingPadServer(ctx.directory / "pad", content_store, ctx.emit)
    port_warning: str | None = None
    try:
        await server.start(store.current.port)
    except OSError as error:
        if store.current.port == 0:
            raise
        await server.start(0)
        port_warning = (
            f"Configured port {store.current.port} is unavailable "
            f"({error.strerror or error}); using port {server.port} instead."
        )

    async def build_status(requested_host: str | None = None) -> dict[str, Any]:
        detected = await asyncio.to_thread(detect_lan_hosts)
        override = store.current.host
        hosts = [override, *[ip for ip in detected if ip != override]] if override else detected
        host = requested_host if requested_host in hosts else hosts[0]
        url = pad_url(host, server.port, server.token)
        return {
            "host": host,
            "hosts": hosts,
            "port": server.port,
            "configuredPort": store.current.port,
            "configuredHost": store.current.host,
            "portWarning": port_warning,
            "url": url,
            "qrSvg": render_qr_svg(url),
            "receivedCount": server.received_count,
            "lastReceivedAt": server.last_received_at,
            "connectedPads": server.client_count,
            "assetsBuilt": (ctx.directory / "pad" / "index.html").is_file(),
        }

    @ctx.expose
    async def status(data: Any = None) -> dict[str, Any]:
        requested = data.get("host") if isinstance(data, dict) else None
        return await build_status(requested if isinstance(requested, str) else None)

    @ctx.expose
    async def rotate_token(data: Any = None) -> dict[str, Any]:
        server.rotate_token()
        requested = data.get("host") if isinstance(data, dict) else None
        return await build_status(requested if isinstance(requested, str) else None)

    @ctx.expose
    async def get_settings() -> dict[str, Any]:
        return {**store.current.model_dump(mode="json"), "portWarning": port_warning}

    @ctx.expose
    async def save_settings(data: Any) -> dict[str, Any]:
        nonlocal port_warning
        try:
            updated = PadSettings.model_validate(data)
        except ValidationError as error:
            return {"error": _error_message(error)}
        previous_port = server.port
        if updated.port != store.current.port or port_warning is not None:
            try:
                await server.restart(updated.port)
                port_warning = None
            except OSError as error:
                await server.start(previous_port if store.current.port else 0)
                return {"error": f"Could not bind port {updated.port}: {error.strerror or error}"}
        store.save(updated)
        return {"settings": updated.model_dump(mode="json"), "status": await build_status()}

    @ctx.expose
    async def list_pending() -> list[dict[str, str]]:
        return server.list_pending()

    @ctx.expose
    async def get_drawing(drawing_id: Any) -> dict[str, Any]:
        if not isinstance(drawing_id, str):
            return {"error": "Invalid drawing ID."}
        item = server.get_drawing(drawing_id)
        if item is None:
            return {"error": "Drawing expired or already handled."}
        return item

    @ctx.expose
    async def ack_drawing(data: Any) -> dict[str, Any]:
        try:
            ack = AckDrawing.model_validate(data)
        except ValidationError as error:
            return {"error": _error_message(error)}
        return {"acknowledged": server.ack_drawing(ack.id, ack.ok, ack.target, ack.reason)}

    @ctx.expose
    async def push_to_pad(data: Any) -> dict[str, Any]:
        try:
            item = PAD_ITEM.validate_python(data)
        except ValidationError as error:
            return {"error": _error_message(error)}
        clients = server.push_item(
            item.model_dump(mode="json", by_alias=True, exclude_none=True)
        )
        return {"ok": True, "clients": clients}

    return server.stop
