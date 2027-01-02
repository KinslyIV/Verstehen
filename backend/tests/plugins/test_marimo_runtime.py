import asyncio
import fcntl
import importlib
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

BACKEND = (
    Path(__file__).parents[2]
    / "src/verstehen/core_plugins/marimo-visualizer/dist/backend"
)
PACKAGE = "marimo_runtime_under_test"
spec = importlib.util.spec_from_file_location(
    PACKAGE, BACKEND / "__init__.py", submodule_search_locations=[str(BACKEND)]
)
assert spec is not None and spec.loader is not None
plugin = importlib.util.module_from_spec(spec)
sys.modules[PACKAGE] = plugin
spec.loader.exec_module(plugin)
runtime = importlib.import_module(f"{PACKAGE}.runtime")
environment = importlib.import_module(f"{PACKAGE}.environment")

SETTINGS = {
    "includeCode": True,
    "sessionTtlSeconds": 300,
    "allowedExtraPackages": ["sympy"],
}

# Stands in for uv, the base Python and every venv Python, depending on its file name.
FAKE_TOOL = r"""
import json, os, subprocess, sys, time
from pathlib import Path

args = sys.argv[1:]
me = Path(__file__)
control = Path({control!r})

def log(line):
    with (control / "commands.log").open("a") as file:
        file.write(line + "\n")

def make_venv(target):
    python = Path(target) / "bin" / "python"
    python.parent.mkdir(parents=True, exist_ok=True)
    python.write_text(me.read_text())
    python.chmod(0o755)

def install(venv, names):
    names = [name.split("==")[0] for name in names]
    (venv / "packages.json").write_text(json.dumps(names))

def step():
    if (control / "fail").exists():
        print("error: no matching distribution")
        sys.exit(2)
    if (control / "hang").exists():
        child = subprocess.Popen(["sleep", "60"], close_fds=False)
        (control / "child.pid").write_text(str(child.pid))
        print("Resolving", flush=True)
        time.sleep(60)

log(me.name + " " + " ".join(args))
if me.name == "uv":
    if args[0] == "venv":
        make_venv(args[-1])
    elif args[:2] == ["pip", "install"]:
        step()
        venv = Path(args[3]).parents[1]
        base = [] if "-r" not in args else json.loads((venv.parent / ".venv/packages.json").read_text())
        skip = args.index("-r") + 2 if "-r" in args else 4
        install(venv, base + args[skip:])
    sys.exit(0)
venv = me.parents[1]
if "-c" in args:
    sys.exit(0)
if "-m" in args:
    module, rest = args[args.index("-m") + 1], args[args.index("-m") + 2:]
    if module == "venv":
        make_venv(rest[-1])
    elif module == "ensurepip":
        (venv / "has-pip").touch()
    elif rest[0] == "--version":
        sys.exit(0 if (venv / "has-pip").exists() else 1)
    elif rest[0] == "install":
        install(venv, [name for name in rest[1:] if not name.startswith("-")])
    sys.exit(0)
os.execve(sys.executable, [sys.executable, *args], os.environ | {{"LH_FAKE_VENV": str(venv)}})
"""

