"""The notebooks of Code sessions: one record and one saved copy per project file."""

import json
import uuid
from pathlib import Path

from pydantic import Field

from verstehen.store.atomic import atomic_write

from .contract import MAX_CODE_NOTEBOOKS, CamelModel
from .store import Store, timestamp

STORE_VERSION = 1


class TooManyNotebooks(ValueError):
    """The session already has the most notebooks it may keep."""


class CodeNotebook(CamelModel):
    """A project file shown in one Code session; `file` is the copy of its last good revision."""

    id: str
    session_id: str
    folder: str
    path: str
    title: str
    revision: int = Field(ge=1)
    file: str
    warnings: list[str]
    error: str | None
    created_at: str
    updated_at: str


class CodeNotebooks:
    """Records in the plugin's data folder; the copies sit apart from lesson notebooks."""

    def __init__(self, store: Store, data_directory: Path):
        self.store = store
        self.index_file = data_directory / "code-notebooks.json"
        self.copies = data_directory.resolve() / "code-notebooks"
        self.copies.mkdir(parents=True, exist_ok=True)

    def list_all(self) -> list[CodeNotebook]:
        if not self.index_file.exists():
            return []
        index = json.loads(self.index_file.read_text(encoding="utf-8-sig"))
        if index.get("version") != STORE_VERSION:
            raise ValueError("Unsupported notebook store")
        return [CodeNotebook.model_validate(item) for item in index["items"]]

    def list_for(self, session_id: str) -> list[CodeNotebook]:
        """Newest first."""
        records = [item for item in self.list_all() if item.session_id == session_id]
        return sorted(records, key=lambda item: item.created_at, reverse=True)

    def get(self, session_id: str, notebook_id: str) -> CodeNotebook | None:
        for item in self.list_all():
            if item.id == notebook_id and item.session_id == session_id:
                return item
        return None

    def find(self, session_id: str, path: str) -> CodeNotebook | None:
        for item in self.list_all():
            if item.session_id == session_id and item.path == path:
                return item
        return None

    def copy_path(self, record: CodeNotebook) -> Path:
        return self.copies / record.file

    def read_copy(self, record: CodeNotebook) -> str:
        return self.copy_path(record).read_text(encoding="utf-8")

    def save(
        self,
        session_id: str,
        folder: str,
        path: str,
        title: str,
        code: str,
        warnings: list[str],
    ) -> tuple[CodeNotebook, bool]:
        """Commit a copy that passed its check; returns the record and whether it is new."""
        with self.store.writing():
            records = self.list_all()
            previous = next(
                (r for r in records if r.session_id == session_id and r.path == path),
                None,
            )
            if previous is None:
                if (
                    sum(r.session_id == session_id for r in records)
                    >= MAX_CODE_NOTEBOOKS
                ):
                    raise TooManyNotebooks(
                        f"This session already has {MAX_CODE_NOTEBOOKS} notebooks."
                    )
            key = previous.id if previous else uuid.uuid4().hex[:16]
            revision = previous.revision + 1 if previous else 1
            now = timestamp()
            record = CodeNotebook.model_validate(
                {
                    "id": key,
                    "sessionId": session_id,
                    "folder": folder,
                    "path": path,
                    "title": title,
                    "revision": revision,
                    "file": f"{key}-v{revision}.py",
                    "warnings": warnings,
                    "error": None,
                    "createdAt": previous.created_at if previous else now,
                    "updatedAt": now,
                }
            )
            atomic_write(self.copy_path(record), code.encode())
            self.write([record, *[r for r in records if r is not previous]])
            if previous:
                self.copy_path(previous).unlink(missing_ok=True)
            return record, previous is None

    def fail(self, record: CodeNotebook, error: str) -> CodeNotebook:
        """Remember why the last Reload failed; the last good copy stays."""
        with self.store.writing():
            records = self.list_all()
            failed = record.model_copy(
                update={"error": error, "updated_at": timestamp()}
            )
            self.write([failed if r.id == record.id else r for r in records])
            return failed

    def delete_session(self, session_id: str) -> list[CodeNotebook]:
        """Drop a session's records and copies; returns what was removed."""
        with self.store.writing():
            records = self.list_all()
            removed = [r for r in records if r.session_id == session_id]
            if removed:
                self.write([r for r in records if r.session_id != session_id])
            for record in removed:
                self.copy_path(record).unlink(missing_ok=True)
            return removed

    def session_ids(self) -> set[str]:
        return {item.session_id for item in self.list_all()}

    def sweep_orphans(self) -> None:
        """Remove copies no record points at, left by a write that did not finish."""
        with self.store.writing():
            kept = {self.copy_path(item) for item in self.list_all()}
            for path in self.copies.iterdir():
                if path not in kept:
                    path.unlink(missing_ok=True)

    def write(self, records: list[CodeNotebook]) -> None:
        items = [record.model_dump(by_alias=True) for record in records]
        self.store.write_json(
            self.index_file, {"version": STORE_VERSION, "items": items}
        )
