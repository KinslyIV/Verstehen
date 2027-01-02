import asyncio
import base64
import fcntl
import json
import logging
import os
import re
import shlex
import socket
import subprocess
import sys
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Literal, Protocol, cast
from urllib.parse import urlsplit
from uuid import uuid4

import httpx2
from pydantic import BaseModel, Field

from verstehen.providers.chatgpt.callback_port import CallbackPort, CallbackPortBusy
from verstehen.providers.chatgpt.sign_in import SignInStarted, SignInStatus
from verstehen.store.sync import SyncStore
from verstehen.sync.service import ConnectionSnapshot, SyncService

if TYPE_CHECKING:
    import asyncssh

logger = logging.getLogger(__name__)

SERVER_PYTHON = "3.14"

NAME_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
OAUTH_CALLBACK_PORT = 1455
LOCAL_HOST = "127.0.0.1"

STEP_LABELS = {
    "ssh_connect": "Verify SSH host key and connect",
    "check_env": "Check Linux architecture and systemd --user",
    "install_uv": "Ensure uv package manager is installed",
    "upload_bundle": "Upload Verstehen server bundle",
    "install_venv": f"Install Python {SERVER_PYTHON} virtual environment",
    "configure_systemd": "Configure and start systemd user service",
    "health_check": "Verify server health over Tailscale HTTP",
    "pair_device": "Mint laptop device token and enable sync",
}

InstallStepId = Literal[
    "ssh_connect",
    "check_env",
    "install_uv",
    "upload_bundle",
    "install_venv",
    "configure_systemd",
    "health_check",
    "pair_device",
]
InstallStepStatus = Literal["pending", "running", "done", "warning", "failed"]
InstallState = Literal["idle", "running", "host_key_required", "complete", "failed"]
InstallMode = Literal["install", "update"]
InstallErrorCode = Literal[
    "host_key_mismatch",
    "ssh_auth_failed",
    "ssh_password_required",
    "ssh_unreachable",
    "unsupported_env",
    "install_failed",
]


