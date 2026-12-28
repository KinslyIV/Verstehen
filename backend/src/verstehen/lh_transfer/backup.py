import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from verstehen.store.atomic import atomic_write


class FileChanges:
    """A validated write set with a durable before-image and reversible file writes."""

    def __init__(self):
        self.writes: dict[Path, bytes | None] = {}
        self.previous: dict[Path, bytes | None] = {}
        self.expected: dict[Path, bytes | None] = {}
        self.applied: list[Path] = []
        self.backup_path: Path | None = None

    def put(self, path: Path, data: bytes | None) -> None:
        safe_path(path)
        if path not in self.expected:
            self.expected[path] = path.read_bytes() if path.exists() else None
        self.writes[path] = data

    def backup(self, root: Path) -> Path:
        self.check_unchanged()
        directory = (
            root
            / f"learnharness-transfer-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S')}-{uuid4().hex[:8]}"
        )
        directory.mkdir(parents=True)
        self.backup_path = directory
        manifest = {}
        for number, path in enumerate(self.writes):
            safe_path(path)
            old = path.read_bytes() if path.exists() else None
            self.previous[path] = old
            name = str(number)
            manifest[str(path)] = name if old is not None else None
            if old is not None:
                (directory / name).write_bytes(old)
        (directory / "manifest.json").write_text(json.dumps(manifest, indent=2))
        return directory

    def check_unchanged(self) -> None:
        for path, expected in self.expected.items():
            safe_path(path)
            current = path.read_bytes() if path.exists() else None
            if current != expected:
                raise ValueError("Destination files changed. Reload the preview.")

    def apply(self) -> None:
        self.check_unchanged()
        for path, data in self.writes.items():
            safe_path(path)
            before = path.read_bytes() if path.exists() else None
            try:
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    atomic_write(path, data)
            except BaseException:
                after = path.read_bytes() if path.exists() else None
                if after != before:
                    self.applied.append(path)
                raise
            else:
                if data != before:
                    self.applied.append(path)

    def restore(self) -> None:
        failures = []
        pending = []
        for path in reversed(self.applied):
            try:
                safe_path(path)
                data = self.previous[path]
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    atomic_write(path, data)
            except Exception as error:
                failures.append(f"{path}: {error}")
                pending.append(path)
        self.applied = list(reversed(pending))
        if failures:
            raise OSError(
                f"Could not restore files: {'; '.join(failures)}. Backup: {self.backup_path}"
            )


def safe_path(path: Path) -> None:
    for part in (path, *path.parents):
        if part.is_symlink():
            raise ValueError(
                f"Symbolic links are not allowed in transfer paths: {part}"
            )
