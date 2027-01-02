"""The built-in Marimo notebook server: source normalization and the real process.
The process tests need VERSTEHEN_MARIMO_PYTHON: a Python with marimo 0.25.2."""

import ast
import asyncio
import hashlib
import importlib
import importlib.util
import os
import secrets
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx2
import pytest
import websockets
from websockets.typing import Origin

from verstehen.plugins.core import CORE_PLUGINS

BACKEND = CORE_PLUGINS["marimo-visualizer"] / "dist" / "backend"
SERVER = BACKEND / "server"
MARIMO_PYTHON = os.environ.get("VERSTEHEN_MARIMO_PYTHON")
needs_marimo = pytest.mark.skipif(
    not MARIMO_PYTHON, reason="VERSTEHEN_MARIMO_PYTHON is not set"
)

PLAIN = """
rate = mo.ui.slider(1, 9, value=3, label="rate")
rate
# %%
import matplotlib.pyplot as plt

x = np.linspace(0, 1, 50)
fig, ax = plt.subplots()
ax.plot(x, x ** rate.value)
ax.set_ylim(0, 1)
fig
"""


def load_modules(*names: str) -> list[Any]:
    """Import server modules that need neither marimo nor the offline guard."""
    package = "lh_marimo_server"
    if package not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            package,
            SERVER / "__init__.py",
            submodule_search_locations=[str(SERVER)],
        )
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[package] = module
        spec.loader.exec_module(module)
    return [importlib.import_module(f"{package}.{name}") for name in names]


def test_plain_cells_become_a_wired_notebook() -> None:
    [normalizer] = load_modules("normalizer")

    code, notices = normalizer.normalize_source(PLAIN)

    ast.parse(code)
    assert notices
    assert "app = marimo.App(" in code
    assert "import marimo as mo" in code and "import numpy as np" in code
    assert "def _(mo" in code and "rate.value" in code


def test_normalizing_twice_changes_nothing() -> None:
    [normalizer] = load_modules("normalizer")
    code, _ = normalizer.normalize_source(PLAIN)

    assert normalizer.normalize_source(code)[0] == code


def test_source_with_a_syntax_error_is_left_for_validation_to_report() -> None:
    [normalizer] = load_modules("normalizer")

    code, notices = normalizer.normalize_source("def broken(:\n    pass\n")

    assert code == "def broken(:\n    pass\n"
    assert not notices


def test_layout_audit_rejects_work_split_over_processes() -> None:
    [audit] = load_modules("layout_audit")
    source = "@app.cell\ndef _():\n    fit(n_jobs=4)\n    return\n"

    errors, _ = audit.audit_layout_quality(ast.parse(source))

    assert "[single-job]" in errors[0]


@dataclass
class Server:
    process: subprocess.Popen[bytes]
    origin: str
    base: str
    secret: str
    data: Path
    client: httpx2.Client

    def post(self, endpoint: str, code: str, **headers: str) -> httpx2.Response:
        return self.client.post(
            f"{self.base}/lh-api/{endpoint}",
            json={"code": code},
            headers={"X-LH-Secret": self.secret, **headers},
        )

    def validate(self, code: str) -> dict[str, Any]:
        normalized = self.post("normalize", code).json()["code"]
        response = self.post("validate", normalized)
        assert response.status_code == 200, response.text
        return response.json()


def start_server(data: Path) -> Server:
    with socket.socket() as probe:
        probe.bind(("127.0.0.2", 0))
        port = probe.getsockname()[1]
    secret, capability = secrets.token_hex(32), secrets.token_hex(24)
    assert MARIMO_PYTHON
    with (data / "server.log").open("wb") as log:
        process = subprocess.Popen(
            [MARIMO_PYTHON, "-I", "-X", "utf8", str(SERVER / "main.py")]
            + [str(port), "false", "60", str(BACKEND / "math"), "-"],
            cwd=data,
            env={
                "PATH": os.environ["PATH"],
                "HOME": str(data),
                "MPLBACKEND": "Agg",
                "LH_MARIMO_SECRET": secret,
                "LH_MARIMO_CAPABILITY": capability,
            },
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=log,
            start_new_session=True,
        )
    origin = f"http://127.0.0.2:{port}"
    client = httpx2.Client(timeout=30, trust_env=False)
    server = Server(process, origin, f"{origin}/r/{capability}", secret, data, client)
    deadline = time.monotonic() + 60
    while True:
        try:
            client.get(f"{server.base}/lh-api/health").raise_for_status()
            return server
        except httpx2.TransportError:
            if process.poll() is not None or time.monotonic() > deadline:
                stop_server(server)
                pytest.fail((data / "server.log").read_text())
            time.sleep(0.2)


def stop_server(server: Server, command: bytes = b"Q") -> int:
    assert server.process.stdin
    if server.process.poll() is None:
        server.process.stdin.write(command)
    server.process.stdin.close()
    server.client.close()
    try:
        return server.process.wait(timeout=15)
    finally:
        server.process.kill()


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Server]:
    running = start_server(tmp_path_factory.mktemp("marimo"))
    yield running
    assert stop_server(running) == 73, (running.data / "server.log").read_text()


@pytest.mark.slow
@needs_marimo
def test_health_proves_which_server_answered(server: Server) -> None:
    url = f"{server.base}/lh-api/health"
    public = server.client.get(url)
    private = server.client.get(url, headers={"X-LH-Secret": server.secret})

    assert public.json()["marimoVersion"] == "0.25.2"
    assert "numpy" in public.json()["packages"]
    expected = hashlib.sha256(server.secret.encode()).hexdigest()
    assert public.headers["X-LH-Instance"] == expected
    assert "validatorCount" not in public.json()
    assert "validatorCount" in private.json()


