"""Owns the external marimo venv, its package installs and the local notebook server."""

import asyncio
import atexit
import fcntl
import hashlib
import logging
import os
import re
import secrets
import shutil
import signal
import socket
import stat
import time
from collections.abc import Awaitable, Callable, Coroutine, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2 as httpx

from .environment import (
    GENERATION,
    EnvPointer,
    child_environment,
    env_python,
    read_env_pointer,
    write_env_pointer,
)

HOST = "127.0.0.2"
PREFERRED_PORT = 38421
MARIMO_VERSION = "0.25.2"
DEFAULT_PACKAGES = (
    "marimo",
    "uvicorn",
    "starlette",
    "numpy",
    "altair",
    "plotly",
    "matplotlib",
    "scipy",
    "scikit-learn",
    "pandas",
    "networkx",
    "wigglystuff",
)
MARKER = f".lh-marimo-{MARIMO_VERSION}-v2"
LOCK_NAME = ".lh-runtime.lock"
UNVERIFIED_SHUTDOWN = (
    "Runtime shutdown could not verify child cleanup, so the notebook environment "
    "stays locked. Restart Verstehen before enabling this plugin again."
)
MAX_CODE_BYTES = 200_000
MAX_PACKAGES_PER_CALL = 8
STARTUP_SECONDS = 25.0
STOP_SECONDS = 5.0
PROBE_SECONDS = 4.0
# A server busy with a notebook answers late; replacing it breaks every page still loading.
BUSY_SECONDS = 20.0
SERVER_SCRIPT = Path(__file__).resolve().parent / "server" / "main.py"
MATH_DIRECTORY = Path(__file__).resolve().parent / "math"

_PACKAGE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_FREEZE = """
from importlib.metadata import distributions
from pathlib import Path
import re,sys
rows=[]
for d in distributions():
 n,v=d.metadata['Name'],d.version
 if n.lower() in ('pip','wheel','setuptools'): continue
 if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*',n) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.!+_-]*',v): raise ValueError('Unsupported package metadata')
 rows.append(n+'=='+v)
Path(sys.argv[1]).write_text(chr(10).join(sorted(rows))+chr(10),encoding='utf-8')
"""
_VERIFY = (
    "import marimo,uvicorn,starlette,numpy,wigglystuff; "
    "from marimo._ast.parse import parse_notebook; "
    "from marimo._lint.linter import Linter; "
    f"assert marimo.__version__=='{MARIMO_VERSION}'"
)

logger = logging.getLogger(__name__)

Status = dict[str, Any]
Settings = Mapping[str, Any]


@dataclass(frozen=True)
class Installer:
    """A package manager found on this machine; `command` runs uv or the base Python."""

    kind: str
    command: tuple[str, ...]


def uv_commands() -> list[str]:
    """Where uv may be: the usual install folders first, then whatever PATH finds."""
    candidates = [
        str(path)
        for path in (Path.home() / ".local/bin/uv", Path.home() / ".cargo/bin/uv")
        if path.exists()
    ]
    return [*candidates, "uv"]


async def resolve_python_installer(
    probe: Callable[[list[str]], Awaitable[bool]],
) -> Installer | None:
    """Prefer uv; otherwise a Python 3.10+ that can create venvs with pip."""
    for uv in uv_commands():
        if await probe([uv, "--version"]):
            return Installer("uv", (uv,))
    check = (
        "import sys, venv, importlib.util; raise SystemExit(0 if sys.version_info >= (3, 10) "
        "and (importlib.util.find_spec('pip') or importlib.util.find_spec('ensurepip')) else 1)"
    )
    for python in (
        "python3.13",
        "python3.12",
        "python3.11",
        "python3.10",
        "python3",
        "python",
    ):
        if await probe([python, "-I", "-c", check]):
            return Installer("pip", (python,))
    return None


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def normalize_package_list(packages: list[str]) -> list[str]:
    """Validate requested distribution names so none can be read as an installer option."""
    names: list[str] = []
    for item in packages:
        clean = item.strip() if isinstance(item, str) else ""
        if not _PACKAGE_NAME.fullmatch(clean) or ".." in clean:
            raise ValueError(f"Invalid Python package name: {item}")
        if clean.lower() not in names:
            names.append(clean.lower())
        if len(names) > MAX_PACKAGES_PER_CALL:
            raise ValueError(
                f"Too many packages requested at once (max {MAX_PACKAGES_PER_CALL})."
            )
    return names


