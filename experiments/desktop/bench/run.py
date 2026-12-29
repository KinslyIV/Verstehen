"""One app run: seed, launch, walk the scenarios, stop, and save everything as JSON."""

import base64
import json
import shutil
import tempfile
import time
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path

from bench import contention, environment
from bench.cdp import CDP, http_json
from bench.launcher import App, app_environment, free_port, load_variant
from bench.page import Page, StepFailed
from bench.record import Recorder
from bench.renderers import renderer_targets
from bench.sampler import Sampler
from bench.scenarios import COMPOSER, Scenarios, visible
from bench.seed import model_script, seed

HEALTHY_LINE = "Application startup complete"
TRIM_INTERVAL = 300
SUSPEND_TOLERANCE_SECONDS = 1.0


@dataclass
class Options:
    cycles: int = 3
    idle: float = 60
    settle: list[float] = field(default_factory=lambda: [10, 60])
    long: bool = False
    heap_snapshots: bool = False
    screenshots: bool = False

    @property
    def diagnostic(self) -> bool:
        return self.heap_snapshots or self.screenshots


def read(path: Path) -> str:
    return path.read_text(errors="replace") if path.exists() else ""


def log_errors(*logs: Path) -> list[str]:
    lines = [line for log in logs for line in read(log).splitlines()]
    return [
        line[:300]
        for line in lines
        if " ERROR " in line or line.startswith("Traceback") or "has no reply" in line
    ]


def wait_for_start(
    app: App, port: int, log: Path, sampler: Sampler
) -> tuple[dict, dict]:
    """Poll until the window exists, the server is healthy and the page shows the app."""
    started = sampler.origin
    milestones: dict[str, float] = {}
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if (code := app.exit_code()) is not None:
            raise StepFailed(
                f"the app exited with {code} while starting:\n{read(app.output)[-3000:]}"
            )
        elapsed = round((time.monotonic() - started) * 1000)
        if "healthy_ms" not in milestones and HEALTHY_LINE in read(log):
            milestones["healthy_ms"] = elapsed
        try:
            targets = http_json(port, "list")
        except OSError, ValueError:
            targets = []
        assert isinstance(targets, list)
        pages = [t for t in targets if t.get("type") == "page"]
        if pages:
            milestones.setdefault("window_ms", elapsed)
        for target in pages:
            if target.get("url", "").startswith("http://127.0.0.1:"):
                milestones.setdefault("navigated_ms", elapsed)
                if "healthy_ms" in milestones:
                    return milestones, target
        time.sleep(0.02)
    raise StepFailed(f"the app did not start:\n{read(app.output)[-3000:]}")


def suspended_seconds() -> float:
    """Total time this boot spent suspended; it only grows while the machine sleeps."""
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(
        time.CLOCK_MONOTONIC
    )


def write_json(path: Path, value: dict) -> None:
    """Replace atomically, so an interrupted harness never leaves half a result."""
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(value, separators=(",", ":")))
    partial.replace(path)


class RendererWatch:
    """Identify renderers whenever a process not seen before appears."""

    def __init__(self, port: int, sampler: Sampler) -> None:
        self.port = port
        self.sampler = sampler
        self.seen: set[int] = set()
        self.observations: list[dict] = []

    def __call__(self) -> None:
        renderers = {
            p for p, kind in self.sampler.classes().items() if kind == "renderer"
        }
        if renderers - self.seen:
            self.seen |= renderers
            at = round(time.monotonic() - self.sampler.origin, 1)
            self.observations.append({"t": at, **renderer_targets(self.port)})


def scenarios(
    page: Page, record: Recorder, manifest: dict, options: Options, output: Path
) -> None:
    script = Scenarios(page, record, manifest)
    with record.phase("idle", 0):
        page.sleep(options.idle)
    for cycle in range(options.cycles):
        script.cycle(cycle)
        script.close_heavy(cycle, options.settle)
        if options.heap_snapshots and cycle in (0, options.cycles - 1):
            which = "first" if cycle == 0 else "last"
            page.heap_snapshot(output / f"heap-{which}.heapsnapshot")


