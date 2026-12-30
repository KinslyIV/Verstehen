"""Usage: gate.py command... Runs one heavy step when the T3 slice has room, under the shared lock."""

import fcntl
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

LOCK = "/tmp/verstehen-heavy.lock"
SLICE = (
    Path("/sys/fs/cgroup/user.slice")
    / f"user-{os.getuid()}.slice"
    / f"user@{os.getuid()}.service/app.slice/app-t3code.slice"
)
MAX_CURRENT = 4 * 2**30
MAX_AVG10 = 10.0
PATIENCE_SECONDS = int(os.environ.get("BENCH_PATIENCE", "600"))
waited = 0.0  # every gate wait in this process counts against the one allowance


class Blocked(SystemExit):
    """The slice stayed full for the whole wait: stop and report."""


def avg10(path: Path) -> float:
    return float(path.read_text().split()[1].removeprefix("avg10="))


def state() -> dict:
    return {
        "slice_current_mb": int((SLICE / "memory.current").read_text()) // 2**20,
        "slice_some_avg10": avg10(SLICE / "memory.pressure"),
        "system_some_avg10": avg10(Path("/proc/pressure/memory")),
    }


def clear(seen: dict) -> bool:
    return (
        seen["slice_current_mb"] * 2**20 < MAX_CURRENT
        and seen["slice_some_avg10"] < MAX_AVG10
    )


@contextmanager
def heavy():
    """Hold the lock with room to work; never hold it while waiting for room."""
    global waited
    began = time.monotonic()
    deadline = began + PATIENCE_SECONDS - waited
    with open(LOCK, "a") as handle:
        while True:
            if clear(state()):
                fcntl.flock(handle, fcntl.LOCK_EX)
                if clear(seen := state()):
                    break
                fcntl.flock(handle, fcntl.LOCK_UN)
            if time.monotonic() > deadline:
                raise Blocked(f"no room after {PATIENCE_SECONDS} s: {state()}")
            time.sleep(10)
        waited += (spent := time.monotonic() - began)
        yield seen | {"waited_s": round(spent)}


if __name__ == "__main__":
    with heavy() as before:
        print("gate", before, flush=True)
        code = subprocess.run(sys.argv[1:]).returncode
        print("after", state(), flush=True)
    raise SystemExit(code)
