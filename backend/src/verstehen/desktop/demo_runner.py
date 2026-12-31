import asyncio
import base64
import contextlib
import json
import re
import sys
import threading
from collections import Counter
from collections.abc import Awaitable, Callable
from typing import Any, Literal

from PySide6.QtCore import (
    QBuffer,
    QCoreApplication,
    QEvent,
    QIODevice,
    QMetaObject,
    QObject,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineScript,
    QWebEngineSettings,
    QWebEngineUrlRequestInfo,
    QWebEngineUrlRequestInterceptor,
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineUrlSchemeHandler,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication

from verstehen.jobs.workers.headless import (
    DEMO_HEIGHT,
    LOAD_TIMEOUT_SECONDS,
    PROBE_TIMED_OUT,
    SCREENSHOT_MAX_HEIGHT,
    SCREENSHOT_SETTLE_SECONDS,
    SCREENSHOT_TIMEOUT_SECONDS,
    SETTLE_SECONDS,
    VIEWPORT_HEIGHT,
    VIEWPORT_WIDTH,
    DemoRunResult,
    sandboxed_host_page,
    scheme_allowed,
    screenshot_height,
)

SCHEME = b"verstehen-demo"
DEMO_URL = QUrl("verstehen-demo:page")
FAILED_RESOURCE_MARK = "verstehen-failed-resource:"
FAILED_REQUEST_MARK = "verstehen-failed-request:"
HTTP_ERROR_MARK = "verstehen-http-error:"
FAILED_REQUEST_REASON = "net::ERR_FAILED"
PROBE_POLL_MILLISECONDS = 50
VIEWPORT_SIZE = QSize(VIEWPORT_WIDTH, VIEWPORT_HEIGHT)
UNCAUGHT_PREFIX = re.compile(r"Uncaught (?:\(in promise\) )?(?:[A-Za-z]*Error: )?")

REPORT_FAILED_RESOURCES = f"""
(() => {{
  const log = console.debug.bind(console);
  const report = (mark, url) => {{
    try {{
      log(mark + new URL(url, document.baseURI).href);
    }} catch {{}}
  }};
  window.addEventListener('error', (event) => {{
    const url = event.target && (event.target.currentSrc || event.target.src || event.target.href);
    if (url) log({FAILED_RESOURCE_MARK!r} + url);
  }}, true);
  const reportStatus = (response) => {{
    if (response.status >= 400) {{
      log({HTTP_ERROR_MARK!r} + 'Failed to load resource: the server responded with a status of '
        + response.status + ' (' + response.statusText + ')');
    }}
    return response;
  }};
  const nativeFetch = window.fetch;
  window.fetch = function (input, init) {{
    let request;
    try {{
      request = new Request(input, init);
    }} catch {{
      return nativeFetch.call(this, input, init);
    }}
    return nativeFetch.call(this, request).then(reportStatus, (error) => {{
      if (error instanceof TypeError) report({FAILED_REQUEST_MARK!r}, request.url);
      throw error;
    }});
  }};
  const requestUrls = new WeakMap();
  const nativeOpen = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function (method, url) {{
    const opened = nativeOpen.apply(this, arguments);
    if (!requestUrls.has(this)) {{
      this.addEventListener('error', () => report({FAILED_REQUEST_MARK!r}, requestUrls.get(this)));
      this.addEventListener('load', () => reportStatus(this));
    }}
    requestUrls.set(this, url);
    return opened;
  }};
  const nativeSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.send = function () {{
    try {{
      return nativeSend.apply(this, arguments);
    }} catch (error) {{
      if (error.name === 'NetworkError') report({FAILED_REQUEST_MARK!r}, requestUrls.get(this));
      throw error;
    }}
  }};
}})();
"""

RUN_PROBE = """
window.__verstehenProbe = undefined;
(async () => {{
  const probed = {probed};
  const value = await (typeof probed === 'function' ? probed() : probed);
  return JSON.stringify(value, (key, item) => typeof item === 'bigint' ? Number(item) : item) ?? null;
}})().then(
  (value) => {{ window.__verstehenProbe = {{ value }}; }},
  (error) => {{ window.__verstehenProbe = {{ error: String(error) }}; }}
);
"""

# Compiles without running, in the host page, which unlike the demo's frame has no CSP.
CHECK_SYNTAX = """
(() => {{ try {{ new Function({script}); return ''; }} catch (error) {{ return String(error); }} }})()
"""


def register_demo_scheme() -> None:
    """Register the demo page scheme; Qt requires this before the QApplication exists."""
    scheme = QWebEngineUrlScheme(SCHEME)
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Path)
    scheme.setFlags(QWebEngineUrlScheme.Flag.NoAccessAllowed)
    QWebEngineUrlScheme.registerScheme(scheme)


