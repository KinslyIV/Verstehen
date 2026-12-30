"""Reads the process tree from /proc and drives a running backend, for the process tests."""

import os
import signal
import time
from pathlib import Path

import httpx2

from verstehen.config import TOKEN_COOKIE
from verstehen.local.endpoint import read_advertisement

REPOSITORY = Path(__file__).resolve().parents[3]


def descendants(pid: int) -> list[int]:
    """Every process below `pid`, from one pass over /proc."""
    children: dict[int, list[int]] = {}
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit():
            try:
                stat = (entry / "stat").read_text()
            except OSError:
                continue
            parent = int(stat.rsplit(")", 1)[1].split()[1])
            children.setdefault(parent, []).append(int(entry.name))
    found: list[int] = []
    waiting = [pid]
    while waiting:
        below = children.get(waiting.pop(), [])
        found += below
        waiting += below
    return found


def alive(pid: int) -> bool:
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


def wait_until_gone(pids: list[int], timeout: float = 15) -> list[int]:
    """The processes still running after `timeout` seconds."""
    deadline = time.monotonic() + timeout
    while (left := [pid for pid in pids if alive(pid)]) and time.monotonic() < deadline:
        time.sleep(0.1)
    return left


def read_proc(pid: int, name: str) -> bytes:
    """A /proc file, or nothing for a process this user may not inspect."""
    try:
        return Path(f"/proc/{pid}/{name}").read_bytes()
    except OSError:
        return b""


def open_sockets(pid: int) -> set[str]:
    found = set()
    try:
        for entry in Path(f"/proc/{pid}/fd").iterdir():
            target = os.readlink(entry)
            if target.startswith("socket:"):
                found.add(target)
    except OSError:
        pass
    return found


def api(port: int, token: str) -> httpx2.Client:
    return httpx2.Client(
        base_url=f"http://127.0.0.1:{port}",
        headers={"cookie": f"{TOKEN_COOKIE}={token}"},
        timeout=20,
        trust_env=False,
    )


def open_shell_terminal(port: int, token: str, folder: Path) -> None:
    """Start a Code session with one shell pane, as the Code view does."""
    pane = {"id": "pane", "kind": "shell"}
    tab = {"id": "tab", "direction": None, "ratio": 0.5, "panes": [pane]}
    with api(port, token) as client:
        created = client.post("/api/code/sessions", json={"folder": str(folder)})
        created.raise_for_status()
        layout = client.put(
            f"/api/code/sessions/{created.json()['id']}/layout",
            json={"layout": {"tabs": [tab], "activeTabId": "tab"}},
        )
        layout.raise_for_status()
        assert layout.json()["panes"][0]["error"] is None, layout.text


def stop_backend(data_dir: Path) -> None:
    """Kill whatever backend `data_dir` still has, so no test leaves one behind."""
    advertisement = read_advertisement(data_dir)
    if advertisement is None or not alive(advertisement.pid):
        return
    if b"verstehen" in read_proc(advertisement.pid, "cmdline"):
        os.kill(advertisement.pid, signal.SIGKILL)
        wait_until_gone([advertisement.pid])
        Path(advertisement.socket).unlink(missing_ok=True)
