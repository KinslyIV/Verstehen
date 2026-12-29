"""Usage: python3 -I observe.py OUTPUT.csv. Passively record the installed app's process tree.

Reads only /proc, every 60 s, for at most 10 hours. Writes numbers, a process class and the
executable's base name: never arguments, environment, paths, ids or app data.
"""

import csv
import os
import sys
import time
from pathlib import Path

INTERVAL = 60
LIFETIME = 10 * 3600
PROVIDERS = {
    "claude",
    "codex",
    "codex-app-server",
    "opencode",
    "pi",
    "gemini",
    "copilot",
}
TICKS = os.sysconf("SC_CLK_TCK")
PAGE_KB = os.sysconf("SC_PAGE_SIZE") // 1024


def stat(pid: int) -> tuple[int, int, float] | None:
    """Parent, controlling terminal and CPU seconds."""
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    fields = text[text.rindex(")") + 2 :].split()
    return int(fields[1]), int(fields[4]), (int(fields[11]) + int(fields[12])) / TICKS


def arguments(pid: int) -> list[str]:
    """Used to classify only; never written."""
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    return raw.decode(errors="replace").replace("\0", " ").split()


def base_name(pid: int) -> str:
    try:
        name = os.path.basename(os.readlink(f"/proc/{pid}/exe")).removesuffix(
            " (deleted)"
        )
    except OSError:
        name = ""
    # Versioned installs name the binary after the version; the kernel's name says more.
    if not name or name[0].isdigit():
        try:
            name = Path(f"/proc/{pid}/comm").read_text().strip()
        except OSError:
            name = "?"
    return name.replace(",", "_").replace("/", "_")


def is_root(pid: int) -> bool:
    """The installed package only, so benchmark and checkout instances are not counted."""
    try:
        if Path(f"/proc/{pid}/comm").read_text().strip() != "verstehen":
            return False
    except OSError:
        return False
    return any(arg.startswith(("/usr/", "/opt/")) for arg in arguments(pid)[:2])


def own_class(args: list[str], name: str, tty: int) -> str | None:
    for arg in args:
        if arg.startswith("--type="):
            kind = arg.removeprefix("--type=")
            return kind if kind in ("renderer", "zygote") else "other"
    programs = {os.path.basename(arg) for arg in args[:2]} | {name}
    if programs & PROVIDERS or any(
        "claude-code" in a or "@openai/codex" in a for a in args[:3]
    ):
        return "provider CLI"
    if any("ipykernel" in a or "jupyter" in a for a in args):
        return "notebook"
    if any("mcp" in a.lower() for a in args):
        return "MCP server"
    return "terminal tool" if tty else None


def tree() -> dict[int, str]:
    """Every process of the app, classed; unrecognised children inherit a tool's class."""
    table = {
        int(p): s for p in os.listdir("/proc") if p.isdigit() and (s := stat(int(p)))
    }
    children: dict[int, list[int]] = {}
    for pid, (parent, _, _) in table.items():
        children.setdefault(parent, []).append(pid)
    roots = [pid for pid in table if is_root(pid)]
    found = {pid: "main" for pid in roots}
    queue = list(roots)
    for parent in queue:
        for pid in children.get(parent, []):
            if pid in found:
                continue
            kind = own_class(arguments(pid), base_name(pid), table[pid][1])
            inherited = found[parent]
            if kind is None:
                kind = (
                    inherited
                    if inherited in ("provider CLI", "MCP server", "notebook")
                    else "other"
                )
            found[pid] = kind
            queue.append(pid)
    return found


def memory(pid: int) -> tuple[str, int, int | None] | None:
    try:
        text = Path(f"/proc/{pid}/smaps_rollup").read_text()
        values = {
            key: int(rest.split()[0])
            for key, _, rest in (line.partition(":") for line in text.splitlines())
            if rest.strip().endswith("kB")
        }
        return "pss", values["Pss"], values.get("SwapPss", 0)
    except OSError, KeyError:
        pass
    try:
        _, resident, shared = Path(f"/proc/{pid}/statm").read_text().split()[:3]
    except OSError:
        return None
    return "rss_minus_shared", (int(resident) - int(shared)) * PAGE_KB, None


def sample() -> list[list]:
    groups: dict[tuple[str, str, str], list] = {}
    for pid, kind in tree().items():
        used, state = memory(pid), stat(pid)
        if used is None or state is None:
            continue
        measure, kb, swap = used
        row = groups.setdefault((kind, base_name(pid), measure), [0, None, 0.0, 0])
        row[0] += kb
        if swap is not None:
            row[1] = (row[1] or 0) + swap
        row[2] += state[2]
        row[3] += 1
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    if not groups:
        return [[now, "absent", "", "", "", "", "", 0]]
    return [
        [
            now,
            kind,
            name,
            measure,
            kb,
            "" if swap is None else swap,
            round(cpu, 2),
            count,
        ]
        for (kind, name, measure), (kb, swap, cpu, count) in sorted(groups.items())
    ]


def main() -> None:
    os.nice(19)
    output = Path(sys.argv[1])
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fresh = not output.exists()
    started = time.clock_gettime(time.CLOCK_BOOTTIME)
    with output.open("a", newline="") as file:
        os.chmod(output, 0o600)
        writer = csv.writer(file)
        if fresh:
            writer.writerow(
                [
                    "time",
                    "class",
                    "name",
                    "measure",
                    "memory_kB",
                    "swap_pss_kB",
                    "cpu_s",
                    "processes",
                ]
            )
        passes = 0
        while (age := time.clock_gettime(time.CLOCK_BOOTTIME) - started) < LIFETIME:
            writer.writerows(sample())
            file.flush()
            passes += 1
            if passes % 10 == 2:
                share = 100 * time.process_time() / max(age, INTERVAL)
                print(f"pass {passes}: own CPU {share:.3f} % of one core", flush=True)
            time.sleep(INTERVAL)


if __name__ == "__main__":
    main()
