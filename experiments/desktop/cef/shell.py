"""Single-window CEF experiment backed by the split desktop server."""

import json
import logging
import os
import shlex
import signal
import sys
import tempfile
import threading
import time
import webbrowser
from concurrent.futures import Future
from pathlib import Path

from cefpython3 import cefpython as cef
from x11 import resize_window

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "backend/src"))

from verstehen.config import TOKEN_COOKIE  # noqa: E402
from verstehen.desktop.launch import ServerStartupError  # noqa: E402
from verstehen.desktop.links import navigation_for  # noqa: E402
from verstehen.desktop.split.host import ShellHost  # noqa: E402
from verstehen.desktop.split.process import BackendProcess  # noqa: E402

WINDOW_SIZE = (1280, 800)
COOKIE_TIMEOUT = 5
NOTES_TIMEOUT = 5
SAME_SITE_STRICT = 3
UNAVAILABLE = "not available in the CEF trial"


class Unavailable:
    async def __call__(self, *_args):
        raise RuntimeError(UNAVAILABLE)

    open = create = show_folder = __call__


def trial_data_dir():
    script = os.environ.get("VERSTEHEN_FAKE_MODEL_SCRIPT")
    if not script or not Path(script).is_file():
        raise ValueError("The CEF trial requires VERSTEHEN_FAKE_MODEL_SCRIPT")
    fixture = Path(script).resolve()
    raw = os.environ.get("VERSTEHEN_DATA_DIR")
    if not raw:
        raise ValueError("Set VERSTEHEN_DATA_DIR to a temporary directory")
    directory = Path(raw).resolve()
    if directory.is_relative_to(
        Path("~/.local/share/verstehen").expanduser().resolve()
    ):
        raise ValueError("The CEF trial requires a temporary profile")
    temp_roots = {Path(tempfile.gettempdir()).resolve(), Path("/tmp")}
    if not any(
        directory != root and directory.is_relative_to(root) for root in temp_roots
    ):
        raise ValueError(
            "Set VERSTEHEN_DATA_DIR to a directory under the system temp root"
        )
    if not fixture.is_relative_to(ROOT) and not fixture.is_relative_to(
        directory.parent
    ):
        raise ValueError(
            "Use a checkout fixture or a script in the temporary benchmark workspace"
        )
    os.environ["VERSTEHEN_DATA_DIR"] = str(directory)
    return directory


def debugging_port():
    value = os.environ.get("QTWEBENGINE_REMOTE_DEBUGGING")
    if not value:
        return -1
    if (port := int(value.removeprefix("127.0.0.1:"))) not in range(1024, 65536):
        raise ValueError(
            "QTWEBENGINE_REMOTE_DEBUGGING must specify a port from 1024 to 65535"
        )
    return port


