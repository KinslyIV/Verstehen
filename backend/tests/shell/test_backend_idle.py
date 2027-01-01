import asyncio
import tempfile
from pathlib import Path
from typing import cast

import pytest
from fastapi.testclient import TestClient

from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.local.client import PATH_VARIABLES, backend_environment
from verstehen.local.control import Control
from verstehen.local.endpoint import socket_path
from verstehen.local.lifetime import Activity, wait_until_idle
from verstehen.local.window_link import Windows
from verstehen.terminal.code_agent import CodeAgentLaunch, CodeAgentLauncher
from verstehen.terminal.service import TerminalService

WINDOW_TOKEN = "window-token-" * 6
CLIENT_TOKEN = "client-token-" * 6
TIMEOUT = 0.2


async def never_kept() -> bool:
    return False


def test_the_backend_stays_while_work_runs_or_a_request_is_being_served(
    tmp_path: Path,
):
    control = Control(tmp_path / "control.sock", Windows(), "build")
    activity, work = Activity(), [True]

    async def watch() -> None:
        idle = asyncio.create_task(
            wait_until_idle(control, activity, lambda: work[0], TIMEOUT, never_kept)
        )
        await asyncio.sleep(TIMEOUT * 3)
        assert not idle.done()
        work[0], activity.in_flight = False, 1
        await asyncio.sleep(TIMEOUT * 3)
        assert not idle.done()
        activity.in_flight = 0
        await asyncio.wait_for(idle, 5)
        assert not control.stop_if_no_window()

    asyncio.run(watch())


def test_a_kept_backend_stays_and_then_gets_the_whole_idle_time(tmp_path: Path):
    control = Control(tmp_path / "control.sock", Windows(), "build")
    activity, released = Activity(), asyncio.Event()

    async def wait_while_kept() -> bool:
        if released.is_set():
            return False
        await released.wait()
        return True

    async def watch() -> None:
        idle = asyncio.create_task(
            wait_until_idle(
                control, activity, lambda: False, TIMEOUT, wait_while_kept
            )
        )
        await asyncio.sleep(TIMEOUT * 3)
        assert not idle.done()
        released.set()
        await asyncio.sleep(TIMEOUT / 2)
        assert not idle.done()
        await asyncio.wait_for(idle, 5)

    asyncio.run(watch())


def settings(tmp_path: Path) -> Settings:
    return Settings(
        tmp_path, desktop=True, token=WINDOW_TOKEN, client_token=CLIENT_TOKEN
    )


def test_a_fresh_app_is_idle_and_a_turn_keeps_it_busy(tmp_path: Path):
    app = create_app(settings(tmp_path))
    with TestClient(app):
        assert not app.state.busy()
        run = app.state.runtimes.get("session").claim_turn()
        assert app.state.busy()
        app.state.runtimes.get("session").release_turn(run)
        assert not app.state.busy()


def test_the_client_token_is_good_only_for_external_routes_and_health(
    tmp_path: Path,
):
    bearer = {"authorization": f"Bearer {CLIENT_TOKEN}"}
    with TestClient(create_app(settings(tmp_path))) as http:
        assert http.get("/api/health", headers=bearer).status_code == 200
        for path in ("/api/sessions", "/api/settings", "/api/code/sessions"):
            assert http.get(path, headers=bearer).status_code == 403, path
        external = "/api/code/external/unknown"
        assert http.get(external, headers=bearer).status_code == 404
        assert http.get(external).status_code == 403
        window = {"authorization": f"Bearer {WINDOW_TOKEN}"}
        assert http.get(external, headers=window).status_code == 403
        assert http.get("/api/health").status_code == 403


@pytest.mark.parametrize("planted", ["link", "open-directory"])
def test_a_socket_directory_that_is_not_ours_alone_is_refused_and_left_as_it_was(
    planted: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    # A short root: a long test path would be skipped for its length alone.
    with tempfile.TemporaryDirectory(dir="/tmp") as root:
        directory = Path(root) / "verstehen"
        other = Path(root) / "other" if planted == "link" else directory
        other.mkdir()
        other.chmod(0o755)
        if planted == "link":
            directory.symlink_to(other)
        monkeypatch.setenv("XDG_RUNTIME_DIR", root)
        assert socket_path(tmp_path).parent != directory
        assert other.stat().st_mode & 0o777 == 0o755


def test_ending_the_open_terminals_leaves_ones_opened_meanwhile(tmp_path: Path):
    async def reconnect() -> None:
        service = TerminalService()
        departing = service.open("session", "shell", tmp_path)
        ending = service.close_open()
        arriving = service.open("session", "shell", tmp_path)
        await ending
        assert departing.exited and not arriving.exited
        assert service.get(arriving.id) is arriving
        await service.close_all()

    asyncio.run(reconnect())


def test_relative_paths_reach_the_backend_as_the_caller_meant_them(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.chdir(tmp_path)
    for name in PATH_VARIABLES:
        monkeypatch.setenv(name, f"relative/{name}")
    environment = backend_environment(tmp_path / "data")
    for name in PATH_VARIABLES:
        assert environment[name] == str(tmp_path / "relative" / name)


class SlowAgents:
    """A Code agent launcher whose first launch waits until it is let go."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.asked, self.go = asyncio.Event(), asyncio.Event()
        self.launched: list[Path] = []

    async def forget_other_panes(self, session_id: str, keep: set[str]) -> None:
        pass

    async def prepare(self, *args: object) -> CodeAgentLaunch:
        directory = self.directory / str(len(self.launched))
        directory.mkdir()
        self.launched.append(directory)
        self.asked.set()
        await self.go.wait()
        return CodeAgentLaunch(["/bin/sh"], f"token-{directory.name}", directory)


def test_an_agent_still_launching_when_the_window_closes_is_never_started(
    tmp_path: Path,
):
    async def close_mid_launch() -> None:
        agents = SlowAgents(tmp_path)
        service = TerminalService(
            which=lambda _: "/bin/sh", code_agents=cast(CodeAgentLauncher, agents)
        )
        panes = [("agent", "claude"), ("plain", "shell")]
        departing = asyncio.create_task(service.reconcile("session", tmp_path, panes))
        await agents.asked.wait()
        await service.close_open()
        agents.go.set()
        assert [pane.terminal for pane in await departing] == [None, None]
        assert service.list_session("session") == []
        assert not agents.launched[0].exists()

        arriving = await service.reconcile("session", tmp_path, panes)
        assert all(pane.terminal and not pane.terminal.exited for pane in arriving)
        await service.close_all()

    asyncio.run(close_mid_launch())
