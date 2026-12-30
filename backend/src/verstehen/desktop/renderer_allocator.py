"""Use mimalloc in Chromium's child processes only, never the window or the server (Linux)."""

import logging
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QLibraryInfo

LAUNCHER = Path(__file__).with_name("webengine_process.sh")
# Arch's mimalloc; where none is installed the app keeps glibc's malloc.
LIBRARIES = (Path("/usr/lib/libmimalloc.so.3"), Path("/usr/lib/libmimalloc.so.2"))
PATH_VARIABLE = "QTWEBENGINEPROCESS_PATH"
PROGRAM_VARIABLE = "VERSTEHEN_WEBENGINE_PROCESS"
PRELOAD_VARIABLE = "VERSTEHEN_WEBENGINE_PRELOAD"
logger = logging.getLogger(__name__)


@contextmanager
def mimalloc_in_renderer() -> Iterator[None]:
    """Qt must start Chromium inside this block: it reads the helper program's path then."""
    library = next((path for path in LIBRARIES if path.is_file()), None)
    executables = QLibraryInfo.path(QLibraryInfo.LibraryPath.LibraryExecutablesPath)
    program = Path(executables) / "QtWebEngineProcess"
    chosen = PATH_VARIABLE in os.environ or "LD_PRELOAD" in os.environ
    usable = program.is_file() and os.access(LAUNCHER, os.X_OK)
    if sys.platform != "linux" or library is None or chosen or not usable:
        yield
        return
    logger.info("Using the allocator %s in Chromium's processes", library.name)
    # The launcher's two values stay: Chromium may run it again without the zygote.
    os.environ[PROGRAM_VARIABLE] = str(program)
    os.environ[PRELOAD_VARIABLE] = str(library)
    os.environ[PATH_VARIABLE] = str(LAUNCHER)
    try:
        yield
    finally:
        # Another Qt program started from a terminal must not run this app's launcher.
        del os.environ[PATH_VARIABLE]
