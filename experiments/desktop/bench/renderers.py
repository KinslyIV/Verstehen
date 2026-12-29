"""Which target each renderer process hosts, so a second renderer can be named."""

from bench.cdp import CDP, CDPError, http_json

BUSY_MS = 40
BUSY = f"(() => {{ const end = performance.now() + {BUSY_MS}; while (performance.now() < end); }})()"


def cpu_times(browser: CDP) -> dict[int, float]:
    processes = browser.call("SystemInfo.getProcessInfo")["processInfo"]
    return {p["id"]: p["cpuTime"] for p in processes if p["type"] == "renderer"}


def winner(before: dict[int, float], after: dict[int, float]) -> int | None:
    """The renderer whose clock moved by the busy loop, or None when that is not clear."""
    moved = sorted(((after[p] - before.get(p, 0), p) for p in after), reverse=True)
    if not moved or moved[0][0] < BUSY_MS / 1000 * 0.6:
        return None
    if len(moved) > 1 and moved[1][0] > moved[0][0] / 2:
        return None
    return moved[0][1]


def by_elimination(hosted: list[dict], renderers: set[int]) -> None:
    """One target still unplaced and one renderer unclaimed belong together."""
    unplaced = [entry for entry in hosted if entry.get("pid") is None]
    unclaimed = renderers - {entry.get("pid") for entry in hosted}
    if len(unplaced) == 1 and len(unclaimed) == 1:
        unplaced[0] |= {"pid": unclaimed.pop(), "by": "elimination"}


def renderer_targets(port: int) -> dict:
    """Keep each page busy for a moment (below the long task limit) and see whose CPU rose."""
    version = http_json(port, "version")
    assert isinstance(version, dict)
    browser = CDP(version["webSocketDebuggerUrl"])
    hosted = []
    try:
        for target in browser.call("Target.getTargets")["targetInfos"]:
            if target["type"] not in ("page", "iframe"):
                continue
            entry = {"type": target["type"], "url": target["url"][:120]}
            try:
                session = browser.call(
                    "Target.attachToTarget",
                    {"targetId": target["targetId"], "flatten": True},
                )["sessionId"]
                before = cpu_times(browser)
                browser.call("Runtime.evaluate", {"expression": BUSY}, 5, session)
                entry["pid"] = winner(before, cpu_times(browser))
                browser.call("Target.detachFromTarget", {"sessionId": session})
            except CDPError as error:
                entry["error"] = str(error)[:200]
            hosted.append(entry)
        by_elimination(hosted, set(cpu_times(browser)))
    except CDPError as error:
        return {"error": str(error)}
    finally:
        browser.close()
    return {"targets": hosted}
