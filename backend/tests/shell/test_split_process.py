import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from backend.tests.shell.split_support import (
    REPOSITORY,
    alive,
    api,
    descendants,
    open_shell_terminal,
    open_sockets,
    read_proc,
    wait_until_gone,
)
from backend.tests.shell.test_split_channel import Shell
from verstehen.config import TOKEN_COOKIE
from verstehen.desktop import launch
from verstehen.desktop.launch import ServerStartupError
from verstehen.desktop.split import process as split_process
from verstehen.desktop.split.host import ShellHost
from verstehen.desktop.split.process import BackendProcess

pytestmark = pytest.mark.slow


class Supervised:
    """A backend child under a scripted shell, with a count of the crashes it reported."""

    def __init__(self, **options) -> None:
        self.shell = Shell()
        self.exits = 0
        self.exited = threading.Event()
        self.host = ShellHost(
            self.shell.demo_runner,
            self.shell.pick_folder,
            self.shell.pick_files,
            self.shell,
        )
        self.backend = BackendProcess(self.host, self._exited, **options)

    def _exited(self) -> None:
        self.exits += 1
        self.exited.set()

    def start(self) -> int:
        self.backend.start()
        self.backend.wait_until_healthy()
        pid = self.backend.pid
        assert pid is not None
        return pid


@pytest.fixture
def environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body></body>")
    script = tmp_path / "script.json"
    script.write_text("[]")
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(spa))
    monkeypatch.setenv("VERSTEHEN_FAKE_MODEL_SCRIPT", str(script))
    monkeypatch.setenv("SHELL", "/bin/sh")
    # Tests run in parallel: never take the port another test's window has only bound so far.
    monkeypatch.setattr(launch, "PREFERRED_PORT", 0)
    return tmp_path


@pytest.fixture
def supervised(environment: Path) -> Iterator[Supervised]:
    running = Supervised()
    yield running
    running.backend.stop()


def test_the_backend_serves_the_shells_port_with_its_token_and_dialogs(
    supervised: Supervised,
):
    supervised.start()
    with api(supervised.backend.port, supervised.backend.token) as client:
        assert client.get("/api/health").json() == {"status": "ok", "desktop": True}
        assert client.post("/api/files/pick-folder").json() == {"path": "/chosen"}
        supervised.shell.folder, supervised.shell.files = None, []
        assert client.post("/api/files/pick-folder").json() == {"path": None}
        assert client.post("/api/files/pick-files").json() == {"paths": []}


def test_no_descendant_sees_the_token_the_channel_or_the_listener(
    supervised: Supervised, environment: Path
):
    child = supervised.start()
    open_shell_terminal(supervised.backend.port, supervised.backend.token, environment)
    token = supervised.backend.token.encode()
    below = descendants(child)
    assert below, "the terminal should have started a process"
    channel_fd, listener_fd = read_proc(child, "cmdline").split(b"\0")[-3:-1]
    private = {
        os.readlink(f"/proc/{child}/fd/{int(fd)}") for fd in (channel_fd, listener_fd)
    }
    assert len(private) == 2
    for pid in [child, *below]:
        assert token not in read_proc(pid, "cmdline")
        assert read_proc(pid, "environ"), pid
        assert token not in read_proc(pid, "environ")
    for pid in below:
        assert not private & open_sockets(pid)
    supervised.backend.stop()
    assert wait_until_gone([child, *below]) == []
    logs = list((environment / "data" / "logs").iterdir())
    assert logs
    assert all(token not in log.read_bytes() for log in logs)


def hung_up_without_answering(connection: socket.socket) -> bool:
    with connection:
        try:
            return connection.recv(1) == b""
        except ConnectionResetError:
            return True


def test_a_killed_backend_is_reported_once_and_restarts_on_the_same_port_without_replay(
    supervised: Supervised, environment: Path
):
    first = supervised.start()
    port, token = supervised.backend.port, supervised.backend.token
    open_shell_terminal(port, token, environment)
    terminal = descendants(first)
    os.kill(first, signal.SIGKILL)
    assert supervised.exited.wait(10)
    assert not supervised.backend.running
    assert wait_until_gone(terminal) == []

    body = json.dumps({"folder": str(environment)}).encode()
    waiting = socket.create_connection(("127.0.0.1", port), timeout=10)
    waiting.sendall(
        b"POST /api/code/sessions HTTP/1.1\r\nHost: 127.0.0.1\r\n"
        + f"Cookie: {TOKEN_COOKIE}={token}\r\nContent-Type: application/json\r\n".encode()
        + f"Content-Length: {len(body)}\r\n\r\n".encode()
        + body
    )
    second = supervised.start()
    assert second != first
    assert supervised.backend.port == port
    assert hung_up_without_answering(waiting)
    with api(port, token) as client:
        sessions = client.get("/api/sessions").json()
    assert str(environment) not in json.dumps(sessions)
    assert supervised.exits == 1


