"""Collect what happened in each named phase: marks, timings, page latency and page memory."""

import base64
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from bench.page import Page, StepFailed, js
from bench.sampler import Sampler


class Recorder:
    """Owns the run's phase list; each phase ends with a labelled sample of the whole tree."""

    def __init__(
        self,
        page: Page,
        sampler: Sampler,
        screenshots: Path | None = None,
        between: Callable[[], None] = lambda: None,
    ) -> None:
        self.page = page
        self.sampler = sampler
        self.screenshots = screenshots
        self.between = between
        self.phases: list[dict] = []
        self.timings: list[dict] = []
        self.events: list[dict] = []
        self.long_tasks: list[dict] = []
        self.frame_runs: list[dict] = []
        self.update_runs: list[dict] = []
        self.current = {"phase": "startup", "cycle": 0}

    def now(self) -> float:
        return round(time.monotonic() - self.sampler.origin, 3)

    def screenshot(self, name: str) -> None:
        """Only in diagnostic runs: capturing allocates memory in the app."""
        if not self.screenshots:
            return
        shot = self.page.cdp.call("Page.captureScreenshot")["data"]
        label = f"{len(self.phases):02d}-{name}-{self.current['cycle']}.png"
        (self.screenshots / label).write_bytes(base64.b64decode(shot))

    def mark(self, name: str) -> None:
        """A labelled sample of the whole tree in the middle of the current phase."""
        self.sampler.take(f"{name}:{self.current['cycle']}")

    def timing(self, name: str, ms: float) -> None:
        self.timings.append({**self.current, "name": name, "ms": round(ms, 1)})

    def drain(self) -> None:
        events, long_tasks = self.page.drain()
        self.events += [{**self.current, **event} for event in events]
        self.long_tasks += [{**self.current, "ms": task["ms"]} for task in long_tasks]

    @contextmanager
    def frames(self, name: str) -> Iterator[None]:
        """Record every animation frame gap while the block runs."""
        self.page.evaluate("__bench.startFrames()")
        yield
        run = self.page.evaluate("__bench.stopFrames()")
        assert isinstance(run, dict)
        self.frame_runs.append(
            {**self.current, "name": name, "gaps": [round(g, 1) for g in run["gaps"]]}
        )

    @contextmanager
    def updates(self, name: str, root: str) -> Iterator[None]:
        """Record the gaps between text changes under `root` while the block runs."""
        self.page.evaluate(f"__bench.startUpdates({js(name)}, {js(root)})")
        yield
        gaps = self.page.evaluate(f"__bench.stopUpdates({js(name)})")
        assert isinstance(gaps, list)
        self.update_runs.append(
            {**self.current, "name": name, "gaps": [round(g, 1) for g in gaps]}
        )

    @contextmanager
    def phase(self, name: str, cycle: int) -> Iterator[None]:
        self.current = {"phase": name, "cycle": cycle}
        entry: dict = {"name": name, "cycle": cycle, "start": self.now()}
        self.phases.append(entry)
        yield
        if (code := self.sampler.app.exit_code()) is not None:
            raise StepFailed(f"the app exited with {code} during {name}")
        entry["end"] = self.sampler.take(f"{name}:{cycle}")["t"]
        self.drain()
        entry["page"] = self.page.metrics()
        self.screenshot(name)
        self.between()
