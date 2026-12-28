from pathlib import Path
from typing import TYPE_CHECKING

from verstehen.lh_transfer.backup import FileChanges, safe_path

if TYPE_CHECKING:
    from verstehen.lh_transfer.models import PreparedTransfer, SessionTransfer


def joined_notes(paths: list[str]) -> str | None:
    notes = []
    for value in paths:
        path = Path(value)
        safe_path(path)
        if path.is_file() and path.suffix.lower() == ".md":
            notes.append((path.name, path.read_text()))
    if not notes:
        return None
    if len(notes) == 1:
        return notes[0][1]
    return "\n\n".join(f"# {name}\n\n{text}" for name, text in notes)


def planned_text(changes: FileChanges, path: Path) -> str | None:
    """A note as this transfer will leave it, so far."""
    safe_path(path)
    if path in changes.writes:
        data = changes.writes[path]
        return None if data is None else data.decode()
    return path.read_text() if path.exists() else None


def plan_note(
    changes: FileChanges,
    path: Path,
    text: str,
    title: str,
    *,
    importing: bool,
    warnings: list[str],
) -> Path:
    old = planned_text(changes, path)
    if old is not None and not text.startswith(old):
        if old.startswith(text):
            return path
        warnings.append(
            f"{title}: destination note differs; "
            + (
                "a new note will be opened."
                if importing
                else "destination text is kept."
            )
        )
        if not importing:
            return path
        index = 2
        candidate = path.with_name(f"{path.stem}-{index}.md")
        while (saved := planned_text(changes, candidate)) is not None:
            if saved == text:
                return candidate
            index += 1
            candidate = path.with_name(f"{path.stem}-{index}.md")
        path = candidate
    if planned_text(changes, path) != text:
        changes.put(path, text.encode())
    return path


def read_note(path: Path) -> str | None:
    safe_path(path)
    return path.read_text() if path.is_file() else None


def learnharness_notes(root: Path) -> dict[str, str]:
    directory = root / "core-plugin-data" / "session-notes"
    safe_path(directory)
    result = {}
    for path in sorted(directory.glob("*.md")):
        text = read_note(path)
        if text is not None:
            result[path.stem] = text
    return result


def plan_session_notes(
    prepared: "PreparedTransfer",
    transfers: list["SessionTransfer"],
    changes: FileChanges,
    warnings: list[str],
) -> dict[str, list[Path]]:
    importing = prepared.request.direction == "import"
    paths: dict[str, list[Path]] = {}
    for transfer in transfers:
        text = (
            prepared.lh_notes.get(transfer.source_id)
            if importing
            else prepared.notes.get(transfer.source_id)
        )
        if importing:
            path = prepared.local.notes_root / f"learnharness-{transfer.chat.id}.md"
        else:
            path = (
                prepared.folder
                / "core-plugin-data"
                / "session-notes"
                / f"{transfer.chat.id}.md"
            )
            if transfer.replacement:
                previous = prepared.lh_notes.get(transfer.replacement)
                if previous is not None:
                    old = (
                        prepared.folder
                        / "core-plugin-data"
                        / "session-notes"
                        / f"{transfer.replacement}.md"
                    )
                    changes.put(old, previous.encode())
                    if text is None:
                        text = previous
                    elif not text.startswith(previous):
                        if not previous.startswith(text):
                            warnings.append(
                                f"{transfer.chat.title}: destination note differs; LearnHarness text is kept."
                            )
                        text = previous
        if text is not None:
            saved = plan_note(
                changes,
                path,
                text,
                prepared.plans[transfer.source_id].row.title,
                importing=importing,
                warnings=warnings,
            )
            paths.setdefault(transfer.chat.id, []).append(saved)
    return paths
