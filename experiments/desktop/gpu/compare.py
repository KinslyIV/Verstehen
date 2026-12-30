"""Usage: compare.py DIR... One row per run: GPU MB per stage, PSS, and the smoothness figures."""

import json
import statistics
import sys
from pathlib import Path

STAGES = [
    "idle",
    "lesson",
    "side_chat",
    "streamed",
    "pdf_open",
    "pdf_closed",
    "after_forced_gc",
]


def gpu(row: dict) -> float:
    return sum(row[f"app_resident_{domain}"] for domain in ("vram", "gtt", "cpu"))


def smoothness(raw: dict) -> dict[str, str]:
    facts, timings = raw["facts"], raw["timings"]
    missing = {
        name: facts.get(f"{name}_frames", {}).get("has_missing_content=True", 0)
        for name in ("flick", "pdf_flick", "zoom", "tabs")
    }
    worst = {
        key.removesuffix("_max_frame_gap_ms"): f"{max(values):.0f}"
        for key, values in timings.items()
        if key.endswith("_max_frame_gap_ms")
    }
    return {
        "gaps: scroll/stream/flick/pdf/zoom/tabs": "/".join(
            worst.get(name, "-")
            for name in ("scroll", "stream", "flick", "pdf_flick", "zoom", "tabs")
        ),
        "missing: flick/pdf/zoom/tabs": "/".join(str(v) for v in missing.values()),
        "blank PDF": facts.get("pdf_blank_steps", "-"),
        "blank PDF reading": facts.get("pdf_read_blank_steps", "-"),
    }


def runs(folder: Path) -> list[tuple[dict, dict]]:
    return [
        (json.loads((folder / raw.name).read_text()), json.loads(raw.read_text()))
        for raw in sorted((folder / "raw").glob("*.json"))
    ]


def row(folder: Path) -> dict[str, str]:
    found = runs(folder)
    cells = {"run": f"{folder.name} ({len(found)})"}
    for stage in STAGES:
        settled = statistics.median(gpu(summary[stage]) for summary, _ in found)
        peak = statistics.median(summary[stage]["app_peak"] for summary, _ in found)
        cells[stage] = f"{settled:.0f} ({peak:.0f})"
    pss = [
        statistics.median(summary[stage]["pss"] for stage in STAGES)
        for summary, _ in found
    ]
    cells["PSS"] = f"{statistics.median(pss):.0f}"
    cells |= smoothness(found[0][1])
    return cells


def main() -> None:
    rows = [row(Path(folder)) for folder in sys.argv[1:]]
    print("| " + " | ".join(rows[0]) + " |")
    print("|---" * len(rows[0]) + "|")
    for cells in rows:
        print("| " + " | ".join(cells.values()) + " |")


if __name__ == "__main__":
    main()
