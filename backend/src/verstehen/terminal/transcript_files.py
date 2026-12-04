import os
import re
from pathlib import Path


def claude_transcript_path(folder: str | Path, conversation_id: str) -> Path:
    """Where Claude Code keeps a conversation started in `folder`."""
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(folder))
    return Path.home() / ".claude" / "projects" / slug / f"{conversation_id}.jsonl"


def find_codex_rollout(thread_id: str) -> Path | None:
    """The saved Codex conversation file for a thread id, searched under `$CODEX_HOME` or `~/.codex`."""
    home = os.environ.get("CODEX_HOME") or Path.home() / ".codex"
    sessions = Path(home) / "sessions"
    return next(sessions.rglob(f"rollout-*-{thread_id}.jsonl"), None)
