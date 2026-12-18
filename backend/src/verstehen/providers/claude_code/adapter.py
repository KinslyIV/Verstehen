import asyncio
import logging
import re
import tempfile
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic_ai.settings import ThinkingEffort

from verstehen.providers.accounts import Account, AccountUnavailable
from verstehen.providers.catalog import CatalogModel, default_thinking_level
from verstehen.providers.events import log_provider_event
from verstehen.store.settings import ModelPick

from . import binary
from .binary import BinaryStatus
from .context import context_window, initialize_metadata

if TYPE_CHECKING:
    from claude_agent_sdk import ClaudeAgentOptions

    from .model import ClaudeCodeModel

logger = logging.getLogger(__name__)
THINKING_LEVELS: list[ThinkingEffort] = ["low", "medium", "high", "xhigh", "max"]
MODEL_NAMES = {
    "opus": "Claude Opus",
    "sonnet": "Claude Sonnet",
    "haiku": "Claude Haiku",
    "fable": "Claude Fable",
}
RESOLVED_MODEL_PATTERN = re.compile(
    r"^claude-([a-z]+)-(\d{1,2})(?:-(\d{1,2}))?(?:-\d{8})?(?:\[.*\])?$"
)


def format_model_name(
    display_name: str | None, resolved_model: str | None
) -> str | None:
    if isinstance(display_name, str) and any(char.isdigit() for char in display_name):
        name = display_name.strip()
        return name if name.lower().startswith("claude ") else f"Claude {name}"
    if isinstance(resolved_model, str):
        match = RESOLVED_MODEL_PATTERN.fullmatch(resolved_model.strip())
        if match:
            family, major, minor = match.groups()
            version = f"{major}.{minor}" if minor else major
            return f"Claude {family.capitalize()} {version}"
    return None


async def discover_model_names(path: Path) -> dict[str, str]:
    """Read display names for known Claude aliases from CLI init metadata."""
    info = await initialize_metadata(path)
    raw_models = info.get("models")
    if not isinstance(raw_models, list):
        return {}
    names: dict[str, str] = {}
    for entry in raw_models:
        if not isinstance(entry, dict):
            continue
        value = entry.get("value")
        if not isinstance(value, str) or value not in MODEL_NAMES:
            continue
        display = entry.get("displayName")
        resolved = entry.get("resolvedModel")
        formatted = format_model_name(
            display if isinstance(display, str) else None,
            resolved if isinstance(resolved, str) else None,
        )
        if formatted:
            names[value] = formatted
    return names


def lockdown_options(
    path: Path, directory: str, effort: ThinkingEffort | None
) -> ClaudeAgentOptions:
    from claude_agent_sdk import ClaudeAgentOptions

    effort = effort or default_thinking_level(THINKING_LEVELS)
    if effort == "minimal":
        raise ValueError(
            "Claude Code supports low, medium, high, xhigh, or max effort."
        )
    return ClaudeAgentOptions(
        tools=[],
        max_turns=1,
        setting_sources=[],
        skills=[],
        strict_mcp_config=True,
        permission_mode="default",
        extra_args={"no-session-persistence": None},
        cli_path=str(path),
        cwd=directory,
        env={"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1"},
        thinking={"type": "adaptive"},
        effort=effort,
    )


