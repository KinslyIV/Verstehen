"""The managed venv pointer and the filtered environment given to every child process."""

import json
import os
import re
import stat
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

BASE_VENV = ".venv"
GENERATION = re.compile(r"\.venv-g-[a-f0-9]{24}")
POINTER_NAME = ".lh-env.json"
_PACKAGE = re.compile(r"[a-z0-9][a-z0-9.-]{0,63}")
_ALLOWED = re.compile(
    r"PATH|PATHEXT|SYSTEMROOT|COMSPEC|SYSTEMDRIVE|WINDIR|HOMEDRIVE|HOMEPATH|USERPROFILE"
    r"|HOME|APPDATA|LOCALAPPDATA|TMP|TEMP|TMPDIR|LANG|LANGUAGE|LC_\w+|TZ"
    r"|NUMBER_OF_PROCESSORS|PROCESSOR_ARCHITECTURE|SSL_CERT_FILE|SSL_CERT_DIR|PIP_CERT"
    r"|REQUESTS_CA_BUNDLE|MPLCONFIGDIR|XDG_CACHE_HOME|XDG_CONFIG_HOME|UV_CACHE_DIR"
    r"|PIP_CACHE_DIR|UV_OFFLINE|UV_PYTHON_INSTALL_DIR|UV_PYTHON_DOWNLOADS|PIP_NO_INDEX",
    re.IGNORECASE,
)
_PROXY = re.compile(r"HTTPS?_PROXY|PIP_PROXY", re.IGNORECASE)


@dataclass(frozen=True)
class EnvPointer:
    """The active venv and, until a restart adopts it, a staged one with its new packages."""

    active: str = BASE_VENV
    pending: str | None = None
    packages: tuple[str, ...] = ()


def _parse(raw: object) -> EnvPointer:
    if isinstance(raw, dict):
        active, pending = raw.get("active"), raw.get("pending")
        names = raw.get("packages")
        if (
            isinstance(active, str)
            and (active == BASE_VENV or GENERATION.fullmatch(active))
            and (
                pending is None
                or isinstance(pending, str)
                and GENERATION.fullmatch(pending)
                and pending != active
            )
            and (
                names is None
                or isinstance(names, list)
                and 0 < len(names) <= 8
                and all(isinstance(n, str) and _PACKAGE.fullmatch(n) for n in names)
            )
            and (pending is None) == (names is None)
        ):
            return EnvPointer(active, pending, tuple(names or ()))
    raise ValueError("Invalid marimo environment pointer")


def read_env_pointer(directory: Path) -> EnvPointer:
    path = directory / POINTER_NAME
    try:
        info = path.lstat()
    except FileNotFoundError:
        return EnvPointer()
    if not stat.S_ISREG(info.st_mode) or info.st_size > 2048:
        raise ValueError("Invalid marimo environment pointer")
    return _parse(json.loads(path.read_text(encoding="utf-8")))


def write_env_pointer(directory: Path, pointer: EnvPointer) -> None:
    """Validate and atomically replace the pointer; the rename is the commit point."""
    raw: dict[str, object] = {"active": pointer.active}
    if pointer.pending is not None:
        raw["pending"] = pointer.pending
    if pointer.packages:
        raw["packages"] = list(pointer.packages)
    _parse(raw)
    temporary = directory / f".lh-env-{uuid.uuid4()}.tmp"
    try:
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(raw, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, directory / POINTER_NAME)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def env_python(directory: Path, name: str) -> Path:
    return directory / name / "bin" / "python"


def child_environment(
    base: Mapping[str, str], *, installer: bool = False
) -> dict[str, str]:
    """Keep only what Python needs. Installers also get proxies without credentials."""

    def keep(key: str, value: str) -> bool:
        if not value:
            return False
        if _ALLOWED.fullmatch(key):
            return True
        if not installer:
            return False
        if key.upper() == "NO_PROXY":
            return True
        if not _PROXY.fullmatch(key):
            return False
        try:
            url = urlsplit(value)
        except ValueError:
            return False
        return url.scheme in ("http", "https") and not url.username and not url.password

    return {key: value for key, value in base.items() if keep(key, value)}
