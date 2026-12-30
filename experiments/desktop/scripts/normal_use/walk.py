"""The two scripted sessions. Every step waits for proof that the learner could see it."""

import base64
import time
from contextlib import contextmanager
from pathlib import Path

from bench.page import Page, StepFailed, js
from bench.scenarios import (
    COMPOSER,
    PANEL_TOGGLE,
    PDF_INKED,
    PDF_SCROLLER,
    SHOWN_PAGES,
    THREAD,
    THREAD_SELECTOR,
    gone,
    link,
    text_shown,
    when,
)

TREE = '[data-testid="file-tree"] button'
NOTES_TREE = '[data-testid="notes-tree"] button'
SIDE_INPUT = '[data-testid="side-thread-input"]'
QUIET = 8
# Nodes in the page now; Performance's `Nodes` also counts detached ones still in memory.
ATTACHED = """(() => {
  const walker = document.createTreeWalker(document, NodeFilter.SHOW_ALL);
  let count = 0;
  while (walker.nextNode()) count++;
  return count;
})()"""
LONG_SECONDS = 300
# Both builds add a canvas, then a text layer, to each page they render.
PDF_PAINTED = f"""(() => {{
  const shown = {SHOWN_PAGES};
  return shown.length > 0 && shown.every((page) =>
    page.querySelector('canvas')?.width > 0 && page.querySelector('.textLayer span'));
}})()"""


