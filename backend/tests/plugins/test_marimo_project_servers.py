"""Project notebook servers, with a fake uv and a fake server so nothing real is started."""

import asyncio
import importlib
import importlib.util
import json
import os
import re
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

BACKEND = (
    Path(__file__).parents[2]
    / "src/verstehen/core_plugins/marimo-visualizer/dist/backend"
)
PACKAGE = "marimo_project_servers_under_test"
spec = importlib.util.spec_from_file_location(
    PACKAGE, BACKEND / "__init__.py", submodule_search_locations=[str(BACKEND)]
)
assert spec is not None and spec.loader is not None
plugin = importlib.util.module_from_spec(spec)
sys.modules[PACKAGE] = plugin
spec.loader.exec_module(plugin)
servers_module = importlib.import_module(f"{PACKAGE}.project_servers")

# Stands in for uv: records its command line, then runs what follows `--` with this Python.
FAKE_UV = r"""
import os, sys
from pathlib import Path

control = Path({control!r})
with (control / "uv.log").open("a") as file:
    file.write(" ".join(sys.argv[1:]) + "\n")
rest = sys.argv[sys.argv.index("--") + 2:]
os.execv(sys.executable, [sys.executable, *rest])
"""

# Stands in for the project server: the same private routes, steered by files in `control`.
FAKE_SERVER = r"""
import hashlib, json, os, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

control = Path({control!r})
args = sys.argv[1:]
assert args[0] == "project", args
port = int(args[1])
secret, capability = os.environ["LH_MARIMO_SECRET"], os.environ["LH_MARIMO_CAPABILITY"]
if (control / "broken").exists():
    sys.exit(f"cannot start: /r/{{capability}}/lh-api with {{secret}} at /n/{{'ab' * 32}}/")
if (control / "child").exists():
    child = subprocess.Popen(["sleep", "60"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    (control / "child.pid").write_text(str(child.pid))


def start_validator():
    # A validator has a group of its own, listed where the plugin looks after a forced stop.
    validator = subprocess.Popen(
        ["sleep", "60"], start_new_session=True,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    listing = Path(args[6]) / "validator-groups"
    listing.mkdir(parents=True, exist_ok=True)
    (listing / str(validator.pid)).touch()
    (control / "validator.pid").write_text(str(validator.pid))


if (control / "validator").exists():
    start_validator()
with (control / "launches.jsonl").open("a") as file:
    lock = os.readlink("/proc/self/fd/" + os.environ["LH_MARIMO_LOCK_FD"])
    launch = dict(argv=args, env=dict(os.environ), cwd=os.getcwd(), lock=lock, pid=os.getpid())
    file.write(json.dumps(launch) + "\n")


def record(name, value):
    with (control / name).open("a") as file:
        file.write(json.dumps(value) + "\n")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("X-LH-Instance", hashlib.sha256(secret.encode()).hexdigest())
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def known(self):
        return self.path.startswith(f"/r/{{capability}}/lh-api/")

    def answer(self, route, body):
        if self.known() and route == "health":
            return self.reply(200, dict(ok=True))
        if not self.known() or self.headers.get("X-LH-Secret") != secret:
            return self.reply(403, dict(error="denied"))
        if route == "status":
            file = control / "status.json"
            return self.reply(200, json.loads(file.read_text()) if file.exists() else dict(open=0, idleSeconds=0))
        if route == "validate":
            record("validated.jsonl", body)
            if (control / "hang-check").exists():
                start_validator()
                threading.Event().wait()
            file = control / "validate.json"
            return self.reply(200, json.loads(file.read_text()) if file.exists() else dict(ok=True, warnings=[]))
        record(route + ".jsonl", body)
        self.reply(200, dict(ok=True))

    def do_GET(self):
        self.answer(self.path.rsplit("/", 1)[1], None)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.answer(self.path.rsplit("/", 1)[1], body)


server = ThreadingHTTPServer(("127.0.0.2", port), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
command = sys.stdin.buffer.read(1)
if (control / "ignore-q").exists():
    threading.Event().wait()
if (control / "child").exists() and not (control / "leave-child").exists():
    child.kill()
    child.wait()
os._exit(73 if command == b"Q" else 1)
"""


