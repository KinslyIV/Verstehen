import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter
from pydantic_ai.exceptions import ToolFailed

from backend.tests.graph.test_extraction import pipeline, tool_response
from backend.tests.graph.test_writing import ledger as sample_ledger
from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.graph.proposal_tool import graph_proposal_tool
from verstehen.graph.proposals import build_graph_proposal
from verstehen.graph.writing import GraphChange
from verstehen.session.proposals import ProposalOutcome
from verstehen.store.entries import MarkerEntry, ToolResultEntry
from verstehen.store.graph import GraphStore
from verstehen.store.sessions import SessionsStore

CHANGES = TypeAdapter(list[GraphChange])


@asynccontextmanager
async def proposal_app(tmp_path: Path, changes: list[dict]):
    app = create_app(Settings(tmp_path))
    async with app.router.lifespan_context(app):
        sessions = SessionsStore(app.state.database)
        session = await sessions.create("Graph chat", kind="chat")
        graph = GraphStore(app.state.database)
        async with graph.transaction() as saved:
            sample = sample_ledger()
            saved.nodes, saved.chains = sample.nodes, sample.chains
        baseline = await graph.read()
        proposal = build_graph_proposal(
            baseline, CHANGES.validate_python(changes), "Review these ideas", {}
        )
        await app.state.turn_service.entries_store.append(
            session.id,
            [
                ToolResultEntry(
                    tool_call_id="proposal",
                    tool_name="propose_graph_changes",
                    text="Shown",
                    details=proposal.model_dump(mode="json"),
                )
            ],
        )
        yield app, session.id, graph


def test_apply_checks_all_snapshots_against_the_start_of_one_transaction(tmp_path):
    async def run():
        async with proposal_app(
            tmp_path,
            [
                {"kind": "edit_idea", "node_id": "n_a", "name": "Edited"},
                {"kind": "add_chain", "premises": ["n_a"], "conclusion": "n_c"},
            ],
        ) as (app, sid, graph):
            result = await app.state.graph_proposal_service.apply(
                sid, "proposal", ["item-1", "item-2"]
            )
            assert [i.status for i in result.items] == ["applied", "applied"]
            saved = await graph.read()
            assert saved.nodes[0].name == "Edited" and len(saved.chains) == 2
            entries = await app.state.turn_service.entries_store.list(sid)
            assert entries[-1].marker_type == "graph-proposal-outcome"
            assert (
                await app.state.graph_proposal_service.apply(
                    sid, "proposal", ["item-1"]
                )
            ).status == 409

    asyncio.run(run())


def test_stale_item_does_not_prevent_an_independent_item_from_applying(tmp_path):
    async def run():
        async with proposal_app(
            tmp_path,
            [
                {"kind": "edit_idea", "node_id": "n_a", "name": "Edited"},
                {"kind": "delete_idea", "node_id": "n_c"},
            ],
        ) as (app, sid, graph):
            async with graph.transaction() as saved:
                saved.nodes[0].statement = "Changed elsewhere"
            result = await app.state.graph_proposal_service.apply(
                sid, "proposal", ["item-1", "item-2"]
            )
            assert [i.status for i in result.items] == ["stale", "applied"]
            assert [n.id for n in (await graph.read()).nodes] == ["n_a", "n_b"]

    asyncio.run(run())


def test_extraction_running_refuses_apply_without_recording_an_outcome_and_allows_retry(
    tmp_path,
):
    async def run():
        async with proposal_app(
            tmp_path, [{"kind": "delete_idea", "node_id": "n_c"}]
        ) as (app, sid, graph):
            extraction = app.state.extraction_service
            pending = asyncio.create_task(asyncio.Event().wait())
            extraction.tasks["other"] = pending
            try:
                refused = await app.state.graph_proposal_service.apply(
                    sid, "proposal", ["item-1"]
                )
                assert refused.status == 409
                assert not any(
                    isinstance(e, MarkerEntry)
                    for e in await app.state.turn_service.entries_store.list(sid)
                )
                assert len((await graph.read()).nodes) == 3
            finally:
                extraction.tasks.clear()
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
            assert isinstance(
                await app.state.graph_proposal_service.apply(
                    sid, "proposal", ["item-1"]
                ),
                ProposalOutcome,
            )

    asyncio.run(run())


