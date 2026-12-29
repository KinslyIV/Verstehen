"""Usage: table.py RUN_DIR... Memory of each run: app PSS and main and renderer PSS, in MB."""

import json
import sys
from pathlib import Path

from bench import stats


def classes(run: dict, phase: str) -> dict[str, float]:
    found = stats.phase_named(run, phase)
    assert found
    sample = run["samples"][min(found["end_sample"], len(run["samples"]) - 1)]
    out: dict[str, float] = {}
    for pid, values in sample["procs"].items():
        kind = run["processes"][pid]["class"]
        out[kind] = out.get(kind, 0) + values[0] / 1024
    return out


print(
    "run | idle | peak | closed+60 | main idle/closed | renderer idle/closed | input p95 | switch | counts"
)
for directory in map(Path, sys.argv[1:]):
    run = json.loads((directory / "run.json").read_text())
    m = stats.summarize(run)
    idle, closed = classes(run, "idle"), classes(run, "closed+60s")
    counts = not run["failed"] and not run["contention"]["contended"]
    print(
        f"{directory.name} | {m['idle PSS MB']:.0f} | {m['peak PSS MB']:.0f} | {m['closed+60s PSS MB']:.0f}"
        f" | {idle['main']:.0f}/{closed['main']:.0f} | {idle['renderer']:.0f}/{closed['renderer']:.0f}"
        f" | {m['input→paint p95 ms']:.0f} | {m['switch median ms']:.0f} | {counts}"
    )
