import asyncio
import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal

from pydantic import BaseModel

from verstehen.session.notes_collection import NotesCollection, real_path
from verstehen.session.results import Refused
from verstehen.store.code_sessions import CodeSessionsStore
from verstehen.store.session_files import (
    AttachedPath,
    InheritedPath,
    SessionFilesStore,
    SessionViewerState,
)
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import FileAccessSettings
from verstehen.teaching.files.access import (
    SourceAccess,
    readable_directory,
    regular_file,
    unlinked,
)
from verstehen.teaching.images import MAX_IMAGE_BYTES

MAX_ATTACHED_PATHS = 64
MAX_OPEN_TABS = 12
MIN_ZOOM = 0.25
MAX_ZOOM = 5.0
PreviewKind = Literal["pdf", "markdown", "code", "image", "unsupported"]
MEGABYTE = 1024 * 1024
PREVIEW_SIZE_LIMITS = {
    "pdf": 64 * MEGABYTE,
    "markdown": 2 * MEGABYTE,
    "code": 2 * MEGABYTE,
    "image": 16 * MEGABYTE,
}
IMAGE_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
}
MARKDOWN_SUFFIXES = {".md", ".markdown"}
CODE_SUFFIXES = {
    ".txt",
    ".tex",
    ".bib",
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".svelte",
    ".html",
    ".css",
    ".scss",
    ".json",
    ".jsonl",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".sh",
    ".bash",
    ".zsh",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".rs",
    ".go",
    ".java",
    ".kt",
    ".rb",
    ".sql",
    ".xml",
    ".csv",
    ".tsv",
    ".r",
    ".jl",
    ".m",
    ".lua",
    ".nix",
    ".diff",
    ".patch",
    ".log",
    ".rst",
}
CODE_NAMES = {"makefile", "dockerfile", ".gitignore", "readme", "license"}
SKIPPED_TREE_DIRECTORIES = {".git", "node_modules", "__pycache__", ".venv"}
TEXT_KINDS = ("markdown", "code")
DOCUMENT_MEDIA_TYPES = {
    "pdf": "application/pdf",
    "markdown": "text/markdown; charset=utf-8",
    "code": "text/plain; charset=utf-8",
}
FILES_UNAVAILABLE = "Session files are only available in the desktop app."
PASTED_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
}


def validate_attached_paths(
    paths: list[str], data_dir: Path, home: Path | None = None
) -> list[AttachedPath] | Refused:
    """Canonicalize and de-duplicate paths that exist and are not protected locations."""
    access = SourceAccess(FileAccessSettings(), data_dir, home or Path.home())
    attachments: dict[Path, AttachedPath] = {}
    for path in paths:
        if not Path(path).is_absolute():
            return Refused(400, {"error": f"Attached path must be absolute: {path}"})
        try:
            real = access.resolve(path)
        except ValueError as error:
            return Refused(400, {"error": str(error)})
        if real.is_dir():
            kind = "folder"
        elif real.is_file():
            kind = "file"
        else:
            return Refused(400, {"error": f"Attached path does not exist: {path}"})
        attachments[real] = AttachedPath(path=str(real), kind=kind)
    if len(attachments) > MAX_ATTACHED_PATHS:
        return Refused(
            400, {"error": f"At most {MAX_ATTACHED_PATHS} paths can be attached."}
        )
    return list(attachments.values())


def preview_kind(path: Path) -> PreviewKind:
    """What the viewer renders a file as, decided by its name alone."""
    name = path.name.lower()
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return "pdf"
    if suffix in MARKDOWN_SUFFIXES:
        return "markdown"
    if suffix in IMAGE_MEDIA_TYPES:
        return "image"
    if suffix in CODE_SUFFIXES or name in CODE_NAMES:
        return "code"
    return "unsupported"


class AttachedItem(BaseModel):
    path: str
    kind: Literal["folder", "file"]
    name: str
    exists: bool
    preview: PreviewKind | None = None


class InheritedItem(AttachedItem):
    folder_id: str
    folder_name: str


class SessionFilesState(BaseModel):
    attachments: list[AttachedItem]
    inherited: list[InheritedItem]
    viewer_state: SessionViewerState
    notes_collection: str | None = None


class TreeEntry(BaseModel):
    name: str
    path: str
    kind: Literal["folder", "file"]
    preview: PreviewKind | None = None
    size: int | None = None


class FileContent(BaseModel):
    data: bytes
    media_type: str
    preview: PreviewKind
    status: int = 200
    headers: dict[str, str] = {}


