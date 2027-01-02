from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.responses import Response

from verstehen.api.sessions import ApiError, ApiRefusal
from verstehen.providers.custom.adapter import (
    CustomEndpoint,
    CustomEndpointAdapter,
    EnabledModelsInput,
    EndpointInput,
    EndpointRefused,
    OverrideInput,
)
from verstehen.session.results import Refused

SERVER_REFUSAL = "Custom endpoints are only available on this computer."


def get_custom_adapter(request: Request) -> CustomEndpointAdapter:
    if request.app.state.settings.server:
        raise ApiRefusal(Refused(404, {"error": SERVER_REFUSAL}))
    return request.app.state.custom_adapter


CustomAdapterDependency = Annotated[CustomEndpointAdapter, Depends(get_custom_adapter)]
router = APIRouter(
    responses={status: {"model": ApiError} for status in (400, 404, 502)}
)


def refused(error: EndpointRefused) -> ApiRefusal:
    return ApiRefusal(Refused(error.status, {"error": error.reason}))


@router.get("/api/accounts/custom", response_model=list[CustomEndpoint])
async def list_endpoints(adapter: CustomAdapterDependency):
    return adapter.listing()


@router.post("/api/accounts/custom", response_model=CustomEndpoint)
async def add_endpoint(body: EndpointInput, adapter: CustomAdapterDependency):
    try:
        return await adapter.add(body)
    except EndpointRefused as error:
        raise refused(error) from None


@router.put("/api/accounts/custom/{account_id}", response_model=CustomEndpoint)
async def update_endpoint(
    account_id: str, body: EndpointInput, adapter: CustomAdapterDependency
):
    try:
        return await adapter.update(account_id, body)
    except EndpointRefused as error:
        raise refused(error) from None


@router.put("/api/accounts/custom/{account_id}/model", response_model=CustomEndpoint)
async def set_model_override(
    account_id: str, body: OverrideInput, adapter: CustomAdapterDependency
):
    try:
        return await adapter.set_override(account_id, body)
    except EndpointRefused as error:
        raise refused(error) from None


@router.put(
    "/api/accounts/custom/{account_id}/enabled-models", response_model=CustomEndpoint
)
async def set_enabled_models(
    account_id: str, body: EnabledModelsInput, adapter: CustomAdapterDependency
):
    try:
        return await adapter.set_enabled_models(account_id, body)
    except EndpointRefused as error:
        raise refused(error) from None


@router.delete("/api/accounts/custom/{account_id}", status_code=204)
async def remove_endpoint(account_id: str, adapter: CustomAdapterDependency):
    try:
        await adapter.remove(account_id)
    except EndpointRefused as error:
        raise refused(error) from None
    return Response(status_code=204)
