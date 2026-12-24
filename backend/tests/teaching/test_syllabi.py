import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from backend.tests.session.test_turns import completed, turn_service_context
from verstehen.app import create_app
from verstehen.config import Settings as LaunchSettings
from verstehen.providers.accounts import Account
from verstehen.providers.resolve import ResolvedModel
from verstehen.session.results import Refused
from verstehen.session.syllabi import (
    MARK_SYLLABUS_BLOCK_DONE_TOOL,
    SyllabusLaunchInput,
    SyllabusLaunchResult,
    SyllabusService,
    linked_syllabus_block,
)
from verstehen.session.turns import TurnInput, TurnState
from verstehen.store.database import open_database
from verstehen.store.entries import MarkerEntry, ToolResultEntry
from verstehen.store.graph import (
    GraphNode,
    GraphStore,
    ProvenancePoint,
    SourceFolder,
    SourcePlacement,
)
from verstehen.store.migrate import migrate
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import ModelPick, ModelSlots, Settings, SettingsStore
from verstehen.store.syllabi import (
    FolderSyllabus,
    ProposedSyllabusBlock,
    SyllabiStore,
    SyllabusBlock,
    merge_syllabus_proposal,
)
from verstehen.store.sync import SyncStore
from verstehen.teaching.chat.syllabus_tools import (
    build_syllabus_proposal,
    syllabus_chat_tools,
)


def _sample_blocks() -> list[SyllabusBlock]:
    return [
        SyllabusBlock(
            id="b1",
            title="Block 1: DWH Architecture",
            sources="dwh Ch.1",
            priority="high",
            target_date="2026-07-01",
            notes="Focus on star vs snowflake.",
            objectives=["Compare OLTP and OLAP", "Design a star schema"],
        ),
        SyllabusBlock(
            id="b2",
            title="Block 2: ETL Pipelines",
            sources="dwh Ch.2",
            priority="medium",
            objectives=["Explain slowly changing dimensions"],
            optional=True,
            depends_on=["b1"],
        ),
    ]


@asynccontextmanager
async def _seed_folder_app(tmp_path: Path):
    app = create_app(LaunchSettings(tmp_path, token="test-token"))
    async with app.router.lifespan_context(app):
        graph = GraphStore(app.state.database)
        sessions = SessionsStore(app.state.database)
        async with graph.transaction() as ledger:
            ledger.organization.folders.append(
                SourceFolder(
                    id="f_dwh",
                    name="Data Warehousing",
                    parent_id=None,
                    created_at="2026-01-01T00:00:00+00:00",
                )
            )
            ledger.organization.folders.append(
                SourceFolder(
                    id="f_other",
                    name="Other",
                    parent_id=None,
                    created_at="2026-01-01T00:00:00+00:00",
                )
            )
        yield app, graph, sessions


def _headers() -> dict[str, str]:
    return {"host": "localhost", "x-verstehen-token": "test-token"}


def test_dag_validation_rejects_duplicates_unknown_deps_self_dep_cycles_and_bad_dates():
    with pytest.raises(ValidationError, match="Duplicate block ID"):
        FolderSyllabus(
            title="Course",
            blocks=[
                SyllabusBlock(id="b1", title="One"),
                SyllabusBlock(id="b1", title="Two"),
            ],
        )
    with pytest.raises(ValidationError, match="unknown block ID"):
        FolderSyllabus(
            title="Course",
            blocks=[SyllabusBlock(id="b1", title="One", depends_on=["missing"])],
        )
    with pytest.raises(ValidationError, match="cannot depend on itself"):
        FolderSyllabus(
            title="Course",
            blocks=[SyllabusBlock(id="b1", title="One", depends_on=["b1"])],
        )
    with pytest.raises(ValidationError, match="dependency cycle"):
        FolderSyllabus(
            title="Course",
            blocks=[
                SyllabusBlock(id="b1", title="One", depends_on=["b3"]),
                SyllabusBlock(id="b2", title="Two", depends_on=["b1"]),
                SyllabusBlock(id="b3", title="Three", depends_on=["b2"]),
            ],
        )
    with pytest.raises(ValidationError, match="YYYY-MM-DD"):
        FolderSyllabus(title="Course", exam_date="15/07/2026", blocks=[])
    with pytest.raises(ValidationError, match="Invalid calendar date"):
        SyllabusBlock(id="b1", title="One", target_date="2026-02-30")


