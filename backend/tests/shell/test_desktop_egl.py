import os
import socket
import struct
import threading
import time
from pathlib import Path

import pytest

from verstehen.desktop import egl
from verstehen.desktop.compositor_gpu import DMABUF, compositor_device

AMD = os.makedev(226, 129)
NVIDIA = os.makedev(226, 128)
WAYLAND = {"WAYLAND_DISPLAY": "wayland-1", "XDG_RUNTIME_DIR": "/run/user/1000"}


def machine(
    tmp_path: Path, cards: dict[str, str], screens: dict[str, str]
) -> tuple[Path, Path]:
    """A fake /sys and EGL vendor folder: GPU cards with their drivers, and connectors."""
    sys_dir = tmp_path / "sys"
    vendor_dir = tmp_path / "egl_vendor.d"
    vendor_dir.mkdir()
    for name in ("10_nvidia.json", "50_mesa.json"):
        (vendor_dir / name).write_text("{}")
    numbers = {"amdgpu": "226:129", "nvidia": "226:128", "i915": "226:128"}
    for card, driver in cards.items():
        for device in (
            sys_dir / "class" / "drm" / card / "device",
            sys_dir / "dev" / "char" / numbers[driver] / "device",
        ):
            device.mkdir(parents=True)
            (device / "driver").symlink_to(f"/sys/bus/pci/drivers/{driver}")
    for connector, status in screens.items():
        folder = sys_dir / "class" / "drm" / connector
        folder.mkdir(parents=True)
        (folder / "status").write_text(f"{status}\n")
    return sys_dir, vendor_dir


def hybrid(tmp_path: Path, **screens: str) -> tuple[Path, Path]:
    cards = {"card1": "nvidia", "card2": "amdgpu"}
    connectors = {"card2-eDP-1": "connected", "card1-HDMI-A-1": "disconnected"}
    connectors |= {name.replace("_", "-"): status for name, status in screens.items()}
    return machine(tmp_path, cards, connectors)


def blocker(
    dirs: tuple[Path, Path], environment=WAYLAND, device: int | None = AMD
) -> str | None:
    return egl.mesa_only_blocker(environment, *dirs, lambda _: device)


def test_a_hybrid_laptop_drawing_on_amd_uses_mesa_alone(tmp_path: Path):
    assert blocker(hybrid(tmp_path)) is None


def test_a_screen_wired_to_the_nvidia_gpu_keeps_every_driver(tmp_path: Path):
    dirs = hybrid(tmp_path, card1_HDMI_A_1="connected")
    assert "nvidia" in (blocker(dirs) or "")


def test_a_connector_that_may_have_a_screen_counts(tmp_path: Path):
    assert blocker(hybrid(tmp_path, card1_DP_1="unknown")) is not None


def test_an_nvidia_only_machine_keeps_every_driver(tmp_path: Path):
    dirs = machine(tmp_path, {"card1": "nvidia"}, {"card1-DP-1": "connected"})
    assert blocker(dirs, device=NVIDIA) is not None


def test_a_compositor_drawing_on_nvidia_keeps_every_driver(tmp_path: Path):
    assert "nvidia" in (blocker(hybrid(tmp_path), device=NVIDIA) or "")


def test_a_silent_compositor_keeps_every_driver(tmp_path: Path):
    assert blocker(hybrid(tmp_path), device=None) is not None


def test_no_connected_screen_keeps_every_driver(tmp_path: Path):
    dirs = machine(tmp_path, {"card2": "amdgpu"}, {"card2-eDP-1": "disconnected"})
    assert blocker(dirs) is not None


