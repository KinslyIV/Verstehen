"""One notebook server per project, run in the project's own Python environment.
Nothing here syncs, locks or creates a project's venv: uv only layers marimo on top of it."""

import asyncio
import atexit
import contextlib
import hashlib
import logging
import os
import re
import secrets
import shutil
import signal
import time
from collections.abc import AsyncIterator, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .environment import child_environment
from .runtime import (
    HOST,
    MARIMO_VERSION,
    MATH_DIRECTORY,
    SERVER_SCRIPT,
    Runtime,
    free_port,
    kill_group,
    local_client,
    uv_commands,
)

logger = logging.getLogger(__name__)

IDLE_STOP_SECONDS = 15 * 60
POLL_SECONDS = 10.0
START_SECONDS = 120.0
STOP_SECONDS = 5.0
REQUEST_SECONDS = 90.0
VALIDATOR_GROUPS = "validator-groups"
TRUST_OFF = "Trusted local Python is disabled"
UNVERIFIED = (
    "A project notebook server could not be verified as stopped, so the notebook "
    "environment stays locked. Restart Verstehen before enabling this plugin again."
)
NO_VENV = "the project has no .venv"
NO_UV = "uv was not found"
PROJECT_NOTE = "Running in the project's own virtual environment."


@dataclass(frozen=True)
class Launch:
    """The command that starts a server's Python, and what the learner is told about it."""

    command: list[str]
    environment: str
    note: str


def project_python(folder: Path) -> Path | None:
    """The Python of the project's `.venv`, when it is a working virtual environment."""
    venv = folder / ".venv"
    python = venv / "bin" / "python"
    return python if (venv / "pyvenv.cfg").is_file() and python.exists() else None


def find_uv() -> str | None:
    for command in uv_commands():
        found = shutil.which(command)
        if found:
            return found
    return None


def key_for(folder: Path) -> str:
    return hashlib.sha256(str(folder).encode()).hexdigest()[:16]


class ProjectServer:
    """A running server and what is published on it; the host calls its private routes."""

    def __init__(
        self,
        folder: Path,
        launch: Launch,
        process: asyncio.subprocess.Process,
        port: int,
        capability: str,
        secret: str,
        scratch: Path,
    ) -> None:
        self.folder = folder
        self.scratch = scratch
        self.instance = scratch.name
        self.busy = 0
        self.launch = launch
        self.process = process
        self.port = port
        self.capability = capability
        self.secret = secret
        self.tokens: dict[str, str] = {}
        self.stopping = False
        self.watcher: asyncio.Task[None] | None = None
        self.supervisor: asyncio.Task[None] | None = None
        self.log = [""]

    @property
    def origin(self) -> str:
        return f"http://{HOST}:{self.port}"

    @property
    def alive(self) -> bool:
        return self.process.returncode is None and not self.stopping

    def url(self, notebook_id: str) -> str | None:
        token = self.tokens.get(notebook_id)
        return None if token is None else f"{self.origin}/n/{token}/"

    async def call(
        self, route: str, body: object = None, timeout: float = 10.0
    ) -> dict[str, Any]:
        async with local_client() as client:
            url = f"{self.origin}/r/{self.capability}/lh-api/{route}"
            headers = {"X-LH-Secret": self.secret}
            if body is None:
                response = await client.get(url, headers=headers, timeout=timeout)
            else:
                response = await client.post(
                    url, json=body, headers=headers, timeout=timeout
                )
        data = response.json()
        if response.status_code != 200:
            raise RuntimeError(
                data.get("error") or f"Notebook server answered {response.status_code}"
            )
        return data

    async def validate(self, code: str, filename: str) -> dict[str, Any]:
        """The server's check of a notebook; a service failure is reported in the result."""
        try:
            return await self.call(
                "validate",
                {"code": code, "filename": filename},
                timeout=REQUEST_SECONDS,
            )
        except Exception as error:
            return {
                "ok": False,
                "stage": "server",
                "error": str(error) or type(error).__name__,
                "warnings": [],
            }

    async def publish(self, notebook_id: str, copy: Path) -> str:
        """Serve `copy` for the notebook, behind the notebook's own token; returns its URL."""
        token = self.tokens.setdefault(notebook_id, secrets.token_hex(32))
        await self.call("publish", {"token": token, "path": str(copy)})
        return f"{self.origin}/n/{token}/"

    async def unpublish(self, notebook_id: str) -> None:
        token = self.tokens.pop(notebook_id, None)
        if token is not None and self.alive:
            await self.call("unpublish", {"token": token})


