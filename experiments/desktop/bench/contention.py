"""Machine load around a run, so a busy machine cannot pass as a slow variant."""

import os
import time
from pathlib import Path

from bench import processes

MEAN_CORES = 0.5
PHASE_CORES = 1.0
MIN_PHASE_SECONDS = 3.0
BEFORE_SECONDS = 3.0
DISPLAY_SERVERS = {
    "Hyprland",
    "Xorg",
    "Xvfb",
    "Xwayland",
    "gnome-shell",
    "kwin_wayland",
    "kwin_x11",
    "labwc",
    "niri",
    "river",
    "sway",
    "weston",
}


def system_busy_seconds() -> float:
    """CPU time of all processes on all cores since boot, without idle and iowait."""
    fields = [
        int(v) for v in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]
    ]
    return (sum(fields) - fields[3] - fields[4]) / processes.CLOCK_TICKS


def cpu_pressure() -> dict[str, float] | None:
    """The `some` line of /proc/pressure/cpu: share of time a task waited for a CPU."""
    try:
        line = Path("/proc/pressure/cpu").read_text().split("\n", 1)[0]
    except OSError:
        return None
    return {k: float(v) for k, v in (part.split("=") for part in line.split()[1:])}


def display_server_pids() -> list[int]:
    found = []
    for path in Path("/proc").glob("[0-9]*/comm"):
        try:
            if path.read_text().strip() in DISPLAY_SERVERS:
                found.append(int(path.parent.name))
        except OSError:
            pass
    return found


class Machine:
    """Cumulative counters read with every sample."""

    def __init__(self) -> None:
        self.display = display_server_pids()

    def read(self) -> dict[str, float]:
        pressure = cpu_pressure()
        stats = [processes.read_stat(pid) for pid in self.display]
        return {
            "busy": system_busy_seconds(),
            "harness": time.process_time(),
            "display": sum(s.cpu_seconds for s in stats if s),
            "load": os.getloadavg()[0],
            "stalled_us": pressure["total"] if pressure else 0,
        }


def cores_before(seconds: float = BEFORE_SECONDS) -> float:
    """Cores used by everything but this process and the display server before the app starts."""
    machine = Machine()
    first, started = machine.read(), time.monotonic()
    time.sleep(seconds)
    last = machine.read()
    used = last["busy"] - first["busy"]
    used -= last["harness"] - first["harness"] + last["display"] - first["display"]
    return max(0.0, used / (time.monotonic() - started))


def others(samples: list[dict], start: float, end: float) -> tuple[float, float] | None:
    """Mean cores used by processes outside the run, and CPU pressure %, between two times."""
    window = [s for s in samples if start <= s["t"] <= end]
    if len(window) < 2:
        return None
    first, last = window[0], window[-1]
    seconds = last["t"] - first["t"]
    tree = 0.0
    for before, after in zip(window, window[1:]):
        tree += sum(
            cpu - before["cpu"].get(pid, 0) for pid, cpu in after["cpu"].items()
        )
    a, b = first["machine"], last["machine"]
    used = b["busy"] - a["busy"] - tree
    used -= b["harness"] - a["harness"] + b["display"] - a["display"]
    pressure = (b["stalled_us"] - a["stalled_us"]) / (seconds * 1e4)
    return max(0.0, used / seconds), pressure


def assess(before: float, samples: list[dict], phases: list[dict]) -> dict:
    """Contended when other processes used significant CPU before, during or in any phase."""
    reasons = []
    if before > MEAN_CORES:
        reasons.append(f"{before:.1f} cores were busy before the app started")
    whole = others(samples, samples[0]["t"], samples[-1]["t"]) if samples else None
    if whole and whole[0] > MEAN_CORES:
        reasons.append(f"other processes used {whole[0]:.1f} cores on average")
    for phase in phases:
        if "end" not in phase or phase["end"] - phase["start"] < MIN_PHASE_SECONDS:
            continue
        found = others(samples, phase["start"], phase["end"])
        if found and found[0] > PHASE_CORES:
            reasons.append(
                f"{found[0]:.1f} other cores during {phase['name']} #{phase['cycle']}"
            )
    return {
        "contended": bool(reasons),
        "reasons": reasons[:8],
        "cores_before": round(before, 2),
        "other_cores_mean": round(whole[0], 2) if whole else None,
        "cpu_pressure_percent": round(whole[1], 1) if whole else None,
        "load_max": max((s["machine"]["load"] for s in samples), default=None),
    }
