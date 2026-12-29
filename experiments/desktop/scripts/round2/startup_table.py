"""Usage (PYTHONPATH=experiments/desktop): startup_table.py RESULTS_DIR. Startup, idle and load."""

import json
import statistics
import sys
from pathlib import Path

from bench import stats

runs = {}
for path in sorted(Path(sys.argv[1]).glob("round-*/run.json")):
    run = json.loads(path.read_text())
    _, number, _, variant = path.parent.name.split("-", 3)
    idle = stats.phase_named(run, "idle")
    memory = {}
    for kind in ("app", "main", "renderer"):
        pids = stats.app_pids(run) if kind == "app" else stats.pids_of(run, kind)
        series = stats.totals(run, "footprint", pids)
        memory[kind] = stats.at_end(series, idle)
    row = {
        "interactive": run["milestones"]["interactive_ms"],
        **memory,
        "load": run["contention"]["other_cores_mean"],
    }
    runs.setdefault(variant, {})[int(number)] = row
    print(path.parent.name, row, "contended" if run["contention"]["contended"] else "")

base = runs["qt"]
for variant, rows in runs.items():
    print(variant, {k: statistics.median(r[k] for r in rows.values()) for k in base[0]})
    if variant == "qt":
        continue
    for key in ("interactive", "app", "main", "renderer"):
        deltas = [round(rows[n][key] - base[n][key], 1) for n in sorted(rows)]
        print(f"  {key} B-A {deltas} median {statistics.median(deltas):.1f}")
    print(
        "  load B-A",
        [round(rows[n]["load"] - base[n]["load"], 2) for n in sorted(rows)],
    )