def test_merge_proposal_preserves_status_and_links_for_matching_ids():
    existing = FolderSyllabus(
        title="Old Title",
        blocks=[
            SyllabusBlock(
                id="b1",
                title="Old B1",
                status="in_progress",
                session_ids=["s1"],
                concept_ids=["c1"],
            ),
            SyllabusBlock(id="b_old", title="Removed", status="done"),
        ],
    )
    merged = merge_syllabus_proposal(
        existing,
        title="New Title",
        description="Updated plan",
        exam_date="2026-07-15",
        blocks=[
            ProposedSyllabusBlock(id="b1", title="New B1", sources="Ch.1"),
            ProposedSyllabusBlock(id="b2", title="Added B2", depends_on=["b1"]),
        ],
    )
    assert merged.title == "New Title"
    assert merged.exam_date == "2026-07-15"
    assert [b.id for b in merged.blocks] == ["b1", "b2"]
    assert merged.blocks[0].title == "New B1"
    assert merged.blocks[0].sources == "Ch.1"
    assert merged.blocks[0].status == "in_progress"
    assert merged.blocks[0].session_ids == ["s1"]
    assert merged.blocks[0].concept_ids == ["c1"]
    assert merged.blocks[1].status == "not_started"
    assert merged.blocks[1].session_ids == []
    assert merged.blocks[1].concept_ids == []


def test_crud_api_derived_concepts_and_folder_session_cleanup(tmp_path: Path):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, graph, sessions):
            s_linked = await sessions.create("DWH Intro", kind="teach")
            async with graph.transaction() as ledger:
                ledger.nodes.extend(
                    [
                        GraphNode(
                            id="c_manual",
                            name="OLAP",
                            statement="Online analytical processing",
                            provenance=[ProvenancePoint(session_id=s_linked.id)],
                        ),
                        GraphNode(
                            id="c_derived",
                            name="Star Schema",
                            statement="Fact table with dimension tables",
                            provenance=[ProvenancePoint(session_id=s_linked.id)],
                        ),
                        GraphNode(
                            id="c_outside",
                            name="Normalization",
                            statement="Third normal form",
                        ),
                    ]
                )
                ledger.organization.placements[s_linked.id] = SourcePlacement(
                    folder_id="f_dwh"
                )

            client = TestClient(app)
            assert (
                client.get(
                    "/api/folders/missing/syllabus", headers=_headers()
                ).status_code
                == 404
            )
            assert (
                client.get("/api/folders/f_dwh/syllabus", headers=_headers()).json()
                is None
            )
            assert client.get("/api/syllabi", headers=_headers()).json() == {
                "folder_ids": []
            }

            bad = client.put(
                "/api/folders/f_dwh/syllabus",
                headers=_headers(),
                json={
                    "title": "Bad DAG",
                    "blocks": [
                        {"id": "a", "title": "A", "depends_on": ["b"]},
                        {"id": "b", "title": "B", "depends_on": ["a"]},
                    ],
                },
            )
            assert bad.status_code == 400

            saved = client.put(
                "/api/folders/f_dwh/syllabus",
                headers=_headers(),
                json={
                    "title": "DWH Study Map",
                    "exam_date": "2026-07-15",
                    "blocks": [b.model_dump() for b in _sample_blocks()],
                },
            )
            assert saved.status_code == 200
            assert client.get("/api/syllabi", headers=_headers()).json() == {
                "folder_ids": ["f_dwh"]
            }

            patched = client.patch(
                "/api/folders/f_dwh/syllabus/blocks/b1",
                headers=_headers(),
                json={
                    "status": "in_progress",
                    "link_session_id": s_linked.id,
                    "link_concept_id": "c_manual",
                },
            )
            assert patched.status_code == 200
            b1 = patched.json()["blocks"][0]
            assert b1["status"] == "in_progress"
            assert b1["derived_concept_ids"] == ["c_derived"]
            assert [(c["id"], c["source"]) for c in b1["resolved_concepts"]] == [
                ("c_manual", "manual"),
                ("c_derived", "session"),
            ]
            assert b1["resolved_sessions"][0]["id"] == s_linked.id

            # Deleting a session prunes its ID from syllabus blocks in the same transaction.
            deleted = await app.state.session_service.delete(s_linked.id)
            assert deleted is None
            after_session_delete = client.get(
                "/api/folders/f_dwh/syllabus", headers=_headers()
            ).json()
            assert after_session_delete["blocks"][0]["session_ids"] == []
            assert after_session_delete["blocks"][0]["derived_concept_ids"] == []

            # Deleting a folder deletes its syllabus in the same transaction.
            async with graph.transaction() as ledger:
                ledger.organization.folders = [
                    f for f in ledger.organization.folders if f.id != "f_dwh"
                ]
            assert await SyllabiStore(app.state.database).get("f_dwh") is None
            assert client.get("/api/syllabi", headers=_headers()).json() == {
                "folder_ids": []
            }

    asyncio.run(scenario())


