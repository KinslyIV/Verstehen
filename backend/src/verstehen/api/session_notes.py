from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel

from verstehen.api.deps import (
    get_extraction_service,
    get_note_edit_service,
    get_notes_collection,
    get_session_notes_service,
)
from verstehen.api.graph import (
    GraphServiceDependency,
    ImportResult,
    import_notes_result,
)
from verstehen.api.session_files import (
    CONTENT_HEADERS,
    PICKER_UNAVAILABLE,
    FolderFilesServiceDependency,
    NotePickerDependency,
    PickedFolderPath,
    SessionFilesServiceDependency,
)
from verstehen.api.sessions import (
    HEADERS,
    ApiError,
    ModelsNotConfigured,
    ModelUnavailable,
    require_accepted,
)
from verstehen.graph.extraction_service import ExtractionService
from verstehen.graph.notes import NotesFile
from verstehen.session.note_edit import (
    NoteEditEvent,
    NoteEditInput,
    NoteEditService,
)
from verstehen.session.notes import (
    NoteContent,
    NoteImage,
    NoteSaved,
    SessionNotes,
    SessionNotesService,
)
from verstehen.session.notes_collection import NotesCollection, NotesCollectionInfo
from verstehen.session.results import Refused
from verstehen.store.session_notes import SessionNotesState
from verstehen.teaching.images import MAX_IMAGE_BYTES

SessionNotesServiceDependency = Annotated[
    SessionNotesService, Depends(get_session_notes_service)
]
NotesCollectionDependency = Annotated[NotesCollection, Depends(get_notes_collection)]
NoteEditServiceDependency = Annotated[NoteEditService, Depends(get_note_edit_service)]
ExtractionServiceDependency = Annotated[
    ExtractionService, Depends(get_extraction_service)
]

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


class ExtractNoteInput(NotePath):
    session_id: str | None = None
    folder_id: str | None = None


class NewNoteInFolder(BaseModel):
    session_id: str | None = None
    folder_id: str | None = None
    directory: str
    name: str


async def _note_folder_roots(
    body: NewNoteInFolder,
    session_files_service: SessionFilesServiceDependency,
    folder_files_service: FolderFilesServiceDependency,
):
    if (body.session_id is None) == (body.folder_id is None):
        require_accepted(
            Refused(400, {"error": "Provide either session_id or folder_id."})
        )
    if body.folder_id is not None:
        return require_accepted(
            await folder_files_service.note_folder_roots(body.folder_id)
        )
    assert body.session_id is not None
    return require_accepted(
        await session_files_service.note_folder_roots(body.session_id)
    )


@router.post("/create", response_model=NotePath)
async def create_note_in_folder(
    body: NewNoteInFolder,
    notes_service: SessionNotesServiceDependency,
    session_files_service: SessionFilesServiceDependency,
    folder_files_service: FolderFilesServiceDependency,
):
    """Create an empty Markdown note in the owner's folders or My notes unless it exists."""
    roots = await _note_folder_roots(body, session_files_service, folder_files_service)
    return NotePath(
        path=require_accepted(
            await notes_service.create_in_folder(body.directory, body.name, roots)
        )
    )


@router.post("/folders", response_model=NotePath)
async def create_notes_folder(
    body: NewNoteInFolder,
    notes_service: SessionNotesServiceDependency,
    session_files_service: SessionFilesServiceDependency,
    folder_files_service: FolderFilesServiceDependency,
):
    """Create an empty folder named `name` in the owner's folders or My notes."""
    roots = await _note_folder_roots(body, session_files_service, folder_files_service)
    return NotePath(
        path=require_accepted(
            await notes_service.create_folder(body.directory, body.name, roots)
        )
    )


@router.get("/collection", response_model=NotesCollectionInfo)
async def get_notes_collection_info(notes_collection: NotesCollectionDependency):
    return await notes_collection.info()


@router.post("/collection/use", response_model=NotesCollectionInfo)
async def use_notes_folder(body: NotePath, notes_collection: NotesCollectionDependency):
    """Keep notes in an existing folder; the previous collection is left untouched."""
    return require_accepted(await notes_collection.use(body.path))


@router.post("/collection/move", response_model=NotesCollectionInfo)
async def move_notes_folder(
    body: NotePath, notes_collection: NotesCollectionDependency
):
    """Move the collection into a new or empty folder and re-point open notes."""
    return require_accepted(await notes_collection.move(body.path))


@router.post("/collection/show", status_code=204, responses={503: {"model": ApiError}})
async def show_notes_folder(
    note_picker: NotePickerDependency, notes_collection: NotesCollectionDependency
):
    """Open the collection in the system file manager."""
    if note_picker is None:
        return JSONResponse({"error": PICKER_UNAVAILABLE}, status_code=503)
    await note_picker.show_folder(str(await notes_collection.root()))
    return Response(status_code=204)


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
    body: ExtractNoteInput,
    notes_service: SessionNotesServiceDependency,
    extraction_service: ExtractionServiceDependency,
    folder_files_service: FolderFilesServiceDependency,
    graph_service: GraphServiceDependency,
):
    """Send the note as saved on disk to the notes importer; nothing else extracts notes."""
    target_folder_id = body.folder_id
    if target_folder_id is not None:
        require_accepted(await folder_files_service.check_folder(target_folder_id))
    elif body.session_id is not None:
        target_folder_id = await graph_service.session_folder_id(body.session_id)
    source = require_accepted(await notes_service.extraction_source(body.path))
    return await import_notes_result(
        extraction_service,
        0,
        source.name,
        NotesFile(text=source.text),
        folder_id=target_folder_id,
        create_folders=False,
    )


async def note_edit_frames(
    events: AsyncGenerator[NoteEditEvent],
) -> AsyncGenerator[str]:
    async with aclosing(events):
        async for event in events:
            yield f"data: {event.model_dump_json(exclude_none=True)}\n\n"
    yield "data: [DONE]\n\n"


@router.post(
    "/edit",
    response_model=NoteEditEvent,
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {
                "text/event-stream": {
                    "schema": {"$ref": "#/components/schemas/NoteEditEvent"}
                }
            }
        },
        503: {"model": ModelsNotConfigured | ModelUnavailable},
    },
)
async def edit_note(body: NoteEditInput, note_edit_service: NoteEditServiceDependency):
    """Stream an AI edit of unsaved note text; closing the connection stops the model."""
    result = require_accepted(await note_edit_service.edit(body))
    return StreamingResponse(
        note_edit_frames(result), media_type="text/event-stream", headers=HEADERS
    )
