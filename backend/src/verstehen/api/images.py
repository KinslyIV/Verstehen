import asyncio
import re

from fastapi import APIRouter, HTTPException, Request
from starlette.responses import JSONResponse, Response

from verstehen.api.sessions import ApiError
from verstehen.store.entries import UserImage
from verstehen.teaching.files.access import regular_file
from verstehen.teaching.files.read import ImageAttachment, save_attachment
from verstehen.teaching.images import MAX_IMAGE_BYTES, normalize_image, supported_image

router = APIRouter()


def rejected(message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status_code=400)


@router.post(
    "/api/images", response_model=UserImage, responses={400: {"model": ApiError}}
)
async def upload_image(request: Request) -> UserImage | JSONResponse:
    """Normalize the raw image bytes in the request body and store them by SHA-256."""
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_IMAGE_BYTES:
            return rejected("Image exceeds 25 MiB; provide a smaller image")
        body += chunk
    if not body:
        return rejected("Image upload body is empty")
    data = bytes(body)
    if not supported_image(data, allow_animated_png=True):
        return rejected("Unsupported image format (use PNG, JPEG, GIF, WebP, or BMP)")
    try:
        stored, extension, width, height = await asyncio.to_thread(
            normalize_image, data
        )
    except ValueError as error:
        return rejected(str(error))
    state = request.app.state
    async with state.images_lock:
        attachment = await asyncio.to_thread(
            save_attachment, stored, extension, state.data_dir
        )
        state.upload_pins.pin(attachment.sha256)
    return UserImage(
        sha256=attachment.sha256, extension=extension, width=width, height=height
    )


@router.get("/api/images/{sha256}.{ext}", response_class=Response)
async def get_image(sha256: str, ext: str, request: Request) -> Response:
    if not re.fullmatch(r"[a-f0-9]{64}", sha256) or ext not in {
        "png",
        "jpeg",
        "gif",
        "webp",
    }:
        raise HTTPException(404)
    attachment = ImageAttachment(sha256=sha256, extension=ext)
    data_dir = request.app.state.data_dir

    def read() -> bytes:
        with regular_file(attachment.path(data_dir.resolve())) as stream:
            return stream.read()

    try:
        data = await asyncio.to_thread(read)
    except (OSError, ValueError) as error:
        raise HTTPException(404) from error
    return Response(
        data, media_type=f"image/{ext}", headers={"Cache-Control": "no-store"}
    )
