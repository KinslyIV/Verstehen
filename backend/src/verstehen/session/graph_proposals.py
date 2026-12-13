from collections.abc import Collection
from contextlib import nullcontext

from verstehen.graph.errors import GraphRefused
from verstehen.graph.extraction_service import ExtractionService
from verstehen.graph.proposals import GraphProposal, snapshot
from verstehen.graph.writing import AddChain, apply_change, draft_ledger
from verstehen.session.events import Notification, Notifications
from verstehen.session.proposals import (
    OutcomeItem,
    ProposalOutcome,
    open_proposal,
    outcome_marker,
    selected_items,
)
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry
from verstehen.store.entries import EntriesStore
from verstehen.store.graph import GraphLedger, GraphStore, read_session_ids
from verstehen.store.sessions import SessionsStore

OUTCOME_MARKER = "graph-proposal-outcome"
PROPOSE_GRAPH_TOOL = "propose_graph_changes"


class GraphProposalService:
    """Settle a saved Chat graph proposal, with ledger writes and its marker committed together."""

    def __init__(
        self,
        sessions_store: SessionsStore,
        entries_store: EntriesStore,
        graph_store: GraphStore,
        runtimes: RuntimeRegistry,
        notifications: Notifications,
        extraction_service: ExtractionService,
    ):
        self.sessions_store = sessions_store
        self.entries_store = entries_store
        self.graph_store = graph_store
        self.runtimes = runtimes
        self.notifications = notifications
        self.extraction_service = extraction_service

    async def apply(
        self, session_id: str, tool_call_id: str, item_ids: Collection[str]
    ) -> ProposalOutcome | Refused:
        return await self.decide(session_id, tool_call_id, item_ids)

    async def dismiss(
        self, session_id: str, tool_call_id: str
    ) -> ProposalOutcome | Refused:
        return await self.decide(session_id, tool_call_id, None)

    async def decide(
        self, session_id: str, tool_call_id: str, item_ids: Collection[str] | None
    ) -> ProposalOutcome | Refused:
        runtime = self.runtimes.get(session_id)
        async with runtime.lock:
            proposal = open_proposal(
                await self.sessions_store.get(session_id),
                await self.entries_store.list(session_id),
                runtime,
                tool_call_id,
                PROPOSE_GRAPH_TOOL,
                OUTCOME_MARKER,
                GraphProposal,
            )
            if isinstance(proposal, Refused):
                return proposal
            selected = (
                set()
                if item_ids is None
                else selected_items(item_ids, (item.id for item in proposal.items))
            )
            if isinstance(selected, Refused):
                return selected
            runtime.applying_proposal = True
            try:
                with (
                    self.extraction_service.deleting_graph(
                        "Graph extraction is running. Try Apply again when it finishes."
                    )
                    if selected
                    else nullcontext()
                ):
                    async with self.graph_store.transaction_with_connection() as (
                        connection,
                        ledger,
                    ):
                        if session_id not in await read_session_ids(connection):
                            return Refused(404, {"error": "Not found"})
                        outcome = ProposalOutcome(
                            tool_call_id=tool_call_id,
                            items=apply_items(ledger, proposal, selected, session_id),
                        )
                        marker = outcome_marker(
                            session_id,
                            outcome,
                            OUTCOME_MARKER,
                            outcome_text(proposal, outcome),
                        )
                        await self.entries_store.append_in_transaction(
                            connection, session_id, [marker]
                        )
            except GraphRefused as error:
                return Refused(error.status, {"error": str(error)})
            finally:
                runtime.applying_proposal = False
        self.notifications.publish(
            Notification(type="chats-changed", session_id=session_id)
        )
        return outcome


def apply_items(
    ledger: GraphLedger, proposal: GraphProposal, selected: set[str], session_id: str
) -> list[OutcomeItem]:
    results: dict[str, OutcomeItem] = {}
    for item in proposal.items:
        if item.id not in selected:
            results[item.id] = OutcomeItem(id=item.id, status="dismissed")
            continue
        current = snapshot(ledger, item.change, item.match_id)
        if item.snapshot != current:
            results[item.id] = OutcomeItem(id=item.id, status="stale", current=current)

    mapping: dict[str, str] = {}
    for item in sorted(
        proposal.items, key=lambda item: isinstance(item.change, AddChain)
    ):
        if item.id in results:
            continue
        if any(
            results[dependency].status != "applied" for dependency in item.dependencies
        ):
            results[item.id] = OutcomeItem(
                id=item.id, status="failed", error="Its required idea was not applied."
            )
            continue
        candidate = draft_ledger(ledger)
        try:
            apply_change(candidate, item.change, session_id, mapping, item.match_id)
        except (ValueError, StopIteration, KeyError) as error:
            results[item.id] = OutcomeItem(
                id=item.id,
                status="failed",
                error=str(error) or "This target no longer exists.",
            )
        else:
            ledger.nodes = candidate.nodes
            ledger.chains = candidate.chains
            ledger.positions = candidate.positions
            results[item.id] = OutcomeItem(id=item.id, status="applied")
    return [results[item.id] for item in proposal.items]


def outcome_text(proposal: GraphProposal, outcome: ProposalOutcome) -> str:
    lines = [f"[Graph proposal outcome] {proposal.summary}"]
    lines.extend(
        f"- {item.id} ({item.preview.title}): {result.status}"
        + (f": {result.error}" if result.error else "")
        for item, result in zip(proposal.items, outcome.items)
    )
    return "\n".join(lines)
