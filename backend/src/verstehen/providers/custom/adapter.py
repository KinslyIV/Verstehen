import asyncio
from collections.abc import Callable
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

import httpx2
from pydantic import BaseModel, Field
from pydantic_ai.settings import ThinkingEffort

from verstehen.providers.accounts import Account, AccountUnavailable
from verstehen.providers.catalog import CatalogModel, default_thinking_level
from verstehen.providers.credentials import (
    CredentialsStore,
    ModelOverride,
    ReportedModel,
    StoredEndpoint,
)
from verstehen.providers.custom.discovery import (
    DiscoveryFailed,
    discover_models,
    merge_manual_models,
    normalize_base_url,
    parse_model_ids,
)
from verstehen.store.settings import ModelPick

if TYPE_CHECKING:
    from pydantic_ai.models import Model

DEFAULT_CONTEXT_LIMIT = 8192
AUTO_ENABLE_LIMIT = 10
THINKING_LEVELS: list[ThinkingEffort] = ["minimal", "low", "medium", "high"]
REMOVED_REASON = "The custom endpoint was removed."


class EndpointRefused(Exception):
    def __init__(self, reason: str, status: int = 400):
        super().__init__(reason)
        self.reason = reason
        self.status = status


class EndpointInput(BaseModel):
    """The form. A blank key keeps the saved one, unless the address changed."""

    name: str
    base_url: str
    api_key: str | None = Field(default=None, repr=False)
    remove_key: bool = False
    model_ids: str = ""


class OverrideInput(BaseModel):
    """Replaces one model's corrections; None removes that correction."""

    model: str
    context_limit: int | None = Field(default=None, gt=0, strict=True)
    thinking: bool | None = None


class EnabledModelsInput(BaseModel):
    models: list[str]


class EndpointModel(BaseModel):
    id: str
    enabled: bool
    context_limit: int
    context_source: Literal["default", "set", "reported"]
    context_override: int | None
    thinking: bool
    thinking_override: bool | None
    reported_thinking: bool


class CustomEndpoint(BaseModel):
    """An endpoint as the client sees it: whether it has a key, never the key."""

    id: str
    name: str
    base_url: str
    has_key: bool
    model_ids: list[str]
    models: list[EndpointModel]


def listed_models(endpoint: StoredEndpoint) -> list[ReportedModel]:
    return merge_manual_models(endpoint.models, endpoint.manual_models)


def is_model_enabled(endpoint: StoredEndpoint, model_id: str) -> bool:
    return endpoint.enabled_models is None or model_id in endpoint.enabled_models


def enabled_models_after_edit(
    kept: StoredEndpoint | None, listed: set[str], manual: list[str]
) -> list[str] | None:
    if kept is None:
        return None if len(listed) <= AUTO_ENABLE_LIMIT else list(manual)
    if kept.enabled_models is None:
        return None
    previously_enabled = [model for model in kept.enabled_models if model in listed]
    new_manual = [model for model in manual if model not in kept.manual_models]
    return list(dict.fromkeys([*previously_enabled, *new_manual]))


def endpoint_model(endpoint: StoredEndpoint, model: ReportedModel) -> EndpointModel:
    """Context: the learner's value, then the endpoint's, then 8,192. Thinking likewise."""
    override = endpoint.overrides.get(model.id, ModelOverride())
    limit = DEFAULT_CONTEXT_LIMIT
    source: Literal["default", "set", "reported"] = "default"
    if override.context_limit is not None:
        limit, source = override.context_limit, "set"
    elif model.context_limit is not None:
        limit, source = model.context_limit, "reported"
    return EndpointModel(
        id=model.id,
        enabled=is_model_enabled(endpoint, model.id),
        context_limit=limit,
        context_source=source,
        context_override=override.context_limit,
        thinking=model.reasoning if override.thinking is None else override.thinking,
        thinking_override=override.thinking,
        reported_thinking=model.reasoning,
    )


