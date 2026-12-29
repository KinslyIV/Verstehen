"""Drive the app page with real input events and fail loudly when a step did not happen."""

import json
import time
from collections.abc import Callable
from pathlib import Path

from bench.cdp import CDP, CDPError

INSTRUMENT = (Path(__file__).parent / "instrument.js").read_text()
KEYS = {
    "Enter": {"code": "Enter", "windowsVirtualKeyCode": 13, "text": "\r"},
    "Escape": {"code": "Escape", "windowsVirtualKeyCode": 27},
}


class StepFailed(Exception):
    """A scenario step did not happen; no number from the run may be trusted."""


def js(value: object) -> str:
    return json.dumps(value)


class Page:
    """The app's page target; `idle` runs between polls of every wait."""

    def __init__(self, cdp: CDP) -> None:
        self.cdp = cdp
        self.idle: Callable[[], None] = lambda: None
        self.errors: list[str] = []
        cdp.handlers["Runtime.exceptionThrown"] = self._on_exception
        cdp.call("Runtime.enable")
        cdp.call("Page.enable")
        cdp.call("Performance.enable")
        cdp.call("Page.addScriptToEvaluateOnNewDocument", {"source": INSTRUMENT})
        self.instrument()

    def _on_exception(self, params: dict) -> None:
        detail = params.get("exceptionDetails", {})
        description = detail.get("exception", {}).get("description")
        self.errors.append(str(description or detail.get("text"))[:500])

    def instrument(self) -> None:
        self.evaluate(INSTRUMENT)

    def evaluate(self, expression: str) -> object:
        result = self.cdp.call(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
        )
        if detail := result.get("exceptionDetails"):
            description = detail.get("exception", {}).get("description")
            raise CDPError(f"{description or detail.get('text')} in {expression[:200]}")
        return result["result"].get("value")

    def wait_for(self, expression: str, what: str, timeout: float = 30) -> object:
        deadline = time.monotonic() + timeout
        while True:
            try:
                if value := self.evaluate(expression):
                    return value
            except CDPError as error:
                if time.monotonic() > deadline:
                    raise StepFailed(f"{what}: {error}") from error
            self.idle()
            if time.monotonic() > deadline:
                raise StepFailed(f"{what}: not seen within {timeout:g} s")
            time.sleep(0.05)

    def sleep(self, seconds: float) -> None:
        """Wait while keeping the idle hook and the connection served."""
        deadline = time.monotonic() + seconds
        while (left := deadline - time.monotonic()) > 0:
            time.sleep(min(left, 0.5))
            self.idle()

    def point(
        self, selector: str, name: str | None = None, timeout: float = 30
    ) -> dict:
        """Where to click, once the element is uncovered and has stopped moving."""
        label = f"{selector} {name or ''}".strip()
        call = f"__bench.point({js(selector)}" + (f", {js(name)})" if name else ")")
        deadline = time.monotonic() + timeout
        previous = None
        while True:
            box = self.evaluate(call)
            assert isinstance(box, dict)
            if "error" not in box and box == previous:
                return box
            previous = box
            if time.monotonic() > deadline:
                raise StepFailed(f"cannot click {label}: {box.get('error', 'moving')}")
            self.idle()
            time.sleep(0.1)

    def mouse(self, kind: str, x: float, y: float, **extra: object) -> None:
        self.cdp.call(
            "Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, **extra}
        )

    def click_at(self, x: float, y: float) -> None:
        self.mouse("mouseMoved", x, y)
        self.mouse("mousePressed", x, y, button="left", buttons=1, clickCount=1)
        self.mouse("mouseReleased", x, y, button="left", buttons=0, clickCount=1)

    def click(self, selector: str, name: str | None = None) -> None:
        box = self.point(selector, name)
        self.click_at(box["x"], box["y"])

    def drag(self, start: tuple[float, float], end: tuple[float, float]) -> None:
        self.mouse("mouseMoved", *start)
        self.mouse("mousePressed", *start, button="left", buttons=1, clickCount=1)
        for step in range(1, 9):
            x = start[0] + (end[0] - start[0]) * step / 8
            y = start[1] + (end[1] - start[1]) * step / 8
            self.mouse("mouseMoved", x, y, button="left", buttons=1)
            time.sleep(0.016)
        self.mouse("mouseReleased", *end, button="left", buttons=0, clickCount=1)

    def wheel(self, x: float, y: float, delta_y: float) -> None:
        self.mouse("mouseWheel", x, y, deltaX=0, deltaY=delta_y)

    def press(self, key: str) -> None:
        params = {"key": key, **KEYS[key]}
        self.cdp.call("Input.dispatchKeyEvent", {"type": "keyDown", **params})
        params.pop("text", None)
        self.cdp.call("Input.dispatchKeyEvent", {"type": "keyUp", **params})

    def type(self, text: str) -> None:
        """One key press per character, spaced like fast typing."""
        for character in text:
            self.cdp.call(
                "Input.dispatchKeyEvent",
                {"type": "keyDown", "key": character, "text": character},
            )
            self.cdp.call("Input.dispatchKeyEvent", {"type": "keyUp", "key": character})
            time.sleep(0.02)

    def timed(
        self, condition: str, action: Callable[[], None], what: str, timeout: float = 60
    ) -> float:
        """Run `action`, whose click or key press starts the clock, until `condition` is painted."""
        if self.evaluate(condition):
            raise StepFailed(f"{what}: already true before the action")
        name = f"t{time.monotonic_ns()}"
        self.evaluate(f"__bench.arm({js(name)}, () => ({condition}))")
        action()
        ms = self.wait_for(
            f"__bench.armed[{js(name)}].ms !== null && [__bench.armed[{js(name)}].ms]",
            what,
            timeout,
        )
        self.evaluate(f"delete __bench.armed[{js(name)}]")
        assert isinstance(ms, list)
        return ms[0]

    def drain(self) -> tuple[list[dict], list[dict]]:
        """Take the latency and long task records collected since the last call."""
        records = self.evaluate(
            "[__bench.events.splice(0), __bench.longTasks.splice(0)]"
        )
        assert isinstance(records, list)
        return records[0], records[1]

    def metrics(self) -> dict[str, float]:
        wanted = {
            "JSHeapUsedSize",
            "Nodes",
            "Documents",
            "JSEventListeners",
            "Frames",
        }
        result = self.cdp.call("Performance.getMetrics")
        return {m["name"]: m["value"] for m in result["metrics"] if m["name"] in wanted}

    def heap_snapshot(self, path: Path) -> None:
        with path.open("w") as file:

            def write(params: dict) -> None:
                file.write(params["chunk"])

            self.cdp.handlers["HeapProfiler.addHeapSnapshotChunk"] = write
            self.cdp.call("HeapProfiler.takeHeapSnapshot", timeout=300)
            del self.cdp.handlers["HeapProfiler.addHeapSnapshotChunk"]