@dataclass
class FileStream:
    stream: BinaryIO
    size: int
    media_type: str


def byte_range(value: str, size: int) -> tuple[int, int] | None:
    match = re.fullmatch(r"bytes=([0-9]{0,20})-([0-9]{0,20})", value)
    if not match or not size:
        return None
    first, last = match.groups()
    if not first:
        length = int(last or "0")
        return (max(0, size - length), size - 1) if length else None
    start = int(first)
    end = min(int(last), size - 1) if last else size - 1
    return (start, end) if start <= end else None


def attachment_exists(attachment: AttachedPath) -> bool:
    """Whether the stored path still opens as itself: a retargeted symlink does not."""
    path = Path(attachment.path)
    try:
        if attachment.kind == "folder":
            readable_directory(unlinked(path))
            return True
        with regular_file(path):
            return True
    except OSError, ValueError:
        return False


def attached_item(attachment: AttachedPath) -> AttachedItem:
    path = Path(attachment.path)
    return AttachedItem(
        path=attachment.path,
        kind=attachment.kind,
        name=path.name or attachment.path,
        exists=attachment_exists(attachment),
        preview=preview_kind(path) if attachment.kind == "file" else None,
    )


def inherited_item(inherited: InheritedPath) -> InheritedItem:
    return InheritedItem(
        **attached_item(inherited).model_dump(),
        folder_id=inherited.folder_id,
        folder_name=inherited.folder_name,
    )


def check_preview_access(real: Path, attachments: list[AttachedPath]) -> None:
    """Any readable folder or a separate file attachment can grant access."""
    error: OSError = PermissionError()
    for item in attachments:
        root = Path(item.path)
        if item.kind == "file" and real == root:
            return
        if item.kind == "folder" and root in real.parents:
            try:
                readable_directory(unlinked(root))
                return
            except OSError as caught:
                error = caught
    raise error


def is_inside_roots(path: Path, roots: list[AttachedPath]) -> bool:
    """Whether a path is an attached file or lies inside an attached folder, by name only."""
    return any(
        path == Path(root.path)
        or (root.kind == "folder" and path.is_relative_to(root.path))
        for root in roots
    )


def prune_viewer_state(
    state: SessionViewerState, attachments: list[AttachedPath]
) -> SessionViewerState:
    """Drop tabs outside the attachments and repair the active tab."""
    tabs = [tab for tab in state.tabs if is_inside_roots(Path(tab.path), attachments)]
    paths = [tab.path for tab in tabs]
    active = state.active_path
    return state.model_copy(
        update={
            "tabs": tabs,
            "active_path": active if active in paths else (paths[0] if paths else None),
        }
    )


def _tree_entry(
    access: SourceAccess,
    root: Path,
    parent: Path,
    name: str,
    ancestors: list[Path],
) -> TreeEntry | None:
    child = parent / name
    real = real_path(child)
    if (
        name in SKIPPED_TREE_DIRECTORIES
        or access.denied(child)
        or access.denied(real)
        or not real.is_relative_to(root)
    ):
        return None
    if real.is_dir():
        if any(ancestor.is_relative_to(real) for ancestor in ancestors):
            return None
        return TreeEntry(name=name, path=str(child), kind="folder")
    if real.is_file():
        return TreeEntry(
            name=name,
            path=str(child),
            kind="file",
            preview=preview_kind(child),
            size=real.stat().st_size,
        )
    return None


def list_attached_tree(
    access: SourceAccess,
    attachments: list[AttachedPath],
    root: str,
    rel: str,
    not_attached_error: str,
) -> list[TreeEntry] | Refused:
    """List one directory level of an attached folder, hiding protected and escaping entries."""
    if not any(item.kind == "folder" and item.path == root for item in attachments):
        return Refused(403, {"error": not_attached_error})
    relative = Path(rel)
    if relative.is_absolute() or ".." in relative.parts:
        return Refused(400, {"error": "The folder path must stay inside the root."})
    root_path = Path(root)
    logical = root_path / relative
    if access.denied(root_path) or access.denied(logical):
        return Refused(403, {"error": "That folder is not available."})
    try:
        ancestors = [readable_directory(unlinked(root_path))]
        for count in range(1, len(relative.parts) + 1):
            segment = real_path(root_path.joinpath(*relative.parts[:count]))
            if not segment.is_relative_to(root_path) or any(
                earlier.is_relative_to(segment) for earlier in ancestors
            ):
                return Refused(403, {"error": "That folder is not available."})
            ancestors.append(segment)
        target = ancestors[-1]
        if access.denied(target):
            return Refused(403, {"error": "That folder is not available."})
        with os.scandir(target) as scanner:
            names = [item.name for item in scanner]
    except FileNotFoundError, NotADirectoryError:
        return Refused(404, {"error": "That folder does not exist."})
    except OSError, ValueError:
        return Refused(403, {"error": "That folder cannot be read."})
    entries = [
        entry
        for name in names
        if (entry := _tree_entry(access, root_path, logical, name, ancestors))
    ]
    return sorted(
        entries, key=lambda entry: (entry.kind != "folder", entry.name.lower())
    )