def free_port(preferred: int | None = None) -> int:
    """A free loopback port: the preferred one (default: the lesson server's) if it is, else any."""
    for port in (PREFERRED_PORT if preferred is None else preferred, 0):
        with socket.socket() as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                listener.bind((HOST, port))
                listener.listen()
            except OSError:
                if port == 0:
                    raise
                continue
            return listener.getsockname()[1]
    raise RuntimeError("Failed to allocate a local port")


def kill_group(process: asyncio.subprocess.Process) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _claim(data_dir: Path) -> int:
    """Lock the plugin's data. Children inherit the lock, so orphaned ones keep it."""
    data_dir.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(data_dir / LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(descriptor)
        raise RuntimeError(
            "Another Verstehen instance or a leftover Python process is using the "
            "notebook environment. Close it or restart Verstehen, then retry."
        ) from None
    return descriptor


PRIVATE_ROUTE = re.compile(r"/(r|n)/[0-9a-f]{16,}", re.IGNORECASE)


class HidePrivateRoutes(logging.Filter):
    """httpx logs every request URL at INFO; these carry private capabilities."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = PRIVATE_ROUTE.sub(r"/\1/<hidden>", record.getMessage())
        record.args = None
        return True


def hide_private_routes() -> None:
    """Keep capability URLs out of the log; a reloaded plugin replaces its earlier filter."""
    logger = logging.getLogger("httpx2")
    for old in [f for f in logger.filters if type(f).__name__ == "HidePrivateRoutes"]:
        logger.removeFilter(old)
    logger.addFilter(HidePrivateRoutes())


hide_private_routes()


def local_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(trust_env=False, follow_redirects=False)


class Runtime:
    """One per activation, sole owner of the plugin's data from construction to `close`.
    Package changes and server starts run one at a time.
    """

    def __init__(self, data_dir: Path, emit: Callable[[Status], None]) -> None:
        self._data_dir = Path(data_dir).resolve()
        self._emit = emit
        self._lock_descriptor: int | None = _claim(self._data_dir)
        try:
            self._env = read_env_pointer(self._data_dir)
        except BaseException:
            os.close(self._lock_descriptor)
            raise
        self._settings: dict[str, Any] = {}
        self._lock = asyncio.Lock()
        self._stop_lock = asyncio.Lock()
        self._starting: asyncio.Task[Status] | None = None
        # `suspend` and `close` advance the epoch, which fails all work queued before them.
        self._epoch = 0
        self._operation_epoch = 0
        self._closed = False
        self._uncertain_descendants = False
        self._server: asyncio.subprocess.Process | None = None
        self._watcher: asyncio.Task[None] | None = None
        self._expected_stop: asyncio.subprocess.Process | None = None
        self._installer: asyncio.subprocess.Process | None = None
        self._running_generation: str | None = None
        self._launched_with: tuple[bool, int] | None = None
        self._last_verified = 0.0
        self._secret = secrets.token_hex(32)
        self.before_environment_removed: Callable[[], Awaitable[None]] | None = None

        self._status: Status = {
            "phase": "idle",
            "port": None,
            "baseUrl": None,
            "marimoVersion": None,
            "installedPackages": [],
            "progressMessage": None,
            "error": None,
        }
        self._read_environment()
        atexit.register(self._on_exit)

    @property
    def status(self) -> Status:
        return dict(self._status)

    @property
    def safe_to_release(self) -> bool:
        """Nothing is running and no killed or crashed child can have left descendants."""
        return (
            self._server is None
            and self._installer is None
            and self._status["phase"] == "idle"
            and not self._uncertain_descendants
        )

    @property
    def lock_descriptor(self) -> int | None:
        """The ownership lock that every child of this runtime inherits."""
        return self._lock_descriptor

    def note_uncertain_descendants(self) -> None:
        """A child outside this runtime was killed by force, so release only after a restart."""
        self._uncertain_descendants = True

    @property
    def _python(self) -> Path:
        return env_python(self._data_dir, self._env.active)

    @property
    def _marker(self) -> Path:
        return self._data_dir / self._env.active / MARKER

    def _read_environment(self) -> None:
        venv_ready = self._python.exists() and self._marker.exists()
        manager = None
        if venv_ready:
            try:
                tag = self._marker.read_text(encoding="utf-8").strip()
                manager = tag if tag in ("uv", "pip") else None
            except OSError:
                pass
        self._status.update(venvReady=venv_ready, packageManager=manager)
        if self._env.pending:
            self._status["pendingPackages"] = list(self._env.packages)

    async def ensure_ready(self, settings: Settings) -> Status:
        """Bootstrap and start as needed; concurrent callers share one startup."""
        self._settings = dict(settings)
        if self._starting is None or self._starting.done():
            self._starting = asyncio.create_task(self._queued(self._ensure_started))
            self._starting.add_done_callback(
                lambda task: None if task.cancelled() else task.exception()
            )
        return await asyncio.shield(self._starting)

    async def ensure_environment(self, settings: Settings) -> Path:
        """Bootstrap the managed venv when it is missing, without starting its server."""
        self._settings = dict(settings)

        async def prepare() -> Status:
            if not self._status["venvReady"]:
                await self._bootstrap()
                if self._server is None:
                    self._publish(phase="idle")
            return self.status

        await self._queued(prepare)
        return self._python

    async def restart(self, settings: Settings) -> Status:
        """Restart the server, adopting a staged environment if it starts successfully."""
        self._settings = dict(settings)
        return await self._queued(self._restart)

    async def install_packages(self, packages: list[str], settings: Settings) -> Status:
        """Stage new packages in a separate venv; the running server is left alone."""
        names = {_canonical(name) for name in normalize_package_list(packages)}
        if not names:
            raise ValueError("Specify at least one Python package")
        self._settings = dict(settings)
        return await self._queued(lambda: self._install(names))

    async def discard_staged_packages(self) -> Status:
        return await self._queued(self._clear_pending, maintenance=True)

    async def update_settings(self, settings: Settings) -> None:
        """Apply new preferences at once and drop a staged batch that is no longer approved."""
        self._settings = dict(settings)
        if self._launched_with is not None:
            self._publish()
        if self._env.pending and not self._permitted(self._env.packages):
            await self._queued(self._clear_revoked, maintenance=True)

    async def normalize(self, code: str, settings: Settings) -> str:
        if len(code.encode()) > MAX_CODE_BYTES:
            raise ValueError("Notebook too large")
        response = await self._post("normalize", code, settings, timeout=15)
        data = response.json()
        if response.status_code != 200 or not isinstance(data.get("code"), str):
            raise RuntimeError(
                data.get("error")
                or f"Normalization service returned HTTP {response.status_code}"
            )
        return data["code"]

    async def validate(self, code: str, settings: Settings) -> dict[str, Any]:
        """Dry-run a notebook. Service failures are reported in the result, not raised."""
        started = time.monotonic()
        try:
            response = await self._post("validate", code, settings, timeout=20)
            if response.status_code != 200:
                raise RuntimeError(
                    f"Validation service returned HTTP {response.status_code}"
                )
            return response.json()
        except Exception as error:
            return {
                "ok": False,
                "stage": "server",
                "error": str(error) or type(error).__name__,
                "warnings": [],
                "durationMs": round((time.monotonic() - started) * 1000),
            }

    async def end_session(self, session: str) -> None:
        """Ends one notebook page's kernel now. A server that is not running has nothing to end."""
        status = self.status
        if status["phase"] != "ready" or not status["baseUrl"]:
            return
        async with local_client() as client:
            await client.post(
                f"{status['baseUrl']}/lh-api/end-session/{session}",
                headers={"X-LH-Secret": self._secret},
                timeout=10,
            )

    async def suspend(self) -> None:
        """Stop the installer and server now, for when local Python trust is revoked."""
        self._epoch += 1
        self._starting = None
        if self._installer is not None:
            self._force_stop(self._installer)
        await self._stop()
        async with self._lock:
            if self._server is not None:
                await self._stop()

    async def close(self) -> None:
        """Release the data only once nothing can still be running; else keep it and raise."""
        self._closed = True
        await self.suspend()
        if not self.safe_to_release:
            raise RuntimeError(UNVERIFIED_SHUTDOWN)
        if self._lock_descriptor is not None:
            os.close(self._lock_descriptor)
            self._lock_descriptor = None
        atexit.unregister(self._on_exit)

    def _on_exit(self) -> None:
        for process in (self._server, self._installer):
            if process is not None:
                kill_group(process)

    def _publish(self, **patch: Any) -> Status:
        self._status.update(patch)
        self._status["restartRequired"] = (
            self._launched_with is not None
            and self._status["phase"] in ("starting", "ready")
            and self._launched_with != self._launch_options()
        )
        if not self._closed:
            # A faulty listener must not undo a committed environment pointer.
            try:
                self._emit(self.status)
            except Exception:
                logger.warning("Marimo runtime status notification failed")
        return self.status

    def _launch_options(self) -> tuple[bool, int]:
        return (
            bool(self._settings.get("includeCode", True)),
            int(self._settings.get("sessionTtlSeconds", 300)),
        )

    def _check_alive(self) -> None:
        if self._closed:
            raise RuntimeError("Marimo runtime disposed")
        if self._operation_epoch != self._epoch:
            raise RuntimeError("Trusted local Python is disabled")

    def _queued(
        self, action: Callable[[], Awaitable[Status]], *, maintenance: bool = False
    ) -> Coroutine[Any, Any, Status]:
        """Run one state change at a time. Maintenance only touches files, never Python."""
        # Captured at request time, before a task first runs.
        return self._run_queued(self._epoch, action, maintenance)

    async def _run_queued(
        self,
        epoch: int,
        action: Callable[[], Awaitable[Status]],
        maintenance: bool,
    ) -> Status:
        async with self._lock:
            if maintenance:
                if self._closed:
                    raise RuntimeError("Marimo runtime disposed")
                return await action()
            self._operation_epoch = epoch
            self._check_alive()
            try:
                return await action()
            except asyncio.CancelledError:
                if self._status["phase"] == "bootstrapping":
                    self._publish(phase="idle", progressMessage=None)
                raise
            except Exception as error:
                if epoch == self._epoch and self._status["phase"] != "ready":
                    self._publish(phase="error", progressMessage=None, error=str(error))
                raise

    async def _ensure_started(self) -> Status:
        if self._server is not None and self._status["phase"] == "ready":
            if time.monotonic() - self._last_verified <= 10:
                return self.status
            health = await self._health(self._status["baseUrl"], BUSY_SECONDS)
            if health and self._server is not None:
                return self.status
        if not self._status["venvReady"]:
            await self._bootstrap()
        return await self._start()

    async def _run_command(
        self, command: list[str], label: str, *, probe: bool = False
    ) -> None:
        """Run an installer step in its own process group, showing its latest output line.
        A probe only prints a version, so killing its group leaves nothing behind.
        """
        self._check_alive()
        process = await asyncio.create_subprocess_exec(
            *command,
            cwd=self._data_dir,
            env=child_environment(os.environ, installer=True),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            start_new_session=True,
            pass_fds=self._inherited(),
        )
        self._installer = process
        finished = False
        tail = b""
        try:
            self._check_alive()
            assert process.stdout is not None
            next_progress = 0.0
            while chunk := await process.stdout.read(4096):
                tail = (tail + chunk)[-2000:]
                if time.monotonic() >= next_progress:
                    next_progress = time.monotonic() + 0.15
                    lines = tail.decode(errors="replace").strip().splitlines()
                    self._publish(progressMessage=lines[-1] if lines else None)
            code = await process.wait()
            finished = True
            if code < 0 and not probe:
                self._uncertain_descendants = True
            self._check_alive()
            if code:
                raise RuntimeError(f"{label} failed: {tail.decode(errors='replace')}")
        finally:
            if not finished:
                if probe:
                    kill_group(process)
                else:
                    self._force_stop(process)
                await process.communicate()
            self._installer = None

    def _inherited(self) -> tuple[int, ...]:
        return () if self._lock_descriptor is None else (self._lock_descriptor,)

    def _force_stop(self, process: asyncio.subprocess.Process) -> None:
        # Detached descendants may outlive even a successful group kill.
        self._uncertain_descendants = True
        kill_group(process)

    async def _resolve_installer(self) -> Installer | None:
        return await resolve_python_installer(self._probe)

    async def _probe(self, command: list[str]) -> bool:
        try:
            async with asyncio.timeout(PROBE_SECONDS):
                await self._run_command(
                    command, "Checking Python environment", probe=True
                )
        except OSError, RuntimeError, TimeoutError:
            self._check_alive()
            return False
        return True

    async def _install_with(
        self, packages: list[str], installer: Installer, python: Path
    ) -> None:
        self._publish(packageManager=installer.kind)
        if installer.kind == "uv":
            await self._run_command(
                [
                    *installer.command,
                    "pip",
                    "install",
                    "--python",
                    str(python),
                    *packages,
                ],
                "uv pip",
            )
            return
        pip = [str(python), "-I", "-m", "pip"]
        if not await self._probe([*pip, "--version"]):
            self._publish(
                progressMessage="Bootstrapping pip inside virtual environment…"
            )
            await self._run_command(
                [str(python), "-I", "-m", "ensurepip", "--upgrade"],
                "python -m ensurepip",
            )
        await self._run_command(
            [*pip, "install", "--disable-pip-version-check", "--no-input", *packages],
            "pip install",
        )

    async def _bootstrap(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        installer = await self._resolve_installer()
        self._check_alive()
        if installer is None:
            raise RuntimeError(
                "Neither uv nor Python 3.10+ (with venv) was found on PATH. Install uv "
                "(recommended, https://docs.astral.sh/uv/) or Python 3.10+ with pip, then retry."
            )
        self._publish(
            phase="ready" if self._status["phase"] == "ready" else "bootstrapping",
            packageManager=installer.kind,
            error=None,
            progressMessage=f"Preparing Python environment with {installer.kind}…",
        )
        if not self._python.exists():
            directory = str(self._data_dir / self._env.active)
            if installer.kind == "uv":
                # --allow-existing repairs a venv whose interpreter was upgraded away.
                venv = [*installer.command, "venv", "--allow-existing"]
                try:
                    await self._run_command(
                        [*venv, "--python", "3.13", directory], "uv venv"
                    )
                except RuntimeError:
                    await self._run_command([*venv, directory], "uv venv")
            else:
                await self._run_command(
                    [*installer.command, "-I", "-m", "venv", directory],
                    "python -m venv",
                )
        # The notebook server uses marimo's version-specific internal API.
        packages = [
            f"marimo=={MARIMO_VERSION}" if name == "marimo" else name
            for name in DEFAULT_PACKAGES
        ]
        await self._install_with(packages, installer, self._python)
        self._marker.write_text(installer.kind, encoding="utf-8")
        self._publish(venvReady=True, progressMessage=None)

    def _permitted(self, names: tuple[str, ...] | set[str]) -> bool:
        extra = self._settings.get("allowedExtraPackages", [])
        allowed = {_canonical(name) for name in (*DEFAULT_PACKAGES, *extra)}
        return all(_canonical(name) in allowed for name in names)

    def _require_permitted(self, names: tuple[str, ...] | set[str]) -> None:
        if not self._permitted(names):
            raise RuntimeError(
                "Staged package no longer approved. The active environment was not replaced."
            )

    async def _install(self, requested: set[str]) -> Status:
        self._require_permitted(requested)
        if not self._status["venvReady"]:
            await self._bootstrap()
        if self._status["phase"] != "ready":
            await self._start()
        self._require_permitted(requested)
        installed = {_canonical(name) for name in self._status["installedPackages"]}
        names = requested - installed
        if not names:
            return self.status
        if self._env.pending:
            if names <= set(self._env.packages):
                return self.status
            raise RuntimeError(
                "A package installation is staged. Restart or discard it in settings before staging more."
            )
        self._publish(progressMessage=f"Staging {', '.join(sorted(names))}…")
        try:
            await self._stage(sorted(names))
        finally:
            if self._status["progressMessage"] is not None:
                self._publish(progressMessage=None)
        return self.status

    async def _stage(self, names: list[str]) -> None:
        """Build the candidate at its permanent path, since moving a venv breaks it."""
        installer = await self._resolve_installer()
        if installer is None:
            raise RuntimeError("No usable package manager")
        name = f".venv-g-{secrets.token_hex(12)}"
        directory = self._data_dir / name
        python = env_python(self._data_dir, name)
        constraints = directory / ".lh-requirements.txt"
        active = str(self._python)
        directory.mkdir()
        try:
            if installer.kind == "uv":
                await self._run_command(
                    [
                        *installer.command,
                        "venv",
                        "--python",
                        active,
                        "--allow-existing",
                        str(directory),
                    ],
                    "uv venv",
                )
            else:
                await self._run_command(
                    [active, "-I", "-m", "venv", str(directory)], "python -m venv"
                )
            await self._run_command(
                [active, "-I", "-c", _FREEZE, str(constraints)],
                "Pin active dependencies",
            )
            self._require_permitted(set(names))
            await self._install_with(
                ["--only-binary=:all:", "-r", str(constraints), *names],
                installer,
                python,
            )
            check = (
                [*installer.command, "pip", "check", "--python", str(python)]
                if installer.kind == "uv"
                else [str(python), "-I", "-m", "pip", "check"]
            )
            await self._run_command(check, "pip check")
            await self._run_command(
                [str(python), "-I", "-c", _VERIFY], "Verify staged runtime"
            )
            self._check_alive()
            self._require_permitted(set(names))
            (directory / MARKER).write_text(installer.kind, encoding="utf-8")
            pointer = EnvPointer(self._env.active, name, tuple(names))
            write_env_pointer(self._data_dir, pointer)
            self._env = pointer
        except BaseException:
            await self._remove_generation(name)
            raise
        self._publish(pendingPackages=list(names))

    async def _remove_generation(self, name: str) -> None:
        """Delete one superseded generation; directories are never discovered by scanning."""
        in_use = (self._env.active, self._env.pending, self._running_generation)
        if (
            self._uncertain_descendants
            or not GENERATION.fullmatch(name)
            or name in in_use
        ):
            return
        directory = self._data_dir / name
        try:
            if not stat.S_ISDIR(directory.lstat().st_mode):
                raise OSError("Not a managed directory")
            # A redirected active environment must never lose its target.
            if (self._data_dir / self._env.active).is_symlink():
                raise OSError("Redirected active directory")
            await asyncio.to_thread(shutil.rmtree, directory)
        except FileNotFoundError:
            pass
        except OSError:
            logger.warning("Marimo left an unused environment on disk: %s", name)

    async def _clear_pending(self) -> Status:
        pending = self._env.pending
        if pending is None:
            return self.status
        pointer = EnvPointer(self._env.active)
        write_env_pointer(self._data_dir, pointer)
        self._env = pointer
        self._publish(pendingPackages=[])
        await self._remove_generation(pending)
        return self.status

    async def _clear_revoked(self) -> Status:
        if self._env.pending and not self._permitted(self._env.packages):
            return await self._clear_pending()
        return self.status

    async def _restart(self) -> Status:
        previous = self._env
        if previous.pending:
            self._require_permitted(previous.packages)
        await self._stop()
        if previous.pending is None:
            if not self._status["venvReady"]:
                await self._bootstrap()
            return await self._start()
        adopted = EnvPointer(previous.pending)
        try:
            ready = await self._start(previous.packages, adopted.active)
            self._check_alive()
            self._require_permitted(previous.packages)
            write_env_pointer(self._data_dir, adopted)
        except Exception:
            if not self._closed and self._operation_epoch == self._epoch:
                await self._start()
            raise
        self._env = adopted
        self._publish(**(ready | {"pendingPackages": []}))
        if self.before_environment_removed is not None:
            await self.before_environment_removed()
        await self._remove_generation(previous.active)
        return self.status

    async def _health(self, base_url: str, timeout: float) -> dict[str, Any] | None:
        try:
            async with local_client() as client, asyncio.timeout(timeout):
                response = await client.get(
                    f"{base_url}/lh-api/health", timeout=timeout
                )
            instance = hashlib.sha256(self._secret.encode()).hexdigest()
            if (
                response.status_code == 200
                and response.headers.get("x-lh-instance") == instance
            ):
                health = response.json()
                if health.get("ok"):
                    self._last_verified = time.monotonic()
                    return health
        except httpx.HTTPError, TimeoutError, ValueError:
            pass  # A failed probe is expected until the server binds its socket.
        return None

    async def _start(
        self, promotion: tuple[str, ...] = (), generation: str | None = None
    ) -> Status:
        """Launch the server. A promotion is returned unpublished until the pointer commits."""
        generation = generation or self._env.active
        if self._server is not None:
            await self._stop()
        self._check_alive()
        port = free_port()
        self._require_permitted(promotion)
        capability = secrets.token_hex(32)
        base_url = f"http://{HOST}:{port}/r/{capability}"
        include_code, ttl = self._launch_options()
        self._launched_with = (include_code, ttl)
        self._publish(
            phase="starting",
            port=port,
            baseUrl=None,
            progressMessage="Starting marimo…",
            error=None,
        )
        process = await asyncio.create_subprocess_exec(
            str(env_python(self._data_dir, generation)),
            "-I",
            "-X",
            "utf8",
            str(SERVER_SCRIPT),
            str(port),
            "true" if include_code else "false",
            str(ttl),
            str(MATH_DIRECTORY),
            "-",  # The capability goes by environment: argv is visible to other users.
            cwd=self._data_dir,
            env=child_environment(os.environ)
            | {
                "LH_MARIMO_SECRET": self._secret,
                "LH_MARIMO_CAPABILITY": capability,
                "LH_MARIMO_LOCK_FD": str(self._lock_descriptor),
                "PYTHONUTF8": "1",
                "MPLBACKEND": "Agg",
                "OMP_NUM_THREADS": "1",
                "OPENBLAS_NUM_THREADS": "1",
                "MKL_NUM_THREADS": "1",
                "NUMEXPR_NUM_THREADS": "1",
            },
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
            pass_fds=self._inherited(),
        )
        self._server = process
        self._running_generation = generation
        log: list[str] = [""]
        self._watcher = asyncio.create_task(self._watch(process, capability, log))
        try:
            deadline = time.monotonic() + STARTUP_SECONDS
            while time.monotonic() < deadline and self._server is process:
                self._check_alive()
                health = await self._health(base_url, 1.2)
                if health and self._server is process:
                    self._check_alive()
                    if promotion:
                        self._require_permitted(promotion)
                        found = {_canonical(name) for name in health["packages"]}
                        if not {_canonical(name) for name in promotion} <= found:
                            raise RuntimeError(
                                "Staged runtime missing a requested package"
                            )
                    ready = self.status | {
                        "phase": "ready",
                        "baseUrl": base_url,
                        "marimoVersion": health["marimoVersion"],
                        "installedPackages": health["packages"],
                        "progressMessage": None,
                        "error": None,
                    }
                    return ready if promotion else self._publish(**ready)
                await asyncio.sleep(0.12)
            self._check_alive()
            await self._stop()
            raise RuntimeError(f"Marimo failed to start: {log[0]}")
        except BaseException:
            await self._stop()
            raise

    async def _watch(
        self,
        process: asyncio.subprocess.Process,
        capability: str,
        log: list[str],
    ) -> None:
        """Drain stderr and record the exit. The capability and secret never reach status."""
        credentials = re.compile(f"{capability}|{self._secret}", re.IGNORECASE)
        assert process.stderr is not None
        while chunk := await process.stderr.read(4096):
            text = log[0] + chunk.decode(errors="replace")
            text = re.sub(
                r"/r/(?:<cap>)?[a-f0-9]+", "/r/<cap>", text, flags=re.IGNORECASE
            )
            log[0] = credentials.sub("<redacted>", text)[-1800:]
        code = await process.wait()
        if self._server is not process:
            return
        # Status 73 after our request is the server's receipt that validators were cleaned up.
        if self._expected_stop is not process or code != 73:
            self._uncertain_descendants = True
        self._server = None
        self._running_generation = None
        self._launched_with = None
        if self._status["phase"] != "idle":
            self._publish(
                phase="error",
                port=None,
                baseUrl=None,
                progressMessage=None,
                error=log[0] or f"Marimo exited ({code})",
            )

    async def _stop(self) -> None:
        """A cancelled caller never leaves the server half stopped."""
        await asyncio.shield(asyncio.create_task(self._stop_server()))

    async def _stop_server(self) -> None:
        async with self._stop_lock:
            process, watcher = self._server, self._watcher
            self._publish(
                phase="idle",
                port=None,
                baseUrl=None,
                error=None,
                progressMessage=None,
            )
            if process is None or watcher is None:
                return
            self._expected_stop = process
            assert process.stdin is not None
            process.stdin.write(b"Q")
            process.stdin.close()
            done, _ = await asyncio.wait({watcher}, timeout=STOP_SECONDS)
            if done:
                return
            self._force_stop(process)
            done, _ = await asyncio.wait({watcher}, timeout=3)
            if not done:
                message = "Marimo did not exit after forced shutdown"
                self._publish(phase="error", error=message)
                raise RuntimeError(message)

    async def _post(
        self, route: str, code: str, settings: Settings, *, timeout: float
    ) -> httpx.Response:
        epoch = self._epoch
        status = await self.ensure_ready(settings)
        if self._closed or epoch != self._epoch:
            raise RuntimeError("Trusted local Python is disabled")
        async with local_client() as client, asyncio.timeout(timeout):
            return await client.post(
                f"{status['baseUrl']}/lh-api/{route}",
                json={"code": code},
                headers={"X-LH-Secret": self._secret},
                timeout=timeout,
            )
