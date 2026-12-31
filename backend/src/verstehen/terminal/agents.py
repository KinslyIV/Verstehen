import os
import shutil
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

PaneKind = Literal["shell", "claude", "codex", "pi"]
PANE_KINDS: tuple[PaneKind, ...] = ("shell", "claude", "codex", "pi")
# A tool may check a demo or start a notebook server, whose first run downloads packages.
TOOL_CALL_SECONDS = 300


class TerminalRefused(Exception):
    """Raised when a terminal operation cannot proceed due to input, missing agent, or state."""

    def __init__(self, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class TerminalAgent(BaseModel):
    kind: PaneKind
    label: str


def available_agents(
    which: Callable[[str], str | None] = shutil.which,
) -> list[TerminalAgent]:
    """Return pane kinds available on this host, including installed coding agents."""
    agents = [TerminalAgent(kind="shell", label="Shell")]
    if which("claude") is not None:
        agents.append(TerminalAgent(kind="claude", label="Claude Code"))
    if which("codex") is not None:
        agents.append(TerminalAgent(kind="codex", label="Codex"))
    if which("pi") is not None:
        agents.append(TerminalAgent(kind="pi", label="Pi"))
    return agents


def resolve_pane_argv(
    pane_kind: str,
    which: Callable[[str], str | None] = shutil.which,
) -> list[str]:
    """Resolve a pane kind to its command argv, or refuse unknown or missing agents."""
    if pane_kind == "shell":
        shell = os.environ.get("SHELL") or "/bin/sh"
        return [shell, "-l"]
    if pane_kind in ("claude", "codex", "pi"):
        path = which(pane_kind)
        if path is None:
            raise TerminalRefused(f"Agent '{pane_kind}' is not installed on PATH.")
        return [path]
    raise TerminalRefused(f"Unknown terminal pane kind: {pane_kind}")
