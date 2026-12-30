"""Usage: tables.py RESULTS_DIR. Rebuilds every run's per-process table and the summary."""

import json
import statistics
import sys
from pathlib import Path

CLASSES = {"window": ("main",), "server": ("backend",), "renderer": ("renderer",)}
# `total` is PSS + SwapPss; GPU memory is not part of it, and `ram` adds the two.
COLUMNS = ["window", "server", "renderer", "helpers", "total", "gpu", "ram"]


def group(kind: str) -> str:
    return next((name for name, kinds in CLASSES.items() if kind in kinds), "helpers")


def memory(run: dict, sample: dict) -> dict[str, float]:
    """PSS + SwapPss in MB per column. The terminal and provider classes count as helpers."""
    out = dict.fromkeys(COLUMNS, 0.0)
    for pid, (pss, _private, swap) in sample["procs"].items():
        kind = run["processes"].get(pid, {}).get("class", "other")
        mb = (pss + swap) / 1024
        out[group(kind)] += mb
        out["total"] += mb
    out["gpu"] = sum(sample.get("gpu", {}).values()) / 1024
    out["ram"] = out["total"] + out["gpu"]
    return out


def stage_values(run: dict, stage: dict) -> tuple[dict, dict]:
    """(peak, settled): each column's own highest sample, and the median of the settled ones."""
    inside = [s for s in run["samples"] if stage["start"] <= s["t"] <= stage["end"]]
    seen = [memory(run, s) for s in inside]
    peak = {c: max(m[c] for m in seen) for c in COLUMNS}
    settled = [memory(run, s) for s in inside if s["t"] in stage["settled"]]
    return peak, {c: statistics.median(m[c] for m in settled) for c in COLUMNS}


def per_process(run: dict) -> list[str]:
    names = [stage["name"] for stage in run["stages"]]
    lines = [
        "| pid | class | command | " + " | ".join(names) + " |",
        "|---|---|---|" + "---|" * len(names),
    ]
    values = []
    for stage in run["stages"]:
        inside = [s for s in run["samples"] if s["t"] in stage["settled"]]
        pids = {pid for s in inside for pid in s["procs"]}
        values.append(
            {
                pid: statistics.median(
                    (s["procs"][pid][0] + s["procs"][pid][2]) / 1024
                    for s in inside
                    if pid in s["procs"]
                )
                for pid in pids
            }
        )
    for pid, proc in sorted(run["processes"].items(), key=lambda p: int(p[0])):
        if not any(pid in v for v in values):
            continue
        command = proc["cmd"]
        for marker in ("--type=", "-m verstehen"):
            if marker in command:
                command = marker + command.split(marker, 1)[1]
        cells = [f"{v[pid]:.1f}" if pid in v else "" for v in values]
        lines.append(
            f"| {pid} | {proc['class']} | `{command[:60]}` | "
            + " | ".join(cells)
            + " |"
        )
    gpu = ["", "## GPU memory, settled, per process", "", lines[0], lines[1]]
    for pid, proc in sorted(run["processes"].items(), key=lambda p: int(p[0])):
        cells = []
        for stage in run["stages"]:
            inside = [s for s in run["samples"] if s["t"] in stage["settled"]]
            held = [s["gpu"][pid] / 1024 for s in inside if pid in s["gpu"]]
            cells.append(f"{statistics.median(held):.1f}" if held else "")
        if any(cells):
            gpu.append(f"| {pid} | {proc['class']} | | " + " | ".join(cells) + " |")
    return lines + gpu


def run_table(run: dict) -> str:
    lines = [
        f"# {run['build']} {run['scenario']} round {run['round']}",
        "",
        f"Commit {run['commit']}, screen {run['screen']}. PSS + SwapPss in MB; "
        "GPU memory (DRM fdinfo) is separate from the total; ram is total + gpu. "
        "Each peak is that column's own highest sample.",
        "",
        f"Slice pressure: {run['pressure']}. Load {run['load']:.1f}.",
        "",
        f"Connected screens: {run.get('screens')}. EGL log: {run.get('egl_log')}.",
        "",
        "| stage | "
        + " | ".join(f"{c} settled" for c in COLUMNS)
        + " | total peak | gpu peak | ram peak | renderer peak | nodes "
        "| attached nodes | JS heap |",
        "|---|" + "---|" * (len(COLUMNS) + 7),
    ]
    for stage in run["stages"]:
        peak, settled = stage_values(run, stage)
        cells = [f"{settled[c]:.1f}" for c in COLUMNS]
        cells += [f"{peak[c]:.1f}" for c in ("total", "gpu", "ram", "renderer")]
        cells += [str(stage[k]) for k in ("nodes", "attached", "js_mb")]
        lines.append(f"| {stage['name']} | " + " | ".join(cells) + " |")
    lines += ["", "## Settled, per process", "", *per_process(run), ""]
    lines += ["## Latency", ""]
    lines += [f"- {name}: {value}" for name, value in latencies(run).items()]
    return "\n".join(lines) + "\n"


def latencies(run: dict) -> dict[str, float]:
    """The worst of each measure over a run; typing is its median and its worst."""
    timings = dict(run["timings"])
    typing = timings.pop("typing_ms", [])
    out = {"startup_ms": run["startup_ms"]}
    out |= {name: max(values) for name, values in timings.items()}
    if typing:
        out["typing_median_ms"] = statistics.median(typing)
        out["typing_max_ms"] = max(typing)
    return out


def summary(runs: list[dict]) -> str:
    """Raw pairs per scenario, in the order the builds were named."""
    lines = ["# Raw pairs", ""]
    for scenario in dict.fromkeys(r["scenario"] for r in runs):
        chosen = [r for r in runs if r["scenario"] == scenario]
        builds = sorted({r["build"] for r in chosen}, key=chosen[0]["builds"].index)
        rounds = sorted({r["round"] for r in chosen})
        by_key = {(r["build"], r["round"]): r for r in chosen}
        head = [f"{b} r{n}" for n in rounds for b in builds]
        rows: dict[str, dict] = {}
        for key, run in by_key.items():
            column = f"{key[0]} r{key[1]}"
            for stage in run["stages"]:
                peak, settled = stage_values(run, stage)
                for c in COLUMNS:
                    rows.setdefault(f"{stage['name']} {c} settled", {})[column] = (
                        settled[c]
                    )
                rows.setdefault(f"{stage['name']} nodes", {})[column] = stage["nodes"]
                for c in ("total", "gpu", "ram"):
                    rows.setdefault(f"{stage['name']} {c} peak", {})[column] = peak[c]
            for name, value in latencies(run).items():
                rows.setdefault(name, {})[column] = value
            rows.setdefault("load average at launch", {})[column] = run["load"]
        lines += [f"## {scenario}", "", "| measure | " + " | ".join(head) + " |"]
        lines.append("|---|" + "---|" * len(head))
        for name, values in rows.items():
            cells = [f"{values[h]:.1f}" if h in values else "" for h in head]
            lines.append(f"| {name} | " + " | ".join(cells) + " |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    results = Path(sys.argv[1])
    runs = [json.loads(p.read_text()) for p in sorted(results.glob("raw/*.json"))]
    for run in runs:
        name = f"{run['scenario']}-r{run['round']}-{run['build']}.md"
        (results / name).write_text(run_table(run))
    (results / "summary.md").write_text(summary(runs))


if __name__ == "__main__":
    main()
