"""The scripted use of the app. Every step waits for proof that the learner could see it."""

import asyncio
import math
import time
from dataclasses import dataclass
from pathlib import Path

from bench.page import Page, StepFailed, js
from bench.record import Recorder
from bench.turn_watch import TurnWatch
from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.jobs import JobsStore

COMPOSER = '[role="textbox"][aria-placeholder]'
PANEL_TOGGLE = 'button[aria-label="Toggle right panel"]'
SWITCHES = 10
PDF_WHEEL = 600
SETTLE_AFTER_JOB = 10
CAMERA = "localStorage.getItem('verstehen-graph-camera')"
THREAD_SELECTOR = '[data-slot="message-scroller-viewport"]'
THREAD = f"document.querySelector('{THREAD_SELECTOR}')"
PDF_SCROLLER = "document.querySelector('[data-testid=\"pdf-scroller\"]')"
TERMINAL = (
    "[...document.querySelectorAll('[data-terminal-pane]')]"
    ".find((pane) => pane.checkVisibility() && pane.dataset.terminalReady === 'true')"
)
# The PDF pages inside the scroller's viewport.
SHOWN_PAGES = f"""(() => {{
  const view = {PDF_SCROLLER}?.getBoundingClientRect();
  if (!view) return [];
  return [...document.querySelectorAll('[data-testid="pdf-page"]')].filter((page) => {{
    const box = page.getBoundingClientRect();
    return box.bottom > view.top && box.top < view.bottom;
  }});
}})()"""
PDF_PAINTED = f"(() => {{ const shown = {SHOWN_PAGES}; return shown.length > 0 && shown.every((page) => page.dataset.painted); }})()"
# Reading canvases back forces work on the app, so these run only after a timed step.
PDF_INKED = f"""{SHOWN_PAGES}.every((page) => {{
  const small = new OffscreenCanvas(32, 32).getContext('2d', {{willReadFrequently: true}});
  small.drawImage(page.querySelector('canvas'), 0, 0, 32, 32);
  const data = small.getImageData(0, 0, 32, 32).data;
  return data.some((value, i) => value !== data[i % 4]);
}})"""
DEMO_CARD = '[data-testid="demo-card"]'
# The card starts at 360px; the demo's own frame reports its height once it has run.
DEMO_RAN = "!['', '360px'].includes(document.querySelector('[data-testid=\"demo-iframe\"]')?.style.height ?? '')"
GRAPH_MOUNTED = "document.querySelector('[data-testid=\"graph-canvas\"]')?.width > 0"
GRAPH_INKED = """(() => {
  const small = new OffscreenCanvas(64, 40).getContext('2d', {willReadFrequently: true});
  small.drawImage(document.querySelector('[data-testid="graph-canvas"]'), 0, 0, 64, 40);
  return small.getImageData(0, 0, 64, 40).data.filter((value, i) => i % 4 === 3 && value).length > 20;
})()"""


def link(session_id: str) -> str:
    return f'a[href="/session/{session_id}"]'


def text_shown(marker: str) -> str:
    """A target that holds once the learner can see `marker` in the thread."""
    return f"{{root: {js(THREAD_SELECTOR)}, text: {js(marker)}}}"


def when(condition: str) -> str:
    return f"{{condition: () => ({condition})}}"


def visible(selector: str) -> str:
    return f"!!__bench.find({js(selector)})"


def gone(selector: str) -> str:
    return f"!document.querySelector({js(selector)})"


@dataclass(frozen=True)
class Server:
    """What the harness needs to watch the app's backend without going through the page."""

    port: int
    cookie: str
    data_dir: Path

    def job_status(self, session_id: str, tool_call_id: str) -> str | None:
        """One job's status, read straight from the run's database."""

        async def read() -> str | None:
            async with open_database(self.data_dir / DATABASE_FILE) as database:
                job = await JobsStore(database).find(session_id, tool_call_id)
                return job.status if job else None

        return asyncio.run(read())


