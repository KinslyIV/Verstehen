import contextlib
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace

import httpx2
import pytest

from backend.tests.shell.process_support import (
    REPOSITORY,
    alive,
    api,
    descendants,
    open_shell_terminal,
    open_sockets,
    read_proc,
    stop_backend,
    wait_until_gone,
)
from backend.tests.shell.test_window_channel import Window
from verstehen.desktop import backend_link
from verstehen.desktop.backend_link import BackendLink
from verstehen.desktop.native_host import NativeHost
from verstehen.local import BACKEND_FLAG, client
from verstehen.local.client import BackendUnavailable, connect_backend, reach_backend
from verstehen.local.endpoint import read_advertisement
from verstehen.local.messages import (
    Cancel,
    Hello,
    PickFolder,
    Request,
    Response,
)

pytestmark = pytest.mark.slow

ENTRYPOINT = REPOSITORY / "backend" / "packaging" / "entrypoint.py"
IDLE_SECONDS = 3


class Desktop:
    """A scripted window's link to the backend, with a count of the losses it reported."""

    def __init__(self, **options) -> None:
        self.window = Window()
        self.losses = 0
        self.lost = threading.Event()
        host = NativeHost(
            self.window.demo_runner,
            self.window.pick_folder,
            self.window.pick_files,
            self.window,
            self.window,
        )
        self.link = BackendLink(host, self._lost, **options)

    def _lost(self) -> None:
        self.losses += 1
        self.lost.set()

    def connect(self) -> int:
        self.link.connect()
        pid = self.link.pid
        assert pid is not None
        return pid


@pytest.fixture
def environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body></body>")
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(spa))
    monkeypatch.setenv("VERSTEHEN_IDLE_MINUTES", str(IDLE_SECONDS / 60))
    monkeypatch.setenv("SHELL", "/bin/sh")
    # Tests run in parallel: never take the port another test's backend has.
    monkeypatch.setenv("VERSTEHEN_DESKTOP_PORT", "0")
    yield tmp_path
    stop_backend(tmp_path / "data")


@pytest.fixture
def desktop(environment: Path) -> Iterator[Desktop]:
    running = Desktop()
    yield running
    running.link.close()


def test_the_backend_serves_the_window_with_its_token_and_dialogs(desktop: Desktop):
    desktop.connect()
    with api(desktop.link.port, desktop.link.token) as http:
        assert http.get("/api/health").json() == {"status": "ok", "desktop": True}
        assert http.post("/api/files/pick-folder").json() == {"path": "/chosen"}
        desktop.window.folder, desktop.window.files = None, []
        assert http.post("/api/files/pick-folder").json() == {"path": None}
        assert http.post("/api/files/pick-files").json() == {"paths": []}


def test_the_backend_process_never_loads_qt(desktop: Desktop):
    mapped = read_proc(desktop.connect(), "maps")
    assert b"python" in mapped
    assert b"PySide6" not in mapped and b"libQt6" not in mapped


def holds_file(pid: int, path: Path) -> bool:
    try:
        return any(
            os.readlink(entry) == str(path)
            for entry in Path(f"/proc/{pid}/fd").iterdir()
        )
    except OSError:
        return False


