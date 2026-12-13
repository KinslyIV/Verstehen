import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING, Any, cast

import httpx2
from openai import APIError
from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.models.openai import OpenAIResponsesModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.profiles import ModelProfile
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai_chatgpt import (
    CredentialsRefreshError,
    OpenAIChatGPTCredentials,
    OpenAIChatGPTProvider,
)
from pydantic_ai.settings import ModelSettings, ThinkingEffort

from verstehen.providers.accounts import AccountUnavailable
from verstehen.providers.catalog import CatalogModel, default_thinking_level
from verstehen.providers.chatgpt.credentials import AccountCredentialSource

if TYPE_CHECKING:
    from verstehen.providers.chatgpt.adapter import ChatGPTAccountAdapter


VERSIONED_FAMILY = re.compile(r"gpt-(\d+)\.(\d+)-([a-z]+)")


def known_family_profile(model_name: str) -> ModelProfile | None:
    """Resolve a reasoning model newer than Pydantic AI as its family's newest known version."""
    profile = OpenAIChatGPTProvider.model_profile(model_name)
    match = VERSIONED_FAMILY.match(model_name)
    if match is None or (profile and profile.get("supports_thinking")):
        return profile
    major, minor, family = match.groups()
    for older in range(int(minor) - 1, -1, -1):
        version = f"{major}.{older}" if older else major
        known = OpenAIChatGPTProvider.model_profile(f"gpt-{version}-{family}")
        if known and known.get("supports_thinking"):
            return known
    return profile


class AccountProvider(OpenAIChatGPTProvider):
    """Keep Pydantic AI's refresh lifecycle, checking account removal at dispatch."""

    model_profile = staticmethod(known_family_profile)

    def __init__(
        self, source: AccountCredentialSource, http_client: httpx2.AsyncClient
    ):
        self.source = source
        super().__init__(credential_source=source, http_client=http_client)

    def _validate_credentials(self, credentials: OpenAIChatGPTCredentials) -> None:
        self.source.ensure_available()
        super()._validate_credentials(credentials)


def catalog_model(
    model_id: str, name: str, provider: OpenAIChatGPTProvider
) -> CatalogModel:
    model = OpenAIResponsesModel(model_id, provider=provider)
    profile = cast(OpenAIModelProfile, model.profile)
    efforts = profile.get("openai_reasoning_efforts", frozenset())
    levels: list[ThinkingEffort] = [
        level
        for level in ("minimal", "low", "medium", "high", "xhigh")
        if level in efforts
    ]
    return CatalogModel(
        id=model_id,
        name=name,
        thinking_levels=levels,
        default_thinking_level=default_thinking_level(levels),
        accepts_images=profile["supports_image_input"],
        context_limit=profile.get("context_window"),
    )


CHATGPT_IMAGE_BYTE_BUDGET = 30 * 1024 * 1024
OMITTED_IMAGE_NOTE = "[Image omitted to stay within request size limit.]"


def trim_chatgpt_images_to_budget(
    messages: list[ModelMessage], max_bytes: int = CHATGPT_IMAGE_BYTE_BUDGET
) -> list[ModelMessage]:
    """Keep a newest-first suffix of inline images within `max_bytes` without mutating inputs."""
    used_bytes = 0
    budget_exceeded = False
    any_changed = False
    out = list(messages)
    for i in range(len(messages) - 1, -1, -1):
        message = messages[i]
        if not isinstance(message, ModelRequest):
            continue
        msg_changed = False
        next_parts = list(message.parts)
        for j in range(len(message.parts) - 1, -1, -1):
            part = message.parts[j]
            if not isinstance(part, (UserPromptPart, ToolReturnPart)) or not isinstance(
                part.content, (list, tuple)
            ):
                continue
            part_changed = False
            next_content: list[Any] = list(part.content)
            for k in range(len(part.content) - 1, -1, -1):
                block = part.content[k]
                if not isinstance(block, BinaryContent) or not block.is_image:
                    continue
                size = ((len(block.data) + 2) // 3) * 4
                if not budget_exceeded and used_bytes + size <= max_bytes:
                    used_bytes += size
                    continue
                budget_exceeded = True
                part_changed = True
                next_content[k] = OMITTED_IMAGE_NOTE
            if part_changed:
                msg_changed = True
                next_parts[j] = replace(part, content=next_content)
        if msg_changed:
            any_changed = True
            out[i] = replace(message, parts=next_parts)
    return out if any_changed else messages


class AccountModel(WrapperModel):
    """Map inference authorization failures into the same account state as discovery."""

    def __init__(
        self,
        model: Model,
        adapter: ChatGPTAccountAdapter,
        account_id: str,
        source: AccountCredentialSource,
    ):
        super().__init__(model)
        self.adapter = adapter
        self.account_id = account_id
        self.source = source

    @contextmanager
    def map_account_failure(self) -> Iterator[None]:
        try:
            yield
        except (
            APIError,
            ModelAPIError,
            CredentialsRefreshError,
            AccountUnavailable,
        ) as error:
            raise self.adapter.unavailable(
                self.account_id, error, self.source
            ) from None

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        with self.map_account_failure():
            return await super().request(
                trim_chatgpt_images_to_budget(messages),
                model_settings,
                model_request_parameters,
            )

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncIterator[StreamedResponse]:
        with self.map_account_failure():
            async with super().request_stream(
                trim_chatgpt_images_to_budget(messages),
                model_settings,
                model_request_parameters,
                run_context,
            ) as stream:
                yield stream
