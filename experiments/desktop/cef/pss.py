import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def snapshot(root):
    """Sample the browser tree concurrently using Linux procfs."""
    children = {}
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            parent = int(stat.read_text().rsplit(")", 1)[1].split()[1])
        except FileNotFoundError, ProcessLookupError, PermissionError:
            continue
        children.setdefault(parent, []).append(int(stat.parent.name))

    pids = [root]
    for pid in pids:
        pids.extend(children.get(pid, []))
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=len(pids)) as pool:
        processes = list(pool.map(process_sample, pids))
    samples = [process["pss_kib"] for process in processes]
    return {
        "root_pid": root,
        "duration_ms": round((time.monotonic() - start) * 1000, 1),
        "pss_kib": sum(samples) if None not in samples else None,
        "processes": processes,
    }


def process_sample(pid):
    proc = Path("/proc") / str(pid)
    process = {"pid": pid, "pss_kib": None}
    try:
        process["argv"] = (
            proc.joinpath("cmdline").read_bytes().decode().strip("\0").split("\0")
        )
        status = dict(
            line.split(":", 1)
            for line in proc.joinpath("status").read_text().splitlines()
        )
        for key in ("NoNewPrivs", "Seccomp", "Seccomp_filters", "NSpid"):
            process[key] = status.get(key, "").strip()
        process["user_namespace"] = proc.joinpath("ns/user").readlink().name
    except OSError as error:
        process["proc_error"] = error.strerror
    try:
        rollup = proc.joinpath("smaps_rollup").read_text()
        process["pss_kib"] = int(rollup.split("\nPss:", 1)[1].split()[0])
    except OSError as error:
        process["pss_error"] = error.strerror
    return process
