"""Usage: detached.py LATER [EARLIER]. Groups detached DOM nodes (new since EARLIER) by what holds
them. Needs HARNESS on the path to the benchmark's heap reader."""

import collections
import contextlib
import io
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(os.environ["HARNESS"]) / "scripts" / "analysis"))
sys.argv, paths = [sys.argv[0]], sys.argv[1:]

with contextlib.redirect_stdout(io.StringIO()):
    from heap import Heap, is_dom  # noqa: E402


def ids(path: Path) -> list[int]:
    data = json.loads(path.read_text())
    fields = data["snapshot"]["meta"]["node_fields"]
    return data["nodes"][fields.index("id") :: len(fields)]


def drop_table_edges(heap: Heap, mine: list[int]) -> None:
    """A WeakMap's value is held by its key, not by the table: keep only the key's edge."""
    for node, edges in enumerate(heap.out):
        heap.out[node] = [
            (child, label)
            for child, label in edges
            if "pair in WeakMap" not in label
            or f"@{mine[node]})" in label.split("->")[0]
        ]


def steps(heap: Heap, node: int, parent: list) -> list[tuple[str, str, str]]:
    found = []
    while parent[node] is not None and len(found) < 400:
        node, label = parent[node]
        found.append((label, heap.type[node], heap.name[node][:90]))
    return found


def signature(path: list[tuple[str, str, str]]) -> str:
    """The named JS holders above the DOM: what a fix has to change."""
    named = [
        f"{label.split(':', 1)[1]} <- {name}"
        for label, kind, name in path
        if kind != "native" and not label.startswith("internal:")
    ]
    return " | ".join(named[:7]) or "native only"


def main() -> None:
    later = Path(paths[0])
    heap = Heap(later)
    mine = ids(later)
    before = set(ids(Path(paths[1]))) if len(paths) > 1 else set()
    drop_table_edges(heap, mine)
    order, parent = heap.walk()
    nodes = [n for n in order if is_dom(heap, n) and heap.detached[n] == 2]
    fresh = [n for n in nodes if mine[n] not in before]
    attached = sum(is_dom(heap, n) and heap.detached[n] == 1 for n in order)
    print(
        f"attached {attached}, detached {len(nodes)}, not in the earlier snapshot {len(fresh)}"
    )
    groups: dict[str, list[int]] = collections.defaultdict(list)
    for node in fresh:
        groups[signature(steps(heap, node, parent))].append(node)
    for key, members in sorted(groups.items(), key=lambda g: -len(g[1]))[:10]:
        kinds = collections.Counter(heap.name[n][:40] for n in members)
        print(f"\n### {len(members)} nodes: {key}")
        print("kinds:", kinds.most_common(5))
        path = steps(heap, members[0], parent)
        shown = [s for s in path if s[1] != "native"]
        print(f"    native steps below the first holder: {len(path) - len(shown)}")
        for label, kind, name in shown[:30]:
            print(f"    {label} <- {kind} {name}")
        print("    root:", [f"{label} <- {name[:40]}" for label, _, name in path[-4:]])


main()
