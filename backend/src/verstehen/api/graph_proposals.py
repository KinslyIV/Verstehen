from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from starlette.responses import JSONResponse

from verstehen.api.sessions import ApiError
from verstehen.session.graph_proposals import GraphProposalService
from verstehen.session.proposals import ProposalOutcome
from verstehen.session.results import Refused


def get_graph_proposal_service(request: Request) -> GraphProposalService:
    return request.app.state.graph_proposal_service


GraphProposalDependency = Annotated[
    GraphProposalService, Depends(get_graph_proposal_service)
]
PROPOSAL_PATH = "/api/sessions/{session_id}/graph-proposals/{tool_call_id}"
router = APIRouter(
    responses={
        400: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
    }
)


class ApplyProposalInput(BaseModel):
    item_ids: list[str]


@router.post(
    PROPOSAL_PATH + "/apply",
    response_model=ProposalOutcome,
    response_model_exclude_unset=True,
)
async def apply_graph_proposal(
    session_id: str,
    tool_call_id: str,
    body: ApplyProposalInput,
    service: GraphProposalDependency,
):
    result = await service.apply(session_id, tool_call_id, body.item_ids)
    if isinstance(result, Refused):
        return JSONResponse(result.reason, status_code=result.status)
    return result


@router.post(
    PROPOSAL_PATH + "/dismiss",
    response_model=ProposalOutcome,
    response_model_exclude_unset=True,
)
async def dismiss_graph_proposal(
    session_id: str, tool_call_id: str, service: GraphProposalDependency
):
    result = await service.dismiss(session_id, tool_call_id)
    if isinstance(result, Refused):
        return JSONResponse(result.reason, status_code=result.status)
    return result
