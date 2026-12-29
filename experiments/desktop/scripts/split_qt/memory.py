"""Alternating launches of both desktops: startup milestones and idle PSS of one tree sample.

Run from the repository root: `python -m experiments.desktop.scripts.split_qt.memory OUT.json`."""

import json
import os
import re
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from backend.tests.shell.split_support import REPOSITORY, descendants, read_proc

VARIANTS = {"qt": "verstehen.desktop", "split-qt": "verstehen.desktop.split"}
RUNS = 5
IDLE_SECONDS = 30
MILESTONES = {
    "server_ready_s": r"Application startup complete",
    "page_first_request_s": r'"GET /api/sessions HTTP',
}


def role(command: str) -> str:
    """Which part of the app a process is, from its command line."""
    if "--type=" in command:
        return "chromium " + command.split("--type=")[1].split()[0]
    if "split.backend" in command:
        return "backend"
    if "-m verstehen.desktop" in command:
        return "shell" if "desktop.split" in command else "single process"
    return "other"


def pss_kib(pid: int) -> int:
    rollup = read_proc(pid, "smaps_rollup").decode()
    found = re.search(r"^Pss:\s+(\d+)", rollup, re.MULTILINE)
    assert found, f"cannot read the memory of {pid}"
    return int(found[1])


def sample(root: int) -> list[dict[str, object]]:
    processes = []
    for pid in [root, *descendants(root)]:
        command = read_proc(pid, "cmdline").replace(b"\0", b" ").decode()
        processes.append({"role": role(command), "pss_mib": pss_kib(pid) / 1024})
    return processes


def logged_at(line: str) -> float:
    return datetime.strptime(line[:23], "%Y-%m-%d %H:%M:%S,%f").timestamp()


def run_once(variant: str, scratch: Path) -> dict[str, object]:
    data = Path(tempfile.mkdtemp(dir=scratch))
    script = data / "script.json"
    script.write_text("[]")
    environment = {
        **os.environ,
        "VERSTEHEN_DATA_DIR": str(data / "data"),
        "VERSTEHEN_FAKE_MODEL_SCRIPT": str(script),
        "VERSTEHEN_SPA_DIR": str(REPOSITORY / "app" / "build"),
        "QT_QPA_PLATFORM": "offscreen",
        "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --no-sandbox",
    }
    log = data / "data" / "logs" / "verstehen.log"
    launched = time.time()
    app = subprocess.Popen(
        [sys.executable, "-m", VARIANTS[variant]],
        cwd=REPOSITORY,
        env=environment,
        stderr=subprocess.DEVNULL,
    )
    try:
        result: dict[str, object] = {"variant": variant}
        deadline = time.monotonic() + 90
        while len(result) <= len(MILESTONES):
            assert time.monotonic() < deadline, f"{variant} did not start: {result}"
            lines = log.read_text().splitlines() if log.exists() else []
            for name, pattern in MILESTONES.items():
                line = next((line for line in lines if re.search(pattern, line)), None)
                if line:
                    result[name] = round(logged_at(line) - launched, 3)
            time.sleep(0.05)
        time.sleep(IDLE_SECONDS)
        result["processes"] = sample(app.pid)
    finally:
        app.send_signal(signal.SIGTERM)
        app.wait(30)
    return result


def summarize(runs: list[dict]) -> dict[str, dict]:
    summary = {}
    for variant in VARIANTS:
        mine = [run for run in runs if run["variant"] == variant]
        roles = sorted({p["role"] for run in mine for p in run["processes"]})
        values = {name: [run[name] for run in mine] for name in MILESTONES} | {
            f"pss_mib {role_name}": [
                sum(p["pss_mib"] for p in run["processes"] if p["role"] == role_name)
                for run in mine
            ]
            for role_name in roles
        }
        values["pss_mib total"] = [
            sum(p["pss_mib"] for p in run["processes"]) for run in mine
        ]
        summary[variant] = {
            name: {
                "median": round(statistics.median(found), 2),
                "min": round(min(found), 2),
                "max": round(max(found), 2),
            }
            for name, found in values.items()
        }
    return summary


def main(output: Path) -> None:
    runs = []
    with tempfile.TemporaryDirectory(prefix="split-qt-memory-") as scratch:
        for number in range(RUNS):
            order = list(VARIANTS) if number % 2 == 0 else list(VARIANTS)[::-1]
            for variant in order:
                runs.append(run_once(variant, Path(scratch)))
                print(variant, number, file=sys.stderr, flush=True)
    result = {
        "idle_seconds": IDLE_SECONDS,
        "load_average_at_end": os.getloadavg(),
        "flags": "offscreen --disable-gpu --no-sandbox",
        "summary": summarize(runs),
        "runs": runs,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=1) + "\n")
    print(json.dumps(result["summary"], indent=1))


main(Path(sys.argv[1]))
