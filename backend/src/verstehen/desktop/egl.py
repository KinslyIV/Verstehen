"""Keep NVIDIA's EGL driver out of the window when a Mesa GPU does all its drawing (Linux)."""

import ctypes
import logging
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

from verstehen.desktop.compositor_gpu import compositor_device

VENDOR_VARIABLE = "__EGL_VENDOR_LIBRARY_FILENAMES"
# Any of these means somebody already chose a driver.
DRIVER_CHOICES = (
    VENDOR_VARIABLE,
    "__EGL_VENDOR_LIBRARY_DIRS",
    "__GLX_VENDOR_LIBRARY_NAME",
    "__NV_PRIME_RENDER_OFFLOAD",
    "GBM_BACKEND",
)
MESA_DRIVERS = frozenset({"amdgpu", "i915", "nouveau", "radeon", "xe"})
MESA_VENDOR_FILE = "50_mesa.json"
VENDOR_DIR = Path("/usr/share/glvnd/egl_vendor.d")
SYS_DIR = Path("/sys")
EGL_EXTENSIONS = 0x3055
logger = logging.getLogger(__name__)


def use_mesa_egl_when_safe() -> None:
    """Load Mesa's EGL driver alone; the variable is removed again, so no child inherits it."""
    if sys.platform != "linux":
        return
    if blocker := mesa_only_blocker(os.environ, SYS_DIR, VENDOR_DIR, compositor_device):
        logger.info("Keeping every EGL driver: %s", blocker)
        return
    os.environ[VENDOR_VARIABLE] = str(VENDOR_DIR / MESA_VENDOR_FILE)
    try:
        # libglvnd loads its drivers on the first query and never reads the variable again.
        egl = ctypes.CDLL("libEGL.so.1")
        egl.eglQueryString.argtypes = [ctypes.c_void_p, ctypes.c_int]
        egl.eglQueryString.restype = ctypes.c_char_p
        egl.eglQueryString(None, EGL_EXTENSIONS)
        logger.info("Loaded Mesa's EGL driver only")
    except OSError, AttributeError:
        logger.warning("Could not load EGL early", exc_info=True)
    finally:
        del os.environ[VENDOR_VARIABLE]


def mesa_only_blocker(
    environment: Mapping[str, str],
    sys_dir: Path,
    vendor_dir: Path,
    main_device: Callable[[Path], int | None],
) -> str | None:
    """Why the window must keep every EGL driver, or None when Mesa's alone is safe."""
    for name in DRIVER_CHOICES:
        if name in environment:
            return f"{name} is set"
    wayland = _wayland_socket(environment)
    if wayland is None:
        return "not a Wayland session"
    if not (vendor_dir / MESA_VENDOR_FILE).is_file():
        return "Mesa's EGL vendor file is missing"
    if not any(vendor_dir.glob("*nvidia*.json")):
        return "no NVIDIA EGL driver is installed"
    screens = _screen_drivers(sys_dir)
    if not screens or not screens <= MESA_DRIVERS:
        return f"the screens' drivers are {sorted(screens)}"
    device = main_device(wayland)
    if device is None:
        return "the compositor did not name its GPU"
    number = f"{os.major(device)}:{os.minor(device)}"
    driver = _driver(sys_dir / "dev" / "char" / number)
    if driver not in MESA_DRIVERS:
        return f"the compositor draws with the {driver or 'unknown'} driver"
    return None


def _wayland_socket(environment: Mapping[str, str]) -> Path | None:
    """The socket Qt will connect to; None for X11 and for anything unclear."""
    if not environment.get("QT_QPA_PLATFORM", "wayland").startswith("wayland"):
        return None
    display = environment.get("WAYLAND_DISPLAY")
    if not display:
        return None
    return Path(environment.get("XDG_RUNTIME_DIR", "/")) / display


def _screen_drivers(sys_dir: Path) -> set[str]:
    """The drivers of the GPUs that have a screen connected, or may have one."""
    drivers = set()
    for connector in (sys_dir / "class" / "drm").glob("card*-*"):
        try:
            status = (connector / "status").read_text().strip()
        except OSError:
            status = "unknown"
        if status != "disconnected":
            card = connector.name.split("-")[0]
            drivers.add(_driver(sys_dir / "class" / "drm" / card) or "unknown")
    return drivers


def _driver(device_dir: Path) -> str | None:
    try:
        return (device_dir / "device" / "driver").readlink().name
    except OSError:
        return None
