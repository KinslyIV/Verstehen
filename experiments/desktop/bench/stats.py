"""Percentiles, the comparison verdict, and the headline metrics of one saved run."""

import math
from statistics import median

from bench.processes import NOT_APP

SIGNIFICANT_GAP_KB = 8 * 1024
MIN_RUNS = 3
# Position of each `smaps_rollup` figure in a sample; "all" adds terminal tools and the launcher.
SMAPS = {"pss": 0, "all": 0, "private": 1, "swap": 2}


def percentile(values: list[float], share: float) -> float:
    """Nearest rank, so the result is always a measured value."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share / 100 * len(ordered)) - 1)]


def verdict(a: list[float], b: list[float]) -> str:
    """`differs` when ranges are disjoint; `within noise` when they cover half the narrower one."""
    if min(len(a), len(b)) < MIN_RUNS:
        return "too few runs"
    overlap = min(max(a), max(b)) - max(min(a), min(b))
    if overlap < 0:
        return "differs"
    narrow = min(max(a) - min(a), max(b) - min(b))
    return "within noise" if not narrow or overlap / narrow >= 0.5 else "unclear"


def app_pids(run: dict) -> set[str]:
    return {pid for pid, p in run["processes"].items() if p["class"] not in NOT_APP}


def counted_pids(run: dict, metric: str) -> set[str]:
    return set(run["processes"]) if metric == "all" else app_pids(run)


def pss_usable(run: dict, metric: str = "pss") -> bool:
    """False when the processes `smaps_rollup` could not read hold too much to leave out."""
    pids = counted_pids(run, metric)
    return all(
        sum(s["rss"][p] for p in s.get("unreadable", []) if p in pids)
        <= SIGNIFICANT_GAP_KB
        for s in run["samples"]
    )


def totals(run: dict, metric: str) -> list[tuple[float, float]]:
    """(time, MB) per sample: a `SMAPS` figure or `rss` summed over processes, or `cgroup`."""
    pids = counted_pids(run, metric)
    series = []
    for sample in run["samples"]:
        if metric == "cgroup":
            if sample.get("cgroup") is None:
                continue
            kib = sample["cgroup"]
        elif metric == "rss":
            kib = sum(v for p, v in sample["rss"].items() if p in pids)
        else:
            column = SMAPS[metric]
            kib = sum(m[column] for p, m in sample["procs"].items() if p in pids)
        series.append((sample["t"], kib / 1024))
    return series


def cpu_seconds(run: dict, until: float = math.inf) -> float:
    """CPU used by app processes up to `until`, as last seen; exits between samples lose a little."""
    app, last = app_pids(run), {}
    for sample in run["samples"]:
        if sample["t"] <= until:
            last |= {p: v for p, v in sample["cpu"].items() if p in app}
    return sum(last.values())


def in_phase(series: list[tuple[float, float]], phase: dict) -> list[float]:
    return [v for t, v in series if phase["start"] <= t <= phase["end"]]


def at_end(series: list[tuple[float, float]], phase: dict) -> float | None:
    values = in_phase(series, phase)
    return values[-1] if values else None


def phase_named(run: dict, name: str, last: bool = True) -> dict | None:
    found = [p for p in run.get("phases", []) if p["name"] == name and "end" in p]
    return found[-1 if last else 0] if found else None


def timings(run: dict, name: str) -> list[float]:
    return [t["ms"] for t in run.get("timings", []) if t["name"] == name]


def frame_gaps(run: dict, name: str) -> list[float]:
    return [g for r in run.get("frames", []) if r["name"] == name for g in r["gaps"]]


def settle_names(run: dict) -> list[str]:
    return ["closed", *(f"closed+{s:g}s" for s in run["options"]["settle"])]


def memory_metrics(run: dict) -> dict[str, float | None]:
    metrics: dict[str, float | None] = {}
    labels = {
        "pss": "PSS",
        "all": "all-in PSS",
        "private": "private",
        "swap": "SwapPss",
        "rss": "RSS−shared",
        "cgroup": "cgroup",
    }
    for metric, label in labels.items():
        series = totals(run, metric)
        usable = metric not in SMAPS or pss_usable(run, metric)

        def keep(value: float | None) -> float | None:
            return value if usable else None

        idle = phase_named(run, "idle")
        if idle and (values := in_phase(series, idle)):
            metrics[f"idle {label} MB"] = keep(median(values[len(values) // 2 :]))
        if series:
            start = run["milestones"]["interactive_ms"] / 1000
            metrics[f"peak {label} MB"] = keep(max(v for t, v in series if t >= start))
        for name in settle_names(run):
            if phase := phase_named(run, name):
                metrics[f"{name} {label} MB"] = keep(at_end(series, phase))
        last_name = settle_names(run)[-1]
        first, final = phase_named(run, last_name, False), phase_named(run, last_name)
        if first and final and first != final:
            a, b = at_end(series, first), at_end(series, final)
            if a is not None and b is not None:
                metrics[f"growth first→last cycle {label} MB"] = keep(b - a)
    return metrics


def summarize(run: dict) -> dict[str, float | None]:
    """The metrics `compare` and the report headline use; None means not trustworthy."""
    metrics: dict[str, float | None] = {
        f"startup {name.removesuffix('_ms')} ms": value
        for name, value in run.get("milestones", {}).items()
    }
    metrics |= memory_metrics(run)
    if idle := phase_named(run, "idle"):
        used = cpu_seconds(run, idle["end"]) - cpu_seconds(run, idle["start"])
        metrics["idle CPU %"] = 100 * used / (idle["end"] - idle["start"])
    metrics["app CPU s"] = cpu_seconds(run)
    if events := [e["ms"] for e in run.get("events", [])]:
        metrics["input→paint p50 ms"] = percentile(events, 50)
        metrics["input→paint p95 ms"] = percentile(events, 95)
    for name in sorted({t["name"] for t in run.get("timings", [])}):
        label = name.removesuffix("_ms")
        metrics[f"{label} median ms"] = median(timings(run, name))
    if values := timings(run, "switch_ms"):
        metrics["switch p95 ms"] = percentile(values, 95)
    for name in sorted({r["name"] for r in run.get("frames", [])}):
        gaps = frame_gaps(run, name)
        metrics[f"{name} frame gap p95 ms"] = percentile(gaps, 95)
        metrics[f"{name} frame gap max ms"] = max(gaps)
    metrics["long tasks total ms"] = sum(t["ms"] for t in run.get("long_tasks", []))
    if closed := phase_named(run, settle_names(run)[-1]):
        metrics["JS heap after close MB"] = closed["page"]["JSHeapUsedSize"] / 2**20
    return metrics
