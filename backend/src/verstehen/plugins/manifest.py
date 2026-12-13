import hashlib
import json
import mimetypes
import os
import re
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
VERSION_PATTERN = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
ENTRY_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*$")
MISSING_BUILD = (
    "Missing plugin build: expected dist/manifest.json. "
    "Build the plugin into dist/ or install a built package there."
)


class PluginInvalid(Exception):
    """The package cannot run; the message is the reason shown in Settings."""


class PluginManifest(BaseModel):
    """`dist/manifest.json` as validated by `validate_package`; entries are names inside `dist/`."""

    model_config = ConfigDict(populate_by_name=True)
    api_version: int = Field(alias="apiVersion")
    id: str
    name: str
    version: str
    min_app_version: str = Field(alias="minAppVersion")
    description: str | None = None
    author: str | None = None
    backend: str | None = None
    main: str | None = None
    styles: str | None = None


def version_parts(value: object) -> tuple[int, int, int]:
    if not isinstance(value, str) or not (match := VERSION_PATTERN.match(value)):
        raise PluginInvalid("Versions must have three numeric components (x.y.z)")
    major, minor, patch = match.groups()
    return int(major), int(minor), int(patch)


def parse_manifest(value: object, folder: str, app_version: str) -> PluginManifest:
    """Check LearnHarness's manifest rules without running any plugin code."""
    if not isinstance(value, dict):
        raise PluginInvalid("manifest.json must be an object")
    if not ID_PATTERN.match(folder) or value.get("id") != folder:
        raise PluginInvalid("Plugin id must match its lowercase-hyphen folder name")
    if value.get("apiVersion") != 1 or isinstance(value.get("apiVersion"), bool):
        raise PluginInvalid("Unsupported plugin apiVersion (expected 1)")
    for key in ("name", "version", "minAppVersion"):
        if not isinstance(value.get(key), str) or not value[key].strip():
            raise PluginInvalid(f"Manifest {key} is required")
    version_parts(value["version"])
    if version_parts(app_version) < version_parts(value["minAppVersion"]):
        raise PluginInvalid(f"Requires Verstehen {value['minAppVersion']} or newer")
    for key in ("description", "author"):
        if key in value and not isinstance(value[key], str):
            raise PluginInvalid(f"Manifest {key} must be a string")
    for key, suffix in (("main", ".js"), ("styles", ".css")):
        entry = value.get(key)
        if entry is not None and not (
            isinstance(entry, str)
            and ENTRY_PATTERN.match(entry)
            and entry.endswith(suffix)
        ):
            raise PluginInvalid(f"Manifest {key} must name a root {suffix} file")
    backend = value.get("backend")
    if backend is not None and not (
        isinstance(backend, str) and ENTRY_PATTERN.match(backend)
    ):
        raise PluginInvalid("Manifest backend must name a Python package folder")
    if not value.get("main") and not backend:
        raise PluginInvalid("A plugin needs a main or backend entry")
    if backend and backend in (
        "assets",
        "manifest.json",
        value.get("main"),
        value.get("styles"),
    ):
        raise PluginInvalid("Manifest backend must not share a name with another entry")
    if value.get("styles") and not value.get("main"):
        raise PluginInvalid("styles requires a frontend main entry")
    return PluginManifest.model_validate(value)


def refuse_symlink(path: Path, dist: Path) -> None:
    if path.is_symlink():
        raise PluginInvalid(
            f"Unsafe plugin entry: {path.relative_to(dist)} is a symlink"
        )


def check_backend_unlinked(dist: Path, backend: str) -> None:
    """Raise `PluginInvalid` if the backend folder, or anything under it, is a symlink."""
    refuse_symlink(dist / backend, dist)
    for current, folders, files in os.walk(dist / backend):
        for name in (*folders, *files):
            refuse_symlink(Path(current, name), dist)


def package_revision(dist: Path) -> str:
    """A hash of every file under `dist/` but bytecode caches (path, size, bytes), read in chunks."""
    return scan_dist(dist)[0]