def chromium_switches():
    switches = {
        "no-sandbox": "",
        "ozone-platform": "x11",
        "disk-cache-size": str(8 * 1024 * 1024),
        "disable-back-forward-cache": "",
        "renderer-process-limit": "1",
        "disable-background-networking": "",
        "disable-component-update": "",
        "disable-extensions": "",
        "disable-sync": "",
    }
    js_flags = ["--expose-gc"]
    for flag in shlex.split(os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")):
        name, _, value = flag.removeprefix("--").partition("=")
        if name == "js-flags":
            js_flags.extend(value.replace(",", " ").split())
        elif flag.startswith("--") and not name.startswith("remote-debugging-"):
            switches.setdefault(name, value)
    switches["js-flags"] = ",".join(dict.fromkeys(js_flags))
    return switches


class Window:
    def __init__(self, browser, backend, startup, stopping, backend_exited):
        self.browser = browser
        self.origin = f"http://127.0.0.1:{backend.port}"
        self.token = backend.token
        self.startup = startup
        self.stopping = stopping
        self.backend_exited = backend_exited
        self.cookie_confirmed = False
        self.loaded = False
        self.closing = False
        self.may_close = False
        self.failure = None
        self.cookie_deadline = time.monotonic() + COOKIE_TIMEOUT
        self.notes_deadline = 0

        for callback in ("OnBeforeBrowse", "OnBeforePopup", "DoClose", "OnBeforeClose"):
            browser.SetClientCallback(callback, getattr(self, callback))
        bindings = cef.JavascriptBindings()
        bindings.SetFunction("cefNotesStatus", self.notes_status)
        browser.SetJavascriptBindings(bindings)

    def start(self):
        manager = cef.CookieManager.GetGlobalManager()
        cookie = cef.Cookie()
        cookie.SetName(TOKEN_COOKIE)
        cookie.SetValue(self.token)
        cookie.SetPath("/")
        cookie.SetHttpOnly(True)
        cookie.SetSameSite(SAME_SITE_STRICT)
        manager.SetCookie(self.origin, cookie)
        self.confirm_cookie(manager)
        cef.PostTask(cef.TID_UI, self.heartbeat)

    def confirm_cookie(self, manager):
        if self.cookie_confirmed or self.closing:
            return
        if time.monotonic() >= self.cookie_deadline:
            self.failure = "CEF did not confirm the desktop token cookie"
            self.begin_close()
            return
        manager.VisitUrlCookies(self.origin, True, self)
        cef.PostDelayedTask(cef.TID_UI, 50, self.confirm_cookie, manager)

    def Visit(self, cookie, **_):
        if (
            not self.cookie_confirmed
            and not self.closing
            and (
                cookie.GetName() == TOKEN_COOKIE
                and cookie.GetValue() == self.token
                and cookie.GetHttpOnly()
                and cookie.GetSameSite() == SAME_SITE_STRICT
            )
        ):
            self.cookie_confirmed = True
        return not self.cookie_confirmed

    def OnBeforeBrowse(self, frame, request, **_):
        url = request.GetUrl()
        action = navigation_for(url, self.origin, is_main_frame=frame.IsMain())
        if action == "open-externally":
            cef.PostTask(cef.TID_UI, webbrowser.open, url)
        return action != "load"

    def OnBeforePopup(self, target_url, **_):
        if navigation_for(target_url, None, is_main_frame=True) == "open-externally":
            cef.PostTask(cef.TID_UI, webbrowser.open, target_url)
        else:
            self.browser.ExecuteJavascript(
                "window.dispatchEvent(new CustomEvent('verstehen:link-refused', "
                f"{{detail: {json.dumps(target_url)}}}))"
            )
        return True

    def heartbeat(self):
        if self.startup.done() and (error := self.startup.exception()):
            self.failure = str(error)
        elif self.backend_exited.is_set() and not self.stopping.is_set():
            self.failure = "The split backend exited"
        if self.stopping.is_set() or self.failure:
            self.begin_close()
        elif not self.closing:
            if not self.loaded and self.cookie_confirmed and self.startup.done():
                self.loaded = True
                self.browser.LoadUrl(self.origin + "/")
            cef.PostDelayedTask(cef.TID_UI, 50, self.heartbeat)

    def DoClose(self, **_):
        if self.may_close:
            return False
        cef.PostTask(cef.TID_UI, self.begin_close)
        return True

    def begin_close(self):
        if self.closing:
            return
        self.closing = True
        if not self.loaded:
            self.finish_close()
            return
        self.notes_deadline = time.monotonic() + NOTES_TIMEOUT
        cef.PostDelayedTask(cef.TID_UI, NOTES_TIMEOUT * 1000, self.finish_close)
        self.check_notes()

    def check_notes(self):
        if not self.may_close:
            self.browser.ExecuteJavascript(
                "(() => { let status = 'failed'; "
                "try { status = window.saveNotesForClose?.() ?? 'ready'; } "
                "finally { window.cefNotesStatus(status); } })()"
            )

    def notes_status(self, status):
        if not self.closing or self.may_close:
            return
        if status == "ready":
            self.finish_close()
        elif time.monotonic() < self.notes_deadline:
            cef.PostDelayedTask(cef.TID_UI, 50, self.check_notes)

    def finish_close(self):
        if not self.may_close:
            self.may_close = True
            self.browser.CloseBrowser(True)

    def OnBeforeClose(self, **_):
        cef.QuitMessageLoop()


def run_window(directory, backend, startup, stopping, backend_exited, debug_port):
    settings = {
        "root_cache_path": str(directory / "cef"),
        "cache_path": str(directory / "cef"),
        "log_file": str(directory / "cef.log"),
        "remote_debugging_port": debug_port,
        "command_line_args_disabled": True,
        "downloads_enabled": False,
        "context_menu": {"external_browser": False, "devtools": False},
    }
    on_term = signal.getsignal(signal.SIGTERM)
    on_interrupt = signal.getsignal(signal.SIGINT)
    cef.Initialize(settings=settings, switches=chromium_switches())
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_interrupt)
    try:
        browser = cef.CreateBrowserSync(
            url="",
            window_title="Verstehen",
            settings={
                "javascript_access_clipboard_disallowed": False,
                "dom_paste_disabled": True,
            },
        )
        if browser is None:
            raise RuntimeError("CEF did not create its native browser window")
        window = Window(browser, backend, startup, stopping, backend_exited)
        try:
            handle = browser.GetWindowHandle()
            resize_window(handle, *WINDOW_SIZE)
            print(f"CEF X11 window={handle:#x}", flush=True)
            window.start()
        except Exception:
            logging.exception("Could not start the CEF window")
            window.failure = "Could not start the CEF window"
            window.begin_close()
        cef.MessageLoop()
        if window.failure:
            raise RuntimeError(window.failure)
    finally:
        cef.Shutdown()


def main():
    directory = trial_data_dir()
    debug_port = debugging_port()
    backend_python = ROOT / "backend/.venv/bin/python"
    if not backend_python.is_file():
        raise ValueError(
            "Set up the backend venv with uv sync --project backend --locked"
        )

    stopping = threading.Event()
    backend_exited = threading.Event()

    def stop(*_):
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    unavailable = Unavailable()
    host = ShellHost(unavailable, unavailable, unavailable, unavailable)
    backend = BackendProcess(
        host,
        backend_exited.set,
        (str(backend_python), "-m", "verstehen.desktop.split.backend"),
    )
    os.environ.setdefault("VERSTEHEN_DESKTOP_PORT", "29420")
    startup = Future()

    def wait_for_backend():
        try:
            backend.wait_until_healthy()
        except ServerStartupError as error:
            startup.set_exception(error)
        else:
            startup.set_result(None)

    try:
        backend.start()
        threading.Thread(target=wait_for_backend, daemon=True).start()
        run_window(directory, backend, startup, stopping, backend_exited, debug_port)
    finally:
        host.stop_serving()
        backend.stop()


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ServerStartupError, ValueError) as error:
        sys.exit(f"Verstehen CEF: {error}")
