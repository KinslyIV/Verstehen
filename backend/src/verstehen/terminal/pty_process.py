import asyncio
import errno
import fcntl
import os
import signal
import struct
import subprocess
import termios
from collections import deque
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from verstehen.terminal.agents import PaneKind, TerminalRefused

DEFAULT_SCROLLBACK_LINES = 10_000
DEFAULT_SCROLLBACK_BYTES = 2 * 1024 * 1024
DEFAULT_SUBSCRIBER_BYTES = 1024 * 1024
_READ_CHUNK_SIZE = 65_536
MIN_TERMINAL_DIMENSION = 1
MAX_TERMINAL_DIMENSION = 1000


def validate_dimensions(rows: int, cols: int) -> None:
    for value in (rows, cols):
        if not MIN_TERMINAL_DIMENSION <= value <= MAX_TERMINAL_DIMENSION:
            raise TerminalRefused(
                f"Terminal dimensions must be {MIN_TERMINAL_DIMENSION} to {MAX_TERMINAL_DIMENSION}."
            )


@dataclass(frozen=True)
class TerminalOutput:
    """Live output; `end_offset` is the stream position after its last byte."""

    data: bytes
    end_offset: int = 0


@dataclass(frozen=True)
class TerminalExit:
    exit_code: int | None


@dataclass(frozen=True)
class TerminalLagged:
    """The subscriber fell too far behind and was dropped; it can reattach from scrollback."""


TerminalEvent = TerminalOutput | TerminalExit | TerminalLagged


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
        self._appended_bytes = 0
        self._trailing_partial = False

    def append(self, data: bytes) -> None:
        if not data:
            return
        self._appended_bytes += len(data)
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

    @property
    def appended_bytes(self) -> int:
        """Every byte ever appended; the snapshot is the stream's newest `byte_count` bytes."""
        return self._appended_bytes


class TerminalSubscription:
    """Live stream plus output at attach: `scrollback` a client already got, `undelivered` none did.
    Bytes count as delivered only once the client calls `mark_delivered` for them."""

    def __init__(
        self,
        scrollback: bytes,
        undelivered: bytes,
        undelivered_end: int,
        max_pending_bytes: int,
        unsubscribe: Callable[["TerminalSubscription"], None],
        on_delivered: Callable[[int], None],
    ) -> None:
        self.scrollback = scrollback
        self.undelivered = undelivered
        self.undelivered_end = undelivered_end
        self._on_delivered = on_delivered
        self._queue: asyncio.Queue[TerminalEvent] = asyncio.Queue()
        self._max_pending_bytes = max_pending_bytes
        self._pending_bytes = 0
        self._unsubscribe = unsubscribe
        self._closed = False

    def publish(self, event: TerminalEvent) -> None:
        if isinstance(event, TerminalOutput):
            if self._pending_bytes + len(event.data) > self._max_pending_bytes:
                self._drop_for_lag()
                return
            self._pending_bytes += len(event.data)
        self._queue.put_nowait(event)

    def mark_delivered(self, end_offset: int) -> None:
        """Record that the client was sent the stream up to `end_offset`."""
        self._on_delivered(end_offset)

    def _drop_for_lag(self) -> None:
        self._queue = asyncio.Queue()
        self._pending_bytes = 0
        self._queue.put_nowait(TerminalLagged())
        self.close()

    async def receive(self) -> TerminalEvent:
        event = await self._queue.get()
        if isinstance(event, TerminalOutput):
            self._pending_bytes -= len(event.data)
        return event

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._unsubscribe(self)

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
                if isinstance(event, TerminalExit | TerminalLagged):
                    return
        finally:
            self.close()


