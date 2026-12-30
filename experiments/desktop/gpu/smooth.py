"""Smoothness at the end of a session: fast flicks, PDF zoom and tab switches, with proof.
Frame gaps from the page, frames Chromium reports as missing content, and screenshots mid-flick.
"""

import subprocess
import time
from collections import Counter

from bench.cdp import CDP, http_json
from bench.scenarios import THREAD_SELECTOR
from walk import PDF_PAINTED

FLICK = 30
STEP = 1200
FRAME_FIELDS = (
    "state",
    "frame_type",
    "has_missing_content",
    "checkerboarded_needs_raster",
)


class FrameTrace:
    """Chromium's own report of every compositor frame while tracing."""

    def __init__(self, port: int) -> None:
        self.events: list[dict] = []
        self.browser = CDP(http_json(port, "version")["webSocketDebuggerUrl"])
        self.browser.handlers["Tracing.dataCollected"] = lambda p: self.events.extend(
            p["value"]
        )
        config = {
            "includedCategories": ["cc", "benchmark"],
            "excludedCategories": ["*"],
        }
        self.browser.call("Tracing.start", {"traceConfig": config})

    def stop(self) -> dict[str, int]:
        self.browser.call("Tracing.end")
        self.browser.wait_event("Tracing.tracingComplete", 60)
        self.browser.close()
        counts: Counter[str] = Counter()
        for event in self.events:
            if event["name"] != "PipelineReporter" or event["ph"] not in "bX":
                continue
            args = event.get("args", {})
            report = (
                args.get("chrome_frame_reporter") or args.get("frame_reporter") or args
            )
            for field in FRAME_FIELDS:
                if field in report:
                    counts[f"{field}={report[field]}"] += 1
            counts["frames"] += 1
        return dict(counts)


def shoot(walk, name: str) -> subprocess.Popen:
    """What the screen shows now, without asking the page to draw anything."""
    path = str(walk.shots / f"{name}.png")
    return subprocess.Popen(["grim", "-s", "0.5", path])


# Pages in view that have no painted canvas yet: what a learner sees as a blank sheet.
BLANK_PAGES = """(() => {
  const view = document.querySelector('[data-testid="pdf-scroller"]').getBoundingClientRect();
  return [...document.querySelectorAll('[data-testid="pdf-scroller"] [data-page-number]')]
    .filter((page) => {
      const box = page.getBoundingClientRect();
      return box.bottom > view.top && box.top < view.bottom && !page.querySelector('canvas');
    }).length;
})()"""


def check_picture(shot: subprocess.Popen) -> None:
    """A screenshot of nothing means the window was not on screen: nothing measured then counts."""
    shot.wait(20)
    colours = subprocess.check_output(
        ["magick", shot.args[-1], "-format", "%k", "info:"], text=True
    )
    if int(colours) < 50:
        raise RuntimeError(f"{shot.args[-1]} shows no window")


def flick(walk, name: str, selector: str, port: int) -> None:
    box = walk.page.point(selector)
    shots = []
    blank: list[int] = []

    def wheel() -> None:
        for direction in (-1, 1):
            for step in range(FLICK):
                walk.page.wheel(box["x"], box["y"], STEP * direction)
                if step in (8, 20):
                    shots.append(
                        shoot(walk, f"{name}-{'up' if direction < 0 else 'down'}{step}")
                    )
                if name == "pdf_flick":
                    blank.append(walk.page.evaluate(BLANK_PAGES))
                time.sleep(0.016)
            time.sleep(0.2)

    trace = FrameTrace(port)
    walk.frames(name, wheel)
    walk.facts[f"{name}_frames"] = trace.stop()
    if blank:
        walk.facts["pdf_blank_steps"] = f"{sum(map(bool, blank))} of {len(blank)}"
    for shot in shots:
        check_picture(shot)


def read_pdf(walk) -> None:
    """Reading speed, not a flick: a blank page seen here is one a learner waits for."""
    box = walk.page.point('[data-testid="pdf-scroller"]')
    blank = []
    for direction in (1, -1):
        for _ in range(30):
            walk.page.wheel(box["x"], box["y"], 400 * direction)
            time.sleep(0.1)
            blank.append(walk.page.evaluate(BLANK_PAGES))
    walk.facts["pdf_read_blank_steps"] = f"{sum(map(bool, blank))} of {len(blank)}"


def zoom(walk, port: int) -> None:
    page = walk.page
    page.click('[aria-label="Zoom and display"]')
    trace = FrameTrace(port)
    for button in ("Zoom in", "Zoom in", "Zoom in", "Zoom out", "Zoom out", "Zoom out"):

        def step(button: str = button) -> None:
            page.click(f'[aria-label="{button}"]')
            time.sleep(0.2)
            walk.page.wait_for(PDF_PAINTED, f"PDF repainted after {button}")
            time.sleep(0.6)

        walk.frames("zoom", step)
        if button == "Zoom in":
            shoot(walk, f"zoomed-{len(walk.timings['zoom_max_frame_gap_ms'])}").wait(20)
    walk.facts["zoom_frames"] = trace.stop()
    page.press("Escape")


def smooth(walk, port: int) -> None:
    walk.open_lesson("a")
    flick(walk, "flick", THREAD_SELECTOR, port)
    walk.to_newest()
    walk.open_pdf()
    walk.prove_pdf("smooth-pdf")
    flick(walk, "pdf_flick", '[data-testid="pdf-scroller"]', port)
    read_pdf(walk)
    zoom(walk, port)
    trace = FrameTrace(port)
    for tab in ("Plan", "Notes", "Side chat", "Files", "Plan", "Files"):

        def switch(tab: str = tab) -> None:
            walk.panel(tab)
            time.sleep(0.5)

        walk.frames("tabs", switch)
    walk.facts["tabs_frames"] = trace.stop()
    shoot(walk, "after-tabs").wait(20)