@pytest.mark.slow
@needs_marimo
def test_callers_without_the_capability_secret_or_origin_are_refused(
    server: Server,
) -> None:
    bare = server.client.get(f"{server.origin}/lh-api/health")
    foreign = server.post("validate", "x = 1", Origin="http://127.0.0.1:1")
    wrong = server.post("validate", "x = 1", **{"X-LH-Secret": "0" * 64})
    host = server.client.get(f"{server.base}/lh-api/health", headers={"Host": "x"})

    assert [bare.status_code, foreign.status_code, wrong.status_code] == [404, 403, 403]
    assert host.status_code == 400
    with pytest.raises(httpx2.ConnectError):
        server.client.get(server.base.replace("127.0.0.2", "127.0.0.1"))


@pytest.mark.slow
@needs_marimo
def test_a_working_lesson_passes_validation_and_its_slider_is_probed(
    server: Server,
) -> None:
    result = server.validate(PLAIN)

    assert result["ok"], result
    assert result["sliders"] == 1


@pytest.mark.slow
@needs_marimo
def test_a_failing_cell_reports_its_error_and_line(server: Server) -> None:
    result = server.validate("total = 1\nshare = total / 0\nshare\n")

    assert (result["ok"], result["stage"]) == (False, "runtime")
    assert "ZeroDivisionError" in result["error"]
    assert "At: share = total / 0" in result["error"]


@pytest.mark.slow
@needs_marimo
@pytest.mark.parametrize(
    ("code", "refusal"),
    [
        (
            "import urllib.request\nurllib.request.urlopen('http://example.com')",
            "network access is disabled",
        ),
        (
            "import socket\nsocket.create_connection(('127.0.0.1', 9))",
            "network access is disabled",
        ),
        (
            "import subprocess\nsubprocess.run(['true'])",
            "starting other processes is disabled",
        ),
    ],
)
def test_lesson_code_cannot_reach_the_network_or_start_processes(
    server: Server, code: str, refusal: str
) -> None:
    result = server.validate(f"{code}\nmo.md('done')\n")

    assert not result["ok"]
    assert refusal in result["error"]


@pytest.mark.slow
@needs_marimo
def test_a_notebook_page_uses_only_local_assets(server: Server) -> None:
    code = server.post("normalize", PLAIN).json()["code"]
    (server.data / "notebooks" / "demo.py").write_text(code, encoding="utf-8")

    page = server.client.get(f"{server.base}/nb/demo/?embed=true")

    assert page.status_code == 200, page.text
    assert "default-src 'none'" in page.headers["content-security-policy"]
    [localized] = (server.data / "_lh_marimo_assets").glob("index-*.js")
    assert b"cdn.jsdelivr.net/npm/mathjax-full" not in localized.read_bytes()
    asset = page.text.split('src="')[1].split('"')[0]
    assert "/lh-assets/marimo-" in asset
    assert server.client.get(httpx2.URL(page.url).join(asset)).status_code == 200
    log = (server.data / "server.log").read_text()
    assert "did not match" not in log and "unavailable" not in log


def end_session(server: Server, session: str, **headers: str) -> httpx2.Response:
    return server.client.post(
        f"{server.base}/lh-api/end-session/{session}",
        headers={"X-LH-Secret": server.secret, **headers},
    )


def with_open_page(server: Server, session: str, work: Any) -> Any:
    """Runs `work()` while a page holds a notebook session, then closes the page."""
    code = server.post("normalize", PLAIN).json()["code"]
    (server.data / "notebooks" / "ending.py").write_text(code, encoding="utf-8")
    assert server.client.get(f"{server.base}/nb/ending/?embed=true").status_code == 200

    async def run() -> Any:
        url = (
            f"{server.base.replace('http', 'ws', 1)}/nb/ending/ws?session_id={session}"
        )
        async with websockets.connect(url, origin=Origin(server.origin)):
            await asyncio.sleep(1)
            return await asyncio.to_thread(work)

    return asyncio.run(run())


@pytest.mark.slow
@needs_marimo
def test_a_notebook_let_go_ends_its_kernel_at_once_instead_of_after_the_reconnect_wait(
    server: Server,
) -> None:
    with_open_page(server, "gone-page", lambda: None)

    started = time.monotonic()
    first = end_session(server, "gone-page")
    again = end_session(server, "gone-page")

    assert first.json() == {"closed": True}
    assert time.monotonic() - started < 1
    assert again.json() == {"closed": False}


@pytest.mark.slow
@needs_marimo
def test_a_session_whose_page_is_still_open_is_left_running(server: Server) -> None:
    during = with_open_page(
        server, "busy-page", lambda: end_session(server, "busy-page")
    )

    assert during.json() == {"closed": False}
    assert end_session(server, "busy-page").json() == {"closed": True}


@pytest.mark.slow
@needs_marimo
def test_ending_a_session_needs_the_secret_and_a_plain_session_id(
    server: Server,
) -> None:
    wrong = end_session(server, "x", **{"X-LH-Secret": "0" * 64})
    odd = end_session(server, "a.b")

    assert [wrong.status_code, odd.status_code] == [403, 400]
    assert end_session(server, "never-seen").json() == {"closed": False}


@pytest.mark.slow
@needs_marimo
def test_losing_the_owner_stops_the_server(tmp_path: Path) -> None:
    server = start_server(tmp_path)

    assert server.process.stdin
    server.process.stdin.close()

    assert server.process.wait(timeout=15) == 1
    server.client.close()
