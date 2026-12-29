import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from verstehen.desktop import launch
from verstehen.desktop.links import navigation_for
from verstehen.desktop.pages import failure_page
from verstehen.desktop.server import DesktopServer, ServerStartupError

ORIGIN = "http://127.0.0.1:28420"
PROBE = Path(__file__).with_name("desktop_probe.py")
FOLDER_PICKER_PROBE = Path(__file__).with_name("folder_picker_probe.py")
FILE_PICKER_PROBE = Path(__file__).with_name("file_picker_probe.py")
RENDERER_PROBE = Path(__file__).with_name("renderer_probe.py")


@pytest.mark.parametrize(
    "url",
    [
        "https://auth.openai.com/oauth/authorize?client_id=x&state=y",
        "https://code.claude.com/docs/en/setup",
    ],
)
def test_the_two_allowed_links_open_outside_the_window(url: str):
    assert navigation_for(url, ORIGIN, is_main_frame=True) == "open-externally"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/",
        "https://auth.openai.com.evil.example/x",
        "http://auth.openai.com/x",
        "https://code.claude.com/docs/en/setup?x=1",
        "https://code.claude.com/docs/en/other",
        "file:///etc/passwd",
        "http://127.0.0.1:9999/",
        "http://127.0.0.1:28420.evil.example/",
        "javascript:alert(1)",
    ],
)
def test_every_other_navigation_leaves_nothing_loaded(url: str):
    assert navigation_for(url, ORIGIN, is_main_frame=True) == "block"


def test_the_window_stays_on_its_own_origin_and_frames_load_freely():
    assert navigation_for(ORIGIN + "/", ORIGIN, is_main_frame=True) == "load"
    assert navigation_for(ORIGIN + "/session/1", ORIGIN, is_main_frame=True) == "load"
    assert navigation_for("about:blank", None, is_main_frame=True) == "load"
    assert navigation_for("https://example.com/", ORIGIN, is_main_frame=False) == "load"
    assert navigation_for(ORIGIN + "/", None, is_main_frame=True) == "block"


def test_the_failure_page_says_what_happened():
    failure = failure_page("<boom>", Path("/data/logs/verstehen.log"))
    assert "Verstehen couldn't start" in failure
    assert "&lt;boom&gt;" in failure
    assert "/data/logs/verstehen.log" in failure


def test_a_server_that_cannot_start_reports_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(tmp_path / "missing"))
    server = DesktopServer(on_exit=lambda: None)
    with pytest.raises(ServerStartupError, match="missing"):
        server.start()
    server.stop()


def test_a_server_that_is_not_healthy_in_time_reports_the_wait(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(tmp_path))
    server = DesktopServer(on_exit=lambda: None)
    server.start()
    try:
        with pytest.raises(ServerStartupError, match="took longer than 0 seconds"):
            server.wait_until_healthy(timeout=0)
        server.wait_until_healthy()
    finally:
        server.stop()