def test_stopping_shuts_the_child_down_cleanly_and_frees_the_port(
    supervised: Supervised, environment: Path
):
    child = supervised.start()
    port = supervised.backend.port
    supervised.backend.stop()
    supervised.backend.stop()
    assert not alive(child)
    assert supervised.exits == 0
    log = (environment / "data" / "logs" / "verstehen.log").read_text()
    assert "Application shutdown complete" in log
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", port), timeout=5)
    supervised.backend.start()
    assert supervised.backend.pid is None


@pytest.mark.parametrize("delay", [0, 0.6])
def test_quitting_while_the_backend_starts_leaves_no_child(
    supervised: Supervised, delay: float
):
    supervised.backend.start()
    child = supervised.backend.pid
    assert child is not None
    waiter = threading.Thread(target=supervised.backend.wait_until_healthy)
    waiter.start()
    time.sleep(delay)
    started = time.monotonic()
    supervised.backend.stop()
    waiter.join(10)
    assert not waiter.is_alive()
    assert time.monotonic() - started < launch.STOP_TIMEOUT_SECONDS
    assert not alive(child)
    assert supervised.exits == 0


def test_a_taken_preferred_port_gives_another_one(
    supervised: Supervised, monkeypatch: pytest.MonkeyPatch
):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        monkeypatch.setattr(launch, "PREFERRED_PORT", port)
        supervised.start()
        assert supervised.backend.port not in (0, port)


def test_a_backend_that_cannot_start_says_why_and_can_be_tried_again(
    supervised: Supervised, environment: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(environment / "missing"))
    supervised.backend.start()
    with pytest.raises(ServerStartupError, match="missing"):
        supervised.backend.wait_until_healthy()
    supervised.backend.stop_child()
    assert supervised.exits == 0
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(environment / "spa"))
    supervised.start()


def test_a_child_that_dies_before_it_is_ready_is_a_startup_failure(environment: Path):
    running = Supervised(command=(sys.executable, "-c", "raise SystemExit(7)"))
    running.backend.start()
    with pytest.raises(ServerStartupError, match="the server stopped"):
        running.backend.wait_until_healthy()
    running.backend.stop()
    assert running.exits == 0


def test_a_child_that_ignores_the_shutdown_is_killed(
    environment: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(split_process, "STOP_TIMEOUT_SECONDS", 1)
    running = Supervised(command=(sys.executable, "-c", "import time; time.sleep(60)"))
    running.backend.start()
    child = running.backend.pid
    assert child is not None
    with pytest.raises(ServerStartupError, match="took longer"):
        running.backend.wait_until_healthy(timeout=0.2)
    running.backend.stop()
    assert not alive(child)


PARENT = """
import json, sys, time
from pathlib import Path
from backend.tests.shell.split_support import descendants, open_shell_terminal
from backend.tests.shell.test_split_process import Supervised
from verstehen.desktop import launch

launch.PREFERRED_PORT = 0

running = Supervised()
child = running.start()
open_shell_terminal(running.backend.port, running.backend.token, Path(sys.argv[1]))
print(json.dumps([child, *descendants(child)]), flush=True)
time.sleep(60)
"""


def test_killing_the_shell_leaves_no_backend_and_no_terminal(environment: Path):
    parent = subprocess.Popen(
        [sys.executable, "-c", PARENT, str(environment)],
        cwd=REPOSITORY,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert parent.stdout is not None
        pids = json.loads(parent.stdout.readline())
        assert len(pids) > 1
        parent.kill()
        parent.wait(10)
        assert wait_until_gone(pids) == []
    finally:
        parent.kill()
        parent.communicate()
    log = (environment / "data" / "logs" / "verstehen.log").read_text()
    assert "Application shutdown complete" in log
