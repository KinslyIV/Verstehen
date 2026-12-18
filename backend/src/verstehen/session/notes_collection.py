import asyncio
import os
import secrets
import shutil
from pathlib import Path

from pydantic import BaseModel

from verstehen.session.results import Refused
from verstehen.store.session_notes import SessionNotesStore
from verstehen.store.settings import FileAccessSettings, SettingsStore
from verstehen.teaching.files.access import SourceAccess


def real_path(path: str | Path) -> Path:
    return Path(os.path.realpath(path))


DEFAULT_NOTES_FOLDER = "notes"
NOT_REMOVED = (
    "Your notes were moved, but some originals could not be removed from {path}."
)
REDIRECTED = (
    "Your notes folder now leads somewhere else, so nothing was moved. "
    "Use existing folder to choose where your notes are."
)


class NotesCollectionInfo(BaseModel):
    path: str
    is_default: bool
    warning: str | None = None


class NotesCollection:
    """The learner's personal notes folder on this computer; the tutor is never given it."""

    def __init__(
        self,
        settings_store: SettingsStore,
        session_notes_store: SessionNotesStore,
        data_dir: Path,
        home: Path | None = None,
    ):
        self.settings_store = settings_store
        self.session_notes_store = session_notes_store
        self.data_dir = data_dir
        self.home = home or Path.home()
        self._lock = asyncio.Lock()

    @property
    def default(self) -> Path:
        """The `notes` folder in the app data, under the data folder's canonical path."""
        return real_path(self.data_dir) / DEFAULT_NOTES_FOLDER

    async def root(self) -> Path:
        """The collection folder, created when it is the default and still missing."""
        chosen = await self.settings_store.read_notes_dir()
        if chosen is not None:
            return Path(chosen)
        default = self.default
        await asyncio.to_thread(default.mkdir, parents=True, exist_ok=True)
        return default

    async def info(self) -> NotesCollectionInfo:
        root = await self.root()
        return NotesCollectionInfo(
            path=str(root), is_default=real_path(root) == real_path(self.default)
        )

    async def use(self, path: str) -> NotesCollectionInfo | Refused:
        """Switch to an existing folder; the previous collection stays where it is."""
        target = self._destination(path)
        if isinstance(target, Refused):
            return target
        if not target.is_dir():
            return Refused(404, {"error": "That folder does not exist."})
        async with self._lock:
            await self.settings_store.set_notes_dir(str(target))
        return await self.info()

    async def move(self, path: str) -> NotesCollectionInfo | Refused:
        """Copy the collection to an empty folder, re-point open notes, then remove the originals."""
        target = self._destination(path)
        if isinstance(target, Refused):
            return target
        async with self._lock:
            source = await self.root()
            if real_path(source) != source:
                return Refused(409, {"error": REDIRECTED})
            if target == source or target.is_relative_to(source):
                return Refused(400, {"error": "Choose a folder outside your notes."})
            if source.is_relative_to(target):
                return Refused(
                    400, {"error": "Choose a folder that doesn't contain your notes."}
                )
            refused = await asyncio.to_thread(copy_collection, source, target)
            if refused:
                return refused
            try:
                async with (
                    self.session_notes_store.database.transaction() as connection
                ):
                    await self.session_notes_store.move_root(source, target, connection)
                    await self.settings_store.set_notes_dir(str(target), connection)
            except BaseException:
                await asyncio.to_thread(undo_copy, target)
                raise
            removed = await asyncio.to_thread(remove_originals, source)
        info = await self.info()
        if not removed:
            info.warning = NOT_REMOVED.format(path=source)
        return info

    def _destination(self, path: str) -> Path | Refused:
        logical = Path(path)
        if not logical.is_absolute():
            return Refused(400, {"error": "The folder path must be absolute."})
        target = real_path(logical)
        access = SourceAccess(FileAccessSettings(), self.data_dir, self.home)
        if access.denied(logical) or access.denied(target):
            return Refused(403, {"error": "That folder is in a protected location."})
        if any(
            real_path(kept).is_relative_to(target)
            for kept in (self.home, self.data_dir)
        ):
            return Refused(
                400,
                {
                    "error": "Choose a folder for notes, not one that holds your home or app data."
                },
            )
        return target


def copy_collection(source: Path, target: Path) -> Refused | None:
    """Copy `source` into a new or empty `target` through a staging folder beside it."""
    if target.exists():
        if not target.is_dir():
            return Refused(400, {"error": "Choose a folder, not a file."})
        if any(target.iterdir()):
            return Refused(
                409, {"error": "Choose an empty folder so nothing is overwritten."}
            )
    elif not target.parent.is_dir():
        return Refused(404, {"error": "That folder's parent does not exist."})
    staging = target.parent / f".{target.name}.moving-{secrets.token_hex(4)}"
    try:
        if source.is_dir():
            shutil.copytree(source, staging, symlinks=True)
        else:
            staging.mkdir()
        os.rename(staging, target)
    except OSError:
        shutil.rmtree(staging, ignore_errors=True)
        return Refused(
            403, {"error": "Your notes could not be copied there; nothing was moved."}
        )
    return None


def undo_copy(target: Path) -> None:
    """Empty the copied folder again, leaving the folder the learner chose in place."""
    for child in target.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)


def remove_originals(source: Path) -> bool:
    """Delete the old collection after a successful move; links are removed, never followed."""
    if not source.exists():
        return True
    try:
        shutil.rmtree(source)
    except OSError:
        return False
    return True