def test_no_process_gets_a_token_or_the_backends_sockets_and_lock(
    desktop: Desktop, environment: Path
):
    backend = desktop.connect()
    tokens = [desktop.link.token.encode(), connect_backend().token.encode()]
    open_shell_terminal(desktop.link.port, desktop.link.token, environment)
    below = descendants(backend)
    assert below, "the terminal should have started a process"
    private = open_sockets(backend)
    lock = environment / "data" / "backend.lock"
    assert holds_file(backend, lock)
    backend_env = read_proc(backend, "environ")
    assert backend_env, backend
    for token in tokens:
        assert token not in read_proc(backend, "cmdline")
        assert token not in backend_env
    inspected = 0
    for pid in below:
        try:
            environ = Path(f"/proc/{pid}/environ").read_bytes()
            cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
        except FileNotFoundError, ProcessLookupError:
            continue
        if not alive(pid):
            continue
        assert environ, pid
        inspected += 1
        for token in tokens:
            assert token not in cmdline
            assert token not in environ
    assert inspected >= 1, "the terminal should still be running"
    for pid in below:
        assert not private & open_sockets(pid)
        assert not holds_file(pid, lock)
    desktop.link.close()
    assert wait_until_gone([backend, *below]) == []
    logs = list((environment / "data" / "logs").iterdir())
    assert logs
    assert all(token not in log.read_bytes() for log in logs for token in tokens)
    assert all(token not in lock.read_bytes() for token in tokens)


def test_a_killed_backend_is_reported_once_and_restarts_on_the_same_port(
    desktop: Desktop, environment: Path
):
    first = desktop.connect()
    port = desktop.link.port
    open_shell_terminal(port, desktop.link.token, environment)
    terminal = descendants(first)
    os.kill(first, signal.SIGKILL)
    assert desktop.lost.wait(10)
    assert not desktop.link.attached
    assert wait_until_gone(terminal) == []
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", port), timeout=5)
    assert desktop.connect() != first
    assert desktop.link.port == port
    assert desktop.losses == 1


def test_closing_the_window_ends_its_terminals_and_leaves_the_backend_to_clients(
    desktop: Desktop, environment: Path
):
    backend = desktop.connect()
    open_shell_terminal(desktop.link.port, desktop.link.token, environment)
    terminal = descendants(backend)
    desktop.link.close()
    desktop.link.close()
    assert wait_until_gone(terminal) == []
    assert connect_backend().pid == backend
    assert desktop.losses == 0


def test_the_backend_stays_for_a_window_and_shuts_down_cleanly_once_idle(
    desktop: Desktop, environment: Path
):
    backend = desktop.connect()
    port = desktop.link.port
    time.sleep(IDLE_SECONDS + 1.5)
    assert alive(backend)
    closed = time.monotonic()
    desktop.link.close()
    assert wait_until_gone([backend]) == []
    assert time.monotonic() - closed >= IDLE_SECONDS - 0.5
    log = (environment / "data" / "logs" / "verstehen.log").read_text()
    assert "Application shutdown complete" in log
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", port), timeout=5)
    advertisement = read_advertisement(environment / "data")
    assert advertisement is not None
    assert not Path(advertisement.socket).exists()


def test_a_window_attaches_to_the_backend_a_client_started(desktop: Desktop):
    started = connect_backend()
    assert desktop.connect() == started.pid
    assert desktop.link.token != started.token
    with api(desktop.link.port, desktop.link.token) as http:
        assert http.post("/api/files/pick-folder").json() == {"path": "/chosen"}


