import asyncio
from pathlib import Path

from pydantic import BaseModel, Field

from verstehen.session.files import (
    MAX_ATTACHED_PATHS,
    AttachedItem,
    FileContent,
    FileStream,
    InheritedItem,
    TreeEntry,
    attached_item,
    inherited_item,
    list_attached_tree,
    read_attached_content,
    reveal_attached_folder,
    validate_attached_paths,
)
from verstehen.session.notes_collection import NotesCollection
from verstehen.session.results import Refused
from verstehen.store.folder_files import FolderFilesStore
from verstehen.store.session_files import AttachedPath
from verstehen.store.settings import FileAccessSettings
from verstehen.teaching.files.access import SourceAccess


class FolderFilesState(BaseModel):
    attachments: list[AttachedItem]
    inherited: list[InheritedItem] = Field(default_factory=list)
    notes_collection: str | None = None


class FolderFilesService:
    """Attach folders and files to a sidebar folder; it and its sessions can browse them."""

    def __init__(
        self,
        folder_files_store: FolderFilesStore,
        data_dir: Path,
        home: Path | None = None,
        notes_collection: NotesCollection | None = None,
    ):
        self.folder_files_store = folder_files_store
        self.data_dir = data_dir
        self.home = home or Path.home()
        self.notes_collection = notes_collection
        self._lock = asyncio.Lock()

    async def get(self, folder_id: str) -> FolderFilesState | Refused:
        refused = await self.check_folder(folder_id)
        return refused or await self._state(folder_id)

    async def attach(
        self, folder_id: str, paths: list[str]
    ) -> FolderFilesState | Refused:
        refused = await self.check_folder(folder_id)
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
        refused = await self.check_folder(folder_id)
        if refused:
            return refused
        async with self._lock:
            kept = [
                item
                for item in await self.folder_files_store.get(folder_id)
                if item.path != path
            ]
            return await self._save(folder_id, kept)

    async def list_tree(
        self, folder_id: str, root: str, rel: str = ""
    ) -> list[TreeEntry] | Refused:
        """List one directory level of an attached folder or My notes."""
        refused = await self.check_folder(folder_id)
        if refused:
            return refused
        roots = await self._roots_with_collection(folder_id)
        return await asyncio.to_thread(
            list_attached_tree,
            self._access(),
            roots,
            root,
            rel,
            "That folder is not attached to this folder.",
        )

    async def read_content(
        self, folder_id: str, path: str, range_header: str | None = None
    ) -> FileContent | FileStream | Refused:
        """Read an attached file or byte range for this folder."""
        refused = await self.check_folder(folder_id)
        if refused:
            return refused
        roots = await self.folder_files_store.roots(folder_id)
        return await asyncio.to_thread(
            read_attached_content,
            self._access(),
            roots,
            path,
            range_header,
            "That file is not attached to this folder.",
        )

    async def reveal_target(self, folder_id: str, path: str) -> Path | Refused:
        """Validate `path` inside this folder's roots or My notes and return its directory."""
        refused = await self.check_folder(folder_id)
        if refused:
            return refused
        roots = await self._roots_with_collection(folder_id)
        return await asyncio.to_thread(
            reveal_attached_folder,
            self._access(),
            roots,
            path,
            "That path is not attached to this folder.",
        )

    async def note_folder_roots(self, folder_id: str) -> list[Path] | Refused:
        """Folders Notes may create entries in: this folder's roots and the collection."""
        refused = await self.check_folder(folder_id)
        if refused:
            return refused
        roots = [
            Path(root.path)
            for root in await self.folder_files_store.roots(folder_id)
            if root.kind == "folder"
        ]
        if self.notes_collection is not None:
            roots.append(await self.notes_collection.root())
        return roots

    async def check_folder(self, folder_id: str) -> Refused | None:
        if await self.folder_files_store.folder_name(folder_id) is None:
            return Refused(404, {"error": "Folder not found."})
        return None

    def _access(self) -> SourceAccess:
        return SourceAccess(FileAccessSettings(), self.data_dir, self.home)

    async def _roots_with_collection(self, folder_id: str) -> list[AttachedPath]:
        roots = await self.folder_files_store.roots(folder_id)
        if self.notes_collection is not None:
            collection = str(await self.notes_collection.root())
            roots = [*roots, AttachedPath(path=collection, kind="folder")]
        return roots

    async def _save(
        self, folder_id: str, attachments: list[AttachedPath]
    ) -> FolderFilesState | Refused:
        if not await self.folder_files_store.save(folder_id, attachments):
            return Refused(404, {"error": "Folder not found."})
        return await self._state(folder_id)

    async def _state(self, folder_id: str) -> FolderFilesState:
        attachments = await self.folder_files_store.get(folder_id)
        inherited = await self.folder_files_store.inherited(folder_id)
        items, inherited_items = await asyncio.to_thread(
            lambda: (
                [attached_item(item) for item in attachments],
                [inherited_item(item) for item in inherited],
            )
        )
        return FolderFilesState(
            attachments=items,
            inherited=inherited_items,
            notes_collection=(
                str(await self.notes_collection.root())
                if self.notes_collection
                else None
            ),
        )