class ProjectServers:
    """Starts, supervises and stops the project servers; trust and the plugin's life end them all."""

    def __init__(
        self,
        data_directory: Path,
        runtime: Runtime,
        settings: Callable[[], Mapping[str, Any]],
        keep_alive: Callable[[], None],
        notify: Callable[[], None],
        *,
        poll_seconds: float = POLL_SECONDS,
        idle_seconds: float = IDLE_STOP_SECONDS,
        start_seconds: float = START_SECONDS,
    ) -> None:
        self.directory = data_directory.resolve() / "project-servers"
        shutil.rmtree(self.directory, ignore_errors=True)
        self.copies = data_directory.resolve() / "code-notebooks"
        self.runtime = runtime
        self.settings = settings
        self.keep_alive = keep_alive
        self.notify = notify
        self.poll_seconds = poll_seconds
        self.idle_seconds = idle_seconds
        self.start_seconds = start_seconds
        self.servers: dict[Path, ProjectServer] = {}
        self.starting: set[ProjectServer] = set()
        self.locks: dict[Path, asyncio.Lock] = {}
        self.epoch = 0
        self.closed = False
        self.unverified = False
        runtime.before_environment_removed = self.stop_fallbacks
        atexit.register(self.kill_all)

    def running(self, folder: Path) -> ProjectServer | None:
        server = self.servers.get(folder.resolve())
        return server if server and server.alive else None

    async def ensure(self, folder: Path) -> ProjectServer:
        """The running server of this project, started first when there is none."""
        key = folder.resolve()
        epoch = self.epoch
        async with self.locks.setdefault(key, asyncio.Lock()):
            server = self.running(key)
            if server:
                return server
            self.check_open(epoch)
            server = await self.launch(key)
            if self.closed or epoch != self.epoch:
                await self.stop(server)
                raise RuntimeError(TRUST_OFF)
            self.servers[key] = server
            server.supervisor = asyncio.create_task(self.supervise(server))
            self.notify()
            return server

    @asynccontextmanager
    async def use(self, folder: Path) -> AsyncIterator[ProjectServer]:
        """The project's server, kept from the idle stop while the caller checks or opens."""
        server = await self.ensure(folder)
        server.busy += 1
        try:
            yield server
        finally:
            server.busy -= 1

    def check_open(self, epoch: int) -> None:
        if self.closed or epoch != self.epoch:
            raise RuntimeError(TRUST_OFF)

    async def plan(self, folder: Path) -> Launch:
        python, uv = project_python(folder), find_uv()
        if python and uv:
            command = [uv, "run", "--no-project", "--python", str(python)]
            command += ["--with", f"marimo=={MARIMO_VERSION}", "--", "python"]
            return Launch(command, "project", PROJECT_NOTE)
        reason = NO_VENV if python is None else NO_UV
        own = await self.runtime.ensure_environment(self.settings())
        note = (
            f"Running in Marimo Visualizer's own environment, because {reason}. "
            "Only the packages approved in its settings are available."
        )
        return Launch([str(own)], "plugin", note)

    async def launch(self, folder: Path) -> ProjectServer:
        plan = await self.plan(folder)
        port = free_port(0)
        capability, secret = secrets.token_hex(24), secrets.token_hex(32)
        include_code = bool(self.settings().get("includeCode", True))
        ttl = int(self.settings().get("sessionTtlSeconds", 300))
        # Each run has its own: a server still stopping must not see its successor's validators.
        scratch = self.directory / key_for(folder) / secrets.token_hex(8)
        scratch.mkdir(parents=True)
        descriptor = self.runtime.lock_descriptor
        process = await asyncio.create_subprocess_exec(
            *plan.command,
            "-I",
            "-X",
            "utf8",
            str(SERVER_SCRIPT),
            "project",
            str(port),
            "true" if include_code else "false",
            str(ttl),
            str(MATH_DIRECTORY),
            str(folder),
            str(scratch),
            str(self.copies),
            cwd=folder,
            env=child_environment(os.environ, installer=True)
            | {
                "LH_MARIMO_SECRET": secret,
                "LH_MARIMO_CAPABILITY": capability,
                "LH_MARIMO_LOCK_FD": str(descriptor),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUTF8": "1",
            },
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
            pass_fds=() if descriptor is None else (descriptor,),
        )
        server = ProjectServer(folder, plan, process, port, capability, secret, scratch)
        server.watcher = asyncio.create_task(self.watch(server))
        self.starting.add(server)
        try:
            await self.wait_until_healthy(server)
        except BaseException:
            await self.stop(server)
            raise
        finally:
            self.starting.discard(server)
        return server

    async def wait_until_healthy(self, server: ProjectServer) -> None:
        instance = hashlib.sha256(server.secret.encode()).hexdigest()
        deadline = time.monotonic() + self.start_seconds
        while time.monotonic() < deadline and server.process.returncode is None:
            try:
                async with local_client() as client, asyncio.timeout(1.5):
                    response = await client.get(
                        f"{server.origin}/r/{server.capability}/lh-api/health"
                    )
                if (
                    response.status_code == 200
                    and response.headers.get("x-lh-instance") == instance
                ):
                    return
            except Exception:
                pass  # Expected until the server binds its socket.
            await asyncio.sleep(0.15)
        if server.watcher:
            await asyncio.wait({server.watcher}, timeout=1)
        raise RuntimeError(
            f"The notebook server failed to start: {server.log[0] or 'no output'}"
        )

    async def watch(self, server: ProjectServer) -> None:
        """Record the exit and end whatever the server left behind; the log drains meanwhile."""
        process = server.process
        drain = asyncio.create_task(self.drain(server))
        code = await process.wait()
        self.reap(server)
        shutil.rmtree(server.scratch, ignore_errors=True)
        if not (server.stopping and code == 73):
            self.runtime.note_uncertain_descendants()
        if self.servers.get(server.folder) is server:
            del self.servers[server.folder]
            self.notify()
        await asyncio.wait({drain}, timeout=2)
        drain.cancel()

    async def drain(self, server: ProjectServer) -> None:
        """Keep the server's stderr, with the secrets and notebook links hidden."""
        hidden = re.compile(f"{server.capability}|{server.secret}", re.IGNORECASE)
        assert server.process.stderr is not None
        while chunk := await server.process.stderr.read(4096):
            text = server.log[0] + chunk.decode(errors="replace")
            text = re.sub(r"/(?:r|n)/[a-f0-9]{16,}", "/<hidden>", text, flags=re.I)
            server.log[0] = hidden.sub("<redacted>", text)[-1800:]

    def reap(self, server: ProjectServer) -> None:
        """Kill what a stopped server left: its own group, and the group of each validator."""
        kill_group(server.process)
        listing = server.scratch / VALIDATOR_GROUPS
        for entry in listing.glob("*") if listing.is_dir() else ():
            if entry.name.isdigit():
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(int(entry.name), signal.SIGKILL)
            entry.unlink(missing_ok=True)

    async def supervise(self, server: ProjectServer) -> None:
        """Keep the backend up while a notebook is open or checked; stop the idle server."""
        while server.alive:
            await asyncio.sleep(self.poll_seconds)
            try:
                status = await server.call("status")
            except Exception:
                continue
            if status["idleSeconds"] >= self.idle_seconds and not server.busy:
                await self.stop(server)
                return
            # An idle server alone never keeps the backend: it ends when the backend does.
            if status["open"] or server.busy:
                self.keep_alive()

    async def stop(self, server: ProjectServer) -> None:
        """Ask the server to stop, then force its whole process group; never half done."""
        server.stopping = True
        await asyncio.shield(asyncio.create_task(self.stop_now(server)))

    async def stop_now(self, server: ProjectServer) -> None:
        process, watcher = server.process, server.watcher
        server.stopping = True
        current = asyncio.current_task()
        if server.supervisor and server.supervisor is not current:
            server.supervisor.cancel()
        if process.returncode is None:
            assert process.stdin is not None
            process.stdin.write(b"Q")
            process.stdin.close()
            if watcher is not None:
                done, _ = await asyncio.wait({watcher}, timeout=STOP_SECONDS)
                if not done:
                    self.runtime.note_uncertain_descendants()
                    self.unverified = True
                    self.reap(server)
                    await asyncio.wait({watcher}, timeout=3)
        self.reap(server)
        if self.servers.get(server.folder) is server:
            del self.servers[server.folder]
            self.notify()

    async def stop_all(self) -> None:
        """Trust was withdrawn or the plugin is ending: stop every server and fail work in flight."""
        self.epoch += 1
        for server in [*self.servers.values(), *self.starting]:
            await self.stop(server)

    async def stop_fallbacks(self) -> None:
        """Stop the servers that run in the plugin's own environment, which is about to change."""
        for server in [*self.servers.values(), *self.starting]:
            if server.launch.environment == "plugin":
                await self.stop(server)

    def kill_all(self) -> None:
        """The last resort when the backend exits without having stopped them."""
        for server in [*self.servers.values(), *self.starting]:
            if server.process.returncode is None:
                self.reap(server)

    async def close(self) -> None:
        self.closed = True
        await self.stop_all()
        atexit.unregister(self.kill_all)
        if self.unverified:
            raise RuntimeError(UNVERIFIED)
