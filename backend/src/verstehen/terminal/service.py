import asyncio
import os
import shutil
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from uuid import uuid4

from verstehen.terminal.agents import (
    PANE_KINDS,
    PaneKind,
    TerminalAgent,
    TerminalRefused,
    available_agents,
    resolve_pane_argv,
)
from verstehen.terminal.pty_process import (
    DEFAULT_SCROLLBACK_BYTES,
    DEFAULT_SCROLLBACK_LINES,
    DEFAULT_SUBSCRIBER_BYTES,
    PtyProcess,
    TerminalSubscription,
    validate_dimensions,
)


def build_terminal_env() -> dict[str, str]:
    """Copy the host environment without VERSTEHEN_* internals and set xterm color vars."""
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("VERSTEHEN_")
    }
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    return env


@dataclass(frozen=True)
class PaneTerminal:
    """What reconcile left running for one pane: its terminal, or why it has none."""

    pane_id: str
    terminal: PtyProcess | None
    error: str | None = None


class TerminalService:
    """Own live PTY processes keyed by terminal id and Code session id."""

    def __init__(
        self,
        *,
        which: Callable[[str], str | None] = shutil.which,
        max_scrollback_lines: int = DEFAULT_SCROLLBACK_LINES,
        max_scrollback_bytes: int = DEFAULT_SCROLLBACK_BYTES,
        max_subscriber_bytes: int = DEFAULT_SUBSCRIBER_BYTES,
    ) -> None:
        self._which = which
        self._max_scrollback_lines = max_scrollback_lines
        self._max_scrollback_bytes = max_scrollback_bytes
        self._max_subscriber_bytes = max_subscriber_bytes
        self._terminals: dict[str, PtyProcess] = {}
        self._pane_tokens: dict[str, str] = {}

    def available_agents(self) -> list[TerminalAgent]:
        return available_agents(which=self._which)

    def open(
        self,
        session_id: str,
        pane_kind: str,
        cwd: str | Path,
        cols: int = 80,
        rows: int = 24,
        pane_id: str | None = None,
        pane_token: str | None = None,
    ) -> PtyProcess:
        """Validate pane kind, folder, and size, then spawn and register a PTY process.
        A `pane_token` identifies the pane to the app's agent routes until its terminal ends.
        """
        validate_dimensions(rows, cols)
        cwd_path = Path(cwd)
        if not cwd_path.is_dir():
            raise TerminalRefused(f"Folder does not exist: {cwd}")
        argv = resolve_pane_argv(pane_kind, which=self._which)
        if pane_kind not in PANE_KINDS:
            raise TerminalRefused(f"Unknown terminal pane kind: {pane_kind}")
        terminal_id = uuid4().hex
        terminal = PtyProcess.spawn(
            terminal_id=terminal_id,
            session_id=session_id,
            pane_kind=cast(PaneKind, pane_kind),
            pane_id=pane_id,
            argv=argv,
            cwd=cwd_path,
            env=build_terminal_env(),
            rows=rows,
            cols=cols,
            max_scrollback_lines=self._max_scrollback_lines,
            max_scrollback_bytes=self._max_scrollback_bytes,
            max_subscriber_bytes=self._max_subscriber_bytes,
            on_exit=self._revoke_pane_token,
        )
        self._terminals[terminal.id] = terminal
        if pane_token is not None:
            self._pane_tokens[pane_token] = terminal.id
        return terminal

    def pane_for_token(self, token: str) -> PtyProcess | None:
        """The running terminal a pane token was issued for; None once it ended or for an unknown token."""
        terminal = self._terminals.get(self._pane_tokens.get(token, ""))
        return None if terminal is None or terminal.exited else terminal

    def _revoke_pane_token(self, terminal: PtyProcess) -> None:
        self._pane_tokens = {
            token: terminal_id
            for token, terminal_id in self._pane_tokens.items()
            if terminal_id != terminal.id
        }

    async def reconcile(
        self,
        session_id: str,
        folder: str | Path,
        panes: Sequence[tuple[str, str]],
        *,
        cols: int = 80,
        rows: int = 24,
        restart_exited: bool = False,
    ) -> list[PaneTerminal]:
        """Make the session's terminals match `panes` (id, kind): close extras, open missing ones."""
        wanted = {pane_id for pane_id, _ in panes}
        extras = [t for t in self.list_session(session_id) if t.pane_id not in wanted]
        await asyncio.gather(*(self.close(terminal.id) for terminal in extras))
        results: list[PaneTerminal] = []
        for pane_id, kind in panes:
            existing = self.find_pane(session_id, pane_id)
            if existing is not None and existing.exited and restart_exited:
                await self.close(existing.id)
                existing = None
            if existing is None:
                try:
                    existing = self.open(
                        session_id, kind, folder, cols=cols, rows=rows, pane_id=pane_id
                    )
                except TerminalRefused as error:
                    results.append(PaneTerminal(pane_id, None, error.message))
                    continue
            results.append(PaneTerminal(pane_id, existing))
        return results

    def get(self, terminal_id: str) -> PtyProcess | None:
        return self._terminals.get(terminal_id)

    def list_session(self, session_id: str) -> list[PtyProcess]:
        return [
            terminal
            for terminal in self._terminals.values()
            if terminal.session_id == session_id
        ]

    def find_pane(self, session_id: str, pane_id: str | None) -> PtyProcess | None:
        """The session's terminal already opened for this pane, if any."""
        if pane_id is None:
            return None
        return next(
            (t for t in self.list_session(session_id) if t.pane_id == pane_id), None
        )

    def _require(self, terminal_id: str) -> PtyProcess:
        terminal = self._terminals.get(terminal_id)
        if terminal is None:
            raise TerminalRefused(f"Unknown terminal: {terminal_id}", status_code=404)
        return terminal

    def attach(self, terminal_id: str) -> TerminalSubscription:
        return self._require(terminal_id).attach()

    def write(self, terminal_id: str, data: bytes) -> None:
        self._require(terminal_id).write(data)

    def resize(self, terminal_id: str, rows: int, cols: int) -> None:
        self._require(terminal_id).resize(rows, cols)

    async def close(self, terminal_id: str) -> bool:
        terminal = self._terminals.pop(terminal_id, None)
        if terminal is None:
            return False
        await terminal.terminate()
        return True

    async def close_session(self, session_id: str) -> None:
        ids = [
            terminal_id
            for terminal_id, terminal in self._terminals.items()
            if terminal.session_id == session_id
        ]
        terminals = [self._terminals.pop(terminal_id) for terminal_id in ids]
        if terminals:
            await asyncio.gather(*(terminal.terminate() for terminal in terminals))

    async def close_all(self) -> None:
        while self._terminals:
            terminals = list(self._terminals.values())
            self._terminals.clear()
            await asyncio.gather(*(terminal.terminate() for terminal in terminals))
