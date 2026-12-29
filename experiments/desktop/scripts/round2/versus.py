"""Usage (PYTHONPATH=experiments/desktop): versus.py RESULTS_DIR A B. B−A per round, with loads."""

import json
import sys
from pathlib import Path

from bench import stats

directory, a, b = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
KEYS = (
    "startup interactive ms",
    "idle PSS MB",
    "sampled peak PSS MB",
    "pdf open PSS MB",
    "graph open PSS MB",
    "closed+60s PSS MB",
    "app CPU s",
    "input→paint p50 ms",
    "input→paint p95 ms",
    "backend pdf job median ms",
    "backend_pdf frame gap p95 ms",
    "click to visible text median ms",
)
rounds = []
for number in range(3):
    pair = []
    for name in (a, b):
        (path,) = directory.glob(f"round-{number}-?-{name}/run.json")
        pair.append(json.loads(path.read_text()))
    rounds.append(pair)
summaries = [[stats.summarize(run) for run in pair] for pair in rounds]
for key in KEYS:
    if key not in summaries[0][0]:
        print("missing", key)
        continue
    print(f"{key}: {[round(y[key] - x[key], 1) for x, y in summaries]}")
print("load", [[x["contention"]["other_cores_mean"] for x in pair] for pair in rounds])
