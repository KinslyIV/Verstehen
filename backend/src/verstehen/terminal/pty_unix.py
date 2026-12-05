import asyncio
import errno
import fcntl
import os
import signal
import struct
import subprocess
import sys
import termios
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from verstehen.terminal.pty_child import PTY_CHILD_FLAG

_READ_CHUNK_SIZE = 65_536
_EXIT_POLL_SECONDS = 0.05


def _set_window_size(fd: int, rows: int, cols: int) -> None:
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def _launcher() -> list[str]:
    if sys.platform == "darwin":
        if getattr(sys, "frozen", False):
            return [sys.executable, PTY_CHILD_FLAG]
        return [sys.executable, "-I", "-m", "verstehen.terminal.pty_child"]
    return ["setsid", "--ctty"]


class UnixPty:
    """Own a Unix PTY and its child process on the terminal service's event loop."""

    def __init__(
        self,
        argv: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        rows: int,
        cols: int,
    ) -> None:
        self._loop = asyncio.get_running_loop()
        master, slave = os.openpty()
        try:
            _set_window_size(master, rows, cols)
            os.set_blocking(master, False)
            self._proc = subprocess.Popen(
                [*_launcher(), *argv],
                stdin=slave,
                stdout=slave,
                stderr=slave,
                cwd=cwd,
                env=dict(env),
            )
        except BaseException:
            os.close(master)
            raise
        finally:
            os.close(slave)
        self.pid = self._proc.pid
        self._master_fd = master
        self._write_buffer = bytearray()
        self._reader_registered = False
        self._writer_registered = False
        self._master_closed = False
        self._reaped = asyncio.Event()
        self._terminating = False
        self._terminate_task: asyncio.Task[None] | None = None

    def start(
        self,
        on_output: Callable[[bytes], None],
        on_exit: Callable[[int | None], None],
    ) -> None:
        self._on_output = on_output
        self._on_exit = on_exit
        if sys.platform == "darwin":
            self._loop.call_soon(self._poll_child)
        else:
            pidfd = os.pidfd_open(self.pid)
            self._loop.add_reader(pidfd, self._on_pidfd_ready, pidfd)
        self._register_reader()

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

    def _read_output(self) -> bool:
        """Forward one chunk to the pane; False when nothing more can be read."""
        try:
            data = os.read(self._master_fd, _READ_CHUNK_SIZE)
        except OSError as error:
            if error.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EIO):
                raise
            return False
        if not data:
            return False
        self._on_output(data)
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

    def _poll_child(self) -> None:
        exit_code = self._proc.poll()
        if exit_code is None:
            self._loop.call_later(_EXIT_POLL_SECONDS, self._poll_child)
        else:
            self._on_child_exited(exit_code)

    def _on_pidfd_ready(self, pidfd: int) -> None:
        self._loop.remove_reader(pidfd)
        os.close(pidfd)
        self._on_child_exited(self._proc.wait())

    def _on_child_exited(self, exit_code: int) -> None:
        self._reaped.set()
        if self._terminating:
            return
        while not self._master_closed and self._read_output():
            pass
        self._close_master()
        self._on_exit(exit_code)

    def write(self, data: bytes) -> None:
        if self._master_closed or not data:
            return
        self._write_buffer.extend(data)
        self._on_writable()
        if self._write_buffer:
            self._register_writer()

    def resize(self, rows: int, cols: int) -> None:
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
        self._on_exit(self._proc.returncode)