class DemoPageHandler(QWebEngineUrlSchemeHandler):
    """Serves one demo document, which has no size limit unlike setHtml."""

    def __init__(self, html: str, parent: QObject) -> None:
        super().__init__(parent)
        self._html = html.encode()

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:
        if job.requestUrl() != DEMO_URL:
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return
        body = QBuffer(job)
        body.setData(self._html)
        body.open(QIODevice.OpenModeFlag.ReadOnly)
        job.reply(b"text/html; charset=utf-8", body)


class RequestGuard(QWebEngineUrlRequestInterceptor):
    """Blocks every request whose scheme the demo check does not allow and reports it as failed."""

    def __init__(self, result: DemoRunResult, parent: QObject) -> None:
        super().__init__(parent)
        self._result = result
        self._unclaimed: Counter[str] = Counter()

    def claim(self, url: str) -> bool:
        """Whether the guard blocked a request to `url` that the page has not yet reported; claims one."""
        if self._unclaimed[url] <= 0:
            return False
        self._unclaimed[url] -= 1
        return True

    def interceptRequest(self, info: QWebEngineUrlRequestInfo) -> None:
        url = info.requestUrl()
        if url == DEMO_URL or scheme_allowed(url.toString()):
            return
        info.block(True)
        self._unclaimed[url.toString()] += 1
        self._result.failed_requests.append(
            f"{url.toString()} (net::ERR_ACCESS_DENIED)"
        )
        self._result.console_errors.append(
            "Failed to load resource: net::ERR_ACCESS_DENIED"
        )


class DemoPage(QWebEnginePage):
    """Sorts the page's console output into the result's console errors, page errors and failed requests."""

    def __init__(
        self, profile: QWebEngineProfile, result: DemoRunResult, guard: RequestGuard
    ) -> None:
        super().__init__(profile)
        self._result = result
        self._guard = guard

    def javaScriptConsoleMessage(self, level, message, line_number, source_id) -> None:
        if message.startswith(FAILED_RESOURCE_MARK):
            self._add_failed_request(message.removeprefix(FAILED_RESOURCE_MARK), False)
        elif message.startswith(FAILED_REQUEST_MARK):
            self._add_failed_request(message.removeprefix(FAILED_REQUEST_MARK), True)
        elif message.startswith(HTTP_ERROR_MARK):
            self._result.console_errors.append(message.removeprefix(HTTP_ERROR_MARK))
        elif level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            self._add_error(message)

    def _add_failed_request(self, url: str, from_script: bool) -> None:
        """Add a failure the guard did not already report; a script's failed request has no console error of its own."""
        if self._guard.claim(url):
            return
        self._result.failed_requests.append(f"{url} ({FAILED_REQUEST_REASON})")
        if from_script:
            self._result.console_errors.append(
                f"Failed to load resource: {FAILED_REQUEST_REASON}"
            )

    def _add_error(self, message: str) -> None:
        if uncaught := UNCAUGHT_PREFIX.match(message):
            self._result.page_errors.append(message[uncaught.end() :])
        else:
            self._result.console_errors.append(message)


def visible_view(page: QWebEnginePage) -> QWebEngineView:
    """Host `page` in a shown view that never reaches the screen, so it renders as a visible page does."""
    view = QWebEngineView()
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    view.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
    view.setPage(page)
    view.resize(VIEWPORT_SIZE)
    view.show()
    return view