def read_attached_content(
    access: SourceAccess,
    attachments: list[AttachedPath],
    path: str,
    range_header: str | None,
    not_attached_error: str,
) -> FileContent | FileStream | Refused:
    """Read an attached file or byte range, preserving access and preview restrictions."""
    if not Path(path).is_absolute():
        return Refused(400, {"error": "The file path must be absolute."})
    real = real_path(path)
    if access.denied(Path(path)) or access.denied(real):
        return Refused(403, {"error": "That file is a protected location."})
    if not is_inside_roots(real, attachments):
        return Refused(403, {"error": not_attached_error})
    kind = preview_kind(real)
    if kind == "unsupported":
        return Refused(415, {"error": "Preview not supported for this file type."})
    limit = PREVIEW_SIZE_LIMITS[kind]
    media_type = (
        IMAGE_MEDIA_TYPES[real.suffix.lower()]
        if kind == "image"
        else DOCUMENT_MEDIA_TYPES[kind]
    )
    data: bytes | None = None
    try:
        check_preview_access(real, attachments)
        with regular_file(real) as stream:
            size = os.fstat(stream.fileno()).st_size
            if size > limit:
                return Refused(
                    413,
                    {"error": f"That file is larger than {limit // MEGABYTE} MiB."},
                )
            if kind in TEXT_KINDS:
                data = stream.read(limit + 1)
                if len(data) > limit:
                    return Refused(
                        413,
                        {"error": f"That file is larger than {limit // MEGABYTE} MiB."},
                    )
                if b"\0" in data:
                    return Refused(
                        415, {"error": "Preview not supported for binary files."}
                    )
            if range_header is not None:
                selected = byte_range(range_header, size)
                if selected is None:
                    return FileContent(
                        data=b"",
                        media_type=media_type,
                        preview=kind,
                        status=416,
                        headers={"Content-Range": f"bytes */{size}"},
                    )
                start, end = selected
                stream.seek(start)
                return FileContent(
                    data=stream.read(end - start + 1),
                    media_type=media_type,
                    preview=kind,
                    status=206,
                    headers={"Content-Range": f"bytes {start}-{end}/{size}"},
                )
            if kind == "pdf":
                return FileStream(
                    os.fdopen(os.dup(stream.fileno()), "rb"), size, media_type
                )
            if data is None:
                data = stream.read(limit + 1)
    except FileNotFoundError:
        return Refused(404, {"error": "That file no longer exists."})
    except OSError, ValueError:
        return Refused(403, {"error": "That file cannot be read."})
    if len(data) > limit:
        return Refused(
            413, {"error": f"That file is larger than {limit // MEGABYTE} MiB."}
        )
    return FileContent(data=data, media_type=media_type, preview=kind)


def reveal_attached_folder(
    access: SourceAccess,
    attachments: list[AttachedPath],
    path: str,
    not_attached_error: str,
) -> Path | Refused:
    """The directory to open in the file manager for a path inside `attachments`."""
    if not Path(path).is_absolute():
        return Refused(400, {"error": "The path must be absolute."})
    real = real_path(path)
    if access.denied(Path(path)) or access.denied(real):
        return Refused(403, {"error": "That path is in a protected location."})
    if not is_inside_roots(real, attachments):
        return Refused(403, {"error": not_attached_error})
    is_folder_root = any(
        item.kind == "folder" and real == Path(item.path) for item in attachments
    )
    try:
        if not is_folder_root:
            check_preview_access(real, attachments)
        if real.is_dir():
            return readable_directory(unlinked(real))
        with regular_file(real):
            return real.parent
    except FileNotFoundError:
        return Refused(404, {"error": "That path no longer exists."})
    except OSError, ValueError:
        return Refused(403, {"error": "That path cannot be opened."})


