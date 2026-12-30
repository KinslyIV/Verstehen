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

from backend.tests.shell.process_support import (
    REPOSITORY,
    alive,
    api,
    descendants,
    open_shell_terminal,
    open_sockets,
    read_proc,
    wait_until_gone,
)
from backend.tests.shell.test_window_channel import Window
from verstehen.config import TOKEN_COOKIE
from verstehen.desktop import SERVER_CHILD_FLAG, server_process
from verstehen.desktop.native_host import NativeHost
from verstehen.desktop.server_process import ServerProcess, ServerStartupError

pytestmark = pytest.mark.slow

ENTRYPOINT = REPOSITORY / "backend" / "packaging" / "entrypoint.py"


class Supervised:
    """A server child under a scripted window, with a count of the crashes it reported."""

    def __init__(self, **options) -> None:
        self.window = Window()
        self.exits = 0
        self.exited = threading.Event()
        host = NativeHost(
            self.window.demo_runner,
            self.window.pick_folder,
            self.window.pick_files,
            self.window,
        )
        self.server = ServerProcess(host, self._exited, **options)

    def _exited(self) -> None:
        self.exits += 1
        self.exited.set()

    def start(self) -> int:
        self.server.start()
        self.server.wait_until_healthy()
        pid = self.server.pid
        assert pid is not None
        return pid


@pytest.fixture
def environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body></body>")
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(spa))
    monkeypatch.setenv("SHELL", "/bin/sh")
    # Tests run in parallel: never take the port another test's window has only bound so far.
    monkeypatch.setenv("VERSTEHEN_DESKTOP_PORT", "0")
    return tmp_path


@pytest.fixture
def supervised(environment: Path) -> Iterator[Supervised]:
    running = Supervised()
    yield running
    running.server.stop()


def test_the_server_serves_the_windows_port_with_its_token_and_dialogs(
    supervised: Supervised,
):
    supervised.start()
    with api(supervised.server.port, supervised.server.token) as client:
        assert client.get("/api/health").json() == {"status": "ok", "desktop": True}
        assert client.post("/api/files/pick-folder").json() == {"path": "/chosen"}
        supervised.window.folder, supervised.window.files = None, []
        assert client.post("/api/files/pick-folder").json() == {"path": None}
        assert client.post("/api/files/pick-files").json() == {"paths": []}


def test_the_server_process_never_loads_qt(supervised: Supervised):
    child = supervised.start()
    mapped = read_proc(child, "maps")
    assert b"python" in mapped
    assert b"PySide6" not in mapped and b"libQt6" not in mapped


def test_no_process_gets_the_token_the_channel_or_the_listener(
    supervised: Supervised, environment: Path
):
    child = supervised.start()
    open_shell_terminal(supervised.server.port, supervised.server.token, environment)
    token = supervised.server.token.encode()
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
    supervised.server.stop()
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


def test_a_killed_server_is_reported_once_and_restarts_on_the_same_port_without_replay(
    supervised: Supervised, environment: Path
):
    first = supervised.start()
    port, token = supervised.server.port, supervised.server.token
    open_shell_terminal(port, token, environment)
    terminal = descendants(first)
    os.kill(first, signal.SIGKILL)
    assert supervised.exited.wait(10)
    assert not supervised.server.running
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
    assert supervised.server.port == port
    assert hung_up_without_answering(waiting)
    with api(port, token) as client:
        sessions = client.get("/api/sessions").json()
    assert str(environment) not in json.dumps(sessions)
    assert supervised.exits == 1


def test_stopping_shuts_the_child_down_cleanly_and_frees_the_port(
    supervised: Supervised, environment: Path
):
    child = supervised.start()
    port = supervised.server.port
    supervised.server.stop()
    supervised.server.stop()
    assert not alive(child)
    assert supervised.exits == 0
    log = (environment / "data" / "logs" / "verstehen.log").read_text()
    assert "Application shutdown complete" in log
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", port), timeout=5)
    supervised.server.start()
    assert supervised.server.pid is None