def test_missing_required_idea_fails_its_chain_and_dismisses_unticked_items(tmp_path):
    async def run():
        async with proposal_app(
            tmp_path,
            [
                {"kind": "add_chain", "premises": ["p1"], "conclusion": "n_c"},
                {"kind": "add_idea", "id": "p1", "name": "D", "statement": "Fourth"},
            ],
        ) as (app, sid, graph):
            result = await app.state.graph_proposal_service.apply(
                sid, "proposal", ["item-1"]
            )
            assert [i.status for i in result.items] == ["failed", "dismissed"]
            assert len((await graph.read()).nodes) == 3

    asyncio.run(run())


def test_session_deleted_before_transaction_prevents_graph_and_outcome_writes(
    tmp_path, monkeypatch
):
    async def run():
        async with proposal_app(
            tmp_path, [{"kind": "delete_idea", "node_id": "n_c"}]
        ) as (app, sid, graph):
            service = app.state.graph_proposal_service
            original = service.graph_store.transaction_with_connection

            @asynccontextmanager
            async def deleted_before_transaction():
                await service.sessions_store.delete(sid)
                async with original() as pair:
                    yield pair

            monkeypatch.setattr(
                service.graph_store,
                "transaction_with_connection",
                deleted_before_transaction,
            )
            assert (await service.apply(sid, "proposal", ["item-1"])).status == 404
            assert len((await graph.read()).nodes) == 3

    asyncio.run(run())


def test_dismiss_writes_only_the_outcome_marker(tmp_path):
    async def run():
        async with proposal_app(
            tmp_path, [{"kind": "delete_idea", "node_id": "n_c"}]
        ) as (app, sid, graph):
            before = await graph.read()
            result = await app.state.graph_proposal_service.dismiss(sid, "proposal")
            assert [i.status for i in result.items] == ["dismissed"]
            assert await graph.read() == before

    asyncio.run(run())


def test_duplicate_auditor_match_adds_wording_only_after_apply_and_records_chat_usage(
    tmp_path,
):
    async def respond(messages, info):
        assert "First" in str(messages)
        return tool_response(
            "submit_review", {"links": [{"id": "p1", "linkTo": "n_a"}]}
        )

    async def run():
        async with pipeline(tmp_path, respond) as extraction:
            session = await extraction.sessions_store.create("Chat", kind="chat")
            async with extraction.graph_store.transaction() as graph:
                graph.nodes = sample_ledger().nodes
            tool = graph_proposal_tool(extraction, session.id)
            reply = await tool.function(
                CHANGES.validate_python(
                    [
                        {
                            "kind": "add_idea",
                            "id": "p1",
                            "name": "Paraphrase",
                            "statement": "First in other words",
                        }
                    ]
                ),
                "Review",
            )
            assert (
                "Already in your graph as A"
                in reply.metadata["items"][0]["preview"]["match"]
            )
            assert len((await extraction.graph_store.read()).nodes) == 3
            from verstehen.graph.model import get_graph
            from verstehen.session.events import Notifications
            from verstehen.session.graph_proposals import GraphProposalService
            from verstehen.session.runtime import RuntimeRegistry

            await extraction.entries_store.append(
                session.id,
                [
                    ToolResultEntry(
                        tool_call_id="p",
                        tool_name="propose_graph_changes",
                        text="Shown",
                        details=reply.metadata,
                    )
                ],
            )
            service = GraphProposalService(
                extraction.sessions_store,
                extraction.entries_store,
                extraction.graph_store,
                RuntimeRegistry(),
                Notifications(),
                extraction,
            )
            result = await service.apply(session.id, "p", ["item-1"])
            assert isinstance(result, ProposalOutcome)
            assert result.items[0].status == "applied"
            nodes = get_graph(await extraction.graph_store.read()).nodes
            assert len(nodes) == 3 and "First in other words" in nodes[0].aliases

            async with extraction.usage_store.database.read() as connection:
                async with connection.execute(
                    "SELECT session_id, role FROM usage"
                ) as cursor:
                    assert [tuple(r) for r in await cursor.fetchall()] == [
                        (session.id, "auditor")
                    ]

    asyncio.run(run())


