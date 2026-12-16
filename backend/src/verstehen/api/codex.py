from typing import Annotated

from fastapi import APIRouter, Depends, Request
from starlette.responses import JSONResponse, Response

from verstehen.api.sessions import ApiError
from verstehen.providers.accounts import AccountUnavailable
from verstehen.providers.codex.sign_in import (
    CodexSignIn,
    CodexSignInBusy,
    CodexSignInService,
    CodexStatus,
)


def get_codex_sign_in_service(request: Request) -> CodexSignInService:
    return request.app.state.codex_sign_in_service


CodexSignInServiceDependency = Annotated[
    CodexSignInService, Depends(get_codex_sign_in_service)
]
router = APIRouter(
    prefix="/api/accounts/codex",
    responses={
        404: {"model": ApiError},
        409: {"model": ApiError},
        503: {"model": ApiError},
    },
)


@router.get("", response_model=CodexStatus)
async def get_status(service: CodexSignInServiceDependency, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return await service.binary_status()


@router.post("/sign-in", response_model=CodexSignIn)
async def start_sign_in(service: CodexSignInServiceDependency, response: Response):
    try:
        started = await service.start()
    except CodexSignInBusy as error:
        return JSONResponse({"error": str(error)}, status_code=409)
    except AccountUnavailable as error:
        return JSONResponse({"error": error.reason}, status_code=503)
    response.headers["Cache-Control"] = "no-store"
    return started


@router.get("/sign-in/{sign_in_id}", response_model=CodexSignIn)
async def sign_in_status(
    sign_in_id: str, service: CodexSignInServiceDependency, response: Response
):
    response.headers["Cache-Control"] = "no-store"
    return service.status(sign_in_id) or sign_in_not_found()


@router.delete("/sign-in/{sign_in_id}", response_model=CodexSignIn)
async def cancel_sign_in(
    sign_in_id: str, service: CodexSignInServiceDependency, response: Response
):
    response.headers["Cache-Control"] = "no-store"
    return await service.cancel(sign_in_id) or sign_in_not_found()


def sign_in_not_found() -> JSONResponse:
    return JSONResponse({"error": "Sign-in not found"}, status_code=404)


@router.delete("", status_code=204)
async def sign_out(service: CodexSignInServiceDependency) -> Response:
    await service.sign_out()
    return Response(status_code=204)
