"""Read /proc: find descendants, read their memory and classify them by command line."""

import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

CLOCK_TICKS = os.sysconf("SC_CLK_TCK")
PAGE_KB = os.sysconf("SC_PAGE_SIZE") // 1024
WRAPPERS = {"uv", "uvx", "sh", "bash", "env", "xvfb-run", "dbus-run-session"}
NOT_APP = {"launcher", "terminal", "provider"}
PROVIDER_COMMANDS = {"claude", "agy", "codex", "codex.js"}


@dataclass(frozen=True)
class Stat:
    ppid: int
    state: str
    tty: int
    cpu_seconds: float
    start: int


@dataclass(frozen=True)
class Memory:
    """Kibibytes from `smaps_rollup`: proportional, private and proportionally swapped."""

    pss: int
    private: int
    swap: int


def read_stat(pid: int) -> Stat | None:
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    fields = text[text.rindex(")") + 2 :].split()
    return Stat(
        ppid=int(fields[1]),
        state=fields[0],
        tty=int(fields[4]),
        cpu_seconds=(int(fields[11]) + int(fields[12])) / CLOCK_TICKS,
        start=int(fields[19]),
    )


def scan(skip: set[int] | frozenset[int] = frozenset()) -> dict[int, Stat]:
    table = {}
    for name in os.listdir("/proc"):
        if name.isdigit() and int(name) not in skip and (stat := read_stat(int(name))):
            table[int(name)] = stat
    return table


class ProcessTree:
    """Descendants of `root`. A process seen outside the tree can never join it, so it is
    not read again; this keeps one pass cheap on a busy machine.
    """

    def __init__(self, root: int) -> None:
        self.root = root
        self._foreign: set[int] = set()

    def read(self) -> dict[int, Stat]:
        """Every descendant, zombies included."""
        listed = {int(name) for name in os.listdir("/proc") if name.isdigit()}
        self._foreign &= listed
        table = scan(skip=self._foreign)
        inside = set(descendants(table, self.root, zombies=True))
        self._foreign |= table.keys() - inside
        return {pid: table[pid] for pid in inside}


def descendants(
    table: Mapping[int, Stat], root: int, zombies: bool = False
) -> list[int]:
    """Every process below `root`, parents before children; zombies only on request."""
    children: dict[int, list[int]] = {}
    for pid, stat in table.items():
        children.setdefault(stat.ppid, []).append(pid)
    found, queue = [], [root]
    while queue:
        for child in sorted(children.get(queue.pop(0), [])):
            queue.append(child)
            if zombies or table[child].state != "Z":
                found.append(child)
    return found


def parse_smaps_rollup(text: str) -> Memory:
    values = {}
    for line in text.splitlines():
        key, _, rest = line.partition(":")
        if rest.strip().endswith("kB"):
            values[key] = int(rest.split()[0])
    return Memory(
        pss=values["Pss"],
        private=values["Private_Clean"] + values["Private_Dirty"],
        swap=values.get("SwapPss", 0),
    )


def read_memory(pid: int) -> Memory | None:
    """None when the process is gone or non-dumpable, which the caller must report."""
    try:
        return parse_smaps_rollup(Path(f"/proc/{pid}/smaps_rollup").read_text())
    except OSError, KeyError:
        return None


def read_unshared_rss(pid: int) -> int | None:
    """RSS minus shared pages in kB, readable even for non-dumpable processes. Not PSS."""
    try:
        _, resident, shared = Path(f"/proc/{pid}/statm").read_text().split()[:3]
    except OSError:
        return None
    return (int(resident) - int(shared)) * PAGE_KB


def read_rss(pid: int) -> int | None:
    """All resident pages in kB: the most an unreadable process can add to a PSS total."""
    try:
        return int(Path(f"/proc/{pid}/statm").read_text().split()[1]) * PAGE_KB
    except OSError:
        return None


