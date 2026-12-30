"""What Chromium says it holds: a memory-infra dump of every process and the page's layer tree."""

import time

from bench.cdp import CDP, CDPError, http_json


def memory_dump(port: int) -> dict[str, dict[str, float]]:
    """MB per allocator per process, from one detailed memory-infra dump."""
    browser = CDP(http_json(port, "version")["webSocketDebuggerUrl"])
    events: list[dict] = []
    browser.handlers["Tracing.dataCollected"] = lambda p: events.extend(p["value"])
    config = {
        "includedCategories": ["disabled-by-default-memory-infra"],
        "excludedCategories": ["*"],
        "memoryDumpConfig": {"triggers": []},
    }
    browser.call("Tracing.start", {"traceConfig": config})
    browser.call("Tracing.requestMemoryDump", {"levelOfDetail": "detailed"}, 60)
    browser.call("Tracing.end")
    browser.wait_event("Tracing.tracingComplete", 60)
    browser.close()
    names = {e["pid"]: e["args"]["name"] for e in events if e["name"] == "process_name"}
    dumps: dict[str, dict[str, float]] = {}
    for event in events:
        allocators = event.get("args", {}).get("dumps", {}).get("allocators")
        if not allocators:
            continue
        process = dumps.setdefault(f"{names.get(event['pid'], '?')} {event['pid']}", {})
        for name, dump in allocators.items():
            size = dump.get("attrs", {}).get("size")
            if size and size["units"] == "bytes":
                process[name] = round(int(size["value"], 16) / 2**20, 2)
    return dumps


# A layer tree is only sent with a commit: add an invisible layer and remove it again.
COMMIT = """new Promise((done) => {
  const probe = document.body.appendChild(document.createElement('div'));
  probe.style.cssText = 'position:fixed;width:1px;height:1px;opacity:0;will-change:transform';
  requestAnimationFrame(() => requestAnimationFrame(() => { probe.remove(); done(); }));
})"""


def layers(page: CDP) -> list[dict]:
    """Every composited layer: its element, size in CSS pixels, and why it has its own."""
    seen: list[dict] = []

    def keep(params: dict) -> None:
        if params.get("layers"):
            seen[:] = params["layers"]

    page.handlers["LayerTree.layerTreeDidChange"] = keep
    page.call("DOM.enable")
    page.call("DOM.getDocument", {"depth": -1, "pierce": True}, 60)
    page.call("LayerTree.enable")
    deadline = time.monotonic() + 5
    while not seen and time.monotonic() < deadline:
        page.call("Runtime.evaluate", {"expression": COMMIT, "awaitPromise": True})
        time.sleep(0.1)
    found = []
    for layer in seen:
        reasons = page.call(
            "LayerTree.compositingReasons", {"layerId": layer["layerId"]}
        )
        found.append(
            {
                "element": describe(page, layer.get("backendNodeId")),
                "width": layer["width"],
                "height": layer["height"],
                "draws": layer["drawsContent"],
                "why": reasons.get("compositingReasonIds", []),
            }
        )
    page.call("LayerTree.disable")
    page.call("DOM.disable")
    del page.handlers["LayerTree.layerTreeDidChange"]
    return found


def describe(page: CDP, node: int | None) -> str:
    if node is None:
        return ""
    try:
        found = page.call("DOM.describeNode", {"backendNodeId": node})["node"]
    except CDPError:
        return "?"
    pairs = found.get("attributes", [])
    attributes = dict(zip(pairs[::2], pairs[1::2], strict=True))
    label = attributes.get("data-testid") or attributes.get("data-slot") or ""
    style = attributes.get("class", "")[:80]
    return f"{found['nodeName'].lower()} {label} .{style}".strip()
