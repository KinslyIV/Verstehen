"""GPU memory as the kernel reports it: amdgpu fdinfo per client, dma-bufs and device totals."""

from pathlib import Path

DEVICE = Path("/sys/class/drm/card2/device")
PDEV = "0000:05:00.0"
DOMAINS = ("vram", "gtt", "cpu")
KINDS = ("total", "shared", "resident")


def kib(value: str) -> int:
    number, _, unit = value.strip().partition(" ")
    return int(number) * {"": 1, "KiB": 1, "MiB": 1024}[unit]


def clients(pid: int | str) -> dict[str, dict[str, int]]:
    """This process's amdgpu clients by id; a client listed under several fds appears once."""
    found = {}
    try:
        descriptors = list(Path(f"/proc/{pid}/fdinfo").iterdir())
    except OSError:
        return found
    for descriptor in descriptors:
        try:
            text = descriptor.read_text()
        except OSError:
            continue
        fields = dict(line.split(":", 1) for line in text.splitlines() if ":" in line)
        if fields.get("drm-pdev", "").strip() != PDEV:
            continue
        found[fields["drm-client-id"].strip()] = {
            f"{kind}_{domain}": kib(fields.get(f"drm-{kind}-{domain}", "0"))
            for kind in KINDS
            for domain in DOMAINS
        }
    return found


def dmabufs(pid: int | str) -> dict[str, tuple[str, int]]:
    """The dma-bufs this process holds a descriptor for: inode -> (exporter, KiB)."""
    found = {}
    try:
        descriptors = list(Path(f"/proc/{pid}/fd").iterdir())
    except OSError:
        return found
    for descriptor in descriptors:
        try:
            if not str(descriptor.readlink()).startswith("/dmabuf"):
                continue
            text = Path(f"/proc/{pid}/fdinfo/{descriptor.name}").read_text()
        except OSError:
            continue
        fields = dict(line.split(":", 1) for line in text.splitlines() if ":" in line)
        found[fields["ino"].strip()] = (
            fields.get("exp_name", "").strip(),
            int(fields.get("size", "0")) // 1024,
        )
    return found


def mapped_pss(pid: int | str) -> int:
    """KiB of PSS in this process's GPU mappings, which would be counted twice if not zero."""
    try:
        text = Path(f"/proc/{pid}/smaps").read_text()
    except OSError:
        return 0
    total, gpu = 0, False
    for line in text.splitlines():
        first = line.split(maxsplit=1)[0]
        if not first.endswith(":"):
            gpu = "/dev/dri/" in line or "/dmabuf" in line
        elif gpu and first == "Pss:":
            total += int(line.split()[1])
    return total


def device() -> dict[str, int]:
    """What the whole device has allocated, in KiB: every process and the driver."""
    return {
        name: int((DEVICE / f"mem_info_{name}_used").read_text()) // 1024
        for name in ("vram", "gtt")
    }


def all_clients() -> dict[str, tuple[int, dict[str, int]]]:
    """Every amdgpu client this user can read: id -> (pid, sizes)."""
    found: dict[str, tuple[int, dict[str, int]]] = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        for client, sizes in clients(entry.name).items():
            found.setdefault(client, (int(entry.name), sizes))
    return found


def descendants(root: int) -> set[int]:
    parents = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        parents[int(entry.name)] = int(stat.rpartition(")")[2].split()[1])
    tree = {root}
    while grown := {pid for pid, parent in parents.items() if parent in tree} - tree:
        tree |= grown
    return tree


def snapshot(app: set[int], compositor: set[int]) -> dict:
    """One reading of the device, every client by owner, and the app's dma-bufs."""
    owners: dict[str, dict[str, dict]] = {"app": {}, "compositor": {}, "other": {}}
    for client, (pid, sizes) in all_clients().items():
        owner = "app" if pid in app else "compositor" if pid in compositor else "other"
        owners[owner][client] = {"pid": pid, **sizes}
    buffers: dict[str, tuple[str, int]] = {}
    for pid in app:
        buffers |= dmabufs(pid)
    return {
        "device": device(),
        "clients": owners,
        "dmabufs": buffers,
        "mapped_pss": sum(mapped_pss(pid) for pid in app),
    }


def totals(owned: dict[str, dict]) -> dict[str, int]:
    """Sums over clients: what is resident, private, and shared (which clients may repeat)."""
    result = {}
    for domain in ("vram", "gtt", "cpu"):
        resident = [c[f"resident_{domain}"] for c in owned.values()]
        shared = [c[f"shared_{domain}"] for c in owned.values()]
        result[f"resident_{domain}"] = sum(resident)
        result[f"private_{domain}"] = sum(resident) - sum(shared)
        result[f"shared_sum_{domain}"] = sum(shared)
        result[f"shared_max_{domain}"] = max(shared, default=0)
    return result