def test_launch_session_injects_brief_and_mark_done_tool(tmp_path: Path):
    async def scenario():
        seen: list[tuple[set[str], str]] = []
        called_done = False

        async def stream(messages, info: AgentInfo):
            nonlocal called_done
            tool_names = {tool.name for tool in info.function_tools}
            seen.append((tool_names, str(info.instructions)))
            if not called_done and MARK_SYLLABUS_BLOCK_DONE_TOOL in tool_names:
                called_done = True
                yield {
                    0: DeltaToolCall(name=MARK_SYLLABUS_BLOCK_DONE_TOOL, json_args="{}")
                }
            else:
                yield "Done!"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, _):
            store = SyllabiStore(service.entries_store.database)
            async with service.graph_store.transaction() as ledger:
                ledger.organization.folders.append(
                    SourceFolder(
                        id="f_dwh",
                        name="Data Warehousing",
                        parent_id=None,
                        created_at="2026-01-01T00:00:00+00:00",
                    )
                )
                ledger.nodes.append(
                    GraphNode(
                        id="c_olap",
                        name="OLAP",
                        statement="Analytical queries over multidimensional data",
                    )
                )
            syllabus = FolderSyllabus(
                title="DWH",
                blocks=[
                    SyllabusBlock(
                        id="b1",
                        title="DWH Architecture",
                        sources="dwh Ch.1",
                        objectives=["Explain OLAP"],
                        notes="Keep it concise.",
                        concept_ids=["c_olap"],
                    )
                ],
            )
            assert await store.save("f_dwh", syllabus)

            from verstehen.session.events import Notifications
            from verstehen.session.sessions import SessionService

            notifications = Notifications()
            session_service = SessionService(
                service.sessions_store,
                service.entries_store,
                service.runtimes,
                notifications,
                service.resolver_service,
                service.jobs_store,
                artifact_views_store=service.entries_store,  # type: ignore[arg-type]
                data_dir=tmp_path,
                extraction_service=service.extraction_service,
                graph_store=service.graph_store,
                images_lock=service.images_lock,
                syllabi_store=store,
            )
            syllabus_service = SyllabusService(
                store,
                service.graph_store,
                service.sessions_store,
                session_service,
                service.resolver_service,
                service.provider_policy,
                service.usage_store,
                notifications,
            )
            service.syllabus_service = syllabus_service
            service.notifications = notifications
            events = []

            async def collect():
                async for item in notifications.subscribe():
                    if item is not None:
                        events.append(item)

            watcher = asyncio.create_task(collect())
            await asyncio.sleep(0)

            try:
                launched = await syllabus_service.launch_block_session(
                    "f_dwh", "b1", SyllabusLaunchInput(kind="practice")
                )
                assert isinstance(launched, SyllabusLaunchResult)
                assert launched.syllabus.blocks[0].status == "in_progress"
                assert launched.session_id in launched.syllabus.blocks[0].session_ids

                entries = await service.entries_store.list(launched.session_id)
                link = linked_syllabus_block(entries)
                assert link is not None and (link.folder_id, link.block_id) == (
                    "f_dwh",
                    "b1",
                )
                marker = next(
                    e
                    for e in entries
                    if isinstance(e, MarkerEntry) and e.marker_type == "graph-context"
                )
                assert isinstance(marker.details, dict)
                props = marker.details["propositions"]
                assert isinstance(props, list) and isinstance(props[0], dict)
                assert props[0]["id"] == "c_olap"

                result = await service.start(
                    launched.session_id,
                    TurnInput(type="text", text=launched.opening_prompt),
                )
                assert isinstance(result, TurnState) and result.run is not None
                await completed(result.run)

                assert MARK_SYLLABUS_BLOCK_DONE_TOOL in seen[0][0]
                assert "DWH Architecture" in seen[0][1]
                assert "Explain OLAP" in seen[0][1]
                assert "Keep it concise." in seen[0][1]

                updated = await store.get("f_dwh")
                assert updated is not None and updated.blocks[0].status == "done"
                assert any(
                    e.type == "syllabus-changed" and e.folder_id == "f_dwh"
                    for e in events
                )

                # Teach launch with no linked concepts still attaches syllabus_block marker.
                await store.save(
                    "f_dwh",
                    FolderSyllabus(
                        title="DWH",
                        blocks=[SyllabusBlock(id="b2", title="Empty block")],
                    ),
                )
                teach_launch = await syllabus_service.launch_block_session(
                    "f_dwh", "b2", SyllabusLaunchInput(kind="teach", objective="Intro")
                )
                assert isinstance(teach_launch, SyllabusLaunchResult)
                teach_entries = await service.entries_store.list(
                    teach_launch.session_id
                )
                assert linked_syllabus_block(teach_entries) is not None
                assert "Intro" in teach_launch.opening_prompt

                # Unlinked session does NOT get mark_syllabus_block_done.
                seen.clear()
                plain = await service.sessions_store.create("Plain", kind="practice")
                plain_turn = await service.start(
                    plain.id, TurnInput(type="text", text="Hi")
                )
                assert isinstance(plain_turn, TurnState) and plain_turn.run is not None
                await completed(plain_turn.run)
                assert MARK_SYLLABUS_BLOCK_DONE_TOOL not in seen[0][0]
            finally:
                watcher.cancel()

    asyncio.run(scenario())


