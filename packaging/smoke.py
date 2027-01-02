import asyncio
import contextlib
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from verstehen.local import BACKEND_FLAG
from verstehen.local.endpoint import read_advertisement
from verstehen.store.database import open_database
from verstehen.store.plugins import PluginsStore
from verstehen.store.settings import SettingsStore

START_TIMEOUT_SECONDS = 60
STOP_TIMEOUT_SECONDS = 20
SERVER_EXITED = re.compile(r"The connection to the server was lost")
LISTENING_PORT = re.compile(r"Starting mode=desktop .* port=(\d+)")
PAGE_API_CALL = re.compile(r'"GET /api/(?!health)\S+ HTTP/1\.1" 200')
MARIMO_STATE = re.compile(
    r'"POST /api/plugins/marimo-visualizer/call/request HTTP/1\.1" 200'
)


async def check_migration(path: Path) -> None:
    async with open_database(path) as database:
        assert await SettingsStore(database).get("packaging-smoke") is None


def smoke_env(data_dir: str) -> dict[str, str]:
    """Use Cocoa on macOS and offscreen Qt in the Arch build container."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("VERSTEHEN_")}
    env["VERSTEHEN_DATA_DIR"] = data_dir
    # The backend outlives the window until it has been idle this long.
    env["VERSTEHEN_IDLE_MINUTES"] = "0.1"
    if sys.platform == "darwin":
        env["QT_QPA_PLATFORM"] = "cocoa"
    else:
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu --no-sandbox"
    return env


def read_log(data_dir: str, name: str = "verstehen.log") -> str:
    log = Path(data_dir) / "logs" / name
    return log.read_text("utf-8", errors="replace") if log.exists() else ""


def wait_for_log(
    data_dir: str, pattern: re.Pattern[str], what: str, name: str = "verstehen.log"
) -> re.Match[str]:
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if found := pattern.search(read_log(data_dir, name)):
            return found
        time.sleep(0.5)
    raise AssertionError(f"No {what} within {START_TIMEOUT_SECONDS} seconds")


def wait_until_gone(session_id: int) -> list[str]:
    """Processes still in the app's session after a short grace period."""
    deadline = time.monotonic() + 5
    while (members := session_members(session_id)) and time.monotonic() < deadline:
        time.sleep(0.2)
    return [f"{pid}:{command}" for pid, command in members.items()]


def session_members(session_id: int) -> dict[int, str]:
    """Command lines of the live processes in the app's session; exited ones awaiting a reaper do not count."""
    if sys.platform == "darwin":
        processes = subprocess.check_output(
            ["ps", "-axo", "pid=,stat=,command="], text=True
        )
        members = {}
        for line in processes.splitlines():
            pid, state, command = line.split(maxsplit=2)
            if not state.startswith("Z"):
                try:
                    if os.getsid(int(pid)) == session_id:
                        members[int(pid)] = command
                except ProcessLookupError:
                    continue
        return members
    members = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
            command = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        state, _, _, session = stat.rsplit(")", 1)[1].split()[:4]
        if int(session) == session_id and state != "Z":
            members[int(entry.name)] = command.replace(b"\0", b" ").decode(
                errors="replace"
            )
    return members


def is_running(pid: int) -> bool:
    state = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
    ).stdout.strip()
    return bool(state) and not state.startswith("Z")


def backend_pid(data_dir: str) -> int | None:
    advertisement = read_advertisement(Path(data_dir))
    if advertisement is None or not is_running(advertisement.pid):
        return None
    return advertisement.pid


def backend_process(window: int, data_dir: str) -> int:
    """The backend the window started; fails unless both processes are up."""
    assert window in session_members(window), "The window process is gone"
    backend = backend_pid(data_dir)
    assert backend is not None, "Expected a backend process"
    command = subprocess.check_output(
        ["ps", "-o", "command=", "-p", str(backend)], text=True
    )
    assert BACKEND_FLAG in command, f"Not the packaged backend: {command}"
    if sys.platform == "linux":
        maps = Path(f"/proc/{backend}/maps").read_text(errors="replace")
        assert "libQt6" not in maps, "The backend process loaded Qt"
    return backend


