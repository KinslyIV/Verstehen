import asyncio
import base64
import io
import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import sync_playwright

from verstehen.jobs.workers import headless
from verstehen.jobs.workers.headless import (
    demo_frame_document,
    run_demo,
    scheme_allowed,
)

PROBE = Path(__file__).with_name("desktop_demo_probe.py")
CANCEL_PROBE = Path(__file__).with_name("desktop_demo_cancel_probe.py")
FIXTURES = json.loads(
    (Path(__file__).parents[1] / "fixtures/workers/demo_runs.json").read_text("utf-8")
)
IDS = [fixture["name"] for fixture in FIXTURES]
FRAME_FIXTURES = json.loads(
    (Path(__file__).parents[1] / "fixtures/workers/demo_frame_runs.json").read_text(
        "utf-8"
    )
)
FRAME_IDS = [fixture["name"] for fixture in FRAME_FIXTURES]
PLAYWRIGHT_REASON = "net::ERR_NAME_NOT_RESOLVED"
DESKTOP_REASON = "net::ERR_FAILED"
DESKTOP_ENVIRONMENT = {
    **os.environ,
    "QT_QPA_PLATFORM": "offscreen",
    "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --no-sandbox",
}


STATUS_BY_PATH = {"/missing": 404, "/broken": 500}


class StatusHandler(BaseHTTPRequestHandler):
    """Answers every GET with the status its path names, or 200, and allows any page origin."""

    def do_GET(self) -> None:
        self.send_response(STATUS_BY_PATH.get(self.path, 200))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture(scope="module")
def server() -> Iterator[str]:
    """The base URL of a local server that fixtures reach as {server}."""
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), StatusHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}"
    httpd.shutdown()
    httpd.server_close()


def demo_html(fixture: dict, server: str) -> str:
    """The fixture's document, padded with a comment to pass setHtml's 2 MB limit when asked."""
    padding = fixture.get("padding", 0)
    html = fixture["html"] + (f"<!--{'x' * padding}-->" if padding else "")
    return html.replace("{server}", server)


def unordered(result: dict) -> dict:
    """The lists of a result sorted: the browser reports failures as they arrive, in no fixed order."""
    lists = ("console_errors", "page_errors", "failed_request_urls")
    return {**result, **{name: sorted(result[name]) for name in lists}}


def expected(fixture: dict, reason: str, server: str) -> dict:
    """The fixture's result with the runner's wording of a network failure and the server filled in."""
    text = json.dumps(fixture["expect"])
    return unordered(
        json.loads(text.replace("{reason}", reason).replace("{server}", server))
    )


def summarize(result: dict) -> dict:
    """A result as the fixtures state it: failed requests by URL, since browsers word the reason differently."""
    return unordered(
        {
            "console_errors": result["console_errors"],
            "page_errors": result["page_errors"],
            "failed_request_urls": [
                failed.rsplit(" (", 1)[0] for failed in result["failed_requests"]
            ],
            "probe_result": result["probe_result"],
            "probed": result["probed"],
        }
    )


