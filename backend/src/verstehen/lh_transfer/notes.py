from pathlib import Path

from verstehen.lh_transfer.backup import FileChanges, safe_path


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


def plan_note(
    changes: FileChanges, path: Path, text: str, *, importing: bool, warnings: list[str]
) -> Path:
    safe_path(path)
    old = path.read_text() if path.exists() else None
    if old is not None and not text.startswith(old):
        if old.startswith(text):
            return path
        warnings.append(
            f"{path.name}: destination note differs; "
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
        while candidate.exists():
            safe_path(candidate)
            if candidate.read_text() == text:
                return candidate
            index += 1
            candidate = path.with_name(f"{path.stem}-{index}.md")
        path = candidate
    if not path.exists() or path.read_text() != text:
        changes.put(path, text.encode())
    return path
