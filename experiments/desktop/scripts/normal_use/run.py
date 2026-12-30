"""Usage (under on.sh): run.py --out DIR name=checkout... See README.md."""

import argparse
import fcntl
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))

import tables  # noqa: E402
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

LOCK = "/tmp/verstehen-heavy.lock"
SCREENS = {"1080p": (1920, 1080, 1.0), "4k": (3840, 2160, 1.5)}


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


def launch(name: str, checkout: Path, scenario: str, screen: str, out: Path, tag: str):
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-normal-"))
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
    sampler = Sampler(app, started)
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
        log = workspace / "app.log"
        if not run and log.exists():
            shutil.copy(log, shots / "app.log")
        shutil.rmtree(workspace, ignore_errors=True)
    run["teardown"] = teardown
    return run


def locked(*args) -> dict:
    """One launch under the lock the laptop's agents share for heavy work."""
    with open(LOCK, "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        return launch(*args)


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
                        run = locked(
                            name, builds[name], scenario, args.screen, args.out, tag
                        )
                    except Exception as error:
                        traceback.print_exc()
                        failures.append(f"{type(error).__name__}: {error}"[:80])
                        if failures.count(failures[-1]) >= 3:
                            raise SystemExit(f"three identical failures: {failures[-1]}")
                        continue
                    run |= {
                        "build": name,
                        "builds": names,
                        "commit": commits[name],
                        "scenario": scenario,
                        "round": number,
                    }
                    text = json.dumps(run).replace(str(Path.home()), "~")
                    raw.write_text(text + "\n")
                    subprocess.run(
                        [sys.executable, str(HERE / "tables.py"), str(args.out)],
                        check=True,
                    )
                    print(f"{tag}: done in {time.monotonic() - began:.0f} s")
                    print((args.out / f"{tag}.md").read_text(), flush=True)


if __name__ == "__main__":
    main()
