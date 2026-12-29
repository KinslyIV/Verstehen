"""The scripted use of the app. Every step waits for proof that it happened."""

from bench.page import Page, StepFailed, js
from bench.record import Recorder

COMPOSER = '[role="textbox"][aria-placeholder]'
PANEL_TOGGLE = 'button[aria-label="Toggle right panel"]'
SWITCHES = 10
CAMERA = "localStorage.getItem('verstehen-graph-camera')"
THREAD = "document.querySelector('[data-slot=\"message-scroller-viewport\"]')"
PDF_PAGE_INPUT = "document.querySelector('[data-testid=\"pdf-page-input\"]')?.value"
TERMINAL = (
    "[...document.querySelectorAll('[data-terminal-pane]')]"
    ".find((pane) => pane.checkVisibility() && pane.dataset.terminalReady === 'true')"
)
GRAPH_DRAWN = """(() => {
  const canvas = document.querySelector('[data-testid="graph-canvas"]');
  if (!canvas || !canvas.width) return false;
  const small = (window.__benchSmall ??= new OffscreenCanvas(64, 40)).getContext('2d', {willReadFrequently: true});
  small.clearRect(0, 0, 64, 40);
  small.drawImage(canvas, 0, 0, 64, 40);
  return small.getImageData(0, 0, 64, 40).data.filter((value, i) => i % 4 === 3 && value).length > 20;
})()"""


def link(session_id: str) -> str:
    return f'a[href="/session/{session_id}"]'


def thread_has(text: str) -> str:
    return f"{THREAD}?.textContent.includes({js(text)})"


def visible(selector: str) -> str:
    return f"!!__bench.find({js(selector)})"


def gone(selector: str) -> str:
    return f"!document.querySelector({js(selector)})"


