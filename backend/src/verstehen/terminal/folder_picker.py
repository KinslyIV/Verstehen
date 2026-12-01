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
