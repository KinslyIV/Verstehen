from typing import Annotated

from fastapi import APIRouter, Depends

from verstehen.api.deps import get_syllabus_service
from verstehen.api.sessions import (
    ApiError,
    ModelsNotConfigured,
    ModelUnavailable,
    Ok,
    require_accepted,
)
from verstehen.session.syllabi import (
    FolderSyllabusView,
    SyllabusBlockPatch,
    SyllabusLaunchInput,
    SyllabusLaunchResult,
    SyllabusList,
    SyllabusSaveInput,
    SyllabusService,
)

SyllabusServiceDependency = Annotated[SyllabusService, Depends(get_syllabus_service)]
router = APIRouter(
    responses={400: {"model": ApiError}, 404: {"model": ApiError}},
)


@router.get("/api/syllabi", response_model=SyllabusList)
async def list_syllabi(syllabus_service: SyllabusServiceDependency) -> SyllabusList:
    return await syllabus_service.list_folder_ids()


@router.get(
    "/api/folders/{folder_id}/syllabus", response_model=FolderSyllabusView | None
)
async def get_folder_syllabus(
    folder_id: str, syllabus_service: SyllabusServiceDependency
) -> FolderSyllabusView | None:
    return require_accepted(await syllabus_service.get(folder_id))


@router.put("/api/folders/{folder_id}/syllabus", response_model=FolderSyllabusView)
async def save_folder_syllabus(
    folder_id: str,
    body: SyllabusSaveInput,
    syllabus_service: SyllabusServiceDependency,
) -> FolderSyllabusView:
    return require_accepted(await syllabus_service.save(folder_id, body))


@router.delete("/api/folders/{folder_id}/syllabus", response_model=Ok)
async def delete_folder_syllabus(
    folder_id: str, syllabus_service: SyllabusServiceDependency
) -> Ok:
    require_accepted(await syllabus_service.delete(folder_id))
    return Ok()


@router.patch(
    "/api/folders/{folder_id}/syllabus/blocks/{block_id}",
    response_model=FolderSyllabusView,
)
async def update_syllabus_block(
    folder_id: str,
    block_id: str,
    body: SyllabusBlockPatch,
    syllabus_service: SyllabusServiceDependency,
) -> FolderSyllabusView:
    return require_accepted(
        await syllabus_service.update_block(folder_id, block_id, body)
    )


@router.post(
    "/api/folders/{folder_id}/syllabus/blocks/{block_id}/launch",
    response_model=SyllabusLaunchResult,
    responses={503: {"model": ModelsNotConfigured | ModelUnavailable}},
)
async def launch_syllabus_block(
    folder_id: str,
    block_id: str,
    body: SyllabusLaunchInput,
    syllabus_service: SyllabusServiceDependency,
) -> SyllabusLaunchResult:
    return require_accepted(
        await syllabus_service.launch_block_session(folder_id, block_id, body)
    )


@router.post(
    "/api/folders/{folder_id}/syllabus/coverage",
    response_model=FolderSyllabusView,
    responses={
        403: {"model": ApiError},
        503: {"model": ModelsNotConfigured | ModelUnavailable},
    },
)
async def check_syllabus_coverage(
    folder_id: str, syllabus_service: SyllabusServiceDependency
) -> FolderSyllabusView:
    return require_accepted(await syllabus_service.check_coverage(folder_id))
