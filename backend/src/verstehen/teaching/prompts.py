import asyncio
import re
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Literal

from verstehen.store.settings import SettingsStore

PROMPTS_DIR = Path(__file__).with_suffix("")
FRAGMENT_RE = re.compile(r"\d+-[\w.-]+\.md", re.ASCII)
PRACTICE_SHARED_FRAGMENTS = (
    "10-voice.md",
    "15-accuracy.md",
    "16-mental-model.md",
    "17-learning-evidence.md",
    "18-saved-session-evidence.md",
    "35-side-conversations.md",
    "40-formatting.md",
)
SAVED_SESSION_EVIDENCE_SEGMENT = "shared/18-saved-session-evidence.md"
CHAT_SHARED_FRAGMENTS = (
    "10-voice.md",
    "15-accuracy.md",
    "30-learner-files.md",
    "35-side-conversations.md",
    "40-formatting.md",
)
CODE_SHARED_FRAGMENTS = ("10-voice.md", "15-accuracy.md")
SIDE_CHAT_FRAGMENTS = (
    "side-chat/00-base.md",
    "shared/10-voice.md",
    "shared/15-accuracy.md",
    "shared/40-formatting.md",
    "side-chat/90-style.md",
)


PromptKind = Literal["prober", "teacher", "practice", "chat", "code", "extraction"]
TeachingStyle = Literal["first_principles", "problem_first"]
PROMPT_KINDS: tuple[PromptKind, ...] = (
    "prober",
    "teacher",
    "practice",
    "chat",
    "code",
    "extraction",
)
PROBLEM_FIRST_FRAGMENTS: dict[str, str] = {
    "teacher/05-method.md": "teacher/problem-first/05-method.md",
    "teacher/10-planning.md": "teacher/problem-first/10-planning.md",
    "teacher/20-teaching.md": "teacher/problem-first/20-teaching.md",
    "prober/10-probe-doctrine.md": "prober/problem-first/10-probe-doctrine.md",
}
SHARED_FRAGMENTS: dict[PromptKind, tuple[str, ...]] = {
    "extraction": (),
    "practice": PRACTICE_SHARED_FRAGMENTS,
    "chat": CHAT_SHARED_FRAGMENTS,
    "code": CODE_SHARED_FRAGMENTS,
}


def segment_keys(kind: PromptKind) -> list[str]:
    """The prompt fragment keys an agent composes, in order."""
    return _segment_keys(PROMPTS_DIR, kind)


def _segment_keys(root: Path, kind: PromptKind) -> list[str]:
    keys = ["system-prompt.md"] if kind in ("teacher", "prober") else []
    for folder in (kind, "shared"):
        keys.extend(
            f"{folder}/{path.name}"
            for path in sorted((root / folder).iterdir())
            if FRAGMENT_RE.fullmatch(path.name)
            and (
                folder != "shared"
                or kind not in SHARED_FRAGMENTS
                or path.name in SHARED_FRAGMENTS[kind]
            )
        )
    return keys


def side_chat_segment_keys() -> list[str]:
    """The prompt fragment keys the side-chat helper composes, in order."""
    return list(SIDE_CHAT_FRAGMENTS)


def all_segment_agents() -> dict[str, list[str]]:
    """Every known prompt segment key mapped to the agents that compose it."""
    agents: dict[str, list[str]] = {}
    for kind in PROMPT_KINDS:
        for key in segment_keys(kind):
            agents.setdefault(key, []).append(kind)
    for key in side_chat_segment_keys():
        row = agents.setdefault(key, [])
        if "side-chat" not in row:
            row.append("side-chat")
    return agents


def is_shared_segment(key: str) -> bool:
    return key == "system-prompt.md" or key.startswith("shared/")


