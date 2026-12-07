import asyncio
from pathlib import Path

from pydantic import BaseModel

from verstehen.session.files import (
    MAX_ATTACHED_PATHS,
    AttachedItem,
    attached_item,
    validate_attached_paths,
)
from verstehen.session.results import Refused
from verstehen.store.folder_files import FolderFilesStore
from verstehen.store.session_files import AttachedPath


class FolderFilesState(BaseModel):
    attachments: list[AttachedItem]


class FolderFilesService:
    """Attach folders and files to a sidebar folder; its sessions and subfolders' sessions read them."""

    def __init__(
        self,
        folder_files_store: FolderFilesStore,
        data_dir: Path,
        home: Path | None = None,
    ):
        self.folder_files_store = folder_files_store
        self.data_dir = data_dir
        self.home = home or Path.home()
        self._lock = asyncio.Lock()

    async def get(self, folder_id: str) -> FolderFilesState | Refused:
        refused = await self._check_folder(folder_id)
        return refused or await self._state(folder_id)

    async def attach(
        self, folder_id: str, paths: list[str]
    ) -> FolderFilesState | Refused:
        refused = await self._check_folder(folder_id)
        if refused:
            return refused
        validated = await asyncio.to_thread(
            validate_attached_paths, paths, self.data_dir, self.home
        )
        if isinstance(validated, Refused):
            return validated
        async with self._lock:
            merged = {
                item.path: item for item in await self.folder_files_store.get(folder_id)
            }
            merged.update({item.path: item for item in validated})
            if len(merged) > MAX_ATTACHED_PATHS:
                return Refused(
                    400,
                    {"error": f"At most {MAX_ATTACHED_PATHS} paths can be attached."},
                )
            return await self._save(folder_id, list(merged.values()))

    async def detach(self, folder_id: str, path: str) -> FolderFilesState | Refused:
        """Unlink one root from the folder; the disk is never touched."""
        refused = await self._check_folder(folder_id)
        if refused:
            return refused
        async with self._lock:
            kept = [
                item
                for item in await self.folder_files_store.get(folder_id)
                if item.path != path
            ]
            return await self._save(folder_id, kept)

    async def _check_folder(self, folder_id: str) -> Refused | None:
        if await self.folder_files_store.folder_name(folder_id) is None:
            return Refused(404, {"error": "Folder not found."})
        return None

    async def _save(
        self, folder_id: str, attachments: list[AttachedPath]
    ) -> FolderFilesState | Refused:
        if not await self.folder_files_store.save(folder_id, attachments):
            return Refused(404, {"error": "Folder not found."})
        return await self._state(folder_id)

    async def _state(self, folder_id: str) -> FolderFilesState:
        attachments = await self.folder_files_store.get(folder_id)
        items = await asyncio.to_thread(
            lambda: [attached_item(item) for item in attachments]
        )
        return FolderFilesState(attachments=items)