def test_coverage_check_with_function_model_and_staleness(tmp_path: Path):
    async def scenario():
        seen_prompts: list[str] = []

        def fake_coverage(messages, info: AgentInfo) -> ModelResponse:
            seen_prompts.append(str(messages))
            call = info.output_tools[0]
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        call.name,
                        {
                            "blocks": [
                                {
                                    "block_id": "b1",
                                    "status": "partial",
                                    "reason": "Covers OLAP but misses star schema.",
                                    "objectives": [
                                        {
                                            "objective": "Compare OLTP and OLAP",
                                            "status": "covered",
                                            "reason": "Covered by OLAP concept.",
                                        },
                                        {
                                            "objective": "Design a star schema",
                                            "status": "missing",
                                            "reason": "No star schema concept yet.",
                                        },
                                    ],
                                },
                                {
                                    "block_id": "b2",
                                    "status": "missing",
                                    "reason": "No ETL concepts extracted.",
                                    "objectives": [
                                        {
                                            "objective": "Explain slowly changing dimensions",
                                            "status": "missing",
                                            "reason": "No ETL concepts extracted.",
                                        }
                                    ],
                                },
                            ]
                        },
                    )
                ]
            )

        async with _seed_folder_app(tmp_path) as (app, graph, sessions):
            s_folder = await sessions.create("Folder Lesson", kind="teach")
            async with graph.transaction() as ledger:
                ledger.organization.placements[s_folder.id] = SourcePlacement(
                    folder_id="f_dwh"
                )
                ledger.nodes.extend(
                    [
                        GraphNode(
                            id="c1",
                            name="OLAP",
                            statement="Analytical processing",
                            provenance=[ProvenancePoint(session_id=s_folder.id)],
                        ),
                        GraphNode(
                            id="c2",
                            name="Manual Concept",
                            statement="Linked from outside the folder",
                        ),
                    ]
                )
            store = SyllabiStore(app.state.database)
            blocks = _sample_blocks()
            blocks[0].concept_ids = ["c2"]
            await store.save("f_dwh", FolderSyllabus(title="DWH", blocks=blocks))

            settings_store = SettingsStore(app.state.database)
            await settings_store.write(
                Settings(
                    models=ModelSlots(
                        strong=ModelPick(account="fake", model="m"),
                        cheap=ModelPick(account="fake", model="m-cheap"),
                    )
                )
            )
            fake_resolved = ResolvedModel(
                model=FunctionModel(function=fake_coverage),
                account=Account(id="fake", label="Fake", kind="fake", usable=True),
                pick=ModelPick(account="fake", model="m-cheap"),
                priced=False,
                context_limit=None,
            )
            app.state.syllabus_service.resolver_service.resolve = AsyncMock(
                return_value=fake_resolved
            )

            client = TestClient(app)
            resp = client.post(
                "/api/folders/f_dwh/syllabus/coverage", headers=_headers()
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["coverage_stale"] is False
            assert data["coverage"]["blocks"][0]["status"] == "partial"
            assert data["coverage"]["blocks"][0]["objectives"][1]["status"] == "missing"
            assert "OLAP" in seen_prompts[0]
            assert "Manual Concept" in seen_prompts[0]

            # Linking or unlinking a manual concept also makes coverage stale.
            client.patch(
                "/api/folders/f_dwh/syllabus/blocks/b1",
                headers=_headers(),
                json={"unlink_concept_id": "c2"},
            )
            after_unlink = client.get(
                "/api/folders/f_dwh/syllabus", headers=_headers()
            ).json()
            assert after_unlink["coverage_stale"] is True

            # Re-run coverage so it's fresh again, then edit syllabus structure.
            client.post("/api/folders/f_dwh/syllabus/coverage", headers=_headers())
            client.patch(
                "/api/folders/f_dwh/syllabus/blocks/b1",
                headers=_headers(),
                json={"title": "Block 1: Updated"},
            )
            refreshed = client.get(
                "/api/folders/f_dwh/syllabus", headers=_headers()
            ).json()
            assert refreshed["coverage_stale"] is True

    asyncio.run(scenario())


def test_chat_syllabus_tools_and_proposal_apply_dismiss(tmp_path: Path):
    app = create_app(LaunchSettings(tmp_path, token="test-token"))
    with TestClient(app, headers=_headers()) as client:
        assert client.portal is not None

        async def seed():
            graph = GraphStore(app.state.database)
            sessions = SessionsStore(app.state.database)
            store = SyllabiStore(app.state.database)
            async with graph.transaction() as ledger:
                ledger.organization.folders.extend(
                    [
                        SourceFolder(
                            id="f_dwh",
                            name="Data Warehousing",
                            parent_id=None,
                            created_at="2026-01-01T00:00:00+00:00",
                        ),
                        SourceFolder(
                            id="f_other",
                            name="Other",
                            parent_id=None,
                            created_at="2026-01-01T00:00:00+00:00",
                        ),
                    ]
                )
            await store.save(
                "f_dwh",
                FolderSyllabus(
                    title="DWH",
                    blocks=[
                        SyllabusBlock(
                            id="b1",
                            title="Old B1",
                            status="done",
                            concept_ids=["c_keep"],
                        ),
                        SyllabusBlock(id="b_drop", title="Drop me"),
                    ],
                ),
            )
            read_tool, propose_tool = syllabus_chat_tools(
                read_ledger=graph.read,
                read_syllabus=store.get,
                list_syllabus_folder_ids=store.list_folder_ids,
            )
            listed = json.loads(await read_tool.function())
            by_id = {f["id"]: f for f in listed["folders"]}
            assert by_id["f_dwh"]["has_syllabus"] is True
            assert by_id["f_other"]["has_syllabus"] is False

            loaded = json.loads(await read_tool.function(folder_id="f_dwh"))
            assert loaded["syllabus"]["title"] == "DWH"

            with pytest.raises(ToolFailed, match="dependency cycle"):
                await propose_tool.function(
                    folder_id="f_dwh",
                    title="Cycle",
                    blocks=[
                        ProposedSyllabusBlock(id="x", title="X", depends_on=["y"]),
                        ProposedSyllabusBlock(id="y", title="Y", depends_on=["x"]),
                    ],
                )

            proposal = build_syllabus_proposal(
                folder_id="f_dwh",
                folder_name="Data Warehousing",
                existing=await store.get("f_dwh"),
                title="DWH v2",
                description="Updated",
                exam_date="2026-07-20",
                blocks=[
                    ProposedSyllabusBlock(id="b1", title="New B1"),
                    ProposedSyllabusBlock(id="b2", title="Added B2", depends_on=["b1"]),
                ],
            )
            assert proposal.is_update is True
            assert proposal.added_ids == ["b2"]
            assert proposal.updated_ids == ["b1"]
            assert proposal.removed_ids == ["b_drop"]

            chat = await sessions.create("Plan chat", kind="chat")
            await app.state.turn_service.entries_store.append(
                chat.id,
                [
                    ToolResultEntry(
                        tool_call_id="call_apply",
                        tool_name="propose_syllabus",
                        text="Shown",
                        details=proposal.model_dump(mode="json"),
                    ),
                    ToolResultEntry(
                        tool_call_id="call_dismiss",
                        tool_name="propose_syllabus",
                        text="Shown",
                        details=proposal.model_dump(mode="json"),
                    ),
                ],
            )
            return chat.id

        chat_id = client.portal.call(seed)
        applied = client.post(
            f"/api/sessions/{chat_id}/syllabus-proposals/call_apply/apply"
        )
        assert applied.status_code == 200
        assert applied.json()["items"][0]["status"] == "applied"
        saved = client.portal.call(SyllabiStore(app.state.database).get, "f_dwh")
        assert saved is not None
        assert saved.title == "DWH v2"
        assert saved.blocks[0].status == "done"
        assert saved.blocks[0].concept_ids == ["c_keep"]
        assert [b.id for b in saved.blocks] == ["b1", "b2"]

        assert (
            client.post(
                f"/api/sessions/{chat_id}/syllabus-proposals/call_apply/apply"
            ).status_code
            == 409
        )
        dismissed = client.post(
            f"/api/sessions/{chat_id}/syllabus-proposals/call_dismiss/dismiss"
        )
        assert dismissed.status_code == 200
        assert dismissed.json()["items"][0]["status"] == "dismissed"

        # A proposal created before a syllabus edit returns stale instead of overwriting.
        async def add_stale_proposal():
            store = SyllabiStore(app.state.database)
            stale = build_syllabus_proposal(
                folder_id="f_dwh",
                folder_name="Data Warehousing",
                existing=await store.get("f_dwh"),
                title="Outdated v3",
                description=None,
                exam_date=None,
                blocks=[ProposedSyllabusBlock(id="b1", title="Old B1")],
            )
            await store.save(
                "f_dwh",
                FolderSyllabus(
                    title="DWH v2",
                    blocks=[
                        SyllabusBlock(id="b1", title="New B1"),
                        SyllabusBlock(id="b2", title="Added B2"),
                        SyllabusBlock(id="b3", title="Learner added B3"),
                    ],
                ),
            )
            await app.state.turn_service.entries_store.append(
                chat_id,
                [
                    ToolResultEntry(
                        tool_call_id="call_stale",
                        tool_name="propose_syllabus",
                        text="Shown",
                        details=stale.model_dump(mode="json"),
                    )
                ],
            )

        client.portal.call(add_stale_proposal)
        stale_resp = client.post(
            f"/api/sessions/{chat_id}/syllabus-proposals/call_stale/apply"
        )
        assert stale_resp.status_code == 200
        assert stale_resp.json()["items"][0]["status"] == "stale"
        after_stale = client.portal.call(SyllabiStore(app.state.database).get, "f_dwh")
        assert after_stale is not None
        assert [b.id for b in after_stale.blocks] == ["b1", "b2", "b3"]


def test_syllabus_sync_round_trip_and_folder_delete_tombstone(tmp_path: Path):
    async def scenario():
        async with (
            open_database(tmp_path / "a.db") as db_a,
            open_database(tmp_path / "b.db") as db_b,
        ):
            await migrate(db_a)
            await migrate(db_b)
            graph_a, store_a, sync_a = (
                GraphStore(db_a),
                SyllabiStore(db_a),
                SyncStore(db_a),
            )
            store_b, sync_b = SyllabiStore(db_b), SyncStore(db_b)

            async with graph_a.transaction() as ledger:
                ledger.organization.folders.append(
                    SourceFolder(
                        id="f_sync",
                        name="Synced Course",
                        parent_id=None,
                        created_at="2026-01-01T00:00:00+00:00",
                    )
                )
            syllabus = FolderSyllabus(title="Synced Course", blocks=_sample_blocks())
            assert await store_a.save("f_sync", syllabus)

            pending = await sync_a.list_pending_push()
            assert any(c.entity == "folder_syllabus" for c in pending)
            dev_a = await sync_a.device_id()
            await sync_b.apply_server_push(pending, origin_device_id=dev_a)
            pulled_b = await store_b.get("f_sync")
            assert pulled_b is not None
            assert pulled_b.title == "Synced Course"
            assert [b.id for b in pulled_b.blocks] == ["b1", "b2"]

            # Delete folder on A -> deletes syllabus and propagates to B.
            async with graph_a.transaction() as ledger:
                ledger.organization.folders = []
            changes_2, _, _ = await sync_a.list_changes_since(pending[-1].change_seq)
            _, _, _, summary = await sync_b.apply_server_push(
                changes_2, origin_device_id=dev_a
            )
            assert "f_sync" in summary.syllabi_changed
            assert await store_b.get("f_sync") is None

    asyncio.run(scenario())


def test_unlinked_session_loses_brief_and_mark_done_permission(tmp_path: Path):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, _graph, _sessions):
            store = SyllabiStore(app.state.database)
            syllabus_service = app.state.syllabus_service
            await store.save(
                "f_dwh", FolderSyllabus(title="DWH", blocks=_sample_blocks())
            )
            launched = await syllabus_service.launch_block_session(
                "f_dwh", "b1", SyllabusLaunchInput(kind="teach")
            )
            assert isinstance(launched, SyllabusLaunchResult)
            sid = launched.session_id
            assert (
                await syllabus_service.block_brief("f_dwh", "b1", session_id=sid)
                is not None
            )
            await syllabus_service.unlink_session("f_dwh", "b1", sid)
            assert (
                await syllabus_service.block_brief("f_dwh", "b1", session_id=sid)
                is None
            )
            refused = await syllabus_service.mark_block_done(
                "f_dwh", "b1", session_id=sid
            )
            assert isinstance(refused, Refused)
            assert refused.status == 409

    asyncio.run(scenario())


