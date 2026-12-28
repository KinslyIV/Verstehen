import json
from hashlib import sha256
from pathlib import Path

from verstehen.lh_transfer.backup import safe_path
from verstehen.lh_transfer.models import FileSnapshot, StalePreview

GRAPH_FILES = (
    "format.json",
    "nodes.jsonl",
    "chains.jsonl",
    "sessions.jsonl",
    "coverage.jsonl",
    "sources.json",
    "source-organization.json",
    "positions.json",
)


def file_hash(path: Path) -> str:
    safe_path(path)
    if not path.exists():
        return "missing"
    digest = sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scan_files(
    local: Path, remote: Path, notes_root: Path, open_notes: list[Path]
) -> FileSnapshot:
    fixed = [
        remote / "settings.json",
        *[remote / "graph" / name for name in GRAPH_FILES],
        *open_notes,
    ]
    patterns = [
        (remote / "chats", "*.json"),
        (remote / "jobs", "*.json"),
        (remote / "core-plugin-data" / "session-notes", "*.md"),
        (notes_root, "learnharness-*.md"),
    ]
    for root in (local, remote):
        fixed.extend(
            [
                root / "prompts" / "system-prompt.md",
                root / "plugins" / "marimo-visualizer" / "data" / "visualizers.json",
            ]
        )
        patterns.append(
            (root / "plugins" / "marimo-visualizer" / "data" / "notebooks", "*.py")
        )
        patterns.extend(
            (root / "prompts" / folder, "*.md")
            for folder in ("shared", "prober", "teacher", "practice")
        )
    patterns.extend(
        (local / "images", f"*.{extension}")
        for extension in ("png", "jpeg", "gif", "webp")
    )
    listings = {}
    for directory, pattern in patterns:
        safe_path(directory)
        names = tuple(str(path) for path in sorted(directory.glob(pattern)))
        listings[json.dumps([str(directory), pattern])] = names
        fixed.extend(Path(name) for name in names)
    return FileSnapshot({str(path): file_hash(path) for path in fixed}, listings)


def check_files(snapshot: FileSnapshot) -> None:
    for key, names in snapshot.listings.items():
        directory, pattern = json.loads(key)
        safe_path(Path(directory))
        if tuple(str(path) for path in sorted(Path(directory).glob(pattern))) != names:
            raise StalePreview(
                "Source or destination files changed. Reload the preview."
            )
    if any(file_hash(Path(path)) != digest for path, digest in snapshot.hashes.items()):
        raise StalePreview("Source or destination files changed. Reload the preview.")
