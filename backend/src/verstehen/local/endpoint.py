"""Where a data directory's backend is found: its lock file, its control socket and its build."""

import contextlib
import fcntl
import hashlib
import importlib.metadata
import os
import socket
import stat
import sys
import tempfile
from pathlib import Path

from pydantic import BaseModel, ValidationError

from verstehen.config import resolve_data_dir

LOCK_FILE = "backend.lock"
# A Unix socket address holds about 100 bytes, less on macOS than on Linux.
MAX_SOCKET_PATH_BYTES = 100


class Advertisement(BaseModel):
    """What the backend holding the lock writes into the lock file."""

    pid: int
    socket: str
    port: int = 0


def shared_data_dir() -> Path:
    """The data directory as every process names it, created if missing."""
    return resolve_data_dir().resolve()


def build_id() -> str:
    """Tells an upgraded or different install apart from the one a running backend came from."""
    if getattr(sys, "frozen", False):
        return f"{sys.executable}:{os.stat(sys.executable).st_mtime_ns}"
    package = Path(__file__).resolve().parents[1]
    return f"{package}:{importlib.metadata.version('verstehen')}"


def claim(data_dir: Path) -> int | None:
    """Lock the data directory for this process until it exits, or None if another holds it."""
    descriptor = os.open(data_dir / LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(descriptor)
        return None
    return descriptor


def advertise(lock: int, advertisement: Advertisement) -> None:
    data = advertisement.model_dump_json().encode()
    os.pwrite(lock, data, 0)
    os.ftruncate(lock, len(data))


def read_advertisement(data_dir: Path) -> Advertisement | None:
    try:
        return Advertisement.model_validate_json((data_dir / LOCK_FILE).read_bytes())
    except OSError, ValidationError:
        return None


def is_private(directory: Path) -> bool:
    """Whether only this user can reach what is in `directory`."""
    try:
        status = os.lstat(directory)
    except OSError:
        return False
    return (
        stat.S_ISDIR(status.st_mode)
        and status.st_uid == os.getuid()
        and not status.st_mode & 0o077
    )


def socket_path(data_dir: Path) -> Path:
    """A short control socket path for `data_dir` in a directory only this user can reach."""
    name = f"{hashlib.sha256(os.fsencode(data_dir)).hexdigest()[:16]}.sock"
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    roots = [Path(runtime) / "verstehen"] if runtime else []
    roots.append(Path(tempfile.gettempdir()) / f"verstehen-{os.getuid()}")
    roots.append(Path("/tmp") / f"verstehen-{os.getuid()}")
    for directory in roots:
        path = directory / name
        if len(os.fsencode(path)) > MAX_SOCKET_PATH_BYTES:
            continue
        # Never chmod what is already there: in /tmp it can be someone's link to other files.
        with contextlib.suppress(OSError):
            directory.mkdir(mode=0o700, exist_ok=True)
        if is_private(directory):
            return path
    raise OSError("No private directory is available for the backend's control socket.")


def open_control_socket(data_dir: Path) -> socket.socket | None:
    """Connect to the advertised backend, or None if none is listening."""
    advertisement = read_advertisement(data_dir)
    if advertisement is None or not is_private(Path(advertisement.socket).parent):
        return None
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        connection.connect(advertisement.socket)
    except OSError:
        connection.close()
        return None
    return connection
