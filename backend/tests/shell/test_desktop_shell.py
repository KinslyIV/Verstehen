import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.tests.shell.process_support import stop_backend
from verstehen.desktop.links import navigation_for
from verstehen.desktop.pages import failure_page

ORIGIN = "http://127.0.0.1:28420"
PROBE = Path(__file__).with_name("desktop_probe.py")
FOLDER_PICKER_PROBE = Path(__file__).with_name("folder_picker_probe.py")
FILE_PICKER_PROBE = Path(__file__).with_name("file_picker_probe.py")
RENDERER_PROBE = Path(__file__).with_name("renderer_probe.py")
EARLY_PROBE = Path(__file__).with_name("early_probe.py")


@pytest.mark.parametrize(
    "url",
    [
        "https://auth.openai.com/oauth/authorize?client_id=x&state=y",
        "https://code.claude.com/docs/en/setup",
    ],
)
def test_the_two_allowed_links_open_outside_the_window(url: str):
    assert navigation_for(url, ORIGIN, is_main_frame=True) == "open-externally"


TOKEN = "ab12" * 16


@pytest.mark.parametrize(
    "url",
    [
        f"http://127.0.0.2:8123/n/{TOKEN}/",
        f"http://127.0.0.2:1/n/{TOKEN}/",
        f"http://127.0.0.2:65535/n/{'0' * 64}/",
    ],
)
def test_a_private_plugin_page_opens_outside_the_window(url: str):
    assert navigation_for(url, ORIGIN, is_main_frame=True) == "open-externally"


@pytest.mark.parametrize(
    "url",
    [
        f"http://127.0.0.1:8123/n/{TOKEN}/",
        f"http://localhost:8123/n/{TOKEN}/",
        f"http://127.0.0.2.evil.example:8123/n/{TOKEN}/",
        f"http://127.0.0.2:8123@evil.example/n/{TOKEN}/",
        f"http://user:pass@127.0.0.2:8123/n/{TOKEN}/",
        f"http://evil.example@127.0.0.2:8123/n/{TOKEN}/",
        f"http://127.0.0.2:8123\\@evil.example/n/{TOKEN}/",
        f"https://127.0.0.2:8123/n/{TOKEN}/",
        f"http://127.0.0.2/n/{TOKEN}/",
        f"http://127.0.0.2:0/n/{TOKEN}/",
        f"http://127.0.0.2:123456/n/{TOKEN}/",
        f"http://127.0.0.2:8123/n/{TOKEN}",
        f"http://127.0.0.2:8123/n/{TOKEN}/extra",
        f"http://127.0.0.2:8123/n/{TOKEN}/?x=1",
        f"http://127.0.0.2:8123/n/{TOKEN}/#x",
        f"http://127.0.0.2:8123/n/{TOKEN[:-1]}/",
        f"http://127.0.0.2:8123/n/{TOKEN}0/",
        f"http://127.0.0.2:8123/n/{TOKEN.upper()}/",
        f"http://127.0.0.2:8123/n/{'g' * 64}/",
        f"http://127.0.0.2:8123/r/{TOKEN}/",
        f"http://127.0.0.2:8123/x/../n/{TOKEN}/",
        f"http://127.0.0.2:8123/n/{TOKEN}/\n",
        f" http://127.0.0.2:8123/n/{TOKEN}/",
        f"http://127.0.0.2:8123/n/{TOKEN}/ http://evil.example/",
    ],
)
def test_only_the_exact_private_page_shape_is_ever_opened_outside_the_window(url: str):
    assert navigation_for(url, ORIGIN, is_main_frame=True) == "block"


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