FAKE_SERVER = r"""
import hashlib, json, os, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

venv = Path(os.environ["LH_FAKE_VENV"])
secret, capability = os.environ["LH_MARIMO_SECRET"], os.environ["LH_MARIMO_CAPABILITY"]
if (venv / "broken").exists():
    sys.exit(f"cannot serve /r/{capability} with {secret}")
with Path("launches.jsonl").open("a") as file:
    lock = os.readlink("/proc/self/fd/" + os.environ["LH_MARIMO_LOCK_FD"])
    launch = dict(argv=sys.argv[1:], env=dict(os.environ), venv=venv.name, lock=lock)
    file.write(json.dumps(launch) + "\n")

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

    def do_GET(self):
        if (venv / "busy").exists():
            time.sleep(6)
        packages = json.loads((venv / "packages.json").read_text())
        self.reply(200, dict(ok=True, marimoVersion="0.25.2", packages=packages, pid=os.getpid()))

    def do_POST(self):
        if self.path.startswith(f"/r/{capability}/lh-api/end-session/"):
            if self.headers["X-LH-Secret"] != secret:
                return self.reply(403, dict(error="denied"))
            with (venv / "ended.log").open("a") as ended:
                ended.write(self.path.rsplit("/", 1)[1] + "\n")
            return self.reply(200, dict(closed=True))
        code = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["code"]
        if self.headers["X-LH-Secret"] != secret or not self.path.startswith(f"/r/{capability}/"):
            return self.reply(403, dict(error="denied"))
        if code == "crash":
            sys.stderr.write(f"boom at /r/{capability}/nb with {secret}\n")
            sys.stderr.flush()
            os._exit(1)
        if self.path.endswith("/normalize"):
            return self.reply(200, dict(code=code.upper(), normalized=[]))
        if code == "busy":
            return self.reply(429, dict(error="Validation busy"))
        self.reply(200, dict(ok=True, warnings=[], durationMs=1))

server = ThreadingHTTPServer(("127.0.0.2", int(sys.argv[1])), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
command = sys.stdin.buffer.read(1)
os._exit(73 if command == b"Q" else 1)
"""


@dataclass
class Harness:
    data: Path
    control: Path
    statuses: list[dict[str, Any]]

    def create(self) -> Any:
        return runtime.Runtime(self.data, self.statuses.append)

    def launches(self) -> list[dict[str, Any]]:
        lines = (self.data / "launches.jsonl").read_text().splitlines()
        return [json.loads(line) for line in lines]

    def pointer(self) -> Any:
        return environment.read_env_pointer(self.data)

    def commands(self) -> str:
        return (self.control / "commands.log").read_text()

    @asynccontextmanager
    async def running(self, *, unverified: bool = False) -> AsyncIterator[Any]:
        """`unverified`: the scenario loses track of a child, so closing keeps ownership."""
        instance = self.create()
        try:
            yield instance
        finally:
            if unverified:
                with pytest.raises(RuntimeError, match="could not verify"):
                    await instance.close()
                with pytest.raises(RuntimeError, match="Another Verstehen instance"):
                    self.create()
            else:
                await instance.close()


def _script(path: Path, source: str) -> Path:
    path.write_text(f"#!{sys.executable}\n{source}")
    path.chmod(0o755)
    return path


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Harness:
    control, data = tmp_path / "control", tmp_path / "data"
    control.mkdir()
    server = tmp_path / "server.py"
    server.write_text(FAKE_SERVER)
    uv = _script(control / "uv", FAKE_TOOL.format(control=str(control)))
    monkeypatch.setattr(runtime, "SERVER_SCRIPT", server)
    monkeypatch.setattr(runtime, "PREFERRED_PORT", 0)
    monkeypatch.setattr(
        runtime,
        "resolve_python_installer",
        AsyncMock(return_value=runtime.Installer("uv", (str(uv),))),
    )
    return Harness(data, control, [])


async def _until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.02)


def _alive(pid: int) -> bool:
    try:
        state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
    except FileNotFoundError, ProcessLookupError:
        return False
    return state != "Z"


def test_first_use_installs_and_starts_one_private_server(harness, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "private")

    async def scenario():
        async with harness.running() as instance:
            first, second = await asyncio.gather(
                instance.ensure_ready(SETTINGS), instance.ensure_ready(SETTINGS)
            )
            assert first["baseUrl"] == second["baseUrl"]
            assert first["baseUrl"].startswith("http://127.0.0.2:")
            assert first["phase"] == "ready" and first["venvReady"]
            assert first["packageManager"] == "uv"
            assert "scikit-learn" in first["installedPackages"]
            await instance.ensure_ready(SETTINGS)
            [launch] = harness.launches()
            port, include_code, ttl, math, capability = launch["argv"]
            assert (include_code, ttl, capability) == ("true", "300", "-")
            assert launch["lock"] == str(harness.data / runtime.LOCK_NAME)
            assert first["baseUrl"] == (
                f"http://127.0.0.2:{port}/r/{launch['env']['LH_MARIMO_CAPABILITY']}"
            )
            assert Path(math) == BACKEND / "math"
            assert "OPENAI_API_KEY" not in launch["env"]
            assert "marimo==0.25.2" in harness.commands()
        assert instance.status["phase"] == "idle"
        assert instance.safe_to_release

    asyncio.run(scenario())
    phases = [status["phase"] for status in harness.statuses]
    assert phases.index("bootstrapping") < phases.index("starting")
    assert "ready" in phases


