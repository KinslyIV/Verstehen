"""Usage: buffers.py RAW.json [STAGE...] : the live GPU buffers of a --trace-bos run, by owner."""

import json, sys, collections
r = json.load(open(sys.argv[1]))
want = sys.argv[2:] or [s["name"] for s in r["stages"]]
for stage in r["stages"]:
    if stage["name"] not in want: continue
    groups = stage["buffers"]
    total = sum(g["bytes"] * g["count"] for g in groups)
    by_owner = collections.Counter()
    for g in groups:
        by_owner[g["owner"]] += g["bytes"] * g["count"]
    print("=====", stage["name"], "live buffers %.0f MB" % (total / 2**20))
    for owner, size in by_owner.most_common():
        big = sorted((g for g in groups if g["owner"] == owner), key=lambda g: -g["bytes"] * g["count"])[:8]
        print("  %-45s %6.1f MB" % (owner, size / 2**20),
              [f"{g['count']}x{g['bytes']/2**20:.1f}{'i' if g['imported'] else ''}" for g in big])
