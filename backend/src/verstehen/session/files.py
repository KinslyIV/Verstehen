import asyncio
import math
import os
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from verstehen.session.results import Refused
from verstehen.store.session_files import (
    AttachedPath,
    SessionFilesStore,
    SessionViewerState,
)
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import FileAccessSettings
from verstehen.teaching.files.access import SourceAccess, regular_file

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


class SessionFilesState(BaseModel):
    attachments: list[AttachedItem]
    viewer_state: SessionViewerState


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


def real_path(path: str | Path) -> Path:
    return Path(os.path.realpath(path))


def attached_item(attachment: AttachedPath) -> AttachedItem:
    path = Path(attachment.path)
    return AttachedItem(
        path=attachment.path,
        kind=attachment.kind,
        name=path.name or attachment.path,
        exists=path.exists(),
        preview=preview_kind(path) if attachment.kind == "file" else None,
    )


def is_inside_roots(path: Path, roots: list[AttachedPath]) -> bool:
    """Whether a real path is an attached file or lies inside an attached folder."""
    for root in roots:
        real_root = real_path(root.path)
        if path == real_root or (
            root.kind == "folder" and path.is_relative_to(real_root)
        ):
            return True
    return False


class SessionFilesService:
    """Attach folders and files to a session and serve them, confined to the attached roots."""

    def __init__(
        self,
        sessions_store: SessionsStore,
        session_files_store: SessionFilesStore,
        data_dir: Path,
        home: Path | None = None,
    ):
        self.sessions_store = sessions_store
        self.session_files_store = session_files_store
        self.data_dir = data_dir
        self.home = home or Path.home()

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
        merged = {item.path: item for item in await self._attachments(session_id)}
        merged.update({item.path: item for item in validated})
        if len(merged) > MAX_ATTACHED_PATHS:
            return Refused(
                400, {"error": f"At most {MAX_ATTACHED_PATHS} paths can be attached."}
            )
        return await self._save_attachments(session_id, list(merged.values()))

    async def detach(self, session_id: str, path: str) -> SessionFilesState | Refused:
        """Unlink one root and close tabs that lose their root; the disk is never touched."""
        refused = await self._check_session(session_id)
        if refused:
            return refused
        canonical = str(real_path(path))
        kept = [
            item
            for item in await self._attachments(session_id)
            if item.path not in (path, canonical)
        ]
        saved = await self._save_attachments(session_id, kept)
        if isinstance(saved, Refused):
            return saved
        viewer_state = saved.viewer_state
        tabs = await asyncio.to_thread(
            lambda: [
                tab
                for tab in viewer_state.tabs
                if is_inside_roots(real_path(tab.path), kept)
            ]
        )
        if len(tabs) == len(viewer_state.tabs):
            return saved
        paths = [tab.path for tab in tabs]
        active = viewer_state.active_path
        remaining = viewer_state.model_copy(
            update={
                "tabs": tabs,
                "active_path": active
                if active in paths
                else (paths[0] if paths else None),
            }
        )
        await self.session_files_store.save_viewer_state(session_id, remaining)
        return await self._state(session_id)

    async def list_tree(
        self, session_id: str, root: str, rel: str = ""
    ) -> list[TreeEntry] | Refused:
        """List one directory level of an attached folder, hiding protected and escaping entries."""
        refused = await self._check_session(session_id)
        if refused:
            return refused
        attachments = await self._attachments(session_id)
        return await asyncio.to_thread(self._list_tree, attachments, root, rel)

    async def read_content(self, session_id: str, path: str) -> FileContent | Refused:
        """Read an attached file whole, refusing protected, unsupported, binary, or oversized ones."""
        refused = await self._check_session(session_id)
        if refused:
            return refused
        attachments = await self._attachments(session_id)
        return await asyncio.to_thread(self._read_content, attachments, path)

    async def save_viewer_state(
        self, session_id: str, state: SessionViewerState
    ) -> SessionFilesState | Refused:
        refused = await self._check_session(session_id)
        if refused:
            return refused
        invalid = invalid_viewer_state(state)
        if invalid:
            return Refused(400, {"error": invalid})
        await self.session_files_store.save_viewer_state(session_id, state)
        return await self._state(session_id)

    def _access(self) -> SourceAccess:
        return SourceAccess(FileAccessSettings(), self.data_dir, self.home)

    def _list_tree(
        self, attachments: list[AttachedPath], root: str, rel: str
    ) -> list[TreeEntry] | Refused:
        real_root = real_path(root)
        if not any(
            item.kind == "folder" and real_path(item.path) == real_root
            for item in attachments
        ):
            return Refused(
                403, {"error": "That folder is not attached to this session."}
            )
        if Path(rel).is_absolute() or ".." in Path(rel).parts:
            return Refused(400, {"error": "The folder path must stay inside the root."})
        access = self._access()
        target = real_path(real_root / rel)
        if not target.is_relative_to(real_root) or access.denied(target):
            return Refused(403, {"error": "That folder is not available."})
        if not target.is_dir():
            return Refused(404, {"error": "That folder does not exist."})
        try:
            children = list(target.iterdir())
        except OSError:
            return Refused(403, {"error": "That folder cannot be read."})
        entries = [
            entry
            for child in children
            if (entry := self._tree_entry(access, real_root, target, child))
        ]
        return sorted(
            entries, key=lambda entry: (entry.kind != "folder", entry.name.lower())
        )

    def _tree_entry(
        self, access: SourceAccess, real_root: Path, parent: Path, child: Path
    ) -> TreeEntry | None:
        real = real_path(child)
        if (
            child.name in SKIPPED_TREE_DIRECTORIES
            or access.denied(child)
            or access.denied(real)
            or not real.is_relative_to(real_root)
        ):
            return None
        path = str(parent / child.name)
        if real.is_dir():
            return TreeEntry(name=child.name, path=path, kind="folder")
        if real.is_file():
            return TreeEntry(
                name=child.name,
                path=path,
                kind="file",
                preview=preview_kind(child),
                size=real.stat().st_size,
            )
        return None

    def _read_content(
        self, attachments: list[AttachedPath], path: str
    ) -> FileContent | Refused:
        if not Path(path).is_absolute():
            return Refused(400, {"error": "The file path must be absolute."})
        real = real_path(path)
        access = self._access()
        if access.denied(Path(path)) or access.denied(real):
            return Refused(403, {"error": "That file is a protected location."})
        if not is_inside_roots(real, attachments):
            return Refused(403, {"error": "That file is not attached to this session."})
        kind = preview_kind(real)
        if kind == "unsupported":
            return Refused(415, {"error": "Preview not supported for this file type."})
        limit = PREVIEW_SIZE_LIMITS[kind]
        try:
            with regular_file(real) as stream:
                data = stream.read(limit + 1)
        except FileNotFoundError:
            return Refused(404, {"error": "That file no longer exists."})
        except OSError, ValueError:
            return Refused(403, {"error": "That file cannot be read."})
        if len(data) > limit:
            return Refused(
                413, {"error": f"That file is larger than {limit // MEGABYTE} MiB."}
            )
        if kind in TEXT_KINDS and b"\0" in data:
            return Refused(415, {"error": "Preview not supported for binary files."})
        media_type = (
            IMAGE_MEDIA_TYPES[real.suffix.lower()]
            if kind == "image"
            else DOCUMENT_MEDIA_TYPES[kind]
        )
        return FileContent(data=data, media_type=media_type, preview=kind)

    async def _check_session(self, session_id: str) -> Refused | None:
        session = await self.sessions_store.get(session_id)
        if session is None:
            return Refused(404, {"error": "Session not found."})
        if session.kind == "code":
            return Refused(400, {"error": "Code sessions do not have attached files."})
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
        items = await asyncio.to_thread(
            lambda: [attached_item(item) for item in attachments]
        )
        return SessionFilesState(
            attachments=items,
            viewer_state=record.viewer_state if record else SessionViewerState(),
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
