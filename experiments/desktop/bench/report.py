"""Render saved JSON results as Markdown."""

import json
from pathlib import Path
from statistics import median

from bench import contention, stats
from bench.compare import complete_pairs, order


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
        for pid, kib in sample.get("unreadable", {}).items():
            gaps[pid] = max(gaps.get(pid, 0), kib)
    for pid, kib in gaps.items():
        process = run["processes"].get(pid, {"cmd": "?", "class": "?"})
        program = process["cmd"].split()[0].rsplit("/", 1)[-1]
        found.append(
            f"PSS incomplete: `{program}` (pid {pid}, {process['class']}, "
            f"at most {kib / 1024:.1f} MB RSS) is unreadable and is **not** in the totals."
        )
    if any(
        p["class"] == "renderer" and p["seccomp"] != 2
        for p in run["processes"].values()
    ):
        found.append("A renderer runs without a seccomp filter: the sandbox is off.")
    if not stats.pss_usable(run):
        found.append(
            "The gap is large: PSS-based figures are withheld. Use RSS−shared and cgroup."
        )
    if (swapped := stats.swapped_mb(run)) > stats.MATERIAL_SWAP_MB:
        found.append(
            f"Up to {swapped:.0f} MB of the app was swapped: no memory verdict from this run."
        )
    if run["environment"].get("screen", [0, 0, 24])[2] < 24:
        found.append(
            "The screen has less than 24-bit color; rendering differs from a desktop."
        )
    return found