class DemoCheck(QObject):
    """One demo check on the Qt thread: load, settle, probe, screenshot, then hand over the result."""

    def __init__(
        self,
        html: str,
        probe: str | None,
        finished: Callable[[DemoRunResult], None],
        sandboxed: bool = False,
        screenshot: bool = False,
    ) -> None:
        super().__init__()
        self._probe = probe
        self._finished = finished
        self._sandboxed = sandboxed
        self._screenshot = screenshot
        self.result = DemoRunResult(probed=bool(probe))
        self._done = False
        self._stage: Literal["load", "probe", "screenshot"] = "load"
        self._cut = False
        self.profile = QWebEngineProfile()
        self.profile.setHttpCacheType(QWebEngineProfile.HttpCacheType.NoCache)
        self.profile.installUrlSchemeHandler(
            SCHEME,
            DemoPageHandler(
                sandboxed_host_page(html) if sandboxed else html, self.profile
            ),
        )
        self._guard = RequestGuard(self.result, self.profile)
        self.profile.setUrlRequestInterceptor(self._guard)
        self.page = DemoPage(self.profile, self.result, self._guard)
        self.page.setAudioMuted(True)
        self.view = visible_view(self.page)
        self.page.settings().setAttribute(
            QWebEngineSettings.WebAttribute.LocalStorageEnabled, False
        )
        script = QWebEngineScript()
        script.setSourceCode(REPORT_FAILED_RESOURCES)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(True)
        self.page.scripts().insert(script)
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self._timed_out)
        self.page.loadFinished.connect(self._loaded)
        self._timeout.start(LOAD_TIMEOUT_SECONDS * 1000)
        self.page.load(DEMO_URL)

    @Slot()
    def _timed_out(self) -> None:
        match self._stage:
            case "load":
                self.result.page_errors.append(
                    f"Timeout {LOAD_TIMEOUT_SECONDS * 1000}ms exceeded."
                )
                self._finish()
            case "probe":
                self.result.page_errors.append(PROBE_TIMED_OUT)
                self._capture()
            case "screenshot":
                self._finish()

    @Slot(bool)
    def _loaded(self, ok: bool) -> None:
        self._timeout.stop()
        if not ok:
            self.result.page_errors.append("The demo page failed to load.")
            self._finish()
            return
        QTimer.singleShot(SETTLE_SECONDS * 1000, self._run_probe)

    @Slot()
    def _run_probe(self) -> None:
        if self._done:
            return
        if not self._probe:
            self._capture()
            return
        self._stage = "probe"
        self._timeout.start(LOAD_TIMEOUT_SECONDS * 1000)
        if not self._sandboxed:
            probed = f"(0, eval)({json.dumps(self._probe)})"
            self.page.runJavaScript(RUN_PROBE.format(probed=probed))
            self._poll_probe()
            return
        # The frame refuses eval, so the probe is part of the script, which fails unseen if unparsable.
        expression = self._probe.strip().rstrip(";")
        script = RUN_PROBE.format(probed=f"(\n{expression}\n)")
        self.page.runJavaScript(
            CHECK_SYNTAX.format(script=json.dumps(script)),
            lambda error: self._probe_parsed(script, error),
        )

    def _probe_parsed(self, script: str, error: str) -> None:
        if self._done or self._stage != "probe":
            return
        if error:
            self.result.page_errors.append(f"probe failed: {error}")
            self._capture()
            return
        self._run_in_demo(script, lambda _: None)
        self._poll_probe()

    def _run_in_demo(self, script: str, answered: Callable[[Any], None]) -> None:
        """Run `script` where the demo is: its sandboxed frame, or the page itself."""
        target = self.page.mainFrame().children()[0] if self._sandboxed else self.page
        target.runJavaScript(script, answered)

    def _poll_probe(self) -> None:
        if not self._done and self._stage == "probe":
            self._run_in_demo(
                "JSON.stringify(window.__verstehenProbe)", self._probe_polled
            )

    def _probe_polled(self, encoded: str) -> None:
        if self._done or self._stage != "probe":
            return
        if not encoded:
            QTimer.singleShot(PROBE_POLL_MILLISECONDS, self._poll_probe)
            return
        outcome = json.loads(encoded)
        if "error" in outcome:
            self.result.page_errors.append(f"probe failed: {outcome['error']}")
        elif outcome["value"] is not None:
            self.result.probe_result = json.loads(outcome["value"])
        self._capture()

    def _capture(self) -> None:
        """Take the screenshot if asked; one that cannot be taken never fails the check."""
        if not self._screenshot:
            self._finish()
            return
        self._stage = "screenshot"
        self._timeout.start(SCREENSHOT_TIMEOUT_SECONDS * 1000)
        self._run_in_demo(DEMO_HEIGHT, self._resize_for_screenshot)

    def _resize_for_screenshot(self, demo_height: float) -> None:
        if self._done:
            return
        self._cut = demo_height > SCREENSHOT_MAX_HEIGHT
        self.view.resize(VIEWPORT_WIDTH, screenshot_height(demo_height))
        QTimer.singleShot(int(SCREENSHOT_SETTLE_SECONDS * 1000), self._grab)

    def _grab(self) -> None:
        if self._done:
            return
        pixmap = self.view.grab()
        if pixmap.width() != VIEWPORT_WIDTH:  # A scaled display grabs device pixels.
            pixmap = pixmap.scaledToWidth(
                VIEWPORT_WIDTH, Qt.TransformationMode.SmoothTransformation
            )
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if pixmap.save(buffer, "PNG"):
            png = buffer.data().data()
            self.result.screenshot = base64.b64encode(png).decode()
            self.result.screenshot_cut = self._cut
        self._finish()

    def abort(self) -> None:
        """Stop the check without a result and dispose its page, then its profile."""
        if not self._done:
            self._done = True
            self._dispose()

    def _finish(self) -> None:
        if self._done:
            return
        self._done = True
        self._finished(self.result)
        self._dispose()

    def _dispose(self) -> None:
        self._timeout.stop()
        self.view.deleteLater()
        self.page.deleteLater()
        self.profile.deleteLater()
        self.deleteLater()


