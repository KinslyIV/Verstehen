"""Usage: guard.py CHECKOUT bench ARGS... | guard.py CHECKOUT pdf OUTPUT_DIR.

Runs CHECKOUT's harness, one locked launch at a time, preferring a quiet moment.
"""

import fcntl
import os
import runpy
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
checkout = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(HERE.parent / "observe"), str(checkout / "experiments" / "desktop")]

import observe  # noqa: E402
from bench import compare, contention, run, scenarios, stats  # noqa: E402

# Limits for this 12-thread laptop; the harness's own are meant for two-core Pixal.
BUSY_APP_CORES = 0.5
QUIET_CORES = 4.0
CONTENDED_CORES = 5.0
LOCK = Path("/tmp/verstehen-heavy.lock")  # held for measured launches only
RECHECK_SECONDS = 15
LONGEST_WAIT_SECONDS = 300
contention.MEAN_CORES = contention.PHASE_CORES = CONTENDED_CORES


def app_cpu() -> float:
    """CPU seconds used so far by the user's installed app and its children."""
    return sum(s[2] for pid in observe.tree() if (s := observe.stat(pid)))


def wait_for_quiet() -> dict:
    """Wait, without the lock, for a quiet moment; after five minutes launch anyway."""
    started = time.monotonic()
    while True:
        cpu, since = app_cpu(), time.monotonic()
        machine = contention.cores_before(RECHECK_SECONDS)
        app = max(0.0, app_cpu() - cpu) / (time.monotonic() - since)
        waited = time.monotonic() - started
        quiet = app < BUSY_APP_CORES and machine < QUIET_CORES
        if quiet or waited >= LONGEST_WAIT_SECONDS:
            return {
                "machine_cores": round(machine, 2),
                "user_app_cores": round(app, 3),
                "waited_s": round(waited),
                "launched_anyway": not quiet,
            }
        print(f"busy: machine {machine:.2f}, app {app:.2f} cores", flush=True)


SMAPS = os.environ.get(
    "BENCH_SMAPS_DIR"
)  # raw mappings after each close, kept out of git
close_heavy = scenarios.Scenarios.close_heavy
current = Path()


def dumping_close(script, number, settle):
    close_heavy(script, number, settle)
    target = Path(SMAPS) / current.name
    target.mkdir(parents=True, exist_ok=True)
    for pid, kind in script.record.sampler.classes().items():
        try:
            shutil.copyfile(f"/proc/{pid}/smaps", target / f"{number}.{kind}.{pid}")
        except OSError:
            pass


if SMAPS:
    scenarios.Scenarios.close_heavy = dumping_close

original = run.run_once


def measured(name, options, output):
    cpu, started = app_cpu(), time.monotonic()
    result = original(name, options, output)
    used = max(0.0, app_cpu() - cpu) / (time.monotonic() - started)
    reasons = []
    if (swapped := stats.swapped_mb(result)) > stats.MATERIAL_SWAP_MB:
        reasons.append(f"{swapped:.0f} MB of the app was swapped")
    result["user_app_cores"] = round(used, 3)
    if result["failed"]:  # a retry overwrites the run directory
        print(result.get("traceback", result["failed"]), flush=True)
    if reasons:
        result["contention"]["contended"] = True
        result["contention"]["reasons"] += reasons
    run.write_json(Path(output) / "run.json", result)
    return result


def guarded(name, options, output):
    global current
    current = Path(output)
    before = wait_for_quiet()
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = measured(name, options, output)
    result["load_before_launch"] = before
    run.write_json(Path(output) / "run.json", result)
    return result


run.run_once = compare.run_once = guarded
mode, arguments = sys.argv[2], sys.argv[3:]
if mode == "bench":
    sys.argv = ["bench", *arguments]
    runpy.run_module("bench", run_name="__main__")
else:
    sys.argv = ["pdf_worker_trial.py", "qt", *arguments]
    runpy.run_path(
        str(checkout / "experiments" / "desktop" / "pdf_worker_trial.py"),
        run_name="__main__",
    )