class Scenarios:
    """One app run through the manifest's data."""

    def __init__(
        self,
        page: Page,
        record: Recorder,
        manifest: dict,
        server: Server,
        demo_build: bool = False,
    ) -> None:
        self.demo_build = demo_build
        self.page = page
        self.record = record
        self.manifest = manifest
        self.server = server
        self.light = manifest["chats"][0]

    def open_session(
        self, session: dict, what: str, kind: str, target: str | None = None
    ) -> None:
        target = target or text_shown(session["marker"])
        ms = self.page.timed(target, lambda: self.page.click(link(session["id"])), what)
        self.record.timing(kind, ms)

    def leave(self) -> None:
        self.open_session(self.light, "return to the light session", "switch_ms")

    def panel_open(self) -> bool:
        return bool(
            self.page.evaluate(
                f"document.querySelector({js(PANEL_TOGGLE)})?.ariaExpanded === 'true'"
            )
        )

    def close_panel(self) -> None:
        if self.panel_open():
            self.page.click(PANEL_TOGGLE)
            self.page.wait_for(
                f"document.querySelector({js(PANEL_TOGGLE)}).ariaExpanded === 'false'",
                "right panel closed",
            )

    def cycle(self, number: int) -> None:
        for phase, step in (
            ("lesson-open", self.lesson_open),
            ("lesson-scroll", self.lesson_scroll),
            ("stream", self.stream),
            ("switch", self.switch),
            ("pdf", self.pdf),
            ("graph", self.graph),
            ("terminal", self.terminal),
            ("demo", self.demo),
            *([("demo-build", self.build_demo)] if self.demo_build else []),
            ("backend-pdf", self.backend_pdf),
        ):
            with self.record.phase(phase, number):
                step(number)

    def lesson_open(self, number: int) -> None:
        lesson = self.manifest["long"]
        self.open_session(lesson, "long lesson visible", "lesson_open_ms")
        for what, selector in lesson.get("content", []):
            self.page.wait_for(
                f"!!{THREAD}.querySelector({js(selector)})", f"long lesson {what}"
            )
        self.page.sleep(1)

    def lesson_scroll(self, number: int) -> None:
        box = self.page.point(THREAD_SELECTOR)
        top = f"{THREAD}.scrollTop"
        start = self.page.evaluate(top)
        for direction in (-1, 1):
            with self.record.frames("lesson_scroll"):
                for _ in range(20):
                    self.page.wheel(box["x"], box["y"], 500 * direction)
                    self.page.sleep(0.05)
            if direction < 0 and not self.page.evaluate(f"{top} < {start} - 2000"):
                raise StepFailed("the long lesson did not scroll")

    def send(self, text: str) -> None:
        self.page.click(COMPOSER)
        self.page.type(text)

    def stream(self, number: int) -> None:
        """Click to first visible text, split at the moment the backend sent that text."""
        lesson = self.manifest["long"]
        self.send("Explain the secant slope once more, slowly.")
        offset = self.page.clock_offset_ms()
        marker, end = f"STREAM-{number}", f"STREAM-END-{number}"
        server = self.server
        with TurnWatch(server.port, server.cookie, lesson["id"], marker) as backend:
            with self.record.frames("stream"):
                ms = self.page.timed(
                    text_shown(marker),
                    lambda: self.page.click("button", "Send"),
                    "first streamed text visible",
                )
                self.page.until_text(THREAD_SELECTOR, end, 120)
            sent = backend.sent_at()
        backend_ms = sent * 1000 - offset - self.page.last_start_ms
        self.record.timing("click_to_visible_text_ms", ms)
        self.record.timing("click_to_backend_text_ms", backend_ms)
        self.record.timing("backend_text_to_visible_ms", ms - backend_ms)
        self.turn_ended()
        lesson["marker"] = end

    def turn_ended(self) -> None:
        """Wait for the turn to finish and the thread to stop re-rendering."""
        self.page.wait_for(
            gone('[data-testid="working-indicator"]'), "the turn ended", 60
        )
        self.page.sleep(1)

    def switch(self, number: int) -> None:
        chats = self.manifest["chats"]
        for index in range(SWITCHES):
            chat = chats[(index + 1) % len(chats)]
            self.open_session(chat, f"switch {index}", "switch_ms")

    def pdf(self, number: int) -> None:
        files = self.manifest["files"]
        self.open_session(files, "files session", "switch_ms")
        self.open_pdf(files)
        self.scroll_pdf(files["pages"])
        if files["selectable"]:
            self.select_pdf_text()
        self.record.mark("pdf-open")
        self.record.screenshot("pdf-open")
        self.page.click(f'[aria-label="Close {files["pdf"]}"]')
        self.page.wait_for(gone('[data-testid="pdf-viewer"]'), "PDF closed")
        self.close_panel()

    def open_pdf(self, files: dict, width: int = 700, drag: int = 600) -> None:
        """Open the PDF from the Files tree of the session on screen."""
        if not self.panel_open():
            self.page.click(PANEL_TOGGLE)
        self.page.click('[role="tab"]', "Files")
        panel = self.page.point('[data-testid="files-panel"]')
        if panel["width"] < width:
            handle = self.page.point('[aria-label="Resize right panel"]')
            self.page.drag(
                (handle["x"], handle["y"]), (handle["x"] - drag, handle["y"])
            )
        tree = '[data-testid="file-tree"] button'
        for folder in files["folders"]:
            self.page.point(tree, folder["name"])
            self.page.sleep(0.5)
            if not self.page.evaluate(
                f"!!__bench.find({js(tree)}, {js(folder['next'])})"
            ):
                self.page.click(tree, folder["name"])
        self.page.point(tree, files["pdf"])
        ms = self.page.timed(
            when(PDF_PAINTED),
            lambda: self.page.click(tree, files["pdf"]),
            "visible PDF page painted",
        )
        self.record.timing("pdf_open_ms", ms)
        if not self.page.evaluate(PDF_INKED):
            raise StepFailed("the PDF page was reported painted but is blank")
        self.page.wait_for(
            f"document.querySelectorAll('[data-testid=\"pdf-page\"]').length === {files['pages']}",
            "all PDF pages listed",
        )

    def scroll_pdf(self, pages: int) -> None:
        box = self.page.point('[data-testid="pdf-scroller"]')
        distance = self.page.evaluate(
            f"{PDF_SCROLLER}.scrollHeight - {PDF_SCROLLER}.clientHeight"
        )
        assert isinstance(distance, int | float)
        with self.record.frames("pdf_scroll"):
            for _ in range(math.ceil(distance / PDF_WHEEL) + 3):
                self.page.wheel(box["x"], box["y"], PDF_WHEEL)
                self.page.sleep(0.05)
        self.page.wait_for(
            f"document.querySelector('[data-testid=\"pdf-page-input\"]')?.value === '{pages}'",
            "PDF scrolled to its last page",
        )
        self.page.wait_for(PDF_PAINTED, "the last PDF page painted")

    def select_pdf_text(self) -> None:
        box = self.page.point('[data-testid="pdf-scroller"]')
        # With the viewer at its very end a drag selects nothing, so step back first.
        self.page.wheel(box["x"], box["y"], -PDF_WHEEL)
        self.page.sleep(0.5)
        self.page.wait_for(PDF_PAINTED, "the page to select from painted")
        span = self.page.wait_for(
            f"""(() => {{
  const view = {PDF_SCROLLER}.getBoundingClientRect();
  for (const span of document.querySelectorAll('[data-testid="pdf-viewer"] .textLayer span')) {{
    const box = span.getBoundingClientRect();
    if (box.width > 100 && box.top > view.top + 20 && box.bottom < view.bottom - 20)
      return {{left: box.left, width: box.width, y: box.top + box.height / 2}};
  }}
}})()""",
            "a visible line of PDF text",
        )
        assert isinstance(span, dict)
        self.page.drag(
            (span["left"] + 2, span["y"]), (span["left"] + span["width"] - 2, span["y"])
        )
        self.page.wait_for("getSelection().toString().length > 10", "PDF text selected")

    def camera_changed(self, before: object, test: str, what: str) -> None:
        self.page.wait_for(
            f"(() => {{ const now = JSON.parse({CAMERA} ?? 'null'); "
            f"const before = JSON.parse({js(before)} ?? 'null'); return {test}; }})()",
            what,
            15,
        )

    def graph(self, number: int) -> None:
        ms = self.page.timed(
            when(GRAPH_MOUNTED),
            lambda: self.page.click('a[href="/graph"]'),
            "graph canvas painted",
        )
        self.record.timing("graph_open_ms", ms)
        if not self.page.evaluate(GRAPH_INKED):
            raise StepFailed("the graph canvas was painted blank")
        self.page.sleep(2)
        box = self.page.point('[data-testid="graph-canvas"]')
        corner = (box["left"] + box["width"] - 30, box["top"] + box["height"] - 30)
        before = self.page.evaluate(CAMERA)
        with self.record.frames("graph_pan_zoom"):
            self.page.drag(corner, (corner[0] - 200, corner[1] - 120))
            self.page.sleep(0.6)
        self.camera_changed(before, "now && now.x !== before?.x", "graph panned")
        for direction, test in ((-1, "now.k > before.k"), (1, "now.k < before.k")):
            before = self.page.evaluate(CAMERA)
            with self.record.frames("graph_pan_zoom"):
                for _ in range(8):
                    self.page.wheel(box["x"], box["y"], 60 * direction)
                    self.page.sleep(0.05)
                self.page.sleep(0.6)
            self.camera_changed(before, test, "graph zoomed")
        self.record.mark("graph-open")
        self.record.screenshot("graph-open")
        self.leave()
        self.page.wait_for(gone('[data-testid="graph-canvas"]'), "graph closed")

    def terminal(self, number: int) -> None:
        code = self.manifest["code"]
        ready = when(f"!!{TERMINAL}")
        self.open_session(code, "terminal ready", "terminal_open_ms", ready)
        self.page.click("[data-terminal-pane] .xterm-screen")
        done = (
            f"(() => {{ const text = {TERMINAL}?.querySelector('.xterm-rows')?.textContent; "
            f"return !!text && text.includes('DONE-{number}') && text.includes('3000'); }})()"
        )
        self.page.type(f'seq 1 3000; echo DO""NE-{number}')
        with self.record.frames("terminal_print"):
            ms = self.page.timed(
                when(done), lambda: self.page.press("Enter"), "3000 lines"
            )
        self.record.timing("terminal_print_ms", ms)
        self.record.screenshot("terminal-printed")
        self.leave()
        self.open_session(code, "terminal restored", "terminal_return_ms", when(done))
        self.leave()

    def demo(self, number: int) -> None:
        """Open a prepared demo card, zoom it, and come back; no model or verifier runs."""
        demo = self.manifest["demo"]
        shown = (
            f"location.pathname === '/session/{demo['id']}' && "
            f"{visible(DEMO_CARD)} && {DEMO_RAN}"
        )
        self.open_session(demo, "prepared demo card", "demo_open_ms", when(shown))
        self.page.sleep(1)
        self.page.click('[data-testid="demo-zoom"]')
        self.page.wait_for(
            "!!document.querySelector('[data-testid=\"demo-spacer\"]')", "demo zoomed"
        )
        self.record.screenshot("demo-zoomed")
        self.page.sleep(0.5)
        self.page.click('[data-testid="demo-iframe"]')
        self.page.sleep(0.3)
        self.page.press("Escape")
        self.page.wait_for(
            gone('[data-testid="demo-spacer"]'), "Escape reached the demo frame", 10
        )
        self.leave()
        self.open_session(demo, "return to the demo", "switch_ms", when(shown))
        self.leave()

    def build_demo(self, number: int) -> None:
        """A demo built by the scripted model; it needs the app's verifier, which CEF lacks."""
        demo = self.manifest["demos"][number]
        opened = f"location.pathname === '/session/{demo['id']}' && {visible(COMPOSER)}"
        self.open_session(demo, "demo session", "switch_ms", when(opened))
        self.send("Show me a demo.")
        ms = self.page.timed(
            when(visible(DEMO_CARD)),
            lambda: self.page.click("button", "Send"),
            "demo card",
            120,
        )
        self.record.timing("demo_build_ms", ms)
        self.page.until_text(THREAD_SELECTOR, f"The demo is ready, run {number}.")
        self.page.wait_for(DEMO_RAN, "the demo ran and reported its height")
        self.turn_ended()
        self.leave()

    def backend_pdf(self, number: int) -> None:
        """The app's PDF reader extracts and renders the scans while the learner types and scrolls."""
        lesson = self.manifest["reader"]
        self.open_session(lesson, "reader lesson", "reader_open_ms")
        self.turn_ended()
        self.record.mark("backend-pdf-before")
        self.send(f"Please read the scanned pages, attempt {number}.")
        self.page.click("button", "Send")
        box = self.page.point(THREAD_SELECTOR)
        self.page.click(COMPOSER)
        started = time.monotonic()
        with self.record.frames("backend_pdf"):
            while (status := self.server.job_status(lesson["id"], f"pdf-{number}")) in (
                None,
                "running",
            ):
                if time.monotonic() - started > 180:
                    raise StepFailed("the PDF job did not finish in 180 s")
                self.page.type("notes ")
                for delta in (-400, -400, -400, 400, 400, 400):
                    self.page.wheel(box["x"], box["y"], delta)
                    self.page.sleep(0.05)
                for _ in range(6):
                    self.page.press("Backspace")
        if status != "done":
            raise StepFailed(f"the PDF job ended as {status}")
        self.record.timing("backend_pdf_job_ms", (time.monotonic() - started) * 1000)
        end = f"PDF-DONE-{number}"
        self.page.until_text(THREAD_SELECTOR, end)
        self.turn_ended()
        self.page.sleep(SETTLE_AFTER_JOB)
        self.record.mark("backend-pdf-after")
        lesson["marker"] = end

    def close_heavy(self, number: int, settle: list[float]) -> None:
        with self.record.phase("closed", number):
            self.leave()
            self.close_panel()
        waited = 0.0
        for seconds in settle:
            with self.record.phase(f"closed+{seconds:g}s", number):
                self.page.sleep(seconds - waited)
            waited = seconds
