"""Usage: mapping_table.py SMAPS_DIR CYCLE. PSS+SwapPss by kind of mapping, per run and process."""

import collections
import runpy
import statistics
import sys
from pathlib import Path

ANALYSIS = Path(__file__).resolve().parent.parent / "analysis" / "mappings.py"
argv, sys.argv = sys.argv, [str(ANALYSIS), "/nonexistent"]
mappings = runpy.run_path(str(ANALYSIS))
sys.argv = argv


def kind(found: list[dict], index: int) -> str:
    name = found[index]["name"]
    if "nvidia" in name and ".so" in name:
        return "NVIDIA libraries"
    if "libLLVM" in name:
        return "LLVM"
    coarse = mappings["kind"](found, index)
    return "Mesa libraries" if coarse.startswith("GPU driver libraries") else coarse


runs: dict = {}
for directory in sorted(Path(sys.argv[1]).glob("round-*")):
    _, number, _, variant = directory.name.split("-", 3)
    total: collections.Counter = collections.Counter()
    for path in directory.glob(f"{sys.argv[2]}.*"):
        process = path.name.split(".")[1]
        found = mappings["parse"](path)
        for index, mapping in enumerate(found):
            megabytes = (mapping.get("Pss", 0) + mapping.get("SwapPss", 0)) / 1024
            total[(process, kind(found, index))] += megabytes
            total[("all", kind(found, index))] += megabytes
            total[(process, "total")] += megabytes
            total[("all", "total")] += megabytes
    runs.setdefault(variant, {})[number] = total

base = runs.pop("qt")
for variant, rows in runs.items():
    numbers = sorted(set(base) & set(rows))
    keys = {key for n in numbers for key in (*base[n], *rows[n])}
    print(f"process | kind | qt median MB | {variant} median MB | B−A per round")
    for key in sorted(keys, key=lambda k: (k[0] != "all", k[0], -base[numbers[0]][k])):
        a = [base[n][key] for n in numbers]
        b = [rows[n][key] for n in numbers]
        deltas = [round(y - x) for x, y in zip(a, b)]
        if max(map(abs, deltas)) >= 3 or key[1] == "total":
            print(
                f"{key[0]} | {key[1]} | {statistics.median(a):.0f} | "
                f"{statistics.median(b):.0f} | {deltas}"
            )
