import asyncio
import errno
import os
import re
import stat
import unicodedata
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from verstehen.store.database import DATABASE_FILE
from verstehen.store.file_mappings import (
    MAPPED_PREFIX,
    FileMapping,
    FileMappingsStore,
    PortableAttachment,
    portable_path,
)
from verstehen.store.session_files import SessionFilesStore
from verstehen.store.settings import FileAccessSettings, SettingsStore

SENSITIVE_HOME_PATHS = (
    ".claude",
    ".codex",
    ".pi",
    ".cursor",
    ".gemini",
    ".ssh",
    ".gnupg",
    ".aws",
    ".azure",
    ".config/gcloud",
    ".kube",
    ".docker",
    ".netrc",
    ".npmrc",
    ".pypirc",
    ".git-credentials",
    "Library/Keychains",
    "Library/Cookies",
    "Library/Safari",
    "Library/Application Support/Google/Chrome",
    "Library/Application Support/BraveSoftware",
    "Library/Application Support/Microsoft Edge",
    "Library/Application Support/Firefox",
    ".mozilla",
    ".config/google-chrome",
    ".config/chromium",
    ".config/BraveSoftware",
    ".config/microsoft-edge",
    "AppData/Local/Google/Chrome",
    "AppData/Local/BraveSoftware",
    "AppData/Local/Microsoft/Edge",
    "AppData/Roaming/Mozilla",
)
CREDENTIAL_NAMES = (
    "auth.json",
    "chatgpt-credentials.json",
    "github-copilot-credentials.json",
    "xai-credentials.json",
)
SQLITE_SUFFIXES = ("", "-wal", "-shm", "-journal")
UUID4 = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
LH_TEMP = re.compile(
    rf"(?:\.auth\.json\.tmp-\d+|auth\.json\.tmp-{UUID4}|(?:chatgpt|github-copilot|xai)-credentials\.json\.{UUID4}\.tmp)",
    re.I,
)


def home_path(home: Path, path: str | None) -> Path:
    if not path or path == "~":
        return home
    if path.startswith("~/"):
        path = path[2:]
    return Path(os.path.abspath(home / path))


def protected_real_path(path: Path) -> Path:
    try:
        return Path(os.path.realpath(path, strict=os.path.ALLOW_MISSING))
    except OSError:
        return path


def folded(path: Path) -> Path:
    return Path(unicodedata.normalize("NFD", str(path).casefold()))


def sensitive_home_paths(home: Path) -> set[Path]:
    listings: dict[Path, list[Path]] = {}
    roots: set[Path] = set()
    for relative in SENSITIVE_HOME_PATHS:
        candidates = [home]
        roots.add(home / relative)
        for segment in Path(relative).parts:
            variants: list[Path] = []
            for parent in candidates:
                if parent not in listings:
                    try:
                        listings[parent] = list(parent.iterdir())
                    except OSError:
                        listings[parent] = []
                variants.extend(
                    [
                        item
                        for item in listings[parent]
                        if item.name.lower() == segment.lower()
                    ]
                    or [parent / segment]
                )
            candidates = variants
        roots.update(candidates)
    return {
        folded(path) for root in roots for path in (root, protected_real_path(root))
    }


def plugin_data_paths(directories: set[Path]) -> set[Path]:
    """Where linked plugin data folders really are; plugins may keep secrets in them."""
    found: set[Path] = set()
    for directory in directories:
        try:
            found.update(directory.glob("plugins/*/data"))
        except OSError:
            pass
    return {folded(protected_real_path(path)) for path in found}


def in_plugin_data(path: Path, directories: set[Path]) -> bool:
    """Check normalized paths for `<data dir>/plugins/<id>/data`."""
    for directory in directories:
        plugins = directory / "plugins"
        if path.is_relative_to(plugins):
            parts = path.relative_to(plugins).parts
            if parts[1:2] == ("data",):
                return True
    return False


def database_paths(root: Path) -> list[Path]:
    """The app database and its sidecars; SQLite puts them beside a linked database's target."""
    database = root / DATABASE_FILE
    return [
        Path(f"{path}{suffix}")
        for path in (database, protected_real_path(database))
        for suffix in SQLITE_SUFFIXES
    ]


