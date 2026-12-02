from pathlib import Path

from verstehen.session.results import Refused
from verstehen.store.session_files import AttachedPath
from verstehen.store.settings import FileAccessSettings
from verstehen.teaching.files.access import SourceAccess

MAX_ATTACHED_PATHS = 64
FILES_UNAVAILABLE = "Session files are only available in the desktop app."


def validate_attached_paths(
    paths: list[str], data_dir: Path
) -> list[AttachedPath] | Refused:
    """Canonicalize and de-duplicate paths that exist and are not protected locations."""
    access = SourceAccess(FileAccessSettings(), data_dir, Path.home())
    attachments: dict[Path, AttachedPath] = {}
    for path in paths:
        if not Path(path).is_absolute():
            return Refused(400, {"error": f"Attached path must be absolute: {path}"})
        try:
            real = access.resolve(path)
        except ValueError as error:
            return Refused(400, {"error": str(error)})
        if real.is_dir():
            kind = "folder"
        elif real.is_file():
            kind = "file"
        else:
            return Refused(400, {"error": f"Attached path does not exist: {path}"})
        attachments[real] = AttachedPath(path=str(real), kind=kind)
    if len(attachments) > MAX_ATTACHED_PATHS:
        return Refused(
            400, {"error": f"At most {MAX_ATTACHED_PATHS} paths can be attached."}
        )
    return list(attachments.values())
