import asyncio
import re
from collections import deque
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from verstehen.terminal.agents import PaneKind, TerminalRefused

_ImageKind = Literal["st", "osc"]
_IMAGE_END_ST = re.compile(rb"[\x18\x1a\x1b\xc2]")
_IMAGE_END_OSC = re.compile(rb"[\x07\x18\x1a\x1b\xc2]")
_IMAGE_OPENERS: tuple[tuple[bytes, _ImageKind], ...] = (
    (b"\x1bP", "st"),
    (b"\x1b_G", "st"),
    (b"\x1b]1337;", "osc"),
)

DEFAULT_SCROLLBACK_LINES = 10_000
DEFAULT_SCROLLBACK_BYTES = 2 * 1024 * 1024
DEFAULT_SUBSCRIBER_BYTES = 1024 * 1024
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
class SizedOutput:
    """Output the PTY wrote while it had one size."""

    cols: int
    rows: int
    data: bytes


@dataclass(frozen=True)
class _SizeChange:
    """The size the PTY took at one stream position."""

    offset: int
    cols: int
    rows: int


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


def _advance_image_state(
    data: bytes, state: _ImageKind | None, pending: bytes
) -> tuple[_ImageKind | None, bytes]:
    """Track whether `data` ends inside an unclosed SIXEL, IIP, or Kitty sequence."""
    if state is None and b"\x1b" not in data:
        return None, b""
    i = 0
    length = len(data)
    while i < length:
        if state is not None:
            if pending and i == 0:
                lead = pending
                pending = b""
                if lead == b"\x1b":
                    state = None
                    if data[0] == 0x5C:
                        i = 1
                elif data[0] == 0x9C:
                    state = None
                    i = 1
                continue
            pattern = _IMAGE_END_OSC if state == "osc" else _IMAGE_END_ST
            match = pattern.search(data, i)
            if match is None:
                return state, b""
            pos = match.start()
            byte = data[pos]
            if byte == 0xC2:
                if pos + 1 >= length:
                    return state, b"\xc2"
                if data[pos + 1] == 0x9C:
                    state = None
                    i = pos + 2
                else:
                    i = pos + 1
            elif byte == 0x1B:
                if pos + 1 >= length:
                    return state, b"\x1b"
                if data[pos + 1] == 0x5C:
                    state = None
                    i = pos + 2
                else:
                    state = None
                    i = pos
            else:
                state = None
                i = pos + 1
        else:
            pos = data.find(b"\x1b", i)
            if pos == -1:
                return None, b""
            for opener, kind in _IMAGE_OPENERS:
                if data.startswith(opener, pos):
                    state = kind
                    i = pos + len(opener)
                    break
            else:
                i = pos + 1
    return state, b""


def _strip_discarded_image(
    data: bytes, state: _ImageKind, pending: bytes
) -> tuple[bytes | None, bytes]:
    """Strip discarded image bytes from `data`, preserving a split aborting ESC."""
    if pending == b"\x1b":
        if not data:
            return None, b"\x1b"
        return (data[1:], b"") if data[0] == 0x5C else (b"\x1b" + data, b"")
    if pending == b"\xc2":
        if not data:
            return None, b"\xc2"
        if data[0] == 0x9C:
            return data[1:], b""
    pattern = _IMAGE_END_OSC if state == "osc" else _IMAGE_END_ST
    i = 0
    while i < len(data):
        match = pattern.search(data, i)
        if match is None:
            return None, b""
        pos = match.start()
        byte = data[pos]
        if byte == 0xC2:
            if pos + 1 >= len(data):
                return None, b"\xc2"
            if data[pos + 1] == 0x9C:
                return data[pos + 2 :], b""
            i = pos + 1
            continue
        if byte == 0x1B:
            if pos + 1 >= len(data):
                return None, b"\x1b"
            return (
                (data[pos + 2 :], b"") if data[pos + 1] == 0x5C else (data[pos:], b"")
            )
        return data[pos + 1 :], b""
    return None, b""


