"""One app run: seed, launch, walk the scenarios, stop, and save everything as JSON."""

import base64
import http.client
import json
import os
import shutil
import tempfile
import time
import traceback
from dataclasses import asdict, dataclass, field
from pathlib import Path

from bench import contention, environment, processes
from bench.cdp import CDP, CDPError, http_json
from bench.launcher import App, app_environment, free_port, load_variant
from bench.page import Page, StepFailed
from bench.record import Recorder
from bench.renderers import renderer_targets
from bench.sampler import Sampler
from bench.scenarios import COMPOSER, Scenarios, Server
from bench.seed import model_script, seed
from bench.study import Probe, Study, study_script

LIFESPAN_LINE = "Application startup complete"
APP_MARKER = "!!document.querySelector('[data-testid=\"sidebar-graph\"]')"
# Resolved by the page itself once the app shows its composer, so startup is not polled.
INTERACTIVE = f"""new Promise((done) => {{
  const ready = () => {APP_MARKER} &&
    [...document.querySelectorAll('{COMPOSER}')].some((box) => box.checkVisibility());
  const observer = new MutationObserver(() => check());
  const check = () => ready() && (observer.disconnect(), requestAnimationFrame(() => done(true)));
  observer.observe(document, {{subtree: true, childList: true, attributes: true}});
  check();
}})"""
TRIM_INTERVAL = 300
SUSPEND_TOLERANCE_SECONDS = 1.0


@dataclass
class Options:
    cycles: int = 2
    idle: float = 20
    settle: list[float] = field(default_factory=lambda: [10, 30])
    long: bool = False
    demo_build: bool = False
    study: bool = False
    repeats: int = 3
    quiet: float = 60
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


def answers(port: int) -> bool:
    """Whether anything on this port answers HTTP, with any status."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
    try:
        connection.request("GET", "/")
        connection.getresponse()
        return True
    except OSError, http.client.HTTPException:
        return False
    finally:
        connection.close()


def shows_the_app(cdp: CDP) -> bool:
    try:
        found = cdp.call(
            "Runtime.evaluate", {"expression": APP_MARKER, "returnByValue": True}, 5
        )
    except CDPError:
        return False
    return bool(found["result"].get("value"))


def wait_for_start(
    app: App, cdp_port: int, log: Path, sampler: Sampler
) -> tuple[dict, Page, int]:
    """The startup milestones, the app's page and its server port, found the same way everywhere."""
    milestones: dict[str, float] = {}
    tree = processes.ProcessTree(os.getpid())
    server_port = None
    targets: dict[str, CDP] = {}
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if (code := app.exit_code()) is not None:
            raise StepFailed(
                f"the app exited with {code} while starting:\n{read(app.output)[-3000:]}"
            )
        elapsed = round((time.monotonic() - sampler.origin) * 1000)
        if "lifespan_log_ms" not in milestones and LIFESPAN_LINE in read(log):
            milestones["lifespan_log_ms"] = elapsed
        if server_port is None:
            listening = processes.listening_ports(tree.read()) - {cdp_port}
            server_port = next((port for port in listening if answers(port)), None)
            if server_port:
                milestones["server_answers_ms"] = round(
                    (time.monotonic() - sampler.origin) * 1000
                )
        else:
            try:
                listed = http_json(cdp_port, "list")
            except OSError, ValueError:
                listed = []
            assert isinstance(listed, list)
            origin = f"http://127.0.0.1:{server_port}/"
            for target in listed:
                if target.get("type") != "page" or not target["url"].startswith(origin):
                    continue
                milestones.setdefault("navigated_ms", elapsed)
                if target["id"] not in targets:
                    targets[target["id"]] = CDP(target["webSocketDebuggerUrl"])
                if shows_the_app(targets[target["id"]]):
                    return milestones, Page(targets[target["id"]]), server_port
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
    """Called between phases only: identifies renderers when a new process has appeared."""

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
    page: Page,
    record: Recorder,
    manifest: dict,
    server: Server,
    options: Options,
    output: Path,
) -> None:
    with record.phase("idle", 0):
        page.sleep(options.idle)
    if options.study:
        study = Study(page, record, manifest, server)
        study.alone()
        for number in range(options.repeats):
            study.together(number, options.quiet)
            study.close_heavy(number, options.settle)
        return
    script = Scenarios(page, record, manifest, server, options.demo_build)
    for cycle in range(options.cycles):
        script.cycle(cycle)
        script.close_heavy(cycle, options.settle)
        if options.heap_snapshots and cycle in (0, options.cycles - 1):
            which = "first" if cycle == 0 else "last"
            page.heap_snapshot(output / f"heap-{which}.heapsnapshot")


def wait_for_trim(page: Page, record: Recorder, lifespan_ms: float) -> None:
    """Sleep until ten seconds after the backend's next periodic trim."""
    since = record.now() - lifespan_ms / 1000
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
    replies = (
        study_script(options.repeats, manifest["scans"])
        if options.study
        else model_script(options.cycles, manifest["scans"], options.demo_build)
    )
    script_path.write_text(json.dumps(replies))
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
        "environment": environment.facts(variant_name, env),
        "seed": manifest["counts"],
        "failed": None,
    }
    busy_before = contention.cores_before()
    asleep = suspended_seconds()
    origin = time.monotonic()
    app.start()
    sampler = Sampler(app, origin)
    sampler.start()
    record = watch = page = probe = None
    try:
        milestones, page, server_port = wait_for_start(app, port, log, sampler)
        result["milestones"] = milestones
        page.await_page(INTERACTIVE, "the app is interactive", 60)
        milestones["interactive_ms"] = round((time.monotonic() - origin) * 1000)
        sampler.take("interactive")
        shots = output / "screenshots" if options.screenshots else None
        if shots:
            shots.mkdir(exist_ok=True)
        watch = RendererWatch(port, sampler)
        record = Recorder(page, sampler, shots, watch)
        watch()
        result["environment"] |= environment.page_facts(page, port)
        result["environment"]["window_system"] = environment.window_system(
            list(sampler.classes())
        )
        cookies = page.cdp.call(
            "Network.getCookies", {"urls": [f"http://127.0.0.1:{server_port}/"]}
        )["cookies"]
        cookie = "; ".join(f"{c['name']}={c['value']}" for c in cookies)
        page.drain()
        server = Server(server_port, cookie, data_dir)
        if options.study:
            probe = Probe(server_port, cookie, origin)
            probe.start()
        scenarios(page, record, manifest, server, options, output)
        if options.long:
            wait_for_trim(page, record, milestones["lifespan_log_ms"])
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
        if probe:
            probe.stop()
            result["probe"] = probe.samples
        sampler.stop()
        if page:
            page.cdp.close()
        result["teardown"] = app.stop()
        result["errors"] = {
            "log": log_errors(log)[:50],
            "page": page.errors[:50] if page else [],
        }
        if result["failed"]:
            result["app_output_tail"] = read(app.output)[-3000:]
            # The study's health probe would otherwise fill the tail.
            lines = read(log).splitlines(keepends=True)
            result["log_tail"] = "".join(x for x in lines if "/api/health" not in x)[
                -4000:
            ]
        result |= sampler.results()
        if record:
            result |= {
                "phases": record.phases,
                "timings": record.timings,
                "events": record.events,
                "long_tasks": record.long_tasks,
                "frames": record.frame_runs,
                "updates": record.update_runs,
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
