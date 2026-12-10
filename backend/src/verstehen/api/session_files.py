from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ValidationError
from starlette.background import BackgroundTask

from verstehen.api.deps import (
    get_file_picker,
    get_folder_files_service,
    get_folder_picker,
    get_session_files_service,
)
from verstehen.api.sessions import ApiError
from verstehen.session.files import (
    FileStream,
    SessionFilesService,
    SessionFilesState,
    TreeEntry,
)
from verstehen.session.folder_files import FolderFilesService, FolderFilesState
from verstehen.session.results import Refused
from verstehen.store.session_files import SessionViewerState
from verstehen.terminal.folder_picker import FilePicker, FolderPicker

SessionFilesServiceDependency = Annotated[
    SessionFilesService, Depends(get_session_files_service)
]
FolderFilesServiceDependency = Annotated[
    FolderFilesService, Depends(get_folder_files_service)
]
FolderPickerDependency = Annotated[FolderPicker | None, Depends(get_folder_picker)]
FilePickerDependency = Annotated[FilePicker | None, Depends(get_file_picker)]

router = APIRouter(
    responses={
        400: {"model": ApiError},
        403: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
    }
)

MAX_STATE_BODY_BYTES = 64 * 1024
CONTENT_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "sandbox",
}


class PickedFolderPath(BaseModel):
    path: str | None


class PickedFilePaths(BaseModel):
    paths: list[str]


class AttachInput(BaseModel):
    paths: list[str]


class PastedImageInput(BaseModel):
    path: str


def refusal(result: Refused) -> JSONResponse:
    return JSONResponse(result.reason, status_code=result.status)


@router.post(
    "/api/files/pick-folder",
    response_model=PickedFolderPath,
    responses={503: {"model": ApiError}},
)
async def pick_attached_folder(folder_picker: FolderPickerDependency):
    if folder_picker is None:
        return JSONResponse(
            {"error": "Native folder picker is only available in the desktop app."},
            status_code=503,
        )
    return PickedFolderPath(path=await folder_picker())


@router.post(
    "/api/files/pick-files",
    response_model=PickedFilePaths,
    responses={503: {"model": ApiError}},
)
async def pick_attached_files(file_picker: FilePickerDependency):
    if file_picker is None:
        return JSONResponse(
            {"error": "Native file picker is only available in the desktop app."},
            status_code=503,
        )
    return PickedFilePaths(paths=await file_picker())


@router.get("/api/files/folders/{folder_id}", response_model=FolderFilesState)
async def get_folder_files(
    folder_id: str, folder_files_service: FolderFilesServiceDependency
):
    result = await folder_files_service.get(folder_id)
    return refusal(result) if isinstance(result, Refused) else result


@router.post(
    "/api/files/folders/{folder_id}/attachments", response_model=FolderFilesState
)
async def attach_folder_files(
    folder_id: str,
    body: AttachInput,
    folder_files_service: FolderFilesServiceDependency,
):
    result = await folder_files_service.attach(folder_id, body.paths)
    return refusal(result) if isinstance(result, Refused) else result


@router.delete(
    "/api/files/folders/{folder_id}/attachments", response_model=FolderFilesState
)
async def detach_folder_file(
    folder_id: str, path: str, folder_files_service: FolderFilesServiceDependency
):
    result = await folder_files_service.detach(folder_id, path)
    return refusal(result) if isinstance(result, Refused) else result


@router.get("/api/files/sessions/{session_id}", response_model=SessionFilesState)
async def get_session_files(
    session_id: str, session_files_service: SessionFilesServiceDependency
):
    result = await session_files_service.get(session_id)
    return refusal(result) if isinstance(result, Refused) else result


@router.post(
    "/api/files/sessions/{session_id}/attachments", response_model=SessionFilesState
)
async def attach_session_files(
    session_id: str,
    body: AttachInput,
    session_files_service: SessionFilesServiceDependency,
):
    result = await session_files_service.attach(session_id, body.paths)
    return refusal(result) if isinstance(result, Refused) else result


@router.delete(
    "/api/files/sessions/{session_id}/attachments", response_model=SessionFilesState
)
async def detach_session_file(
    session_id: str, path: str, session_files_service: SessionFilesServiceDependency
):
    result = await session_files_service.detach(session_id, path)
    return refusal(result) if isinstance(result, Refused) else result


@router.get("/api/files/sessions/{session_id}/tree", response_model=list[TreeEntry])
async def list_session_file_tree(
    session_id: str,
    root: str,
    session_files_service: SessionFilesServiceDependency,
    rel: str = "",
):
    result = await session_files_service.list_tree(session_id, root, rel)
    return refusal(result) if isinstance(result, Refused) else result


@router.get(
    "/api/files/sessions/{session_id}/content",
    response_class=Response,
    responses={
        200: {"content": {"application/octet-stream": {}}},
        413: {"model": ApiError},
        415: {"model": ApiError},
    },
)
async def get_session_file_content(
    session_id: str,
    path: str,
    request: Request,
    session_files_service: SessionFilesServiceDependency,
):
    result = await session_files_service.read_content(
        session_id, path, request.headers.get("range")
    )
    if isinstance(result, Refused):
        return refusal(result)
    headers = {**CONTENT_HEADERS, "Accept-Ranges": "bytes"}
    if isinstance(result, FileStream):
        headers["Content-Length"] = str(result.size)
        return StreamingResponse(
            pdf_chunks(result),
            media_type=result.media_type,
            headers=headers,
            background=BackgroundTask(result.stream.close),
        )
    return Response(
        result.data,
        status_code=result.status,
        media_type=result.media_type,
        headers={**headers, **result.headers},
    )


def pdf_chunks(content: FileStream):
    try:
        remaining = content.size
        while remaining:
            chunk = content.stream.read(min(64 * 1024, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk
    finally:
        content.stream.close()


@router.post(
    "/api/files/pasted-image",
    response_class=Response,
    responses={
        200: {"content": {"application/octet-stream": {}}},
        413: {"model": ApiError},
        415: {"model": ApiError},
    },
)
async def read_pasted_image(
    body: PastedImageInput, session_files_service: SessionFilesServiceDependency
):
    result = await session_files_service.read_pasted_image(body.path)
    if isinstance(result, Refused):
        return refusal(result)
    return Response(result.data, media_type=result.media_type, headers=CONTENT_HEADERS)


async def _read_viewer_state(request: Request) -> SessionViewerState | None:
    """Parse the body only if it stays within `MAX_STATE_BODY_BYTES`; None when too big or invalid."""
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > MAX_STATE_BODY_BYTES:
            return None
    try:
        return SessionViewerState.model_validate_json(body)
    except ValidationError:
        return None


@router.put(
    "/api/files/sessions/{session_id}/state",
    response_model=SessionFilesState,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/SessionViewerState"}
                }
            },
        }
    },
)
async def save_session_viewer_state(
    session_id: str,
    request: Request,
    session_files_service: SessionFilesServiceDependency,
):
    state = await _read_viewer_state(request)
    if state is None:
        return JSONResponse({"error": "Invalid viewer state"}, status_code=400)
    result = await session_files_service.save_viewer_state(session_id, state)
    return refusal(result) if isinstance(result, Refused) else result
