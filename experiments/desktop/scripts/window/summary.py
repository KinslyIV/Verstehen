"""Print a before/after table from `measure.py` outputs: each figure's median and its range."""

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
        return {f"{prefix}count": len(value), f"{prefix}max": max(value, default=0)}
    if isinstance(value, int | float):
        return {prefix[:-1]: value}
    return {}


def cell(values: list[float]) -> str:
    median = statistics.median(values)
    return f"{median:g} ({min(values):g}–{max(values):g})"


def main(directory: Path) -> None:
    sides = {
        side: [
            flatten(json.loads(path.read_text()))
            for path in sorted(directory.glob(f"{side}-*.json"))
        ]
        for side in ("before", "after")
    }
    print(
        f"| figure | before (n={len(sides['before'])}) | after (n={len(sides['after'])}) |"
    )
    print("|---|---|---|")
    for key in sides["before"][0]:
        row = [
            cell([run[key] for run in runs if key in run]) for runs in sides.values()
        ]
        print(f"| {key} | {row[0]} | {row[1]} |")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
