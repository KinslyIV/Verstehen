"""Starts the desktop app for a benchmark; BENCH_* variables stand in for this machine."""

import os
import sys
from pathlib import Path

import verstehen
from verstehen.desktop import shell

if allocator := os.environ.pop("BENCH_ALLOCATOR", None):
    from verstehen.desktop import renderer_allocator

    renderer_allocator.LIBRARIES = (Path(allocator),)

if sys_dir := os.environ.pop("BENCH_SYS_DIR", None):
    from verstehen.desktop import egl

    egl.SYS_DIR = Path(sys_dir)

print(f"bench: verstehen from {verstehen.__file__}", file=sys.stderr, flush=True)
sys.exit(shell.run_desktop())