def test_a_server_that_answers_late_is_kept_so_loading_pages_do_not_break(harness):
    async def scenario() -> None:
        async with harness.running() as instance:
            first = await instance.ensure_ready(SETTINGS)
            [busy] = [p.parent / "busy" for p in harness.data.rglob("packages.json")]
            busy.touch()
            instance._last_verified = 0
            assert (await instance.ensure_ready(SETTINGS))["baseUrl"] == first[
                "baseUrl"
            ]
            assert len(harness.launches()) == 1

    asyncio.run(scenario())


def test_source_requests_carry_the_secret_and_report_service_failures(harness):
    async def scenario():
        async with harness.running() as instance:
            assert await instance.normalize("x = 1", SETTINGS) == "X = 1"
            assert (await instance.validate("x = 1", SETTINGS))["ok"]
            busy = await instance.validate("busy", SETTINGS)
            assert (busy["ok"], busy["stage"]) == (False, "server")
            assert "429" in busy["error"]
            with pytest.raises(ValueError, match="too large"):
                await instance.normalize("x" * 200_001, SETTINGS)

    asyncio.run(scenario())


def test_ending_a_session_reaches_the_running_server_and_never_starts_one(harness):
    async def scenario():
        async with harness.running() as instance:
            await instance.end_session("s_early")
            assert not (harness.data / "launches.jsonl").exists()
            await instance.ensure_ready(SETTINGS)
            await instance.end_session("s_abc")
            ended = list(harness.data.rglob("ended.log"))
            assert [path.read_text() for path in ended] == ["s_abc\n"]

    asyncio.run(scenario())


def test_changed_server_preferences_need_a_restart(harness):
    async def scenario():
        async with harness.running() as instance:
            await instance.ensure_ready(SETTINGS)
            changed = SETTINGS | {"includeCode": False}
            await instance.update_settings(changed)
            assert instance.status["restartRequired"]
            assert not (await instance.restart(changed))["restartRequired"]
            assert harness.launches()[-1]["argv"][1] == "false"

    asyncio.run(scenario())


def test_staged_packages_are_adopted_only_by_a_restart_that_starts(harness):
    async def scenario():
        async with harness.running(unverified=True) as instance:
            before = await instance.ensure_ready(SETTINGS)
            staged = await instance.install_packages(["SymPy"], SETTINGS)
            assert staged["baseUrl"] == before["baseUrl"]
            assert staged["pendingPackages"] == ["sympy"]
            assert "sympy" not in staged["installedPackages"]
            candidate = harness.pointer()
            assert candidate.active == ".venv" and candidate.pending
            assert "--only-binary=:all:" in harness.commands()

            broken = harness.data / candidate.pending / "broken"
            broken.touch()
            with pytest.raises(RuntimeError, match="failed to start") as failure:
                await instance.restart(SETTINGS)
            assert "<redacted>" in str(failure.value)
            assert instance.status["phase"] == "ready"
            assert harness.launches()[-1]["venv"] == ".venv"
            assert harness.pointer() == candidate

            broken.unlink()
            adopted = await instance.restart(SETTINGS)
            assert adopted["pendingPackages"] == []
            assert "sympy" in adopted["installedPackages"]
            assert harness.pointer().active == candidate.pending
            assert harness.pointer().pending is None

    asyncio.run(scenario())


def test_adopting_staged_packages_lets_the_users_of_the_old_environment_stop_first(
    harness,
):
    more = SETTINGS | {"allowedExtraPackages": ["sympy", "tqdm"]}

    async def scenario():
        async with harness.running() as instance:
            await instance.ensure_ready(more)
            await instance.install_packages(["sympy"], more)
            await instance.restart(more)
            await instance.install_packages(["tqdm"], more)
            old = harness.pointer().active
            seen: list[bool] = []

            async def stop_users() -> None:
                seen.append((harness.data / old).exists())

            instance.before_environment_removed = stop_users
            await instance.restart(more)
            assert seen == [True]
            assert not (harness.data / old).exists()

    asyncio.run(scenario())


