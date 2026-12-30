"""Usage (under on.sh): run.py --out DIR name=checkout... See README.md."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

import gate  # noqa: E402
from bench.cdp import CDP, CDPError, http_json  # noqa: E402
from bench.contention import Machine  # noqa: E402
from bench.launcher import (  # noqa: E402
    App,
    Variant,
    app_environment,
    become_subreaper,
    free_port,
)
from bench.page import Page  # noqa: E402
from bench.sampler import Sampler  # noqa: E402
from bench.scenarios import COMPOSER, visible  # noqa: E402
from walk import Walk  # noqa: E402

# /tmp is RAM on this laptop: data dirs, logs and Chromium's scratch files go on disk.
SCRATCH = Path.home() / "bench-artifacts" / "tmp"
SCREENS = {"1080p": (1920, 1080, 1.0), "4k": (3840, 2160, 1.5)}


def gpu_kib(pid: str) -> dict[str, int]:
    """Each DRM client's resident GPU memory, which PSS does not count (system RAM on an APU)."""
    clients = {}
    try:
        descriptors = list(Path(f"/proc/{pid}/fdinfo").iterdir())
    except OSError:
        return clients
    for descriptor in descriptors:
        try:
            lines = descriptor.read_text().splitlines()
        except OSError:
            continue
        fields = dict(line.split(":", 1) for line in lines if ":" in line)
        if client := fields.get("drm-client-id"):
            clients[client.strip()] = sum(
                int(value.split()[0]) * (1024 if "MiB" in value else 1)
                for key, value in fields.items()
                if key in ("drm-resident-vram", "drm-resident-gtt")
            )
    return clients


class GpuSampler(Sampler):
    """Adds GPU memory and the slice's pressure to each sample; a client counts once."""

    def __init__(self, app: App, origin: float) -> None:
        super().__init__(app, origin)
        self._extra = threading.Lock()

    def take(self, label: str | None = None) -> dict:
        sample = super().take(label)
        with self._extra:
            seen: set[str] = set()
            sample["gpu"] = {}
            for pid in sample["procs"]:
                mine = {c: kib for c, kib in gpu_kib(pid).items() if c not in seen}
                seen |= mine.keys()
                if mine:
                    sample["gpu"][pid] = sum(mine.values())
            sample["pressure"] = gate.state()
        return sample


def connect(port: int, app: App) -> Page:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if app.exit_code() is not None:
            break
        try:
            for target in http_json(port, "list"):
                if target["type"] == "page" and "127.0.0.1:" in target["url"]:
                    return Page(CDP(target["webSocketDebuggerUrl"]))
        except OSError, CDPError:
            pass
        time.sleep(0.05)
    raise RuntimeError("the app never showed a page")


def screens() -> list[str]:
    """Every connected connector with its GPU's driver: what the build's EGL rule reads."""
    found = []
    for connector in sorted(Path("/sys/class/drm").glob("card*-*")):
        if (connector / "status").read_text().strip() == "connected":
            card, name = connector.name.split("-", 1)
            driver = Path(f"/sys/class/drm/{card}/device/driver").readlink().name
            found.append(f"{name} ({driver})")
    return found