class FakeRuntime:
    """What the project servers use of the plugin's runtime."""

    def __init__(self, own_python: Path) -> None:
        self.lock_descriptor = os.open(os.devnull, os.O_RDONLY)
        self.uncertain = False
        self.environments = 0
        self.own_python = own_python
        self.before_environment_removed: Callable[[], Awaitable[None]] | None = None

    def note_uncertain_descendants(self) -> None:
        self.uncertain = True

    async def ensure_environment(self, settings: dict[str, Any]) -> Path:
        self.environments += 1
        return self.own_python


@dataclass
class Harness:
    root: Path
    control: Path
    runtime: FakeRuntime
    kept_alive: list[int]
    notified: list[int]
    servers: Any

    def project(self, name: str = "project", *, venv: bool = True) -> Path:
        folder = self.root / name
        folder.mkdir(exist_ok=True)
        if venv:
            python = folder / ".venv" / "bin" / "python"
            python.parent.mkdir(parents=True, exist_ok=True)
            python.write_text("")
            (folder / ".venv" / "pyvenv.cfg").write_text("home = /usr\n")
        return folder

    def launches(self) -> list[dict[str, Any]]:
        file = self.control / "launches.jsonl"
        lines = file.read_text().splitlines() if file.exists() else []
        return [json.loads(line) for line in lines]

    def uv_commands(self) -> list[str]:
        file = self.control / "uv.log"
        return file.read_text().splitlines() if file.exists() else []

    def recorded(self, name: str) -> list[Any]:
        file = self.control / name
        return [json.loads(line) for line in file.read_text().splitlines()]

    def set_status(self, **status: Any) -> None:
        (self.control / "status.json").write_text(json.dumps(status))


def alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except FileNotFoundError, ProcessLookupError:
        return False
    return state != "Z"


async def until(condition: Callable[[], bool], seconds: float = 10) -> None:
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.02)


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Harness:
    control, root = tmp_path / "control", tmp_path / "work"
    control.mkdir()
    root.mkdir()
    server = tmp_path / "server.py"
    server.write_text(FAKE_SERVER.format(control=str(control)))
    uv = control / "uv"
    uv.write_text(f"#!{sys.executable}\n{FAKE_UV.format(control=str(control))}")
    uv.chmod(0o755)
    monkeypatch.setattr(servers_module, "SERVER_SCRIPT", server)
    monkeypatch.setattr(servers_module, "find_uv", lambda: str(uv))
    monkeypatch.setattr(servers_module, "free_port", lambda preferred=None: _port())
    runtime = FakeRuntime(Path(sys.executable))
    kept_alive: list[int] = []
    notified: list[int] = []
    (tmp_path / "data").mkdir()
    servers = servers_module.ProjectServers(
        tmp_path / "data",
        runtime,
        lambda: {"includeCode": True, "sessionTtlSeconds": 300},
        lambda: kept_alive.append(1),
        lambda: notified.append(1),
        poll_seconds=0.05,
        idle_seconds=0.5,
        start_seconds=10,
    )
    return Harness(root, control, runtime, kept_alive, notified, servers)


def _port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.2", 0))
        return probe.getsockname()[1]


def run(harness: Harness, scenario: Callable[[], Any]) -> None:
    async def main() -> None:
        try:
            await scenario()
        finally:
            await harness.servers.close()

    asyncio.run(main())


