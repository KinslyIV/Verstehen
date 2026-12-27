import asyncio
from pathlib import Path
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel
from starlette.responses import JSONResponse

from verstehen.api.access import trusted_window_refusal
from verstehen.api.sessions import Ok
from verstehen.api.sync import identify_sync_peer
from verstehen.store.file_mappings import FileMapping, FileMappingsStore
from verstehen.store.settings import FileAccessSettings
from verstehen.sync.provision import ServerSetupError
from verstehen.teaching.files.access import (
    SourceAccess,
    home_path,
    readable_directory,
    unlinked,
)

router = APIRouter(prefix="/api/file-mappings")


class MappingInput(BaseModel):
    laptop_root: str
    server_root: str


class FolderListing(BaseModel):
    path: str
    parent: str | None
    folders: list[str]


async def management_refusal(request: Request) -> JSONResponse | None:
    state = request.app.state
    message = "Manage mapped folders from a laptop connected through server setup."
    if state.settings.server:
        if not await state.devices_store.manages_files(request.state.device_id):
            return JSONResponse({"error": message}, 403)
        if not await identify_sync_peer(
            request, request.query_params.get("laptop_id", "")
        ):
            return JSONResponse(
                {"error": "The mapping request did not identify this laptop."}, 409
            )
    elif refused := trusted_window_refusal(request, state.settings, message, message):
        return JSONResponse({"error": refused[1]}, refused[0])
    return None


def directory(path: str, data_dir: Path) -> Path:
    home = Path.home()
    access = SourceAccess(FileAccessSettings(), data_dir, home)
    named = home_path(home, path)
    if access.denied(named) or access.denied(named.resolve()):
        raise ValueError("That folder is protected.")
    return readable_directory(unlinked(named))


def browse(path: str, data_dir: Path) -> FolderListing:
    root = directory(path, data_dir)
    access = SourceAccess(FileAccessSettings(), data_dir, Path.home())
    return FolderListing(
        path=str(root),
        parent=str(root.parent) if root.parent != root else None,
        folders=sorted(
            str(child)
            for child in root.iterdir()
            if not child.is_symlink() and child.is_dir() and not access.denied(child)
        ),
    )


async def forward(request: Request, subpath: str = "", **kwargs):
    state = request.app.state
    try:
        snapshot = await state.server_proxy.connection()
        query = urlencode(
            {
                "laptop_id": await state.sync_store.device_id(),
                **{
                    key: value
                    for key, value in request.query_params.items()
                    if key != "laptop_id"
                },
            }
        )
        response = await state.server_proxy.request(
            request.method,
            f"/api/file-mappings{subpath}?{query}",
            snapshot=snapshot,
            **kwargs,
        )
        if (
            request.method != "GET"
            and snapshot.generation == state.sync_service.connection_generation
        ):
            await state.sync_service.sync_now()
        return response.json()
    except ServerSetupError as error:
        return JSONResponse({"error": error.message}, error.status_code)


@router.get("", response_model=list[FileMapping])
async def list_mappings(request: Request):
    state = request.app.state
    owner, mappings = await FileMappingsStore(state.sync_store.database).list()
    return [mapping for mapping in mappings if mapping.roots(owner)]


@router.get("/browse", response_model=FolderListing)
async def browse_folders(request: Request, path: str = ""):
    if refused := await management_refusal(request):
        return refused
    state = request.app.state
    if not state.settings.server:
        return await forward(request, "/browse")
    try:
        return await asyncio.to_thread(browse, path, state.data_dir)
    except (OSError, ValueError) as error:
        return JSONResponse({"error": str(error)}, 400)


@router.post("", response_model=FileMapping)
async def add_mapping(body: MappingInput, request: Request):
    if refused := await management_refusal(request):
        return refused
    state = request.app.state
    try:
        if not state.settings.server:
            laptop_root = await asyncio.to_thread(
                directory, body.laptop_root, state.data_dir
            )
            return await forward(
                request,
                json_body={**body.model_dump(), "laptop_root": str(laptop_root)},
            )
        server_root = await asyncio.to_thread(
            directory, body.server_root, state.data_dir
        )
        return await FileMappingsStore(state.sync_store.database).add(
            request.query_params["laptop_id"], body.laptop_root, str(server_root)
        )
    except (OSError, ValueError) as error:
        return JSONResponse({"error": str(error)}, 400)


@router.delete("/{mapping_id}", response_model=Ok)
async def remove_mapping(mapping_id: UUID, request: Request):
    if refused := await management_refusal(request):
        return refused
    state = request.app.state
    if not state.settings.server:
        return await forward(request, f"/{mapping_id.hex}")
    removed = await FileMappingsStore(state.sync_store.database).remove(
        request.query_params["laptop_id"], mapping_id.hex
    )
    if not removed:
        return JSONResponse({"error": "Mapping not found."}, 404)
    return Ok()
