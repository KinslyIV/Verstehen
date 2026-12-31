import asyncio
import hmac
import os
import shutil
from collections.abc import Callable, Coroutine, Sequence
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
from verstehen.terminal.code_agent import (
    AgentKind,
    CodeAgentLaunch,
    CodeAgentLauncher,
    add_local_no_proxy,
)
from verstehen.terminal.pty_process import (
    DEFAULT_SCROLLBACK_BYTES,
    DEFAULT_SCROLLBACK_LINES,
    DEFAULT_SUBSCRIBER_BYTES,
    PtyProcess,
    TerminalSubscription,
    validate_dimensions,
)

CLAUDE_CODE_SESSION_MARKERS = frozenset(
    {
        "CLAUDECODE",
        "CLAUDE_PID",
        "CLAUDE_EFFORT",
        "CLAUDE_AGENT_SDK_VERSION",
        "CLAUDE_CODE_ENTRYPOINT",
        "CLAUDE_CODE_EXECPATH",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDE_CODE_SESSION_ATTENDED",
        "CLAUDE_CODE_CHILD_SESSION",
        "CLAUDE_CODE_CHILD_NOTES_DIR",
        "CLAUDE_CODE_MESSAGING_SOCKET",
        "CLAUDE_CODE_MESSAGING_TOKEN",
    }
)


def build_terminal_env() -> dict[str, str]:
    """Copy the host environment without VERSTEHEN_* internals or the markers of a Claude Code
    session that started the app (a child marker turns off an agent pane's transcript).
    """
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("VERSTEHEN_") and key not in CLAUDE_CODE_SESSION_MARKERS
    }
    env["TERM"] = "xterm-256color"
    env["COLORTERM"] = "truecolor"
    return env


async def terminate_all(terminals: list[PtyProcess]) -> None:
    await asyncio.gather(*(terminal.terminate() for terminal in terminals))


@dataclass(frozen=True)
class PaneTerminal:
    """What reconcile left running for one pane: its terminal, or why it has none."""

    pane_id: str
    terminal: PtyProcess | None
    error: str | None = None
    notice: str | None = None


