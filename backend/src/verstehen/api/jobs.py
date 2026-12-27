from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field
from starlette.responses import JSONResponse

from verstehen.api.sessions import ApiError, Ok, require_accepted
from verstehen.session.jobs import JobService, JobView
from verstehen.session.results import Refused


def get_job_service(request: Request) -> JobService:
    return request.app.state.job_service


JobServiceDependency = Annotated[JobService, Depends(get_job_service)]
router = APIRouter(responses={404: {"model": ApiError}})


class JobList(BaseModel):
    jobs: list[JobView]
    turn_in_flight: bool


class JobNotRunning(BaseModel):
    ok: Literal[False] = False
    reason: Literal["not_running", "session_required"] = "not_running"


@router.get("/api/jobs", response_model=JobList)
async def list_jobs(session: str, job_service: JobServiceDependency):
    result = require_accepted(await job_service.list(session))
    return JobList(jobs=result.jobs, turn_in_flight=result.turn_in_flight)


@router.post(
    "/api/jobs/{job_id}/abort",
    response_model=Ok,
    responses={409: {"model": JobNotRunning}},
)
async def abort_job(
    job_id: str, job_service: JobServiceDependency, session: str | None = None
):
    outcome = await job_service.abort(job_id, session)
    if outcome == "not_found":
        return JSONResponse({"ok": False, "reason": "not_found"}, status_code=404)
    if outcome in ("not_running", "session_required"):
        return JSONResponse({"ok": False, "reason": outcome}, status_code=409)
    return Ok()


MAX_SOURCE_BYTES = 25 * 1024 * 1024


@router.post("/api/jobs/{job_id}/restart", response_model=Ok)
async def restart_job(
    job_id: str,
    session: str,
    job_service: JobServiceDependency,
    path: Annotated[str | None, Form()] = None,
    upload: Annotated[UploadFile | None, File()] = None,
):
    if path and upload:
        return JSONResponse({"error": "Choose a path or upload one file."}, 400)
    data = await upload.read(MAX_SOURCE_BYTES + 1) if upload else None
    if data is not None and len(data) > MAX_SOURCE_BYTES:
        return JSONResponse({"error": "File exceeds 25 MiB."}, 413)
    outcome = await job_service.restart(job_id, session, path, data)
    if isinstance(outcome, Refused):
        return JSONResponse(outcome.reason, outcome.status)
    return Ok()


class SourceSearch(BaseModel):
    confirmed: Literal[True]
    guidance: str = Field(max_length=1000)


@router.post("/api/jobs/{job_id}/source-search", response_model=list[str])
async def find_job_sources(
    job_id: str, session: str, body: SourceSearch, job_service: JobServiceDependency
):
    return require_accepted(
        await job_service.source_candidates(job_id, session, body.guidance)
    )
