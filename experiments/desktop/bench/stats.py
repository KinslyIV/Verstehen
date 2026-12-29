"""Percentiles, the paired verdict, and the headline metrics of one saved run."""

import math
from statistics import median

from bench.processes import NOT_APP

SIGNIFICANT_GAP_KB = 8 * 1024
MATERIAL_SWAP_MB = 16
MIN_PAIRS = 3
# A median difference at or below its floor is not worth acting on; the first match applies.
FLOORS = (
    ("input→paint", 5.0),
    ("frame gap", 17.0),
    ("long tasks", 500.0),
    ("CPU %", 1.0),
    ("CPU s", 2.0),
    ("MB", 10.0),
    ("ms", 50.0),
)
# The `smaps_rollup` figures a sample holds per process: [PSS, private, SwapPss].
SMAPS = {
    "footprint": (0, 2),
    "all-in": (0, 2),
    "pss": (0,),
    "private": (1,),
    "swap": (2,),
}
LABELS = {
    "footprint": "footprint",
    "all-in": "all-in footprint",
    "pss": "PSS",
    "swap": "SwapPss",
    "private": "private",
    "rss": "RSS−shared",
    "cgroup": "cgroup",
}
HOST_CLASSES = ("main", "backend")


def percentile(values: list[float], share: float) -> float:
    """Nearest rank, so the result is always a measured value."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(share / 100 * len(ordered)) - 1)]


def floor(metric: str) -> float:
    return next(value for part, value in FLOORS if part in metric)


def paired(pairs: list[tuple[float, float]], minimum: float) -> dict:
    """Judge B−A pair by pair: `differs` needs every pair to agree and a median above `minimum`."""
    differences = [b - a for a, b in pairs]
    middle = median(differences)
    agree = sum(d * middle > 0 for d in differences)
    if len(pairs) < MIN_PAIRS:
        verdict = "too few pairs"
    elif abs(middle) <= minimum:
        verdict = "no difference seen"
    else:
        verdict = "differs" if agree == len(pairs) else "unclear"
    return {
        "pairs": len(pairs),
        "median": middle,
        "low": min(differences),
        "high": max(differences),
        "agree": agree,
        "verdict": verdict,
    }


def app_pids(run: dict) -> set[str]:
    return {pid for pid, p in run["processes"].items() if p["class"] not in NOT_APP}


def pids_of(run: dict, *classes: str) -> set[str]:
    return {pid for pid, p in run["processes"].items() if p["class"] in classes}


def counted_pids(run: dict, metric: str) -> set[str]:
    return set(run["processes"]) if metric == "all-in" else app_pids(run)


def pss_usable(run: dict, metric: str = "footprint") -> bool:
    """False when an unreadable process could hide too much: its whole RSS is the bound."""
    pids = counted_pids(run, metric)
    return all(
        sum(kib for p, kib in s.get("unreadable", {}).items() if p in pids)
        <= SIGNIFICANT_GAP_KB
        for s in run["samples"]
    )


def totals(
    run: dict, metric: str, pids: set[str] | None = None
) -> list[tuple[float, float]]:
    """(time, MB) per sample: a `SMAPS` figure or `rss` summed over processes, or `cgroup`."""
    pids = counted_pids(run, metric) if pids is None else pids
    series = []
    for sample in run["samples"]:
        if metric == "cgroup":
            if sample.get("cgroup") is None:
                continue
            kib = sample["cgroup"]
        elif metric == "rss":
            kib = sum(v for p, v in sample["rss"].items() if p in pids)
        else:
            kib = sum(
                values[column]
                for p, values in sample["procs"].items()
                if p in pids
                for column in SMAPS[metric]
            )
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


def labelled(run: dict, series: list[tuple[float, float]], name: str) -> list[float]:
    """The values at the samples taken under this label, one per cycle."""
    times = {
        s["t"] for s in run["samples"] if s.get("label", "").startswith(name + ":")
    }
    return [v for t, v in series if t in times]


def phases_named(run: dict, name: str) -> list[dict]:
    return [p for p in run.get("phases", []) if p["name"] == name and "end" in p]


def phase_named(run: dict, name: str, last: bool = True) -> dict | None:
    found = phases_named(run, name)
    return found[-1 if last else 0] if found else None


def timings(run: dict, name: str) -> list[float]:
    return [t["ms"] for t in run.get("timings", []) if t["name"] == name]


def frame_gaps(run: dict, name: str) -> list[float]:
    return [g for r in run.get("frames", []) if r["name"] == name for g in r["gaps"]]


def settle_names(run: dict) -> list[str]:
    return ["closed", *(f"closed+{s:g}s" for s in run["options"]["settle"])]


def memory_metrics(run: dict) -> dict[str, float | None]:
    metrics: dict[str, float | None] = {}
    for metric, label in LABELS.items():
        series = totals(run, metric)
        usable = metric not in SMAPS or pss_usable(run, metric)

        def keep(value: float | None) -> float | None:
            return value if usable else None

        idle = phase_named(run, "idle")
        if idle and (values := in_phase(series, idle)):
            metrics[f"idle {label} MB"] = keep(median(values[len(values) // 2 :]))
        if series:
            start = run["milestones"]["interactive_ms"] / 1000
            metrics[f"sampled peak {label} MB"] = keep(
                max(v for t, v in series if t >= start)
            )
        for view in ("pdf-open", "graph-open"):
            if values := labelled(run, series, view):
                metrics[f"{view.replace('-', ' ')} {label} MB"] = keep(median(values))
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


def backend_pdf_metrics(run: dict) -> dict[str, float | None]:
    """The Python host and the whole app before, during and after the backend's PDF work."""
    phases = phases_named(run, "backend-pdf")
    if not phases:
        return {}
    metrics: dict[str, float | None] = {}
    groups = {
        "host": pids_of(run, *HOST_CLASSES),
        "backend process": pids_of(run, "backend"),
        "app": app_pids(run),
    }
    for name, pids in groups.items():
        if not pids:
            continue
        series = totals(run, "footprint", pids)
        moments = {
            "before": labelled(run, series, "backend-pdf-before"),
            "sampled peak": [max(in_phase(series, p)) for p in phases],
            "after settle": labelled(run, series, "backend-pdf-after"),
        }
        for moment, found in moments.items():
            if found:
                metrics[f"backend-pdf {name} footprint {moment} MB"] = (
                    median(found) if pss_usable(run) else None
                )
    if events := [
        e["ms"] for e in run.get("events", []) if e["phase"] == "backend-pdf"
    ]:
        metrics["backend-pdf input→paint p50 ms"] = percentile(events, 50)
        metrics["backend-pdf input→paint p95 ms"] = percentile(events, 95)
    return metrics


