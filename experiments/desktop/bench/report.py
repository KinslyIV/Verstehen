"""Render saved JSON results as Markdown."""

import json
from pathlib import Path
from statistics import median

from bench import contention, stats
from bench.compare import usable


def table(header: list[str], rows: list[list[str]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(row) + " |" for row in lines)


def number(value: float | None, digits: int = 0) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def warnings(run: dict) -> list[str]:
    found = []
    if run["failed"]:
        found.append(f"**FAILED, do not use these numbers:** {run['failed']}")
    if (load := run.get("contention", {})) and load["contended"]:
        found.append(
            "**CONTENDED, do not compare timings:** " + "; ".join(load["reasons"]) + "."
        )
    if run["diagnostic"]:
        found.append(
            "Diagnostic run: screenshots or heap snapshots perturb memory and timing."
        )
    gaps: dict[str, int] = {}
    for sample in run["samples"]:
        for pid in sample.get("unreadable", []):
            gaps[pid] = max(gaps.get(pid, 0), sample["rss"][pid])
    for pid, kib in gaps.items():
        process = run["processes"].get(pid, {"cmd": "?", "class": "?"})
        program = process["cmd"].split()[0].rsplit("/", 1)[-1]
        found.append(
            f"PSS incomplete: `{program}` (pid {pid}, {process['class']}, "
            f"{kib / 1024:.1f} MB RSS−shared) is unreadable and is **not** in the PSS totals."
        )
    if any(
        p["class"] == "renderer" and p["seccomp"] != 2
        for p in run["processes"].values()
    ):
        found.append("A renderer runs without a seccomp filter: the sandbox is off.")
    swapped = max((v for _, v in stats.totals(run, "swap")), default=0)
    if swapped * 1024 > stats.SIGNIFICANT_GAP_KB:
        found.append(f"Up to {swapped:.0f} MB was swapped out; PSS leaves that out.")
    if not stats.pss_usable(run):
        found.append(
            "The gap is large: PSS metrics are withheld. Use RSS−shared and cgroup."
        )
    if run["environment"].get("screen", [0, 0, 24])[2] < 24:
        found.append(
            "The screen has less than 24-bit color; rendering differs from a desktop."
        )
    return found


def phase_table(run: dict) -> str:
    names = ("pss", "private", "swap", "all", "rss", "cgroup")
    series = {name: stats.totals(run, name) for name in names}
    rows = []
    for phase in run.get("phases", []):
        if "end" not in phase:
            continue
        pss = stats.in_phase(series["pss"], phase)
        page = phase.get("page", {})
        load = contention.others(run["samples"], phase["start"], phase["end"])
        rows.append(
            [
                f"{phase['name']} #{phase['cycle']}",
                number(phase["end"] - phase["start"], 1),
                number(stats.at_end(series["pss"], phase)),
                number(max(pss) if pss else None),
                *(number(stats.at_end(series[name], phase)) for name in names[1:]),
                number(
                    stats.cpu_seconds(run, phase["end"])
                    - stats.cpu_seconds(run, phase["start"]),
                    1,
                ),
                number(page.get("JSHeapUsedSize", 0) / 2**20, 1),
                number(page.get("Nodes")),
                number(page.get("JSEventListeners")),
                number(page.get("Documents")),
                number(load[0] if load else None, 1),
                number(load[1] if load else None),
            ]
        )
    header = ["phase", "s", "PSS end", "PSS peak", "private", "SwapPss", "all-in"]
    header += ["RSS−sh", "cgroup", "CPU s"]
    header += ["JS heap", "nodes", "listeners", "docs", "other cores", "PSI %"]
    return table(header, rows)


def class_table(run: dict) -> str:
    """PSS by process class at the settled points; `launcher` and `terminal` are outside app totals."""
    names = ["idle", stats.settle_names(run)[-1]]
    phases = [p for p in run.get("phases", []) if p["name"] in names and "end" in p]
    cells: dict[str, dict[int, str]] = {}
    for column, phase in enumerate(phases):
        sample = run["samples"][min(phase["end_sample"], len(run["samples"]) - 1)]
        grouped: dict[str, list[float]] = {}
        for pid in sample["rss"]:
            kind = run["processes"].get(pid, {}).get("class", "other")
            values = sample["procs"].get(pid)
            grouped.setdefault(kind, []).append(values[0] / 1024 if values else 0)
        for kind, sizes in grouped.items():
            cells.setdefault(kind, {})[column] = f"{sum(sizes):.0f} ({len(sizes)})"
    header = [
        "class: PSS MB (processes)",
        *(f"{p['name']} #{p['cycle']}" for p in phases),
    ]
    rows = [
        [kind, *(values.get(i, "–") for i in range(len(phases)))]
        for kind, values in sorted(cells.items())
    ]
    return table(header, rows)


def distribution(label: str, values: list[float]) -> list[str]:
    quantiles = (
        stats.percentile(values, 50),
        stats.percentile(values, 95),
        max(values),
    )
    return [label, str(len(values)), *(number(v) for v in quantiles)]


def latency_table(run: dict) -> str:
    rows = []
    for kind in ("click", "keydown"):
        if values := [e["ms"] for e in run.get("events", []) if e["type"] == kind]:
            rows.append(distribution(f"{kind} → next paint", values))
    for name in sorted({t["name"] for t in run.get("timings", [])}):
        rows.append(distribution(name.removesuffix("_ms"), stats.timings(run, name)))
    for name in sorted({r["name"] for r in run.get("frames", [])}):
        rows.append(distribution(f"{name} frame gap", stats.frame_gaps(run, name)))
    if tasks := [t["ms"] for t in run.get("long_tasks", [])]:
        rows.append(distribution("long tasks", tasks))
    return table(["ms", "n", "p50", "p95", "max"], rows)


def renderer_lines(run: dict) -> list[str]:
    seen: dict[int, set[str]] = {}
    for observation in run.get("renderers", []):
        for target in observation.get("targets", []):
            if target.get("pid"):
                seen.setdefault(target["pid"], set()).add(target["url"] or "(blank)")
    lines = []
    for pid, process in run["processes"].items():
        if process["class"] != "renderer":
            continue
        urls = ", ".join(sorted(seen.get(int(pid), {"not identified"})))[:300]
        sandbox = "seccomp filter" if process["seccomp"] == 2 else "NO seccomp filter"
        lines.append(f"- pid {pid} ({sandbox}): {urls}")
    return lines or ["- no renderer process"]


def render_run(run: dict) -> str:
    env = run["environment"]
    facts = [
        [key, f"`{env.get(key)}`"]
        for key in (
            "revision dirty python engine compositor gpu_renderer gpu_accelerated "
            "width height scale cpus kernel memory load power"
        ).split()
    ]
    sampler = run["sampler"]
    teardown = run["teardown"]
    survivors = [f"- survived SIGTERM: {s['cmd'][:160]}" for s in teardown["survivors"]]
    parts = [
        f"# {run['variant']} · {run['started_at']}",
        *(f"> {warning}" for warning in warnings(run)),
        "## Headline",
        table(
            ["metric", "value"],
            [[k, number(v, 1)] for k, v in stats.summarize(run).items()]
            if not run["failed"]
            else [],
        ),
        "## Phases (MB; app processes, without the launcher wrapper and terminal tools)",
        phase_table(run),
        "## By process class",
        class_table(run),
        "## Responsiveness",
        latency_table(run),
        "## Renderers",
        "\n".join(renderer_lines(run)),
        "## Environment",
        f"Contention: `{run.get('contention')}`",
        table(["fact", "value"], facts),
        "## Shutdown and overhead",
        f"Exit {teardown['exit_code']} after {teardown['seconds']} s; "
        f"{len(survivors)} survivors.\n" + "\n".join(survivors),
        f"Sampler: {sampler['samples']} samples, {sampler['cpu_seconds']} CPU s. "
        f"Log errors: {len(run['errors']['log'])}; page errors: {len(run['errors']['page'])}.",
    ]
    return "\n\n".join(parts) + "\n"


def render_compare(a_name: str, b_name: str, a: list[dict], b: list[dict]) -> str:
    left = [stats.summarize(run) for run in a]
    right = [stats.summarize(run) for run in b]
    keys = dict.fromkeys(k for summary in left + right for k in summary)

    def measured(summaries: list[dict], key: str) -> list[float]:
        return [v for s in summaries if (v := s.get(key)) is not None]

    def spread(values: list[float]) -> str:
        return f"{median(values):.1f} ({min(values):.1f}–{max(values):.1f})"

    rows = []
    for key in keys:
        x, y = measured(left, key), measured(right, key)
        if not x or not y:
            rows.append([key, "n/a", "n/a", "", "", "not measured in both"])
            continue
        difference = median(y) - median(x)
        percent = f"{100 * difference / median(x):+.1f}%" if median(x) else "n/a"
        rows.append(
            [
                key,
                spread(x),
                spread(y),
                f"{difference:+.1f}",
                percent,
                stats.verdict(x, y),
            ]
        )
    first = a[0]["environment"]
    notes = [f"**{a_name}** ({len(a)} runs) against **{b_name}** ({len(b)} runs)."]
    if busy := sum(run["contention"]["contended"] for run in a + b):
        notes.append(f"- **{busy} counted runs were contended: do not trust timings.**")
    for key in (
        "revision",
        "engine",
        "compositor",
        "gpu_renderer",
        "width",
        "height",
        "scale",
    ):
        values = {str(run["environment"].get(key)) for run in a + b}
        notes.append(
            f"- {key}: {' | '.join(sorted(values))}"
            if len(values) > 1
            else f"- {key}: {first.get(key)}"
        )
    header = ["metric", f"A {a_name}: median (range)", f"B {b_name}: median (range)"]
    return "\n".join(
        [
            f"# {a_name} vs {b_name}",
            "",
            *notes,
            "",
            table([*header, "B−A", "%", "verdict"], rows),
            "",
        ]
    )


def render_ladder(steps: dict[str, list[dict]]) -> str:
    rows = []
    previous = None
    for name, runs in steps.items():
        cells = [name, str(len(runs))]
        for key in ("main_pss", "tree_pss", "tree_rss"):
            values = [r[key] / 1024 for r in runs]
            cells.append(f"{median(values):.0f} ({min(values):.0f}–{max(values):.0f})")
        tree = median([r["tree_pss"] / 1024 for r in runs])
        cells.append("" if previous is None else f"{tree - previous:+.0f}")
        previous = tree
        cells.append(
            ", ".join(sorted({u for r in runs for u in r["unreadable"]})) or "–"
        )
        rows.append(cells)
    header = [
        "step",
        "runs",
        "main PSS MB",
        "tree PSS MB",
        "tree RSS−shared MB",
        "Δ tree PSS",
        "not in PSS",
    ]
    note = "Deltas are for attribution only: shared pages and allocators make them non-additive."
    return f"# Attribution ladder\n\n{note}\n\n{table(header, rows)}\n"


def render_directory(directory: Path) -> str:
    """Render whatever a result directory holds and save it next to the JSON."""
    if (directory / "compare.json").exists():
        manifest = json.loads((directory / "compare.json").read_text())
        runs: list[list[dict]] = []
        for side in ("a", "b"):
            paths = sorted(directory.glob(f"pair-*-{side}/run.json"))
            loaded = [json.loads(p.read_text()) for p in paths]
            allowed = manifest["allow_contended"]
            runs.append([r for r in loaded if usable(r, allowed)])
        if not all(runs):
            return "No finished pair yet.\n"
        markdown = render_compare(manifest["a"], manifest["b"], *runs)
    elif (directory / "ladder.json").exists():
        steps: dict[str, list[dict]] = {}
        for name in json.loads((directory / "ladder.json").read_text())["steps"]:
            found = sorted(directory.glob(f"{name}-*.json"))
            steps[name] = [json.loads(p.read_text()) for p in found]
        markdown = render_ladder({k: v for k, v in steps.items() if v})
    else:
        markdown = render_run(json.loads((directory / "run.json").read_text()))
    (directory / "report.md").write_text(markdown)
    return markdown