def test_a_window_gives_a_client_started_backend_its_environment(
    desktop: Desktop, environment: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("CLIENT_ONLY", "yes")
    started = connect_backend()
    monkeypatch.delenv("CLIENT_ONLY")
    monkeypatch.setenv("WINDOW_ONLY", "yes")
    desktop.connect()
    open_shell_terminal(desktop.link.port, desktop.link.token, environment)
    (shell, *_) = descendants(started.pid)
    variables = read_proc(shell, "environ").split(b"\0")
    assert b"WINDOW_ONLY=yes" in variables
    assert b"CLIENT_ONLY=yes" not in variables


CONNECT = """
from verstehen.local.client import connect_backend
print(connect_backend().pid)
"""


def test_clients_racing_to_start_share_one_backend(environment: Path):
    racers = [
        subprocess.Popen(
            [sys.executable, "-c", CONNECT], stdout=subprocess.PIPE, text=True
        )
        for _ in range(6)
    ]
    pids = {int(racer.communicate(timeout=60)[0]) for racer in racers}
    assert len(pids) == 1
    assert [racer.returncode for racer in racers] == [0] * len(racers)
    advertisement = read_advertisement(environment / "data")
    assert advertisement is not None and {advertisement.pid} == pids


def test_what_a_killed_backend_left_behind_does_not_stop_the_next_one(
    environment: Path,
):
    first = connect_backend().pid
    os.kill(first, signal.SIGKILL)
    assert wait_until_gone([first]) == []
    advertisement = read_advertisement(environment / "data")
    assert advertisement is not None and Path(advertisement.socket).exists()
    assert connect_backend().pid != first


def test_a_backend_from_another_build_is_replaced_only_while_no_window_uses_it(
    desktop: Desktop, monkeypatch: pytest.MonkeyPatch
):
    old = connect_backend().pid
    monkeypatch.setattr(client, "build_id", lambda: "an upgrade")
    new = connect_backend().pid
    assert new != old
    assert wait_until_gone([old]) == []
    attached = desktop.connect()
    assert attached != new
    assert connect_backend().pid == attached


@pytest.mark.parametrize("role", ["client", "window"])
def test_a_backend_from_another_build_is_kept_while_a_request_is_in_flight(
    desktop: Desktop, monkeypatch: pytest.MonkeyPatch, role: str
):
    old = connect_backend()
    port = int(old.base_url.rsplit(":", 1)[1])
    with socket.create_connection(("127.0.0.1", port), timeout=10) as unfinished:
        unfinished.sendall(
            b"POST /api/code/external/mcp HTTP/1.1\r\nHost: 127.0.0.1\r\n"
            + f"Authorization: Bearer {old.token}\r\n".encode()
            + b"Content-Type: application/json\r\nContent-Length: 100\r\n\r\n"
        )
        time.sleep(0.5)
        monkeypatch.setattr(client, "build_id", lambda: "an upgrade")
        pid = connect_backend().pid if role == "client" else desktop.connect()
        assert pid == old.pid
        assert alive(old.pid)


def test_a_taken_preferred_port_gives_another_one(
    desktop: Desktop, monkeypatch: pytest.MonkeyPatch
):
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        monkeypatch.setenv("VERSTEHEN_DESKTOP_PORT", str(port))
        desktop.connect()
        assert desktop.link.port not in (0, port)


def test_a_backend_that_cannot_start_says_why_and_can_be_tried_again(
    desktop: Desktop, environment: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(environment / "missing"))
    with pytest.raises(BackendUnavailable, match="missing"):
        desktop.link.connect()
    assert desktop.losses == 0
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(environment / "spa"))
    desktop.connect()


def counted_exit(starts: Path) -> tuple[str, ...]:
    """A backend command that notes each start and dies before it is ready."""
    code = f"open({str(starts)!r}, 'a').write('x'); raise SystemExit(7)"
    return (sys.executable, "-c", code)


def test_what_the_backend_asks_before_the_window_exists_waits_for_it(
    environment: Path,
):
    window = Window()
    link = BackendLink()
    try:
        link.begin()
        deadline = time.monotonic() + 30
        while not link.attached and time.monotonic() < deadline:
            time.sleep(0.05)
        answers: list[object] = []

        def ask() -> None:
            with api(link.port, link.token) as http:
                answers.append(http.post("/api/files/pick-folder").json())

        asking = threading.Thread(target=ask)
        asking.start()
        time.sleep(0.5)
        assert answers == []
        host = NativeHost(
            window.demo_runner, window.pick_folder, window.pick_files, window, window
        )
        link.serve(host, lambda: None)
        asking.join(10)
        assert answers == [{"path": "/chosen"}]
    finally:
        link.close()


def wait_for(done: Callable[[], object], seconds: float = 30) -> None:
    deadline = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.05)


