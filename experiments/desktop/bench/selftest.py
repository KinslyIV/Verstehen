"""Show on this machine that a slow handler, a leak and a missing step are all seen."""

import json
import shutil
import tempfile
import time
from pathlib import Path
from statistics import median

from bench.cdp import CDP
from bench.launcher import App, app_environment, free_port, load_variant
from bench.page import Page, StepFailed
from bench.run import read, wait_for_start
from bench.sampler import Sampler
from bench.scenarios import COMPOSER, visible
from bench.seed import model_script, seed

SLOW_MS = 150
LEAK_MB = 80


def click_latency(page: Page) -> float:
    page.drain()
    for _ in range(8):
        page.click(COMPOSER)
        page.sleep(0.4)
    events, _ = page.drain()
    return median(e["ms"] for e in events if e["type"] == "click")


def app_pss_mb(sampler: Sampler) -> float:
    sample = sampler.take()
    classes = sampler.classes()
    return (
        sum(v[0] for p, v in sample["procs"].items() if classes[int(p)] == "renderer")
        / 1024
    )


def smaps_sum_kb(pid: str) -> int:
    """PSS added up over every mapping: a second kernel path to check the rollup against."""
    text = Path(f"/proc/{pid}/smaps").read_text()
    return sum(
        int(line.split()[1]) for line in text.splitlines() if line.startswith("Pss:")
    )


def selftest(variant_name: str) -> bool:
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-selftest-"))
    data_dir = workspace / "data"
    data_dir.mkdir()
    seed(data_dir, workspace, 0)
    script = workspace / "script.json"
    script.write_text(json.dumps(model_script(0)))
    port = free_port()
    variant = load_variant(variant_name)
    app = App(
        variant, app_environment(variant, data_dir, script, port), workspace / "app.log"
    )
    app.start()
    sampler = Sampler(app, time.monotonic())
    sampler.start()
    checks: list[tuple[str, bool, str]] = []
    try:
        _, target = wait_for_start(
            app, port, data_dir / "logs" / "verstehen.log", sampler
        )
        page = Page(CDP(target["webSocketDebuggerUrl"]))
        page.wait_for(visible(COMPOSER), "the app is interactive", 60)
        page.sleep(5)

        sample = sampler.take()
        for pid, values in sample["procs"].items():
            if values[0] > 20_000:
                other = smaps_sum_kb(pid)
                checks.append(
                    (
                        "rollup PSS matches smaps",
                        abs(other - values[0]) < 0.03 * other + 512,
                        f"pid {pid}: {values[0]} kB rollup, {other} kB summed",
                    )
                )

        fast = click_latency(page)
        page.evaluate(
            f"addEventListener('click', () => {{ const end = performance.now() + {SLOW_MS}; "
            "while (performance.now() < end); }, true)"
        )
        slow = click_latency(page)
        checks.append(
            (
                f"a {SLOW_MS} ms click handler shows",
                slow - fast >= SLOW_MS * 0.8,
                f"click→paint {fast:.0f} → {slow:.0f} ms",
            )
        )
        _, tasks = page.drain()
        page.click(COMPOSER)
        page.sleep(0.5)
        _, tasks = page.drain()
        checks.append(
            (
                "it is recorded as a long task",
                any(t["ms"] >= SLOW_MS * 0.8 for t in tasks),
                f"{[round(t['ms']) for t in tasks]} ms",
            )
        )

        before = app_pss_mb(sampler)
        page.evaluate(
            f"window.__leak = Array.from({{length: {LEAK_MB}}}, () => new Uint8Array(2 ** 20).fill(1)); 1"
        )
        page.sleep(2)
        after = app_pss_mb(sampler)
        checks.append(
            (
                f"a {LEAK_MB} MB leak shows",
                after - before >= LEAK_MB * 0.8,
                f"renderer PSS {before:.0f} → {after:.0f} MB",
            )
        )

        try:
            page.wait_for("!!document.querySelector('#not-there')", "a missing step", 1)
            checks.append(("a missing step fails", False, "it passed"))
        except StepFailed as error:
            checks.append(("a missing step fails", True, str(error)))
        try:
            page.timed("true", lambda: None, "an already true condition")
            checks.append(("an already true step fails", False, "it passed"))
        except StepFailed as error:
            checks.append(("an already true step fails", True, str(error)))
    except Exception as error:
        checks.append(("self-test ran", False, f"{error}\n{read(app.output)[-1000:]}"))
    finally:
        sampler.stop()
        app.stop()
        shutil.rmtree(workspace, ignore_errors=True)
    for name, passed, detail in checks:
        print(f"{'ok  ' if passed else 'FAIL'} {name}: {detail}")
    return all(passed for _, passed, _ in checks)
