import socket


def bind_listener(listener: socket.socket, host: str, port: int) -> None:
    """Bind so a restart is not blocked by TIME_WAIT sockets left on the port."""
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind((host, port))
