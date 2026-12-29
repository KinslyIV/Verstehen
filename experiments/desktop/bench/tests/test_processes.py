"""Classification, tree tracking and memory readings, against real processes where it matters."""

import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

from bench import processes

BENCH = Path(__file__).resolve().parents[2]
VENV = "/home/u/Verstehen/backend/.venv/bin/python"


def classes(tree: dict[int, tuple[int, list[str]]], ttys=None, launched=1) -> dict:
    cmdlines = {pid: args for pid, (_, args) in tree.items()}
    parents = {pid: parent for pid, (parent, _) in tree.items()}
    return processes.classify(cmdlines, parents, ttys or {}, launched)


def test_processes_are_classified_by_command_line() -> None:
    helper = "/x/QtWebEngineProcess"
    utility = [
        helper,
        "--type=utility",
        "--utility-sub-type=network.mojom.NetworkService",
    ]
    found = classes(
        {
            1: (0, ["uv", "run", "python", "-m", "verstehen.desktop"]),
            2: (1, [VENV, "-m", "verstehen.desktop"]),
            3: (2, ["/x/chrome-sandbox", helper, "--type=zygote"]),
            4: (3, [helper, "--type=renderer"]),
            5: (2, [helper, "--type=gpu-process"]),
            6: (2, utility),
            7: (2, [VENV, "-m", "verstehen", "--server"]),
            8: (2, ["/bin/sh", "-l"]),
            9: (8, ["seq", "1", "3000"]),
            10: (2, [VENV, "/home/u/Verstehen/tools/mcp.py"]),
        },
        ttys={8: 34816, 9: 34816},
    )
    assert found == {
        1: "launcher",
        2: "main",
        3: "zygote",
        4: "renderer",
        5: "gpu",
        6: "network",
        7: "backend",
        8: "terminal",
        9: "terminal",
        10: "other",
    }


def test_a_program_that_is_not_a_wrapper_is_main_itself() -> None:
    assert classes({1: (0, ["/usr/lib/verstehen/verstehen"])}) == {1: "main"}


def test_rewritten_command_lines_are_split() -> None:
    child = subprocess.Popen(
        ["bash", "-c", "exec -a 'helper --type=renderer --lang=en' sleep 30"]
    )
    try:
        for _ in range(100):
            if (args := processes.read_cmdline(child.pid))[:1] == ["helper"]:
                break
            time.sleep(0.02)
        assert processes.chromium_class(args) == "renderer"
    finally:
        child.kill()
        child.wait()


ORPHAN_SCRIPT = """
import json, subprocess, sys, tempfile, time
from pathlib import Path
from bench.launcher import App, Variant, become_subreaper

become_subreaper()
# A shell that leaves a detached grandchild, and SIGTERM to the shell does not reach it.
command = ["sh", "-c", "(setsid sleep 60 &); exec sleep 60"]
app = App(Variant("t", command, {}), {"PATH": "/usr/bin:/bin"}, Path(tempfile.mktemp()))
app.scoped = False
app.start()
time.sleep(0.5)
tracked = len(app.descendants())
report = app.stop(timeout=1)
print(json.dumps({"tracked": tracked, "survivors": report["survivors"],
                  "left": len(app.descendants())}))
"""


def test_orphans_are_tracked_reported_and_killed_without_touching_strangers() -> None:
    stranger = subprocess.Popen(["sleep", "60"])
    try:
        result = subprocess.run(
            [sys.executable, "-c", textwrap.dedent(ORPHAN_SCRIPT)],
            env={**os.environ, "PYTHONPATH": str(BENCH)},
            capture_output=True,
            text=True,
            timeout=60,
            check=True,
        )
        assert '"tracked": 2' in result.stdout
        assert "sleep 60" in result.stdout.split('"survivors"')[1]
        assert '"left": 0' in result.stdout
        assert stranger.poll() is None
    finally:
        stranger.kill()
        stranger.wait()


def child_running(code: str) -> subprocess.Popen[str]:
    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            f"{code}\nprint('ready', flush=True)\nimport time\ntime.sleep(60)",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert child.stdout and child.stdout.readline().strip() == "ready"
    return child


def test_an_allocation_shows_in_pss() -> None:
    plain = child_running("pass")
    heavy = child_running("data = bytearray(b'x') * (100 * 2**20)")
    try:
        small, large = (
            processes.read_memory(plain.pid),
            processes.read_memory(heavy.pid),
        )
        assert small and large and large.pss - small.pss > 95_000
    finally:
        for child in (plain, heavy):
            child.kill()
            child.wait()


def test_a_non_dumpable_process_is_unreadable_but_still_measurable_by_rss() -> None:
    child = child_running("import ctypes; ctypes.CDLL(None).prctl(4, 0, 0, 0, 0)")
    try:
        if os.geteuid() != 0:
            assert processes.read_memory(child.pid) is None
        assert (processes.read_unshared_rss(child.pid) or 0) > 1000
    finally:
        child.kill()
        child.wait()
