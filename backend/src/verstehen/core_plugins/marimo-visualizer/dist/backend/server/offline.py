"""Importing this installs the process-wide guard against network and process calls.
It covers normal CPython APIs, not hostile code, native extensions or OS access."""

import os
import socket
import sys
import threading
from contextlib import contextmanager

LOOPBACK = ("127.0.0.1", "127.0.0.2", "::1")


def _install_offline():
    os.environ.update(
        PIP_DISABLE_PIP_VERSION_CHECK="1",
        PIP_NO_INDEX="1",
        UV_OFFLINE="1",
        HF_HUB_OFFLINE="1",
        HF_DATASETS_OFFLINE="1",
        DO_NOT_TRACK="1",
        # joblib/scikit-learn otherwise launch a process to count CPU cores.
        LOKY_MAX_CPU_COUNT="1",
    )
    local = threading.local()

    @contextmanager
    def allow_process():
        """Only for the server's own validator launch."""
        previous = getattr(local, "process", False)
        local.process = True
        try:
            yield
        finally:
            local.process = previous

    def denied(*args, **kwargs):
        raise PermissionError("Offline visualizer: network access is disabled")

    def loopback(address):
        return isinstance(address, tuple) and address and address[0] in LOOPBACK

    process_events = {
        "subprocess.Popen",
        "os.system",
        "os.exec",
        "os.spawn",
        "os.posix_spawn",
        "os.fork",
        "os.forkpty",
        "os.startfile",
        "os.startfile/2",
        "_winapi.CreateProcess",
        "_posixsubprocess.fork_exec",
    }
    network_events = {
        "socket.connect",
        "socket.getaddrinfo",
        "socket.getnameinfo",
        "socket.gethostbyname",
        "socket.gethostbyaddr",
        "socket.sendto",
        "socket.sendmsg",
        "http.client.connect",
        "urllib.Request",
        "ftplib.connect",
        "smtplib.connect",
        "imaplib.open",
        "poplib.connect",
        "telnetlib.Telnet",
    }

    def audit(event, args):
        if event in process_events:
            if not getattr(local, "process", False):
                raise PermissionError(
                    "Offline visualizer: starting other processes is disabled"
                )
        elif event in network_events:
            if event == "urllib.Request" and args[0].lower().startswith(
                ("file:", "data:")
            ):
                return
            denied()
        elif event == "socket.bind":
            if not loopback(args[1]) or args[0].type != socket.SOCK_STREAM:
                denied()

    sys.addaudithook(audit)

    # CPython can resolve a hostname while parsing a socket address, BEFORE
    # emitting connect/bind/sendto. Reject at the Python boundary as well.
    original = socket.socket
    bind, listen = original.bind, original.listen

    def guarded_bind(sock, address):
        if not loopback(address) or sock.type != socket.SOCK_STREAM:
            denied()
        return bind(sock, address)

    def guarded_listen(sock, *args, **kwargs):
        # listen() on an unbound socket can implicitly bind to all interfaces.
        if not loopback(sock.getsockname()):
            denied()
        return listen(sock, *args, **kwargs)

    original.connect = original.connect_ex = original.sendto = denied
    original.bind = guarded_bind
    original.listen = guarded_listen
    if hasattr(original, "sendmsg"):
        original.sendmsg = denied
    socket.SocketType = original
    socket.gethostbyaddr = socket.getnameinfo = denied

    return allow_process


allow_process = _install_offline()
