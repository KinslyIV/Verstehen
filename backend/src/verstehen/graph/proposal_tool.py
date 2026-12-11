import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Annotated

from pydantic import Field
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.tools import ToolReturn

from verstehen.graph.auditor import prepare_auditor_review, review_tool
from verstehen.graph.extraction_service import (
    ExtractionService,
    RunningExtraction,
    format_extraction_error,
)
from verstehen.graph.merge import NotesFindings, Proposition
from verstehen.graph.prompts import AUDITOR_INSTRUCTIONS
from verstehen.graph.proposals import build_graph_proposal, validate_changes
from verstehen.graph.writing import AddIdea, GraphChange
from verstehen.teaching.tool_schema import TeachingToolSchema

AUDIT_WAIT_SECONDS = 30


@asynccontextmanager
async def audit_turn(lock: asyncio.Lock) -> AsyncGenerator[None]:
    """Hold the audit lock, but don't spend a tool call's whole time limit waiting for it."""
    try:
        async with asyncio.timeout(AUDIT_WAIT_SECONDS):
            await lock.acquire()
    except TimeoutError as error:
        raise ValueError(
            "A graph extraction is being checked. Try again in a minute."
        ) from error
    try:
        yield
    finally:
        lock.release()


def graph_proposal_tool(
    extraction_service: ExtractionService, session_id: str
) -> Tool[None]:
    """Offer a preview only; the foreground auditor records usage against this Chat session."""

    async def propose_graph_changes(
        items: Annotated[
            list[GraphChange],
            Field(
                min_length=1,
                description="Graph changes to review together; add_idea ids are local references used by add_chain.",
            ),
        ],
        summary: Annotated[
            str, Field(min_length=1, description="Why these changes help the learner.")
        ],
    ) -> ToolReturn[str]:
        if not summary.strip():
            raise ToolFailed("summary must be a non-empty string.")
        try:
            ledger = await extraction_service.graph_store.read()
            validate_changes(ledger, items)
            findings = NotesFindings(
                propositions=[
                    Proposition(
                        id=c.id, name=c.name, statement=c.statement, aliases=c.aliases
                    )
                    for c in items
                    if isinstance(c, AddIdea)
                ],
                chains=[],
            )
            matches: dict[str, str] = {}
            if findings.propositions:
                async with audit_turn(extraction_service.audit_lock):
                    prompt, tools = await prepare_auditor_review(
                        extraction_service.graph_store,
                        extraction_service.sessions_store,
                        findings,
                    )
                    run = RunningExtraction(
                        id=session_id,
                        session_id=session_id,
                        kind="chat",
                        title="Graph proposal duplicate check",
                        started_at=0,
                        phase="auditing",
                    )
                    verdicts = await extraction_service.call_stage(
                        run,
                        "auditor",
                        AUDITOR_INSTRUCTIONS,
                        prompt,
                        review_tool(),
                        "foreground",
                        tools,
                    )
                    matches = {link.id: link.link_to for link in verdicts.links}
            proposal = build_graph_proposal(ledger, items, summary.strip(), matches)
        except ValueError as error:
            raise ToolFailed(f"No graph proposal was created: {error}") from error
        except Exception as error:
            raise ToolFailed(
                f"No graph proposal was created: {format_extraction_error(error)}"
            ) from error
        return ToolReturn(
            "Graph proposal shown. Nothing has changed; only the learner's Apply writes changes. A later message reports each outcome.",
            metadata=proposal.model_dump(mode="json"),
        )

    return Tool(
        propose_graph_changes,
        schema_generator=TeachingToolSchema,
        description="Propose knowledge graph changes only when the learner asks or agrees. Read affected nodes first. This tool writes nothing; the learner reviews and ticks changes on a card, then clicks Apply. Add ideas/chains, edit idea name/statement, delete ideas/chains, or merge duplicates. Added ideas are audited for existing matches before the card appears; Apply makes no model calls.",
    )
