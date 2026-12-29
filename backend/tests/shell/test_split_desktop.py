import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from backend.tests.shell.split_support import (
    REPOSITORY,
    descendants,
    read_proc,
    wait_until_gone,
)

pytestmark = pytest.mark.slow

# The real entry point, kept off the preferred port that parallel tests' windows use.
LAUNCH = (
    "import runpy; from verstehen.desktop import launch; launch.PREFERRED_PORT = 0;"
    "runpy.run_module('verstehen.desktop.split', run_name='__main__')"
)


@pytest.fixture
def environment(tmp_path: Path) -> dict[str, str]:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body>app</body>")
    script = tmp_path / "script.json"
    script.write_text("[]")
    return {
        **os.environ,
        "VERSTEHEN_DATA_DIR": str(tmp_path / "data"),
        "VERSTEHEN_SPA_DIR": str(spa),
        "VERSTEHEN_FAKE_MODEL_SCRIPT": str(script),
        "QT_QPA_PLATFORM": "offscreen",
        "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --no-sandbox",
    }


def probe(scenario: str, environment: dict[str, str]) -> dict:
    done = subprocess.run(
        [sys.executable, "-m", "backend.tests.shell.split_desktop_probe", scenario],
        cwd=REPOSITORY,
        env=environment,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


def test_the_window_outlives_a_killed_backend_and_renderer(
    environment: dict[str, str],
):
    result = probe("recovery", environment)
    assert result.pop("close_seconds") < 10
    assert result == {
        "backend_modules_in_shell": [],
        "picked": {"path": str(REPOSITORY)},
        "cancelled": {"path": None},
        "overlay": [True, "The server stopped."],
        "restarted_by_itself": False,
        "failed_restart_says_why": True,
        "overlay_after_restart": False,
        "new_pid": True,
        "same_port": True,
        "same_url": True,
        "draft_after_restart": "unsent words",
        "health_after_restart": 200,
        "backend_survived_renderer": True,
        "draft_after_renderer": "unsent words",
        "demo_check_running": True,
        "backend_alive": False,
        "checks_left": 0,
    }


def test_a_window_with_a_dead_renderer_still_closes(environment: dict[str, str]):
    result = probe("dead-renderer", environment)
    assert result["backend_alive"] is False


def backend_of(shell: int) -> int | None:
    return next(
        (
            pid
            for pid in descendants(shell)
            if b"verstehen.desktop.split.backend" in read_proc(pid, "cmdline")
        ),
        None,
    )


@pytest.mark.parametrize(
    ("sent", "to_group", "starting"),
    [
        (signal.SIGTERM, False, False),
        (signal.SIGTERM, False, True),
        (signal.SIGTERM, True, False),
        (signal.SIGINT, True, False),
        (signal.SIGKILL, False, False),
        (signal.SIGKILL, False, True),
    ],
)
def test_the_launched_command_leaves_no_process_behind(
    environment: dict[str, str], sent: int, to_group: bool, starting: bool
):
    log = Path(environment["VERSTEHEN_DATA_DIR"]) / "logs" / "verstehen.log"
    shell = subprocess.Popen(
        [sys.executable, "-c", LAUNCH],
        env=environment,
        start_new_session=True,
    )
    pids = [shell.pid]
    try:
        deadline = time.monotonic() + 60
        while not (
            backend_of(shell.pid)
            and (
                starting
                or (log.exists() and "Application startup complete" in log.read_text())
            )
        ):
            assert time.monotonic() < deadline, "the backend did not start"
            time.sleep(0.05)
        if not starting:
            time.sleep(4)
        pids += descendants(shell.pid)
        (os.killpg if to_group else os.kill)(shell.pid, sent)
        shell.wait(20)
        left = wait_until_gone(pids)
        assert [read_proc(pid, "cmdline") for pid in left] == []
        if sent != signal.SIGKILL:
            assert shell.returncode == 0
        if not starting:
            assert "Application shutdown complete" in log.read_text()
    finally:
        for pid in wait_until_gone(pids, timeout=0):
            os.kill(pid, signal.SIGKILL)
