import asyncio
import logging
import re
from collections.abc import Callable
from typing import TYPE_CHECKING

import anyio
import httpx2

from verstehen.providers.accounts import Account, AccountUnavailable
from verstehen.providers.catalog import CatalogModel
from verstehen.providers.credentials import CredentialsStore
from verstehen.store.settings import ModelPick

if TYPE_CHECKING:
    from pydantic_ai.models import Model

    from verstehen.providers.chatgpt.client import AccountProvider
    from verstehen.providers.chatgpt.credentials import AccountCredentialSource

logger = logging.getLogger(__name__)

SIGN_IN_REASON = "ChatGPT authorization expired. Sign in again."
REQUEST_TOO_LARGE_REASON = (
    "ChatGPT request exceeded the size limit (HTTP 413). "
    "Start a new session or use smaller images. No API-key fallback was used."
)
REQUEST_TOO_LARGE_RE = re.compile(
    r"\b413\b|payload too large|request too large|entity too large|body too large|request_too_large",
    re.IGNORECASE,
)
TOKEN_URL = "https://auth.openai.com/api/accounts/oauth/token"
INCOMPATIBLE_MODEL = re.compile(
    r"(?:text-embedding|text-moderation|omni-moderation|dall-e|sora|whisper|tts|"
    r"chatgpt-image|gpt-image|gpt-live|gpt-3\.5-turbo-instruct|babbage|davinci|"
    r"gpt-4o-(?:mini-)?search-preview|gpt-5-search-api|"
    r"gpt-(?:4o-(?:mini-)?)?(?:audio|realtime|transcribe|tts))(?:-|$)"
)