def _set_window_size(fd: int, rows: int, cols: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


class PtyProcess:
    """One child on its own PTY: scrollback, capped subscribers, and a reaper independent of output.
    `widest_cols` is the widest the PTY has been: scrollback laid out for it needs that width.
    """

    def __init__(
        self,
        *,
        terminal_id: str,
        session_id: str,
        pane_kind: PaneKind,
        pane_id: str | None,
        cwd: Path,
        rows: int,
        cols: int,
        master_fd: int,
        proc: subprocess.Popen[bytes],
        loop: asyncio.AbstractEventLoop,
        max_scrollback_lines: int = DEFAULT_SCROLLBACK_LINES,
        max_scrollback_bytes: int = DEFAULT_SCROLLBACK_BYTES,
        max_subscriber_bytes: int = DEFAULT_SUBSCRIBER_BYTES,
        on_exit: Callable[["PtyProcess"], None] | None = None,
    ) -> None:
        self.id = terminal_id
        self.session_id = session_id
        self.pane_kind = pane_kind
        self.pane_id = pane_id
        self.cwd = cwd
        self.rows = rows
        self.cols = cols
        self.widest_cols = cols
        self.pid: int = proc.pid
        self.exited = False
        self.exit_code: int | None = None
        self._master_fd = master_fd
        self._proc = proc
        self._loop = loop
        self._on_exit = on_exit
        self._max_subscriber_bytes = max_subscriber_bytes
        self._scrollback = ScrollbackBuffer(
            max_lines=max_scrollback_lines,
            max_bytes=max_scrollback_bytes,
        )
        self._subscribers: set[TerminalSubscription] = set()
        self._delivered_bytes = 0
        self._write_buffer = bytearray()
        self._reader_registered = False
        self._writer_registered = False
        self._master_closed = False
        self._reaped = asyncio.Event()
        self._terminating = False
        self._terminate_task: asyncio.Task[None] | None = None
        self._pidfd = os.pidfd_open(self.pid)
        self._loop.add_reader(self._pidfd, self._on_child_exited)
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
        pane_id: str | None = None,
        argv: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        rows: int = 24,
        cols: int = 80,
        max_scrollback_lines: int = DEFAULT_SCROLLBACK_LINES,
        max_scrollback_bytes: int = DEFAULT_SCROLLBACK_BYTES,
        max_subscriber_bytes: int = DEFAULT_SUBSCRIBER_BYTES,
        on_exit: Callable[["PtyProcess"], None] | None = None,
    ) -> "PtyProcess":
        """Start argv through `setsid --ctty` on a new PTY, so no Python runs in the child."""
        loop = asyncio.get_running_loop()
        master, slave = os.openpty()
        try:
            _set_window_size(master, rows, cols)
            proc = subprocess.Popen(
                ["setsid", "--ctty", *argv],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                cwd=cwd,
                env=dict(env),
                close_fds=True,
                start_new_session=False,
            )
        except BaseException as error:
            os.close(master)
            if isinstance(error, OSError):
                raise TerminalRefused(
                    f"Failed to start {pane_kind}: {error}"
                ) from error
            raise
        finally:
            os.close(slave)
        os.set_blocking(master, False)
        return cls(
            terminal_id=terminal_id,
            session_id=session_id,
            pane_kind=pane_kind,
            pane_id=pane_id,
            cwd=cwd,
            rows=rows,
            cols=cols,
            master_fd=master,
            proc=proc,
            loop=loop,
            max_scrollback_lines=max_scrollback_lines,
            max_scrollback_bytes=max_scrollback_bytes,
            max_subscriber_bytes=max_subscriber_bytes,
            on_exit=on_exit,
        )

    def _register_reader(self) -> None:
        if not self._master_closed and not self._reader_registered:
            self._loop.add_reader(self._master_fd, self._on_readable)
            self._reader_registered = True

    def _remove_reader(self) -> None:
        if self._reader_registered:
            self._reader_registered = False
            self._loop.remove_reader(self._master_fd)

    def _register_writer(self) -> None:
        if not self._master_closed and not self._writer_registered:
            self._loop.add_writer(self._master_fd, self._on_writable)
            self._writer_registered = True

    def _remove_writer(self) -> None:
        if self._writer_registered:
            self._writer_registered = False
            self._loop.remove_writer(self._master_fd)

    def _close_master(self) -> None:
        if self._master_closed:
            return
        self._remove_reader()
        self._remove_writer()
        self._master_closed = True
        self._write_buffer.clear()
        os.close(self._master_fd)

    def _publish(self, event: TerminalEvent) -> None:
        for subscriber in tuple(self._subscribers):
            subscriber.publish(event)

    def _read_output(self) -> bool:
        """Read one chunk into scrollback and subscribers; False when nothing more can be read."""
        try:
            data = os.read(self._master_fd, _READ_CHUNK_SIZE)
        except OSError as error:
            if error.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EIO):
                raise
            return False
        if not data:
            return False
        self._scrollback.append(data)
        self._publish(TerminalOutput(data, self._scrollback.appended_bytes))
        return True

    def _on_readable(self) -> None:
        if not self._read_output():
            self._remove_reader()

    def _on_writable(self) -> None:
        if not self._write_buffer:
            self._remove_writer()
            return
        try:
            written = os.write(self._master_fd, self._write_buffer)
        except BlockingIOError:
            return
        except OSError:
            self._write_buffer.clear()
            self._remove_writer()
            return
        del self._write_buffer[:written]
        if not self._write_buffer:
            self._remove_writer()

    def _on_child_exited(self) -> None:
        self._loop.remove_reader(self._pidfd)
        os.close(self._pidfd)
        self.exit_code = self._proc.wait()
        self._reaped.set()
        if self._terminating:
            return
        while not self._master_closed and self._read_output():
            pass
        self._close_master()
        self._finish_exit()

    def _finish_exit(self) -> None:
        if self.exited:
            return
        self.exited = True
        self._publish(TerminalExit(self.exit_code))
        self._subscribers.clear()
        if self._on_exit is not None:
            self._on_exit(self)

    def attach(self) -> TerminalSubscription:
        """Split the scrollback into what a client already received and what none did, then subscribe."""
        snapshot = self._scrollback.snapshot()
        snapshot_start = self._scrollback.appended_bytes - len(snapshot)
        replayed = max(0, min(len(snapshot), self._delivered_bytes - snapshot_start))
        subscription = TerminalSubscription(
            snapshot[:replayed],
            snapshot[replayed:],
            self._scrollback.appended_bytes,
            self._max_subscriber_bytes,
            self._subscribers.discard,
            self._mark_delivered,
        )
        if self.exited:
            subscription.publish(TerminalExit(self.exit_code))
        else:
            self._subscribers.add(subscription)
        return subscription

    subscribe = attach

    def _mark_delivered(self, end_offset: int) -> None:
        self._delivered_bytes = max(self._delivered_bytes, end_offset)

    def write(self, data: bytes) -> None:
        if self.exited or self._master_closed or not data:
            return
        self._write_buffer.extend(data)
        self._on_writable()
        if self._write_buffer:
            self._register_writer()

    def resize(self, rows: int, cols: int) -> None:
        validate_dimensions(rows, cols)
        self.rows = rows
        self.cols = cols
        self.widest_cols = max(self.widest_cols, cols)
        if not self._master_closed:
            _set_window_size(self._master_fd, rows, cols)

    def _foreground_groups(self) -> set[int]:
        """The shell's group plus the PTY's foreground group, never this process's own."""
        groups = {self.pid}
        if not self._master_closed:
            try:
                foreground = os.tcgetpgrp(self._master_fd)
            except OSError:
                foreground = 0
            if foreground > 0:
                groups.add(foreground)
        groups.discard(os.getpgrp())
        return groups

    def _signal_groups(self, groups: set[int], sig: int) -> None:
        if not self._reaped.is_set():
            self._proc.send_signal(sig)
        for group in groups:
            try:
                os.killpg(group, sig)
            except ProcessLookupError, PermissionError:
                pass

    @staticmethod
    def _any_alive(groups: set[int]) -> bool:
        for group in groups:
            try:
                os.killpg(group, 0)
                return True
            except ProcessLookupError, PermissionError:
                continue
        return False

    async def _wait_gone(self, groups: set[int], timeout: float) -> bool:
        deadline = self._loop.time() + timeout
        while not self._reaped.is_set() or self._any_alive(groups):
            if self._loop.time() >= deadline:
                return False
            await asyncio.sleep(0.01)
        return True

    async def terminate(self, grace_seconds: float = 0.5) -> None:
        """Idempotently stop the shell and the foreground job: SIGHUP, then SIGKILL after grace."""
        if self._terminate_task is None:
            self._terminate_task = asyncio.create_task(
                self._terminate_impl(grace_seconds)
            )
        await asyncio.shield(self._terminate_task)

    async def _terminate_impl(self, grace_seconds: float) -> None:
        self._terminating = True
        groups = self._foreground_groups()
        self._close_master()
        if not self._reaped.is_set() or self._any_alive(groups):
            self._signal_groups(groups, signal.SIGHUP)
            self._signal_groups(groups, signal.SIGCONT)
            if not await self._wait_gone(groups, grace_seconds):
                self._signal_groups(groups, signal.SIGKILL)
                await self._wait_gone(groups, 5.0)
        self._finish_exit()
