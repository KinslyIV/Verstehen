import json
import os
import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

MAX_PREFS_BYTES = 64 * 1024
MAX_LIBRARY_BYTES = 10 * 1024 * 1024
MAX_DRAWING_BYTES = 25 * 1024 * 1024
MAX_NAME_LENGTH = 120

_DRAWING_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_VALID_TARGETS = frozenset({"lesson", "side-chat", "notes"})


def _atomic_write_json(path: Path, payload: Any, *, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, separators=(",", ":"))
    with NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.stem}-",
        suffix=".tmp",
        delete=False,
    ) as tmp:
        tmp.write(text)
        temp_path = Path(tmp.name)
    if mode is not None:
        os.chmod(temp_path, mode)
    os.replace(temp_path, path)


def _clean_name(raw: Any) -> str:
    if not isinstance(raw, str):
        return "Untitled drawing"
    cleaned = " ".join(raw.split())[:MAX_NAME_LENGTH]
    return cleaned or "Untitled drawing"


def _summary(drawing: dict[str, Any]) -> dict[str, Any]:
    elements = drawing.get("elements")
    active_count = (
        sum(1 for item in elements if isinstance(item, dict) and not item.get("isDeleted"))
        if isinstance(elements, list)
        else 0
    )
    return {
        "id": str(drawing.get("id", "")),
        "name": _clean_name(drawing.get("name")),
        "updatedAt": str(drawing.get("updatedAt", "")),
        "elementCount": active_count,
    }


class PadContentStore:
    """Persists pad preferences, Excalidraw library items, and saved drawings under data_dir."""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.token_path = data_dir / "token.json"
        self.prefs_path = data_dir / "prefs.json"
        self.library_path = data_dir / "library.json"
        self.drawings_dir = data_dir / "drawings"

    def get_or_create_token(self) -> str:
        """Load the persisted pad token or mint and save one on first run."""
        if self.token_path.is_file():
            try:
                raw = json.loads(self.token_path.read_text(encoding="utf-8"))
                token = raw.get("token") if isinstance(raw, dict) else None
                if isinstance(token, str) and len(token) >= 16:
                    return token
            except (OSError, ValueError):
                pass
        return self.save_token(secrets.token_urlsafe(24))

    def save_token(self, token: str) -> str:
        """Atomically persist the pad token with owner-only permissions."""
        _atomic_write_json(self.token_path, {"token": token}, mode=0o600)
        return token

    def _drawing_path(self, drawing_id: str) -> Path | None:
        if not _DRAWING_ID_RE.fullmatch(drawing_id):
            return None
        return self.drawings_dir / f"{drawing_id}.json"

    def get_prefs(self) -> dict[str, Any]:
        if not self.prefs_path.is_file():
            return {"target": "lesson", "appState": {}}
        try:
            raw = json.loads(self.prefs_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"target": "lesson", "appState": {}}
        if not isinstance(raw, dict):
            return {"target": "lesson", "appState": {}}
        target = raw.get("target") if raw.get("target") in _VALID_TARGETS else "lesson"
        app_state = raw.get("appState") if isinstance(raw.get("appState"), dict) else {}
        return {"target": target, "appState": app_state}

    def save_prefs(self, data: dict[str, Any]) -> dict[str, Any]:
        current = self.get_prefs()
        target = data.get("target")
        if target in _VALID_TARGETS:
            current["target"] = target
        app_state = data.get("appState")
        if isinstance(app_state, dict):
            current["appState"] = app_state
        _atomic_write_json(self.prefs_path, current)
        return current

    def get_library(self) -> list[Any]:
        if not self.library_path.is_file():
            return []
        try:
            raw = json.loads(self.library_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return raw if isinstance(raw, list) else []

    def save_library(self, items: list[Any]) -> list[Any]:
        _atomic_write_json(self.library_path, items)
        return items

    def list_drawings(self) -> list[dict[str, Any]]:
        if not self.drawings_dir.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for path in self.drawings_dir.glob("*.json"):
            if not _DRAWING_ID_RE.fullmatch(path.stem):
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(raw, dict):
                raw.setdefault("id", path.stem)
                items.append(_summary(raw))
        items.sort(key=lambda item: item["updatedAt"], reverse=True)
        return items

    def get_drawing(self, drawing_id: str) -> dict[str, Any] | None:
        path = self._drawing_path(drawing_id)
        if path is None or not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        return {
            "id": drawing_id,
            "name": _clean_name(raw.get("name")),
            "updatedAt": str(raw.get("updatedAt", "")),
            "elements": raw.get("elements") if isinstance(raw.get("elements"), list) else [],
            "appState": raw.get("appState") if isinstance(raw.get("appState"), dict) else {},
            "files": raw.get("files") if isinstance(raw.get("files"), dict) else {},
        }

    def create_drawing(
        self,
        name: Any,
        elements: list[Any],
        app_state: dict[str, Any],
        files: dict[str, Any],
    ) -> dict[str, Any]:
        drawing_id = secrets.token_urlsafe(9)
        record = {
            "id": drawing_id,
            "name": _clean_name(name),
            "updatedAt": datetime.now(UTC).isoformat(),
            "elements": elements,
            "appState": app_state,
            "files": files,
        }
        path = self._drawing_path(drawing_id)
        assert path is not None
        _atomic_write_json(path, record)
        return _summary(record)

    def update_drawing(
        self,
        drawing_id: str,
        *,
        name: Any = None,
        elements: list[Any] | None = None,
        app_state: dict[str, Any] | None = None,
        files: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_drawing(drawing_id)
        if existing is None:
            return None
        record = {
            "id": drawing_id,
            "name": _clean_name(name) if name is not None else existing["name"],
            "updatedAt": datetime.now(UTC).isoformat(),
            "elements": elements if elements is not None else existing["elements"],
            "appState": app_state if app_state is not None else existing["appState"],
            "files": files if files is not None else existing["files"],
        }
        path = self._drawing_path(drawing_id)
        assert path is not None
        _atomic_write_json(path, record)
        return _summary(record)

    def delete_drawing(self, drawing_id: str) -> bool:
        path = self._drawing_path(drawing_id)
        if path is None or not path.is_file():
            return False
        try:
            path.unlink()
        except OSError:
            return False
        return True
