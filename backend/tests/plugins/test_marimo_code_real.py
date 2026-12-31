"""Real project servers: uv layers marimo over a project's venv and changes nothing in the project.
Needs uv and, the first time, the network to download marimo into a temporary cache."""

import asyncio
import hashlib
import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest
import websockets
from websockets.typing import Origin

BACKEND = (
    Path(__file__).parents[2]
    / "src/verstehen/core_plugins/marimo-visualizer/dist/backend"
)
PACKAGE = "marimo_code_real_under_test"
spec = importlib.util.spec_from_file_location(
    PACKAGE, BACKEND / "__init__.py", submodule_search_locations=[str(BACKEND)]
)
assert spec is not None and spec.loader is not None
plugin = importlib.util.module_from_spec(spec)
sys.modules[PACKAGE] = plugin
spec.loader.exec_module(plugin)
runtime_module = importlib.import_module(f"{PACKAGE}.runtime")
servers_module = importlib.import_module(f"{PACKAGE}.project_servers")

needs_uv = pytest.mark.skipif(shutil.which("uv") is None, reason="uv is not installed")
pytestmark = [pytest.mark.slow, needs_uv]

NOTEBOOK = """import marimo

__generated_with = "0.25.2"
app = marimo.App()


@app.cell
def _():
    import os

    import depmod
    import helper
    import marimo as mo

    assert "OPENAI_API_KEY" not in os.environ
    assert not [name for name in os.environ if name.startswith("VERSTEHEN_")]
    mo.md(f"dep {depmod.VALUE} local {helper.VALUE}")
    return


if __name__ == "__main__":
    app.run()
"""


def snapshot(root: Path) -> dict[str, str]:
    """Every path under `root` with a digest of its content or link target."""
    found: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        relative = str(path.relative_to(root))
        if path.is_symlink():
            found[relative] = f"link:{os.readlink(path)}"
        elif path.is_dir():
            found[relative] = "dir"
        else:
            found[relative] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def make_project(root: Path, kind: str) -> Path:
    """A project with a venv holding one dependency (`depmod`) and a local module (`helper`)."""
    folder = root / kind
    folder.mkdir()
    (folder / "helper.py").write_text("VALUE = 7\n")
    if kind == "uv":
        (folder / "pyproject.toml").write_text(
            '[project]\nname = "demo"\nversion = "0.1.0"\nrequires-python = ">=3.10"\n'
            "dependencies = []\n"
        )
        subprocess.run(
            ["uv", "sync", "--offline"], cwd=folder, check=True, capture_output=True
        )
    else:
        subprocess.run(
            ["uv", "venv", ".venv"], cwd=folder, check=True, capture_output=True
        )
    [site] = (folder / ".venv" / "lib").glob("python*/site-packages")
    (site / "depmod.py").write_text("VALUE = 3\n")
    (folder / "nb.py").write_text(NOTEBOOK)
    return folder