def credential_paths(home: Path, data_dir: Path) -> tuple[set[Path], set[Path]]:
    app_dirs = (data_dir, home / ".local/share/verstehen")
    roots = {
        path
        for directory in app_dirs
        for path in (directory, protected_real_path(directory))
    }
    lh_dirs = [
        home / base / name
        for base in (".config", "Library/Application Support", "AppData/Roaming")
        for name in ("LearnHarness", "LearnHarness-dev")
    ]
    lh_auth = os.environ.get("LH_AUTH_FILE")
    if lh_auth:
        lh_dirs.append(Path(lh_auth).absolute().parent)
    named = [directory / name for directory in lh_dirs for name in CREDENTIAL_NAMES]
    if lh_auth:
        named.append(Path(lh_auth).absolute())
    for root in roots:
        named.append(root / "credentials.json")
        named.extend(database_paths(root))
        named.append(root / "backups")
        named.append(root / "job-sources")
        named.append(root / "codex")
        try:
            named.extend(root.glob(".credentials-*"))
        except OSError:
            pass
    for directory in lh_dirs:
        try:
            named.extend(
                item for item in directory.iterdir() if LH_TEMP.fullmatch(item.name)
            )
        except OSError:
            pass
    return roots, {path for item in named for path in (item, protected_real_path(item))}


class SourceAccess:
    """Resolve one operation's policy snapshot and guard named and canonical paths."""

    def __init__(
        self,
        settings: FileAccessSettings,
        data_dir: Path,
        home: Path,
        extra_folders: Sequence[str | Path] = (),
        extra_files: Sequence[str | Path] = (),
        owner: str = "",
        mappings: Sequence[FileMapping] = (),
    ):
        self.home = home
        self.restricted = settings.restricted
        self.protected_home = sensitive_home_paths(home)
        credential_dirs, credentials = credential_paths(home, data_dir)
        self.credential_dirs = {folded(path) for path in credential_dirs}
        self.credentials = {folded(path) for path in credentials}
        self.plugin_data = plugin_data_paths(credential_dirs)
        self.folders: list[Path] = []
        self.files: list[Path] = []
        self.owner = owner
        self.mappings = [mapping for mapping in mappings if mapping.roots(owner)]
        self.mapped_roots: dict[str, tuple[Path, Path]] = {}
        self.source_override: tuple[str, Path, bool] | None = None
        for mapping in self.mappings:
            pair = mapping.roots(owner)
            assert pair is not None
            self.mapped_roots[mapping.id] = (Path(pair[0]), Path(pair[1]))
        self.unavailable = 0
        folders = (
            [(folder, False) for folder in settings.folders]
            + [(folder, True) for folder in extra_folders]
            + [(str(local), True) for local, _ in self.mapped_roots.values()]
            if self.restricted
            else ()
        )
        for folder, attached in folders:
            path = home_path(home, str(folder))
            try:
                real = readable_directory(
                    unlinked(path) if attached else path.resolve(strict=True)
                )
            except OSError, ValueError:
                self.unavailable += 1
                continue
            if not any(real.is_relative_to(root) for root in self.folders):
                self.folders = [
                    root for root in self.folders if not root.is_relative_to(real)
                ]
                self.folders.append(real)
        for file in extra_files if self.restricted else ():
            try:
                path = home_path(home, str(file))
                with regular_file(path):
                    pass
                real = path
            except OSError, ValueError:
                self.unavailable += 1
                continue
            if real not in self.files:
                self.files.append(real)

    def denied(self, path: Path) -> bool:
        path = folded(path)
        name = path.name
        return (
            name == ".env"
            or name.startswith(".env.")
            or any(path.is_relative_to(root) for root in self.protected_home)
            or any(path.is_relative_to(root) for root in self.credentials)
            or in_plugin_data(path, self.credential_dirs)
            or any(path.is_relative_to(root) for root in self.plugin_data)
            or name in CREDENTIAL_NAMES
            or LH_TEMP.fullmatch(name) is not None
            or (
                path.parent in self.credential_dirs and name.startswith(".credentials-")
            )
        )

    def portable(self, path: str) -> str:
        resolved = self.resolve(path)
        return portable_path(resolved, self.owner, self.mappings) or path

    def mapped_path(self, path: str | None) -> Path | None:
        """Translate the other device's path, unless this device has its own file there."""
        if path and path.startswith(MAPPED_PREFIX):
            ref = PortableAttachment(path=path, kind="file")
            mapping_id, _, relative = ref.path.removeprefix(MAPPED_PREFIX).partition(
                "/"
            )
            pair = self.mapped_roots.get(mapping_id)
            if pair is None:
                raise ValueError(f"No mapped folder is available for {path}.")
            return pair[0] / relative
        absolute = home_path(self.home, path)
        if any(
            absolute.is_relative_to(local) for local, _ in self.mapped_roots.values()
        ):
            return absolute
        matches = [
            (local, remote)
            for local, remote in self.mapped_roots.values()
            if absolute.is_relative_to(remote)
        ]
        if matches and not os.path.lexists(absolute):
            local, remote = max(
                matches, key=lambda pair: (len(pair[1].parts), str(pair[0]))
            )
            return local / absolute.relative_to(remote)
        return None

    def resolve(self, path: str | None, *, override: bool = True) -> Path:
        if override and self.source_override and path == self.source_override[0]:
            _, replacement, uploaded = self.source_override
            return (
                unlinked(replacement)
                if uploaded
                else self.resolve(str(replacement), override=False)
            )
        mapped = self.mapped_path(path)
        absolute = mapped if mapped is not None else home_path(self.home, path)
        real = absolute
        if not self.denied(absolute):
            real = (
                unlinked(absolute)
                if mapped is not None
                else Path(os.path.realpath(absolute, strict=os.path.ALLOW_MISSING))
            )
        if self.denied(absolute) or self.denied(real):
            raise ValueError(
                f"Access denied: {absolute} is a protected location. Learner file tools cannot open it. "
                "Do not paste credentials or private transcripts into chat. Use another source or a manually reviewed, non-sensitive excerpt."
            )
        if self.restricted and not (
            real in self.files
            or any(real.is_relative_to(root) for root in self.folders)
        ):
            raise ValueError(
                f"Access denied: {absolute} is outside the allowed folders, or no allowed folders are available. "
                "Use ls without a path to list allowed folders, or ask the learner to adjust File access in Settings → Agent → Tools."
            )
        return real

    def standalone_files(self) -> list[Path]:
        """Attached files not already inside an allowed folder."""
        return [
            file
            for file in self.files
            if not any(file.is_relative_to(root) for root in self.folders)
        ]

    def search_roots(self, path: str | None) -> tuple[Sequence[Path], list[str], bool]:
        if path or not self.restricted:
            return [self.resolve(path)], [], False
        roots: list[Path] = []
        notices: list[str] = []
        protected = 0
        for source in (*self.folders, *self.standalone_files()):
            try:
                roots.append(self.resolve(str(source)))
            except ValueError:
                protected += 1
        if not roots:
            raise ValueError(
                "Access denied: no accessible allowed folders. Add or repair folders in Settings → Agent → Tools → File access."
            )
        if self.unavailable:
            notices.append(
                f"Skipped {self.unavailable} unavailable allowed folder(s). Check File access settings"
            )
        if protected:
            notices.append(
                f"Skipped {protected} protected allowed folder(s); sensitive-location denials cannot be overridden"
            )
        return roots, notices, True


