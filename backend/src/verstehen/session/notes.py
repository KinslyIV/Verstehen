import asyncio
import hashlib
import os
import re
import secrets
import stat
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, unquote

from pydantic import BaseModel

from verstehen.session.files import (
    IMAGE_MEDIA_TYPES,
    MARKDOWN_SUFFIXES,
    MEGABYTE,
    PREVIEW_SIZE_LIMITS,
    FileContent,
    real_path,
)
from verstehen.session.results import Refused
from verstehen.store.session_notes import SessionNotesState, SessionNotesStore
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import FileAccessSettings
from verstehen.teaching.files.access import SourceAccess, regular_file
from verstehen.teaching.images import MAX_IMAGE_BYTES, supported_image

MAX_OPEN_NOTES = 12
MAX_NOTE_BYTES = 2 * MEGABYTE
NOTE_IMAGE_SUFFIXES = {
    b"\x89PNG": ".png",
    b"\xff\xd8\xff": ".jpg",
    b"GIF8": ".gif",
    b"RIFF": ".webp",
}
# Obsidian decodes links with decodeURI, which leaves the escapes of these characters alone.
OBSIDIAN_SAFE = "/,;@&=+$"
NOT_A_NOTE = "Notes must be Markdown files (.md or .markdown)."
NOTE_CHANGED = "This note changed on disk since it was opened."
OUTSIDE_ROOTS = "Notes can only be created in attached folders or My notes."


class NoteItem(BaseModel):
    path: str
    name: str
    exists: bool


class SessionNotes(BaseModel):
    notes: list[NoteItem]
    active_path: str | None


class NoteContent(BaseModel):
    text: str
    version: str


class NoteSaved(BaseModel):
    version: str


class NoteImage(BaseModel):
    src: str


class NoteSource(BaseModel):
    name: str
    text: str


def inside_roots(path: Path, roots: list[Path]) -> bool:
    """Whether canonical `path` lies in a root that still resolves to itself, not a retargeted link."""
    return any(path.is_relative_to(root) for root in roots if real_path(root) == root)


def note_version(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def image_suffix(data: bytes) -> str | None:
    """The file suffix for a PNG, JPEG, GIF or WebP image, or None for anything else."""
    if not supported_image(data, allow_animated_png=True):
        return None
    return next(
        (
            suffix
            for magic, suffix in NOTE_IMAGE_SUFFIXES.items()
            if data.startswith(magic)
        ),
        None,
    )


def image_file_name(original: str, suffix: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(original).stem).strip("-")[:48]
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    return f"{stamp}-{secrets.token_hex(3)}-{stem or 'image'}{suffix}"


def write_atomically(target: Path, data: bytes) -> None:
    """Replace `target` with `data` through a temporary file in the same folder."""
    mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else 0o644
    descriptor, temporary = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, target)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


