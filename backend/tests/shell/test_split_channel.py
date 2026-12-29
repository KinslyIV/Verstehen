import asyncio
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from verstehen.desktop.split.host import BackendConnection, ShellHost
from verstehen.desktop.split.link import ShellError, ShellLink
from verstehen.jobs.workers.headless import DemoRunResult

TOKEN = "secret-token-" * 6


class Shell:
    """Scripted dialogs and demo checks; `wait` keeps a request open until cancelled."""

    def __init__(self) -> None:
        self.folder: str | None = "/chosen"
        self.files = ["/a.pdf", "/b.md"]
        self.shown: list[str] = []
        self.started = asyncio.Event()
        self.cancelled = False

    async def demo_runner(self, html: str, probe: str | None = None) -> DemoRunResult:
        if html == "wait":
            await self.wait()
        if html == "fail":
            raise ValueError("no renderer")
        return DemoRunResult(probed=bool(probe), probe_result={"html": html})

    async def wait(self) -> None:
        self.started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise

    async def pick_folder(self) -> str | None:
        return self.folder

    async def pick_files(self) -> list[str]:
        return self.files

    async def open(self) -> str | None:
        return "/note.md"

    async def create(self) -> str | None:
        return None

    async def show_folder(self, path: str) -> None:
        self.shown.append(path)


def connect(shell: Shell) -> tuple[ShellHost, ShellLink, BackendConnection]:
    host = ShellHost(shell.demo_runner, shell.pick_folder, shell.pick_files, shell)
    ours, theirs = socket.socketpair()
    connection = host.connect(ours)
    return host, ShellLink(theirs), connection


def on_host(host: ShellHost, awaitable):
    """Await something that belongs to the shell's loop from the backend's."""
    return asyncio.wrap_future(asyncio.run_coroutine_threadsafe(awaitable, host.loop))


async def until(condition) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


def test_each_request_returns_what_the_shell_answered():
    shell = Shell()
    _host, link, connection = connect(shell)

    async def ask() -> None:
        result = await link.demo_runner("<p>é\n</p>", "1")
        assert result == DemoRunResult(probed=True, probe_result={"html": "<p>é\n</p>"})
        assert await link.folder_picker() == "/chosen"
        assert await link.file_picker() == ["/a.pdf", "/b.md"]
        assert await link.note_picker.open() == "/note.md"
        assert await link.note_picker.create() is None
        await link.note_picker.show_folder("/notes")
        assert shell.shown == ["/notes"]
        shell.folder, shell.files = None, []
        assert await link.folder_picker() is None
        assert await link.file_picker() == []

    asyncio.run(ask())
    connection.close()


def test_a_shell_failure_reaches_the_caller_with_its_reason():
    _host, link, connection = connect(Shell())

    async def ask() -> None:
        with pytest.raises(ShellError, match="no renderer"):
            await link.demo_runner("fail")

    asyncio.run(ask())
    connection.close()


def test_cancelling_in_the_backend_cancels_the_work_in_the_shell():
    shell = Shell()
    _host, link, connection = connect(shell)

    async def ask() -> None:
        task = asyncio.create_task(link.demo_runner("wait"))
        await until(shell.started.is_set)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await until(lambda: shell.cancelled)

    asyncio.run(ask())
    connection.close()


def test_a_request_that_takes_too_long_is_cancelled_in_the_shell(monkeypatch):
    from verstehen.desktop.split import link as link_module

    monkeypatch.setattr(link_module, "DEMO_TIMEOUT_SECONDS", 0.2)
    shell = Shell()
    _host, link, connection = connect(shell)

    async def ask() -> None:
        with pytest.raises(TimeoutError):
            await link.demo_runner("wait")
        await until(lambda: shell.cancelled)

    asyncio.run(ask())
    connection.close()


def test_a_closing_shell_cancels_new_requests():
    host, link, connection = connect(Shell())
    host.stop_serving()

    async def ask() -> None:
        with pytest.raises(asyncio.CancelledError):
            await link.folder_picker()

    asyncio.run(ask())
    connection.close()


def test_a_vanished_shell_cancels_waiting_and_later_requests_and_asks_to_stop():
    shell = Shell()
    _host, link, connection = connect(shell)
    stopped: list[bool] = []

    async def ask() -> None:
        link.attach(lambda: stopped.append(True))
        task = asyncio.create_task(link.demo_runner("wait"))
        await until(shell.started.is_set)
        connection.close()
        with pytest.raises(asyncio.CancelledError):
            await task
        with pytest.raises(asyncio.CancelledError):
            await link.folder_picker()
        await until(lambda: stopped)
        await until(lambda: shell.cancelled)

    asyncio.run(ask())


def test_a_shell_that_is_already_gone_still_asks_the_backend_to_stop():
    for _ in range(50):
        ours, theirs = socket.socketpair()
        ours.close()
        link = ShellLink(theirs)
        assert link.stop_requested.wait(5)
        assert link.wait_for_token(5) is None


def test_the_token_arrives_and_a_shutdown_before_serving_is_not_lost():
    _host, link, connection = connect(Shell())
    connection.start(TOKEN)
    connection.shut_down()
    assert link.wait_for_token(5) == TOKEN
    assert link.stop_requested.wait(5)
    stopped: list[bool] = []

    async def serve() -> None:
        link.attach(lambda: stopped.append(True))

    asyncio.run(serve())
    assert stopped == [True]
    connection.close()


def test_a_stop_before_serving_is_reported_at_once_but_hanging_up_is_not():
    early: list[bool] = []
    ours, theirs = socket.socketpair()
    host = ShellHost(Shell().demo_runner, None, None, None)  # type: ignore[arg-type]
    connection = host.connect(ours)
    link = ShellLink(theirs, on_stop_before_serving=lambda: early.append(True))
    connection.shut_down()
    assert link.stop_requested.wait(5)
    assert early == [True]
    link.close()
    assert early == [True]
    connection.close()


def test_an_invalid_message_closes_the_channel_without_logging_it(caplog):
    ours, theirs = socket.socketpair()
    link = ShellLink(theirs)
    ours.sendall(json.dumps({"type": "start", "tokens": TOKEN}).encode() + b"\n")
    assert link.wait_for_token(5) is None
    assert link.stop_requested.wait(5)
    assert "invalid message" in caplog.text
    assert TOKEN not in caplog.text
    ours.close()


def imported_by(modules: str, tmp_path: Path) -> set[str]:
    done = subprocess.run(
        [sys.executable, "-c", f"import sys, {modules}; print(*sys.modules)"],
        env={**os.environ, "VERSTEHEN_DATA_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    return set(done.stdout.split())


def test_the_channel_code_needs_no_qt(tmp_path: Path):
    loaded = imported_by(
        ", ".join(
            f"verstehen.desktop.split.{name}"
            for name in ("channel", "host", "link", "messages", "process")
        ),
        tmp_path,
    )
    assert not {name for name in loaded if name.startswith(("PySide6", "shiboken"))}


def test_the_shell_process_does_not_import_the_backend(tmp_path: Path):
    loaded = imported_by("verstehen.desktop.split.shell", tmp_path)
    backend = (
        "fastapi",
        "uvicorn",
        "pydantic_ai",
        "pymupdf",
        "aiosqlite",
        "verstehen.app",
        "verstehen.cli",
        "verstehen.store",
        "verstehen.terminal",
        "verstehen.desktop.server",
    )
    assert not loaded & set(backend)