def run_probe(
    script: Path,
    tmp_path: Path,
    spa_dir: Path,
    *args: str,
    timeout: float = 60,
    **extra_env: str,
) -> dict:
    (tmp_path / "saved").mkdir(exist_ok=True)
    env = {
        **os.environ,
        "PROBE_SAVE_DIR": str(tmp_path / "saved"),
        **extra_env,
        "VERSTEHEN_DATA_DIR": str(tmp_path / "data"),
        "VERSTEHEN_SPA_DIR": str(spa_dir),
        "QT_QPA_PLATFORM": "offscreen",
        "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --no-sandbox"
        + (
            " --use-fake-device-for-media-stream"
            if extra_env.get("PROBE_MICROPHONE")
            else ""
        ),
        # A closed window leaves its backend behind until it is idle this long.
        "VERSTEHEN_IDLE_MINUTES": "0.05",
    }
    try:
        done = subprocess.run(
            [sys.executable, str(script), *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    finally:
        stop_backend(tmp_path / "data")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


@pytest.mark.slow
def test_startup_uses_a_native_overlay_until_the_app_loads(tmp_path: Path):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text(
        "<body><main data-app-frame>app loaded</main></body>"
    )
    result = run_probe(PROBE, tmp_path, spa, "1", "app loaded")
    assert result["startup_url"] == ""
    assert result["startup_text"] == "Starting Verstehen…"
    assert result["startup_visible"] is True
    assert result["startup_covers_view"] is True
    assert result["startup_visible_during_load"] is True
    assert result["startup_removed"] is True
    assert result["page_background"] == "#191a1e"
    assert result["navigations"] == [result["origin"] + "/"]


@pytest.mark.slow
def test_the_outline_stays_until_the_app_draws_its_frame_and_keeps_its_theme(
    tmp_path: Path,
):
    draw = (
        "localStorage.setItem('mode-watcher-mode', 'light');"
        "setTimeout(() => document.body.innerHTML = '<main data-app-frame>', 1000);"
    )
    assert run_renderer_probe(tmp_path, "late-frame", draw) == {
        "kept_after_load": True,
        "framed_when_removed": True,
        "next_background": "#ffffff",
    }


@pytest.mark.slow
def test_the_outline_never_outlasts_a_page_without_the_apps_frame(tmp_path: Path):
    assert run_renderer_probe(tmp_path, "no-frame") == {
        "kept_after_load": True,
        "removed": True,
    }


def run_early_probe(tmp_path: Path, scenario: str) -> dict:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("<body data-app-frame>app</body>")
    return run_probe(EARLY_PROBE, tmp_path, spa, scenario)


@pytest.mark.slow
def test_a_window_closed_during_its_first_frame_starts_no_web_engine(tmp_path: Path):
    assert run_early_probe(tmp_path, "closed-while-painting") == {
        "code": 0,
        "engine_started": False,
        "attached": False,
    }


@pytest.mark.slow
def test_programs_opened_from_the_window_do_not_get_its_rendering_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("QT_WIDGETS_RHI", raising=False)
    assert run_early_probe(tmp_path, "child-environment") == {"rhi": "unset"}


@pytest.mark.slow
def test_a_backend_lost_before_the_first_page_is_a_failed_start(tmp_path: Path):
    result = run_early_probe(tmp_path, "lost-before-load")
    assert "couldn't start" in result["said"]
    assert result["attached"] is False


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
def test_the_backend_can_raise_and_close_the_window_but_not_over_unsaved_notes(
    tmp_path: Path,
):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text(
        "<body>notes<script>"
        "window.saveNotesForClose = () => window.resolved ? 'ready' : 'blocked';"
        "</script></body>"
    )
    result = run_probe(PROBE, tmp_path, spa, "1", "notes", PROBE_BACKEND_ASKS="1")
    assert result["close_answer"] is False
    assert result["kept_open"] is True
    assert result["minimized"] is False
    assert result["token_left"] is False


@pytest.mark.slow
def test_cancelling_a_backend_close_keeps_a_saving_window_open(tmp_path: Path):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text(
        "<body>notes<script>"
        "window.saveNotesForClose = () => window.saved ? 'ready' : 'saving';"
        "</script></body>"
    )
    result = run_probe(PROBE, tmp_path, spa, "1", "notes", PROBE_CANCEL_CLOSE="1")
    assert result["close_cancelled"] is True
    assert result["kept_open_after_save"] is True
    assert result["checking_notes"] is False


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
    assert result["server_modules_in_window"] == []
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


def run_renderer_probe(
    tmp_path: Path, scenario: str, script: str = "", timeout: float = 60
) -> dict:
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text(f"<body>app<script>{script}</script></body>")
    return run_probe(RENDERER_PROBE, tmp_path, spa, scenario, timeout=timeout)


@pytest.mark.slow
@pytest.mark.skipif(
    sys.platform != "linux", reason="counts renderer processes in /proc"
)
def test_marimo_frames_share_a_renderer_separate_from_html_demos(tmp_path: Path):
    assert run_renderer_probe(tmp_path, "isolation") == {
        "demo": 1,
        "notebooks": 2,
        "after_removal": 1,
    }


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
        "--renderer-process-limit=3 --renderer-process-limit=1",
        "--site-per-process",
        "--disable-features=SomeFeature",
        "--disable-features=SomeFeature,IsolateSandboxedIframes",
        "--disable-features=SomeFeature --disable-features=Other,SomeFeature",
        "--no-sandbox --js-flags=--trace-gc",
        '--no-sandbox --js-flags="--trace-gc --use-strict"',
    ],
)
def test_the_page_can_collect_garbage_and_keeps_other_chromium_flags(
    monkeypatch: pytest.MonkeyPatch,
    existing: str,
):
    import shlex

    from verstehen.desktop.launch import expose_page_gc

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
    assert "--renderer-process-limit=3" not in flags
    disabled = [f for f in flags if f.startswith("--disable-features=")]
    expected = [name for name in ("SomeFeature", "Other") if name in existing]
    expected.append("IsolateSandboxedIframes")
    assert disabled == ["--disable-features=" + ",".join(expected)]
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
        "--site-per-process",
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

    from verstehen.desktop.launch import (
        M_ARENA_MAX,
        M_MMAP_THRESHOLD,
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
    for key in (
        "MALLOC_ARENA_MAX",
        "MALLOC_TRIM_THRESHOLD_",
        "MALLOC_MMAP_THRESHOLD_",
        "GLIBC_TUNABLES",
    ):
        monkeypatch.delenv(key, raising=False)
    configure_heap_limits()
    expected = {
        "MALLOC_ARENA_MAX": "4",
        "MALLOC_TRIM_THRESHOLD_": "131072",
        "MALLOC_MMAP_THRESHOLD_": "16384",
    }
    for key, value in expected.items():
        assert os.environ.get(key) == (value if platform == "linux" else None)
    assert calls == (
        [(M_ARENA_MAX, 4), (M_TRIM_THRESHOLD, 131072), (M_MMAP_THRESHOLD, 16384)]
        if platform == "linux"
        else []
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
        assert os.environ.get("MALLOC_MMAP_THRESHOLD_") == "16384"
        assert calls == [(M_TRIM_THRESHOLD, 131072), (M_MMAP_THRESHOLD, 16384)]


@pytest.mark.slow
def test_a_dead_server_leaves_the_window_open_and_reload_restarts_it(tmp_path: Path):
    health = "fetch('/api/health').then(r => window.health = r.status);"
    # Three server starts in one run.
    result = run_renderer_probe(tmp_path, "server-dies", health, timeout=120)
    assert "The server stopped" in result["said"]
    assert result["restarted_by_itself"] is False
    assert "didn't restart" in result["said_after_failure"]
    assert "-missing" in result["said_after_failure"]
    assert result["starting_screen"] is True
    assert result["starting_screen_removed"] is True
    assert result["new_process"] is True
    assert result["same_url"] is True
    assert result["draft"] == "kept"
    assert result["health"] == 200
    assert result["server_left_after_idling"] is False


@pytest.mark.slow
def test_the_window_reconnects_to_a_backend_a_client_started(tmp_path: Path):
    health = "fetch('/api/health').then(r => window.health = r.status);"
    result = run_renderer_probe(tmp_path, "client-restarts", health, timeout=120)
    assert result == {
        "reconnected_to_the_clients": True,
        "same_url": True,
        "draft": "kept",
        "health": 200,
    }


@pytest.mark.slow
def test_the_desktop_can_request_microphone_permission_and_offer_live_audio(
    tmp_path: Path,
):
    spa = tmp_path / "spa"
    spa.mkdir()
    (spa / "index.html").write_text("""
        <body>Waiting for audio<script>
        window.refusedLinks = [];
        async function offer() {
            const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
            const pc = new RTCPeerConnection();
            pc.addTrack(stream.getAudioTracks()[0], stream);
            pc.createDataChannel('oai-events');
            const offer = await pc.createOffer();
            await pc.setLocalDescription(offer);
            stream.getTracks().forEach(track => track.stop());
            pc.close();
            document.body.innerText = offer.sdp.includes('m=audio') ? 'Audio ready' : 'Missing audio';
        }
        offer().catch(error => document.body.innerText = error.message);
        </script></body>
    """)
    result = run_probe(PROBE, tmp_path, spa, "0", "Audio ready", PROBE_MICROPHONE="1")
    assert result["requested_microphone"]
    assert result["text"] == "Audio ready"