def comparable(records: list[dict]) -> list[dict]:
    """Records from phases that do the same work in every run; backend-pdf types until its job ends."""
    return [r for r in records if r.get("phase") != "backend-pdf"]


# A study step is compared with these same actions done alone.
STUDY_BASELINES = {
    "study-open": ("alone-open",),
    "study-reply+pdf": ("alone-reply", "alone-pdf"),
    "study-reply+side": ("alone-reply", "alone-side"),
    "study-job+note": ("alone-job", "alone-note"),
    "study-demo": ("alone-demo",),
    "study-tabs": ("alone-tabs",),
}


def study_values(run: dict) -> dict[tuple[str, str], float]:
    """(step, measure) for every study step, the median over its repetitions."""
    found: dict[tuple[str, str], list[float]] = {}
    footprint = totals(run, "footprint") if pss_usable(run) else []
    for phase in run.get("phases", []):
        step = phase["name"]
        if not step.startswith(("alone-", "study-")) or "end" not in phase:
            continue
        for measure, value in step_values(run, phase, footprint).items():
            found.setdefault((step, measure), []).append(value)
    return {key: median(values) for key, values in found.items()}


def step_values(
    run: dict, phase: dict, footprint: list[tuple[float, float]]
) -> dict[str, float]:
    """What one repetition of a study step showed."""

    def mine(kind: str) -> list[dict]:
        key = (phase["name"], phase["cycle"])
        return [r for r in run.get(kind, []) if (r["phase"], r["cycle"]) == key]

    values: dict[str, float] = {}
    timed = mine("timings")
    for name in dict.fromkeys(t["name"] for t in timed):
        values[name] = median(t["ms"] for t in timed if t["name"] == name)
    if keys := [e["ms"] for e in mine("events") if e["type"] == "keydown"]:
        values["typing delay p95 ms"] = percentile(keys, 95)
    if gaps := [g for r in mine("frames") for g in r["gaps"]]:
        values["frame gap p95 ms"] = percentile(gaps, 95)
        values["frame gap max ms"] = max(gaps)
    for stream in mine("updates"):
        if stream["gaps"]:
            values[f"{stream['name']} gap p95 ms"] = percentile(stream["gaps"], 95)
    probes = run.get("probe", [])
    if during := [s["ms"] for s in probes if phase["start"] <= s["t"] <= phase["end"]]:
        values["backend request p95 ms"] = percentile(during, 95)
    if sizes := in_phase(footprint, phase):
        values["footprint peak MB"] = max(sizes)
    return values


