import gc
import json
import os
import selectors
import signal
import subprocess
import sys
import urllib.request
from pathlib import Path

import pytest

from backend.tests.shell.process_support import stop_backend
from verstehen.local import BACKEND_FLAG
from verstehen.pdf import CHILD_FLAG

HEAVY_MODULES = (
    "acp",
    "anthropic",
    "claude_agent_sdk",
    "cryptography",
    "fastmcp",
    "mcp",
    "mcp_types",
    "openai",
    "asyncssh",
    "playwright",
    "pymupdf",
    "PIL",
    "regex",
    "resvg_py",
)


def _run_python(code: str, data_dir: Path) -> None:
    env = {**os.environ, "VERSTEHEN_DATA_DIR": str(data_dir)}
    result = subprocess.run(
        [sys.executable, "-c", code],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}"


def test_startup_and_health_defer_heavy_imports(tmp_path: Path):
    code = f"""
import sys
from pathlib import Path
from fastapi.testclient import TestClient
import verstehen.cli
from verstehen.app import create_app
from verstehen.config import Settings

token = "test-token-" * 8
app = create_app(Settings(Path({str(tmp_path)!r}), desktop=True, token=token))
with TestClient(app) as client:
    response = client.get("/api/health", headers={{"x-verstehen-token": token}})
    assert response.status_code == 200, response.text
    assert response.json() == {{"status": "ok", "desktop": True}}

loaded = [name for name in {HEAVY_MODULES!r} if name in sys.modules]
assert not loaded, f"Heavy modules loaded at startup: {{loaded}}"
"""
    _run_python(code, tmp_path)


def test_pdf_success_and_native_errors_do_not_import_mupdf_in_the_app(tmp_path: Path):
    code = """
import os
import sys
from pathlib import Path

from verstehen.jobs.workers.pdf_ops import probe_pdf
from verstehen.self_check import check_pymupdf

assert check_pymupdf() == "one-page PDF created, opened, and rendered"
malformed = Path(os.environ["VERSTEHEN_DATA_DIR"]) / "malformed.pdf"
malformed.write_bytes(b"%PDF-1.6 broken")
try:
    probe_pdf(malformed)
except RuntimeError as error:
    assert "Failed to open stream" in str(error), error
else:
    raise AssertionError("Malformed PDF was accepted")

assert "pymupdf" not in sys.modules
"""
    _run_python(code, tmp_path)


def test_chatgpt_account_listing_defers_openai_import(tmp_path: Path):
    code = """
import sys
from verstehen.providers.credentials import StoredAccount

account = StoredAccount(
    id="acc-1",
    subject="sub-1",
    client_id="client-1",
    access_token="tok",
    refresh_token="ref",
    scope="openid chatgpt.tokens.use.direct",
)
assert account.plan_usage_reason() is None
assert StoredAccount(
    id="acc-2",
    subject="sub-2",
    client_id="client-1",
    access_token="tok",
    refresh_token="ref",
    scope="openid",
).plan_usage_reason() is not None
assert "openai" not in sys.modules
"""
    _run_python(code, tmp_path)


def test_enabling_mcp_servers_defers_the_mcp_client_until_a_connection(
    tmp_path: Path,
):
    code = f"""
import asyncio
import sys
from pathlib import Path

from verstehen.plugins.core import CORE_PLUGINS
from verstehen.plugins.service import PluginService
from verstehen.store.plugins import PluginsStore

async def scenario():
    data = Path({str(tmp_path)!r})
    service = PluginService(
        PluginsStore(data), data / "plugins", "0.2.0", True,
        lambda: None, lambda *_: None, core_plugins=CORE_PLUGINS,
    )
    await service.discover()
    await service.set_enabled("mcp-servers", True)
    await service.settled()
    assert isinstance(await service.call("mcp-servers", "get_servers", None), dict)
    await service.close()

asyncio.run(scenario())
loaded = [name for name in ("fastmcp", "pydantic_ai.mcp") if name in sys.modules]
assert not loaded, f"Loaded at plugin activation: {{loaded}}"
"""
    _run_python(code, tmp_path)


def test_claude_code_adapter_defers_sdk_until_a_model_is_built(tmp_path: Path):
    code = """
import sys
from verstehen.providers.claude_code.adapter import ClaudeCodeAccountAdapter, lockdown_options

for name in ("claude_agent_sdk", "anthropic"):
    assert name not in sys.modules, f"{name} loaded on adapter import"
"""
    _run_python(code, tmp_path)


def test_antigravity_adapter_defers_the_acp_sdk_until_it_starts_a_process(
    tmp_path: Path,
):
    code = """
import sys
from verstehen.providers.antigravity.adapter import AntigravityAccountAdapter
from verstehen.providers.antigravity.client import AgyProcess
from verstehen.providers.antigravity.model import AntigravityModel

assert "acp" not in sys.modules, "acp loaded on adapter import"
"""
    _run_python(code, tmp_path)