def run_probe(
    script: Path, tmp_path: Path, spa_dir: Path, *args: str, **extra_env: str
) -> dict:
    (tmp_path / "saved").mkdir(exist_ok=True)
    env = {
        **os.environ,
        "PROBE_SAVE_DIR": str(tmp_path / "saved"),
        **extra_env,
        "VERSTEHEN_DATA_DIR": str(tmp_path / "data"),
        "VERSTEHEN_SPA_DIR": str(spa_dir),
        "QT_QPA_PLATFORM": "offscreen",
        "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --no-sandbox",
    }
    done = subprocess.run(
        [sys.executable, str(script), *args],
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


@pytest.mark.slow
def test_startup_uses_a_native_overlay_until_the_app_loads(tmp_path: Path):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body>app loaded</body>")
    result = run_probe(PROBE, tmp_path, spa, "1", "app loaded")
    assert result["startup_url"] == ""
    assert result["startup_text"] == "Starting Verstehen…"
    assert result["startup_visible"] is True
    assert result["startup_covers_view"] is True
    assert result["startup_visible_during_load"] is True
    assert result["startup_removed"] is True
    assert result["page_background"] == "#09090b"
    assert result["navigations"] == [result["origin"] + "/"]


@pytest.mark.slow
def test_desktop_close_waits_for_notes_and_stays_open_on_conflict(tmp_path: Path):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text(
        "<body>notes<script>"
        "let calls = 0;"
        "window.saveNotesForClose = () => window.resolved ? 'ready' : "
        "++calls === 1 ? 'saving' : 'blocked';"
        "</script></body>"
    )
    result = run_probe(PROBE, tmp_path, spa, "1", "notes", PROBE_NOTE_CONFLICT="1")
    assert result["kept_open"] is True


@pytest.mark.slow
def test_the_window_loads_the_app_with_the_token_cookie(tmp_path: Path):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text(
        "<body><p id=p>loading</p><script>"
        "window.refusedLinks = [];"
        "addEventListener('verstehen:link-refused', (e) => refusedLinks.push(e.detail));"
        "fetch('/api/health').then(r => r.status).then(s => "
        "document.body.innerText = 'health ' + s);"
        "window.open('https://code.claude.com/docs/en/setup', '_blank', 'noopener,noreferrer');"
        "window.open('https://example.com/', '_blank');"
        "function save(name, content) {"
        "  const url = URL.createObjectURL(new Blob([content], { type: 'text/html' }));"
        "  const link = document.createElement('a');"
        "  link.href = url; link.download = name; link.click(); URL.revokeObjectURL(url);"
        "}"
        "save('first-demo.html', '<p>first</p>');"
        "setTimeout(() => save('second-demo.html', '<p>second</p>'), 500);"
        "setTimeout(() => { location.href = 'https://example.com/' }, 500);"
        "</script></body>"
    )
    result = run_probe(PROBE, tmp_path, spa, "6", "health 200")
    assert result["backend_loaded_when_shown"] is False
    assert result["backend_loaded_after_start"] is True
    assert result["origin"].startswith("http://127.0.0.1:")
    assert result["text"] == "health 200"
    assert result["has_icon"] is True
    assert result["wheel_scroll_lines"] == 6
    assert result["cache_limit"] == 8 * 1024 * 1024
    assert result["unused_features"] == [False, False, False]
    assert result["can_copy"] is True
    assert result["can_paste"] is False
    assert result["opened"] == ["https://code.claude.com/docs/en/setup"]
    assert result["refused_links"] == ["https://example.com/"]
    assert result["url"] == result["origin"] + "/"
    assert result["asked"] == ["first-demo.html", "second-demo.html"]
    assert result["saved"] == {"first-demo.html": "<p>first</p>"}
    assert "devtools_url" not in result


@pytest.mark.slow
def test_f12_opens_devtools_only_when_enabled_and_they_close_with_the_window(
    tmp_path: Path,
):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body>app loaded</body>")
    result = run_probe(PROBE, tmp_path, spa, "6", "app loaded", VERSTEHEN_DEVTOOLS="1")
    assert result["devtools_before_f12"] is False
    assert result["devtools_shown"] is True
    assert result["devtools_url"].startswith("devtools://")
    assert result["devtools_detached_on_close"] is True
    assert result["devtools_reopened"] is True
    assert result["devtools_closed_with_window"] is True


@pytest.mark.slow
def test_the_window_shows_why_the_server_did_not_start(tmp_path: Path):
    result = run_probe(
        PROBE, tmp_path, tmp_path / "missing", "4", "Verstehen couldn't start"
    )
    assert "Verstehen couldn't start" in result["text"]
    assert "verstehen.log" in result["text"]
    assert result["startup_removed"] is True
    assert result["startup_removed_on_failure"] is True


@pytest.mark.slow
def test_the_window_shows_the_failure_when_the_data_dir_is_a_file(tmp_path: Path):
    (tmp_path / "data").write_text("not a directory")
    result = run_probe(
        PROBE, tmp_path, tmp_path / "spa", "4", "Verstehen couldn't start"
    )
    assert "Verstehen couldn't start" in result["text"]
    assert "data" in result["text"]


def test_stop_before_or_during_start_leaves_no_server_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(tmp_path))

    early = DesktopServer(on_exit=lambda: None)
    early.stop()
    early.start()
    early.wait_until_healthy()
    assert early._thread is None and early._listener is None and early.port == 0

    import verstehen.desktop.server as desktop_server

    racing = DesktopServer(on_exit=lambda: None)
    original_config = desktop_server.uvicorn_config

    def stop_during_start(
        settings,
        demo_runner=None,
        folder_picker=None,
        file_picker=None,
        note_picker=None,
    ):
        racing.stop()
        return original_config(
            settings, demo_runner, folder_picker, file_picker, note_picker
        )

    monkeypatch.setattr(desktop_server, "uvicorn_config", stop_during_start)
    racing.start()
    racing.wait_until_healthy()
    assert racing._thread is None and racing._listener is None and racing.port == 0


