import re
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote

from verstehen.lh_transfer.backup import FileChanges, safe_path
from verstehen.lh_transfer.readable import lines_with_code

if TYPE_CHECKING:
    from verstehen.lh_transfer.models import PreparedTransfer, SessionTransfer


EMPTY_LINE = re.compile(r"^([ \t>]*)<br />[ \t]*$")
EMPTY_CELL = re.compile(r"\|[ \t]*(?:<br />)?[ \t]*(?=\|)")
NOTE_IMAGE = re.compile(
    r"!\[([^\]]*)\]\(([^()\s]*\.assets/\d{8}-\d{6}-[0-9a-f]{6}-[^()\s]*)"
)


def comparable_image(match: re.Match[str]) -> str:
    alt = "" if match[1] == "1.00" else match[1]
    return f"![{alt}]({unquote(match[2]).replace('\\$', '$')}"


def comparable_note(text: str) -> str:
    """The note as it reads after the Notes editor's repair (`repair-note.ts`), to compare."""
    lines: list[str] = []
    for line, code in lines_with_code(text.removeprefix("\ufeff")):
        line = line.rstrip("\r\n")
        if not code:
            line = EMPTY_LINE.sub(r"\1", line).rstrip()
            line = NOTE_IMAGE.sub(comparable_image, EMPTY_CELL.sub("|", line))
            blank = not line.strip(" \t>")
            if blank and line == (lines[-1] if lines else ""):
                continue
        lines.append(line)
    return "\n".join(lines).rstrip()


def continues(longer: str, shorter: str) -> bool:
    """Whether a note only adds to another, ignoring what the Notes editor repairs."""
    return longer.startswith(shorter) or comparable_note(longer).startswith(
        comparable_note(shorter)
    )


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
    original = path
    index = 1
    while (old := planned_text(changes, path)) is not None:
        if continues(old, text):
            return path
        if continues(text, old):
            break
        if not importing:
            warnings.append(
                f"{title}: destination note differs; destination text is kept."
            )
            return path
        index += 1
        path = original.with_name(f"{original.stem}-{index}.md")
    if old is None and path != original:
        warnings.append(
            f"{title}: destination note differs; a new note will be opened."
        )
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
    *,
    include: bool,
) -> dict[str, list[Path]]:
    """Without `include`, only an overwritten chat's LearnHarness note moves with it."""
    importing = prepared.request.direction == "import"
    paths: dict[str, list[Path]] = {}
    for transfer in transfers:
        incoming = prepared.lh_notes if importing else prepared.notes
        text = incoming.get(transfer.source_id) if include else None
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
                    elif not continues(text, previous):
                        if not continues(previous, text):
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
