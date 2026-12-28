"""The settings file, the visualizer index and one immutable notebook file per revision."""

import fcntl
import json
import logging
import re
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator

from verstehen.store.atomic import atomic_write

from .contract import (
    ROUTE_SLUG,
    CamelModel,
    PluginSettings,
    Preferences,
    package_list,
    visualizer_id,
)

logger = logging.getLogger(__name__)
STORE_VERSION = 1


class VisualizerRecord(CamelModel):
    """The head revision of one visualizer, owned by the chat that created it."""

    id: str
    revision: int = Field(ge=1)
    slug: str
    title: str
    summary: str
    session_id: str | None
    packages: list[str]
    file: str
    route_slug: str
    created_at: str
    updated_at: str
    fork_of: dict | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def safe_names(self) -> Self:
        visualizer_id(self.id)
        package_list(self.packages)
        route = f"{self.slug}-{self.id}-v{self.revision}"
        if (
            not ROUTE_SLUG.fullmatch(self.route_slug)
            or self.route_slug != route
            or self.file != f"{route}.py"
        ):
            raise ValueError("Invalid visualizer record or unsafe notebook path")
        return self


class Draft(CamelModel):
    """What one revision of a visualizer is saved from."""

    title: str
    summary: str
    code: str
    packages: list[str]


def slugify(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:36] or "visualizer"


def timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Store:
    """Reads and writes under the plugin's data folder; a file lock serializes writers."""

    def __init__(self, data_directory: Path):
        self.settings_file = data_directory / "settings.json"
        self.index_file = data_directory / "visualizers.json"
        self.lock_file = data_directory / ".visualizers.lock"
        self.notebooks = data_directory.resolve() / "notebooks"
        self.notebooks.mkdir(parents=True, exist_ok=True)
        self.check_directory()

    @contextmanager
    def writing(self) -> Iterator[None]:
        with self.lock_file.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def check_directory(self) -> None:
        if self.notebooks.is_symlink() or not self.notebooks.is_dir():
            raise ValueError("Unsafe notebooks directory")

    def notebook_path(self, file: str) -> Path:
        self.check_directory()
        path = self.notebooks / file
        if (
            not file.endswith(".py")
            or not ROUTE_SLUG.fullmatch(file.removesuffix(".py"))
            or path.is_symlink()
        ):
            raise ValueError("Unsafe notebook path")
        return path

    def load_settings(self) -> PluginSettings:
        if not self.settings_file.exists():
            return PluginSettings()
        raw = json.loads(self.settings_file.read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict) or not {"version", "revision"} <= raw.keys():
            raise ValueError("Invalid or unsupported visualizer settings")
        return PluginSettings.model_validate(raw)

    def save_settings(self, patch: object) -> PluginSettings:
        if not isinstance(patch, dict):
            raise ValueError("Settings patch must be an object.")
        changes = Preferences.model_validate(patch).model_dump(
            by_alias=True, exclude_unset=True
        )
        with self.writing():
            previous = self.load_settings()
            merged = previous.model_dump(by_alias=True) | changes
            settings = PluginSettings.model_validate(
                merged | {"revision": previous.revision + 1}
            )
            self.write_json(self.settings_file, settings.model_dump(by_alias=True))
        return settings

    def write_json(self, file: Path, value: object) -> None:
        atomic_write(file, json.dumps(value, indent=2).encode())

    def list_visualizers(self) -> list[VisualizerRecord]:
        if not self.index_file.exists():
            return []
        index = json.loads(self.index_file.read_text(encoding="utf-8-sig"))
        if (
            not isinstance(index, dict)
            or index.get("version") != STORE_VERSION
            or not isinstance(index.get("items"), list)
        ):
            raise ValueError("Invalid or unsupported visualizer store")
        records = [VisualizerRecord.model_validate(item) for item in index["items"]]
        if len({record.id for record in records}) != len(records):
            raise ValueError("Invalid visualizer record or unsafe notebook path")
        return records

    def write_index(self, records: list[VisualizerRecord]) -> None:
        items = [record.model_dump(by_alias=True) for record in records]
        self.write_json(self.index_file, {"version": STORE_VERSION, "items": items})

    def get_visualizer(self, key: str) -> VisualizerRecord:
        visualizer_id(key)
        for record in self.list_visualizers():
            if record.id == key:
                return record
        raise ValueError(f"Visualizer not found: {key}")

    def read_code(self, file: str) -> str:
        return self.notebook_path(file).read_bytes().decode()

    def read_revision(self, key: str, revision: int) -> dict[str, str | int]:
        """One committed revision's source, never labeled with the head's title or packages."""
        record = self.get_visualizer(key)
        if not 1 <= revision <= record.revision:
            raise ValueError("Invalid or uncommitted notebook revision")
        route = f"{record.slug}-{key}-v{revision}"
        file = f"{route}.py"
        try:
            code = self.read_code(file)
        except FileNotFoundError:
            raise ValueError("Notebook revision is no longer available") from None
        return {
            "id": key,
            "revision": revision,
            "routeSlug": route,
            "file": file,
            "code": code,
        }

    def create_visualizer(
        self, draft: Draft, session_id: str | None
    ) -> VisualizerRecord:
        key = uuid.uuid4().hex[:16]
        with self.writing():
            return self.persist(
                self.list_visualizers(),
                draft,
                key=key,
                slug=slugify(draft.title),
                revision=1,
                session_id=session_id,
                created_at=timestamp(),
            )

    def update_visualizer(
        self, key: str, draft: Draft, expected_revision: int
    ) -> VisualizerRecord:
        with self.writing():
            previous = self.get_visualizer(key)
            self.check_base(previous, expected_revision)
            return self.persist(
                [item for item in self.list_visualizers() if item.id != key],
                draft,
                key=key,
                slug=previous.slug,
                revision=previous.revision + 1,
                session_id=previous.session_id,
                created_at=previous.created_at,
                fork_of=previous.fork_of,
            )

    def check_base(self, current: VisualizerRecord, expected: int) -> None:
        if expected != current.revision:
            raise ValueError(
                f"Visualizer changed: expected revision {expected}, found "
                f"{current.revision}. Read the latest revision and retry."
            )

    def persist(
        self,
        others: list[VisualizerRecord],
        draft: Draft,
        *,
        key: str,
        slug: str,
        revision: int,
        session_id: str | None,
        created_at: str,
        fork_of: dict | None = None,
    ) -> VisualizerRecord:
        route = f"{slug}-{key}-v{revision}"
        record = VisualizerRecord.model_validate(
            {
                "id": key,
                "revision": revision,
                "slug": slug,
                "title": draft.title,
                "summary": draft.summary,
                "sessionId": session_id,
                "packages": package_list(draft.packages),
                "file": f"{route}.py",
                "routeSlug": route,
                "createdAt": created_at,
                "updatedAt": timestamp(),
                "forkOf": fork_of,
            }
        )
        file = self.notebook_path(record.file)
        # Only the index commits a revision, so a crashed write leaves a replaceable orphan.
        atomic_write(file, draft.code.removeprefix("\ufeff").encode())
        try:
            self.write_index([record, *others])
        except OSError:
            file.unlink(missing_ok=True)
            raise
        return record

    def delete_visualizer(self, key: str, expected_revision: int) -> int:
        """Drop the record and every revision file; returns how many files stayed behind."""
        with self.writing():
            record = self.get_visualizer(key)
            self.check_base(record, expected_revision)
            self.check_directory()
            own = re.compile(rf"{re.escape(f'{record.slug}-{key}-v')}[1-9]\d*\.py")
            paths = [
                self.notebook_path(path.name)
                for path in self.notebooks.iterdir()
                if own.fullmatch(path.name)
            ]
            self.write_index(
                [item for item in self.list_visualizers() if item.id != key]
            )
            errors = 0
            for path in paths:
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    errors += 1
                    logger.warning("Could not remove %s", path, exc_info=True)
            return errors

    def prune_revisions(self, keep: int) -> dict[str, int]:
        """Remove revisions older than the newest `keep`; only call with no notebook sessions."""
        if keep < 1:
            raise ValueError("Keep at least one revision")
        with self.writing():
            heads = {record.id: record for record in self.list_visualizers()}
            removed = retained = errors = 0
            self.check_directory()
            for path in list(self.notebooks.iterdir()):
                match = re.fullmatch(r"(.+)-([a-f0-9]{16})-v([1-9]\d*)\.py", path.name)
                head = heads.get(match[2]) if match else None
                if not match or not head or head.slug != match[1]:
                    continue
                if head.revision - keep < int(match[3]) <= head.revision:
                    retained += 1
                    continue
                try:
                    self.notebook_path(path.name).unlink()
                    removed += 1
                except OSError, ValueError:
                    errors += 1
            return {"removed": removed, "retained": retained, "errors": errors}