def test_the_lesson_servers_private_routes_stay_out_of_the_log(harness, caplog):
    caplog.set_level("INFO")

    async def scenario():
        async with harness.running() as instance:
            status = await instance.ensure_ready(SETTINGS)
            await instance.validate("x = 1", SETTINGS)
            capability = status["baseUrl"].rsplit("/", 1)[1]
            assert capability not in caplog.text

    asyncio.run(scenario())

    assert "HTTP Request" in caplog.text
    assert not re.search(r"/(r|n)/[0-9a-f]{16,}", caplog.text)


def test_withdrawn_approval_drops_the_staged_environment(harness):
    async def scenario():
        async with harness.running() as instance:
            with pytest.raises(RuntimeError, match="no longer approved"):
                await instance.install_packages(["requests"], SETTINGS)
            await instance.install_packages(["sympy"], SETTINGS)
            candidate = harness.pointer().pending
            await instance.update_settings(SETTINGS | {"allowedExtraPackages": []})
            assert harness.pointer() == environment.EnvPointer()
            assert instance.status["pendingPackages"] == []
            assert not (harness.data / candidate).exists()

    asyncio.run(scenario())


def test_suspend_kills_the_installer_group_and_later_use_works(harness):
    async def scenario():
        (harness.control / "hang").touch()
        async with harness.running(unverified=True) as instance:
            starting = asyncio.create_task(instance.ensure_ready(SETTINGS))
            pid_file = harness.control / "child.pid"
            await _until(lambda: pid_file.exists() and pid_file.read_text() != "")
            child = int(pid_file.read_text())
            held = [os.readlink(fd) for fd in Path(f"/proc/{child}/fd").iterdir()]
            assert str(harness.data / runtime.LOCK_NAME) in held
            await instance.suspend()
            with pytest.raises(RuntimeError, match="disabled"):
                await starting
            await _until(lambda: not _alive(child))
            assert instance.status["phase"] == "idle"
            assert instance.status["error"] is None
            assert not instance.safe_to_release
            (harness.control / "hang").unlink()
            assert (await instance.ensure_ready(SETTINGS))["phase"] == "ready"

    asyncio.run(scenario())


def test_cancelling_an_install_kills_it_and_keeps_the_server(harness):
    async def scenario():
        async with harness.running(unverified=True) as instance:
            before = await instance.ensure_ready(SETTINGS)
            (harness.control / "hang").touch()
            installing = asyncio.create_task(
                instance.install_packages(["sympy"], SETTINGS)
            )
            pid_file = harness.control / "child.pid"
            await _until(lambda: pid_file.exists() and pid_file.read_text() != "")
            installing.cancel()
            with pytest.raises(asyncio.CancelledError):
                await installing
            await _until(lambda: not _alive(int(pid_file.read_text())))
            assert instance.status["phase"] == "ready"
            assert instance.status["baseUrl"] == before["baseUrl"]
            assert instance.status["progressMessage"] is None
            assert harness.pointer() == environment.EnvPointer()

    asyncio.run(scenario())


def test_installer_failure_is_published_and_can_be_retried(harness):
    async def scenario():
        (harness.control / "fail").touch()
        async with harness.running() as instance:
            with pytest.raises(RuntimeError, match="uv pip failed"):
                await instance.ensure_ready(SETTINGS)
            assert instance.status["phase"] == "error"
            assert "no matching distribution" in instance.status["error"]
            failed = await instance.validate("x = 1", SETTINGS)
            assert (failed["ok"], failed["stage"]) == (False, "server")
            (harness.control / "fail").unlink()
            assert (await instance.ensure_ready(SETTINGS))["phase"] == "ready"

    asyncio.run(scenario())


