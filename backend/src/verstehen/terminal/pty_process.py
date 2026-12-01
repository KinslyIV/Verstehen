import asyncio
import errno
import os
import signal
import time
from collections import deque
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from verstehen.terminal.agents import PaneKind, TerminalRefused

if TYPE_CHECKING:
    from ptyprocess import PtyProcess as RawPtyProcess

DEFAULT_SCROLLBACK_LINES = 10_000
DEFAULT_SCROLLBACK_BYTES = 2 * 1024 * 1024
_READ_CHUNK_SIZE = 65_536


@dataclass(frozen=True)
class TerminalOutput:
    data: bytes


@dataclass(frozen=True)
class TerminalExit:
    exit_code: int | None


TerminalEvent = TerminalOutput | TerminalExit


def _split_lines(data: bytes) -> list[bytes]:
    parts = data.split(b"\n")
    lines = [part + b"\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


class ScrollbackBuffer:
    """Bounded in-memory buffer of raw PTY output capped by lines and bytes."""

    def __init__(
        self,
        max_lines: int = DEFAULT_SCROLLBACK_LINES,
        max_bytes: int = DEFAULT_SCROLLBACK_BYTES,
    ) -> None:
        if max_lines < 1 or max_bytes < 1:
            raise ValueError("Scrollback limits must be positive.")
        self.max_lines = max_lines
        self.max_bytes = max_bytes
        self._lines: deque[bytes] = deque()
        self._total_bytes = 0
        self._trailing_partial = False

    def append(self, data: bytes) -> None:
        if not data:
            return
        segments = _split_lines(data)
        if self._trailing_partial and self._lines:
            previous = self._lines.pop()
            self._total_bytes -= len(previous)
            segments[0] = previous + segments[0]
        for segment in segments:
            if len(segment) > self.max_bytes:
                segment = segment[-self.max_bytes :]
            self._lines.append(segment)
            self._total_bytes += len(segment)
        while self._lines and (
            len(self._lines) > self.max_lines or self._total_bytes > self.max_bytes
        ):
            dropped = self._lines.popleft()
            self._total_bytes -= len(dropped)
        self._trailing_partial = bool(
            self._lines and not self._lines[-1].endswith(b"\n")
        )

    def snapshot(self) -> bytes:
        return b"".join(self._lines)

    @property
    def line_count(self) -> int:
        return len(self._lines)

    @property
    def byte_count(self) -> int:
        return self._total_bytes


class TerminalSubscription:
    """Live stream subscription paired with the atomic scrollback snapshot at attach time."""

    def __init__(
        self,
        scrollback: bytes,
        queue: asyncio.Queue[TerminalEvent],
        unsubscribe: Callable[[asyncio.Queue[TerminalEvent]], None],
    ) -> None:
        self.scrollback = scrollback
        self._queue = queue
        self._unsubscribe = unsubscribe
        self._closed = False

    async def receive(self) -> TerminalEvent:
        return await self._queue.get()

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._unsubscribe(self._queue)

    def __enter__(self) -> "TerminalSubscription":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    async def __aenter__(self) -> "TerminalSubscription":
        return self

    async def __aexit__(self, *_: object) -> None:
        self.close()

    async def __aiter__(self) -> AsyncIterator[TerminalEvent]:
        try:
            while True:
                event = await self.receive()
                yield event
                if isinstance(event, TerminalExit):
                    return
        finally:
            self.close()


def _decode_wait_status(status: int) -> int | None:
    if os.WIFEXITED(status):
        return os.WEXITSTATUS(status)
    if os.WIFSIGNALED(status):
        return -os.WTERMSIG(status)
    return None


class PtyProcess:
    """Async wrapper around a single ptyprocess child, scrollback, and subscribers."""

    def __init__(
        self,
        *,
        terminal_id: str,
        session_id: str,
        pane_kind: PaneKind,
        cwd: Path,
        rows: int,
        cols: int,
        proc: "RawPtyProcess",
        loop: asyncio.AbstractEventLoop,
        max_scrollback_lines: int = DEFAULT_SCROLLBACK_LINES,
        max_scrollback_bytes: int = DEFAULT_SCROLLBACK_BYTES,
        on_exit: Callable[["PtyProcess"], None] | None = None,
    ) -> None:
        self.id = terminal_id
        self.session_id = session_id
        self.pane_kind = pane_kind
        self.cwd = cwd
        self.rows = rows
        self.cols = cols
        self.pid: int = proc.pid
        self.exited = False
        self.exit_code: int | None = None
        self._proc = proc
        self._loop = loop
        self._on_exit = on_exit
        self._scrollback = ScrollbackBuffer(
            max_lines=max_scrollback_lines,
            max_bytes=max_scrollback_bytes,
        )
        self._subscribers: set[asyncio.Queue[TerminalEvent]] = set()
        self._write_buffer = bytearray()
        self._reader_registered = False
        self._writer_registered = False
        self._fd_closed = False
        self._reaped = False
        self._terminating = False
        self._exit_notified = False
        self._reap_task: asyncio.Task[None] | None = None
        self._terminate_task: asyncio.Task[None] | None = None
        self._register_reader()

    @property
    def terminal_id(self) -> str:
        return self.id

    @classmethod
    def spawn(
        cls,
        *,
        terminal_id: str,
        session_id: str,
        pane_kind: PaneKind,
        argv: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        rows: int = 24,
        cols: int = 80,
        max_scrollback_lines: int = DEFAULT_SCROLLBACK_LINES,
        max_scrollback_bytes: int = DEFAULT_SCROLLBACK_BYTES,
        on_exit: Callable[["PtyProcess"], None] | None = None,
    ) -> "PtyProcess":
        """Spawn a child process in a new PTY and wire async output reading."""
        import ptyprocess

        loop = asyncio.get_running_loop()
        try:
            proc = ptyprocess.PtyProcess.spawn(
                list(argv),
                cwd=str(cwd),
                env=dict(env),
                dimensions=(rows, cols),
            )
        except OSError as error:
            raise TerminalRefused(f"Failed to start {pane_kind}: {error}") from error
        os.set_blocking(proc.fd, False)
        return cls(
            terminal_id=terminal_id,
            session_id=session_id,
            pane_kind=pane_kind,
            cwd=cwd,
            rows=rows,
            cols=cols,
            proc=proc,
            loop=loop,
            max_scrollback_lines=max_scrollback_lines,
            max_scrollback_bytes=max_scrollback_bytes,
            on_exit=on_exit,
        )

    def _register_reader(self) -> None:
        if not self._fd_closed and not self._reader_registered:
            self._loop.add_reader(self._proc.fd, self._on_readable)
            self._reader_registered = True

    def _remove_reader(self) -> None:
        if self._reader_registered:
            self._reader_registered = False
            try:
                self._loop.remove_reader(self._proc.fd)
            except OSError, ValueError:
                pass

    def _register_writer(self) -> None:
        if not self._fd_closed and not self._writer_registered:
            self._loop.add_writer(self._proc.fd, self._on_writable)
            self._writer_registered = True

    def _remove_writer(self) -> None:
        if self._writer_registered:
            self._writer_registered = False
            try:
                self._loop.remove_writer(self._proc.fd)
            except OSError, ValueError:
                pass

    def _remove_io(self) -> None:
        self._remove_reader()
        self._remove_writer()

    def _close_fd(self) -> None:
        if self._fd_closed:
            return
        self._fd_closed = True
        self._write_buffer.clear()
        self._proc.closed = True
        self._proc.fd = -1
        try:
            self._proc.fileobj.close()
        except OSError:
            pass

    def _on_readable(self) -> None:
        if self._fd_closed:
            return
        try:
            data = os.read(self._proc.fd, _READ_CHUNK_SIZE)
        except BlockingIOError:
            return
        except OSError as error:
            if error.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                return
            self._handle_eof()
            return
        if not data:
            self._handle_eof()
            return
        self._scrollback.append(data)
        event = TerminalOutput(data)
        for queue in tuple(self._subscribers):
            queue.put_nowait(event)

    def _on_writable(self) -> None:
        if self._fd_closed or not self._write_buffer:
            self._remove_writer()
            return
        try:
            written = os.write(self._proc.fd, self._write_buffer)
        except BlockingIOError:
            return
        except OSError as error:
            if error.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                return
            self._write_buffer.clear()
            self._remove_writer()
            return
        if written > 0:
            del self._write_buffer[:written]
        if not self._write_buffer:
            self._remove_writer()

    def _handle_eof(self) -> None:
        self._remove_io()
        self._close_fd()
        if self._terminating:
            return
        if self._try_reap():
            self._finish_exit(self.exit_code)
            return
        if self._reap_task is None:
            self._reap_task = self._loop.create_task(self._reap_after_eof())

    async def _reap_after_eof(self) -> None:
        deadline = time.monotonic() + 1.0
        delay = 0.005
        while not self._reaped and not self._terminating:
            if self._try_reap():
                self._finish_exit(self.exit_code)
                return
            if time.monotonic() >= deadline:
                break
            await asyncio.sleep(delay)
            delay = min(delay * 1.5, 0.05)
        if not self._reaped and not self._terminating:
            self._finish_exit(None)

    def _try_reap(self) -> bool:
        if self._reaped:
            return True
        try:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
        except ChildProcessError:
            self._mark_reaped(self.exit_code)
            return True
        if pid == 0:
            return False
        self._mark_reaped(_decode_wait_status(status))
        return True

    def _mark_reaped(self, exit_code: int | None) -> None:
        self._reaped = True
        self._proc.terminated = True
        if self.exit_code is None:
            self.exit_code = exit_code

    def _finish_exit(self, exit_code: int | None) -> None:
        if self.exit_code is None:
            self.exit_code = exit_code
        self.exited = True
        if not self._exit_notified:
            self._exit_notified = True
            event = TerminalExit(self.exit_code)
            for queue in tuple(self._subscribers):
                queue.put_nowait(event)
            self._subscribers.clear()
            if self._on_exit is not None:
                self._on_exit(self)

    def attach(self) -> TerminalSubscription:
        """Return an atomic scrollback snapshot and a live subscription to future events."""
        scrollback = self._scrollback.snapshot()
        queue: asyncio.Queue[TerminalEvent] = asyncio.Queue()
        if self.exited:
            queue.put_nowait(TerminalExit(self.exit_code))
            return TerminalSubscription(scrollback, queue, lambda _: None)
        self._subscribers.add(queue)
        return TerminalSubscription(scrollback, queue, self._subscribers.discard)

    subscribe = attach

    def write(self, data: bytes) -> None:
        if self.exited or self._fd_closed or not data:
            return
        if self._write_buffer:
            self._write_buffer.extend(data)
            self._register_writer()
            return
        try:
            written = os.write(self._proc.fd, data)
        except BlockingIOError:
            self._write_buffer.extend(data)
            self._register_writer()
            return
        except OSError as error:
            if error.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                self._write_buffer.extend(data)
                self._register_writer()
                return
            self._handle_eof()
            return
        if written < len(data):
            self._write_buffer.extend(data[written:])
            self._register_writer()

    def resize(self, rows: int, cols: int) -> None:
        if rows < 1 or cols < 1:
            raise TerminalRefused("Terminal dimensions must be positive.")
        self.rows = rows
        self.cols = cols
        if self.exited or self._fd_closed:
            return
        try:
            self._proc.setwinsize(rows, cols)
        except OSError:
            pass

    def _signal_group(self, sig: int) -> None:
        for sender, target in ((os.killpg, self.pid), (os.kill, self.pid)):
            try:
                sender(target, sig)
                return
            except ProcessLookupError, PermissionError:
                continue

    async def _wait_until_reaped(self) -> None:
        for _ in range(100):
            if self._try_reap():
                return
            await asyncio.sleep(0.01)
        try:
            pid, status = os.waitpid(self.pid, 0)
        except ChildProcessError:
            self._mark_reaped(self.exit_code)
            return
        if pid == self.pid:
            self._mark_reaped(_decode_wait_status(status))

    async def terminate(self, grace_seconds: float = 0.5) -> None:
        """Idempotently stop the child process with SIGHUP, then SIGKILL after grace."""
        if self._terminate_task is None:
            self._terminate_task = asyncio.create_task(
                self._terminate_impl(grace_seconds)
            )
        await asyncio.shield(self._terminate_task)

    async def _terminate_impl(self, grace_seconds: float) -> None:
        self._terminating = True
        self._remove_io()
        if self._reap_task is not None and not self._reap_task.done():
            self._reap_task.cancel()
            try:
                await self._reap_task
            except asyncio.CancelledError:
                pass
        self._close_fd()
        if not self._reaped and not self._try_reap():
            self._signal_group(signal.SIGHUP)
            self._signal_group(signal.SIGCONT)
            deadline = time.monotonic() + max(0.0, grace_seconds)
            while not self._reaped and not self._try_reap():
                if time.monotonic() >= deadline:
                    self._signal_group(signal.SIGKILL)
                    await self._wait_until_reaped()
                    break
                await asyncio.sleep(0.01)
        self._finish_exit(self.exit_code)
