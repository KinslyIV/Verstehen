import asyncio
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field, JsonValue, ValidationError, model_validator

from verstehen.api.deps import (
    get_code_sessions_store,
    get_folder_picker,
    get_session_service,
    get_terminal_service,
)
from verstehen.api.sessions import ApiError
from verstehen.session.events import Notification
from verstehen.session.sessions import SessionService
from verstehen.store.code_sessions import CodeSessionsStore
from verstehen.store.graph import SourcePlacement
from verstehen.terminal.agents import PaneKind, TerminalAgent
from verstehen.terminal.folder_picker import FolderPicker
from verstehen.terminal.fonts import (
    FONT_MEDIA_TYPES,
    list_monospace_fonts,
    resolve_font_file,
)
from verstehen.terminal.pty_process import (
    MAX_TERMINAL_DIMENSION,
    MIN_TERMINAL_DIMENSION,
)
from verstehen.terminal.service import PaneTerminal, TerminalService

SessionServiceDependency = Annotated[SessionService, Depends(get_session_service)]
CodeSessionsStoreDependency = Annotated[
    CodeSessionsStore, Depends(get_code_sessions_store)
]
FolderPickerDependency = Annotated[FolderPicker | None, Depends(get_folder_picker)]
TerminalServiceDependency = Annotated[TerminalService, Depends(get_terminal_service)]

router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
    }
)

MAX_LAYOUT_TABS = 16
MAX_LAYOUT_BODY_BYTES = 64 * 1024


def not_local() -> JSONResponse:
    """A synced Code session whose folder and terminals are on another device."""
    return JSONResponse(
        {
            "error": "This Code session's terminals run on another device",
            "code": "code_session_not_local",
        },
        status_code=409,
    )


class NewCodeSessionInput(BaseModel):
    folder: str
    folder_id: str | None = None


class RunningTerminal(BaseModel):
    pane_id: str | None
    terminal_id: str
    exited: bool


class CodeSessionDetail(BaseModel):
    id: str
    title: str
    folder: str
    layout: JsonValue | None = None
    terminals: list[RunningTerminal] = []


class LayoutPane(BaseModel):
    id: str = Field(min_length=1)
    kind: PaneKind


class LayoutTab(BaseModel):
    id: str = Field(min_length=1)
    title: str | None = None
    direction: Literal["right", "down"] | None
    ratio: float = Field(strict=True, allow_inf_nan=False)
    panes: list[LayoutPane] = Field(min_length=1, max_length=2)


class CodeLayout(BaseModel):
    tabs: list[LayoutTab] = Field(max_length=MAX_LAYOUT_TABS)
    activeTabId: str | None

    @model_validator(mode="after")
    def _ids_are_unique_and_the_active_tab_exists(self) -> "CodeLayout":
        tab_ids = [tab.id for tab in self.tabs]
        pane_ids = [pane.id for tab in self.tabs for pane in tab.panes]
        if len(set(tab_ids)) != len(tab_ids) or len(set(pane_ids)) != len(pane_ids):
            raise ValueError("Tab and pane ids must be unique.")
        if self.activeTabId is not None and self.activeTabId not in tab_ids:
            raise ValueError("The active tab does not exist.")
        return self


class ReconcileLayoutInput(BaseModel):
    layout: CodeLayout
    cols: int = Field(
        80, strict=True, ge=MIN_TERMINAL_DIMENSION, le=MAX_TERMINAL_DIMENSION
    )
    rows: int = Field(
        24, strict=True, ge=MIN_TERMINAL_DIMENSION, le=MAX_TERMINAL_DIMENSION
    )


def _inline_definitions(
    node: JsonValue, definitions: dict[str, JsonValue]
) -> JsonValue:
    if isinstance(node, list):
        return [_inline_definitions(item, definitions) for item in node]
    if not isinstance(node, dict):
        return node
    reference = node.get("$ref")
    if isinstance(reference, str):
        return _inline_definitions(
            definitions[reference.removeprefix("#/$defs/")], definitions
        )
    return {key: _inline_definitions(value, definitions) for key, value in node.items()}


def _reconcile_body_schema() -> JsonValue:
    """The request schema with its `$defs` inlined, for the route that reads the body itself."""
    schema: dict[str, JsonValue] = ReconcileLayoutInput.model_json_schema()
    definitions = schema.pop("$defs", {})
    assert isinstance(definitions, dict)
    return _inline_definitions(schema, definitions)


class RestoreInput(BaseModel):
    cols: int = Field(
        80, strict=True, ge=MIN_TERMINAL_DIMENSION, le=MAX_TERMINAL_DIMENSION
    )
    rows: int = Field(
        24, strict=True, ge=MIN_TERMINAL_DIMENSION, le=MAX_TERMINAL_DIMENSION
    )


class PaneTerminalState(BaseModel):
    pane_id: str
    terminal_id: str | None
    exited: bool
    exit_code: int | None = None
    error: str | None
    notice: str | None = None


class ReconciledLayout(BaseModel):
    layout: JsonValue
    panes: list[PaneTerminalState]


class RecentFoldersList(BaseModel):
    folders: list[str]


class PickedFolder(BaseModel):
    folder: str | None


