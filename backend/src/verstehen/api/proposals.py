from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from verstehen.api.sessions import ApiError, require_accepted
from verstehen.session.graph_proposals import GraphProposalService
from verstehen.session.proposals import ProposalOutcome
from verstehen.session.settings_proposals import SettingsProposalService
from verstehen.session.syllabus_proposals import SyllabusProposalService


def get_graph_proposal_service(request: Request) -> GraphProposalService:
    return request.app.state.graph_proposal_service


def get_settings_proposal_service(request: Request) -> SettingsProposalService:
    return request.app.state.settings_proposal_service


def get_syllabus_proposal_service(request: Request) -> SyllabusProposalService:
    return request.app.state.syllabus_proposal_service


GraphProposals = Annotated[GraphProposalService, Depends(get_graph_proposal_service)]
SettingsProposals = Annotated[
    SettingsProposalService, Depends(get_settings_proposal_service)
]
SyllabusProposals = Annotated[
    SyllabusProposalService, Depends(get_syllabus_proposal_service)
]
router = APIRouter(
    prefix="/api/sessions/{session_id}",
    responses={status: {"model": ApiError} for status in (400, 404, 409)},
)


class ApplyProposalInput(BaseModel):
    item_ids: list[str]


@router.post(
    "/settings-proposals/{tool_call_id}/apply", response_model_exclude_unset=True
)
async def apply_settings_proposal(
    session_id: str,
    tool_call_id: str,
    body: ApplyProposalInput,
    service: SettingsProposals,
) -> ProposalOutcome:
    return require_accepted(
        await service.apply(session_id, tool_call_id, body.item_ids)
    )


@router.post(
    "/settings-proposals/{tool_call_id}/dismiss", response_model_exclude_unset=True
)
async def dismiss_settings_proposal(
    session_id: str, tool_call_id: str, service: SettingsProposals
) -> ProposalOutcome:
    return require_accepted(await service.dismiss(session_id, tool_call_id))


@router.post("/graph-proposals/{tool_call_id}/apply", response_model_exclude_unset=True)
async def apply_graph_proposal(
    session_id: str,
    tool_call_id: str,
    body: ApplyProposalInput,
    service: GraphProposals,
) -> ProposalOutcome:
    return require_accepted(
        await service.apply(session_id, tool_call_id, body.item_ids)
    )


@router.post(
    "/graph-proposals/{tool_call_id}/dismiss", response_model_exclude_unset=True
)
async def dismiss_graph_proposal(
    session_id: str, tool_call_id: str, service: GraphProposals
) -> ProposalOutcome:
    return require_accepted(await service.dismiss(session_id, tool_call_id))


@router.post(
    "/syllabus-proposals/{tool_call_id}/apply", response_model_exclude_unset=True
)
async def apply_syllabus_proposal(
    session_id: str, tool_call_id: str, service: SyllabusProposals
) -> ProposalOutcome:
    return require_accepted(await service.apply(session_id, tool_call_id))


@router.post(
    "/syllabus-proposals/{tool_call_id}/dismiss", response_model_exclude_unset=True
)
async def dismiss_syllabus_proposal(
    session_id: str, tool_call_id: str, service: SyllabusProposals
) -> ProposalOutcome:
    return require_accepted(await service.dismiss(session_id, tool_call_id))