def test_the_codex_provider_loads_no_heavy_modules(tmp_path: Path):
    code = f"""
import sys
import verstehen.providers.codex.model

loaded = [name for name in {HEAVY_MODULES!r} if name in sys.modules]
assert not loaded, f"Heavy modules loaded by the Codex provider: {{loaded}}"
"""
    _run_python(code, tmp_path)


def test_cli_main_startup_and_health_defer_heavy_imports(tmp_path: Path):
    stderr_log = tmp_path / "importtime.log"
    env = {
        **os.environ,
        "VERSTEHEN_DATA_DIR": str(tmp_path),
    }
    err_file = stderr_log.open("wb")
    proc = subprocess.Popen(
        [
            sys.executable,
            "-X",
            "importtime",
            "-c",
            "from verstehen.arguments import parse_arguments; from verstehen.cli import main; main(parse_arguments())",
            "--port",
            "0",
        ],
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=err_file,
        text=True,
    )
    shutdown_timed_out = False
    try:
        assert proc.stdout is not None and proc.stdin is not None
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            assert selector.select(timeout=15), (
                "sidecar did not print its handshake\n"
                + stderr_log.read_text(encoding="utf-8", errors="replace")
            )
        line = proc.stdout.readline().strip()
        assert line, stderr_log.read_text(encoding="utf-8", errors="replace")
        port = json.loads(line)["port"]
        url = f"http://127.0.0.1:{port}/api/health"
        with urllib.request.urlopen(url, timeout=10) as response:
            assert response.status == 200
            assert json.loads(response.read().decode("utf-8")) == {"status": "ok"}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            shutdown_timed_out = True
            proc.kill()
            proc.wait(timeout=5)
        for stream in (proc.stdin, proc.stdout):
            if stream and not stream.closed:
                stream.close()
        err_file.close()

    assert not shutdown_timed_out, "sidecar did not shut down within 15s on SIGTERM"
    assert proc.returncode in (0, -signal.SIGTERM), stderr_log.read_text(
        encoding="utf-8", errors="replace"
    )
    imported_roots = set()
    for line in stderr_log.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.startswith("import time:"):
            continue
        parts = line.split("|")
        if len(parts) == 3:
            module = parts[2].strip()
            if module and module != "imported package":
                imported_roots.add(module.split(".", 1)[0])
    loaded = [name for name in HEAVY_MODULES if name in imported_roots]
    assert not loaded, f"Heavy modules loaded via CLI main(): {loaded}"


@pytest.mark.slow
def test_the_desktop_window_loads_heavy_modules_on_first_use(
    tmp_path: Path,
):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body></body>")
    probe = Path(__file__).with_name("desktop_imports_probe.py")
    env = {
        **os.environ,
        "VERSTEHEN_DATA_DIR": str(tmp_path / "data"),
        "VERSTEHEN_SPA_DIR": str(spa),
        "QT_QPA_PLATFORM": "offscreen",
        "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --no-sandbox",
        "VERSTEHEN_IDLE_MINUTES": "0.05",
    }
    try:
        result = subprocess.run(
            [sys.executable, str(probe), *HEAVY_MODULES],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    finally:
        stop_backend(tmp_path / "data")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout.splitlines()[-1]) == {
        "qt_loaded": True,
        "heavy_at_startup": [],
        "server_in_window": [],
        "rendered_png": True,
        "resvg_loaded_on_use": True,
    }


@pytest.mark.parametrize(
    ("arguments", "environment"),
    [
        (["--server"], {}),
        (["--port", "0"], {"VERSTEHEN_SERVER": "1"}),
        ([], {"VERSTEHEN_SERVER": "1"}),
    ],
)
def test_the_packaged_desktop_refuses_server_mode_and_says_where_it_runs(
    arguments: list[str], environment: dict[str, str], tmp_path: Path
):
    entrypoint = Path(__file__).parents[2] / "packaging" / "entrypoint.py"
    result = subprocess.run(
        [sys.executable, str(entrypoint), *arguments],
        env={**os.environ, "VERSTEHEN_DATA_DIR": str(tmp_path), **environment},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "Settings → Sync" in result.stderr
    assert "no server mode" in result.stderr


def test_the_packaged_pdf_process_starts_without_the_app_modules():
    packaging = Path(__file__).parents[2] / "packaging"
    code = """
import sys
import entrypoint
import verstehen.pdf.child
print([name for name in ("pydantic", "aiosqlite", "PySide6") if name in sys.modules])
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=packaging,
        capture_output=True,
        text=True,
        timeout=30,
        check=True,
    )
    assert result.stdout.strip() == "[]"


def test_the_backend_process_starts_without_qt(tmp_path: Path):
    packaging = Path(__file__).parents[2] / "packaging"
    code = f"""
import sys
sys.path.insert(0, {str(packaging)!r})
import entrypoint
import verstehen.local.server
import verstehen.app

loaded = [name for name in sys.modules if name.startswith(("PySide6", "shiboken"))]
assert not loaded, loaded
"""
    _run_python(code, tmp_path)


@pytest.mark.parametrize(
    ("first_argument", "blocked"),
    [(BACKEND_FLAG, True), (CHILD_FLAG, True), ("desktop", False)],
)
def test_the_packaged_apps_hook_keeps_qt_out_of_its_child_processes(
    first_argument: str, blocked: bool, tmp_path: Path
):
    hook = Path(__file__).parents[2] / "packaging" / "child_hook.py"
    code = f"""
import importlib, runpy, sys
sys.argv = ["verstehen", {first_argument!r}]
runpy.run_path({str(hook)!r})
try:
    importlib.import_module("PySide6.QtCore")  # what PyInstaller's own hook does
except ImportError:
    blocked = True
else:
    blocked = False
assert blocked is {blocked}
"""
    _run_python(code, tmp_path)


def test_the_desktop_app_loads_and_serves_without_playwright(tmp_path: Path):
    code = f"""
import sys
from pathlib import Path

class RefusePlaywright:
    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] == "playwright":
            raise ImportError("playwright is not part of the desktop")