class TerminalAgentsList(BaseModel):
    agents: list[TerminalAgent]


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
    terminal_service: TerminalServiceDependency,
):
    session = await session_service.sessions_store.get(session_id)
    code_session = await code_sessions_store.get(session_id)
    if session is None or session.kind != "code":
        return JSONResponse({"error": "Not found"}, status_code=404)
    if code_session is None:
        return not_local()
    return CodeSessionDetail(
        id=session.id,
        title=session.title,
        folder=code_session.folder,
        layout=code_session.layout,
        terminals=[
            RunningTerminal(
                pane_id=terminal.pane_id,
                terminal_id=terminal.id,
                exited=terminal.exited,
            )
            for terminal in terminal_service.list_session(session_id)
        ],
    )


async def _read_layout_input(request: Request) -> ReconcileLayoutInput | None:
    """Parse the body only if it stays within `MAX_LAYOUT_BODY_BYTES`; None when it is too big or invalid."""
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_LAYOUT_BODY_BYTES:
            return None
    try:
        return ReconcileLayoutInput.model_validate_json(body)
    except ValidationError:
        return None


def _pane_states(results: list[PaneTerminal]) -> list[PaneTerminalState]:
    return [
        PaneTerminalState(
            pane_id=result.pane_id,
            terminal_id=result.terminal.id if result.terminal else None,
            exited=result.terminal.exited if result.terminal else False,
            exit_code=result.terminal.exit_code if result.terminal else None,
            error=result.error,
            notice=result.notice,
        )
        for result in results
    ]


def layout_panes(layout: CodeLayout) -> list[tuple[str, str]]:
    return [(pane.id, pane.kind) for tab in layout.tabs for pane in tab.panes]


@router.put(
    "/api/code/sessions/{session_id}/layout",
    response_model=ReconciledLayout,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": _reconcile_body_schema()}},
        }
    },
)
async def reconcile_code_session(
    session_id: str,
    request: Request,
    session_service: SessionServiceDependency,
    code_sessions_store: CodeSessionsStoreDependency,
    terminal_service: TerminalServiceDependency,
):
    """Save the layout, then close terminals of removed panes and open the missing ones."""
    generation = terminal_service.window_generation
    body = await _read_layout_input(request)
    if body is None:
        return JSONResponse({"error": "Invalid layout"}, status_code=400)
    async with session_service.runtimes.get(session_id).lock:
        session = await session_service.sessions_store.get(session_id)
        code_session = await code_sessions_store.get(session_id)
        if session is None or session.kind != "code":
            return JSONResponse({"error": "Not found"}, status_code=404)
        if code_session is None:
            return not_local()
        layout = body.layout.model_dump(mode="json", exclude_unset=True)
        if not await code_sessions_store.save_layout(session_id, layout):
            return JSONResponse({"error": "Not found"}, status_code=404)
        if generation != terminal_service.window_generation:
            return JSONResponse({"error": "The window closed."}, status_code=409)
        results = await terminal_service.reconcile(
            session_id,
            code_session.folder,
            layout_panes(body.layout),
            cols=body.cols,
            rows=body.rows,
        )
    return ReconciledLayout(layout=layout, panes=_pane_states(results))


@router.post("/api/code/sessions/{session_id}/restore", response_model=ReconciledLayout)
async def restore_code_session(
    session_id: str,
    body: RestoreInput,
    session_service: SessionServiceDependency,
    code_sessions_store: CodeSessionsStoreDependency,
    terminal_service: TerminalServiceDependency,
):
    """Reconcile the saved layout under the session lock, starting fresh terminals for exited panes."""
    generation = terminal_service.window_generation
    async with session_service.runtimes.get(session_id).lock:
        session = await session_service.sessions_store.get(session_id)
        code_session = await code_sessions_store.get(session_id)
        if session is None or session.kind != "code":
            return JSONResponse({"error": "Not found"}, status_code=404)
        if code_session is None:
            return not_local()
        if code_session.layout is None:
            return ReconciledLayout(layout=None, panes=[])
        try:
            layout = CodeLayout.model_validate(code_session.layout)
        except ValidationError:
            return JSONResponse(
                {"error": "The saved layout is invalid."}, status_code=400
            )
        if generation != terminal_service.window_generation:
            return JSONResponse({"error": "The window closed."}, status_code=409)
        results = await terminal_service.reconcile(
            session_id,
            code_session.folder,
            layout_panes(layout),
            cols=body.cols,
            rows=body.rows,
            restart_exited=True,
        )
    return ReconciledLayout(layout=code_session.layout, panes=_pane_states(results))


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


@router.get("/api/terminal/fonts", response_model=TerminalFontsList)
async def get_terminal_fonts() -> TerminalFontsList:
    return TerminalFontsList(families=await asyncio.to_thread(list_monospace_fonts))


@router.get("/api/terminal/font-file", response_class=FileResponse)
async def get_terminal_font_file(family: str, style: str = "regular"):
    lookup = await asyncio.to_thread(resolve_font_file, family, style)
    if lookup is None:
        return JSONResponse({"error": "Font file not found."}, status_code=404)
    if lookup.file is None:
        return Response(status_code=204)
    return FileResponse(
        lookup.file,
        media_type=FONT_MEDIA_TYPES[lookup.file.suffix.lower()],
        headers={"Cache-Control": "public, max-age=86400"},
    )
