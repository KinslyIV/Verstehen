"""Ask the Wayland compositor which GPU it draws with, through linux-dmabuf's default feedback."""

import socket
import struct
import sys
import time
from collections.abc import Iterator
from pathlib import Path

DMABUF = "zwp_linux_dmabuf_v1"
# Object ids a client hands out in order; 1 is the display itself.
DISPLAY, REGISTRY, SYNCED, DMABUF_OBJECT, FEEDBACK = 1, 2, 3, 4, 5
# For the whole question: the window waits for the answer.
TIMEOUT_SECONDS = 0.5


def compositor_device(socket_path: Path) -> int | None:
    """The device number of the compositor's main GPU, or None when it does not say."""
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(TIMEOUT_SECONDS)
            connection.connect(str(socket_path))
            return _main_device(connection)
    except OSError, ValueError, struct.error:
        return None


def _main_device(connection: socket.socket) -> int | None:
    events = _events(connection)
    _request(connection, DISPLAY, 1, struct.pack("=I", REGISTRY))
    _request(connection, DISPLAY, 0, struct.pack("=I", SYNCED))
    dmabuf: int | None = None
    for target, opcode, body in events:
        if target == REGISTRY and opcode == 0:
            name, length = struct.unpack_from("=II", body)
            interface = body[8 : 8 + length - 1].decode()
            version = struct.unpack_from("=I", body, len(body) - 4)[0]
            if interface == DMABUF and version >= 4:
                dmabuf = name
        elif target == SYNCED:
            break
    if dmabuf is None:
        return None
    text = DMABUF.encode() + b"\0"
    bind = struct.pack("=II", dmabuf, len(text)) + text + bytes(-len(text) % 4)
    _request(connection, REGISTRY, 0, bind + struct.pack("=II", 4, DMABUF_OBJECT))
    _request(connection, DMABUF_OBJECT, 2, struct.pack("=I", FEEDBACK))
    for target, opcode, body in events:
        if target == FEEDBACK and opcode == 2:
            length = struct.unpack_from("=I", body)[0]
            return int.from_bytes(body[4 : 4 + length], sys.byteorder)
        if target == DISPLAY and opcode == 0 or target == FEEDBACK and opcode == 0:
            break
    return None


def _request(connection: socket.socket, target: int, opcode: int, body: bytes) -> None:
    connection.sendall(
        struct.pack("=II", target, (8 + len(body)) << 16 | opcode) + body
    )


def _events(connection: socket.socket) -> Iterator[tuple[int, int, bytes]]:
    """Each message's object, opcode and body; the kernel closes any file sent along."""
    deadline = time.monotonic() + TIMEOUT_SECONDS
    buffer = b""
    while True:
        while len(buffer) >= 8:
            target, word = struct.unpack_from("=II", buffer)
            size = word >> 16
            if size < 8:
                raise ValueError("not a Wayland message")
            if len(buffer) < size:
                break
            yield target, word & 0xFFFF, buffer[8:size]
            buffer = buffer[size:]
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        connection.settimeout(remaining)
        received = connection.recv(4096)
        if not received:
            return
        buffer += received