def launch(name: str, checkout: Path, scenario: str, screen: str, out: Path, tag: str):
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-normal-", dir=SCRATCH))
    python = checkout / "backend" / ".venv" / "bin" / "python"
    home = workspace / "home"
    home.mkdir()
    shots = out / "shots" / tag
    shots.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("VERSTEHEN_")}
    env["VERSTEHEN_DATA_DIR"] = str(workspace / "data")
    subprocess.run(
        [str(python), str(HERE / "seed.py"), str(workspace)], env=env, check=True
    )
    manifest = json.loads((workspace / "manifest.json").read_text())
    port = free_port()
    variant = Variant(
        name,
        [str(python), "-m", "verstehen.desktop"],
        {
            "HOME": str(home),
            "XDG_CONFIG_HOME": "",
            "XDG_DATA_HOME": "",
            "XDG_CACHE_HOME": "",
            "VK_DRIVER_FILES": "",
            "PYTHONPATH": str(HERE / "shim"),
            "VERSTEHEN_SPA_DIR": str(checkout / "app" / "build"),
            "VERSTEHEN_DESKTOP_PORT": str(free_port()),
            "QTWEBENGINE_CHROMIUM_FLAGS": "--allow-sandbox-debugging",
        },
    )
    app = App(
        variant,
        app_environment(
            variant, workspace / "data", workspace / "script.json", port, home
        ),
        workspace / "app.log",
    )
    if not app.scoped:
        raise RuntimeError("systemd-run --user --scope does not work here")
    load = os.getloadavg()[0]
    started = time.monotonic()
    app.start()
    sampler = GpuSampler(app, started)
    run: dict = {}
    try:
        page = connect(port, app)
        page.wait_for(visible(COMPOSER), "the app is interactive", 60)
        startup = (time.monotonic() - started) * 1000
        width, height, scale = SCREENS[screen]
        seen = page.evaluate(
            "[Math.round(screen.width * devicePixelRatio), "
            "Math.round(screen.height * devicePixelRatio), devicePixelRatio, "
            "innerWidth, innerHeight]"
        )
        if seen[:3] != [width, height, scale]:
            raise RuntimeError(f"--screen {screen} but the app sees {seen[:3]}")
        app.cgroup_memory()
        sampler.start()
        walk = Walk(page, sampler, manifest, shots)
        try:
            getattr(walk, scenario)()
        except Exception:
            walk.screenshot("failure")
            raise
        if page.errors:
            print("page errors:", page.errors[:3], flush=True)
        run = {
            "screen": f"{width}x{height} at {scale:g}, window {seen[3]}x{seen[4]}",
            "startup_ms": round(startup),
            "screens": screens(),
            "load": load,
            "machine": Machine().read(),
            "stages": walk.stages,
            "timings": walk.timings,
            "facts": walk.facts,
            "page_errors": page.errors,
        }
        run |= sampler.results()
    finally:
        sampler.stop()
        teardown = app.stop()
        desktop = workspace / "data" / "logs" / "desktop.log"
        if run:
            lines = desktop.read_text().splitlines() if desktop.exists() else []
            run["egl_log"] = [ln.split(": ", 1)[-1] for ln in lines if "EGL" in ln]
        log = workspace / "app.log"
        if not run and log.exists():
            shutil.copy(log, shots / "app.log")
        shutil.rmtree(workspace, ignore_errors=True)
    run["teardown"] = teardown
    return run


def gated(*args) -> tuple[dict, bool]:
    """One launch with room to run; it does not count if it saw memory pressure."""
    with gate.heavy() as before:
        run = launch(*args)
        after = gate.state()
    worst = max(s["pressure"]["slice_some_avg10"] for s in run["samples"])
    run["pressure"] = {"before": before, "after": after, "worst_avg10": worst}
    return run, gate.clear(after) and worst < gate.MAX_AVG10


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("builds", nargs="+", help="name=checkout, each already built")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument(
        "--scenarios", nargs="+", default=["short", "long"], choices=["short", "long"]
    )
    parser.add_argument("--screen", default="1080p", choices=SCREENS)
    args = parser.parse_args()
    builds = {
        name: Path(path).resolve()
        for name, path in (b.split("=", 1) for b in args.builds)
    }
    commits = {
        name: subprocess.check_output(
            ["git", "-C", str(path), "rev-parse", "--short", "HEAD"], text=True
        ).strip()
        for name, path in builds.items()
    }
    (args.out / "raw").mkdir(parents=True, exist_ok=True)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(SCRATCH)
    become_subreaper()
    names, failures = list(builds), []
    for number in range(1, args.rounds + 1):
        shift = (number - 1) % len(names)
        for scenario in args.scenarios:
            for name in names[shift:] + names[:shift]:
                tag = f"{scenario}-r{number}-{name}"
                raw = args.out / "raw" / f"{tag}.json"
                while not raw.exists():
                    print(f"{tag}: waiting for the lock and launching", flush=True)
                    began = time.monotonic()
                    try:
                        run, counts = gated(
                            name, builds[name], scenario, args.screen, args.out, tag
                        )
                    except Exception as error:
                        traceback.print_exc()
                        failures.append(f"{type(error).__name__}: {error}"[:80])
                        if failures.count(failures[-1]) >= 3:
                            raise SystemExit(
                                f"three identical failures: {failures[-1]}"
                            )
                        continue
                    run |= {
                        "build": name,
                        "builds": names,
                        "commit": commits[name],
                        "scenario": scenario,
                        "round": number,
                    }
                    text = json.dumps(run).replace(str(Path.home()), "~")
                    if not counts:
                        rejected = (
                            args.out / "rejected" / f"{tag}-{time.time():.0f}.json"
                        )
                        rejected.parent.mkdir(exist_ok=True)
                        rejected.write_text(text + "\n")
                        print(f"{tag}: saw pressure, not counted: {run['pressure']}")
                        continue
                    raw.write_text(text + "\n")
                    subprocess.run(
                        [sys.executable, str(HERE / "tables.py"), str(args.out)],
                        check=True,
                    )
                    print(f"{tag}: done in {time.monotonic() - began:.0f} s")
                    print((args.out / f"{tag}.md").read_text(), flush=True)


if __name__ == "__main__":
    main()
