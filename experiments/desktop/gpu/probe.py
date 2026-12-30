"""Usage (under on.sh): probe.py --out DIR --compositor ROOT [--flags ..] name=CHECKOUT...
Runs the normal-use short session and records GPU memory per client and per device. See README.md.
"""

import argparse
import json
import os
import statistics
import time
from contextlib import contextmanager
from pathlib import Path

import gate
import gpu_memory
import run
import walk as walking

COMPOSITOR: set[int] = set()
FLAGS: list[str] = []
MB = 1024


class Sampler(run.GpuSampler):
    def take(self, label: str | None = None) -> dict:
        sample = super().take(label)
        if label:
            app = {int(pid) for pid in sample["procs"]}
            sample["drm"] = gpu_memory.snapshot(app, COMPOSITOR)
        return sample


class SettledWalk(walking.Walk):
    """The same session, waiting out the tiles Chromium keeps for a few seconds after a change."""

    @contextmanager
    def stage(self, name: str, quiet: float = 10):
        with super().stage(name, max(quiet, 10)):
            yield


variant_type = run.Variant


def variant(name: str, command: list[str], env: dict[str, str]):
    own = env["QTWEBENGINE_CHROMIUM_FLAGS"]
    env["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join([own, *FLAGS])
    return variant_type(name, command, env)


def closed() -> list[dict]:
    """The device with the app not running."""
    time.sleep(3)
    readings = []
    for _ in range(8):
        readings.append(gpu_memory.snapshot(set(), COMPOSITOR))
        time.sleep(0.5)
    return readings


def figures(reading: dict) -> dict[str, float]:
    owned = reading["clients"]
    app = gpu_memory.totals(owned["app"])
    result = {f"app_{key}": value for key, value in app.items()}
    for owner in ("compositor", "other"):
        sums = gpu_memory.totals(owned[owner])
        for domain in ("vram", "gtt"):
            result[f"{owner}_{domain}"] = sums[f"resident_{domain}"]
            result[f"{owner}_shared_{domain}"] = sums[f"shared_sum_{domain}"]
    for domain, value in reading["device"].items():
        result[f"device_{domain}"] = value
    result["app_dmabuf"] = sum(size for _, size in reading["dmabufs"].values())
    result["app_mapped_pss"] = reading["mapped_pss"]
    return result


def median(readings: list[dict]) -> dict[str, float]:
    rows = [figures(reading) for reading in readings]
    return {key: statistics.median(row[key] for row in rows) / MB for key in rows[0]}


def summarize(result: dict) -> dict[str, dict[str, float]]:
    """Per stage in MB; device, compositor and other are changes from the app being closed."""
    before = median(result["closed_before"])
    stages = {}
    for stage in result["stages"]:
        label = f"{stage['name']}:settled"
        samples = [s for s in result["samples"] if s.get("label") == label]
        row = median([s["drm"] for s in samples])
        for key in row:
            if not key.startswith("app_"):
                row[key] -= before[key]
        row["pss"] = (
            statistics.median(
                sum(p[0] + p[2] for p in s["procs"].values()) for s in samples
            )
            / MB
        )
        row["app_peak"] = (
            max(
                sum(s["gpu"].values())
                for s in result["samples"]
                if stage["start"] <= s["t"] <= stage["end"]
            )
            / MB
        )
        stages[stage["name"]] = {key: round(value, 1) for key, value in row.items()}
    after = median(result["closed_after"])
    stages["closed_after"] = {
        key: round(after[key] - before[key], 1)
        for key in after
        if not key.startswith("app_")
    }
    return stages


def table(stages: dict) -> str:
    columns = [
        ("PSS", lambda r: r.get("pss")),
        ("app resident vram", lambda r: r.get("app_resident_vram")),
        ("app resident gtt", lambda r: r.get("app_resident_gtt")),
        ("app resident cpu", lambda r: r.get("app_resident_cpu")),
        ("app GPU peak", lambda r: r.get("app_peak")),
        ("shared: max, sum", lambda r: shared(r)),
        ("Δdevice vram", lambda r: r.get("device_vram")),
        ("Δdevice gtt", lambda r: r.get("device_gtt")),
        ("Δcompositor", lambda r: r["compositor_vram"] + r["compositor_gtt"]),
        ("Δother", lambda r: r["other_vram"] + r["other_gtt"]),
        ("Δdevice not explained", unexplained),
        ("PSS in GPU mappings", lambda r: r.get("app_mapped_pss")),
    ]
    lines = ["| stage | " + " | ".join(name for name, _ in columns) + " |"]
    lines.append("|---" * (len(columns) + 1) + "|")
    for name, row in stages.items():
        cells = [cell(read(row)) for _, read in columns]
        lines.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def unexplained(row: dict) -> float | None:
    """Device change minus the clients': a compositor's shared imports are the app's buffers."""
    if "app_resident_vram" not in row:
        return None
    app = sum(row[f"app_resident_{domain}"] for domain in ("vram", "gtt"))
    imported = row["compositor_shared_vram"] + row["compositor_shared_gtt"]
    others = row["compositor_vram"] + row["compositor_gtt"] - imported
    others += row["other_vram"] + row["other_gtt"]
    others -= row["other_shared_vram"] + row["other_shared_gtt"]
    return row["device_vram"] + row["device_gtt"] - app - others


def cell(value: float | str | None) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else f"{value:.1f}"


def shared(row: dict) -> str | None:
    if "app_shared_max_vram" not in row:
        return None
    largest = row["app_shared_max_vram"] + row["app_shared_max_gtt"]
    total = row["app_shared_sum_vram"] + row["app_shared_sum_gtt"]
    return f"{largest:.0f}, {total:.0f}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("builds", nargs="+", help="name=checkout, each already built")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--compositor", type=Path, required=True)
    parser.add_argument("--screen", default="4k", choices=run.SCREENS)
    parser.add_argument("--rounds", type=int, default=1)
    parser.add_argument("--flags", default="", help="extra Chromium flags")
    args = parser.parse_args()
    FLAGS.extend(args.flags.split())
    root = int((args.compositor / "hyprland.pid").read_text())
    COMPOSITOR.update(gpu_memory.descendants(root))
    run.GpuSampler, run.Variant, run.Walk = Sampler, variant, SettledWalk
    run.SCRATCH.mkdir(parents=True, exist_ok=True)
    os.environ["TMPDIR"] = str(run.SCRATCH)
    run.become_subreaper()
    builds = [build.split("=", 1) for build in args.builds]
    (args.out / "raw").mkdir(parents=True, exist_ok=True)
    for number in range(1, args.rounds + 1):
        shift = (number - 1) % len(builds)
        for name, checkout in builds[shift:] + builds[:shift]:
            tag = f"r{number}-{name}"
            raw = args.out / "raw" / f"{tag}.json"
            if raw.exists():
                continue
            before = closed()
            result, counts = run.gated(
                name, Path(checkout).resolve(), "short", args.screen, args.out, tag
            )
            result |= {"closed_before": before, "closed_after": closed()}
            result |= {"flags": FLAGS, "gate": gate.state()}
            if not counts:
                raise SystemExit(f"{tag}: saw memory pressure: {result['pressure']}")
            raw.write_text(json.dumps(result).replace(str(Path.home()), "~") + "\n")
            stages = summarize(result)
            (args.out / f"{tag}.json").write_text(json.dumps(stages, indent=1) + "\n")
            (args.out / f"{tag}.md").write_text(table(stages))
            print(f"== {tag}\n{table(stages)}timings {result['timings']}", flush=True)


if __name__ == "__main__":
    main()
