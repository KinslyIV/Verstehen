import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from backend.tests.shell.process_support import (
    descendants,
    read_proc,
    wait_until_gone,
)

pytestmark = pytest.mark.slow


@pytest.fixture
def environment(tmp_path: Path) -> dict[str, str]:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body>app</body>")
    return {
        **os.environ,
        "VERSTEHEN_DATA_DIR": str(tmp_path / "data"),
        "VERSTEHEN_SPA_DIR": str(spa),
        "VERSTEHEN_DESKTOP_PORT": "0",
        "VERSTEHEN_IDLE_MINUTES": "0.05",
        "QT_QPA_PLATFORM": "offscreen",
        "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --no-sandbox",
    }


def backend_of(window: int) -> int | None:
    return next(
        (
            pid
            for pid in descendants(window)
            if b"verstehen.local.server" in read_proc(pid, "cmdline")
        ),
        None,
    )


@pytest.mark.parametrize(
    ("sent", "to_group", "starting"),
    [
        (signal.SIGTERM, False, False),
        (signal.SIGTERM, False, True),
        (signal.SIGINT, True, False),
        (signal.SIGKILL, False, False),
    ],
)
def test_the_desktop_command_leaves_no_process_behind_once_the_backend_is_idle(
    environment: dict[str, str], sent: int, to_group: bool, starting: bool
):
    logs = Path(environment["VERSTEHEN_DATA_DIR"]) / "logs"
    server_log = logs / "verstehen.log"
    window = subprocess.Popen(
        [sys.executable, "-m", "verstehen.desktop"],
        env=environment,
        start_new_session=True,
    )
    pids = [window.pid]
    try:
        deadline = time.monotonic() + 60
        while not (
            backend_of(window.pid)
            and (
                starting
                or (
                    server_log.exists()
                    and '"GET / HTTP/1.1" 200' in server_log.read_text()
                )
            )
        ):
            assert time.monotonic() < deadline, "the server did not start"
            time.sleep(0.05)
        if not starting:
            time.sleep(2)
        pids += descendants(window.pid)
        (os.killpg if to_group else os.kill)(window.pid, sent)
        window.wait(20)
        left = wait_until_gone(pids)
        assert [read_proc(pid, "cmdline") for pid in left] == []
        if sent != signal.SIGKILL:
            assert window.returncode == 0
        if not starting:
            assert "Application shutdown complete" in server_log.read_text()
            assert "Started the backend" in (logs / "desktop.log").read_text()
            assert "Started the backend" not in server_log.read_text()
    finally:
        for pid in wait_until_gone(pids, timeout=0):
            os.kill(pid, signal.SIGKILL)