def probe_desktop(
    server: str, fixtures: list[dict], *arguments: str
) -> dict[str, dict]:
    done = subprocess.run(
        [sys.executable, str(PROBE), *arguments],
        input=json.dumps(
            [
                {
                    "name": f["name"],
                    "html": demo_html(f, server),
                    "probe": f["probe"],
                }
                for f in fixtures
            ]
        ),
        env=DESKTOP_ENVIRONMENT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


def frame_verdict(result: dict) -> tuple[bool, str]:
    """Whether a sandboxed check passed, and every error it gave as one text."""
    errors = (
        result["console_errors"] + result["page_errors"] + result["failed_requests"]
    )
    return not errors, "\n".join(errors)


def assert_framed_verdict(fixture: dict, result: dict) -> None:
    ok, errors = frame_verdict(result)
    assert ok is fixture["ok"], errors
    for needle in fixture["needles"]:
        assert needle in errors
    assert result["probe_result"] == fixture.get("probe_result")
    if shot := fixture.get("screenshot"):
        assert_screenshot(shot, result)
    else:
        assert result["screenshot"] is None


def assert_screenshot(expected: dict, result: dict) -> None:
    image = Image.open(io.BytesIO(base64.b64decode(result["screenshot"])))
    assert image.format == "PNG"
    assert image.size == (1280, expected["height"])
    assert result["screenshot_cut"] is expected["cut"]
    if "pixel" in expected:
        x, y, colour = expected["pixel"]
        pixel = image.convert("RGB").getpixel((x, y))
        assert pixel == pytest.approx(colour, abs=3)


def framed_demo(fixture: dict) -> dict:
    """The fixture as the desktop probe script reads it."""
    return {
        "name": fixture["name"],
        "html": demo_frame_document(fixture["html"]),
        "probe": fixture.get("probe"),
        "sandboxed": True,
        "screenshot": "screenshot" in fixture,
    }


@pytest.fixture(scope="module")
def desktop_results(server: str) -> dict[str, dict]:
    return probe_desktop(server, FIXTURES)


@pytest.mark.slow
@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_playwright_runner_gives_the_fixture_result(fixture: dict, server: str):
    with sync_playwright() as playwright:
        executable = playwright.chromium.executable_path
    result = asyncio.run(
        run_demo(demo_html(fixture, server), executable, fixture["probe"])
    )
    assert summarize(result.model_dump()) == expected(
        fixture, PLAYWRIGHT_REASON, server
    )


@pytest.mark.slow
@pytest.mark.parametrize("fixture", FIXTURES, ids=IDS)
def test_desktop_runner_gives_the_fixture_result(
    fixture: dict, desktop_results: dict[str, dict], server: str
):
    assert summarize(desktop_results[fixture["name"]]) == expected(
        fixture, DESKTOP_REASON, server
    )


@pytest.mark.slow
@pytest.mark.parametrize("fixture", FRAME_FIXTURES, ids=FRAME_IDS)
def test_playwright_checks_a_code_demo_inside_the_sandboxed_frame(fixture: dict):
    with sync_playwright() as playwright:
        executable = playwright.chromium.executable_path
    result = asyncio.run(
        run_demo(
            demo_frame_document(fixture["html"]),
            executable,
            fixture.get("probe"),
            True,
            "screenshot" in fixture,
        )
    )
    assert_framed_verdict(fixture, result.model_dump())


@pytest.fixture(scope="module")
def desktop_frame_results() -> dict[str, dict]:
    done = subprocess.run(
        [sys.executable, str(PROBE)],
        input=json.dumps([framed_demo(f) for f in FRAME_FIXTURES]),
        env=DESKTOP_ENVIRONMENT,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


@pytest.mark.slow
@pytest.mark.parametrize("fixture", FRAME_FIXTURES, ids=FRAME_IDS)
def test_the_desktop_runner_checks_a_code_demo_inside_the_sandboxed_frame(
    fixture: dict, desktop_frame_results: dict[str, dict]
):
    assert_framed_verdict(fixture, desktop_frame_results[fixture["name"]])


@pytest.mark.slow
def test_a_check_asked_for_over_the_server_channel_gives_the_same_result(server: str):
    fixture = next(f for f in FIXTURES if f["probe"])
    results = probe_desktop(server, [fixture], "--channel")
    assert summarize(results[fixture["name"]]) == expected(
        fixture, DESKTOP_REASON, server
    )


@pytest.mark.slow
def test_a_screenshot_crosses_the_server_channel():
    fixture = next(
        f for f in FRAME_FIXTURES if f["name"] == "a probe that moves a slider"
    )
    done = subprocess.run(
        [sys.executable, str(PROBE), "--channel"],
        input=json.dumps([framed_demo(fixture)]),
        env=DESKTOP_ENVIRONMENT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    results = json.loads(done.stdout.splitlines()[-1])
    assert_framed_verdict(fixture, results[fixture["name"]])


@pytest.mark.slow
def test_a_sandboxed_probe_that_never_answers_fails_and_is_still_photographed(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(headless, "LOAD_TIMEOUT_SECONDS", 3)
    with sync_playwright() as playwright:
        executable = playwright.chromium.executable_path
    result = asyncio.run(
        run_demo(
            demo_frame_document("<p>x</p>"),
            executable,
            "new Promise(() => {})",
            True,
            True,
        )
    )
    assert result.page_errors == ["probe failed: the probe did not finish"]
    assert result.screenshot


@pytest.mark.slow
def test_cancelling_or_closing_leaves_no_running_check_and_no_page():
    done = subprocess.run(
        [sys.executable, str(CANCEL_PROBE)],
        env=DESKTOP_ENVIRONMENT,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    gone = {
        "was_running": True,
        "stopped": True,
        "checks_left": 0,
        "page_alive": False,
        "profile_alive": False,
    }
    assert json.loads(done.stdout.splitlines()[-1]) == {
        "cancelled": gone,
        "app_closed": gone,
    }


@pytest.mark.parametrize(
    ("url", "allowed"),
    [
        ("https://example.com/x.png", True),
        ("data:text/plain,hi", True),
        ("http://example.com:8080/", True),
        ("blob:null/1", True),
        ("about:blank", True),
        ("ftp://example.com/x", False),
        ("file:///etc/passwd", False),
    ],
)
def test_a_demo_may_load_only_allowed_schemes(url: str, allowed: bool):
    assert scheme_allowed(url) is allowed


@pytest.mark.slow
def test_concurrent_desktop_checks_keep_documents_and_failures_separate(tmp_path):
    demos = [
        {
            "name": "first",
            "html": "<p>first</p><img src='file:///blocked-first'>",
            "probe": "document.querySelector('p').textContent",
        },
        {
            "name": "second",
            "html": "<p>second</p>",
            "probe": "document.querySelector('p').textContent",
        },
    ]
    done = subprocess.run(
        [sys.executable, str(PROBE), "--concurrent"],
        input=json.dumps(demos),
        env={**DESKTOP_ENVIRONMENT, "VERSTEHEN_DATA_DIR": str(tmp_path)},
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    results = json.loads(done.stdout.splitlines()[-1])
    assert results["first"]["probe_result"] == "first"
    assert results["second"]["probe_result"] == "second"
    assert len(results["first"]["failed_requests"]) == 1
    assert results["second"]["failed_requests"] == []
    assert results["second"]["console_errors"] == []
