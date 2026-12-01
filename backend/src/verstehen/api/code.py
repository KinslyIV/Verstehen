import asyncio
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, JsonValue

from verstehen.api.deps import (
    get_code_sessions_store,
    get_folder_picker,
    get_session_service,
    get_terminal_service,
)
from verstehen.api.sessions import ApiError, Ok
from verstehen.session.events import Notification
from verstehen.session.sessions import SessionService
from verstehen.store.code_sessions import CodeSessionsStore
from verstehen.store.graph import SourcePlacement
from verstehen.terminal.agents import PaneKind, TerminalAgent, TerminalRefused
from verstehen.terminal.folder_picker import FolderPicker
from verstehen.terminal.fonts import (
    FONT_MEDIA_TYPES,
    FONT_STYLE_PATTERNS,
    list_monospace_fonts,
    resolve_font_file,
)
from verstehen.terminal.service import TerminalService

SessionServiceDependency = Annotated[SessionService, Depends(get_session_service)]
CodeSessionsStoreDependency = Annotated[
    CodeSessionsStore, Depends(get_code_sessions_store)
]
FolderPickerDependency = Annotated[FolderPicker | None, Depends(get_folder_picker)]
TerminalServiceDependency = Annotated[TerminalService, Depends(get_terminal_service)]

router = APIRouter(responses={400: {"model": ApiError}, 404: {"model": ApiError}})


class NewCodeSessionInput(BaseModel):
    folder: str
    folder_id: str | None = None


class CodeSessionDetail(BaseModel):
    id: str
    title: str
    folder: str
    layout: JsonValue | None = None


class CodeLayoutInput(BaseModel):
    layout: JsonValue


class RecentFoldersList(BaseModel):
    folders: list[str]


class PickedFolder(BaseModel):
    folder: str | None


class TerminalAgentsList(BaseModel):
    agents: list[TerminalAgent]


class OpenTerminalInput(BaseModel):
    kind: PaneKind = "shell"
    cols: int = 80
    rows: int = 24
    pane_id: str | None = None


class OpenedTerminal(BaseModel):
    id: str
    session_id: str
    kind: PaneKind


class RunningTerminal(BaseModel):
    terminal_id: str
    pane_id: str | None
    kind: PaneKind
    exited: bool


class RunningTerminalsList(BaseModel):
    terminals: list[RunningTerminal]


class TerminalFontsList(BaseModel):
    families: list[str]


@router.post("/api/code/sessions", response_model=CodeSessionDetail)
async def create_code_session(
    body: NewCodeSessionInput,
    session_service: SessionServiceDependency,
    code_sessions_store: CodeSessionsStoreDependency,
):
    raw_folder = body.folder.strip()
    if not raw_folder:
        return JSONResponse({"error": "Folder does not exist"}, status_code=400)
    try:
        resolved = Path(raw_folder).expanduser().resolve()
    except OSError, RuntimeError, ValueError:
        return JSONResponse(
            {"error": f"Folder does not exist: {raw_folder}"}, status_code=400
        )
    if not resolved.is_dir():
        return JSONResponse(
            {"error": f"Folder does not exist: {raw_folder}"}, status_code=400
        )
    folder_str = str(resolved)
    title = resolved.name or folder_str
    session = session_service.sessions_store.new_session(title, pick=None, kind="code")
    if body.folder_id is None:
        async with session_service.sessions_store.database.transaction() as connection:
            await session_service.sessions_store.insert(connection, session)
            code_session = await code_sessions_store.create(
                connection, session.id, folder_str
            )
    else:
        async with session_service.graph_store.transaction_with_connection() as (
            connection,
            ledger,
        ):
            if not any(f.id == body.folder_id for f in ledger.organization.folders):
                return JSONResponse(
                    {"error": "Folder no longer exists."}, status_code=400
                )
            ledger.organization.placements[session.id] = SourcePlacement(
                folder_id=body.folder_id
            )
            await session_service.sessions_store.insert(connection, session)
            code_session = await code_sessions_store.create(
                connection, session.id, folder_str
            )
    session_service.notifications.publish(
        Notification(type="chats-changed", session_id=session.id)
    )
    return CodeSessionDetail(
        id=session.id,
        title=session.title,
        folder=code_session.folder,
        layout=code_session.layout,
    )


@router.get("/api/code/sessions/{session_id}", response_model=CodeSessionDetail)
async def get_code_session(
    session_id: str,
    session_service: SessionServiceDependency,
    code_sessions_store: CodeSessionsStoreDependency,
):
    session = await session_service.sessions_store.get(session_id)
    code_session = await code_sessions_store.get(session_id)
    if session is None or session.kind != "code" or code_session is None:
        return JSONResponse({"error": "Not found"}, status_code=404)
    return CodeSessionDetail(
        id=session.id,
        title=session.title,
        folder=code_session.folder,
        layout=code_session.layout,
    )


