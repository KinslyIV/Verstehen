import os
from collections.abc import Mapping
from pathlib import Path

APP_DATA_DIR = "antigravity-cli"


def resolve_binary(
    env: Mapping[str, str] | None = None, home_dir: Path | None = None
) -> Path | None:
    """The `agy` executable on PATH or in ~/.local/bin, or None when Antigravity isn't installed."""
    env = os.environ if env is None else env
    home = Path.home() if home_dir is None else home_dir
    directories = [Path(part) for part in env.get("PATH", "").split(os.pathsep) if part]
    directories.append(home / ".local/bin")
    for folder in directories:
        path = folder / "agy"
        if path.is_file() and os.access(path, os.X_OK):
            return path.absolute()
    return None


def login_file() -> Path:
    """Where `agy` keeps its login when the system has no keyring."""
    return Path.home() / ".gemini" / APP_DATA_DIR / "antigravity-oauth-token"