def test_sync_prunes_deleted_session_in_both_orders_and_replace_clears_syllabi(
    tmp_path: Path,
):
    from verstehen.store.replace import StoreContents, replace_contents

    async def scenario():
        async with (
            open_database(tmp_path / "a.db") as db_a,
            open_database(tmp_path / "b.db") as db_b,
        ):
            await migrate(db_a)
            await migrate(db_b)
            graph_a, sessions_a, store_a, sync_a = (
                GraphStore(db_a),
                SessionsStore(db_a),
                SyllabiStore(db_a),
                SyncStore(db_a),
            )
            store_b, sync_b = SyllabiStore(db_b), SyncStore(db_b)

            async with graph_a.transaction() as ledger:
                ledger.organization.folders.append(
                    SourceFolder(
                        id="f_s",
                        name="Course",
                        parent_id=None,
                        created_at="2026-01-01T00:00:00+00:00",
                    )
                )
            s1 = await sessions_a.create("S1", kind="teach")
            s2 = await sessions_a.create("S2", kind="teach")
            await store_a.save(
                "f_s",
                FolderSyllabus(
                    title="Course",
                    blocks=[
                        SyllabusBlock(id="b1", title="B1", session_ids=[s1.id, s2.id])
                    ],
                ),
            )
            dev_a = await sync_a.device_id()
            initial = await sync_a.list_pending_push()
            await sync_b.apply_server_push(initial, origin_device_id=dev_a)

            # Order 1: remote session delete arrives after syllabus -> prunes s1 on B.
            await sessions_a.delete(s1.id)
            del_changes, _, _ = await sync_a.list_changes_since(initial[-1].change_seq)
            only_session_del = [c for c in del_changes if c.entity == "session"]
            _, _, _, summary = await sync_b.apply_server_push(
                only_session_del, origin_device_id=dev_a
            )
            assert "f_s" in summary.syllabi_changed
            got_b = await store_b.get("f_s")
            assert got_b is not None
            assert got_b.blocks[0].session_ids == [s2.id]

            # Order 2: stale syllabus snapshot mentioning tombstoned s1 arrives later -> s1 stays stripped.
            await store_a.save(
                "f_s",
                FolderSyllabus(
                    title="Course v2",
                    blocks=[
                        SyllabusBlock(id="b1", title="B1", session_ids=[s1.id, s2.id])
                    ],
                ),
            )
            later, _, _ = await sync_a.list_changes_since(del_changes[-1].change_seq)
            await sync_b.apply_server_push(later, origin_device_id=dev_a)
            got_b2 = await store_b.get("f_s")
            assert got_b2 is not None
            assert got_b2.title == "Course v2"
            assert got_b2.blocks[0].session_ids == [s2.id]

            # Full data replacement clears folder_syllabi.
            await replace_contents(db_a, StoreContents())
            assert await store_a.get("f_s") is None

    asyncio.run(scenario())