def test_a_crashed_server_is_reported_without_its_credentials(harness):
    async def scenario():
        async with harness.running(unverified=True) as instance:
            await instance.ensure_ready(SETTINGS)
            with pytest.raises(Exception):
                await instance.normalize("crash", SETTINGS)
            await _until(lambda: instance.status["phase"] == "error")
            [launch] = harness.launches()
            error = instance.status["error"]
            assert "boom at /r/<cap>/nb with <redacted>" in error
            assert launch["env"]["LH_MARIMO_CAPABILITY"] not in error
            assert launch["env"]["LH_MARIMO_SECRET"] not in error
            assert instance.status["baseUrl"] is None
            assert (await instance.ensure_ready(SETTINGS))["phase"] == "ready"
            assert not instance.safe_to_release

    asyncio.run(scenario())


class FakeContext:
    def __init__(self, data_directory: Path) -> None:
        self.data_directory = data_directory
        self.cleanups: list[Callable[[], Any]] = []
        self.register_instructions = self.register_tools = lambda *args: None
        self.expose = self.emit = self.on = self.keep_alive = lambda *args: None

    async def close(self) -> None:
        for cleanup in reversed(self.cleanups):
            await cleanup()

    def cleanup(self, cleanup: Callable[[], Any]) -> None:
        self.cleanups.append(cleanup)


def test_activation_owns_the_data_before_the_library_is_opened(harness, monkeypatch):
    opened: list[Path] = []
    store = plugin.Store
    monkeypatch.setattr(
        plugin, "Store", lambda data: opened.append(data) or store(data)
    )

    async def scenario():
        first, second = FakeContext(harness.data), FakeContext(harness.data)
        await plugin.activate(first)
        with pytest.raises(RuntimeError, match="Another Verstehen instance"):
            await plugin.activate(second)
        assert len(opened) == 1 and not second.cleanups
        await first.close()
        await plugin.activate(second)
        await second.close()

    asyncio.run(scenario())


def test_failed_activation_releases_the_data(harness, monkeypatch):
    def broken(data: Path) -> None:
        raise ValueError("unreadable library")

    monkeypatch.setattr(plugin, "Store", broken)

    async def scenario():
        context = FakeContext(harness.data)
        with pytest.raises(ValueError, match="unreadable library"):
            await plugin.activate(context)
        await context.close()
        pointer = harness.data / ".lh-env.json"
        pointer.write_text('{"active": false}')
        with pytest.raises(ValueError, match="Invalid"):
            harness.create()
        pointer.unlink()
        await harness.create().close()

    asyncio.run(scenario())


# Launches a validator the way the server does, then dies without cleaning it up.
CRASHING_SERVER = """
import importlib, runpy, subprocess, sys
from pathlib import Path

runpy.run_path(sys.argv[1])["load_package"]()
validators = importlib.import_module("lh_marimo_server.validators")
validators.RUNNER = Path(sys.argv[2])
print(validators.spawn_validator(".", subprocess.DEVNULL, [], False).pid)
"""