@contextlib.contextmanager
def running_app(binary: Path, env: dict[str, str]) -> Iterator[subprocess.Popen]:
    """The app in its own session, with its logs printed on failure and nothing left over."""
    data_dir = env["VERSTEHEN_DATA_DIR"]
    with subprocess.Popen(
        [binary], env=env, start_new_session=True, stdout=subprocess.DEVNULL
    ) as process:
        try:
            yield process
        except Exception:
            print(read_log(data_dir), file=sys.stderr)
            print(read_log(data_dir, "desktop.log"), file=sys.stderr)
            raise
        finally:
            for pid in [*session_members(process.pid), backend_pid(data_dir)]:
                if pid is not None:
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(pid, signal.SIGKILL)


def check_sigterm_leaves_nothing(process: subprocess.Popen, data_dir: str) -> None:
    process.send_signal(signal.SIGTERM)
    assert process.wait(timeout=STOP_TIMEOUT_SECONDS) == 0
    leftover = wait_until_gone(process.pid)
    assert not leftover, f"Processes left after shutdown: {leftover}"
    deadline = time.monotonic() + STOP_TIMEOUT_SECONDS
    while backend_pid(data_dir) and time.monotonic() < deadline:
        time.sleep(0.5)
    assert backend_pid(data_dir) is None, "The idle backend did not stop"


def check_the_page_is_served(port: int) -> None:
    with urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
        assert response.status == 200 and b"<html" in response.read(4096).lower()
    try:
        urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5)
    except HTTPError as error:
        assert error.code == 403
    else:
        raise AssertionError("Health without the cookie was not refused")


def check_qt_libraries_resolve(app_dir: Path) -> None:
    """Every shipped library finds the Qt libraries it links to, so the spec's Qt filter dropped none in use."""
    internal = app_dir / "_internal"
    env = {**os.environ, "LD_LIBRARY_PATH": str(internal)}
    files = [*internal.rglob("*.so*"), *internal.rglob("QtWebEngineProcess")]
    missing = set()
    for path in files:
        if path.is_file() and not path.is_symlink():
            linked = subprocess.run(
                ["ldd", path], env=env, capture_output=True, text=True
            )
            missing |= {
                f"{path.relative_to(internal)}: {name}"
                for name in re.findall(r"(libQt6\S+) => not found", linked.stdout)
            }
    assert not missing, (
        f"Qt libraries dropped by verstehen.spec but still linked: {sorted(missing)}"
    )


def check_the_running_app(binary: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="verstehen-smoke-") as directory:
        env = smoke_env(directory)
        subprocess.run([binary, "--self-check"], env=env, check=True, timeout=120)
        PluginsStore(Path(directory)).set_enabled("marimo-visualizer", True)
        with running_app(binary, env) as process:
            port = int(wait_for_log(directory, LISTENING_PORT, "server start").group(1))
            wait_for_log(directory, PAGE_API_CALL, "API call from the window")
            wait_for_log(
                directory, MARIMO_STATE, "Marimo settings from the desktop plugin"
            )
            check_the_page_is_served(port)
            backend_process(process.pid, directory)
            check_sigterm_leaves_nothing(process, directory)
        assert (Path(directory) / "verstehen.db").exists()
        asyncio.run(check_migration(Path(directory) / "verstehen.db"))
    print(
        "window and Marimo settings API calls with the cookie: 200; / served; health without cookie: 403; "
        "window and backend processes up; SIGTERM: exit 0, idle backend stopped; migrations: OK"
    )


def check_a_killed_server(binary: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="verstehen-smoke-") as directory:
        with running_app(binary, smoke_env(directory)) as process:
            wait_for_log(directory, PAGE_API_CALL, "API call from the window")
            os.kill(backend_process(process.pid, directory), signal.SIGKILL)
            wait_for_log(
                directory, SERVER_EXITED, "notice of the dead server", "desktop.log"
            )
            time.sleep(2)
            assert process.poll() is None, "The window went down with the server"
            check_sigterm_leaves_nothing(process, directory)
    print("server killed: window stayed; SIGTERM: exit 0, no process left")


def smoke(binary: Path) -> None:
    if sys.platform == "linux":
        check_qt_libraries_resolve(binary.parent)
    check_the_running_app(binary)
    check_a_killed_server(binary)


if __name__ == "__main__":
    smoke(Path(sys.argv[1]).resolve())
