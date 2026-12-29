"""Sample the whole process tree's memory and CPU on a background thread."""

import os
import threading
import time

from bench import processes
from bench.contention import Machine
from bench.launcher import App

HOME = os.path.expanduser("~")
STUCK_SECONDS = 30


class Sampler:
    """One pass over all descendants per tick; `samples` and `registry` are the raw results."""

    def __init__(self, app: App, origin: float, interval: float = 0.5) -> None:
        self.app = app
        self.origin = origin
        self.interval = interval
        self.samples: list[dict] = []
        self.registry: dict[int, dict] = {}
        self.cpu_seconds = 0.0
        self.machine = Machine()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(STUCK_SECONDS)

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.take()

    def take(self, label: str | None = None) -> dict:
        """Read every tree process now; a label marks the sample as a named point."""
        if not self._lock.acquire(timeout=STUCK_SECONDS):
            raise TimeoutError(
                f"the sampler did not finish a pass in {STUCK_SECONDS} s"
            )
        try:
            started = time.thread_time()
            self.app.exit_code()
            table = self.app.descendants()
            procs: dict[str, list[int]] = {}
            rss: dict[str, int] = {}
            cpu: dict[str, float] = {}
            unreadable: dict[str, int] = {}
            for pid, stat in sorted(table.items()):
                unshared = processes.read_unshared_rss(pid)
                if unshared is None:
                    continue
                key = str(pid)
                rss[key], cpu[key] = unshared, stat.cpu_seconds
                if memory := processes.read_memory(pid):
                    procs[key] = [memory.pss, memory.private, memory.swap]
                elif (state := processes.read_stat(pid)) and state.state != "Z":
                    unreadable[key] = processes.read_rss(pid) or 0
                self._register(pid, stat)
            sample: dict = {
                "t": round(time.monotonic() - self.origin, 3),
                "procs": procs,
                "rss": rss,
                "cpu": cpu,
                "cgroup": self.app.cgroup_memory(),
                "machine": self.machine.read(),
            }
            if unreadable:
                sample["unreadable"] = unreadable
            if label:
                sample["label"] = label
            self.samples.append(sample)
            self.cpu_seconds += time.thread_time() - started
            return sample
        finally:
            self._lock.release()

    def _register(self, pid: int, stat: processes.Stat) -> None:
        """Refresh while the command line still changes: a fork shows its parent's until exec."""
        entry = self.registry.get(pid)
        if entry and entry["reads"] >= 4:
            return
        args = processes.read_cmdline(pid)
        if not args:
            return
        status = processes.read_status(pid)
        self.registry[pid] = {
            "ppid": stat.ppid,
            "born": entry["born"] if entry else stat.ppid,
            "tty": stat.tty,
            "args": [arg.replace(HOME, "~") for arg in args],
            "seccomp": int(status.get("Seccomp", 0)),
            "reads": entry["reads"] + 1 if entry else 1,
        }

    def classes(self) -> dict[int, str]:
        with self._lock:
            entries = dict(self.registry)
        return processes.classify(
            {pid: e["args"] for pid, e in entries.items()},
            {pid: e["ppid"] for pid, e in entries.items()},
            {pid: e["tty"] for pid, e in entries.items()},
            self.app.pid,
            {pid: e["born"] for pid, e in entries.items()},
        )

    def results(self) -> dict:
        classes = self.classes()
        return {
            "processes": {
                str(pid): {
                    "class": classes[pid],
                    "cmd": " ".join(entry["args"])[:4000],
                    "seccomp": entry["seccomp"],
                }
                for pid, entry in self.registry.items()
            },
            "samples": self.samples,
            "sampler": {
                "cpu_seconds": round(self.cpu_seconds, 3),
                "interval": self.interval,
                "samples": len(self.samples),
            },
        }