class TerminalService:
    """Own live PTY processes keyed by terminal id and Code session id."""

    def __init__(
        self,
        *,
        which: Callable[[str], str | None] = shutil.which,
        max_scrollback_lines: int = DEFAULT_SCROLLBACK_LINES,
        max_scrollback_bytes: int = DEFAULT_SCROLLBACK_BYTES,
        max_subscriber_bytes: int = DEFAULT_SUBSCRIBER_BYTES,
        code_agents: CodeAgentLauncher | None = None,
    ) -> None:
        self._which = which
        self._max_scrollback_lines = max_scrollback_lines
        self._max_scrollback_bytes = max_scrollback_bytes
        self._max_subscriber_bytes = max_subscriber_bytes
        self._code_agents = code_agents
        self.api_port: int | None = None
        self._terminals: dict[str, PtyProcess] = {}
        self._launches: dict[str, CodeAgentLaunch] = {}
        # Counts `close_open` calls: a reconcile begun before one must start nothing after it.
        self._closings = 0

    @property
    def window_generation(self) -> int:
        """Changes when the last window closes, invalidating pending layout requests."""
        return self._closings

    @property
    def api_url(self) -> str | None:
        """The app's loopback address, once it listens."""
        return None if self.api_port is None else f"http://127.0.0.1:{self.api_port}"

    def set_api_port(self, port: int) -> None:
        """Tell the Code agents the port the app listens on, once it does."""
        self.api_port = port
        if self._code_agents is not None:
            self._code_agents.api_port = port

    def set_scrollback_lines(self, lines: int) -> None:
        """Keep this many lines in open and new terminals; the byte cap grows with the lines."""
        self._max_scrollback_lines = lines
        self._max_scrollback_bytes = max(
            DEFAULT_SCROLLBACK_BYTES,
            DEFAULT_SCROLLBACK_BYTES * lines // DEFAULT_SCROLLBACK_LINES,
        )
        for terminal in self._terminals.values():
            terminal.set_scrollback_limits(lines, self._max_scrollback_bytes)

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
        launch: CodeAgentLaunch | None = None,
    ) -> PtyProcess:
        """Validate pane kind, folder, and size, then spawn and register a PTY process.
        A Code agent `launch` supplies argv and environment; its token names the pane until it ends.
        """
        validate_dimensions(rows, cols)
        cwd_path = Path(cwd)
        if not cwd_path.is_dir():
            raise TerminalRefused(f"Folder does not exist: {cwd}")
        argv = (
            launch.argv
            if launch is not None
            else resolve_pane_argv(pane_kind, which=self._which)
        )
        if pane_kind not in PANE_KINDS:
            raise TerminalRefused(f"Unknown terminal pane kind: {pane_kind}")
        env = build_terminal_env()
        if launch is not None:
            env.update(launch.env)
            add_local_no_proxy(env)
        terminal_id = uuid4().hex
        terminal = PtyProcess.spawn(
            terminal_id=terminal_id,
            session_id=session_id,
            pane_kind=cast(PaneKind, pane_kind),
            pane_id=pane_id,
            argv=argv,
            cwd=cwd_path,
            env=env,
            rows=rows,
            cols=cols,
            max_scrollback_lines=self._max_scrollback_lines,
            max_scrollback_bytes=self._max_scrollback_bytes,
            max_subscriber_bytes=self._max_subscriber_bytes,
            on_exit=self._release_launch,
        )
        self._terminals[terminal.id] = terminal
        if launch is not None:
            self._launches[terminal.id] = launch
        return terminal

    def pane_for_token(self, token: str) -> PtyProcess | None:
        """The running terminal a Code agent token was issued for; None once it ended or for an unknown token."""
        for terminal_id, launch in self._launches.items():
            if hmac.compare_digest(launch.token.encode(), token.encode()):
                terminal = self._terminals.get(terminal_id)
                return None if terminal is None or terminal.exited else terminal
        return None

    def _release_launch(self, terminal: PtyProcess) -> None:
        """Invalidate the terminal's agent token and delete its launch files."""
        launch = self._launches.pop(terminal.id, None)
        if launch is not None:
            launch.remove()

    async def _launch_for(
        self, session_id: str, pane_id: str, kind: str, folder: str | Path
    ) -> CodeAgentLaunch | None:
        if self._code_agents is None or kind == "shell":
            return None
        executable = resolve_pane_argv(kind, which=self._which)[0]
        return await self._code_agents.prepare(
            session_id, pane_id, cast(AgentKind, kind), executable, folder
        )

    def _notice(self, terminal: PtyProcess) -> str | None:
        launch = self._launches.get(terminal.id)
        return None if launch is None else launch.notice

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
        """Make the session's terminals match `panes` (id, kind): close extras, open missing ones.
        A terminal that exited 0 is never restarted: the page closes its pane.
        """
        begun = self._closings
        wanted = {pane_id for pane_id, _ in panes}
        if self._code_agents is not None:
            await self._code_agents.forget_other_panes(session_id, wanted)
        extras = [t for t in self.list_session(session_id) if t.pane_id not in wanted]
        await asyncio.gather(*(self.close(terminal.id) for terminal in extras))
        results: list[PaneTerminal] = []
        for pane_id, kind in panes:
            existing = self.find_pane(session_id, pane_id)
            cleanly_exited = existing is not None and existing.exit_code == 0
            if (
                existing is not None
                and existing.exited
                and restart_exited
                and not cleanly_exited
            ):
                await self.close(existing.id)
                existing = None
            if existing is None:
                try:
                    launch = await self._launch_for(session_id, pane_id, kind, folder)
                    try:
                        if begun != self._closings:
                            raise TerminalRefused(
                                "The window closed before this terminal started."
                            )
                        existing = self.open(
                            session_id,
                            kind,
                            folder,
                            cols=cols,
                            rows=rows,
                            pane_id=pane_id,
                            launch=launch,
                        )
                    except BaseException:
                        if launch is not None:
                            launch.remove()
                        raise
                except TerminalRefused as error:
                    results.append(PaneTerminal(pane_id, None, error.message))
                    continue
            results.append(
                PaneTerminal(pane_id, existing, notice=self._notice(existing))
            )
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

    def close_open(self) -> Coroutine[None, None, None]:
        """Forget the terminals open now and return their ending; later ones are left alone."""
        self._closings += 1
        terminals = list(self._terminals.values())
        self._terminals.clear()
        return terminate_all(terminals)

    async def close_all(self) -> None:
        while self._terminals:
            await self.close_open()