def socket_inodes(pids: Iterable[int]) -> set[str]:
    """Sockets held open by these processes; non-dumpable ones show none."""
    found = set()
    for pid in pids:
        try:
            descriptors = list(Path(f"/proc/{pid}/fd").iterdir())
        except OSError:
            continue
        for descriptor in descriptors:
            try:
                target = os.readlink(descriptor)
            except OSError:
                continue
            if target.startswith("socket:["):
                found.add(target[8:-1])
    return found


def listening_ports(pids: Iterable[int]) -> set[int]:
    """TCP ports these processes accept connections on."""
    ports = {}
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        for line in Path(table).read_text().splitlines()[1:]:
            fields = line.split()
            if fields[3] == "0A":
                ports[fields[9]] = int(fields[1].rsplit(":", 1)[1], 16)
    return {ports[inode] for inode in socket_inodes(pids) if inode in ports}


def read_status(pid: int) -> dict[str, str]:
    try:
        text = Path(f"/proc/{pid}/status").read_text()
    except OSError:
        return {}
    return {
        key: value.strip()
        for key, _, value in (line.partition(":") for line in text.splitlines())
    }


def read_cmdline(pid: int) -> list[str]:
    try:
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return []
    args = [part.decode(errors="replace") for part in raw.split(b"\0") if part]
    if args and " --" in args[0]:
        return [*args[0].split(), *args[1:]]
    return args


def switch_value(args: list[str], name: str) -> str | None:
    prefix = f"--{name}="
    return next(
        (arg.removeprefix(prefix) for arg in args if arg.startswith(prefix)), None
    )


def is_wrapper(args: list[str]) -> bool:
    return bool(args) and Path(args[0]).name in WRAPPERS


def runs_verstehen(args: list[str]) -> bool:
    """Whether the command starts the backend; paths that merely contain the name do not count."""
    if any(Path(arg).name == "verstehen" for arg in args[:2]):
        return True
    return any(
        flag == "-m" and module.split(".")[0] == "verstehen"
        for flag, module in zip(args, args[1:])
    )


def from_provider(
    pid: int, cmdlines: Mapping[int, list[str]], born: Mapping[int, int]
) -> bool:
    """A provider CLI, or anything one of them started: MCP helpers and tool shells."""
    seen = set()
    while pid in cmdlines and pid not in seen:
        seen.add(pid)
        if any(Path(arg).name in PROVIDER_COMMANDS for arg in cmdlines[pid][:2]):
            return True
        pid = born.get(pid, 0)
    return False


def chromium_class(args: list[str]) -> str | None:
    kind = switch_value(args, "type")
    if kind is None:
        return None
    if kind == "renderer":
        return "renderer"
    if kind == "gpu-process":
        return "gpu"
    if kind == "zygote":
        return "zygote"
    if kind == "utility":
        sub_type = switch_value(args, "utility-sub-type") or ""
        return "network" if "network" in sub_type.lower() else "utility"
    return "other"


def main_process(
    cmdlines: Mapping[int, list[str]], parents: Mapping[int, int], launched: int
) -> int:
    """The launched process, or the first process below it that is not a wrapper."""
    current = launched
    while is_wrapper(cmdlines.get(current, [])):
        children = sorted(pid for pid, parent in parents.items() if parent == current)
        if not children:
            break
        current = children[0]
    return current


def classify(
    cmdlines: Mapping[int, list[str]],
    parents: Mapping[int, int],
    ttys: Mapping[int, int],
    launched: int,
    born: Mapping[int, int] | None = None,
) -> dict[int, str]:
    """`born` is each process's first parent, so a re-parented helper stays with its provider."""
    main = main_process(cmdlines, parents, launched)
    classes = {}
    for pid, args in cmdlines.items():
        if kind := chromium_class(args):
            classes[pid] = kind
        elif from_provider(pid, cmdlines, born or parents):
            classes[pid] = "provider"
        elif ttys.get(pid):
            classes[pid] = "terminal"
        elif pid == main:
            classes[pid] = "main"
        elif is_wrapper(args) and pid == launched:
            classes[pid] = "launcher"
        elif runs_verstehen(args):
            classes[pid] = "backend"
        else:
            classes[pid] = "other"
    return classes
