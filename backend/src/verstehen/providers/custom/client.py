"""The Chat Completions model for a custom endpoint. Heavy: imported only when one is built."""

from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from typing import Any

import httpx2
from openai import APIError, APIStatusError, AsyncOpenAI
from pydantic_ai import RunContext
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelConnectionError,
    ModelContextWindowExceededError,
    ModelHTTPError,
    ModelTimeoutError,
    UnexpectedModelBehavior,
)
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.profiles.openai import OpenAIJsonSchemaTransformer, OpenAIModelProfile
from pydantic_ai.providers.openai_compatible import OpenAICompatibleProvider
from pydantic_ai.settings import ModelSettings

from verstehen.providers.accounts import AccountUnavailable
from verstehen.providers.credentials import StoredEndpoint
from verstehen.providers.images import trim_images_to_budget

PLACEHOLDER_KEY = "not-needed"


def conservative_profile(thinking: bool) -> OpenAIModelProfile:
    """Only what any compatible server takes, whatever the model is called."""
    return OpenAIModelProfile(
        json_schema_transformer=OpenAIJsonSchemaTransformer,
        supports_thinking=thinking,
        supports_image_input=True,
        supports_forced_tool_choice=False,
        openai_supports_strict_tool_definition=False,
        openai_chat_supports_max_completion_tokens=False,
        openai_chat_supports_multiple_system_messages=False,
        openai_chat_supports_document_input=False,
    )


def build_model(
    endpoint: StoredEndpoint,
    model_name: str,
    thinking: bool,
    http_client: httpx2.AsyncClient,
) -> Model:
    """The provider is named after the account, so saved thinking stays with this endpoint."""
    profile = conservative_profile(thinking)
    client = AsyncOpenAI(
        base_url=endpoint.base_url,
        api_key=endpoint.api_key or PLACEHOLDER_KEY,
        http_client=http_client,
        organization="",
        project="",
    )
    client.organization = client.project = None
    provider = OpenAICompatibleProvider(
        endpoint.id, openai_client=client, profile=lambda name: profile
    )
    return EndpointModel(OpenAIChatModel(model_name, provider=provider), endpoint.name)


def failure_reason(name: str, error: Exception) -> str:
    """Name the endpoint, never its key; server error text is left out as it may echo it."""
    status_error = (
        error if isinstance(error, ModelHTTPError | APIStatusError) else error.__cause__
    )
    status = (
        status_error.status_code
        if isinstance(status_error, ModelHTTPError | APIStatusError)
        else None
    )
    if isinstance(error, ModelContextWindowExceededError) or status == 413:
        return f"The request is too long for {name}. Check the model's context size in Settings."
    if isinstance(error, ModelTimeoutError | httpx2.TimeoutException):
        return f"{name} timed out. Try again."
    if isinstance(error, ModelConnectionError | httpx2.TransportError):
        return f"{name} could not be reached. Check that it is running."
    if status is not None and 300 <= status < 400:
        return f"{name} redirected (HTTP {status}). Enter its final address."
    if status in (401, 403):
        return f"{name} refused access. Check its API key."
    if status == 404:
        return f"{name} did not find the model or the address."
    if status == 429:
        return f"{name} is rate limiting requests. Try again later."
    if status is not None:
        return f"{name} returned HTTP {status}."
    return f"{name} returned an invalid response."


class EndpointModel(WrapperModel):
    """Turn an endpoint's failures into `AccountUnavailable` with its name."""

    def __init__(self, model: Model, endpoint_name: str):
        super().__init__(model)
        self.endpoint_name = endpoint_name

    @contextmanager
    def map_failure(self) -> Iterator[None]:
        try:
            yield
        except (
            APIError,
            ModelAPIError,
            UnexpectedModelBehavior,
            httpx2.HTTPError,
        ) as error:
            raise AccountUnavailable(
                failure_reason(self.endpoint_name, error), "unavailable"
            ) from None

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        with self.map_failure():
            return await super().request(
                trim_images_to_budget(messages),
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
        with self.map_failure():
            async with super().request_stream(
                trim_images_to_budget(messages),
                model_settings,
                model_request_parameters,
                run_context,
            ) as stream:
                yield stream