async def session_source_access(
    settings_store: SettingsStore,
    session_files_store: SessionFilesStore | None,
    session_id: str | None,
    data_dir: Path,
) -> SourceAccess:
    """Build the access policy fresh: global File access plus the session's own and folder-inherited paths."""
    settings = await settings_store.read_file_access()
    attachments = (
        await session_files_store.roots(session_id, include_portable=True)
        if session_files_store and session_id
        else []
    )
    owner, mappings = await FileMappingsStore(settings_store.database).list()
    return await asyncio.to_thread(
        SourceAccess,
        settings,
        data_dir,
        Path.home(),
        [
            item.path
            for item in attachments
            if item.kind == "folder" and not item.path.startswith(MAPPED_PREFIX)
        ],
        [
            item.path
            for item in attachments
            if item.kind == "file" and not item.path.startswith(MAPPED_PREFIX)
        ],
        owner,
        mappings,
    )


FILE_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC


def unlinked(path: Path) -> Path:
    """`path` when it is absolute, has no `..`, and no segment is a symlink."""
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(f"Not a plain absolute path: {path}")
    if os.path.realpath(path) != str(path):
        raise OSError(errno.ELOOP, "A segment is a symlink", str(path))
    return path


def readable_directory(path: Path) -> Path:
    """`path` when it is a directory that can be listed and searched."""
    if not stat.S_ISDIR(os.stat(path).st_mode):
        raise NotADirectoryError(errno.ENOTDIR, "Not a directory", str(path))
    if not os.access(path, os.R_OK | os.X_OK):
        raise PermissionError(errno.EACCES, "Not readable and searchable", str(path))
    return path


@contextmanager
def regular_file(path: Path) -> Iterator[BinaryIO]:
    """Open an absolute regular file, refusing symlinks in any segment."""
    descriptor = os.open(unlinked(path), FILE_FLAGS)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f"Not a file: {path}")
        yield stream
