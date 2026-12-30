"""Reads bo_trace.so's logs: the buffers live now, and which component asked for each."""

from collections import defaultdict
from pathlib import Path


def live(directory: Path) -> list[dict]:
    """Allocations and imports not yet freed, over every process that logged."""
    buffers = []
    for log in directory.glob("*.log"):
        held: dict[str, list[dict]] = defaultdict(list)
        for line in log.read_text().splitlines():
            fields = line.split("\t")
            if fields[0] == "F":
                if held[fields[1]]:
                    held[fields[1]].pop()
            else:
                held[fields[1]].append(
                    {
                        "pid": int(log.stem),
                        "imported": fields[0] == "I",
                        "bytes": int(fields[2]),
                        "heap": int(fields[3]),
                        "thread": fields[4],
                        "stack": fields[5] if len(fields) > 5 else "",
                    }
                )
        # A buffer imported while held is one buffer: libdrm hands back the same handle.
        buffers += [entries[0] for entries in held.values() if entries]
    return buffers


def owner(buffer: dict) -> str:
    """The component that asked: the outermost Qt or Chromium layer named on the stack."""
    libraries = [frame.partition("!")[0] for frame in buffer["stack"].split("|")]
    symbols = buffer["stack"]
    webengine = any("WebEngineCore" in name for name in libraries)
    if buffer["thread"] not in ("python", "python3", "python3.14", "Verstehen"):
        side = f"thread {buffer['thread']}"
    elif webengine:
        side = "Qt thread in WebEngine"
    else:
        side = "Qt thread"
    for marker, name in (
        ("QRhiGles2::endFrame", "RHI frame"),
        ("QPlatformBackingStore", "backing store composition"),
        ("QWaylandEglWindow", "window surface"),
        ("eglSwapBuffers", "window swapchain"),
        ("QOpenGLFramebufferObject", "FBO"),
        ("QRhiTexture", "RHI texture"),
        ("QRhiRenderBuffer", "RHI render buffer"),
        ("QRhiSwapChain", "RHI swapchain"),
        ("QQuickWindow", "Quick scene graph"),
    ):
        if marker in symbols:
            return f"{side}: {name}"
    return side