def test_auditor_failure_is_a_tool_failure_with_no_card(tmp_path):
    async def respond(messages, info):
        raise RuntimeError("auditor unavailable")

    async def run():
        async with pipeline(tmp_path, respond) as extraction:
            tool = graph_proposal_tool(extraction, "chat")
            with pytest.raises(ToolFailed, match="extraction model is unavailable"):
                await tool.function(
                    CHANGES.validate_python(
                        [
                            {
                                "kind": "add_idea",
                                "id": "p1",
                                "name": "Idea",
                                "statement": "True",
                            }
                        ]
                    ),
                    "Review",
                )
            assert not (await extraction.graph_store.read()).nodes

    asyncio.run(run())


def test_a_busy_auditor_refuses_the_proposal_instead_of_waiting_out_the_tool_limit(
    tmp_path, monkeypatch
):
    monkeypatch.setattr("verstehen.graph.proposal_tool.AUDIT_WAIT_SECONDS", 0.01)

    async def respond(messages, info):
        raise AssertionError("the auditor must not run")

    async def run():
        async with pipeline(tmp_path, respond) as extraction:
            tool = graph_proposal_tool(extraction, "chat")
            change = {"kind": "add_idea", "id": "p1", "name": "A", "statement": "B"}
            async with extraction.audit_lock:
                with pytest.raises(ToolFailed, match="Try again in a minute"):
                    await tool.function(CHANGES.validate_python([change]), "Review")

    asyncio.run(run())


def test_graph_proposal_routes_map_refusals_and_success(tmp_path):
    app = create_app(Settings(tmp_path))
    with TestClient(app, headers={"host": "localhost"}) as client:

        async def seed():
            session = await app.state.turn_service.sessions_store.create(
                "Chat", kind="chat"
            )
            proposal = build_graph_proposal(
                await app.state.extraction_service.graph_store.read(),
                CHANGES.validate_python(
                    [
                        {
                            "kind": "add_idea",
                            "id": "p1",
                            "name": "A",
                            "statement": "First",
                        }
                    ]
                ),
                "Add",
                {},
            )
            await app.state.turn_service.entries_store.append(
                session.id,
                [
                    ToolResultEntry(
                        tool_call_id="p",
                        tool_name="propose_graph_changes",
                        text="Shown",
                        details=proposal.model_dump(mode="json"),
                    )
                ],
            )
            return session.id

        assert client.portal is not None
        sid = client.portal.call(seed)
        path = f"/api/sessions/{sid}/graph-proposals/p"
        assert client.post(path + "/apply", json={"item_ids": []}).status_code == 400
        assert (
            client.post(path + "/apply", json={"item_ids": ["item-1"]}).json()["items"][
                0
            ]["status"]
            == "applied"
        )
        assert client.post(path + "/dismiss").status_code == 409


def test_changed_reasoning_makes_a_chain_addition_stale_before_any_write(tmp_path):
    from verstehen.store.graph import GraphChain

    async def run():
        async with proposal_app(
            tmp_path, [{"kind": "add_chain", "premises": ["n_a"], "conclusion": "n_c"}]
        ) as (app, sid, graph):
            async with graph.transaction() as saved:
                saved.chains.append(
                    GraphChain(id="arg_elsewhere", premises=["n_a"], conclusion="n_c")
                )
            result = await app.state.graph_proposal_service.apply(
                sid, "proposal", ["item-1"]
            )
            assert result.items[0].status == "stale"

    asyncio.run(run())
