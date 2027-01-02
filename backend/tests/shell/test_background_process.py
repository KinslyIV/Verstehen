"""The real backend process, kept running: its tray, quitting it, and replacing it."""

import asyncio
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from backend.tests.shell.process_support import alive, api, stop_backend
from backend.tests.shell.test_window_channel import Window
from backend.tests.shell.tray_support import (
    TrayHost,
    needs_dbus,
    session_bus,  # noqa: F401
    until,
)
from verstehen.desktop.backend_link import BackendLink
from verstehen.desktop.native_host import NativeHost
from verstehen.local.client import ControlLink
from verstehen.local.endpoint import read_advertisement
from verstehen.local.messages import Hello

pytestmark = [pytest.mark.slow, needs_dbus]

IDLE_SECONDS = 1.5


@pytest.fixture
def data_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    session_bus: str,  # noqa: F811
) -> Iterator[Path]:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body></body>")
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(spa))
    monkeypatch.setenv("VERSTEHEN_IDLE_MINUTES", str(IDLE_SECONDS / 60))
    monkeypatch.setenv("VERSTEHEN_DESKTOP_PORT", "0")
    yield (tmp_path / "data").resolve()
    stop_backend(tmp_path / "data")


def attach() -> tuple[BackendLink, Window]:
    """A window whose close detaches it, as the real one's does."""
    window = Window()
    host = NativeHost(
        window.demo_runner, window.pick_folder, window.pick_files, window, window
    )
    link = BackendLink(host)
    window.on_close = link.close
    link.connect()
    return link, window


def keep_running(link: BackendLink) -> dict:
    with api(link.port, link.token) as http:
        answer = http.put(
            "/api/background",
            json={"keep_running": True},
            headers={"origin": f"http://127.0.0.1:{link.port}"},
        )
    assert answer.status_code == 200, answer.text
    return answer.json()


def verstehen(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "verstehen", *arguments],
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_a_kept_backend_outlives_its_window_until_it_is_quit(
    data_dir: Path,
    session_bus: str,  # noqa: F811
):
    async def scenario() -> None:
        async with TrayHost(session_bus) as bar:
            await bar.watch()
            link, window = await asyncio.to_thread(attach)
            pid = link.pid
            assert pid is not None
            status = await asyncio.to_thread(keep_running, link)
            assert status["available"] and status["tray"] == "shown"
            [item] = await bar.items()

            # The open window is raised by a click, not joined by a second one.
            await bar.activate(item)
            await until(lambda: window.raised == [None])

            await asyncio.to_thread(link.close)
            await asyncio.sleep(IDLE_SECONDS * 3)
            assert alive(pid)

            done = await asyncio.to_thread(verstehen, "quit")
            assert done.returncode == 0, done.stderr
            await until(lambda: not alive(pid), 20)
            assert await bar.items() == []

            # The next window brings the tray back; Quit in the menu closes it too.
            link, window = await asyncio.to_thread(attach)
            second = link.pid
            assert second is not None and second != pid
            await until(lambda: len(bar.watcher.registered) == 2, 20)
            [item] = await bar.items()
            await bar.click(item, "Quit Verstehen")
            await until(lambda: not alive(second), 20)
            assert not link.attached

    asyncio.run(scenario())


def test_turning_the_switch_off_restores_the_idle_stop(
    data_dir: Path,
    session_bus: str,  # noqa: F811
):
    link, _window = attach()
    pid = link.pid
    assert pid is not None
    keep_running(link)
    with api(link.port, link.token) as http:
        answer = http.put(
            "/api/background",
            json={"keep_running": False},
            headers={"origin": f"http://127.0.0.1:{link.port}"},
        )
        assert answer.json()["tray"] == "off"
    link.close()
    closed = time.monotonic()
    while alive(pid):
        assert time.monotonic() - closed < 20, "the idle backend did not stop"
        time.sleep(0.1)


def test_a_newer_build_can_still_replace_a_kept_backend(data_dir: Path):
    link, _window = attach()
    keep_running(link)
    link.close()
    # What a caller from another build does once no window is attached.
    time.sleep(0.5)
    caller = ControlLink(data_dir, Hello(role="client"))
    try:
        assert caller.stop_backend()
    finally:
        caller.close()


def test_quit_does_not_start_a_backend(data_dir: Path):
    done = verstehen("quit")
    assert done.returncode == 0, done.stderr
    assert read_advertisement(data_dir) is None or not os.path.exists(
        read_advertisement(data_dir).socket  # type: ignore[union-attr]
    )
