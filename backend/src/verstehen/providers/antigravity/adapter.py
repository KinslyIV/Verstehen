import asyncio
import re
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic_ai.settings import ThinkingEffort

from verstehen.providers.accounts import Account, AccountUnavailable
from verstehen.providers.catalog import CatalogModel, default_thinking_level
from verstehen.providers.service import TRANSIENT_STATE
from verstehen.store.settings import ModelPick

from . import binary

if TYPE_CHECKING:
    from .client import AvailableModel
    from .model import AntigravityModel

ACCOUNT_ID = "antigravity"
PROBE_TIMEOUT_SECONDS = 30
GEMINI_CONTEXT_LIMIT = 1_048_576
LEVELS: tuple[ThinkingEffort, ...] = ("low", "medium", "high", "xhigh")
LEVEL_SUFFIX = re.compile(r"^(?P<base>.+)-(?P<level>low|medium|high|xhigh)$")
LEVEL_IN_NAME = re.compile(r"\s*\((low|medium|high|xhigh)\)\s*$", re.IGNORECASE)
NOT_INSTALLED = "Install Google Antigravity (agy), then sign in by running agy."


def group_models(available: list[AvailableModel]) -> list[CatalogModel]:
    """One catalog model per base id, its level suffixes becoming the thinking levels."""
    levels: dict[str, list[ThinkingEffort]] = {}
    names: dict[str, str] = {}
    for model in available:
        match = LEVEL_SUFFIX.fullmatch(model.id)
        base = match["base"] if match else model.id
        levels.setdefault(base, [])
        names.setdefault(base, LEVEL_IN_NAME.sub("", model.name))
        if match:
            levels[base].append(match["level"])  # type: ignore[arg-type]
    return [
        CatalogModel(
            id=base,
            name=names[base],
            thinking_levels=[level for level in LEVELS if level in found],
            default_thinking_level=default_thinking_level(found),
            accepts_images=True,
            context_limit=GEMINI_CONTEXT_LIMIT if base.startswith("gemini-") else None,
        )
        for base, found in levels.items()
    ]


def agy_model_id(base: str, level: ThinkingEffort | None) -> str:
    return base if level is None else f"{base}-{level}"


class AntigravityAccountAdapter:
    """Discover `agy` and list its models through a short-lived process, only when asked.
    A handshake makes the account ready, or needs sign-in; refreshing models forgets both.
    """

    def __init__(self, command: Path | None = None):
        self.command = command
        self.models_lock = asyncio.Lock()
        self.catalog: list[CatalogModel] | None = None
        self.sign_in_reason: str | None = None

    def executable(self) -> Path | None:
        if self.command is not None:
            return self.command if self.command.is_file() else None
        return binary.resolve_binary()

    async def accounts(self) -> list[Account]:
        state, reason = "untested", None
        if self.executable() is None:
            state, reason = "not_installed", NOT_INSTALLED
        elif self.sign_in_reason is not None:
            state, reason = "needs_sign_in", self.sign_in_reason
        elif self.catalog is not None:
            state = "ready"
        return [
            Account(
                id=ACCOUNT_ID,
                kind="antigravity",
                label="Google Antigravity",
                state=state,
                reason=reason,
                session_kinds=["chat", "teach", "practice"],
            )
        ]

    def available(self, account: Account) -> Path:
        path = self.executable()
        if account.id != ACCOUNT_ID or path is None:
            raise AccountUnavailable(NOT_INSTALLED, "not_installed")
        return path

    async def models(self, account: Account) -> list[CatalogModel]:
        from .client import AgyError, AgyListener, AgyProcess, AgySignInRequired

        path = self.available(account)
        async with self.models_lock:
            if self.catalog is not None:
                return self.catalog
            try:
                async with asyncio.timeout(PROBE_TIMEOUT_SECONDS):
                    agy = await AgyProcess.start(path, "List models.", AgyListener())
            except AgySignInRequired as error:
                self.sign_in_reason = str(error)
                raise AccountUnavailable(str(error), "needs_sign_in") from error
            except (AgyError, TimeoutError) as error:
                raise AccountUnavailable(
                    str(error) or "Antigravity did not start in time.", TRANSIENT_STATE
                ) from error
            try:
                self.catalog = group_models(agy.models)
            finally:
                await agy.close()
            return self.catalog

    async def build_model(self, account: Account, pick: ModelPick) -> AntigravityModel:
        from .model import AntigravityModel

        path = self.available(account)
        known = {model.id: model for model in self.catalog or []}
        if pick.model not in known:
            raise AccountUnavailable(
                "The selected Antigravity model is unavailable.", "ready"
            )
        return AntigravityModel(
            path,
            pick.model,
            pick.thinking_level,
            context_limit=known[pick.model].context_limit,
        )

    def forget_models(self) -> None:
        self.catalog = None
        self.sign_in_reason = None

    async def context_limit(self, account: Account, model: str) -> int | None:
        return None
