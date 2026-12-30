"""Usage: summarize.py RUN_DIR... Prints each run's points and renderer mappings by kind."""

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(os.environ["HARNESS"]) / "scripts" / "analysis"))
sys.argv, runs = [sys.argv[0], tempfile.mkdtemp()], sys.argv[1:]

with contextlib.redirect_stdout(io.StringIO()):
    from mappings import summarize  # noqa: E402

KINDS = {
    "V8": "v8",
    "other anonymous": "anon",
    "glibc main heap": "heap",
    "glibc arenas (64 MiB shape)": "arenas",
    "PartitionAlloc": "partition",
    "Qt and Chromium libraries": "libraries",
    "shared memory (memfd, shm)": "shm",
}
COLUMNS = [
    "renderer_mb",
    "total_mb",
    "heap_used_mb",
    "heap_total_mb",
    "embedder_mb",
    "nodes",
    "attached",
    "listeners",
]

for run in map(Path, runs):
    data = json.loads((run / "run.json").read_text())
    print(f"\n## {run.name}\n")
    print("| point | " + " | ".join([*COLUMNS, *KINDS.values()]) + " |")
    print("|---" * (len(COLUMNS) + len(KINDS) + 1) + "|")
    for name, point in data["points"].items():
        dump = next(run.glob(f"{name}.renderer.*"), None)
        kinds = summarize(dump)["kinds_MB"] if dump else {}
        cells = [str(point.get(column, "")) for column in COLUMNS]
        cells += [str(kinds.get(kind, "")) for kind in KINDS]
        print(f"| {name} | " + " | ".join(cells) + " |")
    if calls := data["facts"].get("gc_calls"):
        times = sorted(call["ms"] for call in calls)
        print(f"\ngc calls: {len(calls)}, ms: {times}")
