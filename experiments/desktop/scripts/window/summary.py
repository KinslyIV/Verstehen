"""Print a table from `measure.py` outputs: each side's median and range for every figure."""

import json
import statistics
import sys
from pathlib import Path


def flatten(value: object, prefix: str = "") -> dict[str, float]:
    if isinstance(value, dict):
        return {
            key: found
            for name, item in value.items()
            for key, found in flatten(item, f"{prefix}{name}.").items()
        }
    if isinstance(value, list):
        numbers = [item for item in value if isinstance(item, int | float)]
        return {
            f"{prefix}count": len(value),
            **({f"{prefix}max": max(numbers)} if numbers else {}),
        }
    if isinstance(value, int | float):
        return {prefix[:-1]: value}
    return {}


def cell(values: list[float]) -> str:
    if not values:
        return ""
    median = statistics.median(values)
    return f"{median:g} ({min(values):g}–{max(values):g})"


def main(directory: Path, sides: list[str]) -> None:
    runs = {
        side: [
            flatten(json.loads(path.read_text()))
            for path in sorted(directory.glob(f"{side}.*.json"))
        ]
        for side in sides
    }
    print("| figure |", " | ".join(f"{s} (n={len(r)})" for s, r in runs.items()), "|")
    print("|---" * (len(sides) + 1) + "|")
    for key in runs[sides[0]][0]:
        cells = [
            cell([run[key] for run in found if key in run]) for found in runs.values()
        ]
        print(f"| {key} | {' | '.join(cells)} |")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2:])
