import asyncio
import logging
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

Version = tuple[int, int, int]
MIN_VERSION: Version = (0, 177, 3)
TESTED_VERSION: Version = (0, 177, 3)
VERSION_SECONDS = 5.0
BinaryState = Literal["not_installed", "too_old", "untested", "tested"]
logger = logging.getLogger(__name__)


def version_text(version: Version) -> str:
    return ".".join(map(str, version))


class BinaryStatus(BaseModel):
    state: BinaryState
    path: Path | None = None
    version: str | None = None
    minimum_version: str = version_text(MIN_VERSION)
    tested_version: str = version_text(TESTED_VERSION)
    reason: str | None = None

    @property
    def usable(self) -> bool:
        return self.state in ("tested", "untested")


def node_version(folder: Path) -> tuple[int, ...]:
    return tuple(int(number) for number in re.findall(r"\d+", folder.name))


def nvm_folders(env: Mapping[str, str], home: Path) -> list[Path]:
    """Each nvm Node version's program folder, newest Node first."""
    root = Path(env["NVM_DIR"]) if env.get("NVM_DIR") else home / ".nvm"
    versions = sorted(
        root.glob("versions/node/*"),
        key=node_version,
        reverse=True,
    )
    return [version / "bin" for version in versions]


def resolve_binary(
    env: Mapping[str, str] | None = None,
    home_dir: Path | None = None,
    command: Path | None = None,
) -> Path | None:
    """The `codex` executable: the configured command, else PATH, then the usual install folders."""
    if command is not None:
        return command.absolute() if os.access(command, os.X_OK) else None
    env = os.environ if env is None else env
    home = Path.home() if home_dir is None else home_dir
    npm_bin = (
        Path(env["npm_config_prefix"]) / "bin"
        if env.get("npm_config_prefix")
        else home / ".npm-global/bin"
    )
    directories = [Path(part) for part in env.get("PATH", "").split(os.pathsep) if part]
    directories.extend(
        [
            home / ".local/bin",
            npm_bin,
            *nvm_folders(env, home),
            Path("/opt/homebrew/bin"),
            Path("/usr/local/bin"),
        ]
    )
    if env.get("USER"):
        directories.append(Path("/etc/profiles/per-user") / env["USER"] / "bin")
    directories.extend([home / ".nix-profile/bin", Path("/run/current-system/sw/bin")])
    for folder in directories:
        path = folder / "codex"
        if path.is_file() and os.access(path, os.X_OK):
            return path.absolute()
    return None


def prepend_binary_folder(
    path: Path, env: Mapping[str, str] | None = None
) -> dict[str, str]:
    """Put the binary's folder first on PATH so npm/nvm `#!/usr/bin/env node` shims find `node`."""
    result = dict(os.environ if env is None else env)
    folders = list(dict.fromkeys([str(path.parent), str(path.resolve().parent)]))
    existing = [
        part
        for part in result.get("PATH", "").split(os.pathsep)
        if part and part not in folders
    ]
    result["PATH"] = os.pathsep.join([*folders, *existing])
    return result


async def read_version(path: Path) -> Version | None:
    process = None
    try:
        async with asyncio.timeout(VERSION_SECONDS):
            process = await asyncio.create_subprocess_exec(
                str(path),
                "--version",
                env=prepend_binary_folder(path),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await process.communicate()
    except OSError, TimeoutError:
        return None
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
    match = re.match(
        r"codex-cli (\d+)\.(\d+)\.(\d+)", stdout.decode(errors="replace").strip()
    )
    if process.returncode != 0 or match is None:
        return None
    return int(match[1]), int(match[2]), int(match[3])


async def inspect_binary(path: Path | None) -> BinaryStatus:
    if path is None:
        return BinaryStatus(state="not_installed", reason="Install the Codex CLI.")
    version = await read_version(path)
    if version is None:
        return BinaryStatus(
            state="not_installed",
            path=path,
            reason="Cannot determine the Codex version. Reinstall the Codex CLI.",
        )
    text = version_text(version)
    if version < MIN_VERSION:
        return BinaryStatus(
            state="too_old",
            path=path,
            version=text,
            reason=f"Update Codex to version {version_text(MIN_VERSION)} or newer.",
        )
    if version > TESTED_VERSION:
        reason = f"Codex {text} hasn't been tested with Verstehen."
        logger.warning(reason)
        return BinaryStatus(state="untested", path=path, version=text, reason=reason)
    return BinaryStatus(state="tested", path=path, version=text)