class ChatGPTAccountAdapter:
    """Own one authenticated client and one cached model list per account for this
    sidecar's lifetime. Safe account snapshots never carry credentials.
    """

    def __init__(
        self,
        credentials_store: CredentialsStore,
        client_factory: Callable[[], httpx2.AsyncClient] = httpx2.AsyncClient,
        on_invalidated: Callable[[str], None] = lambda account_id: None,
    ):
        self.credentials_store = credentials_store
        self.client_factory = client_factory
        self.on_invalidated = on_invalidated
        self.providers: dict[str, AccountProvider] = {}
        self.clients: list[httpx2.AsyncClient] = []
        self.catalogs: dict[str, list[CatalogModel]] = {}
        self.fetches: dict[
            str, asyncio.Task[list[CatalogModel] | AccountUnavailable]
        ] = {}

    async def accounts(self) -> list[Account]:
        accounts = []
        for stored in self.credentials_store.read().accounts:
            reason = stored.reason
            if not stored.credentials().plan_usage_granted:
                reason = "Approve ChatGPT plan usage by signing in again."
            accounts.append(
                Account(
                    id=stored.id,
                    kind="chatgpt",
                    label=stored.email or "ChatGPT account",
                    state="needs_sign_in" if reason else "ready",
                    reason=reason,
                )
            )
        return accounts

    def provider(self, account_id: str) -> AccountProvider:
        from verstehen.providers.chatgpt.client import AccountProvider
        from verstehen.providers.chatgpt.credentials import AccountCredentialSource

        if account_id not in self.providers:
            source = AccountCredentialSource(self.credentials_store, account_id)
            source.ensure_available()
            client = self.client_factory()
            client.event_hooks["response"].append(
                lambda response: self.refusal_check(source, response)
            )
            self.clients.append(client)
            self.providers[account_id] = AccountProvider(source, client)
        provider = self.providers[account_id]
        provider.source.ensure_available()
        return provider

    async def refusal_check(
        self, source: AccountCredentialSource, response: httpx2.Response
    ) -> None:
        """Mark the account for sign-in when OpenAI refuses its token renewal (4xx but 429)."""
        request = response.request
        refused = 400 <= response.status_code < 500 and response.status_code != 429
        if not (refused and request.method == "POST" and str(request.url) == TOKEN_URL):
            return
        await response.aread()
        try:
            code = response.json().get("error")
        except ValueError, AttributeError:
            code = None
        if source.invalidated:
            return
        logger.warning(
            "ChatGPT refused the login renewal: HTTP %s, error %s",
            response.status_code,
            code if isinstance(code, str) else "unknown",
        )
        self.credentials_store.mark_unavailable(source.account_id, SIGN_IN_REASON)

    def forget_models(self) -> None:
        self.catalogs.clear()
        self.fetches.clear()

    def forget_account_models(self, account_id: str) -> None:
        """Drop the cached list and abandon any in-flight fetch's result."""
        self.catalogs.pop(account_id, None)
        self.fetches.pop(account_id, None)

    def invalidate(self, account_id: str) -> None:
        self.forget_account_models(account_id)
        self.on_invalidated(account_id)
        if provider := self.providers.pop(account_id, None):
            provider.source.invalidated = True

    async def close(self) -> None:
        for client in self.clients:
            await client.aclose()

    def unavailable(
        self,
        account_id: str,
        error: Exception,
        source: AccountCredentialSource | None = None,
    ) -> AccountUnavailable:
        from pydantic_ai.providers.openai_chatgpt import CredentialsRefreshError

        if source is not None and source.invalidated:
            return AccountUnavailable("The ChatGPT account changed. Select it again.")
        self.forget_account_models(account_id)
        if isinstance(error, AccountUnavailable):
            return error
        if isinstance(error, CredentialsRefreshError):
            if self.marked_for_sign_in(account_id):
                return AccountUnavailable(SIGN_IN_REASON)
            return AccountUnavailable(
                "ChatGPT could not be reached. Try again.", "unavailable"
            )
        status = getattr(error, "status_code", None)
        body = getattr(error, "body", None)
        oauth_error = getattr(error, "code", None)
        if oauth_error is None and isinstance(body, dict):
            oauth_error = body.get("error", body.get("code"))
        if isinstance(oauth_error, dict):
            oauth_error = oauth_error.get("code")
        if (
            status == 413
            or oauth_error == "request_too_large"
            or REQUEST_TOO_LARGE_RE.search(str(error))
        ):
            return AccountUnavailable(REQUEST_TOO_LARGE_REASON, "unavailable")
        if status in (401, 403) or oauth_error == "invalid_grant":
            self.credentials_store.mark_unavailable(account_id, SIGN_IN_REASON)
            return AccountUnavailable(SIGN_IN_REASON)
        return AccountUnavailable(
            "ChatGPT could not be reached. Try again.", "unavailable"
        )

    def marked_for_sign_in(self, account_id: str) -> bool:
        return any(
            account.id == account_id and account.reason
            for account in self.credentials_store.read().accounts
        )

    async def models(self, account: Account) -> list[CatalogModel]:
        if account.id in self.catalogs:
            return self.catalogs[account.id]
        task = self.fetches.get(account.id)
        if task is None:
            task = asyncio.create_task(self.load_models(account))
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
            self.fetches[account.id] = task
        result = await asyncio.shield(task)
        if isinstance(result, AccountUnavailable):
            raise AccountUnavailable(result.reason, result.state)
        return result

    async def load_models(
        self, account: Account
    ) -> list[CatalogModel] | AccountUnavailable:
        """Fetch once for all waiting callers; only the current fetch caches or evicts."""
        task = asyncio.current_task()
        provider = None
        try:
            provider = self.provider(account.id)
            models = await self.fetch_models(provider)
            if self.fetches.get(account.id) is task:
                self.catalogs[account.id] = models
            return models
        except Exception as error:
            if self.fetches.get(account.id) is not task:
                return AccountUnavailable(
                    "The ChatGPT model list changed. Try again.", "unavailable"
                )
            return self.unavailable(
                account.id, error, provider.source if provider else None
            )
        finally:
            if self.fetches.get(account.id) is task:
                del self.fetches[account.id]

    async def fetch_models(self, provider: AccountProvider) -> list[CatalogModel]:
        from verstehen.providers.chatgpt.client import catalog_model

        with anyio.fail_after(15):
            body = await provider.client.get(
                "/models", cast_to=dict, options={"timeout": 15, "max_retries": 0}
            )
        has_visibility = "models" in body
        entries = body.get("models" if has_visibility else "data")
        if not isinstance(entries, list):
            raise ValueError("Invalid model list")
        models = []
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if has_visibility:
                if entry.get("visibility") != "list":
                    continue
                model_id, name = entry.get("slug"), entry.get("display_name")
            else:
                model_id = name = entry.get("id")
            if (
                not isinstance(model_id, str)
                or not model_id.strip()
                or not isinstance(name, str)
                or INCOMPATIBLE_MODEL.match(model_id)
            ):
                continue
            models.append(catalog_model(model_id, name, provider))
        return models

    async def build_model(self, account: Account, pick: ModelPick) -> Model:
        from pydantic_ai.models.openai import OpenAIResponsesModel

        from verstehen.providers.chatgpt.client import AccountModel

        return AccountModel(
            OpenAIResponsesModel(pick.model, provider=self.provider(account.id)),
            self,
            account.id,
            self.provider(account.id).source,
        )

    async def context_limit(self, account: Account, model: str) -> int | None:
        return None
