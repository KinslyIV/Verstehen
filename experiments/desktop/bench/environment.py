"""Facts about the machine and build that every result carries."""

import hashlib
import os
import platform
import subprocess
from pathlib import Path

from bench.cdp import CDP, http_json
from bench.contention import cpu_pressure
from bench.launcher import REPOSITORY, VARIANTS
from bench.processes import socket_inodes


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


def file_hash(*paths: Path) -> str:
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()[:16]


def app_build_hash() -> str:
    """Of every file in app/build, so results from another frontend are never mixed."""
    build = REPOSITORY / "app" / "build"
    return file_hash(*sorted(path for path in build.rglob("*") if path.is_file()))


def window_system(pids: list[int]) -> str:
    """Which display sockets the app's processes are really connected to."""
    mine = socket_inodes(pids)
    lines = subprocess.run(
        ["ss", "-xnH"], capture_output=True, text=True, check=True, timeout=30
    ).stdout.splitlines()
    found = set()
    for fields in (line.split() for line in lines):
        # The server's end names the socket path; its peer inode is the app's end.
        if len(fields) >= 8 and fields[7] in mine:
            if "wayland" in fields[4]:
                found.add("wayland")
            elif "/.X11-unix/" in fields[4]:
                found.add("x11")
    return "+".join(sorted(found)) or "unknown"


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


def fingerprint(variant: str, app_env: dict[str, str]) -> dict[str, str]:
    """What two runs must share to be counted together, known before the app starts."""
    return {
        "revision": git("rev-parse", "HEAD"),
        "app_build": app_build_hash(),
        "variant_file": file_hash(VARIANTS / f"{variant}.toml"),
        "compositor": display_server(app_env),
    }


def facts(variant: str, app_env: dict[str, str]) -> dict:
    return {
        **fingerprint(variant, app_env),
        "dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "python": platform.python_version(),
        "kernel": platform.release(),
        "cpus": os.cpu_count(),
        "desktop": os.environ.get("XDG_CURRENT_DESKTOP", ""),
        "memory": memory(),
        "load": [round(x, 2) for x in os.getloadavg()],
        "cpu_pressure": cpu_pressure(),
        "power": power(),
    }


def page_facts(page, port: int) -> dict:
    """The engine, window, GPU and browser flags as the running app reports them over CDP."""
    window = page.evaluate(
        "({width: innerWidth, height: innerHeight, scale: devicePixelRatio, "
        "screen: [screen.width, screen.height, screen.colorDepth], "
        "engine: navigator.userAgent})"
    )
    version = http_json(port, "version")
    assert isinstance(version, dict)
    browser = CDP(version["webSocketDebuggerUrl"])
    try:
        system = browser.call("SystemInfo.getInfo")
    finally:
        browser.close()
    gpu = system["gpu"]
    renderer = ", ".join(d.get("deviceString", "") for d in gpu.get("devices", []))
    software = any(word in renderer for word in ("llvmpipe", "SwiftShader"))
    return {
        **window,
        "gpu_renderer": renderer,
        "gpu_accelerated": bool(renderer) and not software,
        "gpu_features": gpu.get("featureStatus", {}),
        "browser_flags": system.get("commandLine", ""),
    }
