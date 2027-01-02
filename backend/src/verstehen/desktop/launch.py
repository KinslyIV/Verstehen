"""What the window process does before it imports Qt: its log, its limits, and the backend."""

import ctypes
import logging
import os
import shlex
import signal

from verstehen.config import resolve_data_dir
from verstehen.desktop.backend_link import BackendLink
from verstehen.local.client import heap_defaults
from verstehen.logs import configure_logging

M_TRIM_THRESHOLD = -1
M_MMAP_THRESHOLD = -3
M_ARENA_MAX = -8
logger = logging.getLogger(__name__)


def expose_page_gc() -> None:
    """Expose page GC, limit dormant renderers, and disable unused browser services."""
    flags = shlex.split(os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", ""))
    js_flags = []
    disabled_features = []
    other_flags = []
    for flag in flags:
        if flag.startswith("--js-flags="):
            js_flags.extend(flag.removeprefix("--js-flags=").replace(",", " ").split())
        elif flag.startswith("--disable-features="):
            for feature in flag.removeprefix("--disable-features=").split(","):
                if feature.strip():
                    disabled_features.append(feature.strip())
        elif not flag.startswith("--renderer-process-limit="):
            other_flags.append(flag)
    disabled_features.append("IsolateSandboxedIframes")
    if "--expose-gc" not in js_flags:
        js_flags.append("--expose-gc")
    for flag in (
        "--disable-back-forward-cache",
        "--site-per-process",
        "--disable-background-networking",
        "--disable-component-update",
        "--disable-extensions",
        "--disable-sync",
    ):
        if flag not in other_flags:
            other_flags.append(flag)
    other_flags.append("--renderer-process-limit=1")
    other_flags.append(
        "--disable-features=" + ",".join(dict.fromkeys(disabled_features))
    )
    other_flags.append("--js-flags=" + ",".join(js_flags))
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = shlex.join(other_flags)


def _apply_glibc_mallopt(option: int, raw: str) -> None:
    try:
        value = int(raw)
        mallopt = ctypes.CDLL("libc.so.6").mallopt
    except ValueError, OSError, AttributeError:
        return
    mallopt.argtypes = [ctypes.c_int, ctypes.c_int]
    mallopt.restype = ctypes.c_int
    mallopt(option, value)


def configure_heap_limits() -> None:
    """Bound glibc arenas for this process and Linux children, preserving user overrides."""
    options = {
        "MALLOC_ARENA_MAX": M_ARENA_MAX,
        "MALLOC_TRIM_THRESHOLD_": M_TRIM_THRESHOLD,
        "MALLOC_MMAP_THRESHOLD_": M_MMAP_THRESHOLD,
    }
    for variable, value in heap_defaults(os.environ).items():
        _apply_glibc_mallopt(options[variable], value)


def log_window_to_file() -> None:
    """The window's own log: the server process writes and rotates logs/verstehen.log."""
    try:
        configure_logging(resolve_data_dir(create=False), "desktop.log")
    except OSError as error:
        logger.warning("Cannot write the window's log: %s", error)


def launch_desktop() -> int:
    """Start the backend first, so it loads while Qt does; then run the window."""
    os.environ["PYDANTIC_AI_NO_BANNER"] = "1"
    log_window_to_file()
    # Both change the environment the backend is started with.
    configure_heap_limits()
    expose_page_gc()
    # Until the window handles them, a signal has nothing to save and just ends the process.
    for name in (signal.SIGINT, signal.SIGTERM):
        signal.signal(name, lambda *_: os._exit(0))
    backend_link = BackendLink()
    backend_link.begin()
    from verstehen.desktop.shell import run_desktop

    return run_desktop(backend_link)
