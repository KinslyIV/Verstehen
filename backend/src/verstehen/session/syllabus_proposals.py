from verstehen.session.events import Notification, Notifications
from verstehen.session.proposals import (
    OutcomeItem,
    ProposalOutcome,
    open_proposal,
    outcome_marker,
)
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry
from verstehen.session.syllabi import SyllabusService
from verstehen.store.entries import EntriesStore
from verstehen.store.sessions import SessionsStore
from verstehen.teaching.chat.syllabus_tools import (
    PROPOSE_SYLLABUS_TOOL,
    SyllabusProposal,
)

OUTCOME_MARKER = "syllabus-proposal-outcome"


class SyllabusProposalService:
    """Settle a saved Chat syllabus proposal, applying with merge-preservation or dismissing it."""

    def __init__(
        self,
        sessions_store: SessionsStore,
        entries_store: EntriesStore,
        syllabus_service: SyllabusService,
        runtimes: RuntimeRegistry,
        notifications: Notifications,
    ):
        self.sessions_store = sessions_store
        self.entries_store = entries_store
        self.syllabus_service = syllabus_service
        self.runtimes = runtimes
        self.notifications = notifications

    async def apply(
        self, session_id: str, tool_call_id: str
    ) -> ProposalOutcome | Refused:
        return await self.decide(session_id, tool_call_id, apply=True)

    async def dismiss(
        self, session_id: str, tool_call_id: str
    ) -> ProposalOutcome | Refused:
        return await self.decide(session_id, tool_call_id, apply=False)

    async def decide(
        self, session_id: str, tool_call_id: str, *, apply: bool
    ) -> ProposalOutcome | Refused:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            proposal = open_proposal(
                await self.sessions_store.get(session_id),
                await self.entries_store.list(session_id),
                runtime,
                tool_call_id,
                PROPOSE_SYLLABUS_TOOL,
                OUTCOME_MARKER,
                SyllabusProposal,
            )
            if isinstance(proposal, Refused):
                return proposal
            runtime.applying_proposal = True
            try:
                if not apply:
                    item = OutcomeItem(id="syllabus", status="dismissed")
                else:
                    result = await self.syllabus_service.apply_proposal(
                        proposal.folder_id, proposal
                    )
                    if isinstance(result, Refused):
                        if result.reason.get("stale"):
                            item = OutcomeItem(
                                id="syllabus",
                                status="stale",
                                current=str(
                                    result.reason.get(
                                        "error",
                                        "Syllabus changed since this proposal was created.",
                                    )
                                ),
                            )
                        else:
                            item = OutcomeItem(
                                id="syllabus",
                                status="failed",
                                error=str(result.reason.get("error", "Apply failed.")),
                            )
                    else:
                        item = OutcomeItem(id="syllabus", status="applied")
                outcome = ProposalOutcome(tool_call_id=tool_call_id, items=[item])
                marker = outcome_marker(
                    session_id,
                    outcome,
                    OUTCOME_MARKER,
                    outcome_text(proposal, item),
                )
                await self.entries_store.append(session_id, [marker])
            finally:
                runtime.applying_proposal = False
        self.notifications.publish(
            Notification(type="chats-changed", session_id=session_id)
        )
        return outcome


def outcome_text(proposal: SyllabusProposal, item: OutcomeItem) -> str:
    verb = "applied" if item.status == "applied" else item.status
    detail = f": {item.error}" if item.error else ""
    return (
        f"[Syllabus proposal outcome] {proposal.title} ({proposal.folder_name}): "
        f"{verb}{detail}"
    )
