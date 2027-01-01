import asyncio
import json
import socket
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from backend.tests.shell.test_window_channel import Window, connect
from verstehen.local.control import Control
from verstehen.local.window_launcher import WindowLauncher, window_environment
from verstehen.local.window_link import Windows

# Stands in for the window process: it records how it was started, then waits.
PROBE = """
import json, os, sys, time
with open(sys.argv[1], "a") as file:
    file.write(json.dumps(dict(os.environ)) + "\\n")
time.sleep(float(sys.argv[2]))
"""


def starts(record: Path, count: int) -> list[dict[str, str]]:
    deadline = time.monotonic() + 10
    while True:
        lines = record.read_text().splitlines() if record.exists() else []
        if len(lines) >= count:
            return [json.loads(line) for line in lines]
        assert time.monotonic() < deadline, f"{len(lines)} of {count} windows started"
        time.sleep(0.02)


@pytest.fixture
def launcher(
    tmp_path: Path,
) -> Iterator[Callable[[float], tuple[WindowLauncher, Control]]]:
    """A launcher whose window is the probe, waiting the given number of seconds."""
    controls: list[Control] = []

    def make(seconds: float) -> tuple[WindowLauncher, Control]:
        control = Control(tmp_path / "control.sock", Windows(), "build")
        controls.append(control)
        control.window_environment = {"DISPLAY": ":7", "DESKTOP_STARTUP_ID": "stale"}
        command = [sys.executable, "-I", "-c", PROBE, str(tmp_path / "starts")]
        return WindowLauncher(control, tmp_path, [*command, str(seconds)]), control

    yield make
    for control in controls:
        control.stop_listening()


def test_clicks_while_a_window_starts_start_only_one(tmp_path: Path, launcher):
    async def scenario() -> None:
        opener, _ = launcher(1)
        opener.open("token")
        opener.open()
        opener.open()
        [environment] = starts(tmp_path / "starts", 1)
        assert environment["DISPLAY"] == ":7"
        assert environment["XDG_ACTIVATION_TOKEN"] == "token"
        assert environment["VERSTEHEN_DATA_DIR"] == str(tmp_path)
        assert "DESKTOP_STARTUP_ID" not in environment
        await asyncio.sleep(0.3)
        assert len(starts(tmp_path / "starts", 1)) == 1

    asyncio.run(scenario())


def test_a_window_that_died_while_starting_does_not_block_the_next(
    tmp_path: Path, launcher
):
    async def scenario() -> None:
        opener, _ = launcher(0)
        opener.open()
        starts(tmp_path / "starts", 1)
        assert opener._process is not None
        opener._process.wait(10)
        opener.open()
        starts(tmp_path / "starts", 2)

    asyncio.run(scenario())


def test_an_open_window_is_raised_instead(tmp_path: Path, launcher):
    async def scenario() -> None:
        opener, control = launcher(0)
        window = Window()
        connect(window, control.windows)
        opener.open("token")
        async with asyncio.timeout(5):
            while not window.raised:
                await asyncio.sleep(0.01)
        assert window.raised == ["token"]
        assert not (tmp_path / "starts").exists()

    asyncio.run(scenario())


def test_opening_falls_back_to_starting_a_window_if_the_open_one_detaches_during_raise(
    tmp_path: Path, launcher
):
    async def scenario() -> None:
        opener, control = launcher(0)

        class DetachingWindow(Window):
            async def bring_forward(self, activation_token: str | None) -> None:
                channel.close()
                await asyncio.Event().wait()

        channel = connect(DetachingWindow(), control.windows)
        opener.open("raise-token")
        [environment] = await asyncio.to_thread(starts, tmp_path / "starts", 1)
        assert environment["XDG_ACTIVATION_TOKEN"] == "raise-token"

    asyncio.run(scenario())


def test_without_a_display_the_compositors_socket_is_used_or_nothing(
    tmp_path: Path,
):
    runtime = {"XDG_RUNTIME_DIR": str(tmp_path)}
    assert window_environment(runtime, tmp_path, None) is None
    with socket.socket(socket.AF_UNIX) as compositor:
        compositor.bind(str(tmp_path / "wayland-1"))
        (tmp_path / "wayland-1.lock").write_text("")
        environment = window_environment(runtime, tmp_path, None)
    assert environment is not None and environment["WAYLAND_DISPLAY"] == "wayland-1"