def test_a_project_with_a_venv_gets_marimo_layered_on_top_without_syncing(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("OPENAI_API_KEY", "private")
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", "/private")

    async def scenario():
        folder = harness.project()
        server = await harness.servers.ensure(folder)
        assert server.launch.environment == "project"
        [command] = harness.uv_commands()
        words = command.split()
        assert words[:4] == [
            "run",
            "--no-project",
            "--python",
            str(folder / ".venv/bin/python"),
        ]
        assert "--with marimo==0.25.2" in command
        assert not {"sync", "lock", "venv", "pip", "--project", "--active"} & set(words)
        [launch] = harness.launches()
        assert launch["cwd"] == str(folder)
        assert launch["argv"][5:7] == [str(folder), str(server.scratch)]
        project_directory = harness.servers.directory / servers_module.key_for(folder)
        assert server.scratch.parent == project_directory
        assert launch["argv"][7] == str(harness.servers.copies)
        assert launch["lock"] == os.devnull
        env = launch["env"]
        assert "OPENAI_API_KEY" not in env
        assert not [name for name in env if name.startswith("VERSTEHEN_")]
        assert env["PYTHONDONTWRITEBYTECODE"] == "1"
        assert server.capability not in " ".join(launch["argv"])
        assert server.secret not in " ".join(launch["argv"])

    run(harness, scenario)


@pytest.mark.parametrize("reason", ["no venv", "no uv"])
def test_without_a_venv_or_uv_the_plugins_own_environment_runs_and_says_so(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, reason: str
):
    if reason == "no uv":
        monkeypatch.setattr(servers_module, "find_uv", lambda: None)

    async def scenario():
        folder = harness.project(venv=reason == "no uv")
        server = await harness.servers.ensure(folder)
        assert server.launch.environment == "plugin"
        assert "own environment" in server.launch.note
        assert "approved" in server.launch.note
        assert harness.runtime.environments == 1
        assert harness.uv_commands() == []
        assert len(harness.launches()) == 1

    run(harness, scenario)


def test_a_broken_venv_counts_as_no_venv(harness: Harness):
    async def scenario():
        folder = harness.project()
        (folder / ".venv" / "bin" / "python").unlink()
        server = await harness.servers.ensure(folder)
        assert server.launch.environment == "plugin"

    run(harness, scenario)


def test_a_project_has_one_server_however_many_ask(harness: Harness):
    async def scenario():
        folder, other = harness.project(), harness.project("other")
        first, second = await asyncio.gather(
            harness.servers.ensure(folder), harness.servers.ensure(folder)
        )
        assert first is second
        assert len(harness.launches()) == 1
        third = await harness.servers.ensure(other)
        assert third is not first
        assert len(harness.launches()) == 2

    run(harness, scenario)


def test_each_notebook_gets_its_own_long_random_link_that_stays_the_same_on_update(
    harness: Harness,
):
    async def scenario():
        server = await harness.servers.ensure(harness.project())
        copy = harness.servers.copies / "a-v1.py"
        first = await server.publish("a", copy)
        again = await server.publish("a", copy)
        other = await server.publish("b", copy)
        assert first == again and first != other
        assert first.startswith(f"http://127.0.0.2:{server.port}/n/")
        token = first.rstrip("/").rsplit("/", 1)[1]
        assert len(token) == 64 and int(token, 16) >= 0
        assert server.capability not in first and server.secret not in first
        assert [item["token"] for item in harness.recorded("publish.jsonl")][:2] == [
            token,
            token,
        ]
        await server.unpublish("a")
        assert harness.recorded("unpublish.jsonl") == [{"token": token}]
        assert server.url("a") is None

    run(harness, scenario)


def test_a_start_failure_names_the_problem_and_hides_every_secret(harness: Harness):
    async def scenario():
        (harness.control / "broken").touch()
        with pytest.raises(RuntimeError, match="failed to start") as failure:
            await harness.servers.ensure(harness.project())
        text = str(failure.value)
        assert "cannot start" in text
        assert "<redacted>" in text and "/<hidden>/" in text
        assert "ab" * 32 not in text
        assert harness.servers.running(harness.project()) is None

    run(harness, scenario)


def test_withdrawing_trust_stops_every_server_and_its_children(harness: Harness):
    async def scenario():
        (harness.control / "child").touch()
        first = await harness.servers.ensure(harness.project())
        child = int((harness.control / "child.pid").read_text())
        await harness.servers.ensure(harness.project("other"))
        assert alive(child)
        await harness.servers.stop_all()
        assert harness.servers.running(harness.project()) is None
        assert first.process.returncode == 73
        assert not alive(child)
        assert not harness.runtime.uncertain

    run(harness, scenario)


def test_a_start_in_flight_when_trust_is_withdrawn_is_stopped_too(harness: Harness):
    async def scenario():
        starting = asyncio.create_task(harness.servers.ensure(harness.project()))
        await until(lambda: bool(harness.servers.starting) or starting.done())
        await harness.servers.stop_all()
        with pytest.raises((RuntimeError, asyncio.CancelledError)):
            await starting
        assert harness.servers.running(harness.project()) is None
        assert not harness.servers.servers

    run(harness, scenario)


def test_a_server_that_ignores_the_stop_request_is_killed_and_the_data_stays_locked(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(servers_module, "STOP_SECONDS", 0.3)

    async def scenario():
        (harness.control / "ignore-q").touch()
        (harness.control / "child").touch()
        await harness.servers.ensure(harness.project())
        child = int((harness.control / "child.pid").read_text())
        await harness.servers.stop_all()
        assert harness.runtime.uncertain
        await until(lambda: not alive(child))
        with pytest.raises(RuntimeError, match="could not be verified"):
            await harness.servers.close()

    asyncio.run(scenario())


def test_an_open_notebook_keeps_the_server_and_the_backend_alive_past_the_idle_limit(
    harness: Harness,
):
    async def scenario():
        harness.set_status(open=1, idleSeconds=0)
        server = await harness.servers.ensure(harness.project())
        await asyncio.sleep(1.2)
        assert server.alive
        assert len(harness.kept_alive) >= 5

    run(harness, scenario)


def test_the_server_stops_once_the_last_notebook_has_been_closed_long_enough(
    harness: Harness,
):
    async def scenario():
        harness.set_status(open=1, idleSeconds=0)
        server = await harness.servers.ensure(harness.project())
        await until(lambda: len(harness.kept_alive) >= 2)
        harness.set_status(open=0, idleSeconds=1000)
        await until(lambda: not server.alive)
        stopped_after = len(harness.kept_alive)
        await asyncio.sleep(0.3)
        assert len(harness.kept_alive) == stopped_after
        assert harness.servers.running(harness.project()) is None

    run(harness, scenario)


def test_a_server_with_no_notebook_open_does_not_keep_the_backend_alive(
    harness: Harness,
):
    async def scenario():
        harness.set_status(open=0, idleSeconds=0)
        server = await harness.servers.ensure(harness.project())
        await asyncio.sleep(0.6)
        assert server.alive
        assert harness.kept_alive == []

    run(harness, scenario)


def test_the_idle_limit_is_fifteen_minutes():
    assert servers_module.IDLE_STOP_SECONDS == 15 * 60


def test_a_server_that_died_is_forgotten_and_the_next_call_starts_another(
    harness: Harness,
):
    async def scenario():
        folder = harness.project()
        server = await harness.servers.ensure(folder)
        os.kill(server.process.pid, 9)
        await until(lambda: harness.servers.running(folder) is None)
        again = await harness.servers.ensure(folder)
        assert again is not server and again.alive
        assert harness.runtime.uncertain

    run(harness, scenario)


def test_the_check_and_the_status_carry_the_private_secret(harness: Harness):
    async def scenario():
        server = await harness.servers.ensure(harness.project())
        result = await server.validate("x = 1", "nb.py")
        assert result["ok"]
        assert harness.recorded("validated.jsonl") == [
            {"code": "x = 1", "filename": "nb.py"}
        ]
        server.secret = "0" * 64
        failed = await server.validate("x = 1", "nb.py")
        assert (failed["ok"], failed["stage"]) == (False, "server")

    run(harness, scenario)


def test_a_clean_stop_still_ends_what_the_server_left_in_its_group(harness: Harness):
    async def scenario():
        for name in ("child", "leave-child"):
            (harness.control / name).touch()
        server = await harness.servers.ensure(harness.project())
        child = int((harness.control / "child.pid").read_text())
        await harness.servers.stop_all()
        assert server.process.returncode == 73
        await until(lambda: not alive(child))
        assert not harness.runtime.uncertain

    run(harness, scenario)


def test_a_forced_stop_also_ends_a_validator_that_has_a_group_of_its_own(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(servers_module, "STOP_SECONDS", 0.3)

    async def scenario():
        for name in ("ignore-q", "validator"):
            (harness.control / name).touch()
        server = await harness.servers.ensure(harness.project())
        validator = int((harness.control / "validator.pid").read_text())
        assert alive(validator)
        await harness.servers.stop_all()
        await until(lambda: not alive(validator))
        assert not server.scratch.exists()

    asyncio.run(scenario())


def test_a_server_that_dies_by_itself_leaves_neither_children_nor_validators(
    harness: Harness,
):
    async def scenario():
        for name in ("child", "leave-child", "validator"):
            (harness.control / name).touch()
        folder = harness.project()
        server = await harness.servers.ensure(folder)
        child = int((harness.control / "child.pid").read_text())
        validator = int((harness.control / "validator.pid").read_text())
        os.kill(server.process.pid, 9)
        await until(lambda: harness.servers.running(folder) is None)
        await until(lambda: not alive(child) and not alive(validator))

    run(harness, scenario)


def test_a_server_still_stopping_leaves_its_successors_validators_alone(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(servers_module, "STOP_SECONDS", 1.0)

    async def scenario():
        folder = harness.project()
        for name in ("ignore-q", "validator"):
            (harness.control / name).touch()
        first = await harness.servers.ensure(folder)
        old = int((harness.control / "validator.pid").read_text())
        stopping = asyncio.create_task(harness.servers.stop(first))
        await until(lambda: first.stopping)
        (harness.control / "ignore-q").unlink()
        second = await harness.servers.ensure(folder)
        new = int((harness.control / "validator.pid").read_text())
        assert second is not first and new != old
        await stopping
        await until(lambda: not alive(old))
        assert alive(new) and second.alive
        await harness.servers.stop_all()
        await until(lambda: not alive(new))

    asyncio.run(scenario())


def test_a_stop_during_a_check_ends_the_validator_the_check_started(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(servers_module, "STOP_SECONDS", 0.3)

    async def scenario():
        for name in ("hang-check", "ignore-q"):
            (harness.control / name).touch()
        server = await harness.servers.ensure(harness.project())
        checking = asyncio.create_task(server.validate("x = 1", "nb.py"))
        await until(lambda: (harness.control / "validator.pid").exists())
        validator = int((harness.control / "validator.pid").read_text())
        await harness.servers.stop_all()
        await until(lambda: not alive(validator))
        assert (await checking)["ok"] is False

    asyncio.run(scenario())


def test_a_check_or_an_open_in_flight_keeps_an_idle_server_running(harness: Harness):
    async def scenario():
        harness.set_status(open=0, idleSeconds=1000)
        folder = harness.project()
        async with harness.servers.use(folder) as server:
            await asyncio.sleep(0.6)
            assert server.alive
        await until(lambda: not server.alive)

    run(harness, scenario)


def test_the_servers_in_the_plugins_own_environment_stop_before_it_is_replaced(
    harness: Harness,
):
    async def scenario():
        fallback = await harness.servers.ensure(harness.project("plain", venv=False))
        project = await harness.servers.ensure(harness.project("venv"))
        assert fallback.launch.environment == "plugin"
        assert harness.runtime.before_environment_removed is not None
        await harness.runtime.before_environment_removed()
        assert not fallback.alive
        assert project.alive

    run(harness, scenario)


def test_the_plugins_requests_to_its_own_servers_leave_no_private_route_in_the_log(
    harness: Harness, caplog: pytest.LogCaptureFixture
):
    caplog.set_level("INFO")

    async def scenario():
        server = await harness.servers.ensure(harness.project())
        await server.call("status")
        await server.validate("x = 1", "nb.py")
        health = servers_module.local_client()
        async with health:
            await health.get(f"{server.origin}/n/{'ab' * 32}/")

    run(harness, scenario)

    text = caplog.text
    assert "HTTP Request" in text
    assert "/lh-api/" in text
    for private in (harness.servers.directory.name, "ab" * 32):
        assert private not in text
    assert not re.search(r"/(r|n)/[0-9a-f]{16,}", text)
