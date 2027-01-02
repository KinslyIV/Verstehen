import asyncio
import logging
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from verstehen.providers.accounts import Account, AccountUnavailable
from verstehen.providers.catalog import CatalogModel
from verstehen.providers.codex import binary
from verstehen.providers.codex.binary import BinaryStatus
from verstehen.providers.codex.catalog import CodexCatalog
from verstehen.providers.codex.client import CodexClient
from verstehen.providers.codex.conversations import CodexConversationPool
from verstehen.providers.codex.errors import CodexError
from verstehen.providers.service import TRANSIENT_STATE
from verstehen.store.settings import ModelPick

if TYPE_CHECKING:
    from verstehen.providers.codex.model import CodexModel

ACCOUNT_ID = "codex"
SIGN_IN_REASON = "Sign in to Codex in Settings → Accounts."
MODELS_SECONDS = 60.0
LOGOUT_SECONDS = 10.0
BinaryIdentity = tuple[Path, int, int, int]
logger = logging.getLogger(__name__)


def binary_identity(path: Path | None) -> BinaryIdentity | None:
    """What changes when Codex is installed or updated."""
    if path is None:
        return None
    try:
        resolved = path.resolve(strict=True)
        stat = resolved.stat()
    except OSError:
        return None
    return resolved, stat.st_mtime_ns, stat.st_size, stat.st_ino


def unavailable(error: CodexError) -> AccountUnavailable:
    unusable = error.code in ("not_installed", "too_old")
    return AccountUnavailable(
        str(error), error.code if unusable and error.code else TRANSIENT_STATE
    )


class CodexAccountAdapter:
    """Own the one Codex account in `<data dir>/codex`: its login, models, and shared process.
    Reporting the account never starts it; listing models does, then stops it if unused.
    """

    def __init__(
        self,
        data_dir: Path,
        command: Path | None = None,
        on_invalidated: Callable[[str], None] = lambda account_id: None,
    ):
        self.command = command
        self.on_invalidated = on_invalidated
        self.client = CodexClient(data_dir / "codex", self.executable)
        self.pool = CodexConversationPool()
        self.client.on_retired = self.pool.drop_retired
        self.inspection_lock = asyncio.Lock()
        self.inspected: tuple[BinaryIdentity | None, BinaryStatus] | None = None
        self.models_lock = asyncio.Lock()
        self.models_epoch = 0
        self.cached: CodexCatalog | None = None
        self.login_refused = False

    def executable(self) -> Path | None:
        return binary.resolve_binary(command=self.command)

    @property
    def auth_file(self) -> Path:
        """Codex's saved login; we only check that it exists."""
        return self.client.home / "auth.json"

    @property
    def signed_in(self) -> bool:
        return self.auth_file.exists() and not self.login_refused

    async def status(self) -> BinaryStatus:
        async with self.inspection_lock:
            path = self.executable()
            identity = binary_identity(path)
            if self.inspected is None or self.inspected[0] != identity:
                self.inspected = identity, await binary.inspect_binary(path)
            return self.inspected[1]

    async def accounts(self) -> list[Account]:
        status = await self.status()
        state, reason = status.state, status.reason
        if status.usable and not self.signed_in:
            state, reason = "needs_sign_in", SIGN_IN_REASON
        elif state == "tested":
            state = "ready" if self.cached is not None else "untested"
        return [
            Account(
                id=ACCOUNT_ID, kind="codex", label="Codex", state=state, reason=reason
            )
        ]

    async def check_usable(self, account: Account) -> None:
        [current] = await self.accounts()
        if account.id != ACCOUNT_ID:
            raise AccountUnavailable("The selected Codex account is unavailable.")
        if not current.usable:
            raise AccountUnavailable(
                current.reason or "Codex is unavailable.", current.state
            )

    async def models(self, account: Account) -> list[CatalogModel]:
        await self.check_usable(account)
        version = (await self.status()).version
        async with self.models_lock:
            if self.cached is not None and self.cached.version == version:
                return self.cached.models
            epoch = self.models_epoch
            try:
                async with asyncio.timeout(MODELS_SECONDS):
                    catalog = await self.discover_models()
            except CodexError as error:
                raise unavailable(error) from error
            except TimeoutError as error:
                raise AccountUnavailable(
                    "Codex did not answer in time.", TRANSIENT_STATE
                ) from error
            finally:
                await self.client.stop_if_unused()
            if epoch == self.models_epoch:
                self.cached = catalog
                self.login_refused = catalog is None
            if catalog is None:
                raise AccountUnavailable(SIGN_IN_REASON, "needs_sign_in")
            return catalog.models

    async def discover_models(self) -> CodexCatalog | None:
        """The models this login can use, or None when Codex has no login."""
        catalog = await self.client.refresh_catalog()
        if (await self.client.read_account()).get("account") is None:
            return None
        offered = {model["model"] for model in await self.client.list_models()}
        return CodexCatalog(
            version=catalog.version,
            models=[model for model in catalog.models if model.id in offered],
        )

    def forget_models(self) -> None:
        self.models_epoch += 1
        self.cached = None
        self.login_refused = False
        self.inspected = None

    def invalidate(self) -> None:
        """Forget everything that depended on the previous login."""
        self.forget_models()
        self.on_invalidated(ACCOUNT_ID)

    async def build_model(self, account: Account, pick: ModelPick) -> CodexModel:
        from verstehen.providers.codex.model import CodexModel

        await self.check_usable(account)
        catalog = self.client.loaded_catalog
        model = catalog.find(pick.model) if catalog is not None else None
        if model is None:
            raise AccountUnavailable(
                "The selected Codex model is unavailable.", "ready"
            )
        return CodexModel(
            self.client,
            self.pool,
            model.id,
            pick.thinking_level,
            context_limit=model.context_limit,
            accepts_images=model.accepts_images,
        )

    async def context_limit(self, account: Account, model: str) -> int | None:
        catalog = self.client.loaded_catalog
        found = catalog.find(model) if catalog is not None else None
        return found.context_limit if found is not None else None

    async def sign_out(self) -> None:
        """Log out, stop Codex, and make sure no login stays behind even if Codex can't run."""
        await self.pool.close()
        if self.auth_file.exists():
            try:
                async with asyncio.timeout(LOGOUT_SECONDS):
                    await self.client.logout()
            except (CodexError, TimeoutError) as error:
                logger.warning("Codex did not log out: %s", error)
        await self.client.reset()
        self.auth_file.unlink(missing_ok=True)
        self.invalidate()

    async def release_idle(self) -> None:
        """Stop Codex if nothing waits on it; the next request starts it again."""
        await self.pool.close_unheld()
        await self.client.stop_if_unused()

    async def close(self) -> None:
        await self.pool.close()
        await self.client.close()