def wait_for_trim(page: Page, record: Recorder, healthy_ms: float) -> None:
    """Sleep until ten seconds after the backend's next periodic trim."""
    since = record.now() - healthy_ms / 1000
    with record.phase("after-trim", 0):
        page.sleep(TRIM_INTERVAL - since % TRIM_INTERVAL + 10)


def run_once(variant_name: str, options: Options, output: Path) -> dict:
    """Run the whole scenario once; a failed step is saved in `failed`, never as a number."""
    output.mkdir(parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-bench-"))
    data_dir = workspace / "data"
    data_dir.mkdir()
    manifest = seed(data_dir, workspace, options.cycles)
    script_path = workspace / "script.json"
    script_path.write_text(json.dumps(model_script(options.cycles)))
    variant = load_variant(variant_name)
    port = free_port()
    env = app_environment(variant, data_dir, script_path, port)
    app = App(variant, env, workspace / "app.log")
    log = data_dir / "logs" / "verstehen.log"
    result: dict = {
        "schema": 1,
        "kind": "run",
        "variant": variant_name,
        "command": variant.command,
        "variant_env": variant.env,
        "options": asdict(options),
        "diagnostic": options.diagnostic,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "environment": environment.facts(env),
        "seed": manifest["counts"],
        "failed": None,
    }
    busy_before = contention.cores_before()
    asleep = suspended_seconds()
    origin = time.monotonic()
    app.start()
    sampler = Sampler(app, origin)
    sampler.start()
    record = watch = page = cdp = None
    try:
        milestones, target = wait_for_start(app, port, log, sampler)
        result["milestones"] = milestones
        cdp = CDP(target["webSocketDebuggerUrl"])
        page = Page(cdp)
        page.wait_for(visible(COMPOSER), "the app is interactive", 60)
        page.wait_for(
            "new Promise(done => requestAnimationFrame(() => done(true)))", "a frame"
        )
        milestones["interactive_ms"] = round((time.monotonic() - origin) * 1000)
        sampler.take("interactive")
        shots = output / "screenshots" if options.screenshots else None
        if shots:
            shots.mkdir(exist_ok=True)
        record = Recorder(page, sampler, shots)
        watch = RendererWatch(port, sampler)
        watch()
        page.idle = watch
        result["environment"] |= environment.page_facts(page, port)
        page.drain()
        scenarios(page, record, manifest, options, output)
        if options.long:
            wait_for_trim(page, record, milestones["healthy_ms"])
        if errors := [e for e in log_errors(log) if "has no reply" in e]:
            raise StepFailed(f"the model script ran out: {errors[0]}")
    except Exception as error:
        result["failed"] = f"{type(error).__name__}: {error}"
        result["traceback"] = traceback.format_exc()[-3000:]
        if page:
            result["failed_at"] = record.current if record else None
            try:
                shot = page.cdp.call("Page.captureScreenshot", timeout=5)["data"]
                (output / "failure.png").write_bytes(base64.b64decode(shot))
            except Exception:
                pass
    finally:
        sampler.stop()
        if cdp:
            cdp.close()
        result["teardown"] = app.stop()
        result["errors"] = {
            "log": log_errors(log)[:50],
            "page": page.errors[:50] if page else [],
        }
        if result["failed"]:
            result["app_output_tail"] = read(app.output)[-3000:]
            result["log_tail"] = read(log)[-4000:]
        result |= sampler.results()
        if record:
            result |= {
                "phases": record.phases,
                "timings": record.timings,
                "events": record.events,
                "long_tasks": record.long_tasks,
                "frames": record.frame_runs,
            }
        if watch:
            result["renderers"] = watch.observations
        result["launched_pid"] = app.pid
        result["contention"] = contention.assess(
            busy_before, sampler.samples, record.phases if record else []
        )
        shutil.rmtree(workspace, ignore_errors=True)
        result = json.loads(json.dumps(result).replace(str(Path.home()), "~"))
    if (slept := suspended_seconds() - asleep) > SUSPEND_TOLERANCE_SECONDS:
        result["suspended_seconds"] = round(slept, 1)
        result["failed"] = f"the machine was suspended for {slept:.0f} s during the run"
    write_json(output / "run.json", result)
    return result