class SessionFilesService:
    """Attach folders and files to a session and serve them, confined to the attached roots."""

    def __init__(
        self,
        sessions_store: SessionsStore,
        session_files_store: SessionFilesStore,
        data_dir: Path,
        home: Path | None = None,
        code_sessions_store: CodeSessionsStore | None = None,
        notes_collection: NotesCollection | None = None,
    ):
        self.notes_collection = notes_collection
        self.sessions_store = sessions_store
        self.session_files_store = session_files_store
        self.data_dir = data_dir
        self.home = home or Path.home()
        self.code_sessions_store = code_sessions_store
        self._locks: dict[str, asyncio.Lock] = {}

    def _session_lock(self, session_id: str) -> asyncio.Lock:
        return self._locks.setdefault(session_id, asyncio.Lock())

    async def get(self, session_id: str) -> SessionFilesState | Refused:
        refused = await self._check_session(session_id)
        if refused:
            return refused
        return await self._state(session_id)

    async def attach(
        self, session_id: str, paths: list[str]
    ) -> SessionFilesState | Refused:
        refused = await self._check_session(session_id)
        if refused:
            return refused
        validated = await asyncio.to_thread(
            validate_attached_paths, paths, self.data_dir, self.home
        )
        if isinstance(validated, Refused):
            return validated
        async with self._session_lock(session_id):
            merged = {item.path: item for item in await self._attachments(session_id)}
            merged.update({item.path: item for item in validated})
            if len(merged) > MAX_ATTACHED_PATHS:
                return Refused(
                    400,
                    {"error": f"At most {MAX_ATTACHED_PATHS} paths can be attached."},
                )
            return await self._save_attachments(session_id, list(merged.values()))

    async def detach(self, session_id: str, path: str) -> SessionFilesState | Refused:
        """Unlink one root and close tabs that lose their root; the disk is never touched."""
        refused = await self._check_session(session_id)
        if refused:
            return refused
        async with self._session_lock(session_id):
            kept = [
                item
                for item in await self._attachments(session_id)
                if item.path != path
            ]
            saved = await self._save_attachments(session_id, kept)
            if isinstance(saved, Refused):
                return saved
            record = await self.session_files_store.get(session_id)
            roots = await self.session_files_store.roots(session_id)
            if record:
                remaining = prune_viewer_state(record.viewer_state, roots)
                if remaining != record.viewer_state:
                    await self.session_files_store.save_viewer_state(
                        session_id, remaining
                    )
            return await self._state(session_id)

    async def list_tree(
        self, session_id: str, root: str, rel: str = ""
    ) -> list[TreeEntry] | Refused:
        """List one directory level of an attached folder, hiding protected and escaping entries."""
        refused = await self._check_session(session_id)
        if refused:
            return refused
        roots = await self.session_files_store.roots(session_id)
        if self.notes_collection is not None:
            collection = str(await self.notes_collection.root())
            roots = [*roots, AttachedPath(path=collection, kind="folder")]
        return await asyncio.to_thread(self._list_tree, roots, root, rel)

    async def note_folder_roots(self, session_id: str) -> list[Path] | Refused:
        """Folders Notes may create entries in: the session's folder roots and the collection."""
        refused = await self._check_session(session_id)
        if refused:
            return refused
        roots = [
            Path(root.path)
            for root in await self.session_files_store.roots(session_id)
            if root.kind == "folder"
        ]
        if self.notes_collection is not None:
            roots.append(await self.notes_collection.root())
        return roots

    async def read_content(
        self, session_id: str, path: str, range_header: str | None = None
    ) -> FileContent | FileStream | Refused:
        """Read an attached file or byte range, preserving access and preview restrictions."""
        refused = await self._check_session(session_id)
        if refused:
            return refused
        roots = await self.session_files_store.roots(session_id)
        return await asyncio.to_thread(self._read_content, roots, path, range_header)

    async def read_pasted_image(self, path: str) -> FileContent | Refused:
        """Read an image file whose path the learner pasted, wherever it is on the laptop."""
        return await asyncio.to_thread(self._read_pasted_image, path)

    async def save_viewer_state(
        self, session_id: str, state: SessionViewerState
    ) -> SessionFilesState | Refused:
        refused = await self._check_session(session_id)
        if refused:
            return refused
        invalid = invalid_viewer_state(state)
        if invalid:
            return Refused(400, {"error": invalid})
        async with self._session_lock(session_id):
            roots = await self.session_files_store.roots(session_id)
            await self.session_files_store.save_viewer_state(
                session_id, prune_viewer_state(state, roots)
            )
            return await self._state(session_id)

    def _access(self) -> SourceAccess:
        return SourceAccess(FileAccessSettings(), self.data_dir, self.home)

    def _list_tree(
        self, attachments: list[AttachedPath], root: str, rel: str
    ) -> list[TreeEntry] | Refused:
        return list_attached_tree(
            self._access(),
            attachments,
            root,
            rel,
            "That folder is not attached to this session.",
        )

    def _read_content(
        self, attachments: list[AttachedPath], path: str, range_header: str | None
    ) -> FileContent | FileStream | Refused:
        return read_attached_content(
            self._access(),
            attachments,
            path,
            range_header,
            "That file is not attached to this session.",
        )

    def _read_pasted_image(self, path: str) -> FileContent | Refused:
        if not Path(path).is_absolute():
            return Refused(400, {"error": "The image path must be absolute."})
        real = real_path(path)
        access = self._access()
        if access.denied(Path(path)) or access.denied(real):
            return Refused(403, {"error": "That image is in a protected location."})
        media_type = PASTED_IMAGE_TYPES.get(real.suffix.lower())
        if media_type is None:
            return Refused(
                415, {"error": "That file is not a PNG, JPEG, GIF, WebP or BMP image."}
            )
        try:
            with regular_file(real) as stream:
                data = stream.read(MAX_IMAGE_BYTES + 1)
        except FileNotFoundError:
            return Refused(404, {"error": "That image does not exist."})
        except OSError, ValueError:
            return Refused(403, {"error": "That image cannot be read."})
        if len(data) > MAX_IMAGE_BYTES:
            return Refused(413, {"error": "That image is larger than 25 MB."})
        return FileContent(data=data, media_type=media_type, preview="image")

    async def _check_session(self, session_id: str) -> Refused | None:
        session = await self.sessions_store.get(session_id)
        if session is None:
            return Refused(404, {"error": "Session not found."})
        if (
            session.kind == "code"
            and self.code_sessions_store is not None
            and await self.code_sessions_store.get(session_id) is None
        ):
            return Refused(
                409,
                {
                    "error": "This Code session's terminals run on another device",
                    "code": "code_session_not_local",
                },
            )
        return None

    async def _attachments(self, session_id: str) -> list[AttachedPath]:
        record = await self.session_files_store.get(session_id)
        return record.attachments if record else []

    async def _save_attachments(
        self, session_id: str, attachments: list[AttachedPath]
    ) -> SessionFilesState | Refused:
        if not await self.session_files_store.save_attachments(session_id, attachments):
            return Refused(404, {"error": "Session not found."})
        return await self._state(session_id)

    async def _state(self, session_id: str) -> SessionFilesState:
        record = await self.session_files_store.get(session_id)
        attachments = record.attachments if record else []
        inherited = await self.session_files_store.inherited(session_id)
        items, inherited_items = await asyncio.to_thread(
            lambda: (
                [attached_item(item) for item in attachments],
                [inherited_item(item) for item in inherited],
            )
        )
        viewer_state = record.viewer_state if record else SessionViewerState()
        roots = [*attachments, *inherited]
        return SessionFilesState(
            attachments=items,
            inherited=inherited_items,
            viewer_state=prune_viewer_state(viewer_state, roots),
            notes_collection=(
                str(await self.notes_collection.root())
                if self.notes_collection
                else None
            ),
        )


def invalid_viewer_state(state: SessionViewerState) -> str | None:
    """The reason a viewer state cannot be saved, or None when it is valid."""
    paths = [tab.path for tab in state.tabs]
    if len(paths) > MAX_OPEN_TABS:
        return f"At most {MAX_OPEN_TABS} files can be open."
    if not all(paths) or len(set(paths)) != len(paths):
        return "Open files need unique, non-empty paths."
    if state.active_path is not None and state.active_path not in paths:
        return "The active file must be an open file."
    for tab in state.tabs:
        if tab.page is not None and tab.page < 1:
            return "The page must be at least 1."
        if tab.zoom is not None and not (
            math.isfinite(tab.zoom) and MIN_ZOOM <= tab.zoom <= MAX_ZOOM
        ):
            return f"The zoom must be between {MIN_ZOOM} and {MAX_ZOOM}."
        if tab.scroll_top is not None and not (
            math.isfinite(tab.scroll_top) and tab.scroll_top >= 0
        ):
            return "The scroll position must not be negative."
    return None