def test_two_servers_starting_together_both_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import verstehen.desktop.server as desktop_server

    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VERSTEHEN_SPA_DIR", str(tmp_path))
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        preferred = free.getsockname()[1]
    monkeypatch.setattr(launch, "PREFERRED_PORT", preferred)
    original_config = desktop_server.uvicorn_config
    first, second = (DesktopServer(on_exit=lambda: None) for _ in range(2))

    def start_the_second_meanwhile(*args):
        monkeypatch.setattr(desktop_server, "uvicorn_config", original_config)
        second.start()
        second.wait_until_healthy()
        return original_config(*args)

    monkeypatch.setattr(desktop_server, "uvicorn_config", start_the_second_meanwhile)
    try:
        first.start()
        first.wait_until_healthy()
        assert first.port == preferred
        assert second.port not in (0, preferred)
    finally:
        first.stop()
        second.stop()


def run_renderer_probe(tmp_path: Path, scenario: str, script: str = "") -> dict:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text(f"<body>app<script>{script}</script></body>")
    return run_probe(RENDERER_PROBE, tmp_path, spa, scenario)


@pytest.mark.slow
def test_a_dead_renderer_does_not_block_closing(tmp_path: Path):
    assert run_renderer_probe(tmp_path, "dead") == {"closed": True}


@pytest.mark.slow
def test_a_renderer_that_dies_during_a_save_does_not_block_closing(tmp_path: Path):
    saving = "window.saveNotesForClose = () => { window.asked = 1; return 'saving' };"
    assert run_renderer_probe(tmp_path, "dies-while-saving", saving) == {
        "kept_open_while_saving": True,
        "closed": True,
    }


@pytest.mark.slow
def test_a_hung_page_does_not_block_closing_forever(tmp_path: Path):
    hung = "window.saveNotesForClose = () => { for (;;) {} };"
    result = run_renderer_probe(tmp_path, "timed-close", hung)
    assert result["seconds"] >= 1


@pytest.mark.slow
def test_a_save_longer_than_the_silence_limit_is_not_cut_off(tmp_path: Path):
    slow = (
        "let until; window.saveNotesForClose = () => "
        "Date.now() < (until ??= Date.now() + 3000) ? 'saving' : 'ready';"
    )
    result = run_renderer_probe(tmp_path, "timed-close", slow)
    assert result["seconds"] >= 3


@pytest.mark.slow
def test_a_dead_page_says_so_reloads_in_place_and_quits_on_sigterm(tmp_path: Path):
    health = "fetch('/api/health').then(r => window.health = r.status);"
    result = run_renderer_probe(tmp_path, "reload-then-sigterm", health)
    assert "The page stopped working" in result["said"]
    assert result["same_url"] is True
    assert result["draft"] == "kept"
    assert result["health"] == 200
    assert result["exit_code"] == 0


@pytest.mark.slow
def test_quit_on_signals_exits_when_sigterm_arrives_before_exec():
    code = """
import os
import signal
import sys

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from verstehen.desktop.shell import quit_on_signals

app = QApplication(sys.argv)
quit_on_signals(app)
os.kill(os.getpid(), signal.SIGTERM)
QTimer.singleShot(5000, lambda: app.exit(2))
raise SystemExit(app.exec())
"""
    done = subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr


