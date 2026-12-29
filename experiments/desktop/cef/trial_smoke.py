"""Check the real app in CEF on an X11 test display with offline fixtures."""

import asyncio
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import pymupdf
from playwright.sync_api import expect, sync_playwright
from pss import snapshot
from trial_check import ROOT, api, launch, start_lesson, write_json
from x11 import resize_window

from verstehen.store.database import open_database
from verstehen.store.entries import AssistantEntry, EntriesStore, MarkerEntry, TextPart
from verstehen.store.graph import GraphChain, GraphNode, GraphStore, ProvenancePoint


async def seed_graph_and_transcript(database, session_id):
    demo_script = json.loads((ROOT / "app/verify/scripts/job-demo.json").read_text())
    demo_html = next(
        call["arguments"]["html"]
        for step in demo_script
        for call in step.get("tool_calls", [])
        if call["name"] == "write_demo"
    )
    math = AssistantEntry(parts=[TextPart(text="Euler identity\n\n$$e^{i\\pi}+1=0$$")])
    demo = MarkerEntry(
        marker_type="subagent-steer",
        content="Secant slope demo",
        details={
            "kind": "demo",
            "result": {"title": "Secant slope", "html": demo_html},
        },
    )
    provenance = [ProvenancePoint(session_id=session_id)]
    async with open_database(database) as db:
        await EntriesStore(db).append(
            session_id,
            [
                math,
                demo,
                *[
                    AssistantEntry(
                        parts=[
                            TextPart(text=f"Tutor passage {index}\n\n" + "Slope. " * 90)
                        ]
                    )
                    for index in range(12)
                ],
            ],
        )
        async with GraphStore(db).transaction() as graph:
            for index, name in enumerate(("Slope", "Secant line", "Derivative")):
                graph.nodes.append(
                    GraphNode(
                        id=f"n_probe_{index}",
                        name=name,
                        statement=name,
                        provenance=provenance,
                    )
                )
            graph.chains.append(
                GraphChain(
                    id="arg_probe",
                    premises=["n_probe_0", "n_probe_1"],
                    conclusion="n_probe_2",
                    provenance=provenance,
                )
            )


def screenshot(page, results, name):
    page.screenshot(path=results / f"{name}.png", animations="disabled")


def document_checks(page, origin, data, results):
    workspace = data / "fixture"
    workspace.mkdir()
    with pymupdf.open() as document:
        document.new_page().insert_text((40, 80), "Limits describe approach.")
        document.save(workspace / "lecture.pdf")
    page.add_init_script(
        """{
            const getContext = HTMLCanvasElement.prototype.getContext;
            window.probeWebGL = new WeakSet();
            HTMLCanvasElement.prototype.getContext = function(type, ...args) {
                const context = getContext.call(this, type, ...args);
                if (context && (type === 'webgl2' || type === 'webgl')) probeWebGL.add(this);
                return context;
            };
        }"""
    )
    api(page, "/api/settings", "PATCH", {"terminal": {"gpu_rendering": True}})
    code_id = api(page, "/api/code/sessions", "POST", {"folder": str(workspace)})["id"]
    api(
        page,
        f"/api/files/sessions/{code_id}/attachments",
        "POST",
        {"paths": [str(workspace / "lecture.pdf")]},
    )
    page.goto(origin + f"/session/{code_id}")
    terminal = page.locator("[data-terminal-pane]").first
    expect(terminal).to_have_attribute("data-terminal-ready", "true")
    terminal.click()
    page.keyboard.type("printf 'cef-smoke-%s\\n' terminal")
    page.keyboard.press("Enter")
    expect(terminal).to_contain_text("cef-smoke-terminal")
    canvases = terminal.locator("canvas").evaluate_all(
        "(canvases) => canvases.filter(c => window.probeWebGL.has(c)).length"
    )
    print(f"xterm printed command output with {canvases} WebGL canvases", flush=True)
    screenshot(page, results, "xterm")
    panel = page.get_by_role("button", name="Toggle right panel")
    if panel.get_attribute("aria-expanded") != "true":
        panel.click()
    page.get_by_role("tab", name="Files", exact=True).click()
    page.get_by_test_id("file-tree").get_by_role(
        "button", name="lecture.pdf", exact=True
    ).click()
    pdf = page.get_by_test_id("pdf-viewer")
    expect(pdf.locator("canvas").first).to_be_visible()
    expect(pdf.locator(".textLayer").first).to_contain_text("Limits describe approach.")
    screenshot(page, results, "pdf")


def transcript_checks(page, results):
    viewport = page.locator('[data-slot="message-scroller-viewport"]')
    amount_before = viewport.evaluate("(element) => element.scrollTop")
    box = viewport.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    down = viewport.evaluate(
        "(el) => el.scrollHeight - el.clientHeight - el.scrollTop > 5"
    )
    page.mouse.wheel(0, 400 if down else -400)
    page.wait_for_function(
        """before => Math.abs(document.querySelector(
            '[data-slot="message-scroller-viewport"]').scrollTop - before) > 5""",
        arg=amount_before,
    )
    print("Mouse wheel moved the lesson transcript", flush=True)
    screenshot(page, results, "scroll")
    math = page.locator(".katex").first
    math.scroll_into_view_if_needed()
    expect(math).to_be_visible()
    screenshot(page, results, "math")
    card = page.get_by_test_id("demo-card")
    card.scroll_into_view_if_needed()
    frame = card.frame_locator('[data-testid="demo-iframe"]')
    expect(frame.locator("#out")).to_have_text("slope = 4.00")
    frame.locator("#x").fill("2")
    expect(frame.locator("#out")).to_have_text("slope = 3.00")
    screenshot(page, results, "demo")
    print("Checked-in demo card rendered and slider updated the result", flush=True)


