"""One end of the private shell-backend socket, shared by both sides and free of Qt."""

import logging
import queue
import socket
import threading
from collections.abc import Callable

from pydantic import BaseModel, TypeAdapter, ValidationError

FLUSH_TIMEOUT_SECONDS = 2
logger = logging.getLogger(__name__)


class Channel[Incoming]:
    """Reads and writes messages on two threads, so a busy event loop neither delays nor misses EOF.

    `on_message` and `on_close` run on the reader thread; `on_close` runs exactly once."""

    def __init__(
        self,
        sock: socket.socket,
        incoming: TypeAdapter[Incoming],
        on_message: Callable[[Incoming], None],
        on_close: Callable[[], None],
    ) -> None:
        self._socket = sock
        self._incoming = incoming
        self._on_message = on_message
        self._on_close = on_close
        self._outgoing: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
        self.closed = threading.Event()
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._writer = threading.Thread(target=self._write, daemon=True)

    def start(self) -> None:
        self._writer.start()
        self._reader.start()

    def send(self, message: BaseModel) -> None:
        """Queue a message without blocking; it is dropped if the peer is gone."""
        self._outgoing.put(message.model_dump_json().encode() + b"\n")

    def close(self) -> None:
        """Send what is queued, then hang up."""
        self._outgoing.put(None)
        self._writer.join(FLUSH_TIMEOUT_SECONDS)
        self._hang_up()

    def _hang_up(self) -> None:
        try:
            self._socket.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def _write(self) -> None:
        while (data := self._outgoing.get()) is not None:
            try:
                self._socket.sendall(data)
            except OSError:
                return

    def _read(self) -> None:
        try:
            with self._socket.makefile("rb") as lines:
                for line in lines:
                    self._on_message(self._incoming.validate_json(line))
        except ValidationError:
            logger.error("Closing the shell channel: the peer sent an invalid message")
        except OSError:
            pass
        finally:
            self._outgoing.put(None)
            self._hang_up()
            self._writer.join()
            self._socket.close()
            self.closed.set()
            self._on_close()
