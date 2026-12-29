import asyncio
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit

import pymupdf
from playwright.sync_api import expect, sync_playwright
from pss import snapshot

from verstehen.store.database import open_database
from verstehen.store.graph import GraphChain, GraphNode, GraphStore, ProvenancePoint


async def seed_graph(database, session_id):
    provenance = [ProvenancePoint(session_id=session_id)]
    async with open_database(database) as db, GraphStore(db).transaction() as graph:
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


data = Path(os.environ["VERSTEHEN_DATA_DIR"])
workspace = data / "fixture"
workspace.mkdir()
(workspace / "notes.md").write_text("# Slope\n\nEuler identity: $e^{i\\pi}+1=0$\n")
with pymupdf.open() as document:
    document.new_page().insert_text((40, 80), "Limits describe approach.")
    document.save(workspace / "lecture.pdf")
artifacts = Path(sys.argv[3])
mode = sys.argv[4]
root = int(sys.argv[1])
port = int(sys.argv[2])
for _ in range(60):
    sample = snapshot(root)
    renderers = [
        proc
        for proc in sample["processes"]
        if "--type=renderer" in " ".join(proc.get("argv", []))
    ]
    if renderers and all(
        proc["Seccomp"] == "2"
        and proc["NoNewPrivs"] == "1"
        and "--no-sandbox" not in " ".join(proc["argv"])
        for proc in renderers
    ):
        break
    time.sleep(0.25)
else:
    raise RuntimeError(f"{mode} renderer sandbox was not verified")

with sync_playwright() as playwright:
    browser = playwright.chromium.connect_over_cdp(
        f"http://127.0.0.1:{port}", no_defaults=True
    )
    context = browser.contexts[0]
    page = context.pages[0]
    page.set_default_timeout(12000)
    cdp = context.new_cdp_session(page)
    if mode == "cef":
        expect(page.get_by_text("You are adequately sandboxed.")).to_be_visible(
            timeout=15000
        )
        server = json.loads((artifacts / "bootstrap.json").read_text())
        origin = f"http://127.0.0.1:{server['port']}"
        cookie_set = cdp.send(
            "Network.setCookie",
            {
                "url": origin,
                "name": "verstehen_token",
                "value": server["token"],
                "httpOnly": True,
                "sameSite": "Strict",
                "path": "/",
            },
        )
        assert cookie_set["success"]
        page.goto(origin)

    expect(
        page.get_by_role("textbox", name="What do you want to learn?")
    ).to_be_visible(timeout=20000)
    urls = urlsplit(page.url)
    origin = f"{urls.scheme}://{urls.netloc}"
    cookies = cdp.send("Network.getCookies", {"urls": [origin]})["cookies"]
    cookie = next(item for item in cookies if item["name"] == "verstehen_token")
    assert cookie["httpOnly"] and cookie["sameSite"] == "Strict"
    print(
        f"{mode} renderer Seccomp=2, NoNewPrivs=1; cookie HttpOnly, SameSite=Strict",
        flush=True,
    )

    def api(path, method="GET", body=None):
        response = page.evaluate(
            """async ([path, method, body]) => {
                const args = {method};
                if (body !== null) {
                    args.headers = {'Content-Type': 'application/json'};
                    args.body = JSON.stringify(body);
                }
                const res = await fetch(path, args);
                return {status: res.status, body: await res.json()};
            }""",
            [path, method, body],
        )
        assert response["status"] < 300, response
        return response["body"]

    api(
        "/api/settings",
        "PATCH",
        {
            "models": {
                "strong": {"account": "fake", "model": "fake"},
                "cheap": {"account": "fake", "model": "fake-title"},
                "vision": {"account": "fake", "model": "fake"},
            }
        },
    )
    page.get_by_role("textbox", name="What do you want to learn?").fill(
        "Teach me about derivatives"
    )
    page.get_by_role("button", name="Send", exact=True).click()
    expect(page.get_by_test_id("question-dock")).to_contain_text(
        "What is the slope of a horizontal line?"
    )
    page.screenshot(path=artifacts / f"{mode}-lesson.png", animations="disabled")
    session_id = urlsplit(page.url).path.split("/")[-1]
    time.sleep(3)
    (artifacts / f"{mode}-app-pss.json").write_text(
        json.dumps(snapshot(root), indent=2) + "\n"
    )
    print("Scripted lesson rendered", flush=True)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(
            lambda: asyncio.run(seed_graph(data / "verstehen.db", session_id))
        ).result()
    page.goto(origin + "/graph")
    expect(page.get_by_test_id("graph-canvas")).to_be_visible()
    page.wait_for_function(
        """() => {
            const c = document.querySelector('[data-testid=graph-canvas]');
            return c && c.getContext('2d').getImageData(0, 0, c.width, c.height)
                .data.some((value, i) => i % 4 === 3 && value > 0);
        }"""
    )
    page.screenshot(path=artifacts / f"{mode}-graph.png", animations="disabled")
    print("Seeded graph canvas painted", flush=True)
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
    api("/api/settings", "PATCH", {"terminal": {"gpu_rendering": True}})
    code_id = api("/api/code/sessions", "POST", {"folder": str(workspace)})["id"]
    api(
        f"/api/files/sessions/{code_id}/attachments",
        "POST",
        {"paths": [str(workspace / "notes.md"), str(workspace / "lecture.pdf")]},
    )
    page.goto(origin + f"/session/{code_id}")
    terminal_pane = page.locator("[data-terminal-pane]").first
    expect(terminal_pane).to_have_attribute("data-terminal-ready", "true")
    terminal_pane.click()
    page.keyboard.type("printf 'cef-probe-%s\\n' terminal")
    page.keyboard.press("Enter")
    expect(terminal_pane).to_contain_text("cef-probe-terminal")
    print(
        "xterm terminal output; WebGL canvases:",
        terminal_pane.locator("canvas").evaluate_all(
            "(canvases) => canvases.filter(c => window.probeWebGL.has(c)).length"
        ),
        flush=True,
    )
    if (
        page.get_by_role("button", name="Toggle right panel").get_attribute(
            "aria-expanded"
        )
        != "true"
    ):
        page.get_by_role("button", name="Toggle right panel").click()
    page.get_by_role("tab", name="Files", exact=True).click()
    tree = page.get_by_test_id("file-tree")
    print(tree.aria_snapshot(), flush=True)
    tree.get_by_role("button", name="lecture.pdf", exact=True).click()
    pdf = page.get_by_test_id("pdf-viewer")
    expect(pdf.locator("canvas").first).to_be_visible()
    expect(pdf.locator(".textLayer").first).to_contain_text("Limits describe approach.")
    page.screenshot(path=artifacts / f"{mode}-pdf.png", animations="disabled")
    print("PDF.js canvas and text layer rendered", flush=True)
    if not tree.is_visible():
        page.get_by_role("button", name="Toggle file tree").click()
    tree.get_by_role("button", name="notes.md", exact=True).click()
    expect(page.get_by_test_id("markdown-viewer").locator(".katex")).to_be_visible()
    page.screenshot(path=artifacts / f"{mode}-math.png", animations="disabled")
    print("KaTeX math rendered in the Markdown viewer", flush=True)