def test_a_validator_orphaned_by_the_server_keeps_the_data_locked(harness, tmp_path):
    harness.data.mkdir()
    descriptor = os.open(
        harness.data / runtime.LOCK_NAME, os.O_RDWR | os.O_CREAT, 0o600
    )
    fcntl.flock(descriptor, fcntl.LOCK_EX)
    crashing = _script(tmp_path / "crashing.py", CRASHING_SERVER)
    runner = _script(tmp_path / "runner.py", "import time\ntime.sleep(60)")
    try:
        output = subprocess.run(
            [sys.executable, str(crashing), BACKEND / "server/main.py", runner],
            env=os.environ | {"LH_MARIMO_LOCK_FD": str(descriptor)},
            pass_fds=(descriptor,),
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout
    finally:
        os.close(descriptor)
    orphan = int(output)

    async def scenario():
        try:
            with pytest.raises(RuntimeError, match="leftover Python process"):
                harness.create()
        finally:
            os.kill(orphan, signal.SIGKILL)
        await _until(lambda: not _alive(orphan))
        await harness.create().close()

    asyncio.run(scenario())


def test_without_uv_python_creates_the_venv_and_bootstraps_pip(harness, monkeypatch):
    python = _script(
        harness.control / "python3", FAKE_TOOL.format(control=str(harness.control))
    )
    monkeypatch.setattr(
        runtime,
        "resolve_python_installer",
        AsyncMock(return_value=runtime.Installer("pip", (str(python),))),
    )

    async def scenario():
        async with harness.running() as instance:
            assert (await instance.ensure_ready(SETTINGS))["packageManager"] == "pip"

    asyncio.run(scenario())
    commands = harness.commands()
    assert "python3 -I -m venv" in commands
    assert "-I -m ensurepip --upgrade" in commands
    assert "-I -m pip install --disable-pip-version-check --no-input" in commands


def test_uv_is_preferred_and_python_is_the_fallback():
    async def resolve(available: set[str]):
        async def probe(command: list[str]) -> bool:
            return Path(command[0]).name in available

        return await runtime.resolve_python_installer(probe)

    assert asyncio.run(resolve({"uv", "python3"})).kind == "uv"
    fallback = asyncio.run(resolve({"python3.11", "python3"}))
    assert fallback == runtime.Installer("pip", ("python3.11",))
    assert asyncio.run(resolve(set())) is None


def test_suspending_during_discovery_stops_the_probe_before_trying_python(
    harness, monkeypatch
):
    marker = harness.control / "probing"
    uv = _script(
        harness.control / "uv",
        f"""
import os,time
from pathlib import Path
Path({str(marker)!r}).write_text(str(os.getpid()))
time.sleep(30)
""",
    )
    attempted = []

    async def discover(probe):
        await probe([str(uv), "--version"])
        attempted.append("python")

    monkeypatch.setattr(runtime, "resolve_python_installer", discover)

    async def scenario():
        async with harness.running(unverified=True) as instance:
            starting = asyncio.create_task(instance.ensure_ready(SETTINGS))
            await _until(lambda: marker.exists() and marker.read_text() != "")
            pid = int(marker.read_text())
            await instance.suspend()
            with pytest.raises(RuntimeError, match="disabled"):
                await starting
            assert not _alive(pid)
            assert not attempted

    asyncio.run(scenario())


def test_a_slow_version_check_does_not_lock_the_environment(harness, monkeypatch):
    slow = _script(harness.control / "uv", "import time\ntime.sleep(30)\n")
    monkeypatch.setattr(runtime, "PROBE_SECONDS", 0.3)

    async def scenario():
        async with harness.running() as instance:
            assert not await instance._probe([str(slow), "--version"])
            assert instance.safe_to_release

    asyncio.run(scenario())


@pytest.mark.parametrize("name", ["--index-url", "-r", "a..b", "pkg @ https://x", ""])
def test_package_names_cannot_become_installer_options(name):
    with pytest.raises(ValueError, match="Invalid Python package name"):
        runtime.normalize_package_list([name])


def test_environment_pointer_fails_closed(tmp_path):
    assert environment.read_env_pointer(tmp_path) == environment.EnvPointer()
    staged = environment.EnvPointer(".venv", ".venv-g-" + "a" * 24, ("sympy",))
    environment.write_env_pointer(tmp_path, staged)
    for invalid in (
        environment.EnvPointer("outside/env"),
        environment.EnvPointer(staged.pending, staged.pending, ("sympy",)),
        environment.EnvPointer(".venv", staged.pending),
    ):
        with pytest.raises(ValueError, match="Invalid"):
            environment.write_env_pointer(tmp_path, invalid)
    assert environment.read_env_pointer(tmp_path) == staged
    (tmp_path / ".lh-env.json").write_text('{"active": false}')
    with pytest.raises(ValueError, match="Invalid"):
        environment.read_env_pointer(tmp_path)


def test_children_get_no_secrets_and_installers_no_proxy_credentials():
    base = {
        "PATH": "python",
        "OPENAI_API_KEY": "private",
        "PYTHONPATH": "private",
        "HTTPS_PROXY": "http://proxy.test:80",
        "HTTP_PROXY": "http://user:password@proxy.test",
        "NO_PROXY": "localhost",
    }
    assert environment.child_environment(base) == {"PATH": "python"}
    assert environment.child_environment(base, installer=True) == {
        "PATH": "python",
        "HTTPS_PROXY": "http://proxy.test:80",
        "NO_PROXY": "localhost",
    }