@pytest.mark.parametrize(
    "environment",
    [
        {"XDG_RUNTIME_DIR": "/run/user/1000", "DISPLAY": ":0"},
        WAYLAND | {"QT_QPA_PLATFORM": "xcb"},
        WAYLAND | {"__EGL_VENDOR_LIBRARY_FILENAMES": "/somewhere.json"},
        WAYLAND | {"__EGL_VENDOR_LIBRARY_DIRS": "/somewhere"},
        WAYLAND | {"__NV_PRIME_RENDER_OFFLOAD": "1"},
        WAYLAND | {"__GLX_VENDOR_LIBRARY_NAME": "nvidia"},
        WAYLAND | {"GBM_BACKEND": "nvidia-drm"},
    ],
)
def test_x11_and_a_chosen_driver_change_nothing(tmp_path: Path, environment):
    assert blocker(hybrid(tmp_path), environment) is not None


@pytest.mark.parametrize("missing", ["50_mesa.json", "10_nvidia.json"])
def test_both_vendor_files_must_be_there(tmp_path: Path, missing: str):
    sys_dir, vendor_dir = hybrid(tmp_path)
    (vendor_dir / missing).unlink()
    assert blocker((sys_dir, vendor_dir)) is not None


@pytest.mark.parametrize("reason", [None, "a screen is on NVIDIA"])
def test_the_vendor_choice_never_outlives_loading_the_driver(
    monkeypatch: pytest.MonkeyPatch, reason: str | None
):
    seen = []

    class FakeEGL:
        def __init__(self, name: str) -> None:
            def query(display, what):
                seen.append(os.environ.get(egl.VENDOR_VARIABLE))

            self.eglQueryString = query

    monkeypatch.delenv(egl.VENDOR_VARIABLE, raising=False)
    monkeypatch.setattr(egl.sys, "platform", "linux")
    monkeypatch.setattr(egl, "mesa_only_blocker", lambda *_: reason)
    monkeypatch.setattr(egl.ctypes, "CDLL", FakeEGL)
    egl.use_mesa_egl_when_safe()
    assert seen == ([] if reason else [str(egl.VENDOR_DIR / egl.MESA_VENDOR_FILE)])
    assert egl.VENDOR_VARIABLE not in os.environ


def message(target: int, opcode: int, body: bytes) -> bytes:
    return struct.pack("=II", target, (8 + len(body)) << 16 | opcode) + body


def serve_compositor(path: Path, version: int) -> threading.Thread:
    """A compositor that offers linux-dmabuf at `version` and draws on the AMD GPU."""
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(path))
    server.listen()

    def serve() -> None:
        connection, _ = server.accept()
        with connection, server:
            # The registry and sync requests, 12 bytes each, may arrive apart.
            connection.recv(24, socket.MSG_WAITALL)
            name = DMABUF.encode() + b"\0"
            offer = struct.pack("=II", 7, len(name)) + name + bytes(-len(name) % 4)
            offer = message(2, 0, offer + struct.pack("=I", version))
            connection.sendall(offer + message(3, 0, struct.pack("=I", 0)))
            if connection.recv(4096):
                device = struct.pack("=I", 8) + AMD.to_bytes(8, "little")
                connection.sendall(message(5, 2, device))
                while connection.recv(4096):
                    pass

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return thread


@pytest.mark.parametrize(("version", "device"), [(4, AMD), (3, None)])
def test_the_compositor_names_its_gpu_only_from_dmabuf_version_4(
    tmp_path: Path, version: int, device: int | None
):
    path = tmp_path / "w"
    thread = serve_compositor(path, version)
    assert compositor_device(path) == device
    thread.join(5)


def test_no_compositor_means_no_answer(tmp_path: Path):
    assert compositor_device(tmp_path / "nothing") is None


def test_a_slow_compositor_delays_the_window_by_one_deadline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr("verstehen.desktop.compositor_gpu.TIMEOUT_SECONDS", 0.2)
    path = tmp_path / "w"
    server = socket.socket(socket.AF_UNIX)
    server.bind(str(path))
    server.listen()

    def trickle() -> None:
        connection, _ = server.accept()
        with connection, server:
            try:
                for _ in range(20):
                    connection.sendall(message(9, 9, b""))
                    time.sleep(0.05)
            except OSError:
                return

    threading.Thread(target=trickle, daemon=True).start()
    started = time.monotonic()
    assert compositor_device(path) is None
    assert time.monotonic() - started < 0.6
