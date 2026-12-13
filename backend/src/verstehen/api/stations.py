from typing import Annotated

from fastapi import APIRouter, Depends
from starlette.responses import JSONResponse

from verstehen.api.deps import get_station_service
from verstehen.api.sessions import ApiError
from verstehen.session.stations import PlannedLessons, StationPlan, StationService

StationServiceDependency = Annotated[StationService, Depends(get_station_service)]
router = APIRouter(responses={404: {"model": ApiError}})


@router.get("/api/stations", response_model=PlannedLessons)
async def list_stations(station_service: StationServiceDependency):
    return await station_service.lessons()


@router.get("/api/stations/{session_id}", response_model=StationPlan)
async def get_stations(session_id: str, station_service: StationServiceDependency):
    plan = await station_service.plan(session_id)
    if plan is None:
        return JSONResponse({"error": "Not found"}, status_code=404)
    return plan