class Scenarios:
    """One app run through the manifest's seeded data."""

    def __init__(self, page: Page, record: Recorder, manifest: dict) -> None:
        self.page = page
        self.record = record
        self.manifest = manifest
        self.light = manifest["chats"][0]

    def open_session(
        self, session: dict, what: str, kind: str, condition: str | None = None
    ) -> None:
        condition = condition or thread_has(session["marker"])
        ms = self.page.timed(
            condition, lambda: self.page.click(link(session["id"])), what
        )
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
        ):
            with self.record.phase(phase, number):
                step(number)

    def lesson_open(self, number: int) -> None:
        lesson = self.manifest["long"]
        self.open_session(lesson, "long lesson rendered", "lesson_open_ms")
        for what, selector in (
            ("math", ".katex"),
            ("code", "pre"),
            ("images", "img"),
            ("plan diagram", '[data-testid="plan-block"] svg'),
            ("demo card", '[data-testid="demo-card"]'),
        ):
            self.page.wait_for(
                f"!!{THREAD}.querySelector({js(selector)})", f"long lesson {what}"
            )
        self.page.sleep(1)

    def lesson_scroll(self, number: int) -> None:
        box = self.page.point('[data-slot="message-scroller-viewport"]')
        top = f"{THREAD}.scrollTop"
        start = self.page.evaluate(top)
        with self.record.frames("lesson_scroll"):
            for step in range(40):
                self.page.wheel(box["x"], box["y"], -500 if step < 20 else 500)
                self.page.sleep(0.05)
                if step == 19 and not self.page.evaluate(f"{top} < {start} - 2000"):
                    raise StepFailed("the long lesson did not scroll")

    def send(self, text: str) -> None:
        self.page.click(COMPOSER)
        self.page.type(text)

    def stream(self, number: int) -> None:
        self.send("Explain the secant slope once more, slowly.")
        with self.record.frames("stream"):
            ms = self.page.timed(
                thread_has(f"STREAM-START-{number}"),
                lambda: self.page.click("button", "Send"),
                "first streamed token",
            )
            self.record.timing("ttft_ms", ms)
            self.page.wait_for(
                thread_has(f"STREAM-END-{number}"), "streamed answer complete", 120
            )
        self.turn_ended()
        self.manifest["long"]["marker"] = f"STREAM-END-{number}"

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
            self.open_session(chat, f"switch to {chat['marker']}", "switch_ms")

    def pdf(self, number: int) -> None:
        files = self.manifest["files"]
        self.open_session(files, "files session", "switch_ms")
        if not self.panel_open():
            self.page.click(PANEL_TOGGLE)
        self.page.click('[role="tab"]', "Files")
        panel = self.page.point('[data-testid="files-panel"]')
        if panel["width"] < 700:
            handle = self.page.point('[aria-label="Resize right panel"]')
            self.page.drag((handle["x"], handle["y"]), (handle["x"] - 600, handle["y"]))
        rendered = (
            "document.querySelectorAll('[data-testid=\"pdf-page\"]').length === 24 && "
            "document.querySelector('[data-testid=\"pdf-viewer\"] .textLayer')"
            "?.textContent.includes('Bench page 1')"
        )
        tree = '[data-testid="file-tree"] button'
        self.page.point(tree, "documents")
        self.page.sleep(0.5)
        if not self.page.evaluate(f"!!__bench.find({js(tree)}, {js(files['pdf'])})"):
            self.page.click(tree, "documents")
        self.page.point(tree, files["pdf"])
        ms = self.page.timed(
            rendered,
            lambda: self.page.click(tree, files["pdf"]),
            "PDF rendered",
        )
        self.record.timing("pdf_open_ms", ms)
        self.scroll_pdf()
        self.select_pdf_text()
        self.record.screenshot("pdf-open")
        self.page.click(f'[aria-label="Close {files["pdf"]}"]')
        self.page.wait_for(gone('[data-testid="pdf-viewer"]'), "PDF closed")
        self.close_panel()

    def scroll_pdf(self) -> None:
        box = self.page.point('[data-testid="pdf-scroller"]')
        with self.record.frames("pdf_scroll"):
            for _ in range(200):
                if self.page.evaluate(f"{PDF_PAGE_INPUT} === '24'"):
                    return
                self.page.wheel(box["x"], box["y"], 600)
                self.page.sleep(0.05)
        raise StepFailed("the PDF did not scroll to page 24")

    def select_pdf_text(self) -> None:
        self.page.sleep(0.5)
        span = self.page.wait_for(
            """(() => {
  const view = document.querySelector('[data-testid="pdf-scroller"]').getBoundingClientRect();
  for (const span of document.querySelectorAll('[data-testid="pdf-viewer"] .textLayer span')) {
    const box = span.getBoundingClientRect();
    if (box.width > 100 && box.top > view.top + 20 && box.bottom < view.bottom - 20)
      return {left: box.left, width: box.width, y: box.top + box.height / 2};
  }
})()""",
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
            GRAPH_DRAWN, lambda: self.page.click('a[href="/graph"]'), "graph drawn"
        )
        self.record.timing("graph_open_ms", ms)
        self.page.sleep(2)
        box = self.page.point('[data-testid="graph-canvas"]')
        corner = (box["left"] + box["width"] - 30, box["top"] + box["height"] - 30)
        with self.record.frames("graph_pan_zoom"):
            before = self.page.evaluate(CAMERA)
            self.page.drag(corner, (corner[0] - 200, corner[1] - 120))
            self.camera_changed(before, "now && now.x !== before?.x", "graph panned")
            for direction, test in ((-1, "now.k > before.k"), (1, "now.k < before.k")):
                self.page.sleep(0.6)
                before = self.page.evaluate(CAMERA)
                for _ in range(8):
                    self.page.wheel(box["x"], box["y"], 60 * direction)
                    self.page.sleep(0.05)
                self.camera_changed(before, test, "graph zoomed")
        self.record.screenshot("graph-open")
        self.leave()
        self.page.wait_for(gone('[data-testid="graph-canvas"]'), "graph closed")

    def terminal(self, number: int) -> None:
        code = self.manifest["code"]
        ready = f"!!{TERMINAL}"
        self.open_session(code, "terminal ready", "terminal_open_ms", ready)
        self.page.click("[data-terminal-pane] .xterm-screen")
        done = (
            f"(() => {{ const text = {TERMINAL}?.querySelector('.xterm-rows')?.textContent; "
            f"return !!text && text.includes('DONE-{number}') && text.includes('3000'); }})()"
        )
        self.page.type(f'seq 1 3000; echo DO""NE-{number}')
        with self.record.frames("terminal_print"):
            ms = self.page.timed(done, lambda: self.page.press("Enter"), "3000 lines")
        self.record.timing("terminal_print_ms", ms)
        self.record.screenshot("terminal-printed")
        self.leave()
        self.open_session(code, "terminal restored", "terminal_return_ms", done)
        self.leave()

    def demo(self, number: int) -> None:
        demo = self.manifest["demos"][number]
        opened = f"location.pathname === '/session/{demo['id']}' && {visible(COMPOSER)}"
        self.open_session(demo, "demo session", "switch_ms", opened)
        self.send("Show me a demo.")
        ms = self.page.timed(
            visible('[data-testid="demo-card"]'),
            lambda: self.page.click("button", "Send"),
            "demo card",
            120,
        )
        self.record.timing("demo_build_ms", ms)
        ready = f"The demo is ready, run {number}."
        self.page.wait_for(thread_has(ready), "demo announced", 60)
        self.page.wait_for(
            "!['', '360px'].includes("
            "document.querySelector('[data-testid=\"demo-iframe\"]')?.style.height ?? '')",
            "the demo ran and reported its height",
        )
        self.turn_ended()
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
        self.open_session(
            demo,
            "return to the demo",
            "switch_ms",
            visible('[data-testid="demo-card"]'),
        )

    def close_heavy(self, number: int, settle: list[float]) -> None:
        with self.record.phase("closed", number):
            self.leave()
            self.close_panel()
        waited = 0.0
        for seconds in settle:
            with self.record.phase(f"closed+{seconds:g}s", number):
                self.page.sleep(seconds - waited)
            waited = seconds