def test_teaching_style_round_trip_proposal_fingerprint_and_preserve(tmp_path: Path):
    from verstehen.store.syllabi import syllabus_structure_fingerprint

    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, _graph, _sessions):
            store = SyllabiStore(app.state.database)
            client = TestClient(app, headers=_headers())

            # Default teaching_style is first_principles.
            saved = client.put(
                "/api/folders/f_dwh/syllabus",
                json={
                    "title": "DWH Exam Prep",
                    "teaching_style": "problem_first",
                    "blocks": [b.model_dump() for b in _sample_blocks()],
                },
            )
            assert saved.status_code == 200
            assert saved.json()["teaching_style"] == "problem_first"

            # Legacy JSON without teaching_style defaults cleanly to first_principles.
            legacy = FolderSyllabus.model_validate_json('{"title":"Old","blocks":[]}')
            assert legacy.teaching_style == "first_principles"

            # Update block preserves teaching_style.
            patched = client.patch(
                "/api/folders/f_dwh/syllabus/blocks/b1",
                json={"status": "in_progress"},
            )
            assert patched.status_code == 200
            assert patched.json()["teaching_style"] == "problem_first"

            # Fingerprint changes when teaching_style changes.
            current = await store.get("f_dwh")
            assert current is not None
            flipped = current.model_copy(update={"teaching_style": "first_principles"})
            assert syllabus_structure_fingerprint(
                current
            ) != syllabus_structure_fingerprint(flipped)

            # Proposal without teaching_style inherits existing style; explicit value overrides.
            inherited = build_syllabus_proposal(
                folder_id="f_dwh",
                folder_name="Data Warehousing",
                existing=current,
                title="DWH v2",
                description=None,
                exam_date=None,
                blocks=[ProposedSyllabusBlock(id="b1", title="Block 1")],
            )
            assert inherited.teaching_style == "problem_first"

            overridden = build_syllabus_proposal(
                folder_id="f_dwh",
                folder_name="Data Warehousing",
                existing=current,
                title="DWH v2",
                description=None,
                exam_date=None,
                teaching_style="first_principles",
                blocks=[ProposedSyllabusBlock(id="b1", title="Block 1")],
            )
            assert overridden.teaching_style == "first_principles"

            # merge_syllabus_proposal preserves existing style when omitted and overrides when passed.
            merged_keep = merge_syllabus_proposal(
                current,
                title="DWH v2",
                description=None,
                exam_date=None,
                blocks=[ProposedSyllabusBlock(id="b1", title="Block 1")],
            )
            assert merged_keep.teaching_style == "problem_first"

            merged_override = merge_syllabus_proposal(
                current,
                title="DWH v2",
                description=None,
                exam_date=None,
                teaching_style="first_principles",
                blocks=[ProposedSyllabusBlock(id="b1", title="Block 1")],
            )
            assert merged_override.teaching_style == "first_principles"

    asyncio.run(scenario())