class Walk:
    def __init__(self, page: Page, sampler, manifest: dict, shots: Path) -> None:
        self.page, self.sampler, self.manifest, self.shots = (
            page,
            sampler,
            manifest,
            shots,
        )
        self.stages: list[dict] = []
        self.timings: dict[str, list[float]] = {}
        self.facts: dict = {}
        self.replies = self.side_replies = 0
        self.lesson = ""

    @contextmanager
    def stage(self, name: str, quiet: float = QUIET):
        """Peak is the highest sample from here to the end; settled is read after `quiet` s."""
        start = self.sampler.take(f"{name}:start")["t"]
        yield
        time.sleep(quiet)
        settled = []
        for _ in range(4):
            settled.append(self.sampler.take(f"{name}:settled")["t"])
            time.sleep(0.5)
        self.check_complete()
        metrics = self.page.metrics()
        self.stages.append(
            {
                "name": name,
                "start": start,
                "end": settled[-1],
                "settled": settled,
                "nodes": int(metrics.get("Nodes", 0)),
                "attached": self.page.evaluate(ATTACHED),
                "js_mb": round(metrics.get("JSHeapUsedSize", 0) / 2**20, 1),
            }
        )

    def check_complete(self) -> None:
        """The app's cgroup holds every process it started; each must be in a sample with PSS."""
        app = self.sampler.app
        procs = app._cgroup.with_name("cgroup.procs")
        for _ in range(5):
            listed = set(procs.read_text().split())
            sample = self.sampler.take()
            missed = listed - set(sample["procs"])
            if not missed and not sample.get("unreadable"):
                return
            time.sleep(0.3)
        raise StepFailed(
            f"processes not counted: {sorted(missed)} {sample.get('unreadable')}"
        )

    def time(self, name: str, value: float) -> None:
        self.timings.setdefault(name, []).append(round(value, 1))

    def frames(self, name: str, action) -> None:
        self.page.evaluate("__bench.startFrames()")
        action()
        gaps = self.page.evaluate("__bench.stopFrames()")["gaps"]
        self.time(f"{name}_max_frame_gap_ms", max(gaps))

    def screenshot(self, name: str) -> None:
        data = self.page.cdp.call("Page.captureScreenshot", {"format": "png"})["data"]
        (self.shots / f"{name}.png").write_bytes(base64.b64decode(data))

    def open_lesson(self, key: str) -> None:
        if key == self.lesson:
            self.to_newest()
            return
        lesson = self.manifest["lessons"][key]
        ms = self.page.timed(
            text_shown(lesson["marker"]),
            lambda: self.page.click(link(lesson["id"])),
            f"lesson {key} visible",
        )
        self.time("lesson_open_ms", ms)
        self.lesson = key

    def scroll(self) -> None:
        box = self.page.point(THREAD_SELECTOR)

        def wheel() -> None:
            for direction in (-1, 1):
                for _ in range(15):
                    self.page.wheel(box["x"], box["y"], 500 * direction)
                    time.sleep(0.05)
                time.sleep(0.3)

        self.frames("scroll", wheel)
        self.to_newest()

    def panel(self, tab: str) -> None:
        if not self.page.evaluate(
            f"document.querySelector({js(PANEL_TOGGLE)}).ariaExpanded === 'true'"
        ):
            self.page.click(PANEL_TOGGLE)
        self.page.click('[role="tab"]', tab)

    def close_panel(self) -> None:
        if self.page.evaluate(
            f"document.querySelector({js(PANEL_TOGGLE)}).ariaExpanded === 'true'"
        ):
            self.page.click(PANEL_TOGGLE)

    def type_timed(self, text: str) -> None:
        """Key press to the next paint, for every character."""
        self.page.drain()
        self.page.type(text)
        time.sleep(0.3)
        events, _ = self.page.drain()
        keys = [event["ms"] for event in events if event["type"] == "keydown"]
        if len(keys) < len(text):
            raise StepFailed(f"only {len(keys)} of {len(text)} key presses were seen")
        self.timings.setdefault("typing_ms", []).extend(round(k, 1) for k in keys)

    def send_reply(self) -> None:
        self.replies += 1
        end = f"REPLY-{self.replies}-END"
        self.to_newest()
        self.page.click(COMPOSER)
        self.type_timed("Explain the secant slope once more, slowly.")

        def stream() -> None:
            ms = self.page.timed(
                text_shown(f"Reply {self.replies} begins."),
                lambda: self.page.click("button", "Send"),
                "first streamed text visible",
            )
            self.time("first_text_ms", ms)
            self.page.until_text(THREAD_SELECTOR, end, 120)

        self.frames("stream", stream)
        self.page.wait_for(gone('[data-testid="working-indicator"]'), "turn ended", 60)
        self.manifest["lessons"][self.lesson]["marker"] = end

    def side_question(self) -> None:
        self.side_replies += 1
        self.panel("Side chat")
        self.page.click(SIDE_INPUT)
        self.page.type("What does instantaneous mean?")
        self.page.press("Enter")
        self.page.until_text(
            '[data-testid="side-thread"]', f"SIDE-{self.side_replies}-END", 60
        )
        self.page.wait_for(
            gone('[data-testid="side-streaming-answer"]'), "side answer saved", 60
        )

    def open_pdf(self) -> None:
        manifest = self.manifest
        self.panel("Files")
        handle = self.page.point('[aria-label="Resize right panel"]')
        panel = self.page.point('[data-testid="files-panel"]')
        wanted = self.page.evaluate("innerWidth * 0.45")
        if panel["width"] < wanted:
            x = handle["x"] - (wanted - panel["width"])
            self.page.drag((handle["x"], handle["y"]), (x, handle["y"]))
        self.page.point(TREE, manifest["folder"])
        time.sleep(0.5)
        if not self.page.evaluate(f"!!__bench.find({js(TREE)}, {js(manifest['pdf'])})"):
            self.page.click(TREE, manifest["folder"])
        self.page.point(TREE, manifest["pdf"])
        ms = self.page.timed(
            when(PDF_PAINTED),
            lambda: self.page.click(TREE, manifest["pdf"]),
            "visible PDF page painted",
        )
        self.time("pdf_open_ms", ms)
        self.page.wait_for(PDF_INKED, "the PDF page's canvas holds ink")

    def prove_pdf(self, name: str) -> None:
        """A visible page's canvas is painted and holds more than one colour; keep a picture."""
        both = f"({PDF_PAINTED}) && ({PDF_INKED})"
        self.page.wait_for(both, f"{name}: a painted PDF page on screen")
        self.screenshot(name)

    def scroll_pdf(self) -> None:
        box = self.page.point('[data-testid="pdf-scroller"]')
        top = f"{PDF_SCROLLER}.scrollTop"
        for _ in range(30):
            self.page.wheel(box["x"], box["y"], 600)
            time.sleep(0.15)
        if not self.page.evaluate(f"{top} > 3000"):
            raise StepFailed("the PDF did not scroll")
        self.page.wait_for(PDF_PAINTED, "scrolled PDF page painted")

    def close_pdf(self) -> None:
        self.page.click(f'[aria-label="Close {self.manifest["pdf"]}"]')
        self.page.wait_for(gone('[data-testid="pdf-viewer"]'), "PDF closed")
        self.close_panel()

    def note(self, text: str) -> None:
        self.panel("Notes")
        name = self.manifest["note"]
        if not self.page.evaluate(f"!!__bench.find({js(NOTES_TREE)}, {js(name)})"):
            if not self.page.evaluate("!!__bench.find('[data-testid=\"notes-tree\"]')"):
                self.page.click('button[aria-label="Toggle notes folders"]')
            if not self.page.evaluate(f"!!__bench.find({js(NOTES_TREE)}, {js(name)})"):
                self.page.click(NOTES_TREE, "My notes")
        self.page.click(NOTES_TREE, name)
        self.page.click('[data-testid="note-editor"] .ProseMirror')
        self.type_timed(text)
        self.page.wait_for(
            "document.querySelector('[data-testid=\"note-save-status\"]')"
            "?.textContent.trim() === 'Saved'",
            "note saved",
        )

    def forced_gc(self) -> None:
        """Last on purpose: what stays once garbage is gone, without disturbing earlier stages."""
        with self.stage("after_forced_gc", quiet=3):
            self.page.cdp.call("HeapProfiler.collectGarbage")

    def short(self) -> None:
        with self.stage("idle", quiet=4):
            pass
        with self.stage("lesson", quiet=3):
            self.open_lesson("a")
            self.scroll()
        with self.stage("side_chat", quiet=2):
            self.panel("Side chat")
            self.page.point(SIDE_INPUT)
        with self.stage("streamed"):
            self.send_reply()
        with self.stage("pdf_open", quiet=4):
            self.open_pdf()
            self.prove_pdf("pdf-open")
        self.prove_pdf("pdf-still-open")
        with self.stage("pdf_closed"):
            self.close_pdf()
        self.forced_gc()

    def checkpoint(self, number: int) -> None:
        """A lesson nobody replies to, panel closed: the difference between two is retention."""
        with self.stage(f"checkpoint_{number}"):
            self.close_panel()
            self.open_lesson("r")

    def read(self, seconds: float = 8) -> None:
        deadline = time.monotonic() + seconds
        box = self.page.point(THREAD_SELECTOR)
        direction = -1
        while time.monotonic() < deadline:
            self.page.wheel(box["x"], box["y"], 300 * direction)
            direction = -direction
            time.sleep(1)
        self.to_newest()

    def to_newest(self) -> None:
        """Back to the newest message, where a learner types from."""
        bottom = (
            f"{THREAD}.scrollHeight - {THREAD}.clientHeight - {THREAD}.scrollTop < 2"
        )
        for _ in range(3):  # rows that render late make the thread taller
            self.page.evaluate(f"{THREAD}.scrollTop = {THREAD}.scrollHeight")
            time.sleep(0.3)
        self.page.wait_for(bottom, "the newest message")

    def long(self) -> None:
        started = time.monotonic()
        with self.stage("idle", quiet=4):
            pass
        self.open_lesson("a")
        self.scroll()
        self.checkpoint(0)

        self.open_lesson("a")
        with self.stage(
            "block_1_replies_side_chat",
        ):
            self.send_reply()
            self.read()
            self.side_question()
            self.side_question()
            self.read()
            self.send_reply()
            self.panel("Plan")
            time.sleep(3)
            self.panel("Jobs")
            time.sleep(3)
            self.read()
        self.checkpoint(1)

        with self.stage(
            "block_2_second_lesson_note",
        ):
            self.open_lesson("b")
            self.read()
            self.send_reply()
            self.side_question()
            self.read()
            self.note("Slopes are rates of change. ")
            self.read()
            self.send_reply()
        self.checkpoint(2)

        with self.stage("block_3_pdf", quiet=4):
            self.open_lesson("a")
            self.open_pdf()
            self.prove_pdf("pdf-open")
            time.sleep(8)
            self.scroll_pdf()
            self.prove_pdf("pdf-scrolled")
        self.close_pdf()
        self.checkpoint(3)

        with self.stage(
            "block_4_third_lesson",
        ):
            self.open_lesson("c")
            self.read()
            self.send_reply()
            self.side_question()
            self.panel("Plan")
            self.read()
            self.note("The limit is the derivative. ")
            self.open_lesson("b")
            self.read()
            self.send_reply()
        self.checkpoint(4)

        with self.stage(
            "block_5_return",
        ):
            self.open_lesson("a")
            self.send_reply()
            self.read()
            while time.monotonic() - started < LONG_SECONDS - 45:
                self.open_lesson("b")
                self.read()
                self.open_lesson("c")
                self.read()
                self.open_lesson("a")
                self.read()
        self.checkpoint(5)
        with self.stage("final_quiet_30s", quiet=30):
            pass
        self.facts["session_seconds"] = round(time.monotonic() - started)
        self.forced_gc()
