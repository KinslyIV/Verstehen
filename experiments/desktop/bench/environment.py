"""Facts about the machine and build that every result carries."""

import os
import platform
import subprocess
from pathlib import Path

from bench.cdp import CDP, http_json
from bench.contention import cpu_pressure
from bench.launcher import REPOSITORY


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=REPOSITORY,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    return result.stdout.strip()


def memory() -> dict[str, int]:
    wanted = {"MemTotal", "MemAvailable", "SwapTotal", "SwapFree"}
    values = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, rest = line.partition(":")
        if key in wanted:
            values[f"{key}_kB"] = int(rest.split()[0])
    return values


def power() -> dict[str, str]:
    facts = {}
    for supply in sorted(Path("/sys/class/power_supply").glob("*")):
        for name in ("online", "status"):
            try:
                facts[f"{supply.name}.{name}"] = (supply / name).read_text().strip()
            except OSError:
                pass
    governor = Path("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor")
    if governor.exists():
        facts["governor"] = governor.read_text().strip()
    return facts


def running_x_server() -> str:
    """Whether DISPLAY belongs to Xvfb, a real X server or Xwayland."""
    display = os.environ.get("DISPLAY", "").split(".")[0]
    for process in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            args = process.read_bytes().split(b"\0")
        except OSError:
            continue
        if Path(args[0].decode(errors="replace")).name == "Xvfb":
            if display.encode() in args:
                return "xvfb"
    return "x11"


def display_server(app_env: dict[str, str]) -> str:
    platform_name = app_env.get("QT_QPA_PLATFORM", "")
    if platform_name and not platform_name.startswith(("xcb", "wayland")):
        return platform_name
    if app_env.get("WAYLAND_DISPLAY") and not platform_name.startswith("xcb"):
        return "wayland"
    return running_x_server() if app_env.get("DISPLAY") else "none"


def facts(app_env: dict[str, str]) -> dict:
    return {
        "revision": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "python": platform.python_version(),
        "kernel": platform.release(),
        "cpus": os.cpu_count(),
        "compositor": display_server(app_env),
        "desktop": os.environ.get("XDG_CURRENT_DESKTOP", ""),
        "memory": memory(),
        "load": [round(x, 2) for x in os.getloadavg()],
        "cpu_pressure": cpu_pressure(),
        "power": power(),
    }


def page_facts(page, port: int) -> dict:
    """The engine, window and GPU as the running app reports them over CDP."""
    window = page.evaluate(
        "({width: innerWidth, height: innerHeight, scale: devicePixelRatio, "
        "screen: [screen.width, screen.height, screen.colorDepth], "
        "engine: navigator.userAgent})"
    )
    version = http_json(port, "version")
    assert isinstance(version, dict)
    browser = CDP(version["webSocketDebuggerUrl"])
    try:
        gpu = browser.call("SystemInfo.getInfo")["gpu"]
    finally:
        browser.close()
    renderer = ", ".join(d.get("deviceString", "") for d in gpu.get("devices", []))
    software = any(word in renderer for word in ("llvmpipe", "SwiftShader"))
    return {
        **window,
        "gpu_renderer": renderer,
        "gpu_accelerated": bool(renderer) and not software,
        "gpu_features": gpu.get("featureStatus", {}),
    }
