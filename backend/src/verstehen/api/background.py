"""Keeping the desktop's backend running: the switch, its tray icon, and quitting."""

from typing import Literal, Protocol

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict

TrayState = Literal["off", "shown", "missing"]
QuitMode = Literal["if-finished", "when-finished", "now"]


class BackgroundStatus(BaseModel):
    """`available` is only true for the shared desktop backend on Linux."""

    available: bool = False
    keep_running: bool = False
    tray: TrayState = "off"
    unfinished: list[str] = []
    quit_pending: bool = False


class BackgroundUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keep_running: bool


class QuitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: QuitMode = "if-finished"


class BackgroundHost(Protocol):
    """The process that can stay without a window; only the desktop's backend has one."""

    def status(self) -> BackgroundStatus: ...
    async def set_keep_running(self, on: bool) -> None: ...
    def start_quit(self, mode: QuitMode) -> object: ...
    def cancel_quit(self) -> None: ...


router = APIRouter()


def current_host(request: Request) -> BackgroundHost:
    host: BackgroundHost | None = request.app.state.background
    if host is None or not host.status().available:
        raise HTTPException(404, "This Verstehen cannot run in the background.")
    return host


@router.get("/api/background")
async def read_background(request: Request) -> BackgroundStatus:
    host: BackgroundHost | None = request.app.state.background
    return host.status() if host else BackgroundStatus()


@router.put("/api/background")
async def write_background(
    body: BackgroundUpdate, request: Request
) -> BackgroundStatus:
    host = current_host(request)
    await host.set_keep_running(body.keep_running)
    return host.status()


@router.post("/api/background/quit")
async def quit_backend(body: QuitRequest, request: Request) -> BackgroundStatus:
    """Start quitting; the answer lists the unfinished work that stops `if-finished`."""
    host = current_host(request)
    if body.mode != "if-finished" or not host.status().unfinished:
        host.start_quit(body.mode)
    return host.status()


@router.delete("/api/background/quit")
async def cancel_quit(request: Request) -> BackgroundStatus:
    host = current_host(request)
    host.cancel_quit()
    return host.status()