@pytest.mark.slow
def test_desktop_folder_picker_runs_on_qt_thread_and_cancels_on_abort(tmp_path: Path):
    done = subprocess.run(
        [sys.executable, str(FOLDER_PICKER_PROBE)],
        env={
            **os.environ,
            "VERSTEHEN_DATA_DIR": str(tmp_path / "data"),
            "QT_QPA_PLATFORM": "offscreen",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.splitlines()[-1])
    assert result == {
        "first": "/tmp/chosen-project",
        "second": None,
        "concurrent": ["/tmp/concurrent-a", "/tmp/concurrent-b"],
        "overlapped": False,
        "inflight_cancelled": True,
        "post_abort_cancelled": True,
        "calls": [
            {
                "on_qt_thread": True,
                "parent_matches": True,
                "start_dir_is_home": True,
            }
        ]
        * 5,
    }


@pytest.mark.slow
def test_desktop_file_picker_returns_paths_and_empty_list_on_cancel(tmp_path: Path):
    done = subprocess.run(
        [sys.executable, str(FILE_PICKER_PROBE)],
        env={
            **os.environ,
            "VERSTEHEN_DATA_DIR": str(tmp_path / "data"),
            "QT_QPA_PLATFORM": "offscreen",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.splitlines()[-1]) == {
        "chosen": ["/tmp/a.pdf", "/tmp/b.md"],
        "cancelled": [],
        "on_qt_thread": True,
        "parent_matches": True,
        "start_dir_is_home": True,
        "post_abort_cancelled": True,
    }


@pytest.mark.parametrize(
    "existing",
    [
        "",
        "--no-sandbox",
        "--no-sandbox --renderer-process-limit=1",
        "--no-sandbox --js-flags=--trace-gc",
        '--no-sandbox --js-flags="--trace-gc --use-strict"',
    ],
)
def test_the_page_can_collect_garbage_and_keeps_other_chromium_flags(
    monkeypatch: pytest.MonkeyPatch,
    existing: str,
):
    import shlex

    from verstehen.desktop.shell import expose_page_gc

    monkeypatch.setenv("QTWEBENGINE_CHROMIUM_FLAGS", existing)
    expose_page_gc()
    first = os.environ["QTWEBENGINE_CHROMIUM_FLAGS"]
    expose_page_gc()
    assert os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] == first
    flags = shlex.split(first)
    if "--no-sandbox" in existing:
        assert "--no-sandbox" in flags
    assert "--disable-gpu" not in flags
    assert "--single-process" not in flags
    js_flags = [f for f in flags if f.startswith("--js-flags=")]
    assert len(js_flags) == 1
    assert js_flags[0].endswith("--expose-gc")
    assert "--optimize-for-size" not in js_flags[0]
    if "--trace-gc" in existing:
        assert "--trace-gc" in js_flags[0]
    if "--use-strict" in existing:
        assert "--use-strict" in js_flags[0]
    for flag in (
        "--disable-back-forward-cache",
        "--renderer-process-limit=1",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-extensions",
        "--disable-sync",
    ):
        assert flags.count(flag) == 1


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_heap_defaults_are_linux_only_and_preserve_overrides(monkeypatch, platform):
    import ctypes

    from verstehen.desktop.shell import (
        M_ARENA_MAX,
        M_TRIM_THRESHOLD,
        configure_heap_limits,
    )

    calls: list[tuple[int, int]] = []

    class FakeLibc:
        class mallopt:
            argtypes: list[object] = []
            restype: object = None

            def __new__(cls, option: int, value: int) -> int:
                calls.append((option, value))
                return 1

    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setattr(ctypes, "CDLL", lambda name: FakeLibc())
    for key in ("MALLOC_ARENA_MAX", "MALLOC_TRIM_THRESHOLD_", "GLIBC_TUNABLES"):
        monkeypatch.delenv(key, raising=False)
    configure_heap_limits()
    expected = {"MALLOC_ARENA_MAX": "4", "MALLOC_TRIM_THRESHOLD_": "131072"}
    for key, value in expected.items():
        assert os.environ.get(key) == (value if platform == "linux" else None)
    assert calls == (
        [(M_ARENA_MAX, 4), (M_TRIM_THRESHOLD, 131072)] if platform == "linux" else []
    )
    calls.clear()
    for key in expected:
        monkeypatch.setenv(key, "custom")
    configure_heap_limits()
    assert all(os.environ[key] == "custom" for key in expected)
    assert calls == []
    if platform == "linux":
        for key in expected:
            monkeypatch.delenv(key, raising=False)
        monkeypatch.setenv("GLIBC_TUNABLES", "glibc.malloc.arena_max=1")
        configure_heap_limits()
        assert os.environ.get("MALLOC_ARENA_MAX") is None
        assert os.environ.get("MALLOC_TRIM_THRESHOLD_") == "131072"
        assert calls == [(M_TRIM_THRESHOLD, 131072)]