@pytest.mark.parametrize("delay", [0, 0.6])
def test_quitting_while_the_server_starts_leaves_no_child(
    supervised: Supervised, delay: float
):
    supervised.server.start()
    child = supervised.server.pid
    assert child is not None
    waiter = threading.Thread(target=supervised.server.wait_until_healthy)
    waiter.start()
    time.sleep(delay)
    started = time.monotonic()
    supervised.server.stop()
    waiter.join(10)
    assert not waiter.is_alive()
    assert time.monotonic() - started < server_process.STOP_TIMEOUT_SECONDS
    assert not alive(child)
    assert supervised.exits == 0


def test_a_taken_preferred_port_gives_another_one(
    supervised: Supervised, monkeypatch: pytest.MonkeyPatch
):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        monkeypatch.setenv("VERSTEHEN_DESKTOP_PORT", str(port))
        supervised.start()
        assert supervised.server.port not in (0, port)


def test_a_server_that_cannot_start_says_why_and_can_be_tried_again(
    supervised: Supervised, environment: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(environment / "missing"))
    supervised.server.start()
    with pytest.raises(ServerStartupError, match="missing"):
        supervised.server.wait_until_healthy()
    supervised.server.stop_child()
    assert supervised.exits == 0
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(environment / "spa"))
    supervised.start()


def test_a_child_that_dies_before_it_is_ready_is_a_startup_failure(environment: Path):
    running = Supervised(command=(sys.executable, "-c", "raise SystemExit(7)"))
    running.server.start()
    with pytest.raises(ServerStartupError, match="the server stopped"):
        running.server.wait_until_healthy()
    running.server.stop()
    assert running.exits == 0


def test_a_child_that_ignores_the_shutdown_is_killed(
    environment: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(server_process, "STOP_TIMEOUT_SECONDS", 1)
    stubborn = (
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        "print(flush=True); time.sleep(60)"
    )
    running = Supervised(command=(sys.executable, "-c", stubborn))
    running.server.start()
    child = running.server.pid
    assert child is not None
    with pytest.raises(ServerStartupError, match="took longer"):
        running.server.wait_until_healthy(timeout=1)
    running.server.stop()
    assert not alive(child)


def test_the_packaged_apps_flag_runs_the_server(environment: Path):
    running = Supervised(command=(sys.executable, str(ENTRYPOINT), SERVER_CHILD_FLAG))
    try:
        running.start()
        with api(running.server.port, running.server.token) as client:
            assert client.get("/api/health").status_code == 200
    finally:
        running.server.stop()


PARENT = """
import json, sys, time
from pathlib import Path
from backend.tests.shell.process_support import descendants, open_shell_terminal
from backend.tests.shell.test_server_process import Supervised

running = Supervised()
if sys.argv[2] == "starting":
    running.server.start()
    print(json.dumps([running.server.pid]), flush=True)
else:
    child = running.start()
    open_shell_terminal(running.server.port, running.server.token, Path(sys.argv[1]))
    print(json.dumps([child, *descendants(child)]), flush=True)
time.sleep(60)
"""


@pytest.mark.parametrize("moment", ["serving", "starting"])
def test_killing_the_window_leaves_no_server_and_no_terminal(
    environment: Path, moment: str
):
    parent = subprocess.Popen(
        [sys.executable, "-c", PARENT, str(environment), moment],
        cwd=REPOSITORY,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert parent.stdout is not None
        pids = json.loads(parent.stdout.readline())
        parent.kill()
        parent.wait(10)
        assert wait_until_gone(pids) == []
    finally:
        parent.kill()
        parent.communicate()
    if moment == "serving":
        assert len(pids) > 1
        log = (environment / "data" / "logs" / "verstehen.log").read_text()
        assert "Application shutdown complete" in log
