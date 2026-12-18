import asyncio
import contextlib
import os
import secrets
import shutil
from dataclasses import dataclass, field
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
    "Your notes were moved, but some files stayed in {path} because they "
    "changed during the move or could not be removed."
)
MISSING = "Your notes folder is missing, so nothing was moved."
REDIRECTED = (
    "Your notes folder now leads somewhere else, so nothing was moved. "
    "Use existing folder to choose where your notes are."
)
NOT_EMPTY = "Choose an empty folder so nothing is overwritten."
NOT_COPIED = "Your notes could not be copied there; nothing was moved."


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
            if not source.is_dir():
                return Refused(404, {"error": MISSING})
            if target == source or target.is_relative_to(source):
                return Refused(400, {"error": "Choose a folder outside your notes."})
            if source.is_relative_to(target):
                return Refused(
                    400, {"error": "Choose a folder that doesn't contain your notes."}
                )
            copied = await asyncio.to_thread(copy_collection, source, target)
            if isinstance(copied, Refused):
                return copied
            try:
                async with (
                    self.session_notes_store.database.transaction() as connection
                ):
                    await self.session_notes_store.move_root(source, target, connection)
                    await self.settings_store.set_notes_dir(str(target), connection)
            except BaseException:
                await asyncio.to_thread(undo_copy, copied)
                raise
            removed = await asyncio.to_thread(remove_originals, source, copied)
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


@dataclass
class CopiedCollection:
    """What a move added to its target, so a failed save removes exactly that."""

    target: Path
    created_target: bool
    added: list[Path] = field(default_factory=list)
    originals: dict[Path, tuple[int, ...]] = field(default_factory=dict)


def copy_collection(source: Path, target: Path) -> CopiedCollection | Refused:
    """Copy `source` into a new or empty `target` through a staging folder inside it."""
    if target.exists():
        if not target.is_dir():
            return Refused(400, {"error": "Choose a folder, not a file."})
        if any(target.iterdir()):
            return Refused(409, {"error": NOT_EMPTY})
        copied = CopiedCollection(target, created_target=False)
    elif not target.parent.is_dir():
        return Refused(404, {"error": "That folder's parent does not exist."})
    else:
        try:
            target.mkdir()
        except OSError:
            return Refused(403, {"error": NOT_COPIED})
        copied = CopiedCollection(target, created_target=True)
    staging = target / f".moving-{secrets.token_hex(4)}"
    try:
        copied.originals = {
            path.relative_to(source): fingerprint(path) for path in tree(source)
        }
        shutil.copytree(source, staging, symlinks=True)
        place_copies(staging, copied)
        staging.rmdir()
    except OSError as error:
        shutil.rmtree(staging, ignore_errors=True)
        undo_copy(copied)
        if isinstance(error, FileExistsError):
            return Refused(409, {"error": NOT_EMPTY})
        return Refused(403, {"error": NOT_COPIED})
    return copied


def place_copies(staging: Path, copied: CopiedCollection) -> None:
    """Move each staged entry into the target, refusing any name that appeared there meanwhile."""
    for child in sorted(staging.iterdir()):
        destination = copied.target / child.name
        if os.path.lexists(destination):
            raise FileExistsError(destination)
        entries = [path.relative_to(staging) for path in tree(child)]
        os.rename(child, destination)
        copied.added.extend(entries)


def tree(root: Path) -> list[Path]:
    """`root` and everything under it, parents first; links are listed, never followed."""
    paths = [root]
    if root.is_dir() and not root.is_symlink():
        for child in sorted(root.iterdir()):
            paths.extend(tree(child))
    return paths


def undo_copy(copied: CopiedCollection) -> None:
    """Remove only what the move added; folders that gained other files stay."""
    for relative in reversed(copied.added):
        path = copied.target / relative
        with contextlib.suppress(OSError):
            if path.is_dir() and not path.is_symlink():
                path.rmdir()
            else:
                path.unlink()
    if copied.created_target:
        with contextlib.suppress(OSError):
            copied.target.rmdir()


def fingerprint(path: Path) -> tuple[int, ...]:
    """What changes when a file or link is edited, replaced, or recreated."""
    stat = path.lstat()
    return (stat.st_mode, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)


def remove_originals(source: Path, copied: CopiedCollection) -> bool:
    """Delete only originals unchanged since they were copied, then the folders left empty."""
    try:
        paths = tree(source)
    except OSError:
        return False
    for path in reversed(paths):
        with contextlib.suppress(OSError):
            if path.is_dir() and not path.is_symlink():
                path.rmdir()
            elif copied.originals.get(path.relative_to(source)) == fingerprint(path):
                path.unlink()
    return not os.path.lexists(source)