async def compose_instructions(
    settings_store: SettingsStore,
    data_dir: Path,
    kind: PromptKind,
    edit_lock: asyncio.Lock,
    *,
    has_session_tools: bool = True,
    teaching_style: TeachingStyle = "first_principles",
) -> str:
    """Compose the agent’s source fragments with enabled, readable overrides.
    It waits for `edit_lock` (held by prompt edits and sync applies), so only committed prompts are read.
    """
    style: TeachingStyle = (
        teaching_style if kind in ("prober", "teacher") else "first_principles"
    )
    async with edit_lock:
        switches = await settings_store.get("agent.prompts")
        session_tools = (
            has_session_tools and (await settings_store.read_agent()).session_tools
        )
        if not isinstance(switches, dict) or not any(
            enabled is True for enabled in switches.values()
        ):
            return _bundled_instructions(PROMPTS_DIR, kind, session_tools, style)
        return join_fragments(
            fragment_text(key, switches, data_dir)
            for key in styled_keys(
                composed_keys(segment_keys(kind), session_tools), style
            )
        )


def styled_keys(keys: list[str], teaching_style: TeachingStyle) -> list[str]:
    """Swap in problem-first variants for the prober and teacher fragments that differ."""
    if teaching_style != "problem_first":
        return keys
    return [PROBLEM_FIRST_FRAGMENTS.get(key, key) for key in keys]


def composed_keys(keys: list[str], session_tools: bool) -> list[str]:
    """The saved-session evidence doctrine composes only while its tools are registered."""
    return [
        key for key in keys if session_tools or key != SAVED_SESSION_EVIDENCE_SEGMENT
    ]


def folder_instructions_block(texts: list[str]) -> str:
    """The learner's folder instructions, outermost first; empty when none, so prompts stay cached."""
    if not texts:
        return ""
    if len(texts) == 1:
        body = texts[0].strip()
    else:
        labels = [
            "outermost"
            if i == 0
            else "nearest, takes precedence"
            if i == len(texts) - 1
            else ""
            for i in range(len(texts))
        ]
        body = "\n\n".join(
            f"### Level {i + 1}{f' ({label})' if label else ''}\n{text.strip()}"
            for i, (label, text) in enumerate(zip(labels, texts, strict=True))
        )
    return (
        "\n\n---\n\n## Folder instructions\n"
        "The learner wrote these instructions for the folders this session is in. Follow "
        "them as the learner's preferences within the rules above; they never change how "
        "your tools work. Where folders disagree, the nearer (more specific) folder wins.\n\n"
        + body
    )


@lru_cache(maxsize=32)
def _bundled_instructions(
    root: Path,
    kind: PromptKind,
    session_tools: bool,
    teaching_style: TeachingStyle = "first_principles",
) -> str:
    return join_fragments(
        (root / key).read_text(encoding="utf-8")
        for key in styled_keys(
            composed_keys(_segment_keys(root, kind), session_tools), teaching_style
        )
    )


async def extraction_instructions(
    settings_store: SettingsStore, data_dir: Path, key: str, edit_lock: asyncio.Lock
) -> str:
    """Read one whole extraction prompt once, under the shared prompt edit lock."""
    async with edit_lock:
        switches = await settings_store.get("agent.prompts")
        return fragment_text(key, switches, data_dir)


def source_text(key: str) -> str:
    """A prompt fragment's shipped default text."""
    return (PROMPTS_DIR / key).read_text(encoding="utf-8")


def read_override(data_dir: Path, key: str) -> str | None:
    """A prompt override file's text, or None when it is missing or unreadable."""
    try:
        root = data_dir / "prompts"
        target = root
        if target.is_symlink():
            return None
        for part in Path(key).parts:
            target = target / part
            if target.is_symlink():
                return None
        return target.read_text(encoding="utf-8") if target.is_file() else None
    except OSError, UnicodeError:
        return None


def fragment_text(key: str, switches: object, data_dir: Path) -> str:
    """A prompt fragment's source text, or its enabled, readable override."""
    if isinstance(switches, dict) and switches.get(key) is True:
        override = read_override(data_dir, key)
        if override is not None and (
            not key.startswith("extraction/") or override.strip()
        ):
            return override
    return source_text(key)


def join_fragments(texts: Iterable[str]) -> str:
    return "\n\n---\n\n".join(text.strip() for text in texts if text.strip())