class SessionNotesService:
    """Edit the learner's own Markdown notes on disk; separate from tutor file attachments."""

    def __init__(
        self,
        sessions_store: SessionsStore,
        session_notes_store: SessionNotesStore,
        data_dir: Path,
        home: Path | None = None,
    ):
        self.sessions_store = sessions_store
        self.session_notes_store = session_notes_store
        self.data_dir = data_dir
        self.home = home or Path.home()
        self._write_locks: dict[Path, asyncio.Lock] = {}

    async def get(self, session_id: str) -> SessionNotes | Refused:
        if await self.sessions_store.get(session_id) is None:
            return Refused(404, {"error": "Session not found."})
        return await self._notes(await self.session_notes_store.get(session_id))

    async def save_state(
        self, session_id: str, state: SessionNotesState
    ) -> SessionNotes | Refused:
        """Replace the open notes with canonical paths; the files themselves are untouched."""
        if len(state.paths) > MAX_OPEN_NOTES:
            return Refused(
                400, {"error": f"At most {MAX_OPEN_NOTES} notes can be open."}
            )
        if state.active_path is not None and state.active_path not in state.paths:
            return Refused(400, {"error": "The active note must be an open note."})
        canonical: dict[str, str] = {}
        for path in state.paths:
            real = self.note_path(path)
            if isinstance(real, Refused):
                return real
            canonical[path] = str(real)
        saved = SessionNotesState(
            paths=list(dict.fromkeys(canonical.values())),
            active_path=canonical.get(state.active_path or ""),
        )
        if not await self.session_notes_store.save(session_id, saved):
            return Refused(404, {"error": "Session not found."})
        return await self._notes(saved)

    async def create(self, path: str) -> str | Refused:
        """Create an empty note unless one is already there; an existing file is never emptied."""
        real = self.note_path(path)
        if isinstance(real, Refused):
            return real
        try:
            descriptor = os.open(real, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            os.close(descriptor)
        except FileExistsError:
            pass
        except OSError:
            return Refused(403, {"error": "That note cannot be created there."})
        return str(real)

    async def create_in_folder(
        self, directory: str, name: str, roots: list[Path]
    ) -> str | Refused:
        """Create an empty Markdown note inside an existing folder under one of `roots`."""
        child = self._folder_child(directory, name, roots)
        if isinstance(child, Refused):
            return child
        if child.suffix.lower() not in MARKDOWN_SUFFIXES:
            child = child.with_name(f"{child.name}.md")
        real = self.note_path(str(child))
        if isinstance(real, Refused):
            return real
        if not inside_roots(real, roots):
            return Refused(403, {"error": OUTSIDE_ROOTS})
        return await self.create(str(real))

    async def create_folder(
        self, directory: str, name: str, roots: list[Path]
    ) -> str | Refused:
        """Create an empty folder inside an existing folder under one of `roots`."""
        child = self._folder_child(directory, name, roots)
        if isinstance(child, Refused):
            return child
        try:
            await asyncio.to_thread(child.mkdir)
        except FileExistsError:
            return Refused(409, {"error": f"{child.name} already exists."})
        except OSError:
            return Refused(403, {"error": "That folder cannot be created there."})
        return str(child)

    def _folder_child(
        self, directory: str, name: str, roots: list[Path]
    ) -> Path | Refused:
        """The path of a new entry named `name` directly inside `directory`, under `roots`."""
        cleaned = name.strip()
        if not cleaned:
            return Refused(400, {"error": "Enter a name."})
        if (
            "/" in cleaned
            or "\\" in cleaned
            or "\0" in cleaned
            or cleaned.strip(".") == ""
            or cleaned.lower() in MARKDOWN_SUFFIXES
        ):
            return Refused(400, {"error": "Enter a valid name without folders."})
        folder = Path(directory)
        if not folder.is_absolute():
            return Refused(400, {"error": "The folder path must be absolute."})
        real_folder = real_path(folder)
        child = real_folder / cleaned
        access = self._access()
        if any(access.denied(path) for path in (folder, real_folder, child)):
            return Refused(403, {"error": "That folder is in a protected location."})
        if not inside_roots(real_folder, roots):
            return Refused(403, {"error": OUTSIDE_ROOTS})
        if not real_folder.is_dir():
            return Refused(404, {"error": "That folder no longer exists."})
        return child

    async def read(self, path: str) -> NoteContent | Refused:
        real = self.note_path(path)
        if isinstance(real, Refused):
            return real
        return await asyncio.to_thread(self._read, real)

    async def write(
        self, path: str, text: str, base_version: str | None
    ) -> NoteSaved | Refused:
        """Save only over the version the editor loaded, so outside edits are never clobbered."""
        real = self.note_path(path)
        if isinstance(real, Refused):
            return real
        data = text.encode()
        if len(data) > MAX_NOTE_BYTES:
            return Refused(413, {"error": "Notes are limited to 2 MiB."})
        async with self._write_locks.setdefault(real, asyncio.Lock()):
            return await asyncio.to_thread(self._write, real, data, base_version)

    async def save_image(
        self, note: str, filename: str, data: bytes
    ) -> NoteImage | Refused:
        """Store an image in the note's `<name>.assets` folder and return its relative link."""
        real = self.note_path(note)
        if isinstance(real, Refused):
            return real
        if len(data) > MAX_IMAGE_BYTES:
            return Refused(413, {"error": "That image is larger than 25 MB."})
        suffix = image_suffix(data)
        if suffix is None:
            return Refused(415, {"error": "Paste a PNG, JPEG, GIF or WebP image."})
        folder = real.parent / f"{real.stem}.assets"
        target = folder / image_file_name(filename, suffix)
        if self._access().denied(target):
            return Refused(403, {"error": "Images cannot be saved there."})
        try:
            await asyncio.to_thread(self._write_new, target, data)
        except OSError:
            return Refused(
                403, {"error": "The image could not be saved beside the note."}
            )
        link = quote(f"{folder.name}/{target.name}", safe=OBSIDIAN_SAFE)
        return NoteImage(src=link)

    async def read_image(self, note: str, src: str) -> FileContent | Refused:
        """Read an image a note links to by a relative path."""
        real = self.note_path(note)
        if isinstance(real, Refused):
            return real
        relative = unquote(src.split("#", 1)[0].split("?", 1)[0])
        if not relative or Path(relative).is_absolute() or ":" in relative:
            return Refused(400, {"error": "Only relative image links are shown."})
        image = real_path(real.parent / relative)
        media_type = IMAGE_MEDIA_TYPES.get(image.suffix.lower())
        if media_type is None:
            return Refused(415, {"error": "That link is not an image."})
        access = self._access()
        if access.denied(real.parent / relative) or access.denied(image):
            return Refused(403, {"error": "That image is in a protected location."})
        limit = PREVIEW_SIZE_LIMITS["image"]
        try:
            with regular_file(image) as stream:
                data = stream.read(limit + 1)
        except FileNotFoundError:
            return Refused(404, {"error": "That image does not exist."})
        except OSError, ValueError:
            return Refused(403, {"error": "That image cannot be read."})
        if len(data) > limit:
            return Refused(413, {"error": "That image is larger than 16 MiB."})
        return FileContent(data=data, media_type=media_type, preview="image")

    async def extraction_source(self, path: str) -> NoteSource | Refused:
        """The saved note under a relative name: from home, else from the filesystem root."""
        content = await self.read(path)
        if isinstance(content, Refused):
            return content
        if not content.text.strip():
            return Refused(400, {"error": "This note is empty."})
        real = Path(os.path.realpath(path))
        home = real_path(self.home)
        name = str(real.relative_to(home if real.is_relative_to(home) else real.anchor))
        return NoteSource(name=name, text=content.text)

    def note_path(self, path: str) -> Path | Refused:
        """The canonical path of a Markdown note outside protected locations."""
        logical = Path(path)
        if not logical.is_absolute():
            return Refused(400, {"error": "The note path must be absolute."})
        real = Path(os.path.realpath(logical, strict=os.path.ALLOW_MISSING))
        if real.suffix.lower() not in MARKDOWN_SUFFIXES:
            return Refused(400, {"error": NOT_A_NOTE})
        access = self._access()
        if access.denied(logical) or access.denied(real):
            return Refused(403, {"error": "That note is in a protected location."})
        return real

    def _access(self) -> SourceAccess:
        return SourceAccess(FileAccessSettings(), self.data_dir, self.home)

    async def _notes(self, state: SessionNotesState) -> SessionNotes:
        notes = await asyncio.to_thread(
            lambda: [
                NoteItem(path=path, name=Path(path).name, exists=Path(path).is_file())
                for path in state.paths
            ]
        )
        return SessionNotes(notes=notes, active_path=state.active_path)

    def _read(self, real: Path) -> NoteContent | Refused:
        data = self._current(real)
        if isinstance(data, Refused):
            return data
        if data is None:
            return Refused(404, {"error": "That note no longer exists."})
        if b"\0" in data:
            return Refused(415, {"error": "That note is not a text file."})
        try:
            text = data.decode()
        except UnicodeDecodeError:
            return Refused(415, {"error": "That note is not UTF-8 text."})
        return NoteContent(text=text, version=note_version(data))

    def _write(
        self, real: Path, data: bytes, base_version: str | None
    ) -> NoteSaved | Refused:
        current = self._current(real)
        if isinstance(current, Refused):
            return current
        version = None if current is None else note_version(current)
        if version != base_version:
            return Refused(
                409, {"error": NOTE_CHANGED, "code": "note_changed", "version": version}
            )
        try:
            write_atomically(real, data)
        except FileNotFoundError:
            return Refused(404, {"error": "The note's folder no longer exists."})
        except OSError:
            return Refused(403, {"error": "That note cannot be saved."})
        return NoteSaved(version=note_version(data))

    def _write_new(self, target: Path, data: bytes) -> None:
        target.parent.mkdir(exist_ok=True)
        descriptor = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)

    def _current(self, real: Path) -> bytes | None | Refused:
        """The note's bytes, None when it is missing, or why it cannot be read."""
        try:
            with regular_file(real) as stream:
                data = stream.read(MAX_NOTE_BYTES + 1)
        except FileNotFoundError:
            return None
        except OSError, ValueError:
            return Refused(403, {"error": "That note cannot be read."})
        if len(data) > MAX_NOTE_BYTES:
            return Refused(413, {"error": "Notes are limited to 2 MiB."})
        return data
