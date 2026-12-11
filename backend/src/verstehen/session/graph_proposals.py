from collections.abc import Collection
from contextlib import nullcontext

from pydantic import ValidationError

from verstehen.graph.errors import GraphRefused
from verstehen.graph.extraction_service import ExtractionService
from verstehen.graph.proposals import GraphProposal, snapshot
from verstehen.graph.writing import AddChain, apply_change
from verstehen.session.events import Notification, Notifications
from verstehen.session.proposals import (
    OutcomeItem,
    ProposalOutcome,
    open_proposal,
    outcome_marker,
)
from verstehen.session.results import Refused
from verstehen.session.runtime import RuntimeRegistry
from verstehen.store.entries import EntriesStore
from verstehen.store.graph import GraphStore, read_session_ids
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
            saved = open_proposal(
                await self.sessions_store.get(session_id),
                await self.entries_store.list(session_id),
                runtime,
                tool_call_id,
                PROPOSE_GRAPH_TOOL,
                OUTCOME_MARKER,
            )
            if isinstance(saved, Refused):
                return saved
            try:
                proposal = GraphProposal.model_validate(saved.details)
            except ValidationError:
                return Refused(409, {"error": "This proposal can no longer be read"})
            known = {item.id for item in proposal.items}
            if item_ids is not None and (
                not item_ids or not known.issuperset(item_ids)
            ):
                return Refused(
                    400, {"error": "Tick at least one change from this proposal."}
                )
            runtime.applying_proposal = True
            try:
                # Guard is acquired before any outcome is recorded; extraction never races a write.
                with (
                    self.extraction_service.deleting_graph(
                        "Graph extraction is running. Try Apply again when it finishes."
                    )
                    if item_ids is not None
                    else nullcontext()
                ):
                    async with self.graph_store.transaction_with_connection() as (
                        connection,
                        ledger,
                    ):
                        if session_id not in await read_session_ids(connection):
                            return Refused(404, {"error": "Not found"})
                        baseline = ledger.model_copy(deep=True)
                        results: dict[str, OutcomeItem] = {}
                        selected = set(item_ids or [])
                        for item in proposal.items:
                            if item.id not in selected:
                                results[item.id] = OutcomeItem(
                                    id=item.id, status="dismissed"
                                )
                            elif item.snapshot != snapshot(
                                baseline, item.change, item.match_id
                            ):
                                results[item.id] = OutcomeItem(
                                    id=item.id,
                                    status="stale",
                                    current=snapshot(
                                        baseline, item.change, item.match_id
                                    ),
                                )
                        mapping: dict[str, str] = {}
                        ordered = sorted(
                            proposal.items, key=lambda i: isinstance(i.change, AddChain)
                        )
                        for item in ordered:
                            if item.id in results:
                                continue
                            if any(
                                results[d].status != "applied"
                                for d in item.dependencies
                            ):
                                results[item.id] = OutcomeItem(
                                    id=item.id,
                                    status="failed",
                                    error="Its required idea was not applied.",
                                )
                                continue
                            candidate = ledger.model_copy(deep=True)
                            try:
                                apply_change(
                                    candidate,
                                    item.change,
                                    session_id,
                                    mapping,
                                    item.match_id,
                                )
                            except (ValueError, StopIteration, KeyError) as error:
                                results[item.id] = OutcomeItem(
                                    id=item.id,
                                    status="failed",
                                    error=str(error) or "This target no longer exists.",
                                )
                            else:
                                ledger.nodes, ledger.chains, ledger.positions = (
                                    candidate.nodes,
                                    candidate.chains,
                                    candidate.positions,
                                )
                                results[item.id] = OutcomeItem(
                                    id=item.id, status="applied"
                                )
                        outcome = ProposalOutcome(
                            tool_call_id=tool_call_id,
                            items=[results[i.id] for i in proposal.items],
                        )
                        lines = [f"[Graph proposal outcome] {proposal.summary}"]
                        lines.extend(
                            f"- {item.id} ({item.preview.title}): {result.status}"
                            + (f": {result.error}" if result.error else "")
                            for item, result in zip(proposal.items, outcome.items)
                        )
                        marker = outcome_marker(
                            session_id, outcome, OUTCOME_MARKER, "\n".join(lines)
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
