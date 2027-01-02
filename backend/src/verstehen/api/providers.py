from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.responses import JSONResponse, Response

from verstehen.api.sessions import ApiError, ModelUnavailable, TurnServiceDependency
from verstehen.providers.resolve import ResolutionError
from verstehen.providers.service import ModelCatalog, ProviderService
from verstehen.store.settings import ModelPick, Settings, SlotName


def get_provider_service(request: Request) -> ProviderService:
    return request.app.state.provider_service


ProviderServiceDependency = Annotated[ProviderService, Depends(get_provider_service)]
router = APIRouter(
    responses={400: {"model": ApiError}, 503: {"model": ModelUnavailable}}
)


class SettingsStatus(Settings):
    file_access_error: str | None = None


@router.get(
    "/api/settings", response_model=SettingsStatus, response_model_exclude_unset=True
)
async def get_settings(provider_service: ProviderServiceDependency) -> SettingsStatus:
    settings, file_access_error = await provider_service.settings()
    status = SettingsStatus(**settings.model_dump())
    if file_access_error:
        status.file_access_error = file_access_error
    return status


@router.put("/api/settings", response_model=Settings)
@router.patch("/api/settings", response_model=Settings)
async def write_settings(
    body: Settings,
    provider_service: ProviderServiceDependency,
    turn_service: TurnServiceDependency,
    request: Request,
):
    state = request.app.state
    restricted = state.settings.server and not await state.devices_store.manages_files(
        request.state.device_id
    )
    if restricted and "file_access" in body.model_fields_set:
        current, _ = await provider_service.settings()
        if body.file_access != current.file_access:
            return JSONResponse(
                {"error": "Manage file access from the connected laptop."}, 403
            )
        body.model_fields_set.discard("file_access")
    if (
        state.settings.server
        and "file_access" not in body.model_fields_set
        and not restricted
    ):
        current, _ = await provider_service.settings()
        body.file_access = current.file_access
    try:
        saved = await provider_service.save_settings(
            body, partial=restricted or request.method == "PATCH"
        )
        state.terminal_service.set_scrollback_lines(saved.terminal.scrollback_lines)
        await turn_service.delivery_service.pump_all()
        state.code_demo_service.start_pending_checks()
        return saved
    except ResolutionError as error:
        return JSONResponse(error.envelope(), status_code=error.status)


@router.get("/api/models", response_model=ModelCatalog)
async def get_models(
    request: Request, provider_service: ProviderServiceDependency
) -> ModelCatalog:
    """The saved catalog: no account is contacted."""
    catalog = await provider_service.catalog()
    if request.app.state.settings.server:
        catalog.accounts = [
            entry for entry in catalog.accounts if entry.account.kind != "custom"
        ]
    return catalog


@router.post("/api/models/refresh", status_code=204)
async def refresh_models(
    provider_service: ProviderServiceDependency, force: bool = False
) -> Response:
    """Contact every account and save its models; `force` drops cached lists first."""
    await provider_service.refresh(force)
    return Response(status_code=204)


@router.post("/api/settings/default-model", response_model=ModelPick)
async def set_default_model(
    body: ModelPick, provider_service: ProviderServiceDependency
):
    try:
        return await provider_service.set_default(body)
    except ResolutionError as error:
        return JSONResponse(error.envelope(), status_code=error.status)


@router.put("/api/settings/models/{slot}", response_model=ModelPick)
async def put_model_slot(
    slot: SlotName,
    body: ModelPick,
    provider_service: ProviderServiceDependency,
    turn_service: TurnServiceDependency,
):
    try:
        saved = await provider_service.set_slot(slot, body)
        await turn_service.delivery_service.pump_all()
        return saved
    except ResolutionError as error:
        return JSONResponse(error.envelope(), status_code=error.status)
