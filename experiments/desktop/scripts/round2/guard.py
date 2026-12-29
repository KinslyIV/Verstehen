"""Usage: guard.py CHECKOUT bench ARGS... | guard.py CHECKOUT pdf OUTPUT_DIR.

Runs CHECKOUT's harness, launching only while the installed app is idle and the machine quiet.
"""

import fcntl
import runpy
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
checkout = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(HERE.parent / "observe"), str(checkout / "experiments" / "desktop")]

import observe  # noqa: E402
from bench import compare, contention, run, stats  # noqa: E402  # noqa: E402

BUSY_APP_CORES = 0.05
LOCK = Path("/tmp/verstehen-heavy.lock")  # shared with the other agent on this machine
QUIET_CORES = 0.35
PAUSE_SECONDS = 180


def app_cpu() -> float:
    """CPU seconds used so far by the user's installed app and its children."""
    return sum(s[2] for pid in observe.tree() if (s := observe.stat(pid)))


def app_cores(seconds: float = 30) -> float:
    before = app_cpu()
    time.sleep(seconds)
    return max(0.0, app_cpu() - before) / seconds


def wait_until_free() -> None:
    while True:
        if (used := app_cores()) >= BUSY_APP_CORES:
            print(f"the user's app uses {used:.2f} cores; pausing", flush=True)
        elif (used := contention.cores_before(20)) >= QUIET_CORES:
            print(f"the machine uses {used:.2f} cores; pausing", flush=True)
        else:
            return
        time.sleep(PAUSE_SECONDS)


original = run.run_once


def measured(name, options, output):
    wait_until_free()
    cpu, started = app_cpu(), time.monotonic()
    result = original(name, options, output)
    used = max(0.0, app_cpu() - cpu) / (time.monotonic() - started)
    reasons = []
    if used >= BUSY_APP_CORES:
        reasons.append(f"the user's app used {used:.2f} cores during the run")
    if (swapped := stats.swapped_mb(result)) > stats.MATERIAL_SWAP_MB:
        reasons.append(f"{swapped:.0f} MB of the app was swapped")
    result["user_app_cores"] = round(used, 3)
    if reasons:
        result["contention"]["contended"] = True
        result["contention"]["reasons"] += reasons
    run.write_json(Path(output) / "run.json", result)
    return result


def guarded(name, options, output):
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return measured(name, options, output)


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
