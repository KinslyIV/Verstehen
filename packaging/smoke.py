import asyncio
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from verstehen.store.database import open_database
from verstehen.store.plugins import PluginsStore
from verstehen.store.settings import SettingsStore

START_TIMEOUT_SECONDS = 60
STOP_TIMEOUT_SECONDS = 20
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
    if sys.platform == "darwin":
        env["QT_QPA_PLATFORM"] = "cocoa"
    else:
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["QTWEBENGINE_CHROMIUM_FLAGS"] = "--disable-gpu --no-sandbox"
    return env


def read_log(data_dir: str) -> str:
    log = Path(data_dir) / "logs" / "verstehen.log"
    return log.read_text("utf-8", errors="replace") if log.exists() else ""


def wait_for_log(data_dir: str, pattern: re.Pattern[str], what: str) -> re.Match[str]:
    deadline = time.monotonic() + START_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        if found := pattern.search(read_log(data_dir)):
            return found
        time.sleep(0.5)
    raise AssertionError(f"No {what} within {START_TIMEOUT_SECONDS} seconds")


def wait_until_gone(session_id: int) -> list[str]:
    """Names of processes still in the app's session after a short grace period."""
    deadline = time.monotonic() + 5
    while (members := session_members(session_id)) and time.monotonic() < deadline:
        time.sleep(0.2)
    return members


def session_members(session_id: int) -> list[str]:
    """Names of the live processes in the app's session; exited children awaiting a reaper do not count."""
    if sys.platform == "darwin":
        processes = subprocess.check_output(
            ["ps", "-axo", "pid=,stat=,comm="], text=True
        )
        members = []
        for line in processes.splitlines():
            pid, state, command = line.split(maxsplit=2)
            if not state.startswith("Z"):
                try:
                    if os.getsid(int(pid)) == session_id:
                        members.append(f"{pid}:{command}")
                except ProcessLookupError:
                    continue
        return members
    members = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        state, _, _, session = stat.rsplit(")", 1)[1].split()[:4]
        if int(session) == session_id and state != "Z":
            members.append(f"{entry.name}:{stat.split(')')[0].split('(', 1)[1]}")
    return members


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


def smoke(binary: Path) -> None:
    if sys.platform == "linux":
        check_qt_libraries_resolve(binary.parent)
    with tempfile.TemporaryDirectory(prefix="verstehen-smoke-") as directory:
        env = smoke_env(directory)
        subprocess.run([binary, "--self-check"], env=env, check=True, timeout=120)
        PluginsStore(Path(directory)).set_enabled("marimo-visualizer", True)
        with subprocess.Popen(
            [binary], env=env, start_new_session=True, stdout=subprocess.DEVNULL
        ) as process:
            try:
                port = int(
                    wait_for_log(directory, LISTENING_PORT, "server start").group(1)
                )
                wait_for_log(directory, PAGE_API_CALL, "API call from the window")
                wait_for_log(
                    directory, MARIMO_STATE, "Marimo settings from the desktop plugin"
                )
                check_the_page_is_served(port)
                process.send_signal(signal.SIGTERM)
                assert process.wait(timeout=STOP_TIMEOUT_SECONDS) == 0
                leftover = wait_until_gone(process.pid)
                assert not leftover, f"Processes left after shutdown: {leftover}"
                assert (Path(directory) / "verstehen.db").exists()
                asyncio.run(check_migration(Path(directory) / "verstehen.db"))
                print(
                    "window and Marimo settings API calls with the cookie: 200; / served; health without cookie: 403; "
                    "SIGTERM: exit 0, no process left; migrations: OK"
                )
            except Exception:
                print(read_log(directory), file=sys.stderr)
                raise
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


if __name__ == "__main__":
    smoke(Path(sys.argv[1]).resolve())