def catalog_model(endpoint: StoredEndpoint, model: ReportedModel) -> CatalogModel:
    view = endpoint_model(endpoint, model)
    levels = list(THINKING_LEVELS) if view.thinking else []
    return CatalogModel(
        id=model.id,
        name=model.id,
        thinking_levels=levels,
        default_thinking_level=default_thinking_level(levels),
        accepts_images=True,
        context_limit=view.context_limit,
    )


def client_view(endpoint: StoredEndpoint) -> CustomEndpoint:
    return CustomEndpoint(
        id=endpoint.id,
        name=endpoint.name,
        base_url=endpoint.base_url,
        has_key=endpoint.api_key is not None,
        model_ids=endpoint.manual_models,
        models=[endpoint_model(endpoint, m) for m in listed_models(endpoint)],
    )


def checked_key(raw: str | None) -> str | None:
    key = (raw or "").strip()
    if any(not "!" <= char <= "~" for char in key):
        raise EndpointRefused("The API key has characters that cannot be sent.")
    return key or None


def create_http_client() -> httpx2.AsyncClient:
    cookies = CookieJar(policy=DefaultCookiePolicy(allowed_domains=()))
    return httpx2.AsyncClient(cookies=cookies, follow_redirects=False, trust_env=False)


class CustomEndpointAdapter:
    """Own the learner's OpenAI-compatible endpoints: edits, discovery and models.
    One lock orders edits, so a slow discovery cannot bring back a removed endpoint.
    """

    def __init__(
        self,
        credentials_store: CredentialsStore,
        client_factory: Callable[[], httpx2.AsyncClient] = create_http_client,
        on_invalidated: Callable[[str], None] = lambda account_id: None,
    ):
        self.credentials_store = credentials_store
        self.client_factory = client_factory
        self.on_invalidated = on_invalidated
        self.client: httpx2.AsyncClient | None = None
        self.lock = asyncio.Lock()

    def http_client(self) -> httpx2.AsyncClient:
        if self.client is None:
            self.client = self.client_factory()
        return self.client

    async def close(self) -> None:
        if self.client is not None:
            await self.client.aclose()

    def endpoint(self, account_id: str) -> StoredEndpoint:
        for endpoint in self.credentials_store.endpoints():
            if endpoint.id == account_id:
                return endpoint
        raise AccountUnavailable(REMOVED_REASON, "unavailable")

    async def accounts(self) -> list[Account]:
        return [
            Account(id=endpoint.id, kind="custom", label=endpoint.name)
            for endpoint in self.credentials_store.endpoints()
        ]

    async def models(self, account: Account) -> list[CatalogModel]:
        endpoint = self.endpoint(account.id)
        return [
            catalog_model(endpoint, model)
            for model in listed_models(endpoint)
            if is_model_enabled(endpoint, model.id)
        ]

    def model_for_dispatch(
        self, account: Account, model_id: str
    ) -> CatalogModel | None:
        endpoint = self.endpoint(account.id)
        for model in listed_models(endpoint):
            if model.id == model_id:
                return catalog_model(endpoint, model)
        return None

    def forget_models(self) -> None:
        """Models come from the saved record; only saving an endpoint discovers again."""

    async def build_model(self, account: Account, pick: ModelPick) -> Model:
        from verstehen.providers.custom.client import build_model

        endpoint = self.endpoint(account.id)
        model = next((m for m in listed_models(endpoint) if m.id == pick.model), None)
        if model is None:
            raise AccountUnavailable(
                f"{endpoint.name} no longer offers this model.", "unavailable"
            )
        thinking = endpoint_model(endpoint, model).thinking
        return build_model(endpoint, pick.model, thinking, self.http_client())

    async def context_limit(self, account: Account, model: str) -> int | None:
        endpoint = self.endpoint(account.id)
        for reported in listed_models(endpoint):
            if reported.id == model:
                return endpoint_model(endpoint, reported).context_limit
        return None

    def listing(self) -> list[CustomEndpoint]:
        return [client_view(e) for e in self.credentials_store.endpoints()]

    async def add(self, form: EndpointInput) -> CustomEndpoint:
        async with self.lock:
            return await self.save(None, form)

    async def update(self, account_id: str, form: EndpointInput) -> CustomEndpoint:
        async with self.lock:
            return await self.save(self.existing(account_id), form)

    async def remove(self, account_id: str) -> None:
        async with self.lock:
            self.existing(account_id)
            self.credentials_store.remove_endpoint(account_id)
            self.on_invalidated(account_id)

    async def set_override(
        self, account_id: str, form: OverrideInput
    ) -> CustomEndpoint:
        """Correct one model offline, without discovery."""
        async with self.lock:
            endpoint = self.existing(account_id)
            if all(model.id != form.model for model in listed_models(endpoint)):
                raise EndpointRefused("The endpoint has no such model.", 404)
            override = ModelOverride(
                context_limit=form.context_limit, thinking=form.thinking
            )
            overrides = dict(endpoint.overrides)
            if override == ModelOverride():
                overrides.pop(form.model, None)
            else:
                overrides[form.model] = override
            return self.store(endpoint.model_copy(update={"overrides": overrides}))

    async def set_enabled_models(
        self, account_id: str, form: EnabledModelsInput
    ) -> CustomEndpoint:
        async with self.lock:
            endpoint = self.existing(account_id)
            listed = {model.id for model in listed_models(endpoint)}
            if not listed.issuperset(form.models):
                raise EndpointRefused("The endpoint has no such model.")
            enabled = list(dict.fromkeys(form.models))
            return self.store(endpoint.model_copy(update={"enabled_models": enabled}))

    def existing(self, account_id: str) -> StoredEndpoint:
        try:
            return self.endpoint(account_id)
        except AccountUnavailable as error:
            raise EndpointRefused(error.reason, 404) from None

    async def save(
        self, previous: StoredEndpoint | None, form: EndpointInput
    ) -> CustomEndpoint:
        """Discover, then save; a failure without typed models saves nothing."""
        name = form.name.strip()
        if not name:
            raise EndpointRefused("Give the endpoint a name.")
        base_url = normalize_base_url(form.base_url)
        if base_url is None:
            raise EndpointRefused(
                "The address must be http or https, with no user name, password, query or fragment."
            )
        kept = previous if previous and previous.base_url == base_url else None
        key = checked_key(form.api_key)
        if key is None and kept and not form.remove_key:
            key = kept.api_key
        manual = parse_model_ids(form.model_ids)
        try:
            discovered = await discover_models(self.http_client(), base_url, key)
        except DiscoveryFailed as error:
            if error.fatal:
                raise EndpointRefused(error.reason, 502) from None
            if not manual:
                raise EndpointRefused(
                    f"{error.reason} If it has no model list, enter model IDs.", 502
                ) from None
            discovered = kept.models if kept else []
        listed = {m.id for m in merge_manual_models(discovered, manual)}
        if len(listed) > 10_000:
            raise EndpointRefused("Model list exceeds 10000 entries.")
        overrides = kept.overrides if kept else {}
        return self.store(
            StoredEndpoint(
                id=previous.id if previous else f"custom:{uuid4()}",
                name=name,
                base_url=base_url,
                api_key=key,
                reasoning_identity=kept.reasoning_identity
                if kept
                else f"custom:{uuid4()}",
                manual_models=manual,
                enabled_models=enabled_models_after_edit(kept, listed, manual),
                overrides={k: v for k, v in overrides.items() if k in listed},
                models=discovered,
            )
        )

    def store(self, endpoint: StoredEndpoint) -> CustomEndpoint:
        self.credentials_store.save_endpoint(endpoint)
        self.on_invalidated(endpoint.id)
        return client_view(endpoint)
