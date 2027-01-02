from dataclasses import dataclass
from typing import Any, Literal, cast

from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from verstehen.providers.accounts import (
    Account,
    AccountAdapter,
    AccountsService,
    AccountUnavailable,
)
from verstehen.providers.catalog import CatalogModel, context_limit
from verstehen.providers.custom.adapter import CustomEndpointAdapter
from verstehen.store.model_identity import ModelIdentity
from verstehen.store.sessions import Session, SessionKind
from verstehen.store.settings import ModelPick, SettingsStore, SlotName

ModelRole = Literal[
    "prober",
    "teacher",
    "practice",
    "chat",
    "sideQuestion",
    "researcher",
    "demoBuilder",
    "extractor",
    "auditor",
    "visualMaker",
    "pdfReader",
    "title",
    "noteEdit",
    "syllabusCoverage",
]
ROLE_SLOT: dict[ModelRole, SlotName] = {
    "prober": "strong",
    "teacher": "strong",
    "practice": "strong",
    "chat": "strong",
    "sideQuestion": "strong",
    "researcher": "cheap",
    "demoBuilder": "cheap",
    "extractor": "cheap",
    "auditor": "cheap",
    "visualMaker": "vision",
    "pdfReader": "vision",
    "title": "cheap",
    "noteEdit": "cheap",
    "syllabusCoverage": "cheap",
}


NO_IMAGES_ERROR = "The current model does not accept images"


def session_model_reason(label: str) -> str:
    return f"{label} models support Teaching, Practice, and Chat sessions and the Main slot only; Cheap and Vision require another account."


class ResolutionError(Exception):
    def __init__(
        self,
        reason: str,
        missing: list[SlotName] | None = None,
        status: int = 503,
    ):
        super().__init__(reason)
        self.reason = reason
        self.missing = missing
        self.status = status

    def envelope(self) -> dict[str, object]:
        if self.missing is not None:
            return {
                "error": "No model configured — set up your models first",
                "code": "models_not_configured",
                "missing": self.missing,
            }
        return {
            "error": self.reason,
            "code": "model_unavailable",
            "reason": self.reason,
        }


@dataclass
class ResolvedModel:
    model: Model
    account: Account
    pick: ModelPick
    priced: bool
    context_limit: int | None
    accepts_images: bool = True

    @property
    def kind(self) -> str:
        return self.account.kind

    @property
    def identity(self) -> ModelIdentity:
        return ModelIdentity(self.model.system, self.model.model_name)

    @property
    def settings(self) -> ModelSettings:
        return (
            {}
            if self.pick.thinking_level is None
            else {"thinking": self.pick.thinking_level}
        )

    def session_settings(self, session_id: str) -> ModelSettings:
        """Per-session request settings; ChatGPT adds its sticky cache-routing header and key."""
        settings: dict[str, Any] = dict(self.settings)
        if self.kind == "chatgpt":
            settings["extra_headers"] = {"session_id": session_id}
            settings["openai_prompt_cache_key"] = session_id
        return cast(ModelSettings, settings)


class ResolverService:
    """Resolve fresh slots or a session's pinned model through account adapters.
    Missing slots and unusable accounts fail explicitly, without another model as fallback.
    """

    def __init__(
        self, settings_store: SettingsStore, accounts_service: AccountsService
    ):
        self.settings_store = settings_store
        self.accounts_service = accounts_service

    async def selection(
        self,
        pick: ModelPick,
        *,
        session_kind: SessionKind | None = None,
        slot: str | None = None,
        for_dispatch: bool = False,
    ) -> tuple[Account, AccountAdapter, CatalogModel]:
        found = await self.accounts_service.find(pick.account)
        if found is None:
            raise ResolutionError("The selected account was removed or is unavailable.")
        account, adapter = found
        if (slot in ("cheap", "vision") and account.session_kinds is not None) or (
            session_kind is not None and not account.serves(session_kind)
        ):
            raise ResolutionError(session_model_reason(account.label), status=400)
        if not account.usable:
            raise ResolutionError(
                account.reason or "The selected account needs sign-in."
            )
        try:
            if for_dispatch and isinstance(adapter, CustomEndpointAdapter):
                model = adapter.model_for_dispatch(account, pick.model)
            else:
                model = next(
                    (
                        model
                        for model in await adapter.models(account)
                        if model.id == pick.model
                    ),
                    None,
                )
        except AccountUnavailable as error:
            raise ResolutionError(error.reason) from error
        if model is not None:
            return account, adapter, model
        raise ResolutionError(
            "The selected model is no longer offered by this account."
        )

    async def normalize(
        self,
        pick: ModelPick,
        session_kind: SessionKind | None = None,
        *,
        slot: str | None = None,
    ) -> ModelPick:
        _, _, model = await self.selection(pick, session_kind=session_kind, slot=slot)
        if slot == "vision" and not model.accepts_images:
            raise ResolutionError(
                "The vision slot requires a model that accepts images."
            )
        return model.normalize_pick(pick)

    async def resolve(
        self, role: ModelRole, session: Session | None = None
    ) -> ResolvedModel:
        return await self.resolve_slot(ROLE_SLOT[role], session)

    async def resolve_slot(
        self, slot: SlotName, session: Session | None = None
    ) -> ResolvedModel:
        """Resolve a slot the learner chose directly; strong means the session's pinned model."""
        pick = session.model_pick if session is not None and slot == "strong" else None
        if pick is None:
            pick = getattr(await self.settings_store.read_models(), slot)
        if pick is None:
            raise ResolutionError("No model configured", [slot])
        account, adapter, catalog = await self.selection(
            pick,
            slot=slot,
            session_kind=session.kind if session and slot == "strong" else None,
            for_dispatch=True,
        )
        pick = catalog.normalize_pick(pick)
        try:
            model = await adapter.build_model(account, pick)
        except AccountUnavailable as error:
            raise ResolutionError(error.reason) from error
        limit = await adapter.context_limit(account, pick.model)
        return ResolvedModel(
            model,
            account,
            pick,
            catalog.priced,
            context_limit(model, account.kind, limit),
            catalog.accepts_images,
        )
