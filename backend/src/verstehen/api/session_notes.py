from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from verstehen.api.deps import (
    get_extraction_service,
    get_note_picker,
    get_session_notes_service,
)
from verstehen.api.graph import ImportResult, import_notes_result
from verstehen.api.session_files import CONTENT_HEADERS, PickedFolderPath
from verstehen.api.sessions import ApiError, require_accepted
from verstehen.graph.extraction_service import ExtractionService
from verstehen.graph.notes import NotesFile
from verstehen.session.notes import (
    NoteContent,
    NoteImage,
    NoteSaved,
    SessionNotes,
    SessionNotesService,
)
from verstehen.store.session_notes import SessionNotesState
from verstehen.teaching.images import MAX_IMAGE_BYTES
from verstehen.terminal.folder_picker import NotePicker

SessionNotesServiceDependency = Annotated[
    SessionNotesService, Depends(get_session_notes_service)
]
NotePickerDependency = Annotated[NotePicker | None, Depends(get_note_picker)]
ExtractionServiceDependency = Annotated[
    ExtractionService, Depends(get_extraction_service)
]
PICKER_UNAVAILABLE = "Native note dialogs are only available in the desktop app."

router = APIRouter(
    prefix="/api/files/notes",
    responses={
        400: {"model": ApiError},
        403: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        413: {"model": ApiError},
        415: {"model": ApiError},
    },
)


class NoteWrite(BaseModel):
    path: str
    text: str
    base_version: str | None


class NotePath(BaseModel):
    path: str


class NewNoteInFolder(BaseModel):
    directory: str
    name: str


@router.post("/create", response_model=NotePath)
async def create_note_in_folder(
    body: NewNoteInFolder, notes_service: SessionNotesServiceDependency
):
    """Create an empty Markdown note inside `directory` unless it already exists."""
    return NotePath(
        path=require_accepted(
            await notes_service.create_in_folder(body.directory, body.name)
        )
    )


@router.post(
    "/pick-open", response_model=PickedFolderPath, responses={503: {"model": ApiError}}
)
async def pick_note(note_picker: NotePickerDependency):
    if note_picker is None:
        return JSONResponse({"error": PICKER_UNAVAILABLE}, status_code=503)
    return PickedFolderPath(path=await note_picker.open())


@router.post(
    "/pick-new", response_model=PickedFolderPath, responses={503: {"model": ApiError}}
)
async def pick_new_note(
    note_picker: NotePickerDependency, notes_service: SessionNotesServiceDependency
):
    """Name a new note in the native dialog and create it empty unless it exists."""
    if note_picker is None:
        return JSONResponse({"error": PICKER_UNAVAILABLE}, status_code=503)
    path = await note_picker.create()
    if path is None:
        return PickedFolderPath(path=None)
    return PickedFolderPath(path=require_accepted(await notes_service.create(path)))


@router.get("/sessions/{session_id}", response_model=SessionNotes)
async def get_session_notes(
    session_id: str, notes_service: SessionNotesServiceDependency
):
    return require_accepted(await notes_service.get(session_id))


@router.put("/sessions/{session_id}", response_model=SessionNotes)
async def save_session_notes(
    session_id: str,
    body: SessionNotesState,
    notes_service: SessionNotesServiceDependency,
):
    return require_accepted(await notes_service.save_state(session_id, body))


@router.get("/content", response_model=NoteContent)
async def read_note(path: str, notes_service: SessionNotesServiceDependency):
    return require_accepted(await notes_service.read(path))


@router.put("/content", response_model=NoteSaved)
async def write_note(body: NoteWrite, notes_service: SessionNotesServiceDependency):
    return require_accepted(
        await notes_service.write(body.path, body.text, body.base_version)
    )


@router.get(
    "/image",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
async def read_note_image(
    note: str, src: str, notes_service: SessionNotesServiceDependency
):
    result = require_accepted(await notes_service.read_image(note, src))
    return Response(result.data, media_type=result.media_type, headers=CONTENT_HEADERS)


@router.post(
    "/images",
    response_model=NoteImage,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            },
        }
    },
)
async def save_note_image(
    note: str,
    name: str,
    request: Request,
    notes_service: SessionNotesServiceDependency,
):
    """Store the raw image body beside the note and return its relative link."""
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_IMAGE_BYTES:
            return JSONResponse(
                {"error": "That image is larger than 25 MB."}, status_code=413
            )
    return require_accepted(await notes_service.save_image(note, name, bytes(body)))


@router.post("/extract", response_model=ImportResult)
async def extract_note(
    body: NotePath,
    notes_service: SessionNotesServiceDependency,
    extraction_service: ExtractionServiceDependency,
):
    """Send the note as saved on disk to the notes importer; nothing else extracts notes."""
    source = require_accepted(await notes_service.extraction_source(body.path))
    return await import_notes_result(
        extraction_service, 0, source.name, NotesFile(text=source.text)
    )