class ClaudeCodeAccountAdapter:
    """Discover the installed CLI account and build isolated, locked-down models.
    Context limits are cached per binary version and model, from CLI metadata only.
    """

    def __init__(self, provider_events: bool = False):
        self.provider_events = provider_events
        self.inspection_lock = asyncio.Lock()
        self.models_lock = asyncio.Lock()
        self.binary_identity: tuple[Path, int, int, int] | None = None
        self.binary_status: BinaryStatus | None = None
        self.runtime_limits: dict[tuple[str, str, str], int] = {}
        self.model_names: dict[tuple[str, str], dict[str, str]] = {}
        self.models_epoch = 0
        self.directory: tempfile.TemporaryDirectory[str] | None = None

    async def status(self) -> BinaryStatus:
        async with self.inspection_lock:
            path = binary.resolve_binary()
            identity = None
            if path is not None:
                try:
                    resolved = path.resolve(strict=True)
                    stat = resolved.stat()
                    identity = (resolved, stat.st_mtime_ns, stat.st_size, stat.st_ino)
                except OSError:
                    self.binary_status = None
            if self.binary_status is None or identity != self.binary_identity:
                self.binary_status = await binary.inspect_binary(path)
                self.binary_identity = identity
            return self.binary_status

    async def accounts(self) -> list[Account]:
        status = await self.status()
        return [
            Account(
                id="claude_code",
                kind="claude_code",
                label="Claude Code",
                state=status.state,
                reason=status.reason,
            )
        ]

    async def available(self, account: Account) -> BinaryStatus:
        status = await self.status()
        if account.id != "claude_code" or account.kind != "claude_code":
            raise AccountUnavailable(
                "The selected Claude Code account is unavailable.", "not_installed"
            )
        if status.state not in ("tested", "untested"):
            raise AccountUnavailable(
                status.reason or "Claude Code is unavailable.", status.state
            )
        return status

    async def models(self, account: Account) -> list[CatalogModel]:
        status = await self.available(account)
        names = dict(MODEL_NAMES)
        if status.path is not None and status.version is not None:
            key = (str(status.path), status.version)
            async with self.models_lock:
                if key not in self.model_names:
                    epoch = self.models_epoch
                    discovered = await discover_model_names(status.path)
                    if self.models_epoch == epoch:
                        self.model_names[key] = discovered
                    names.update(discovered)
                else:
                    names.update(self.model_names[key])
        return [
            CatalogModel(
                id=model,
                name=name,
                thinking_levels=THINKING_LEVELS,
                default_thinking_level=default_thinking_level(THINKING_LEVELS),
                accepts_images=True,
            )
            for model, name in names.items()
        ]

    async def build_model(self, account: Account, pick: ModelPick) -> ClaudeCodeModel:
        from .model import ClaudeCodeModel

        status = await self.available(account)
        if pick.account != account.id or pick.model not in MODEL_NAMES:
            raise AccountUnavailable(
                "The selected Claude Code model is unavailable.", status.state
            )
        if (
            pick.thinking_level is not None
            and pick.thinking_level not in THINKING_LEVELS
        ):
            raise AccountUnavailable(
                "The selected Claude Code thinking level is unavailable.", status.state
            )
        assert status.path is not None
        if self.directory is None:
            self.directory = tempfile.TemporaryDirectory(prefix="verstehen-claude-")
        return ClaudeCodeModel(
            pick.model,
            event_handler=partial(log_provider_event, self.provider_events),
            sdk_options=lockdown_options(
                status.path, self.directory.name, pick.thinking_level
            ),
        )

    def forget_models(self) -> None:
        self.models_epoch += 1
        self.model_names.clear()

    def seen_limits(self) -> dict[str, int]:
        """The limits read for the binary already inspected, by model; never inspects or probes."""
        status = self.binary_status
        if (
            status is None
            or status.state not in ("tested", "untested")
            or status.path is None
            or status.version is None
        ):
            return {}
        return {
            model: limit
            for (path, version, model), limit in self.runtime_limits.items()
            if path == str(status.path) and version == status.version
        }

    async def context_limit(self, account: Account, model: str) -> int | None:
        status = await self.status()
        if (
            account.id != "claude_code"
            or account.kind != "claude_code"
            or status.state not in ("tested", "untested")
            or model not in MODEL_NAMES
        ):
            return None
        assert status.path is not None and status.version is not None
        key = (str(status.path), status.version, model)
        if key not in self.runtime_limits:
            limit = await context_window(status.path, model)
            if limit is not None:
                self.runtime_limits[key] = limit
        return self.runtime_limits.get(key)

    def close(self) -> None:
        if self.directory is not None:
            self.directory.cleanup()
            self.directory = None