sys.meta_path.insert(0, RefusePlaywright())
from fastapi.testclient import TestClient
from verstehen.app import create_app
from verstehen.config import Settings
import verstehen.desktop.demo_runner
import verstehen.desktop.shell
import verstehen.local.server

token = "test-token-" * 8
settings = Settings(Path({str(tmp_path)!r}), desktop=True, token=token)
with TestClient(create_app(settings)) as client:
    headers = {{"x-verstehen-token": token}}
    assert client.get("/api/health", headers=headers).status_code == 200
"""
    _run_python(code, tmp_path)


@pytest.mark.parametrize(
    ("arguments", "environment", "server"),
    [
        (["--server"], {}, True),
        ([], {"VERSTEHEN_SERVER": "1"}, True),
        (["--port", "0"], {}, False),
        (["desktop"], {}, False),
    ],
)
def test_server_mode_comes_from_the_flag_or_the_environment(
    arguments: list[str], environment: dict[str, str], server: bool, tmp_path: Path
):
    code = f"""
import os, sys
os.environ.pop("VERSTEHEN_SERVER", None)
os.environ.update({environment!r})
sys.argv = ["verstehen", *{arguments!r}]
from verstehen.arguments import parse_arguments

assert parse_arguments().server is {server!r}
"""
    _run_python(code, tmp_path)


@pytest.mark.parametrize(
    ("arguments", "environment"),
    [
        (["--server", "desktop"], {}),
        (["desktop"], {"VERSTEHEN_SERVER": "1"}),
    ],
)
def test_the_desktop_window_cannot_be_combined_with_server_mode(
    arguments: list[str], environment: dict[str, str], tmp_path: Path
):
    result = subprocess.run(
        [sys.executable, "-m", "verstehen", *arguments],
        env={**os.environ, "VERSTEHEN_DATA_DIR": str(tmp_path), **environment},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "cannot be combined with server mode" in result.stderr


def test_the_desktop_module_refuses_server_mode(tmp_path: Path):
    result = subprocess.run(
        [sys.executable, "-m", "verstehen.desktop", "--server"],
        env={**os.environ, "VERSTEHEN_DATA_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode != 0
    assert "cannot be combined with server mode" in result.stderr


def test_the_desktop_module_runs_the_command_it_parsed_like_verstehen_desktop(
    tmp_path: Path,
):
    code = """
import runpy
import sys
import types

sys.argv = ["verstehen.desktop", "--self-check", "--port", "0"]
seen = []
sys.modules["verstehen.cli"] = types.SimpleNamespace(main=seen.append)
runpy.run_module("verstehen.desktop", run_name="__main__")
(arguments,) = seen
assert (arguments.command, arguments.self_check, arguments.port) == ("desktop", True, "0")
"""
    _run_python(code, tmp_path)


def test_the_server_start_defers_the_function_model(tmp_path: Path):
    code = """
import sys
import verstehen.app

assert "pydantic_ai.models.function" not in sys.modules
"""
    _run_python(code, tmp_path)


def test_the_collector_is_paused_while_the_app_loads_and_on_again_after_a_failure(
    monkeypatch: pytest.MonkeyPatch,
):
    from verstehen.local import server

    seen = []

    def broken_import(name: str) -> None:
        seen.append((name, gc.isenabled()))
        raise ImportError("broken")

    monkeypatch.setattr(server.importlib, "import_module", broken_import)
    with pytest.raises(ImportError):
        server.load_app()
    assert seen == [("verstehen.app", False)]
    assert gc.isenabled()


def test_the_desktop_starts_the_backend_before_it_imports_qt(tmp_path: Path):
    code = """
import sys
import types
from verstehen.desktop import backend_link, launch

qt_loaded = []
backend_link.BackendLink.begin = lambda self: qt_loaded.append("PySide6" in sys.modules)
sys.modules["verstehen.desktop.shell"] = types.SimpleNamespace(run_desktop=lambda link: 0)
assert launch.launch_desktop() == 0
assert qt_loaded == [False]
"""
    _run_python(code, tmp_path)
