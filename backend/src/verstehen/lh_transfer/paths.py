import json
import os
import re
import socket
import sys
from hashlib import sha256
from pathlib import Path

from pydantic import BaseModel

from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.backup import safe_path


def default_folder() -> str:
    if sys.platform == "darwin":
        return str(
            Path.home() / "Library" / "Application Support" / "LearnHarness" / "data"
        )
    if sys.platform == "win32":
        return str(
            Path(os.environ.get("APPDATA", str(Path.home()))) / "LearnHarness" / "data"
        )
    return str(
        Path(os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config")))
        / "LearnHarness"
        / "data"
    )


def require_stopped(folder: Path) -> str:
    lock = folder.parent / "SingletonLock"
    if not lock.is_symlink():
        return "Stop the LearnHarness server before exporting to a source checkout."
    host, separator, pid = os.readlink(lock).rpartition("-")
    if not separator or not pid.isdigit():
        raise ValueError(
            "LearnHarness has an unreadable SingletonLock; close it before exporting."
        )
    if host != socket.gethostname():
        raise ValueError(
            "LearnHarness may be running on another host; close it before exporting."
        )
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return ""
    except PermissionError:
        pass
    raise ValueError("LearnHarness is running. Close it before exporting.")


def json_bytes(value: object) -> bytes:
    def encode(item):
        if isinstance(item, BaseModel):
            return item.model_dump(mode="json", by_alias=True, exclude_none=True)
        if isinstance(item, bytes):
            return sha256(item).hexdigest()
        return str(item)

    return json.dumps(
        value, default=encode, sort_keys=True, ensure_ascii=False
    ).encode()


def safe_folder(folder: str, local: Path) -> Path:
    path = Path(folder).expanduser().absolute()
    safe_path(path)
    if path == local or path.is_relative_to(local) or local.is_relative_to(path):
        raise ValueError("Choose a separate LearnHarness data folder.")
    if not path.is_dir():
        raise ValueError("Choose an existing data folder.")
    for directory, pattern in [("chats", "*.json"), ("jobs", "*.json"), ("graph", "*")]:
        safe_path(path / directory)
        for file in (path / directory).glob(pattern):
            safe_path(file)
    return path


def validate_id(id: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", id):
        raise ValueError(f"Unsupported LearnHarness id: {id}")


def validate_ids(chat: lh.ChatRecord) -> None:
    validate_id(chat.id)
    for message in chat.messages:
        validate_id(message.id)
