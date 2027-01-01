"""The window's attachment to the data directory's backend, started here if none is running."""

import logging
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import Future

from verstehen.desktop.native_host import NativeHost
from verstehen.local.client import (
    START_TIMEOUT_SECONDS,
    BackendUnavailable,
    ControlLink,
    Send,
    backend_environment,
    reach_backend,
)
from verstehen.local.endpoint import shared_data_dir
from verstehen.local.messages import Cancel, Hello, Request, Welcome

logger = logging.getLogger(__name__)


class BackendLink:
    """Attaches to the backend, answers its requests, and reports when it goes away.

    Closing only detaches: the backend shuts itself down once idle."""

    def __init__(
        self,
        host: NativeHost | None = None,
        on_lost: Callable[[], None] | None = None,
        command: Sequence[str] | None = None,
    ) -> None:
        self._host = host
        self._on_lost = on_lost
        self._hosted = threading.Event()
        if host:
            self._hosted.set()
        self._early: Future[None] | None = None
        self._command = command
        self._connecting = threading.Lock()
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._link: ControlLink | None = None
        self._welcome: Welcome | None = None
        self._work: dict[int, Future[None]] = {}

    @property
    def attached(self) -> bool:
        with self._lock:
            return self._link is not None

    @property
    def port(self) -> int:
        """The backend's port, kept after it went away so the page keeps its address."""
        return self._welcome.port if self._welcome else 0

    @property
    def token(self) -> str:
        return self._welcome.token if self._welcome else ""

    @property
    def window(self) -> str:
        return (self._welcome.window or "") if self._welcome else ""

    @property
    def pid(self) -> int | None:
        with self._lock:
            if self._link is None or self._welcome is None:
                return None
            return self._welcome.pid

    def serve(self, host: NativeHost, on_lost: Callable[[], None]) -> None:
        """Give a link begun before the window its host; requests that came early wait for it."""
        self._host, self._on_lost = host, on_lost
        self._hosted.set()

    def begin(self) -> None:
        """Start attaching on a thread; the next `connect` takes this attempt's failure."""
        early = self._early = Future()

        def attach() -> None:
            try:
                self._attach()
            except Exception as error:
                early.set_exception(error)
            else:
                early.set_result(None)

        threading.Thread(target=attach, daemon=True).start()

    def connect(self, timeout: float = START_TIMEOUT_SECONDS) -> None:
        """Attach to the running backend or start one; returns at once if already attached."""
        early, self._early = self._early, None
        if early:
            early.result()
        self._attach(timeout)

    def _attach(self, timeout: float = START_TIMEOUT_SECONDS) -> None:
        with self._connecting:
            if self._closed.is_set() or self.attached:
                return
            try:
                environment = backend_environment(shared_data_dir())
            except OSError as error:
                raise BackendUnavailable(str(error)) from error
            try:
                link, welcome = reach_backend(
                    Hello(role="window", environment=environment),
                    self._received,
                    self._ended,
                    timeout=timeout,
                    command=self._command,
                    cancelled=self._closed,
                )
            except BackendUnavailable:
                if self._closed.is_set():
                    return
                raise
            with self._lock:
                if not self._closed.is_set() and not link.channel.closed.is_set():
                    self._link, self._welcome = link, welcome
                    logger.info("Attached to the backend, pid %s", welcome.pid)
                    return
            link.close()
            if not self._closed.is_set():
                raise BackendUnavailable("the server stopped")

    def _received(self, message: Request | Cancel, send: Send) -> None:
        self._hosted.wait()
        if self._host is None:
            return
        match message:
            case Request():
                work = self._host.submit(message, send)
                self._work[message.id] = work
                work.add_done_callback(lambda _: self._work.pop(message.id, None))
            case Cancel():
                if running := self._work.get(message.id):
                    running.cancel()

    def _ended(self, link: ControlLink) -> None:
        with self._lock:
            if link is not self._link:
                return
            self._link = None
        for work in list(self._work.values()):
            work.cancel()
        if not self._closed.is_set():
            logger.warning("The connection to the server was lost")
            if self._on_lost:
                self._on_lost()

    def close(self) -> None:
        """Detach for good and give up a connection still being made; safe to call twice."""
        with self._lock:
            self._closed.set()
            self._hosted.set()
            link, self._link = self._link, None
        if link is not None:
            link.close()
        for work in list(self._work.values()):
            work.cancel()