def clipboard_check(page, results):
    message = page.get_by_text("Teach me about derivatives", exact=True)
    message.scroll_into_view_if_needed()
    message.hover()
    copy = page.get_by_test_id("copy-message-button").filter(visible=True).first
    copy.click()
    page.evaluate("""() => {
        const input = document.createElement('textarea');
        document.body.append(input);
        input.focus();
    }""")
    page.keyboard.press("Control+v")
    expect(page.locator("body > textarea").last).to_have_value(
        re.compile("Teach me about derivatives")
    )
    (results / "clipboard.txt").write_text("Copy reply, then native paste: passed\n")
    page.locator("body > textarea").last.evaluate("(input) => input.remove()")


def smoke(playwright, results):
    log = results / "cef.log"
    with launch(playwright, "cef", log) as (proc, browser, page, data):
        context = browser.contexts[0]
        cookie = next(
            row for row in context.cookies(page.url) if row["name"] == "verstehen_token"
        )
        assert cookie["httpOnly"] and cookie["sameSite"] == "Strict"
        assert not page.evaluate("document.cookie.includes('verstehen_token')")
        assert page.evaluate("typeof gc") == "function"
        assert page.evaluate("[innerWidth, innerHeight]") == [1280, 800]
        assert "127.0.0.1" in page.url
        start_lesson(page)
        print("Typed and sent a lesson. Scripted question rendered.", flush=True)
        screenshot(page, results, "lesson")
        clipboard_check(page, results)
        lesson = urlsplit(page.url)
        origin = f"{lesson.scheme}://{lesson.netloc}"
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(
                lambda: asyncio.run(
                    seed_graph_and_transcript(
                        data / "verstehen.db", lesson.path.rsplit("/", 1)[-1]
                    )
                )
            ).result(timeout=10)
        page.reload()
        transcript_checks(page, results)

        page.goto(origin + "/graph")
        expect(page.get_by_test_id("graph-canvas")).to_be_visible()
        page.wait_for_function("""() => {
            const c = document.querySelector('[data-testid=graph-canvas]');
            return c && c.getContext('2d').getImageData(0, 0, c.width, c.height)
                .data.some((value, i) => i % 4 === 3 && value > 0);
        }""")
        screenshot(page, results, "graph")
        document_checks(page, origin, data, results)

        handle = re.search(r"CEF X11 window=(0x[0-9a-f]+)", log.read_text()).group(1)
        resize_window(int(handle, 16), 1024, 700)
        page.wait_for_function("() => innerWidth === 1024 && innerHeight === 700")
        screenshot(page, results, "resize")
        for path in ("pick-files", "pick-folder", "notes/pick-open", "notes/pick-new"):
            status, body = page.evaluate(
                """async path => {
                    const response = await fetch('/api/files/' + path, { method: 'POST' });
                    return [response.status, await response.json()];
                }""",
                path,
            )
            assert (status, body) == (503, {"error": "not available in the CEF trial"})
        print("File, folder and note pickers returned the CEF trial error", flush=True)
        page.evaluate("""() => {
            const original = window.saveNotesForClose;
            let calls = 0;
            window.saveNotesForClose = () => {
                console.log('Close notes poll ' + ++calls);
                return calls < 4 ? 'saving' : original?.() ?? 'ready';
            };
        }""")
        console = []
        page.on("console", lambda message: console.append(message.text))
        children = [row["pid"] for row in snapshot(proc.pid)["processes"]][1:]
        proc.terminate()
        deadline = time.monotonic() + 14
        while proc.poll() is None and time.monotonic() < deadline:
            try:
                page.wait_for_timeout(100)
            except Exception:
                break
        assert proc.wait(5) == 0
        assert "Close notes poll 4" in console, console
        assert_reaped(children)
        print("SIGTERM waited for four notes polls and reaped descendants", flush=True)


def assert_reaped(children):
    deadline = time.monotonic() + 13
    alive = children
    while alive and time.monotonic() < deadline:
        alive = [pid for pid in alive if Path(f"/proc/{pid}/stat").is_file()]
        if alive:
            time.sleep(0.1)
    assert not alive, {pid: Path(f"/proc/{pid}/stat").read_text() for pid in alive}


def kill_test(playwright, results):
    with launch(playwright, "cef", results / "cef-kill.log") as (proc, _, page, data):
        code_id = api(page, "/api/code/sessions", "POST", {"folder": str(data)})["id"]
        page.goto(page.url.rstrip("/") + f"/session/{code_id}")
        expect(page.locator("[data-terminal-pane]").first).to_have_attribute(
            "data-terminal-ready", "true"
        )
        sample = snapshot(proc.pid)
        write_json(results / "cef-before-kill.json", sample)
        children = [row["pid"] for row in sample["processes"]][1:]
        proc.kill()
        proc.wait(5)
        assert_reaped(children)
        print("SIGKILL left no surviving descendants", flush=True)


if __name__ == "__main__":
    results = Path(sys.argv[1]).resolve()
    results.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        if "--kill" in sys.argv:
            kill_test(playwright, results)
        else:
            smoke(playwright, results)