def test_a_request_from_before_the_window_never_hides_that_its_backend_went(
    environment: Path,
):
    window = Window()
    asked: list[bool] = []

    async def pick_folder() -> str | None:
        asked.append(True)
        return None

    link = BackendLink()
    try:
        link.begin()
        wait_for(lambda: link.attached)

        def ask() -> None:
            with contextlib.suppress(httpx2.HTTPError):
                with api(link.port, link.token) as http:
                    http.post("/api/files/pick-folder")

        threading.Thread(target=ask, daemon=True).start()
        time.sleep(0.5)
        pid = link.pid
        assert pid is not None
        os.kill(pid, signal.SIGKILL)
        wait_for(lambda: not link.attached, 10)
        host = NativeHost(
            window.demo_runner, pick_folder, window.pick_files, window, window
        )
        link.serve(host, lambda: None)
        time.sleep(0.5)
        assert asked == []
    finally:
        link.close()


class Connection:
    """A stand-in for a `ControlLink` that keeps what was answered over it."""

    def __init__(self) -> None:
        self.answers: list[object] = []
        self.channel = SimpleNamespace(
            send=self.answers.append, closed=threading.Event()
        )

    def close(self) -> None:
        self.channel.closed.set()


def ask_over(connection: Connection, on_message, number: int) -> None:
    on_message(Request(id=number, call=PickFolder()), connection.channel.send)


def test_a_request_cancelled_before_the_window_exists_never_runs(
    environment: Path, monkeypatch: pytest.MonkeyPatch
):
    window = Window()
    host = NativeHost(
        window.demo_runner, window.pick_folder, window.pick_files, window, window
    )
    chosen = Connection()

    def reach(hello, on_message, on_close, **_):
        ask_over(chosen, on_message, 1)
        ask_over(chosen, on_message, 2)
        on_message(Cancel(id=1), chosen.channel.send)
        return chosen, SimpleNamespace(pid=1)

    monkeypatch.setattr(backend_link, "reach_backend", reach)
    link = BackendLink()
    try:
        link.connect()
        link.serve(host, lambda: None)
        wait_for(lambda: chosen.answers, 10)
        time.sleep(0.2)
        assert chosen.answers == [Response(id=2, result="/chosen")]
    finally:
        link.close()


def test_a_window_arriving_while_a_backend_is_replaced_runs_nothing_for_the_old_one(
    environment: Path, monkeypatch: pytest.MonkeyPatch
):
    window = Window()
    host = NativeHost(
        window.demo_runner, window.pick_folder, window.pick_files, window, window
    )
    old, new = Connection(), Connection()
    link = BackendLink()

    def reach(hello, on_message, on_close, **_):
        ask_over(old, on_message, 1)
        link.serve(host, lambda: None)
        ask_over(old, on_message, 2)
        # Time for anything wrongly run for the old backend to answer it.
        time.sleep(0.2)
        on_close(old)
        ask_over(new, on_message, 3)
        return new, SimpleNamespace(pid=1)

    monkeypatch.setattr(backend_link, "reach_backend", reach)
    try:
        link.connect()
        wait_for(lambda: new.answers, 10)
        assert old.answers == []
        assert new.answers == [Response(id=3, result="/chosen")]
    finally:
        link.close()


def test_a_backend_that_died_before_the_window_asked_is_a_failed_start(
    environment: Path,
):
    link = BackendLink()
    try:
        link.begin()
        wait_for(lambda: link.attached)
        pid = link.pid
        assert pid is not None
        os.kill(pid, signal.SIGKILL)
        wait_for(lambda: not link.attached, 10)
        with pytest.raises(BackendUnavailable, match="the server stopped"):
            link.connect()
        assert not link.attached
        # Only a later try starts another.
        link.connect()
        assert link.attached
    finally:
        link.close()