def scan_dist(
    dist: Path, manifest: PluginManifest | None = None
) -> tuple[str, dict[str, tuple[bytes, str]]]:
    """Hash the package and, during activation, snapshot its public files."""
    digest = hashlib.sha256()
    files: dict[str, tuple[bytes, str]] = {}
    asset_root = dist / "assets"
    for directory, folders, names in os.walk(dist):
        current = Path(directory)
        assets = manifest is not None and current.is_relative_to(asset_root)
        if assets:
            for name in (*folders, *names):
                if not ENTRY_PATTERN.match(name):
                    relative = Path(directory, name).relative_to(dist)
                    raise PluginInvalid(f"Unsafe plugin entry: {relative}")
        folders[:] = sorted(name for name in folders if name != "__pycache__")
        for folder in folders:
            child = current / folder
            refuse_symlink(child, dist)
            if (
                current == dist
                and folder.lower() == "assets"
                and asset_root.is_dir()
                and child.samefile(asset_root)
            ):
                asset_root = child
        for name in sorted(names):
            path = Path(directory, name)
            refuse_symlink(path, dist)
            relative = path.relative_to(dist).as_posix()
            if not path.is_file():
                raise PluginInvalid(
                    f"Unsafe plugin entry: {relative} is not a regular file"
                )
            digest.update(f"{relative}:{path.stat().st_size}:".encode())
            if manifest and (assets or relative in (manifest.main, manifest.styles)):
                data = path.read_bytes()
                digest.update(data)
                if assets:
                    relative = "assets/" + path.relative_to(asset_root).as_posix()
                files[relative] = (data, content_type(path))
                continue
            with path.open("rb") as stream:
                while chunk := stream.read(1 << 20):
                    digest.update(chunk)
    return digest.hexdigest(), files


def content_type(path: Path) -> str:
    if path.suffix == ".js":
        return "text/javascript; charset=utf-8"
    guessed = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    return f"{guessed}; charset=utf-8" if guessed.startswith("text/") else guessed


def snapshot_package(
    root: Path, app_version: str
) -> tuple[PluginManifest, str, dict[str, tuple[bytes, str]]]:
    """Validate `dist/`, hash it, and snapshot all public files (`main`, `styles`, `assets/**`)."""
    manifest = validate_package(root, app_version)
    dist = root / "dist"
    assets = dist / "assets"
    if assets.exists() and not assets.is_dir():
        raise PluginInvalid("Unsafe plugin entry: assets")

    revision, files = scan_dist(dist, manifest)
    for entry in (manifest.main, manifest.styles):
        if entry and entry not in files:
            path = dist / entry
            files[entry] = (path.read_bytes(), content_type(path))
    return manifest, revision, files


def validate_package(root: Path, app_version: str) -> PluginManifest:
    """Validate `<root>/dist` against the manifest rules and the files it names; raises `PluginInvalid`."""
    if root.is_symlink() or not root.is_dir():
        raise PluginInvalid("Unsafe plugin directory")
    dist = root / "dist"
    if not dist.exists() and not dist.is_symlink():
        raise PluginInvalid(MISSING_BUILD)
    if dist.is_symlink() or not dist.is_dir():
        raise PluginInvalid("Unsafe plugin dist directory: symlinks are not allowed")
    manifest_file = dist / "manifest.json"
    if manifest_file.is_symlink() or not manifest_file.is_file():
        raise PluginInvalid(MISSING_BUILD)
    try:
        value = json.loads(manifest_file.read_text())
    except (OSError, ValueError) as error:
        raise PluginInvalid(f"manifest.json cannot be read: {error}") from error
    manifest = parse_manifest(value, root.name, app_version)
    for entry in (manifest.main, manifest.styles, "assets"):
        if entry and (dist / entry).is_symlink():
            raise PluginInvalid(f"Unsafe plugin entry: {entry} is a symlink")
    if manifest.backend:
        check_backend_unlinked(dist, manifest.backend)
        if not (dist / manifest.backend / "__init__.py").is_file():
            raise PluginInvalid(f"Missing plugin entry: {manifest.backend}/__init__.py")
    for entry in (manifest.main, manifest.styles):
        if entry and not (dist / entry).is_file():
            raise PluginInvalid(f"Missing plugin entry: {entry}")
    return manifest
