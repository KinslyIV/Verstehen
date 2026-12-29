"""Usage: heap.py SNAPSHOT... What a V8 heap snapshot holds, and what retains detached DOM."""

import collections
import json
import sys
from pathlib import Path


class Heap:
    def __init__(self, path: Path) -> None:
        data = json.loads(path.read_text())
        meta = data["snapshot"]["meta"]
        fields, edge_fields = meta["node_fields"], meta["edge_fields"]
        width, edge_width = len(fields), len(edge_fields)
        nodes, edges, strings = data["nodes"], data["edges"], data["strings"]
        types, edge_types = meta["node_types"][0], meta["edge_types"][0]
        column = {name: nodes[i::width] for i, name in enumerate(fields)}
        self.count = len(column["type"])
        self.type = [types[t] for t in column["type"]]
        self.name = [strings[n] for n in column["name"]]
        self.size = column["self_size"]
        self.detached = column.get("detachedness", [0] * self.count)
        self.out: list[list[tuple[int, str]]] = []
        position = 0
        for edge_count in column["edge_count"]:
            found = []
            for start in range(
                position, position + edge_count * edge_width, edge_width
            ):
                kind = edge_types[edges[start]]
                if kind == "weak":
                    continue
                label = edges[start + 1]
                if kind not in ("element", "hidden"):
                    label = strings[label]
                found.append((edges[start + 2] // width, f"{kind}:{label}"))
            position += edge_count * edge_width
            self.out.append(found)

    def walk(self) -> tuple[list[int], list[tuple[int, str] | None]]:
        """Breadth-first order from the root, and each node's shortest retaining edge."""
        parent: list[tuple[int, str] | None] = [None] * self.count
        order, seen = [0], bytearray(self.count)
        seen[0] = 1
        for node in order:
            for child, label in self.out[node]:
                if not seen[child]:
                    seen[child] = 1
                    parent[child] = (node, label)
                    order.append(child)
        return order, parent

    def retained(self) -> tuple[list[int], list[int]]:
        """Immediate dominators (Cooper, Harvey, Kennedy) and each node's retained size."""
        order, seen = [], bytearray(self.count)
        stack = [(0, iter(self.out[0]))]
        seen[0] = 1
        while stack:
            node, children = stack[-1]
            for child, _ in children:
                if not seen[child]:
                    seen[child] = 1
                    stack.append((child, iter(self.out[child])))
                    break
            else:
                order.append(node)
                stack.pop()
        rank = [-1] * self.count
        for i, node in enumerate(order):
            rank[node] = i
        before: list[list[int]] = [[] for _ in range(self.count)]
        for node in order:
            for child, _ in self.out[node]:
                before[child].append(node)
        dominator = [-1] * self.count
        dominator[0] = 0
        changed = True
        while changed:
            changed = False
            for node in reversed(order[:-1]):
                new = -1
                for other in before[node]:
                    if dominator[other] < 0:
                        continue
                    if new < 0:
                        new = other
                        continue
                    while new != other:
                        while rank[new] < rank[other]:
                            new = dominator[new]
                        while rank[other] < rank[new]:
                            other = dominator[other]
                if dominator[node] != new:
                    dominator[node], changed = new, True
        total = list(self.size)
        for node in order[:-1]:
            total[dominator[node]] += total[node]
        return dominator, total

    def path(self, node: int, parent: list) -> list[str]:
        steps = []
        while parent[node] is not None and len(steps) < 25:
            node, label = parent[node]
            steps.append(f"{label} <- {self.type[node]} {self.name[node][:70]}")
        return steps


def is_dom(heap: Heap, node: int) -> bool:
    name = heap.name[node]
    return heap.type[node] == "native" and (
        name.startswith(("<", "HTML", "SVG", "MathML", "Detached ", "Text"))
        or name in ("#text", "#comment")
    )


def report(path: Path) -> dict:
    heap = Heap(path)
    order, parent = heap.walk()
    _, total = heap.retained()
    reachable = set(order)
    by_type: collections.Counter = collections.Counter()
    for node in reachable:
        by_type[heap.type[node]] += heap.size[node]
    dom = [n for n in reachable if is_dom(heap, n)]
    detached = [n for n in dom if heap.detached[n] == 2]
    holders: collections.Counter = collections.Counter()
    examples: dict[str, list[str]] = {}
    for node in detached:
        steps = heap.path(node, parent)
        # The first holder that is not itself DOM names what keeps the subtree alive.
        key = next((s for s in steps if "<- native" not in s), "native only")
        holders[key] += 1
        examples.setdefault(key, steps)
    big = sorted(reachable, key=lambda n: -total[n])
    interesting = [
        n
        for n in big
        if heap.type[n] in ("object", "array", "closure", "native")
        and not heap.name[n].startswith(("system /", "("))
    ][:40]
    return {
        "snapshot": path.name,
        "total_self_MB": round(sum(by_type.values()) / 1e6, 2),
        "self_MB_by_type": {
            k: round(v / 1e6, 2) for k, v in by_type.most_common() if v > 5e4
        },
        "dom_nodes": {
            "reachable": len(dom),
            "attached": sum(heap.detached[n] == 1 for n in dom),
            "detached": len(detached),
            "detached_self_MB": round(sum(heap.size[n] for n in detached) / 1e6, 3),
        },
        "detached_holders": [
            {"holder": key, "nodes": count, "path": examples[key][:14]}
            for key, count in holders.most_common(8)
        ],
        "largest_retained": [
            {
                "type": heap.type[n],
                "name": heap.name[n][:60],
                "retained_MB": round(total[n] / 1e6, 2),
                "path": heap.path(n, parent)[:4],
            }
            for n in interesting[:25]
        ],
    }


print(json.dumps([report(Path(p)) for p in sys.argv[1:]], indent=1))
