"""Trials after the session: purge Chromium's caches, hide the window; and a stylesheet to try."""

import json
import os
import subprocess
import time
from pathlib import Path

ROOT: list[Path] = []
CANVAS_MB = """[...document.querySelectorAll('[data-testid="pdf-scroller"] canvas')]
  .map((canvas) => Math.round(canvas.width * canvas.height * 4 / 2 ** 20))"""
# The scroller's painted fade instead of its mask, as a stylesheet over an unchanged build.
PAINTED_FADE = """
[data-slot=message-scroller-viewport] { mask-image: none !important; animation: none !important }
[data-slot=message-scroller]::after { content: ''; position: absolute; inset: auto 0 0 0;
  height: 40px; pointer-events: none;
  background: linear-gradient(to top, var(--background), transparent) }
"""
SET_FADE = """(() => {
  const style = document.getElementById('fade') ?? document.head.appendChild(
    Object.assign(document.createElement('style'), {id: 'fade'}))
  style.textContent = %s
  const viewport = document.querySelector('[data-slot=message-scroller-viewport]')
  return getComputedStyle(viewport).maskImage
})()"""
TRY_CSS = """document.head.append(
  Object.assign(document.createElement('style'), {textContent: %s}))"""


def add_stylesheet(walk, css: str) -> None:
    walk.page.evaluate(TRY_CSS % json.dumps(css))


def hyprctl(*words: str) -> str:
    env = os.environ | {"XDG_RUNTIME_DIR": str(ROOT[-1] / "runtime")}
    command = ["hyprctl", "-i", "0", *words]
    return subprocess.run(command, env=env, capture_output=True, text=True).stdout


def move_window(walk, workspace: str) -> None:
    move = f'hl.dsp.window.move({{ workspace = "{workspace}", follow = false }})'
    walk.facts.setdefault("moves", []).append(hyprctl("dispatch", move).strip())


def purge(walk) -> None:
    """What Chromium can give back at all: the most a quiet-time purge could save."""
    with walk.stage("purged"):
        walk.page.cdp.call("Memory.simulatePressureNotification", {"level": "critical"})


def hide(walk) -> None:
    shown = json.loads(hyprctl("activeworkspace", "-j"))["name"]
    with walk.stage("hidden", quiet=30):
        move_window(walk, "special:hidden")
    walk.facts["hidden_visibility"] = walk.page.evaluate("document.visibilityState")
    with walk.stage("shown"):
        move_window(walk, shown)
    walk.check_on_screen("shown")


def hidden_pdf(walk) -> None:
    """An open PDF whose tab is not the one showing: what its canvases and layers still cost."""
    with walk.stage("pdf_shown"):
        walk.open_pdf()
    with walk.stage("pdf_tab_hidden"):
        walk.panel("Plan")
    walk.panel("Files")
    walk.close_pdf()


def pdf_deep(walk) -> None:
    """A PDF scrolled well into the document: what the pages the viewer keeps rendered cost."""
    walk.open_pdf()
    with walk.stage("pdf_deep"):
        walk.scroll_pdf()
    walk.facts["pdf_canvas_mb"] = walk.page.evaluate(CANVAS_MB)
    walk.close_pdf()


def fade_ab(walk) -> None:
    """PDF flicks with the scroller's mask and with the painted fade, alternating in one window."""
    walk.open_pdf()
    box = walk.page.point('[data-testid="pdf-scroller"]')
    found = []
    for name in ("mask", "fade", "fade", "mask") * 8:
        css = PAINTED_FADE if name == "fade" else ""
        applied = walk.page.evaluate(SET_FADE % json.dumps(css))
        time.sleep(2)
        walk.page.evaluate("__bench.startFrames()")
        for direction in (-1, 1):
            for _ in range(30):
                walk.page.wheel(box["x"], box["y"], 1200 * direction)
                time.sleep(0.016)
            time.sleep(0.2)
        gaps = walk.page.evaluate("__bench.stopFrames()")["gaps"]
        found.append({"name": name, "mask": applied[:4], "gaps": gaps})
    walk.facts["fade_ab"] = found
    walk.close_pdf()


def graph(walk) -> None:
    with walk.stage("graph"):
        walk.page.click('[data-testid="sidebar-graph"]')
        walk.page.wait_for(
            "!!document.querySelector('[data-testid=graph-page]')", "graph shown"
        )
    with walk.stage("after_graph"):
        walk.lesson = ""
        walk.open_lesson("a")


TRIALS = {
    "purge": purge,
    "hide": hide,
    "hidden_pdf": hidden_pdf,
    "pdf_deep": pdf_deep,
    "fade_ab": fade_ab,
    "graph": graph,
}
