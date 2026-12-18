from typing import Protocol


class FolderPicker(Protocol):
    """Open the native project-folder dialog and return the chosen path, or None on cancel."""

    async def __call__(self) -> str | None: ...


class StaticFolderPicker:
    """A fixed-response folder picker for browser-only verify flows and tests."""

    def __init__(self, path: str | None) -> None:
        self._path = path or None

    async def __call__(self) -> str | None:
        return self._path


class FilePicker(Protocol):
    """Open the native multi-file dialog and return the chosen paths; empty on cancel."""

    async def __call__(self) -> list[str]: ...


class StaticFilePicker:
    """A fixed-response file picker for browser-only verify flows and tests."""

    def __init__(self, paths: list[str]) -> None:
        self._paths = paths

    async def __call__(self) -> list[str]:
        return list(self._paths)


class NotePicker(Protocol):
    """Native dialogs for notes: choose or name a note, or show the notes folder."""

    async def open(self) -> str | None: ...

    async def create(self) -> str | None: ...

    async def show_folder(self, path: str) -> None: ...


class StaticNotePicker:
    """A fixed-response note picker for browser-only verify flows and tests."""

    def __init__(self, path: str | None) -> None:
        self._path = path or None
        self.shown_folders: list[str] = []

    async def open(self) -> str | None:
        return self._path

    async def create(self) -> str | None:
        return self._path

    async def show_folder(self, path: str) -> None:
        self.shown_folders.append(path)
