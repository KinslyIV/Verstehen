"""Usage (PYTHONPATH=experiments/desktop): pdf_table.py RESULTS_DIR. Per-run PDF job figures."""

import json
import sys
from pathlib import Path

from bench import stats

WANTED = (
    "backend_pdf frame gap p95 ms",
    "input→paint p95 ms",
    "backend-pdf input→paint p95 ms",
    "backend_pdf_job_ms",
)


def cpu_by_process(run: dict) -> dict[str, float]:
    latest: dict[str, float] = {}
    for sample in run["samples"]:
        latest |= sample["cpu"]
    totals: dict[str, float] = {}
    for pid, seconds in latest.items():
        kind = run["processes"].get(pid, {}).get("class", "?")
        totals[kind] = totals.get(kind, 0) + seconds
    return {k: round(v, 1) for k, v in sorted(totals.items())}


for path in sorted(Path(sys.argv[1]).glob("*/*/run.json")):
    run = json.loads(path.read_text())
    metrics = stats.summarize(run)
    footprint = stats.totals(run, "footprint")
    job = stats.timings(run, "backend_pdf_job_ms")
    gaps = stats.frame_gaps(run, "backend_pdf")
    keys = [e["ms"] for e in run["events"] if e["type"] == "keydown"]
    print(
        path.parent.relative_to(sys.argv[1]),
        f"job_s={job[0] / 1000:.1f}",
        f"gap_p95={stats.percentile(gaps, 95):.0f}",
        f"frames={len(gaps)}",
        f"key_p95={stats.percentile(keys, 95):.0f}",
        f"peak={max(v for _, v in footprint):.0f}",
        f"settled={footprint[-1][1]:.0f}",
        f"cpu={cpu_by_process(run)}",
        f"seccomp={sorted({p.get('seccomp') for p in run['processes'].values() if p['class'] == 'renderer'})}",
        f"window={run['environment'].get('window_system')}",
        f"user={run['user_app_cores']}",
    )
    if "-v" in sys.argv:
        print({k: v for k, v in metrics.items() if "backend" in k or "gap" in k})