@router.put("/api/code/sessions/{session_id}/layout", response_model=Ok)
async def put_code_session_layout(
    session_id: str,
    body: CodeLayoutInput,
    session_service: SessionServiceDependency,
    code_sessions_store: CodeSessionsStoreDependency,
):
    session = await session_service.sessions_store.get(session_id)
    if session is None or session.kind != "code":
        return JSONResponse({"error": "Not found"}, status_code=404)
    if not await code_sessions_store.save_layout(session_id, body.layout):
        return JSONResponse({"error": "Not found"}, status_code=404)
    return Ok()


@router.get("/api/code/recent-folders", response_model=RecentFoldersList)
async def get_recent_folders(
    code_sessions_store: CodeSessionsStoreDependency,
) -> RecentFoldersList:
    return RecentFoldersList(folders=await code_sessions_store.recent_folders(10))


@router.post(
    "/api/code/pick-folder",
    response_model=PickedFolder,
    responses={503: {"model": ApiError}},
)
async def pick_code_folder(folder_picker: FolderPickerDependency):
    if folder_picker is None:
        return JSONResponse(
            {"error": "Native folder picker is only available in the desktop app."},
            status_code=503,
        )
    return PickedFolder(folder=await folder_picker())


@router.get("/api/terminal/agents", response_model=TerminalAgentsList)
async def get_terminal_agents(
    terminal_service: TerminalServiceDependency,
) -> TerminalAgentsList:
    return TerminalAgentsList(agents=terminal_service.available_agents())


@router.post("/api/code/sessions/{session_id}/terminals", response_model=OpenedTerminal)
async def open_terminal(
    session_id: str,
    body: OpenTerminalInput,
    session_service: SessionServiceDependency,
    code_sessions_store: CodeSessionsStoreDependency,
    terminal_service: TerminalServiceDependency,
):
    async with session_service.runtimes.get(session_id).lock:
        session = await session_service.sessions_store.get(session_id)
        code_session = await code_sessions_store.get(session_id)
        if session is None or session.kind != "code" or code_session is None:
            return JSONResponse({"error": "Not found"}, status_code=404)
        existing = terminal_service.find_pane(session_id, body.pane_id)
        if existing is not None and not existing.exited:
            return OpenedTerminal(
                id=existing.id,
                session_id=existing.session_id,
                kind=existing.pane_kind,
            )
        if existing is not None:
            await terminal_service.close(existing.id)
        try:
            terminal = terminal_service.open(
                session_id,
                body.kind,
                code_session.folder,
                cols=body.cols,
                rows=body.rows,
                pane_id=body.pane_id,
            )
        except TerminalRefused as error:
            return JSONResponse({"error": error.message}, status_code=error.status_code)
    return OpenedTerminal(
        id=terminal.id, session_id=terminal.session_id, kind=terminal.pane_kind
    )


@router.get(
    "/api/code/sessions/{session_id}/terminals", response_model=RunningTerminalsList
)
async def list_session_terminals(
    session_id: str, terminal_service: TerminalServiceDependency
) -> RunningTerminalsList:
    return RunningTerminalsList(
        terminals=[
            RunningTerminal(
                terminal_id=terminal.id,
                pane_id=terminal.pane_id,
                kind=terminal.pane_kind,
                exited=terminal.exited,
            )
            for terminal in terminal_service.list_session(session_id)
        ]
    )


@router.delete("/api/terminals/{terminal_id}", response_model=Ok)
async def close_terminal(
    terminal_id: str,
    terminal_service: TerminalServiceDependency,
):
    if not await terminal_service.close(terminal_id):
        return JSONResponse({"error": "Not found"}, status_code=404)
    return Ok()


@router.delete(
    "/api/code/sessions/{session_id}/panes/{pane_id}/terminal", response_model=Ok
)
async def close_pane_terminal(
    session_id: str,
    pane_id: str,
    session_service: SessionServiceDependency,
    terminal_service: TerminalServiceDependency,
):
    """Close the pane's terminal; succeeds when none runs, so a retried close is safe."""
    async with session_service.runtimes.get(session_id).lock:
        existing = terminal_service.find_pane(session_id, pane_id)
        if existing is not None:
            await terminal_service.close(existing.id)
    return Ok()


@router.get("/api/terminal/fonts", response_model=TerminalFontsList)
async def get_terminal_fonts() -> TerminalFontsList:
    return TerminalFontsList(families=await asyncio.to_thread(list_monospace_fonts))


@router.get("/api/terminal/font-file", response_class=FileResponse)
async def get_terminal_font_file(family: str, style: str = "regular"):
    path = await asyncio.to_thread(resolve_font_file, family, style)
    if path is None and style in FONT_STYLE_PATTERNS and style != "regular":
        if await asyncio.to_thread(resolve_font_file, family) is not None:
            return Response(status_code=204)
    if path is None:
        return JSONResponse({"error": "Font file not found."}, status_code=404)
    return FileResponse(
        path,
        media_type=FONT_MEDIA_TYPES[path.suffix.lower()],
        headers={"Cache-Control": "public, max-age=86400"},
    )