def _cut_past_straddling_opener(
    segment: bytes, cut: int, state: _ImageKind | None, pending: bytes
) -> tuple[int, _ImageKind | None, bytes]:
    """Advance `cut` past any image opener that straddles it outside an open image."""
    next_state, next_pending = _advance_image_state(segment[:cut], state, pending)
    if next_state is not None:
        return cut, next_state, next_pending
    for opener, kind in _IMAGE_OPENERS:
        start = max(0, cut - len(opener) + 1)
        for pos in range(start, cut):
            end = pos + len(opener)
            if end > cut and segment.startswith(opener, pos):
                if _advance_image_state(segment[:pos], state, pending)[0] is None:
                    return end, kind, b""
    return cut, next_state, next_pending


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
        self._discard_image: _ImageKind | None = None
        self._discard_pending = b""

    def _consume_discarded(self, chunk: bytes) -> bytes | None:
        if self._discard_image is None:
            return chunk
        remainder, pending = _strip_discarded_image(
            chunk, self._discard_image, self._discard_pending
        )
        if remainder is None:
            self._discard_pending = pending
            return None
        self._discard_image = None
        self._discard_pending = b""
        return remainder or None

    def _strip_discarded_front(self) -> None:
        while self._discard_image is not None and self._lines:
            front = self._lines.popleft()
            self._total_bytes -= len(front)
            remainder = self._consume_discarded(front)
            if remainder is not None:
                self._lines.appendleft(remainder)
                self._total_bytes += len(remainder)
                break

    def append(self, data: bytes) -> None:
        if not data:
            return
        self._appended_bytes += len(data)
        kept = self._consume_discarded(data)
        if kept is None:
            return
        segments = _split_lines(kept)
        if self._trailing_partial and self._lines:
            previous = self._lines.pop()
            self._total_bytes -= len(previous)
            segments[0] = previous + segments[0]
        for segment in segments:
            candidate = self._consume_discarded(segment)
            if candidate is None:
                continue
            while len(candidate) > self.max_bytes:
                while self._lines:
                    dropped = self._lines.popleft()
                    self._discard_image, self._discard_pending = _advance_image_state(
                        dropped, self._discard_image, self._discard_pending
                    )
                self._total_bytes = 0
                cut, self._discard_image, self._discard_pending = (
                    _cut_past_straddling_opener(
                        candidate,
                        len(candidate) - self.max_bytes,
                        self._discard_image,
                        self._discard_pending,
                    )
                )
                candidate = self._consume_discarded(candidate[cut:])
                if candidate is None:
                    break
            if candidate is None:
                continue
            self._lines.append(candidate)
            self._total_bytes += len(candidate)
        self._trim()
        self._trailing_partial = bool(
            self._lines and not self._lines[-1].endswith(b"\n")
        )

    def set_limits(self, max_lines: int, max_bytes: int) -> None:
        """Change the caps, dropping the oldest lines that no longer fit."""
        self.max_lines = max_lines
        self.max_bytes = max_bytes
        self._trim()
        self._trailing_partial = bool(
            self._lines and not self._lines[-1].endswith(b"\n")
        )

    def _trim(self) -> None:
        while self._lines and (
            len(self._lines) > self.max_lines or self._total_bytes > self.max_bytes
        ):
            dropped = self._lines.popleft()
            self._total_bytes -= len(dropped)
            self._discard_image, self._discard_pending = _advance_image_state(
                dropped, self._discard_image, self._discard_pending
            )
        self._strip_discarded_front()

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

    @property
    def discard_state(self) -> tuple[_ImageKind | None, bytes]:
        """Unclosed discarded image state at the end of the buffer."""
        return self._discard_image, self._discard_pending


class TerminalSubscription:
    """Live stream plus output at attach: `scrollback` a client already got, `undelivered` none did.
    Bytes count as delivered only once the client calls `mark_delivered` for them."""

    def __init__(
        self,
        scrollback: list[SizedOutput],
        undelivered: list[SizedOutput],
        undelivered_end: int,
        max_pending_bytes: int,
        unsubscribe: Callable[["TerminalSubscription"], None],
        on_delivered: Callable[[int], None],
        discard_image: _ImageKind | None = None,
        discard_pending: bytes = b"",
    ) -> None:
        self.sized_scrollback = scrollback
        self.sized_undelivered = undelivered
        self.undelivered_end = undelivered_end
        self._on_delivered = on_delivered
        self._queue: asyncio.Queue[TerminalEvent] = asyncio.Queue()
        self._max_pending_bytes = max_pending_bytes
        self._pending_bytes = 0
        self._unsubscribe = unsubscribe
        self._discard_image = discard_image
        self._discard_pending = discard_pending
        self._closed = False

    @property
    def scrollback(self) -> bytes:
        return b"".join(part.data for part in self.sized_scrollback)

    @property
    def undelivered(self) -> bytes:
        return b"".join(part.data for part in self.sized_undelivered)

    def publish(self, event: TerminalEvent) -> None:
        if isinstance(event, TerminalOutput):
            if self._discard_image is not None:
                remainder, pending = _strip_discarded_image(
                    event.data, self._discard_image, self._discard_pending
                )
                if remainder is None:
                    self._discard_pending = pending
                    return
                self._discard_image = None
                self._discard_pending = b""
                if not remainder:
                    return
                event = TerminalOutput(remainder, event.end_offset)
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


