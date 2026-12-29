"""Usage: mappings.py SMAPS_DIR. PSS of each dumped smaps file grouped by kind of mapping."""

import collections
import json
import re
import sys
from pathlib import Path

HEADER = re.compile(r"^([0-9a-f]+)-([0-9a-f]+) (\S+) \S+ \S+ \S+\s*(.*)$")
ARENA = 64 * 2**20
MESA = (
    "libnvidia",
    "libgallium",
    "libLLVM",
    "libEGL",
    "libgbm",
    "libGL",
    "libvulkan",
    "libdrm",
    "dri/",
)


def parse(path: Path) -> list[dict]:
    found = []
    for line in path.read_text().splitlines():
        if match := HEADER.match(line):
            start, end, perms, name = match.groups()
            found.append(
                {
                    "start": int(start, 16),
                    "end": int(end, 16),
                    "perms": perms,
                    "name": name,
                }
            )
        else:
            key, _, rest = line.partition(":")
            if key in ("Pss", "Private_Dirty", "SwapPss"):
                found[-1][key] = int(rest.split()[0])
    return found


def anonymous(mappings: list[dict], index: int) -> str:
    """Tell glibc's 64 MiB arenas and thread stacks from other anonymous memory by shape."""
    this = mappings[index]
    before = mappings[index - 1] if index else None
    after = mappings[index + 1] if index + 1 < len(mappings) else None
    if this["start"] % ARENA == 0 and after and after["start"] == this["end"]:
        if after["perms"].startswith("---") and after["end"] - this["start"] == ARENA:
            return "glibc arenas (64 MiB shape)"
    if before and before["end"] == this["start"] and before["perms"].startswith("---"):
        if (
            before["end"] - before["start"] == 4096
            and this["end"] - this["start"] >= 2**20
        ):
            return "thread stacks"
    return "other anonymous"


def kind(mappings: list[dict], index: int) -> str:
    name, perms = mappings[index]["name"], mappings[index]["perms"]
    if not name:
        return anonymous(mappings, index)
    if name == "[anon:v8]":
        return "V8"
    if name == "[anon:partition_alloc]":
        return "PartitionAlloc"
    if name == "[heap]":
        return "glibc main heap"
    if name.startswith("[stack"):
        return "thread stacks"
    if name.startswith(("/dev/dri", "anon_inode:", "/dev/nvidia")):
        return "GPU device mappings"
    if name.startswith(("/memfd:", "/dev/shm", "/SYSV")):
        return "shared memory (memfd, shm)"
    if name.startswith("["):
        return "other kernel/anon-named"
    if ".so" in name:
        if any(part in name for part in MESA):
            return "GPU driver libraries (Mesa, LLVM)"
        if "PySide6" in name or "shiboken" in name:
            return "Qt and Chromium libraries"
        if "libpython" in name or "site-packages" in name or "/python3" in name:
            return "Python and extension modules"
        return "other system libraries"
    if "python" in name and perms[2] == "x":
        return "Python and extension modules"
    return "data files (paks, fonts, snapshots, caches)"


def summarize(path: Path) -> dict:
    mappings = parse(path)
    pss: collections.Counter = collections.Counter()
    swap = 0
    for index, mapping in enumerate(mappings):
        pss[kind(mappings, index)] += mapping.get("Pss", 0)
        swap += mapping.get("SwapPss", 0)
    return {
        "pss_MB": round(sum(pss.values()) / 1024, 1),
        "swap_MB": round(swap / 1024, 1),
        "kinds_MB": {k: round(v / 1024, 1) for k, v in pss.most_common()},
    }


def top_files(path: Path, count: int = 14) -> list[tuple[str, float]]:
    pss: collections.Counter = collections.Counter()
    for mapping in parse(path):
        if mapping["name"].startswith("/"):
            pss[mapping["name"].rsplit("/", 1)[-1]] += mapping.get("Pss", 0)
    return [(name, round(kb / 1024, 1)) for name, kb in pss.most_common(count)]


result = {}
for path in sorted(Path(sys.argv[1]).glob("*.*.*")):
    label, process, _ = path.name.split(".")
    result[f"{label} {process}"] = summarize(path) | {"top_files_MB": top_files(path)}
print(json.dumps(result, indent=1))