def phase_table(run: dict) -> str:
    names = ("footprint", "pss", "swap", "private", "all-in", "rss", "cgroup")
    series = {name: stats.totals(run, name) for name in names}
    for name in series.keys() & stats.SMAPS.keys():
        if not stats.pss_usable(run, name):
            series[name] = []
    rows = []
    for phase in run.get("phases", []):
        if "end" not in phase:
            continue
        footprint = stats.in_phase(series["footprint"], phase)
        page = phase.get("page", {})
        load = contention.others(run["samples"], phase["start"], phase["end"])
        rows.append(
            [
                f"{phase['name']} #{phase['cycle']}",
                number(phase["end"] - phase["start"], 1),
                number(stats.at_end(series["footprint"], phase)),
                number(max(footprint) if footprint else None),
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
    header = ["phase", "s", "footprint end", "sampled peak", "PSS", "SwapPss"]
    header += ["private", "all-in", "RSS−sh", "cgroup", "CPU s"]
    header += ["JS heap", "nodes", "listeners", "docs", "other cores", "PSI %"]
    return table(header, rows)


def class_table(run: dict) -> str:
    """PSS by process class at the settled points; `launcher` and `terminal` are outside app totals."""
    if not stats.pss_usable(run, "all-in"):
        return "Withheld: see the unreadable processes above."
    names = ["idle", stats.settle_names(run)[-1]]
    phases = [p for p in run.get("phases", []) if p["name"] in names and "end" in p]
    cells: dict[str, dict[int, str]] = {}
    for column, phase in enumerate(phases):
        label = f"{phase['name']}:{phase['cycle']}"
        sample = next(s for s in run["samples"] if s.get("label") == label)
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


def footprint_by_class(run: dict, phase: dict) -> dict[str, float]:
    """PSS + SwapPss per process class at the phase's largest sample."""
    pids = stats.app_pids(run)

    def size(sample: dict, wanted: set[str]) -> float:
        return (
            sum(v[0] + v[2] for p, v in sample["procs"].items() if p in wanted) / 1024
        )

    samples = [s for s in run["samples"] if phase["start"] <= s["t"] <= phase["end"]]
    if not samples or not stats.pss_usable(run):
        return {}
    peak = max(samples, key=lambda sample: size(sample, pids))
    sizes: dict[str, float] = {}
    for pid in pids:
        kind = run["processes"][pid]["class"]
        kind = kind if kind in ("main", "backend", "renderer") else "other"
        sizes[kind] = sizes.get(kind, 0) + size(peak, {pid})
    return {**sizes, "total": size(peak, pids)}


STUDY_COLUMNS = {
    "typing p95": "typing delay p95 ms",
    "frame p95": "frame gap p95 ms",
    "frame max": "frame gap max ms",
    "reply gap p95": "reply_stream gap p95 ms",
    "side gap p95": "side_stream gap p95 ms",
    "backend p95": "backend request p95 ms",
}


def study_sections(run: dict) -> list[str]:
    values = stats.study_values(run)
    classes = ("total", "main", "backend", "renderer", "other")
    rows = []
    for step in dict.fromkeys(step for step, _ in values):
        phases = stats.phases_named(run, step)
        sizes = [footprint_by_class(run, phase) for phase in phases]
        rows.append(
            [
                step,
                number(median(p["end"] - p["start"] for p in phases), 1),
                *(
                    number(median(s.get(k, 0) for s in sizes) if all(sizes) else None)
                    for k in classes
                ),
                *(number(values.get((step, m))) for m in STUDY_COLUMNS.values()),
            ]
        )
    header = ["step", "s", "peak MB", *classes[1:], *STUDY_COLUMNS]
    slower = []
    for step, baselines in stats.STUDY_BASELINES.items():
        for (name, measure), together in values.items():
            if name != step or measure == "footprint peak MB":
                continue
            alone = [values[b, measure] for b in baselines if (b, measure) in values]
            if not alone:
                continue
            worst = max(alone)
            ratio = f"{together / worst:.2f}×" if worst else "n/a"
            slower.append([step, measure, number(worst), number(together), ratio])
    closed = stats.settle_names(run)[-1]
    footprint = stats.totals(run, "footprint") if stats.pss_usable(run) else []
    growth = [
        [str(phase["cycle"] + 1), number(stats.at_end(footprint, phase))]
        for phase in stats.phases_named(run, closed)
    ]
    return [
        "## Study session (median over repetitions; times in ms)",
        table(header, rows),
        "## Together against alone (the slower of the two actions done alone)",
        table(["step", "measure", "alone", "together", "ratio"], slower),
        f"## Footprint after closing everything ({closed}), by repetition",
        table(["repetition", "MB"], growth),
    ]


def flag_lines(run: dict) -> str:
    """The command lines Chromium really runs with: the browser's from CDP, one per renderer."""
    lines = [f"- browser: `{run['environment'].get('browser_flags', 'not recorded')}`"]
    lines += [
        f"- renderer {pid}: `{process['cmd']}`"
        for pid, process in run["processes"].items()
        if process["class"] == "renderer"
    ]
    return "\n".join(lines)


def distribution(label: str, values: list[float]) -> list[str]:
    quantiles = (
        stats.percentile(values, 50),
        stats.percentile(values, 95),
        max(values),
    )
    return [label, str(len(values)), *(number(v) for v in quantiles)]


def latency_table(run: dict) -> str:
    rows = []
    events = stats.comparable(run.get("events", []))
    for kind in ("click", "keydown"):
        if values := [e["ms"] for e in events if e["type"] == kind]:
            rows.append(distribution(f"{kind} → next paint", values))
    for name in sorted({t["name"] for t in run.get("timings", [])}):
        rows.append(distribution(name.removesuffix("_ms"), stats.timings(run, name)))
    for name in sorted({r["name"] for r in run.get("frames", [])}):
        rows.append(distribution(f"{name} frame gap", stats.frame_gaps(run, name)))
    if tasks := [t["ms"] for t in stats.comparable(run.get("long_tasks", []))]:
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
            "revision dirty app_build variant_file python engine compositor window_system "
            "gpu_renderer gpu_accelerated width height screen scale cpus kernel memory "
            "load power"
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
        *(study_sections(run) if run["options"].get("study") else []),
        "## Phases (MB; app processes, without the launcher wrapper and terminal tools)",
        phase_table(run),
        "## By process class",
        class_table(run),
        "## Responsiveness",
        latency_table(run),
        "## Renderers",
        "\n".join(renderer_lines(run)),
        "## Chromium flags",
        flag_lines(run),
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


def steps_of(run: dict) -> tuple:
    """Which phases ran and what was timed, which compared runs must share."""
    phases = tuple((p["name"], p["cycle"]) for p in run.get("phases", []))
    return phases, frozenset(t["name"] for t in run.get("timings", []))


def comparison_table(
    count: int, other: int, pairs: list[tuple[int, dict, dict]], swapped: float
) -> str:
    """One row per metric, judged round by round; A is the first variant, B is `other`."""
    summaries = [(n, stats.summarize(a), stats.summarize(b)) for n, a, b in pairs]
    keys = dict.fromkeys(k for _, a, b in summaries for k in (*a, *b))
    rows = []
    for key in keys:
        measured: list[tuple[int, float, float]] = []
        for n, left, right in summaries:
            x, y = left.get(key), right.get(key)
            if x is not None and y is not None:
                measured.append((n, x, y))
        if not measured:
            rows.append([key, "n/a", "n/a", "0", "", "", "", "", "not measured"])
            continue
        judged = stats.paired([(a, b) for _, a, b in measured], stats.floor(key))
        by_order: dict[bool, list[float]] = {True: [], False: []}
        for n, a, b in measured:
            launched = order(count, n)
            by_order[launched.index(0) < launched.index(other)].append(b - a)
        verdict = judged["verdict"]
        if swapped > stats.MATERIAL_SWAP_MB and stats.is_memory(key):
            verdict = "withheld: swapped"
        rows.append(
            [
                key,
                f"{median(a for _, a, _ in measured):.1f}",
                f"{median(b for _, _, b in measured):.1f}",
                str(judged["pairs"]),
                f"{judged['median']:+.1f} ({judged['low']:+.1f} to {judged['high']:+.1f})",
                f"{judged['agree']}/{judged['pairs']}",
                *(
                    f"{median(by_order[first]):+.1f}" if by_order[first] else "–"
                    for first in (True, False)
                ),
                verdict,
            ]
        )
    header = ["metric", "A median", "B median", "pairs", "B−A median (range)"]
    header += ["same sign", "B−A, A first", "B−A, B first", "verdict"]
    return table(header, rows)


def render_compare(
    names: list[str], comparisons: list[list[tuple[int, dict, dict]]]
) -> str:
    """Each later variant against the first; `comparisons` holds its complete rounds."""
    # The first variant's runs are loaded once per comparison; count each run once.
    distinct = list(
        {
            (run["variant"], run.get("started_at")): run
            for pairs in comparisons
            for _, a, b in pairs
            for run in (a, b)
        }.values()
    )
    if len({steps_of(run) for run in distinct}) > 1:
        raise SystemExit("The compared runs did not run the same steps.")
    swapped = max(stats.swapped_mb(run) for run in distinct)
    title = " vs ".join(names)
    notes = [f"Every variant against **{names[0]}** (A), round by round."]
    if busy := sum(run["contention"]["contended"] for run in distinct):
        notes.append(f"- **{busy} counted runs were contended: do not trust timings.**")
    if swapped > stats.MATERIAL_SWAP_MB:
        notes.append(f"- **Up to {swapped:.0f} MB was swapped: memory is not judged.**")
    for key in (
        "revision",
        "app_build",
        "engine",
        "compositor",
        "window_system",
        "gpu_renderer",
        "width",
        "height",
        "scale",
    ):
        values = {str(run["environment"].get(key)) for run in distinct}
        notes.append(f"- {key}: {' | '.join(sorted(values))}")
    floors = ", ".join(f"{part} {value:g}" for part, value in stats.FLOORS)
    notes.append(
        f"- `differs`: all pairs (at least {stats.MIN_PAIRS}) agree in sign and the median "
        f"difference is above the floor ({floors})."
    )
    sections = [f"# {title}", "", *notes]
    for other, pairs in enumerate(comparisons, 1):
        sections += ["", f"## {names[other]} (B) against {names[0]} (A)", ""]
        sections.append(
            comparison_table(len(names), other, pairs, swapped)
            if pairs
            else "No complete round yet."
        )
    return "\n".join([*sections, ""])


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
        names = manifest["variants"]
        comparisons = [
            complete_pairs(directory, manifest, other) for other in range(1, len(names))
        ]
        if not any(comparisons):
            return "No finished round yet.\n"
        markdown = render_compare(names, comparisons)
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