class TerminalBackend(Protocol):
    """The native process, byte I/O, and lifecycle used by a terminal pane."""

    pid: int

    def start(
        self,
        on_output: Callable[[bytes], None],
        on_exit: Callable[[int | None], None],
    ) -> None: ...

    def write(self, data: bytes) -> None: ...

    def resize(self, rows: int, cols: int) -> None: ...

    async def terminate(self, grace_seconds: float) -> None: ...


class PtyProcess:
    """One terminal pane's dimensions, scrollback, and subscriptions over a native PTY."""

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
        backend: TerminalBackend,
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
        self._size_changes = [_SizeChange(0, cols, rows)]
        self.pid = backend.pid
        self.exited = False
        self.exit_code: int | None = None
        self._backend = backend
        self._on_exit = on_exit
        self._max_subscriber_bytes = max_subscriber_bytes
        self._scrollback = ScrollbackBuffer(
            max_lines=max_scrollback_lines,
            max_bytes=max_scrollback_bytes,
        )
        self._subscribers: set[TerminalSubscription] = set()
        self._delivered_bytes = 0
        backend.start(self._receive_output, self._finish_exit)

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
        """Start a fresh process to acquire the controlling PTY and exec the command."""
        from verstehen.terminal.pty_unix import UnixPty

        try:
            backend = UnixPty(argv, cwd, env, rows, cols)
        except OSError as error:
            raise TerminalRefused(f"Failed to start {pane_kind}: {error}") from error
        return cls(
            terminal_id=terminal_id,
            session_id=session_id,
            pane_kind=pane_kind,
            pane_id=pane_id,
            cwd=cwd,
            rows=rows,
            cols=cols,
            backend=backend,
            max_scrollback_lines=max_scrollback_lines,
            max_scrollback_bytes=max_scrollback_bytes,
            max_subscriber_bytes=max_subscriber_bytes,
            on_exit=on_exit,
        )

    def set_scrollback_limits(self, max_lines: int, max_bytes: int) -> None:
        self._scrollback.set_limits(max_lines, max_bytes)

    def _publish(self, event: TerminalEvent) -> None:
        for subscriber in tuple(self._subscribers):
            subscriber.publish(event)

    def _receive_output(self, data: bytes) -> None:
        self._scrollback.append(data)
        self._publish(TerminalOutput(data, self._scrollback.appended_bytes))

    def _finish_exit(self, exit_code: int | None) -> None:
        if self.exited:
            return
        self.exit_code = exit_code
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
        discard_image, discard_pending = self._scrollback.discard_state
        subscription = TerminalSubscription(
            self._sized(snapshot[:replayed], snapshot_start),
            self._sized(snapshot[replayed:], snapshot_start + replayed),
            self._scrollback.appended_bytes,
            self._max_subscriber_bytes,
            self._subscribers.discard,
            self._mark_delivered,
            discard_image=discard_image,
            discard_pending=discard_pending,
        )
        if self.exited:
            subscription.publish(TerminalExit(self.exit_code))
        else:
            self._subscribers.add(subscription)
        return subscription

    def _sized(self, data: bytes, start: int) -> list[SizedOutput]:
        """Split output that begins at stream position `start` wherever the PTY changed size."""
        end = start + len(data)
        parts: list[SizedOutput] = []
        next_offsets = [change.offset for change in self._size_changes[1:]] + [end]
        for change, next_offset in zip(self._size_changes, next_offsets, strict=True):
            first, last = max(change.offset, start), min(next_offset, end)
            if first < last:
                part = data[first - start : last - start]
                parts.append(SizedOutput(change.cols, change.rows, part))
        return parts

    def _record_size(self) -> None:
        """Remember where this size starts, forgetting sizes whose output left the scrollback."""
        end = self._scrollback.appended_bytes
        start = end - self._scrollback.byte_count
        changes = [c for c in self._size_changes if c.offset < end]
        while len(changes) > 1 and changes[1].offset <= start:
            changes.pop(0)
        self._size_changes = [*changes, _SizeChange(end, self.cols, self.rows)]

    def _mark_delivered(self, end_offset: int) -> None:
        self._delivered_bytes = max(self._delivered_bytes, end_offset)

    def write(self, data: bytes) -> None:
        self._backend.write(data)

    def resize(self, rows: int, cols: int) -> None:
        validate_dimensions(rows, cols)
        self.rows = rows
        self.cols = cols
        self._record_size()
        self._backend.resize(rows, cols)

    async def terminate(self, grace_seconds: float = 0.5) -> None:
        await self._backend.terminate(grace_seconds)
