import asyncio
import atexit
import os
import pickle
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from io import BufferedRWPair
from threading import Lock, Timer
from typing import Any

from verstehen.pdf import CHILD_FLAG


@dataclass
class PdfRequest:
    lock: Lock = field(default_factory=Lock)
    connection: socket.socket | None = None
    cancelled: bool = False

    def cancel(self) -> None:
        with self.lock:
            self.cancelled = True
            if self.connection is not None:
                with suppress(OSError):
                    self.connection.shutdown(socket.SHUT_RDWR)


@dataclass
class PdfChild:
    process: subprocess.Popen
    connection: socket.socket
    stream: BufferedRWPair

    def close(self) -> None:
        self.process.kill()
        with suppress(OSError):
            self.stream.close()
        self.connection.close()
        self.process.wait()


class PdfWorker:
    """One lazy child shared by the reader, figure tools, and notes import."""

    def __init__(self, *, idle_seconds: float = 5):
        self.idle_seconds = idle_seconds
        self.current_request: ContextVar[PdfRequest | None] = ContextVar(
            "pdf_request", default=None
        )
        # On Linux the parent-death signal follows the thread that started the child.
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pdf")
        self.lock = Lock()
        self.child: PdfChild | None = None
        self.timer: Timer | None = None
        self.last_used = 0.0

    def start_child(self) -> PdfChild:
        command = (
            [sys.executable, CHILD_FLAG]
            if getattr(sys, "frozen", False)
            else [sys.executable, "-m", "verstehen.pdf.child"]
        )
        connection, child_socket = socket.socketpair()
        try:
            with child_socket:
                fd = child_socket.fileno()
                process = subprocess.Popen(
                    [*command, str(fd), str(os.getpid())], pass_fds=(fd,)
                )
        except BaseException:
            connection.close()
            raise
        return PdfChild(process, connection, connection.makefile("rwb"))

    def stop_child(self) -> None:
        if self.child is not None:
            self.child.close()
            self.child = None

    def close_idle(self, last_used: float) -> None:
        with self.lock:
            if self.last_used == last_used:
                self.stop_child()

    def interrupt(self) -> None:
        """Fail a running operation; a later call starts a new child."""
        if (child := self.child) is not None:
            child.process.kill()

    def close(self) -> None:
        self.interrupt()
        self.executor.shutdown(cancel_futures=True)
        with self.lock:
            if self.timer is not None:
                self.timer.cancel()
            self.stop_child()

    async def run(self, function: Callable[..., Any], *args: Any) -> Any:
        request = PdfRequest()
        submitted = self.executor.submit(self.run_request, request, function, args)
        future = asyncio.wrap_future(submitted)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            request.cancel()
            submitted.cancel()
            await asyncio.gather(asyncio.shield(future), return_exceptions=True)
            raise

    def run_request(
        self, request: PdfRequest, function: Callable[..., Any], args: tuple
    ) -> Any:
        token = self.current_request.set(request)
        try:
            return function(*args)
        finally:
            self.current_request.reset(token)

    def call(self, operation: str, *args: Any, **kwargs: Any) -> Any:
        request = self.current_request.get()
        if request is None:
            return self.executor.submit(
                self.exchange, PdfRequest(), operation, args, kwargs
            ).result()
        return self.exchange(request, operation, args, kwargs)

    def exchange(
        self, request: PdfRequest, operation: str, args: tuple, kwargs: dict
    ) -> Any:
        with self.lock:
            with request.lock:
                if request.cancelled:
                    raise RuntimeError("PDF operation cancelled")
                if self.timer is not None:
                    self.timer.cancel()
                if self.child is not None and self.child.process.poll() is not None:
                    self.stop_child()
                if self.child is None:
                    self.child = self.start_child()
                child = self.child
                request.connection = child.connection
            try:
                pickle.dump((operation, args, kwargs), child.stream, protocol=5)
                child.stream.flush()
                success, value = pickle.load(child.stream)
            except (EOFError, OSError, pickle.PickleError) as error:
                self.stop_child()
                raise ChildProcessError(
                    "PDF worker exited during the operation"
                ) from error
            finally:
                with request.lock:
                    request.connection = None
                    if request.cancelled:
                        self.stop_child()

            if self.child is not None:
                self.last_used = time.monotonic()
                self.timer = Timer(
                    self.idle_seconds, self.close_idle, args=(self.last_used,)
                )
                self.timer.daemon = True
                self.timer.start()
        if not success:
            raise value
        return value


pdf_worker = PdfWorker()
atexit.register(pdf_worker.close)
