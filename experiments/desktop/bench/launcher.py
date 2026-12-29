"""Start a desktop variant in an isolated environment and stop everything it started."""

import ctypes
import itertools
import os
import signal
import socket
import subprocess
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path

from bench import processes

REPOSITORY = Path(__file__).resolve().parents[3]
VARIANTS = Path(__file__).resolve().parents[1] / "variants"
PR_SET_CHILD_SUBREAPER = 36
STOP_TIMEOUT_SECONDS = 15
SHELL_SCRIPT = """#!/bin/sh
exec env -i HOME="{home}" TERM="$TERM" PATH=/usr/bin:/bin PS1='bench$ ' /bin/sh
"""


_units = itertools.count()


def systemd_scope_works() -> bool:
    command = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "true"]
    try:
        return subprocess.run(command, capture_output=True, timeout=10).returncode == 0
    except OSError, subprocess.TimeoutExpired:
        return False


@dataclass(frozen=True)
class Variant:
    name: str
    command: list[str]
    env: dict[str, str]


def load_variant(name: str) -> Variant:
    path = VARIANTS / f"{name}.toml"
    with path.open("rb") as file:
        data = tomllib.load(file)
    return Variant(name, data["command"], data.get("env", {}))


def become_subreaper() -> None:
    """Make orphaned descendants reparent to this process instead of init."""
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "prctl(PR_SET_CHILD_SUBREAPER) failed")


def free_port() -> int:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def app_environment(
    variant: Variant,
    data_dir: Path,
    script: Path | None,
    port: int,
    home: Path | None = None,
) -> dict[str, str]:
    """The inherited environment without VERSTEHEN_*, then the run's settings, then the variant's."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("VERSTEHEN_")}
    home = home or data_dir.parent
    shell = home / "bench-shell"
    shell.write_text(SHELL_SCRIPT.format(home=home))
    shell.chmod(0o700)
    env.pop("ENV", None)
    env |= {
        "VERSTEHEN_DATA_DIR": str(data_dir),
        "VERSTEHEN_SPA_DIR": str(REPOSITORY / "app" / "build"),
        "QTWEBENGINE_REMOTE_DEBUGGING": str(port),
        "SHELL": str(shell),
    }
    if script:
        env["VERSTEHEN_FAKE_MODEL_SCRIPT"] = str(script)
    for key, value in variant.env.items():
        if value:
            env[key] = value
        else:
            env.pop(key, None)
    return env


class App:
    """The launched variant and its descendants; this process must be their subreaper."""

    def __init__(self, variant: Variant, env: dict[str, str], output: Path) -> None:
        self.variant = variant
        self.env = env
        self.output = output
        self.process: subprocess.Popen[bytes] | None = None
        self.unit = f"verstehen-bench-{os.getpid()}-{next(_units)}.scope"
        self.scoped = systemd_scope_works()
        self._cgroup: Path | None = None
        self.tree = processes.ProcessTree(os.getpid())

    def command(self) -> list[str]:
        """`systemd-run --scope` execs the command in place, so it adds no process."""
        if not self.scoped:
            return self.variant.command
        scope = ["systemd-run", "--user", "--scope", "--quiet", "--collect"]
        return [
            *scope,
            f"--unit={self.unit}",
            "-p",
            "MemoryAccounting=yes",
            "--",
            *self.variant.command,
        ]

    def cgroup_memory(self) -> int | None:
        """The scope's `memory.current` in kB: needs no per-process access. Includes page cache."""
        try:
            if self._cgroup is None:
                line = Path(f"/proc/{self.pid}/cgroup").read_text().strip()
                path = line.rpartition("::")[2]
                if not path.endswith(self.unit):
                    return None
                self._cgroup = (
                    Path("/sys/fs/cgroup") / path.lstrip("/") / "memory.current"
                )
            return int(self._cgroup.read_text()) // 1024
        except OSError, ValueError:
            return None

    def start(self) -> int:
        with self.output.open("wb") as file:
            self.process = subprocess.Popen(
                self.command(),
                cwd=REPOSITORY,
                env=self.env,
                stdin=subprocess.DEVNULL,
                stdout=file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        return self.process.pid

    @property
    def pid(self) -> int:
        assert self.process is not None
        return self.process.pid

    def exit_code(self) -> int | None:
        assert self.process is not None
        return self.process.poll()

    def descendants(self) -> dict[int, processes.Stat]:
        """Live descendants; adopted zombies are collected, the launched one is left to Popen."""
        live = {}
        for pid, stat in self.tree.read().items():
            if stat.state != "Z":
                live[pid] = stat
            elif stat.ppid == os.getpid() and pid != self.pid:
                try:
                    os.waitpid(pid, os.WNOHANG)
                except ChildProcessError:
                    pass
        return live

    def stop(self, timeout: float = STOP_TIMEOUT_SECONDS) -> dict:
        """SIGTERM the launched command, report what outlives it, then kill only those."""
        started = time.monotonic()
        if self.exit_code() is None:
            self.process.send_signal(signal.SIGTERM)  # type: ignore[union-attr]
        while time.monotonic() - started < timeout:
            self.exit_code()
            if not self.descendants():
                break
            time.sleep(0.1)
        seconds = time.monotonic() - started
        survivors = [
            {"pid": pid, "cmd": " ".join(processes.read_cmdline(pid))[:300]}
            for pid in self.descendants()
        ]
        self.kill()
        return {
            "seconds": round(seconds, 2),
            "exit_code": self.exit_code(),
            "survivors": survivors,
        }

    def kill(self) -> None:
        for _ in range(20):
            leftover = self.descendants()
            if not leftover:
                break
            for pid, stat in leftover.items():
                current = processes.read_stat(pid)
                if current and current.start == stat.start:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError, PermissionError:
                        pass
            time.sleep(0.1)
            self.exit_code()