def test_turn_instructions_uses_problem_first_only_for_linked_teach_sessions(
    tmp_path: Path,
):
    from verstehen.session.events import Notifications
    from verstehen.session.sessions import SessionService
    from verstehen.teaching.prompts import PROMPTS_DIR

    async def scenario():
        async with turn_service_context(tmp_path) as (service, _):
            store = SyllabiStore(service.entries_store.database)
            async with service.graph_store.transaction() as ledger:
                ledger.organization.folders.append(
                    SourceFolder(
                        id="f_opt",
                        name="Optics",
                        parent_id=None,
                        created_at="2026-01-01T00:00:00+00:00",
                    )
                )
            await store.save(
                "f_opt",
                FolderSyllabus(
                    title="Optics Exam Prep",
                    teaching_style="problem_first",
                    blocks=[
                        SyllabusBlock(
                            id="b1",
                            title="Thin Lenses",
                            sources="Ch.4 · Ex 3",
                            objectives=["Apply the thin lens equation"],
                        )
                    ],
                ),
            )
            notifications = Notifications()
            session_service = SessionService(
                service.sessions_store,
                service.entries_store,
                service.runtimes,
                notifications,
                service.resolver_service,
                service.jobs_store,
                artifact_views_store=service.entries_store,  # type: ignore[arg-type]
                data_dir=tmp_path,
                extraction_service=service.extraction_service,
                graph_store=service.graph_store,
                images_lock=service.images_lock,
                syllabi_store=store,
            )
            service.syllabus_service = SyllabusService(
                store,
                service.graph_store,
                service.sessions_store,
                session_service,
                service.resolver_service,
                service.provider_policy,
                service.usage_store,
                notifications,
            )
            launched = await service.syllabus_service.launch_block_session(
                "f_opt", "b1", SyllabusLaunchInput(kind="teach")
            )
            assert isinstance(launched, SyllabusLaunchResult)

            prober_prompt = await service.turn_instructions(
                launched.session_id, "prober"
            )
            teacher_prompt = await service.turn_instructions(
                launched.session_id, "teacher"
            )
            assert (
                PROMPTS_DIR / "prober/problem-first/10-probe-doctrine.md"
            ).read_text().strip() in prober_prompt
            assert (
                PROMPTS_DIR / "teacher/problem-first/05-method.md"
            ).read_text().strip() in teacher_prompt
            assert (
                PROMPTS_DIR / "teacher/problem-first/10-planning.md"
            ).read_text().strip() in teacher_prompt
            assert (
                PROMPTS_DIR / "teacher/problem-first/20-teaching.md"
            ).read_text().strip() in teacher_prompt
            assert "(mode: problem-first / exam prep)" in prober_prompt
            assert "(mode: problem-first / exam prep)" in teacher_prompt

            # Practice linked to the same block keeps standard practice instructions.
            prac = await service.syllabus_service.launch_block_session(
                "f_opt", "b1", SyllabusLaunchInput(kind="practice")
            )
            assert isinstance(prac, SyllabusLaunchResult)
            prac_prompt = await service.turn_instructions(prac.session_id, "practice")
            assert (
                PROMPTS_DIR / "teacher/problem-first/05-method.md"
            ).read_text().strip() not in prac_prompt
            assert "(mode: problem-first / exam prep)" not in prac_prompt

            # Problem-first handoff marker and plan_init description match exam-prep mode.
            from verstehen.session.turns import TurnState
            from verstehen.store.entries import Transcript
            from verstehen.teaching.handoff import (
                HANDOFF_TEXT,
                PROBLEM_FIRST_HANDOFF_TEXT,
            )
            from verstehen.teaching.plan.tool import (
                PLAN_DESCRIPTION,
                PROBLEM_FIRST_PLAN_DESCRIPTION,
                plan_tool,
            )

            assert (
                plan_tool(lambda _: None, teaching_style="problem_first").description
                == PROBLEM_FIRST_PLAN_DESCRIPTION
            )
            assert plan_tool(lambda _: None).description == PLAN_DESCRIPTION
            teach_session = await service.sessions_store.get(launched.session_id)
            teach_entries = await service.entries_store.list(launched.session_id)
            handoff_state = TurnState(
                session_id=launched.session_id,
                input=TurnInput(type="handoff"),
                runtime=service.runtimes.get(launched.session_id),
                session=teach_session,
                transcript=Transcript(entries=teach_entries),
            )
            assert (
                await service._probe_handoff_text(handoff_state)
                == PROBLEM_FIRST_HANDOFF_TEXT
            )

            # Unlinked teach session keeps default first-principles prompts and handoff.
            plain = await service.sessions_store.create("Plain Teach", kind="teach")
            plain_teacher = await service.turn_instructions(plain.id, "teacher")
            assert (
                PROMPTS_DIR / "teacher/05-method.md"
            ).read_text().strip() in plain_teacher
            assert (
                PROMPTS_DIR / "teacher/problem-first/05-method.md"
            ).read_text().strip() not in plain_teacher
            assert "problem-first / exam prep" not in plain_teacher
            plain_state = TurnState(
                session_id=plain.id,
                input=TurnInput(type="handoff"),
                runtime=service.runtimes.get(plain.id),
                session=plain,
                transcript=Transcript(),
            )
            assert await service._probe_handoff_text(plain_state) == HANDOFF_TEXT

    asyncio.run(scenario())
