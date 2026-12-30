"""Usage: buffers.py RAW.json [STAGE...] : the live GPU buffers of a --trace-bos run, by owner."""

import collections
import json
import sys
from pathlib import Path


def main() -> None:
    result = json.loads(Path(sys.argv[1]).read_text())
    wanted = sys.argv[2:] or [stage["name"] for stage in result["stages"]]
    for stage in result["stages"]:
        if stage["name"] not in wanted:
            continue
        groups = stage["buffers"]
        by_owner: collections.Counter[str] = collections.Counter()
        for group in groups:
            by_owner[group["owner"]] += group["bytes"] * group["count"]
        print(f"===== {stage['name']}: live buffers {by_owner.total() / 2**20:.0f} MB")
        for owner, size in by_owner.most_common():
            mine = [group for group in groups if group["owner"] == owner]
            mine.sort(key=lambda group: -group["bytes"] * group["count"])
            shown = ", ".join(
                f"{g['count']}x{g['bytes'] / 2**20:.1f}{'i' if g['imported'] else ''}"
                for g in mine[:8]
            )
            print(f"  {owner:45} {size / 2**20:6.1f} MB  {shown}")


if __name__ == "__main__":
    main()