def test_the_failure_of_a_connection_begun_early_starts_no_second_backend(
    environment: Path,
):
    starts = environment / "starts"
    link = BackendLink(command=counted_exit(starts))
    link.begin()
    with pytest.raises(BackendUnavailable, match="the server stopped"):
        link.connect()
    assert starts.read_text() == "x"
    # A Reload after it tries again.
    with pytest.raises(BackendUnavailable, match="the server stopped"):
        link.connect()
    assert starts.read_text() == "xx"


def test_a_connection_begun_early_uses_the_backend_that_is_already_running(
    environment: Path,
):
    running = connect_backend()
    starts = environment / "starts"
    link = BackendLink(command=counted_exit(starts))
    link.begin()
    link.connect()
    assert link.pid == running.pid
    assert not starts.exists()
    link.close()


def test_a_data_directory_that_is_a_file_is_reported(
    environment: Path, monkeypatch: pytest.MonkeyPatch
):
    (environment / "file").write_text("not a directory")
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(environment / "file"))
    with pytest.raises(BackendUnavailable, match="file"):
        connect_backend()


def test_a_backend_that_dies_before_it_is_ready_is_a_startup_failure(
    environment: Path,
):
    with pytest.raises(BackendUnavailable, match="the server stopped"):
        reach_backend(
            Hello(role="client"),
            command=(sys.executable, "-c", "raise SystemExit(7)"),
        )


def test_a_backend_that_never_listens_is_killed(
    environment: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(client, "STOP_TIMEOUT_SECONDS", 1)
    pid_file = environment / "pid"
    stubborn = (
        "import os, signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
        f"open({str(pid_file)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
    )
    with pytest.raises(BackendUnavailable, match="took longer"):
        reach_backend(
            Hello(role="client"),
            command=(sys.executable, "-c", stubborn),
            timeout=3,
        )
    assert not alive(int(pid_file.read_text()))


def test_the_packaged_apps_flag_runs_the_backend(environment: Path):
    running = Desktop(command=(sys.executable, str(ENTRYPOINT), BACKEND_FLAG))
    try:
        running.connect()
        with api(running.link.port, running.link.token) as http:
            assert http.get("/api/health").status_code == 200
    finally:
        running.link.close()


@pytest.mark.parametrize("delay", [0.05, 0.6])
def test_closing_the_window_while_the_backend_starts_gives_up_at_once(
    desktop: Desktop, environment: Path, delay: float
):
    connecting = threading.Thread(target=desktop.link.connect)
    connecting.start()
    time.sleep(delay)
    started = time.monotonic()
    desktop.link.close()
    connecting.join(10)
    assert not connecting.is_alive()
    assert time.monotonic() - started < 2
    assert not desktop.link.attached
    assert desktop.losses == 0
    deadline = time.monotonic() + 30
    while (advertisement := read_advertisement(environment / "data")) is None:
        if time.monotonic() > deadline:
            return  # Closed before a backend was even started.
        time.sleep(0.1)
    assert wait_until_gone([advertisement.pid], timeout=40) == []


PARENT = """
import json, sys, time
from pathlib import Path
from backend.tests.shell.process_support import descendants, open_shell_terminal
from backend.tests.shell.test_backend_lifecycle import Desktop

running = Desktop()
backend = running.connect()
open_shell_terminal(running.link.port, running.link.token, Path(sys.argv[1]))
print(json.dumps([backend, *descendants(backend)]), flush=True)
time.sleep(60)
"""


def test_killing_the_window_leaves_no_terminal_and_the_backend_idles_out(
    environment: Path,
):
    parent = subprocess.Popen(
        [sys.executable, "-c", PARENT, str(environment)],
        cwd=REPOSITORY,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        assert parent.stdout is not None
        backend, *terminal = json.loads(parent.stdout.readline())
        parent.kill()
        parent.wait(10)
        assert terminal
        assert wait_until_gone(terminal) == []
        assert wait_until_gone([backend]) == []
    finally:
        parent.kill()
        parent.communicate()
    log = (environment / "data" / "logs" / "verstehen.log").read_text()
    assert "Application shutdown complete" in log