class ServerSetupError(Exception):
    """A server setup or proxied request failure; the app answers with its status and code."""

    def __init__(self, status_code: int, message: str, *, code: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.code = code


class _FixedStatusError(ServerSetupError):
    """A failure whose HTTP status and error code are fixed by its class."""

    status_code: int
    code: str | None

    def __init__(self, message: str):
        super().__init__(self.status_code, message, code=self.code)


class SshAuthError(_FixedStatusError):
    status_code, code = 401, "ssh_auth_failed"


class SshPasswordRequiredError(SshAuthError):
    code = "ssh_password_required"


class SshUnreachableError(_FixedStatusError):
    status_code, code = 502, "ssh_unreachable"


class HostKeyMismatchError(_FixedStatusError):
    status_code, code = 409, "host_key_mismatch"


class HostKeyRevokedError(HostKeyMismatchError):
    pass


class InstallBusyError(_FixedStatusError):
    status_code, code = 409, "install_busy"


class ServerOAuthBusyError(_FixedStatusError):
    status_code, code = 409, "oauth_busy"


class ServerOAuthCancelledError(_FixedStatusError):
    status_code, code = 409, "oauth_cancelled"


class HostKeyChallenge(BaseModel):
    host: str
    ssh_port: int
    key_type: str
    fingerprint_sha256: str


class InstallStep(BaseModel):
    id: InstallStepId
    label: str
    status: InstallStepStatus = "pending"
    detail: str | None = None


class ServerInstallStatus(BaseModel):
    state: InstallState = "idle"
    mode: InstallMode = "install"
    steps: list[InstallStep] = Field(default_factory=list)
    logs: list[str] = Field(default_factory=list)
    host_key: HostKeyChallenge | None = None
    error: str | None = None
    error_code: InstallErrorCode | None = None


class ServerInstallInput(BaseModel):
    host: str
    server_port: int = Field(default=8420, ge=1, le=65535)
    ssh_user: str
    ssh_port: int = Field(default=22, ge=1, le=65535)
    ssh_password: str | None = Field(default=None, repr=False)
    device_name: str = "Laptop"
    mode: InstallMode = "install"


class ServerChatGPTSignInInput(BaseModel):
    account_id: str | None = None
    ssh_user: str | None = None
    ssh_port: int | None = Field(default=None, ge=1, le=65535)
    ssh_password: str | None = Field(default=None, repr=False)


class ServerSignInStarted(BaseModel):
    state: Literal["started"] = "started"
    sign_in: SignInStarted
    ssh_user: str
    ssh_port: int


class ServerSignInHostKeyRequired(BaseModel):
    state: Literal["host_key_required"] = "host_key_required"
    host_key: HostKeyChallenge
    ssh_user: str
    ssh_port: int


class ServerSignInPasswordRequired(BaseModel):
    state: Literal["ssh_password_required"] = "ssh_password_required"
    ssh_user: str | None = None
    ssh_port: int


ServerSignInResponse = Annotated[
    ServerSignInStarted | ServerSignInHostKeyRequired | ServerSignInPasswordRequired,
    Field(discriminator="state"),
]


class ProbedHostKey(BaseModel):
    key_type: str
    fingerprint_sha256: str
    public_key_data: str
    addresses: list[str] = Field(default_factory=list)


class SshCommandResult(BaseModel):
    exit_status: int
    stdout: str = ""
    stderr: str = ""


class SshSession(Protocol):
    async def run(
        self, command: str, *, timeout: float = 120.0
    ) -> SshCommandResult: ...
    async def upload_files(self, local_paths: list[Path], remote_dir: str) -> None: ...
    async def forward(self, port: int) -> None: ...
    async def close(self) -> None: ...


class SshBackend(Protocol):
    async def probe_host_key(
        self, host: str, port: int, *, known_hosts_path: Path | None = None
    ) -> ProbedHostKey: ...

    async def connect(
        self,
        host: str,
        port: int,
        username: str,
        password: str | None,
        *,
        known_hosts_path: Path,
    ) -> SshSession: ...


def _validate_name(value: str, message: str) -> str:
    cleaned = value.strip()
    if not NAME_PATTERN.fullmatch(cleaned):
        raise ServerSetupError(400, message)
    return cleaned


def validate_host(host: str) -> str:
    return _validate_name(host, "Host must be a valid Tailscale IP or hostname.")


def validate_ssh_user(ssh_user: str) -> str:
    return _validate_name(
        ssh_user, "SSH username must contain only letters, digits, '.', '_', or '-'."
    )


async def _close_quietly(session: SshSession) -> None:
    with suppress(Exception):
        await session.close()


def _last_line(text: str, default: str = "") -> str:
    lines = text.strip().splitlines()
    return lines[-1] if lines else default


def json_object(response: httpx2.Response) -> dict:
    """The response body as a JSON object, or an empty one for any other body."""
    try:
        payload = response.json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _direct_client() -> httpx2.AsyncClient:
    return httpx2.AsyncClient(trust_env=False)


def _default_known_hosts() -> Path:
    return Path.home() / ".ssh" / "known_hosts"


def _host_key_challenge(
    probed: ProbedHostKey, host: str, port: int
) -> HostKeyChallenge:
    return HostKeyChallenge(
        host=host,
        ssh_port=port,
        key_type=probed.key_type,
        fingerprint_sha256=probed.fingerprint_sha256,
    )


def _match_known_hosts(
    known_hosts: asyncssh.SSHKnownHosts, host: str, addresses: list[str], port: int
) -> tuple[list[asyncssh.SSHKey], list[asyncssh.SSHKey]]:
    """Union the trusted and revoked keys matching the host name and each peer address."""
    trusted: list[asyncssh.SSHKey] = []
    revoked: list[asyncssh.SSHKey] = []
    for address in addresses or [""]:
        matched_trusted, _authorities, matched_revoked, *_ = known_hosts.match(
            host, address, port
        )
        trusted.extend(matched_trusted)
        revoked.extend(matched_revoked)
    return trusted, revoked


def _read_known_hosts(path: Path) -> asyncssh.SSHKnownHosts:
    import asyncssh

    try:
        return asyncssh.read_known_hosts(str(path))
    except ValueError as error:
        raise ServerSetupError(400, str(error)) from error


def trusted_host_key_algs(
    known_hosts_path: Path, host: str, addresses: list[str], port: int
) -> list[str]:
    """Signature algorithms of the trusted keys for this host, for the real connect to prefer."""
    if not known_hosts_path.is_file():
        return []
    known_hosts = _read_known_hosts(known_hosts_path)
    trusted, _revoked = _match_known_hosts(known_hosts, host, addresses, port)
    algs: list[str] = []
    for key in trusted:
        for alg in key.sig_algorithms:
            name = alg.decode("ascii")
            if name not in algs:
                algs.append(name)
    return algs


def verify_known_host(
    probed: ProbedHostKey,
    host: str,
    port: int,
    known_hosts_path: Path,
) -> Literal["trusted"] | HostKeyChallenge:
    """Match the probed key with AsyncSSH's known_hosts rules: trusted, challenge, or raise."""
    import asyncssh

    if not known_hosts_path.is_file():
        return _host_key_challenge(probed, host, port)
    probed_data = asyncssh.import_public_key(probed.public_key_data).public_data
    known_hosts = _read_known_hosts(known_hosts_path)
    trusted, revoked = _match_known_hosts(known_hosts, host, probed.addresses, port)
    if any(key.public_data == probed_data for key in revoked):
        raise HostKeyRevokedError(
            f"The SSH host key for {host}:{port} is revoked in {known_hosts_path}. "
            "Refusing to connect."
        )
    if any(key.public_data == probed_data for key in trusted):
        return "trusted"
    if trusted:
        raise HostKeyMismatchError(
            f"SSH host key for {host}:{port} does not match {known_hosts_path}. "
            "Refusing to connect to protect against a MITM attack."
        )
    return _host_key_challenge(probed, host, port)


def _append_known_host(probed: ProbedHostKey, host: str, port: int, path: Path) -> None:
    """Under a file lock, re-check and append the entry, leaving other lines untouched."""
    created_dir = not path.parent.exists()
    path.parent.mkdir(parents=True, exist_ok=True)
    if created_dir:
        os.chmod(path.parent, 0o700)
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.fchmod(fd, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX)
        if verify_known_host(probed, host, port, path) == "trusted":
            return
        size = os.fstat(fd).st_size
        needs_newline = size > 0 and os.pread(fd, 1, size - 1) != b"\n"
        host_entry = host if port == 22 else f"[{host}]:{port}"
        public_key = probed.public_key_data.strip()
        if not public_key.startswith(probed.key_type):
            public_key = f"{probed.key_type} {public_key}"
        line = f"{'\n' if needs_newline else ''}{host_entry} {public_key}\n"
        os.write(fd, line.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)


async def trust_host_key(
    ssh_backend: SshBackend,
    host: str,
    ssh_port: int,
    fingerprint_sha256: str,
    known_hosts_path: Path,
) -> None:
    """Re-probe the host key, verify the fingerprint, and append it to known_hosts."""
    cleaned_host = validate_host(host)
    probed = await ssh_backend.probe_host_key(
        cleaned_host, ssh_port, known_hosts_path=known_hosts_path
    )
    if probed.fingerprint_sha256 != fingerprint_sha256.strip():
        raise HostKeyMismatchError(
            f"Host key fingerprint changed during verification "
            f"(expected {fingerprint_sha256}, got {probed.fingerprint_sha256})."
        )
    _append_known_host(probed, cleaned_host, ssh_port, known_hosts_path)


async def check_host_key(
    ssh_backend: SshBackend, host: str, port: int, known_hosts_path: Path
) -> Literal["trusted"] | HostKeyChallenge:
    """Probe the server's host key and match it with known_hosts: trusted, challenge, or raise."""
    probed = await ssh_backend.probe_host_key(
        host, port, known_hosts_path=known_hosts_path
    )
    return verify_known_host(probed, host, port, known_hosts_path)


class _AsyncSshSession:
    def __init__(self, conn: asyncssh.SSHClientConnection):
        self._conn = conn

    async def run(self, command: str, *, timeout: float = 120.0) -> SshCommandResult:
        import asyncssh

        try:
            result = await asyncio.wait_for(
                self._conn.run(command, check=False), timeout=timeout
            )
        except asyncssh.Error as error:
            raise SshUnreachableError(str(error)) from error
        if (
            result.exit_status is None
            or result.exit_status < 0
            or getattr(result, "exit_signal", None) is not None
        ):
            raise SshUnreachableError("SSH command ended without an exit status.")
        return SshCommandResult(
            exit_status=int(result.exit_status),
            stdout=str(result.stdout or ""),
            stderr=str(result.stderr or ""),
        )

    async def upload_files(self, local_paths: list[Path], remote_dir: str) -> None:
        async with self._conn.start_sftp_client() as sftp:
            for path in local_paths:
                await sftp.put(str(path), f"{remote_dir.rstrip('/')}/{path.name}")

    async def forward(self, port: int) -> None:
        """Forward the loopback port to the server until this session closes."""
        import asyncssh

        try:
            await self._conn.forward_local_port(LOCAL_HOST, port, LOCAL_HOST, port)
        except (OSError, asyncssh.Error) as error:
            raise ServerOAuthBusyError(
                f"Could not bind local OAuth callback port {LOCAL_HOST}:{port}: {error}"
            ) from error

    async def close(self) -> None:
        self._conn.close()
        await self._conn.wait_closed()


async def _resolve_addresses(host: str, port: int) -> list[str]:
    """Peer addresses the host name resolves to, so IP-keyed known_hosts entries match."""
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(
            host, port, type=socket.SOCK_STREAM
        )
    except OSError:
        return []
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


class AsyncSshBackend:
    """Production SSH backend backed by asyncssh."""

    async def probe_host_key(
        self, host: str, port: int, *, known_hosts_path: Path | None = None
    ) -> ProbedHostKey:
        import asyncssh

        addresses = await _resolve_addresses(host, port)
        algs = (
            trusted_host_key_algs(known_hosts_path, host, addresses, port)
            if known_hosts_path is not None
            else []
        )
        try:
            key = await asyncio.wait_for(
                asyncssh.get_server_host_key(
                    host, port=port, server_host_key_algs=algs or ()
                ),
                timeout=10.0,
            )
        except (OSError, TimeoutError, asyncssh.Error) as error:
            raise SshUnreachableError(
                f"Could not reach SSH server at {host}:{port}: {error}"
            ) from error
        if key is None:
            raise SshUnreachableError(
                f"SSH server at {host}:{port} did not present a host key."
            )
        key_type, key_data = key.export_public_key("openssh").decode().split()[:2]
        return ProbedHostKey(
            key_type=key_type,
            fingerprint_sha256=key.get_fingerprint("sha256"),
            public_key_data=f"{key_type} {key_data}",
            addresses=addresses,
        )

    async def connect(
        self,
        host: str,
        port: int,
        username: str,
        password: str | None,
        *,
        known_hosts_path: Path,
    ) -> SshSession:
        import asyncssh

        try:
            conn = await asyncio.wait_for(
                asyncssh.connect(
                    host,
                    port,
                    username=username,
                    password=password or None,
                    known_hosts=str(known_hosts_path),
                    **({} if password else {"preferred_auth": ["publickey"]}),
                ),
                timeout=15.0,
            )
        except asyncssh.HostKeyNotVerifiable as error:
            raise HostKeyMismatchError(str(error)) from error
        except asyncssh.PermissionDenied as error:
            if not password:
                raise SshPasswordRequiredError(
                    "SSH key authentication failed; enter your SSH password."
                ) from error
            raise SshAuthError(
                "SSH authentication failed. Check your username and password."
            ) from error
        except (OSError, TimeoutError, asyncssh.Error) as error:
            raise SshUnreachableError(
                f"Could not connect to {host}:{port} over SSH: {error}"
            ) from error
        return _AsyncSshSession(conn)


_cached_dev_bundle: Path | None = None


def _has_bundle_files(directory: Path) -> bool:
    return (
        directory.is_dir()
        and (directory / "requirements.txt").is_file()
        and any(directory.glob("verstehen-*.whl"))
    )


def locate_server_bundle() -> Path:
    """Locate the packaged server wheel + requirements.txt, or build them via uv in dev."""
    global _cached_dev_bundle
    if override := os.environ.get("VERSTEHEN_SERVER_BUNDLE"):
        if _has_bundle_files(Path(override)):
            return Path(override)
        raise RuntimeError(
            f"VERSTEHEN_SERVER_BUNDLE={override!r} is missing wheel or requirements.txt."
        )

    packaged = [Path(sys.executable).resolve().parent]
    if unpacked := getattr(sys, "_MEIPASS", None):
        packaged.append(Path(unpacked))
    for directory in packaged:
        if _has_bundle_files(directory / "server-bundle"):
            return directory / "server-bundle"
    if getattr(sys, "frozen", False):
        raise RuntimeError(
            "The packaged Verstehen server bundle is missing or incomplete. Reinstall Verstehen."
        )
    if _cached_dev_bundle is not None and _has_bundle_files(_cached_dev_bundle):
        return _cached_dev_bundle

    backend = str(Path(__file__).resolve().parents[3])
    out_dir = Path(tempfile.mkdtemp(prefix="verstehen-server-bundle-"))
    export = ["export", "--project", backend, "--frozen", "--no-dev"]
    export += ["--no-emit-project", "--extra", "server", "--format", "requirements-txt"]
    for arguments in (
        ["build", "--wheel", "--out-dir", str(out_dir), backend],
        [*export, "-o", str(out_dir / "requirements.txt")],
    ):
        subprocess.run(["uv", *arguments], check=True, capture_output=True, text=True)
    _cached_dev_bundle = out_dir
    return out_dir


SSH_LOST = (SshUnreachableError, OSError)
SERVER_DIR = "$HOME/.local/share/verstehen-server"
INSTALL_LOCK = f"{SERVER_DIR}/install.lock"
UNIT_PATH = "$HOME/.config/systemd/user/verstehen-server.service"
USER_MANAGER_ENV = 'export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"'
ROLLBACK_RECONNECTS = 2
ISSUED_SIGN_INS_KEPT = 8
SERVER_STOP_TIMEOUT = 15
SERVER_RESTART_DELAY = 5
TIME_WAIT_ALLOWANCE = 60
SERVER_START_ALLOWANCE = 10
SERVER_SETTLE_SECONDS = (
    SERVER_STOP_TIMEOUT
    + SERVER_RESTART_DELAY
    + TIME_WAIT_ALLOWANCE
    + SERVER_START_ALLOWANCE
)
HEALTH_INTERVAL = 0.5
HEALTH_ATTEMPTS = round(SERVER_SETTLE_SECONDS / HEALTH_INTERVAL)
ROLLBACK_TIMEOUT = float(SERVER_SETTLE_SECONDS)
TOKEN_CHECK_ATTEMPTS = 5
NO_PENDING_RECOVERY_COMMAND = (
    f'[ ! -e "{SERVER_DIR}/venv.prev" ] && [ ! -e "{SERVER_DIR}/unit.prev" ] && '
    f'[ ! -e "{SERVER_DIR}/rollback.pending" ]'
)
INVOCATION_HEADER = "X-Verstehen-Invocation"
SCHEMA_HEADER = "X-Verstehen-Schema"
DEPLOYMENT_HEADER = "X-Verstehen-Deployment"
SYSTEMD_INVOCATION_COMMAND = (
    f"{USER_MANAGER_ENV} && systemctl --user show --property=InvocationID --value "
    "verstehen-server.service"
)
ROLLBACK_SCHEMA_CHECK = """import sqlite3
from pathlib import Path
from verstehen.store.migrate import MIGRATIONS

database = Path.home() / ".local/share/verstehen/verstehen.db"
with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as connection:
    applied = {name for (name,) in connection.execute("SELECT name FROM schema_migrations")}
supported = {path.name for path in MIGRATIONS.glob("*.sql")}
if not applied <= supported:
    raise SystemExit(78)
"""
ROLLBACK_LISTENER_CHECK = """import socket
import sys
from pathlib import Path

pid, host, port = sys.argv[1:]
if int(pid) <= 0:
    raise SystemExit(1)
process = Path("/proc") / pid
addresses = {"0.0.0.0"} | {
    address[0]
    for _, _, _, _, address in socket.getaddrinfo(host, int(port), socket.AF_INET, socket.SOCK_STREAM)
}
bindings = {f"{socket.inet_aton(ip)[::-1].hex().upper()}:{int(port):04X}" for ip in addresses}
listeners = {
    f"socket:[{parts[9]}]"
    for line in (process / "net/tcp").read_text().splitlines()[1:]
    if (parts := line.split())[3] == "0A" and parts[1] in bindings
}
for descriptor in (process / "fd").iterdir():
    try:
        if str(descriptor.readlink()) in listeners:
            raise SystemExit(0)
    except FileNotFoundError:
        continue
raise SystemExit(1)
"""
DEPLOYMENT_RUNNING_CHECK = """import sys
from pathlib import Path

pid, deployment_id = sys.argv[1:]
if int(pid) <= 0:
    raise SystemExit(10)
try:
    environ = (Path("/proc") / pid / "environ").read_bytes().split(b"\\0")
except OSError:
    raise SystemExit(2)
expected = f"VERSTEHEN_DEPLOYMENT_ID={deployment_id}".encode()
raise SystemExit(0 if expected in environ else 10)
"""
ROLLBACK_COMMAND = (
    f'cd "{SERVER_DIR}" && if [ -d venv.prev ] || [ -f unit.prev ] || [ -f rollback.pending ]; then '
    f"touch rollback.pending && {USER_MANAGER_ENV} && "
    "check_schema() { "
    '[ ! -f "$HOME/.local/share/verstehen/verstehen.db" ] || '
    f'"$previous/bin/python" -c {shlex.quote(ROLLBACK_SCHEMA_CHECK)}; '
    "} && previous=venv && { [ ! -d venv.prev ] || previous=venv.prev; } && "
    "check_schema && "
    "systemctl --user stop verstehen-server.service && "
    "{ check_schema || { status=$?; "
    'if systemctl --user start verstehen-server.service; then exit "$status"; fi; '
    '[ "$status" -eq 78 ] && exit 79; exit 80; }; } && '
    "{ [ ! -d venv.prev ] || { rm -rf venv && mv venv.prev venv; }; } && "
    f'{{ [ ! -f unit.prev ] || cp -p unit.prev "{UNIT_PATH}"; }} && '
    "systemctl --user daemon-reload && "
    "systemctl --user restart verstehen-server.service; "
    "else echo NOTHING_TO_ROLL_BACK; fi"
)
ROLLBACK_FAILURES = {
    78: "The previous server version cannot read the upgraded database.",
    79: "The previous server version cannot read the upgraded database, "
    "and restarting the installed server version also failed.",
    80: "The rollback schema check failed after stopping the service, "
    "and restarting the installed server version also failed.",
}
ROLLBACK_CLEANUP_COMMAND = (
    f'cd "{SERVER_DIR}" && rm -rf venv.prev unit.prev rollback.pending'
)


class _InstallFailed(Exception):
    """An install step failed for a known reason; the message is shown to the learner."""

    def __init__(self, message: str, code: InstallErrorCode = "install_failed"):
        super().__init__(message)
        self.message = message
        self.code: InstallErrorCode = code


@dataclass
class _Run:
    """One install or update: its request, SSH session and recovery flags."""

    request: ServerInstallInput
    snapshot: ConnectionSnapshot
    session: SshSession
    lock_owner: str | None = None
    keep_lock: bool = False
    rollback_pending: bool = False
    linger_hint: str | None = None

    @property
    def server_url(self) -> str:
        return f"http://{self.request.host}:{self.request.server_port}"


def _reports_ok(response: httpx2.Response) -> bool:
    return response.status_code == 200 and json_object(response).get("status") == "ok"


class ServerInstallService:
    """Own single-flight background SSH provisioning and updates for a Verstehen server."""

    def __init__(
        self,
        sync_store: SyncStore,
        sync_service: SyncService,
        *,
        ssh_backend: SshBackend | None = None,
        known_hosts_path: Path | None = None,
        bundle_locator: Callable[[], Path] = locate_server_bundle,
        client_factory: Callable[[], httpx2.AsyncClient] = _direct_client,
        health_attempts: int = HEALTH_ATTEMPTS,
        health_interval: float = HEALTH_INTERVAL,
        deployment_id_factory: Callable[[], str] = lambda: uuid4().hex,
    ):
        self.sync_store = sync_store
        self.sync_service = sync_service
        self.ssh_backend: SshBackend = ssh_backend or AsyncSshBackend()
        self.known_hosts_path = known_hosts_path or _default_known_hosts()
        self.bundle_locator = bundle_locator
        self._client_factory = client_factory
        self._health_attempts = health_attempts
        self._health_interval = health_interval
        self._deployment_id_factory = deployment_id_factory
        self._status = ServerInstallStatus()
        self._task: asyncio.Task[None] | None = None
        self._secrets: list[str] = []
        self._step: InstallStepId = "ssh_connect"

    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def status(self) -> ServerInstallStatus:
        return self._status.model_copy(deep=True)

    def start(self, request: ServerInstallInput) -> ServerInstallStatus:
        if self._task is not None and not self._task.done():
            raise InstallBusyError("A server install or update is already in progress.")
        request = request.model_copy(
            update={
                "host": validate_host(request.host),
                "ssh_user": validate_ssh_user(request.ssh_user),
                "device_name": request.device_name.strip() or "Laptop",
            }
        )
        steps = [
            InstallStep(id=cast(InstallStepId, step_id), label=label)
            for step_id, label in STEP_LABELS.items()
        ]
        if request.mode == "update":
            steps[-1].label = "Verify device connection and sync"
        self._status = ServerInstallStatus(
            state="running", mode=request.mode, steps=steps
        )
        self._secrets = [request.ssh_password] if request.ssh_password else []
        self._step = "ssh_connect"
        self._task = asyncio.create_task(self._run(request))
        return self.status

    async def close(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)

    def _scrub(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, "***")
        return text

    def _append_log(self, line: str) -> None:
        if safe := self._scrub(line.strip()):
            self._status.logs.append(safe)

    def _set_step(
        self,
        step_id: InstallStepId,
        status: InstallStepStatus,
        detail: str | None = None,
    ) -> None:
        step = next(step for step in self._status.steps if step.id == step_id)
        step.status = status
        if detail is not None:
            step.detail = self._scrub(detail)

    def _begin_step(self, step_id: InstallStepId) -> None:
        self._step = step_id
        self._set_step(step_id, "running")

    async def _run(self, request: ServerInstallInput) -> None:
        run: _Run | None = None
        try:
            snapshot = await self.sync_service.capture_connection()
            session = await self._connect(request)
            if session is None:
                return
            run = _Run(request, snapshot, session)
            await self._acquire_install_lock(run)
            await self._check_environment(run)
            await self._ensure_uv(run)
            await self._build_venv(run, await self._upload_bundle(run))
            deployment_id, uncertain = await self._start_service(run)
            await self._verify_deployment(run, deployment_id, uncertain)
            await self._pair_device(run)
            self._status.state = "complete"
        except _InstallFailed as error:
            await self._fail(run, error.message, error.code)
        except asyncio.CancelledError:
            await self._fail(run, "Server installation was cancelled.", keep_lock=True)
            raise
        except Exception as error:
            logger.error(
                "Server install failed at step %s (%s)",
                self._step,
                type(error).__name__,
            )
            # Connect and pairing errors may quote credentials, so their text is dropped.
            detail = "" if self._step in ("ssh_connect", "pair_device") else str(error)
            await self._fail(
                run,
                detail or "Server installation failed unexpectedly.",
                keep_lock=True,
            )
        finally:
            try:
                if run is not None:
                    await self._release_install_lock(run)
            finally:
                self._secrets = []
                if run is not None:
                    await _close_quietly(run.session)

    async def _fail(
        self,
        run: _Run | None,
        message: str,
        code: InstallErrorCode = "install_failed",
        *,
        keep_lock: bool = False,
    ) -> None:
        """Roll back a pending swap, then report the current step's failure."""
        if run is not None:
            run.keep_lock |= keep_lock
            message = await self._with_rollback_outcome(run, message)
        safe = self._scrub(message)
        self._set_step(self._step, "failed", safe)
        self._status.state = "failed"
        self._status.error_code = code
        self._status.error = safe
        self._append_log(f"Error: {safe}")

    async def _exec(
        self, run: _Run, command: str, failure: str, *, timeout: float = 120.0
    ) -> str:
        """Run one step command, log its output, and fail the install if it exits nonzero."""
        result = await run.session.run(command, timeout=timeout)
        self._append_log(result.stdout or result.stderr)
        if result.exit_status != 0:
            raise _InstallFailed(result.stderr.strip() or failure)
        return result.stdout

    async def _connect(self, request: ServerInstallInput) -> SshSession | None:
        """Check the host key and connect; None when the key awaits the learner's trust."""
        host, port = request.host, request.ssh_port
        self._begin_step("ssh_connect")
        self._append_log(f"Probing SSH host key for {host}:{port}...")
        try:
            verification = await check_host_key(
                self.ssh_backend, host, port, self.known_hosts_path
            )
            if isinstance(verification, HostKeyChallenge):
                self._set_step(
                    "ssh_connect", "pending", "Waiting for SSH host key confirmation"
                )
                self._status.state = "host_key_required"
                self._status.host_key = verification
                self._append_log(
                    f"Host key {verification.fingerprint_sha256} ({verification.key_type}) requires confirmation."
                )
                return None
            session = await self.ssh_backend.connect(
                host,
                port,
                request.ssh_user,
                request.ssh_password,
                known_hosts_path=self.known_hosts_path,
            )
        except (SshAuthError, HostKeyMismatchError, SshUnreachableError) as error:
            code = cast(InstallErrorCode, error.code)
            raise _InstallFailed(error.message, code) from error
        self._set_step(
            "ssh_connect", "done", f"Connected to {request.ssh_user}@{host}:{port}"
        )
        return session

    async def _reconnect(self, run: _Run) -> None:
        """Replace the run's session with a new connection, which verifies the host key."""
        request = run.request
        session = await self.ssh_backend.connect(
            request.host,
            request.ssh_port,
            request.ssh_user,
            request.ssh_password,
            known_hosts_path=self.known_hosts_path,
        )
        await _close_quietly(run.session)
        run.session = session

    async def _acquire_install_lock(self, run: _Run) -> None:
        self._begin_step("check_env")
        owner = uuid4().hex
        result = await run.session.run(
            f'mkdir -p "{SERVER_DIR}" && ln -sT {shlex.quote(owner)} "{INSTALL_LOCK}"'
        )
        if result.exit_status != 0:
            raise _InstallFailed(
                "Could not acquire the server install lock. Another install may be running. "
                "If an install was interrupted, confirm it has stopped and recover the server "
                "before removing ~/.local/share/verstehen-server/install.lock."
            )
        run.lock_owner = owner

    async def _release_install_lock(self, run: _Run) -> None:
        if run.lock_owner is None:
            return
        if run.keep_lock:
            self._append_log(
                "The remote install lock was retained because setup did not finish cleanly."
            )
            return
        with suppress(Exception):
            result = await run.session.run(
                f'[ "$(readlink "{INSTALL_LOCK}")" = {shlex.quote(run.lock_owner)} ] && '
                f'rm -- "{INSTALL_LOCK}"'
            )
            if result.exit_status == 0:
                return
        self._append_log("Could not release the remote install lock.")

    async def _check_environment(self, run: _Run) -> None:
        uname = await run.session.run("uname -s -m")
        platform = uname.stdout.strip().partition("\n")[0]
        self._append_log(platform or uname.stderr)
        supported = platform.startswith("Linux") and any(
            arch in platform for arch in ("x86_64", "aarch64", "arm64")
        )
        if uname.exit_status != 0 or not supported:
            raise _InstallFailed(
                f"Unsupported remote platform: {platform or 'unknown'}. Linux x86_64 or aarch64 is required.",
                "unsupported_env",
            )
        linger = await run.session.run('loginctl enable-linger "$USER"')
        if linger.exit_status != 0:
            run.linger_hint = (
                "Could not enable lingering without root. Run "
                f"'sudo loginctl enable-linger {run.request.ssh_user}' on the server so it stays running after logout."
            )
            self._append_log(f"Warning: {run.linger_hint}")
        manager = await run.session.run(
            f"{USER_MANAGER_ENV} && systemctl --user show-environment >/dev/null"
        )
        if manager.exit_status != 0:
            raise _InstallFailed(
                manager.stderr.strip()
                or "The systemd user manager is not running for this account.",
                "unsupported_env",
            )
        self._set_step("check_env", "done", platform)

    async def _ensure_uv(self, run: _Run) -> None:
        self._begin_step("install_uv")
        located = await self._exec(
            run,
            'if [ -x "$HOME/.local/bin/uv" ]; then '
            'if [ -L "$HOME/.local/bin/uv" ]; then echo symlink; else echo standalone; fi; '
            "elif command -v uv >/dev/null 2>&1; then "
            'mkdir -p "$HOME/.local/bin" && ln -sf "$(command -v uv)" "$HOME/.local/bin/uv" && echo symlink; '
            "else "
            'curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR="$HOME/.local/bin" sh && echo standalone; '
            "fi",
            "Failed to install uv on server.",
        )
        is_symlink = _last_line(located, "standalone") == "symlink"
        if not is_symlink:
            try:
                await run.session.run(
                    "if command -v timeout >/dev/null 2>&1; then "
                    'timeout -k 5 25 "$HOME/.local/bin/uv" self update >/dev/null 2>&1 || true; '
                    "fi",
                    timeout=40.0,
                )
            except SSH_LOST:
                self._append_log(
                    "Could not confirm uv self update; checking installed uv version."
                )
        version = _last_line(
            await self._exec(
                run, '"$HOME/.local/bin/uv" --version', "Failed to run uv on server."
            ),
            "uv ready",
        )
        installed = await run.session.run(
            f'"$HOME/.local/bin/uv" python install {SERVER_PYTHON}', timeout=300.0
        )
        self._append_log(installed.stdout or installed.stderr)
        if installed.exit_status != 0:
            raise _InstallFailed(
                f"The server's system uv ({version}) cannot install Python {SERVER_PYTHON}. "
                "Upgrade the system uv package (or install uv >= 0.13.9) and retry."
                if is_symlink
                else f"The server's uv ({version}) cannot install Python {SERVER_PYTHON} after self-update. "
                "Upgrade ~/.local/bin/uv (uv >= 0.13.9) and retry."
            )
        self._set_step("install_uv", "done", version)

    async def _upload_bundle(self, run: _Run) -> str:
        self._begin_step("upload_bundle")
        bundle = await asyncio.to_thread(self.bundle_locator)
        wheel = max(bundle.glob("verstehen-*.whl"))
        home = await self._exec(
            run,
            f'rm -rf "{SERVER_DIR}/bundle" && mkdir -p "{SERVER_DIR}/bundle" '
            '&& printf "%s" "$HOME"',
            "Could not create remote bundle directory.",
        )
        await run.session.upload_files(
            [wheel, bundle / "requirements.txt"],
            f"{home.strip() or '.'}/.local/share/verstehen-server/bundle",
        )
        self._append_log(f"Uploaded {wheel.name} and requirements.txt.")
        self._set_step("upload_bundle", "done", wheel.name)
        return wheel.name

    async def _build_venv(self, run: _Run, wheel_name: str) -> None:
        """Build and smoke-check venv.new beside the live venv; nothing live changes."""
        self._begin_step("install_venv")
        uv = '"$HOME/.local/bin/uv"'
        python = f'"{SERVER_DIR}/venv.new/bin/python"'
        try:
            await self._exec(
                run,
                f'rm -rf "{SERVER_DIR}/venv.new" && '
                f'{uv} venv --managed-python --no-python-downloads --python {SERVER_PYTHON} "{SERVER_DIR}/venv.new" && '
                f'{uv} pip install --python {python} -r "{SERVER_DIR}/bundle/requirements.txt" && '
                f'{uv} pip install --python {python} --no-deps "{SERVER_DIR}/bundle/"{shlex.quote(wheel_name)} && '
                f'{python} -c "import verstehen.cli, verstehen.serving, verstehen.app"',
                f"Failed to install Python {SERVER_PYTHON} environment on server.",
                timeout=300.0,
            )
        except _InstallFailed:
            await run.session.run(f'rm -rf "{SERVER_DIR}/venv.new"')
            raise
        self._set_step("install_venv", "done", f"Python {SERVER_PYTHON} venv ready")

    async def _start_service(self, run: _Run) -> tuple[str, bool]:
        """Swap in venv.new and restart; returns the deployment id and whether SSH dropped."""
        self._begin_step("configure_systemd")
        recovery = await run.session.run(NO_PENDING_RECOVERY_COMMAND)
        if recovery.exit_status != 0:
            raise _InstallFailed(
                "Cannot start the update while rollback recovery files may remain in "
                "~/.local/share/verstehen-server. Check and recover the server before retrying."
            )
        deployment_id = self._deployment_id_factory()
        unit = f"""[Unit]
Description=Verstehen Sync Server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
Environment=VERSTEHEN_DATA_DIR=%h/.local/share/verstehen
Environment=VERSTEHEN_DEPLOYMENT_ID={deployment_id}
ExecStart=%h/.local/share/verstehen-server/venv/bin/python -m verstehen --server --host {shlex.quote(run.request.host)} --port {run.request.server_port}
Restart=on-failure
RestartSec={SERVER_RESTART_DELAY}
TimeoutStopSec={SERVER_STOP_TIMEOUT}

[Install]
WantedBy=default.target
"""
        encoded = base64.b64encode(unit.encode()).decode("ascii")
        run.rollback_pending = True
        try:
            await self._exec(
                run,
                f"{USER_MANAGER_ENV} && "
                'mkdir -p "$HOME/.config/systemd/user" && '
                f'cd "{SERVER_DIR}" && '
                f'{{ [ ! -f "{UNIT_PATH}" ] || cp -p "{UNIT_PATH}" unit.prev; }} && '
                f'printf %s {shlex.quote(encoded)} | base64 -d > "{UNIT_PATH}" && '
                "{ [ ! -d venv ] || mv venv venv.prev; } && mv venv.new venv && "
                "systemctl --user daemon-reload && "
                "systemctl --user enable verstehen-server.service && "
                "systemctl --user restart verstehen-server.service",
                "Failed to start verstehen-server.service.",
            )
        except SSH_LOST:
            self._append_log(
                "SSH connection lost while starting verstehen-server.service; "
                "verifying the deployment over a new connection."
            )
            return deployment_id, True
        self._finish_configure_step(run)
        return deployment_id, False

    def _finish_configure_step(self, run: _Run) -> None:
        self._set_step(
            "configure_systemd",
            "warning" if run.linger_hint else "done",
            run.linger_hint or "verstehen-server.service active",
        )

    async def _health(self, server_url: str) -> httpx2.Response | None:
        """One health request over a fresh connection; None when nothing answered."""
        try:
            async with self._client_factory() as client:
                return await client.get(
                    f"{server_url}/api/health",
                    headers={"Connection": "close"},
                    timeout=3.0,
                )
        except httpx2.HTTPError, OSError:
            return None

    async def _poll(self, probe: Callable[[], Awaitable[bool]]) -> bool:
        for _ in range(self._health_attempts):
            if await probe():
                return True
            await asyncio.sleep(self._health_interval)
        return False

    async def _unit_invocation(self, session: SshSession) -> str | None:
        """The running unit's systemd invocation id, or None when it could not be read."""
        result = await session.run(SYSTEMD_INVOCATION_COMMAND, timeout=5.0)
        return result.stdout.strip() if result.exit_status == 0 else None

    async def _deployment_health(
        self, run: _Run, deployment_id: str
    ) -> Literal["healthy", "unhealthy", "unreachable", "inconclusive"]:
        """Wait for health from this deployment's own process, unit and database schema."""
        expected = {
            SCHEMA_HEADER: str(await self.sync_store.schema_version()),
            DEPLOYMENT_HEADER: deployment_id,
        }
        answered = probe_failed = False

        async def current() -> bool:
            nonlocal answered, probe_failed
            response = await self._health(run.server_url)
            answered = answered or response is not None
            if response is None or not _reports_ok(response):
                return False
            invocation = response.headers.get(INVOCATION_HEADER)
            if not invocation or any(
                response.headers.get(name) != value for name, value in expected.items()
            ):
                probe_failed = False
                return False
            unit = await self._unit_invocation(run.session)
            probe_failed = unit is None
            return unit == invocation

        if await self._poll(current):
            return "healthy"
        if probe_failed:
            return "inconclusive"
        return "unhealthy" if answered else "unreachable"

    async def _unreachable_failure(self, run: _Run, deployment_id: str) -> str | None:
        """Why an unreachable deployment must be left in place; None when it is not running."""
        result = await run.session.run(
            f"{USER_MANAGER_ENV} && "
            'state="$(systemctl --user show --property=ActiveState --value verstehen-server.service)" || exit 2; '
            'case "$state" in '
            "inactive|failed) exit 10 ;; "
            "active) ;; "
            "*) exit 2 ;; "
            "esac; "
            'pid="$(systemctl --user show --property=MainPID --value verstehen-server.service)" || exit 2; '
            f'"{SERVER_DIR}/venv/bin/python" -c {shlex.quote(DEPLOYMENT_RUNNING_CHECK)} '
            f'"$pid" {shlex.quote(deployment_id)}',
            timeout=5.0,
        )
        if result.exit_status == 10:
            return None
        if result.exit_status == 0:
            return "Could not reach the installed service over HTTP while it is running on the server."
        return "Could not determine whether the installed service is running on the server."

    async def _verify_deployment(
        self, run: _Run, deployment_id: str, uncertain: bool
    ) -> None:
        """Require the new deployment to answer, reconnecting once if SSH is lost."""
        self._begin_step("health_check")
        unverified = "Could not verify the installed service over SSH."
        health = None
        if not uncertain:
            try:
                health = await self._deployment_health(run, deployment_id)
            except SSH_LOST:
                self._append_log(
                    "SSH connection lost during verification. Reconnecting."
                )
        failure = unverified if health == "inconclusive" else None
        if health is None:
            try:
                await self._reconnect(run)
                health = await self._deployment_health(run, deployment_id)
                if health == "inconclusive":
                    failure = unverified
                elif uncertain and health == "unreachable":
                    failure = await self._unreachable_failure(run, deployment_id)
            except Exception:
                failure = unverified
        if uncertain:
            if health == "healthy" and failure is None:
                self._finish_configure_step(run)
            else:
                self._set_step(
                    "configure_systemd",
                    "failed",
                    "SSH connection lost while starting verstehen-server.service.",
                )
        if failure is not None:
            run.rollback_pending = False
            run.keep_lock = True
            raise _InstallFailed(
                f"{failure} The service and recovery files were left in place. "
                "Check the server before retrying."
            )
        if health != "healthy":
            raise _InstallFailed(
                f"The updated service did not report the expected identity and schema at {run.server_url}/api/health. "
                "Check Tailscale connectivity and whether another server process is using the port."
            )
        run.rollback_pending = False
        await run.session.run(ROLLBACK_CLEANUP_COMMAND)
        self._set_step("health_check", "done", f"{run.server_url}/api/health OK")

    async def _with_rollback_outcome(self, run: _Run, message: str) -> str:
        """Roll back if a swap is pending, retrying over new connections, and report failure."""
        if not run.rollback_pending:
            return message
        run.rollback_pending = False
        # A rollback that is itself cancelled must leave the lock in place.
        keep_lock, run.keep_lock = run.keep_lock, True
        failure: str | None = (
            "Could not reconnect to recover the previous server version."
        )
        for attempt in range(1 + ROLLBACK_RECONNECTS):
            try:
                if attempt:
                    await self._reconnect(run)
                failure = await self._roll_back(run)
                break
            except Exception:
                self._append_log(
                    "SSH connection lost during rollback; retrying over a new connection."
                )
        if failure is None:
            run.keep_lock = keep_lock
            return message
        return (
            f"{message} Rolling back to the previous version also failed. {failure} "
            "A manual restore may be needed. Check venv.prev and unit.prev in "
            "~/.local/share/verstehen-server."
        )

    async def _listener_pid(self, run: _Run) -> str | None:
        """The unit's main pid, only if that process holds the server's listening socket."""
        result = await run.session.run(
            f"{USER_MANAGER_ENV} && "
            'pid="$(systemctl --user show --property=MainPID --value verstehen-server.service)" && '
            f'"{SERVER_DIR}/venv/bin/python" -c {shlex.quote(ROLLBACK_LISTENER_CHECK)} '
            f'"$pid" {shlex.quote(run.request.host)} {run.request.server_port} && '
            'printf "%s" "$pid"',
            timeout=5.0,
        )
        return result.stdout.strip() or None if result.exit_status == 0 else None

    async def _roll_back(self, run: _Run) -> str | None:
        """Restore the previous server and require it to answer; returns why that failed."""
        result = await run.session.run(ROLLBACK_COMMAND, timeout=ROLLBACK_TIMEOUT)
        if result.exit_status != 0:
            return ROLLBACK_FAILURES.get(
                result.exit_status, "Rollback command failed on the server."
            )
        if "NOTHING_TO_ROLL_BACK" in result.stdout:
            return None

        async def restored() -> bool:
            pid = await self._listener_pid(run)
            if pid is None:
                return False
            response = await self._health(run.server_url)
            if response is None or not _reports_ok(response):
                return False
            # A version too old to send an invocation is identified by its socket alone.
            invocation = response.headers.get(INVOCATION_HEADER)
            if invocation is not None and (
                not invocation or await self._unit_invocation(run.session) != invocation
            ):
                return False
            return await self._listener_pid(run) == pid

        if not await self._poll(restored):
            return "The previous server version did not become healthy."
        with suppress(Exception):
            await run.session.run(ROLLBACK_CLEANUP_COMMAND)
        self._append_log("Rolled back to the previous server version.")
        return None

    async def _verify_token(
        self, server_url: str, token: str
    ) -> tuple[Literal["accepted", "rejected", "unavailable"], str | None]:
        """Ask who a token belongs to; only 401/403 reject it, anything else is retried."""
        attempts = max(min(self._health_attempts, TOKEN_CHECK_ATTEMPTS), 1)
        for attempt in range(attempts):
            try:
                async with self._client_factory() as client:
                    response = await client.get(
                        f"{server_url}/api/auth/devices",
                        headers={"Authorization": f"Bearer {token}"},
                        timeout=5.0,
                    )
                if response.status_code == 200:
                    device_id = response.json().get("current_device_id")
                    return "accepted", device_id or None
                if response.status_code in (401, 403):
                    return "rejected", None
            except httpx2.HTTPError, OSError, ValueError:
                pass
            if attempt < attempts - 1:
                await asyncio.sleep(self._health_interval * 2**attempt)
        return "unavailable", None

    async def _mint_token(self, run: _Run) -> tuple[str, str]:
        """Mint a device on the server as (device_id, token); its output is never logged."""
        result = await run.session.run(
            f'VERSTEHEN_DATA_DIR="$HOME/.local/share/verstehen" '
            f'"{SERVER_DIR}/venv/bin/python" -m verstehen mint-token -- {shlex.quote(run.request.device_name)}'
        )
        if result.exit_status == 0:
            with suppress(ValueError, KeyError, TypeError, IndexError):
                minted = json.loads(result.stdout.strip().splitlines()[-1])
                device_id, token = str(minted["device_id"]), str(minted["token"])
                self._secrets.append(token)
                return device_id, token
        raise _InstallFailed("Failed to mint a device token on the server.")

    async def _pair_device(self, run: _Run) -> None:
        self._begin_step("pair_device")
        snapshot, request = run.snapshot, run.request
        token, device_id = None, None
        if request.mode == "update" and snapshot.server_url == run.server_url:
            token = snapshot.token
        if token:
            outcome, device_id = await self._verify_token(run.server_url, token)
            if outcome == "unavailable":
                raise _InstallFailed(
                    "The server did not answer while checking this laptop's device token. "
                    "The existing pairing was left unchanged."
                )
            if outcome == "rejected":
                token = None

        reused = token is not None
        if token is None:
            device_id, token = await self._mint_token(run)
            outcome, _ = await self._verify_token(run.server_url, token)
            if outcome != "accepted":
                raise _InstallFailed(
                    "The server rejected the new device token. Check that the service uses ~/.local/share/verstehen."
                    if outcome == "rejected"
                    else "The server did not answer while checking the new device token."
                )
            self._append_log(f"Paired laptop device '{request.device_name}'.")
        else:
            if device_id:
                authorized = await run.session.run(
                    f'VERSTEHEN_DATA_DIR="$HOME/.local/share/verstehen" '
                    f'"{SERVER_DIR}/venv/bin/python" -m verstehen authorize-laptop -- {shlex.quote(device_id)}'
                )
                if authorized.exit_status != 0:
                    raise _InstallFailed(
                        "Could not authorize the existing laptop pairing to manage mapped folders."
                    )
            self._append_log("Server updated; verified existing device token.")

        async with self.sync_service.lifecycle_lock:
            if self.sync_service.connection_generation != snapshot.generation:
                raise _InstallFailed(
                    "Sync was changed while the server was being set up; this laptop was not connected."
                )
            if reused:
                await self.sync_service.update_ssh_meta(
                    request.ssh_user, request.ssh_port, device_id
                )
            else:
                await self.sync_service.configure_locked(
                    run.server_url,
                    token,
                    ssh_user=request.ssh_user,
                    ssh_port=request.ssh_port,
                    server_device_id=device_id,
                )
        await self.sync_service.sync_now()
        self._set_step(
            "pair_device",
            "done",
            "Existing device token verified"
            if reused
            else f"Paired as {request.device_name}",
        )


class ServerProxy:
    """Forward authenticated laptop management calls to the configured sync server."""

    def __init__(
        self,
        sync_service: SyncService,
        *,
        client_factory: Callable[[], httpx2.AsyncClient] = _direct_client,
    ):
        self.sync_service = sync_service
        self.client_factory = client_factory

    async def connection(self) -> ConnectionSnapshot:
        """Capture the server URL and its token together; the lock is released before any request."""
        snapshot = await self.sync_service.capture_connection()
        if not snapshot.server_url or not snapshot.token:
            raise ServerSetupError(
                400, "Sync server is not configured.", code="server_not_configured"
            )
        return snapshot

    async def send(
        self,
        method: str,
        server_url: str,
        path: str,
        *,
        token: str | None = None,
        json_body: Any = None,
        timeout: float = 15.0,
    ) -> httpx2.Response:
        """Send one call to a sync server; an unreachable server raises a 502 ServerSetupError."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            async with self.client_factory() as client:
                return await client.request(
                    method,
                    f"{server_url}{path}",
                    headers=headers,
                    json=json_body,
                    timeout=timeout,
                )
        except (httpx2.HTTPError, OSError) as error:
            raise ServerSetupError(
                502,
                f"Could not reach sync server at {server_url}: {error}",
                code="server_unreachable",
            ) from error

    async def request(
        self,
        method: str,
        path: str,
        *,
        snapshot: ConnectionSnapshot | None = None,
        json_body: Any = None,
    ) -> httpx2.Response:
        snapshot = snapshot or await self.connection()
        assert snapshot.server_url
        response = await self.send(
            method, snapshot.server_url, path, token=snapshot.token, json_body=json_body
        )
        if response.status_code == 401:
            raise ServerSetupError(
                401,
                "Server rejected this laptop's bearer token. Reconnect or pair again.",
                code="server_unauthorized",
            )
        if response.status_code >= 400:
            payload = json_object(response)
            code = payload.get("code")
            raise ServerSetupError(
                response.status_code,
                str(
                    payload.get("error")
                    or payload.get("detail")
                    or f"Server returned HTTP {response.status_code}."
                ),
                code=code if isinstance(code, str) else None,
            )
        return response

    async def get_chatgpt_sign_in(
        self, sign_in_id: str, *, snapshot: ConnectionSnapshot
    ) -> SignInStatus:
        response = await self.request(
            "GET", f"/api/accounts/chatgpt/sign-in/{sign_in_id}", snapshot=snapshot
        )
        return SignInStatus.model_validate(response.json())


class ServerOAuthService:
    """Hold one SSH forward of 127.0.0.1:1455 while a server ChatGPT sign-in is pending."""

    def __init__(
        self,
        server_proxy: ServerProxy,
        callback_port: CallbackPort,
        *,
        ssh_backend: SshBackend | None = None,
        known_hosts_path: Path | None = None,
        poll_interval: float = 1.0,
        max_wait_seconds: float = 310.0,
    ):
        self.server_proxy = server_proxy
        self.callback_port = callback_port
        self.ssh_backend: SshBackend = ssh_backend or AsyncSshBackend()
        self.known_hosts_path = known_hosts_path or _default_known_hosts()
        self.poll_interval = poll_interval
        self.max_wait_seconds = max_wait_seconds
        self._tunnel: SshSession | None = None
        # The starting sign-in, then the watcher of the pending one.
        self._task: asyncio.Task[Any] | None = None
        self._active_sign_in_id: str | None = None
        self._account_id: str | None = None
        self._issued: dict[str, ConnectionSnapshot] = {}

    async def start_sign_in(
        self, request: ServerChatGPTSignInInput
    ) -> ServerSignInResponse:
        try:
            self.callback_port.reserve("server")
        except CallbackPortBusy as error:
            raise ServerOAuthBusyError(
                "A ChatGPT sign-in is already using the sign-in port."
            ) from error
        self._account_id = request.account_id
        self._task = task = asyncio.create_task(self._start(request))
        try:
            return await task
        except asyncio.CancelledError:
            current = asyncio.current_task()
            if current is not None and current.cancelling() == 0:
                raise ServerOAuthCancelledError(
                    "The server sign-in was cancelled."
                ) from None
            raise

    async def _start(self, request: ServerChatGPTSignInInput) -> ServerSignInResponse:
        """Open the tunnel and start the sign-in; frees the port unless the watcher takes over."""
        handed_off = False
        try:
            snapshot = await self.server_proxy.connection()
            host = validate_host(urlsplit(snapshot.server_url or "").hostname or "")
            port = request.ssh_port or snapshot.ssh_port or 22
            user = request.ssh_user
            user = (snapshot.ssh_user if user is None else user) or ""
            if not user.strip():
                return ServerSignInPasswordRequired(ssh_port=port)
            user = validate_ssh_user(user)
            verification = await check_host_key(
                self.ssh_backend, host, port, self.known_hosts_path
            )
            if isinstance(verification, HostKeyChallenge):
                return ServerSignInHostKeyRequired(
                    host_key=verification, ssh_user=user, ssh_port=port
                )
            try:
                self._tunnel = await self.ssh_backend.connect(
                    host,
                    port,
                    user,
                    request.ssh_password,
                    known_hosts_path=self.known_hosts_path,
                )
            except SshPasswordRequiredError:
                return ServerSignInPasswordRequired(ssh_user=user, ssh_port=port)
            await self._tunnel.forward(OAUTH_CALLBACK_PORT)

            self._require_current(snapshot)
            path = (
                f"/api/accounts/chatgpt/{request.account_id}/sign-in"
                if request.account_id
                else "/api/accounts/chatgpt"
            )
            response = await self.server_proxy.request("POST", path, snapshot=snapshot)
            started = SignInStarted.model_validate(response.json())
            async with self.server_proxy.sync_service.lifecycle_lock:
                self._require_current(snapshot)
                await self.server_proxy.sync_service.update_ssh_meta(user, port)

            self._issued[started.id] = snapshot
            while len(self._issued) > ISSUED_SIGN_INS_KEPT:
                del self._issued[next(iter(self._issued))]
            self._active_sign_in_id = started.id
            self._task = asyncio.create_task(self._watch_sign_in(started.id, snapshot))
            handed_off = True
            return ServerSignInStarted(sign_in=started, ssh_user=user, ssh_port=port)
        finally:
            if not handed_off:
                await self._close_tunnel()

    def _require_current(self, snapshot: ConnectionSnapshot) -> None:
        if self.server_proxy.sync_service.connection_generation != snapshot.generation:
            raise ServerOAuthCancelledError(
                "The sync server changed while the sign-in was starting."
            )

    async def _close_tunnel(self) -> None:
        tunnel, self._tunnel = self._tunnel, None
        self._active_sign_in_id = None
        try:
            if tunnel is not None:
                await _close_quietly(tunnel)
        finally:
            self.callback_port.release("server")

    async def _watch_sign_in(
        self, sign_in_id: str, snapshot: ConnectionSnapshot
    ) -> None:
        sync_service = self.server_proxy.sync_service
        try:
            with suppress(TimeoutError):
                async with asyncio.timeout(self.max_wait_seconds):
                    while sync_service.connection_generation == snapshot.generation:
                        await asyncio.sleep(self.poll_interval)
                        if sync_service.connection_generation != snapshot.generation:
                            break
                        try:
                            status = await self.server_proxy.get_chatgpt_sign_in(
                                sign_in_id, snapshot=snapshot
                            )
                        except ServerSetupError as error:
                            if error.status_code in (401, 404):
                                break
                            continue
                        if status.state != "pending":
                            break
        finally:
            await self._close_tunnel()

    async def poll_status(self, sign_in_id: str) -> SignInStatus:
        bound = self._issued.get(sign_in_id)
        if bound is None:
            raise ServerSetupError(404, "Sign-in not found.")
        if self.server_proxy.sync_service.connection_generation != bound.generation:
            raise ServerOAuthCancelledError(
                "The sync server changed, so this sign-in was cancelled."
            )
        status = await self.server_proxy.get_chatgpt_sign_in(sign_in_id, snapshot=bound)
        if status.state != "pending" and self._active_sign_in_id == sign_in_id:
            await self.cancel()
        return status

    async def cancel(self) -> None:
        """Cancel a starting or pending sign-in and release the tunnel and the port."""
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self._close_tunnel()

    async def cancel_for_account(self, account_id: str) -> None:
        """Cancel only when the active sign-in is signing this account in again."""
        if self.callback_port.owner == "server" and self._account_id == account_id:
            await self.cancel()

    async def close(self) -> None:
        await self.cancel()
