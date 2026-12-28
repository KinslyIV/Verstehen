from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from verstehen.api.sessions import ApiError
from verstehen.lh_transfer.reader import ImportRefused
from verstehen.lh_transfer.service import (
    ApplyInput,
    PreviewInput,
    StalePreview,
    TransferPreview,
    TransferResult,
    TransferService,
    default_folder,
)

router = APIRouter(
    prefix="/api/files/learnharness",
    responses={400: {"model": ApiError}, 409: {"model": ApiError}},
)


class TransferDefaults(BaseModel):
    folder: str


def service(request: Request) -> TransferService:
    return request.app.state.lh_transfer_service


@router.get("/defaults", response_model=TransferDefaults)
async def defaults():
    return TransferDefaults(folder=default_folder())


@router.post("/preview", response_model=TransferPreview)
async def preview(body: PreviewInput, request: Request):
    try:
        return await service(request).preview(body)
    except (ValueError, ImportRefused, OSError) as error:
        return JSONResponse({"error": str(error)}, status_code=400)


@router.post("/apply", response_model=TransferResult)
async def apply(body: ApplyInput, request: Request):
    try:
        return await service(request).apply(body)
    except StalePreview as error:
        return JSONResponse({"error": str(error)}, status_code=409)
    except (ValueError, ImportRefused, OSError) as error:
        return JSONResponse({"error": str(error)}, status_code=400)