def summarize(run: dict) -> dict[str, float | None]:
    """The metrics `compare` and the report headline use; None means not trustworthy."""
    metrics: dict[str, float | None] = {
        f"startup {name.removesuffix('_ms')} ms": value
        for name, value in run.get("milestones", {}).items()
    }
    metrics |= memory_metrics(run)
    if run["options"].get("study"):
        return metrics | {f"{s} {m}": v for (s, m), v in study_values(run).items()}
    metrics |= backend_pdf_metrics(run)
    if idle := phase_named(run, "idle"):
        used = cpu_seconds(run, idle["end"]) - cpu_seconds(run, idle["start"])
        metrics["idle CPU %"] = 100 * used / (idle["end"] - idle["start"])
    open_ended = sum(
        cpu_seconds(run, phase["end"]) - cpu_seconds(run, phase["start"])
        for phase in phases_named(run, "backend-pdf")
    )
    metrics["app CPU s"] = cpu_seconds(run) - open_ended
    if events := [e["ms"] for e in comparable(run.get("events", []))]:
        metrics["input→paint p50 ms"] = percentile(events, 50)
        metrics["input→paint p95 ms"] = percentile(events, 95)
    for name in sorted({t["name"] for t in run.get("timings", [])}):
        label = name.removesuffix("_ms").replace("_", " ")
        metrics[f"{label} median ms"] = median(timings(run, name))
    if values := timings(run, "switch_ms"):
        metrics["switch p95 ms"] = percentile(values, 95)
    for name in sorted({r["name"] for r in run.get("frames", [])}):
        gaps = frame_gaps(run, name)
        metrics[f"{name} frame gap p95 ms"] = percentile(gaps, 95)
        metrics[f"{name} frame gap max ms"] = max(gaps)
    metrics["long tasks total ms"] = sum(
        t["ms"] for t in comparable(run.get("long_tasks", []))
    )
    if closed := phase_named(run, settle_names(run)[-1]):
        metrics["JS heap after close MB"] = closed["page"]["JSHeapUsedSize"] / 2**20
    return metrics


def swapped_mb(run: dict) -> float:
    """The most of the app that was in swap in any sample."""
    return max((v for _, v in totals(run, "swap")), default=0)


def is_memory(metric: str) -> bool:
    return metric.endswith(" MB") and not metric.startswith("JS heap")
