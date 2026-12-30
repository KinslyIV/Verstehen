from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from verstehen.api.access import addressed_origin
from verstehen.api.sessions import ApiError
from verstehen.terminal.integrations import (
    IntegrationAgent,
    IntegrationManager,
    IntegrationStatus,
)

IntegrationAction = Literal["install", "disable", "repair", "update"]

router = APIRouter(
    prefix="/api/code/integrations",
    responses={403: {"model": ApiError}, 404: {"model": ApiError}},
)


class IntegrationSettings(BaseModel):
    agents: list[IntegrationStatus]
    executable: str
    data_dir: str


@router.get("")
def list_external_integrations(request: Request) -> IntegrationSettings:
    data_dir = request.app.state.settings.data_dir
    manager = IntegrationManager(data_dir)
    return IntegrationSettings(
        agents=manager.status_all(),
        executable=manager.executable,
        data_dir=str(data_dir.absolute()),
    )


@router.post(
    "/{agent}/{action}",
    response_model=IntegrationStatus,
)
def manage_external_integration(
    agent: IntegrationAgent, action: IntegrationAction, request: Request
) -> IntegrationStatus | JSONResponse:
    site = request.headers.get("sec-fetch-site")
    origin = request.headers.get("origin")
    addressed = addressed_origin(request)
    if site not in (None, "same-origin") or (
        origin is not None and (addressed is None or origin != addressed[1])
    ):
        return JSONResponse(
            {"error": "External integrations require a same-origin request."},
            status_code=403,
        )
    manager = IntegrationManager(request.app.state.settings.data_dir)
    return getattr(manager, action)(agent)