@pytest.fixture(scope="module")
def uv_cache(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    cache = tmp_path_factory.mktemp("uv-cache")
    patch = pytest.MonkeyPatch()
    patch.setenv("UV_CACHE_DIR", str(cache))
    patch.setenv("OPENAI_API_KEY", "private")
    patch.setenv("VERSTEHEN_DATA_DIR", "/private")
    yield cache
    patch.undo()


@pytest.fixture(scope="module")
def projects(
    tmp_path_factory: pytest.TempPathFactory, uv_cache: Path
) -> dict[str, Path]:
    root = tmp_path_factory.mktemp("projects")
    return {kind: make_project(root, kind) for kind in ("uv", "plain")}


@asynccontextmanager
async def running(data: Path, **options: Any) -> AsyncIterator[Any]:
    data.mkdir(exist_ok=True)
    (data / "code-notebooks").mkdir(exist_ok=True)
    runtime = runtime_module.Runtime(data, lambda status: None)
    servers = servers_module.ProjectServers(
        data,
        runtime,
        lambda: {"includeCode": True, "sessionTtlSeconds": 60},
        lambda: None,
        lambda: None,
        **options,
    )
    try:
        yield servers
    finally:
        await servers.close()
        await runtime.close()


def group_exists(pid: int) -> bool:
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("kind", ["uv", "plain"])
def test_a_project_is_checked_and_served_from_its_own_venv_and_left_untouched(
    projects: dict[str, Path], tmp_path: Path, kind: str
):
    folder = projects[kind]
    before = snapshot(folder)

    async def scenario() -> int:
        async with running(tmp_path / "data") as servers:
            server = await servers.ensure(folder)
            assert server.launch.environment == "project"
            checked = await server.validate(NOTEBOOK, "nb.py")
            assert checked["ok"], checked
            copy = servers.copies / "abc-v1.py"
            copy.write_text(NOTEBOOK)
            url = await server.publish("abc", copy)
            token = url.rstrip("/").rsplit("/", 1)[1]
            async with websockets.connect(
                f"ws://127.0.0.2:{server.port}/n/{token}/ws?session_id=s1",
                origin=server.origin,
            ) as socket:
                seen = ""
                async with asyncio.timeout(30):
                    while "dep 3 local 7" not in seen:
                        seen += str(await socket.recv())
            pid = server.process.pid
            assert group_exists(pid)
        return pid

    pid = asyncio.run(scenario())

    assert not group_exists(pid)
    assert snapshot(folder) == before
    [site] = (folder / ".venv" / "lib").glob("python*/site-packages")
    assert not (site / "marimo").exists()
    assert not list(folder.rglob("__pycache__"))


def test_a_notebook_opens_only_through_its_own_link_and_never_sets_a_cookie(
    projects: dict[str, Path], tmp_path: Path
):
    async def scenario() -> None:
        async with running(tmp_path / "data") as servers:
            server = await servers.ensure(projects["uv"])
            copies = servers.copies
            (copies / "a-v1.py").write_text(NOTEBOOK)
            (copies / "b-v1.py").write_text(NOTEBOOK.replace("dep ", "other "))
            first = await server.publish("a", copies / "a-v1.py")
            second = await server.publish("b", copies / "b-v1.py")
            async with httpx2.AsyncClient(trust_env=False) as client:
                page = await client.get(first)
                assert page.status_code == 200
                assert "set-cookie" not in page.headers
                assert page.headers["referrer-policy"] == "no-referrer"
                assert page.headers["cache-control"] == "no-store"
                assert (await client.get(second)).status_code == 200
                token = first.rstrip("/").rsplit("/", 1)[1]
                for path in (
                    f"/n/{'0' * 64}/",
                    "/n/",
                    "/",
                    f"/r/{token}/lh-api/health",
                    f"/r/{server.capability}/lh-api/status",
                ):
                    answer = await client.get(f"{server.origin}{path}")
                    assert answer.status_code in (403, 404), path
                    assert "set-cookie" not in answer.headers
                bare = await client.get(f"{server.origin}/n/{'0' * 64}/")
                assert bare.status_code == 404 and bare.content == b""
                foreign = await client.get(first, headers={"Host": "127.0.0.1:1"})
                assert foreign.status_code == 400
            with pytest.raises(websockets.InvalidStatus):
                async with websockets.connect(
                    f"ws://127.0.0.2:{server.port}/n/{'0' * 64}/ws?session_id=s",
                    origin=server.origin,
                ):
                    pass
            with pytest.raises(websockets.InvalidStatus):
                async with websockets.connect(
                    f"ws://127.0.0.2:{server.port}/n/{token}/ws?session_id=s",
                    origin=Origin("http://127.0.0.1:1"),
                ):
                    pass
            log = server.log[0]
            assert token not in log and server.secret not in log

    asyncio.run(scenario())


def test_an_open_page_counts_until_its_connection_closes(
    projects: dict[str, Path], tmp_path: Path
):
    async def scenario() -> None:
        async with running(tmp_path / "data") as servers:
            server = await servers.ensure(projects["uv"])
            (servers.copies / "a-v1.py").write_text(NOTEBOOK)
            url = await server.publish("a", servers.copies / "a-v1.py")
            token = url.rstrip("/").rsplit("/", 1)[1]
            assert (await server.call("status"))["open"] == 0
            async with websockets.connect(
                f"ws://127.0.0.2:{server.port}/n/{token}/ws?session_id=s1",
                origin=server.origin,
            ):
                await asyncio.sleep(1.5)
                status = await server.call("status")
                assert (status["open"], status["idleSeconds"]) == (1, 0)
            await asyncio.sleep(1)
            closed = await server.call("status")
            assert closed["open"] == 0 and closed["idleSeconds"] >= 0

    asyncio.run(scenario())


def test_a_project_check_may_run_for_more_than_twelve_seconds(
    projects: dict[str, Path], tmp_path: Path
):
    slow = NOTEBOOK.replace(
        "    mo.md(", "    import time\n\n    time.sleep(14)\n    mo.md("
    )

    async def scenario() -> dict[str, Any]:
        async with running(tmp_path / "data") as servers:
            server = await servers.ensure(projects["uv"])
            return await server.validate(slow, "slow.py")

    result = asyncio.run(scenario())

    assert result["ok"], result
    assert result["durationMs"] >= 14_000


def test_layout_findings_are_warnings_and_a_missing_package_is_named(
    projects: dict[str, Path], tmp_path: Path
):
    crowded = NOTEBOOK.replace(
        "    mo.md(",
        "    def fit(n_jobs):\n        return n_jobs\n\n    fit(n_jobs=4)\n    mo.md(",
    )
    missing = NOTEBOOK.replace("import depmod", "import depmod, no_such_package_xyz")

    async def scenario() -> tuple[dict[str, Any], dict[str, Any]]:
        async with running(tmp_path / "data") as servers:
            server = await servers.ensure(projects["uv"])
            return (
                await server.validate(crowded, "crowded.py"),
                await server.validate(missing, "missing.py"),
            )

    warned, failed = asyncio.run(scenario())

    assert warned["ok"], warned
    assert any("[single-job]" in item for item in warned["warnings"])
    assert not failed["ok"] and failed["stage"] == "runtime"
    assert "No module named 'no_such_package_xyz'" in failed["error"]


def test_stopping_the_servers_leaves_no_process_behind(
    projects: dict[str, Path], tmp_path: Path
):
    async def scenario() -> list[int]:
        async with running(tmp_path / "data") as servers:
            first = await servers.ensure(projects["uv"])
            second = await servers.ensure(projects["plain"])
            pids = [first.process.pid, second.process.pid]
            assert all(group_exists(pid) for pid in pids)
            await servers.stop_all()
            assert not any(group_exists(pid) for pid in pids)
            assert first.process.returncode == 73
            return pids

    pids = asyncio.run(scenario())

    assert not any(group_exists(pid) for pid in pids)
