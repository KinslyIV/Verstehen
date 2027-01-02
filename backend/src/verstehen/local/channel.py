"""One end of a private connection between the backend and a window or client, free of Qt."""

import contextlib
import logging
import socket
import threading
from collections.abc import Callable

from pydantic import BaseModel, TypeAdapter, ValidationError

logger = logging.getLogger(__name__)


class Channel[Incoming]:
    """Sends and receives JSON lines, reading on its own thread so a busy loop never misses EOF.

    `on_message` and `on_close` run on that thread; `on_close` runs exactly once after `start`."""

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
        self._sending = threading.Lock()
        self.closed = threading.Event()

    def start(self) -> None:
        """Begin reading, once whoever the callbacks use has this channel."""
        threading.Thread(target=self._read, daemon=True).start()

    def send(self, message: BaseModel) -> None:
        """Write one message; it is dropped if the peer is gone."""
        data = message.model_dump_json().encode() + b"\n"
        with self._sending, contextlib.suppress(OSError):
            self._socket.sendall(data)

    def close(self) -> None:
        """Hang up; the reading thread then closes the socket."""
        with contextlib.suppress(OSError):
            self._socket.shutdown(socket.SHUT_RDWR)

    def _read(self) -> None:
        try:
            with self._socket.makefile("rb") as lines:
                for line in lines:
                    self._on_message(self._incoming.validate_json(line))
        except ValidationError:
            logger.error("Closing the channel: the peer sent an invalid message")
        except OSError:
            pass
        finally:
            self.close()
            with self._sending:
                self._socket.close()
            self.closed.set()
            self._on_close()