class DesktopDemoRunner(QObject):
    """Runs demo checks in hidden QtWebEngine pages; await it from the server thread."""

    _requested = Signal(str, object, bool, bool, object)
    _cancelled = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.checks: dict[asyncio.Future[DemoRunResult], DemoCheck] = {}
        self._closed = False
        self._requested.connect(self._start, Qt.ConnectionType.QueuedConnection)
        self._cancelled.connect(self._cancel, Qt.ConnectionType.QueuedConnection)

    async def __call__(
        self,
        html: str,
        probe: str | None = None,
        sandboxed: bool = False,
        screenshot: bool = False,
    ) -> DemoRunResult:
        outcome: asyncio.Future[DemoRunResult] = (
            asyncio.get_running_loop().create_future()
        )
        self._requested.emit(html, probe, sandboxed, screenshot, outcome)
        try:
            return await outcome
        except asyncio.CancelledError:
            self._cancelled.emit(outcome)
            raise

    @Slot(str, object, bool, bool, object)
    def _start(
        self,
        html: str,
        probe: str | None,
        sandboxed: bool,
        screenshot: bool,
        outcome: asyncio.Future[DemoRunResult],
    ) -> None:
        if self._closed:
            call_in_loop(outcome, outcome.cancel)
            return
        self.checks[outcome] = DemoCheck(
            html,
            probe,
            lambda result: self._finished(outcome, result),
            sandboxed,
            screenshot,
        )

    @Slot(object)
    def _cancel(self, outcome: asyncio.Future[DemoRunResult]) -> None:
        if check := self.checks.pop(outcome, None):
            check.abort()

    def _finished(
        self, outcome: asyncio.Future[DemoRunResult], result: DemoRunResult
    ) -> None:
        self.checks.pop(outcome, None)
        call_in_loop(outcome, resolve, outcome, result)

    @Slot()
    def abort_all(self) -> None:
        """On the Qt thread when the app closes: abort every check, cancel its waiter, take no more."""
        self._closed = True
        for outcome, check in self.checks.items():
            check.abort()
            call_in_loop(outcome, outcome.cancel)
        self.checks.clear()


def call_in_loop(
    outcome: asyncio.Future[DemoRunResult], callback: Callable[..., object], *args
) -> None:
    """Run `callback` on the waiter's event loop unless that loop has already closed."""
    with contextlib.suppress(RuntimeError):
        outcome.get_loop().call_soon_threadsafe(callback, *args)


def resolve(outcome: asyncio.Future[DemoRunResult], result: DemoRunResult) -> None:
    if not outcome.done():
        outcome.set_result(result)


def run_with_demo_runner[T](use: Callable[[DesktopDemoRunner], Awaitable[T]]) -> T:
    """Run `use` on a thread with a runner while this thread runs Qt; for self-checks and tests."""
    register_demo_scheme()
    app = QApplication(sys.argv)
    runner = DesktopDemoRunner()
    outcome: list[T | BaseException] = []

    def run() -> None:
        try:
            outcome.append(asyncio.run(use(runner)))  # type: ignore[arg-type]
        except BaseException as error:
            outcome.append(error)
        QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)

    threading.Thread(target=run, daemon=True).start()
    app.exec()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if isinstance(outcome[0], BaseException):
        raise outcome[0]
    return outcome[0]
