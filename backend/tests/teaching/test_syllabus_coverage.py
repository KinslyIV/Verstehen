import asyncio
import json
import logging
import re
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from backend.tests.teaching.test_syllabi import _seed_folder_app
from verstehen.providers.accounts import Account
from verstehen.providers.fake import script_role
from verstehen.providers.resolve import ResolutionError, ResolvedModel
from verstehen.session.results import Refused
from verstehen.session.syllabi import (
    MARK_SYLLABUS_BLOCK_DONE_TOOL,
    SyllabusBlockPatch,
    SyllabusLaunchInput,
    SyllabusLaunchResult,
    stale_coverage_ids,
)
from verstehen.session.turns import TurnInput, TurnState
from verstehen.store import entries
from verstehen.store.database import open_database
from verstehen.store.graph import GraphNode
from verstehen.store.migrate import migrate
from verstehen.store.settings import ModelPick
from verstehen.store.syllabi import (
    BlockCoverage,
    CoverageReport,
    FolderSyllabus,
    SyllabiStore,
    SyllabusBlock,
)
from verstehen.store.sync import SyncStore

FOLDER = "f_dwh"


def _syllabus():
    return FolderSyllabus(
        title="Data Warehousing",
        blocks=[
            SyllabusBlock(id="base", title="Base"),
            SyllabusBlock(id="direct", title="Direct", depends_on=["base"]),
            SyllabusBlock(
                id="target",
                title="Target",
                depends_on=["direct"],
                objectives=["Learn data placement"],
            ),
            SyllabusBlock(id="other", title="Other", concept_ids=["unrelated"]),
        ],
    )


def _requested_ids(messages):
    prompt = next(
        part.content
        for message in messages
        for part in message.parts
        if isinstance(part, UserPromptPart)
    )
    assert isinstance(prompt, str)
    _, _, blocks = prompt.partition("Blocks to assess:")
    return re.findall(r"^- \[([^\]]+)\]", blocks, flags=re.MULTILINE)


def _response(info, block_ids, reason="Checked"):
    return ModelResponse(
        parts=[
            ToolCallPart(
                info.output_tools[0].name,
                {
                    "blocks": [
                        {
                            "block_id": block_id,
                            "status": "covered",
                            "reason": reason,
                            "objectives": [
                                {
                                    "number": 1,
                                    "status": "missing",
                                    "reason": "No placement evidence",
                                }
                            ]
                            if block_id == "target"
                            else [],
                        }
                        for block_id in block_ids
                    ]
                },
            )
        ]
    )


def _resolved(model, account="fake"):
    return ResolvedModel(
        model=model,
        account=Account(id=account, label="Fake", kind="fake", usable=True),
        pick=ModelPick(account="fake", model="m-cheap"),
        priced=False,
        context_limit=None,
    )


def _install_model(service, function):
    service.resolver_service.resolve = AsyncMock(
        return_value=_resolved(FunctionModel(function=function))
    )


def _streaming(respond):
    async def stream(messages, info):
        for i, part in enumerate((await respond(messages, info)).parts):
            if isinstance(part, ToolCallPart):
                yield {
                    i: DeltaToolCall(
                        name=part.tool_name,
                        json_args=json.dumps(part.args),
                        tool_call_id=part.tool_call_id,
                    )
                }
            else:
                yield part.content

    return FunctionModel(respond, stream_function=stream)


def _prompt_of(messages):
    return next(
        str(part.content)
        for message in messages
        for part in message.parts
        if isinstance(part, UserPromptPart)
    )


def _extraction_response():
    if script_role.get() == "auditor":
        return ModelResponse(parts=[ToolCallPart("submit_review", {"links": []})])
    proposition = {
        "id": "p1",
        "name": "Data placement",
        "statement": "Placement decides where data lives.",
        "messageId": "prose",
    }
    return ModelResponse(
        parts=[
            ToolCallPart(
                "submit_findings", {"propositions": [proposition], "chains": []}
            )
        ]
    )


def _one_block(**fields):
    return FolderSyllabus(
        title="Data Warehousing",
        blocks=[
            SyllabusBlock(
                id="target",
                title="Target",
                objectives=["Learn data placement"],
                **fields,
            )
        ],
    )


async def _seed_lesson(app):
    """A Teaching session past probing, with teacher prose the graph does not hold yet."""
    turns = app.state.turn_service
    lesson = await turns.sessions_store.create("Lesson")
    await turns.entries_store.append(
        lesson.id,
        [
            entries.AssistantEntry(
                parts=[
                    entries.ToolCallPart(
                        tool_name="probe_done", tool_call_id="probed", arguments={}
                    )
                ]
            ),
            entries.ToolResultEntry(
                tool_call_id="probed", tool_name="probe_done", text="ok"
            ),
            entries.AssistantEntry(
                entry_id="prose",
                parts=[entries.TextPart(text="Data placement picks a location.")],
            ),
        ],
    )
    return lesson


async def _refreshed(service):
    await asyncio.wait_for(asyncio.gather(*service.refreshes), 5)


def _assessments(requests):
    """A sync coverage model that records each prompt it was asked to assess."""

    def assess(messages, info):
        requests.append(_prompt_of(messages))
        return _response(info, _requested_ids(messages))

    return assess


def test_launch_checks_only_stale_current_and_direct_prerequisites(tmp_path: Path):
    async def scenario():
        calls = []

        def assess(messages, info):
            requested = _requested_ids(messages)
            calls.append(requested)
            return _response(info, requested)

        async with _seed_folder_app(tmp_path) as (app, graph, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            _install_model(service, assess)
            await store.save(FOLDER, _syllabus())

            await service.get(FOLDER)
            assert calls == []
            result = await service.launch_block_session(
                FOLDER, "target", SyllabusLaunchInput(kind="practice")
            )
            assert isinstance(result, SyllabusLaunchResult)
            assert result.coverage_warning is None
            assert calls == [["direct", "target"]]
            assert result.syllabus.coverage is not None
            assert {item.block_id for item in result.syllabus.coverage.blocks} == {
                "direct",
                "target",
            }
            assert not result.syllabus.coverage_stale

            objective = SyllabusLaunchInput(objective="Learn data placement")
            async with graph.transaction() as ledger:
                ledger.nodes.append(
                    GraphNode(id="unrelated", name="Other evidence", statement="A fact")
                )
            await service.launch_block_session(FOLDER, "target", objective)
            assert calls == [["direct", "target"]]

            current = await store.get(FOLDER)
            assert current is not None
            current.blocks[1].title = "Renamed prerequisite"
            await store.save(FOLDER, current)
            await service.session_service.get(result.session_id)
            assert calls == [["direct", "target"]]
            await service.launch_block_session(FOLDER, "target", SyllabusLaunchInput())
            assert calls == [["direct", "target"]]
            await service.launch_block_session(FOLDER, "target", objective)
            assert calls[-1] == ["direct"]

            result = await service.check_coverage(FOLDER)
            assert not isinstance(result, Refused)
            assert not result.coverage_stale
            assert calls[-1] == ["base", "direct", "target", "other"]

    asyncio.run(scenario())


def test_launch_warns_and_merges_partial_coverage_without_losing_legacy_entries(
    tmp_path: Path,
):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, graph, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            syllabus = _syllabus()
            syllabus.blocks[1].objectives = ["Explain direct storage"]
            old_reports = [
                BlockCoverage(block_id=key, status="partial", reason="Legacy")
                for key in ("direct", "other")
            ]
            syllabus.coverage = CoverageReport(
                checked_at="2026-01-01", fingerprint="legacy", blocks=old_reports
            )
            await store.save(FOLDER, syllabus)

            def assess(messages, info):
                assert _requested_ids(messages) == ["direct", "target"]
                return _response(info, ["direct", "target", "other"], reason="New")

            _install_model(service, assess)
            result = await service.launch_block_session(
                FOLDER, "target", SyllabusLaunchInput()
            )
            assert isinstance(result, SyllabusLaunchResult)
            assert result.coverage_warning == (
                "Coverage could not be checked. Try Check coverage again."
            )
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage is not None
            assert saved.coverage.blocks[::2] == old_reports
            assert saved.coverage.blocks[1].reason == "New"
            assert saved.coverage.blocks[1].objectives[0].status == "missing"
            assert stale_coverage_ids(FOLDER, saved, await graph.read()) == {
                "direct",
                "other",
            }

            def fail(messages, info):
                assert _requested_ids(messages) == ["direct"]
                raise RuntimeError("Model unavailable")

            _install_model(service, fail)
            result = await service.launch_block_session(
                FOLDER, "target", SyllabusLaunchInput(objective="Learn data placement")
            )
            assert isinstance(result, SyllabusLaunchResult)
            assert result.coverage_warning == (
                "Coverage could not be checked. Try Check coverage again."
            )
            assert result.syllabus.coverage == saved.coverage

            async with open_database(tmp_path / "peer.sqlite3") as peer:
                await migrate(peer)
                origin = SyncStore(app.state.database)
                await SyncStore(peer).apply_server_push(
                    await origin.list_pending_push(),
                    origin_device_id=await origin.device_id(),
                )
                synced = await SyllabiStore(peer).get(FOLDER)
                assert synced is not None and synced.coverage == saved.coverage

    asyncio.run(scenario())


def test_automatic_coverage_requires_background_admission(tmp_path: Path):
    async def scenario():
        calls = []

        def assess(messages, info):
            requested = _requested_ids(messages)
            calls.append(requested)
            return _response(info, requested)

        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            _install_model(service, assess)
            admit = AsyncMock(
                side_effect=lambda purpose, account: purpose == "foreground"
            )
            service.provider_policy.admit = admit
            await store.save(FOLDER, _syllabus())

            launched = await service.launch_block_session(
                FOLDER, "target", SyllabusLaunchInput()
            )
            assert isinstance(launched, SyllabusLaunchResult)
            assert launched.coverage_warning
            assert launched.syllabus.coverage is None
            assert calls == []

            checked = await service.check_coverage(FOLDER)
            assert not isinstance(checked, Refused)
            assert calls == [["base", "direct", "target", "other"]]
            assert [call.args[0] for call in admit.await_args_list] == [
                "background",
                "foreground",
            ]

    asyncio.run(scenario())


def test_coverage_save_rechecks_inputs_but_ignores_unrelated_graph_revision(
    tmp_path: Path,
):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, graph, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            await store.save(FOLDER, _syllabus())

            async def assess(messages, info):
                async with graph.transaction() as ledger:
                    ledger.nodes.append(
                        GraphNode(
                            id="outside", name="Outside", statement="Unlinked evidence"
                        )
                    )
                return _response(info, _requested_ids(messages))

            _install_model(service, assess)
            first = await service.check_coverage(FOLDER)
            assert not isinstance(first, Refused)
            assert not first.coverage_stale

            async def assess_after_edit(messages, info):
                current = await store.get(FOLDER)
                assert current is not None
                current.blocks[2].objectives = ["Edited while model was running"]
                await store.save(FOLDER, current)
                return _response(info, _requested_ids(messages), reason="Invalidated")

            _install_model(service, assess_after_edit)
            result = await service.check_coverage(FOLDER)
            assert isinstance(result, Refused)
            assert result.status == 409
            assert service.resolver_service.resolve.await_count == 1
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage == first.coverage
            assert stale_coverage_ids(FOLDER, saved, await graph.read()) == {"target"}

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["add_prerequisite", "rename_target"])
@pytest.mark.parametrize("changes", [1, 2])
def test_launch_retries_once_when_scope_changes_during_assessment(
    tmp_path: Path, change: str, changes: int
):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            await store.save(FOLDER, _syllabus())
            _install_model(
                service,
                lambda messages, info: _response(info, _requested_ids(messages)),
            )
            await service.launch_block_session(FOLDER, "target", SyllabusLaunchInput())
            current = await store.get(FOLDER)
            assert current is not None
            current.blocks[1].title = "Updated prerequisite"
            await store.save(FOLDER, current)
            attempts = []

            async def edit_scope(messages, info):
                attempts.append(_requested_ids(messages))
                if len(attempts) <= changes:
                    current = await store.get(FOLDER)
                    assert current is not None
                    if change == "add_prerequisite":
                        added = "other" if len(attempts) == 1 else "base"
                        current.blocks[2].depends_on.append(added)
                    else:
                        current.blocks[2].title = f"Renamed {len(attempts)}"
                    await store.save(FOLDER, current)
                return _response(info, _requested_ids(messages))

            _install_model(service, edit_scope)
            result = await service.launch_block_session(
                FOLDER, "target", SyllabusLaunchInput(objective="Learn data placement")
            )
            assert isinstance(result, SyllabusLaunchResult)
            assert len(attempts) == 2
            assert bool(result.coverage_warning) == (changes == 2)

    asyncio.run(scenario())


def test_manual_assessment_detects_new_blocks_before_saving(tmp_path: Path):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            syllabus = _syllabus()
            await store.save(FOLDER, syllabus)

            async def add_block(messages, info):
                syllabus.blocks.append(SyllabusBlock(id="new", title="New topic"))
                await store.save(FOLDER, syllabus)
                return _response(info, _requested_ids(messages))

            _install_model(service, add_block)
            result = await service.check_coverage(FOLDER)
            assert isinstance(result, Refused) and result.status == 409
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage is None

    asyncio.run(scenario())


def test_manual_check_explains_which_account_needs_sign_in(tmp_path: Path):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            await SyllabiStore(app.state.database).save(FOLDER, _syllabus())
            error = ResolutionError("Sign in to the Cheap account.")
            service.resolver_service.resolve = AsyncMock(side_effect=error)
            manual = await service.check_coverage(FOLDER)
            assert isinstance(manual, Refused) and manual.reason == error.envelope()

    asyncio.run(scenario())


def test_objectives_are_matched_by_number_and_saved_under_their_original_texts(
    tmp_path: Path,
):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            syllabus = _one_block()
            syllabus.blocks[0].objectives = ["Learn data placement", "Compare models"]
            await store.save(FOLDER, syllabus)

            def assess(messages, info):
                prompt = _prompt_of(messages)
                assert "  Objective 1: Learn data placement" in prompt
                assert "  Objective 2: Compare models" in prompt
                objectives = [
                    {"number": 2, "status": "partial", "reason": "Second"},
                    {"number": 1, "status": "covered", "reason": "First"},
                ]
                block = {"block_id": "target", "status": "partial", "reason": "Some"}
                return ModelResponse(
                    parts=[
                        ToolCallPart(
                            info.output_tools[0].name,
                            {"blocks": [{**block, "objectives": objectives}]},
                        )
                    ]
                )

            _install_model(service, assess)
            result = await service.check_coverage(FOLDER)
            assert not isinstance(result, Refused)
            assert result.coverage is not None
            assert [
                (row.objective, row.status, row.reason)
                for row in result.coverage.blocks[0].objectives
            ] == [
                ("Learn data placement", "covered", "First"),
                ("Compare models", "partial", "Second"),
            ]

    asyncio.run(scenario())


def test_a_missing_objective_number_is_logged_and_keeps_the_previous_report(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            syllabus = _one_block()
            previous = BlockCoverage(block_id="target", status="partial", reason="Old")
            syllabus.coverage = CoverageReport(
                checked_at="2026-01-01", fingerprint="legacy", blocks=[previous]
            )
            syllabus.blocks[0].objectives = ["Learn data placement", "Compare models"]
            await store.save(FOLDER, syllabus)
            _install_model(
                service,
                lambda messages, info: _response(info, ["target"], reason="New"),
            )

            with caplog.at_level(logging.WARNING, "verstehen.session.syllabi"):
                result = await service.check_coverage(FOLDER)

            assert isinstance(result, Refused) and result.status == 503
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage is not None
            assert saved.coverage.blocks == [previous]
            assert f"folder {FOLDER} is incomplete for blocks: target" in caplog.text
            assert "Compare models" not in caplog.text

    asyncio.run(scenario())


def test_a_failed_model_call_is_logged_without_its_message(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    async def scenario():
        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            await SyllabiStore(app.state.database).save(FOLDER, _one_block())

            def fail(messages, info):
                raise RuntimeError("secret model output")

            _install_model(service, fail)
            result = await service.check_coverage(FOLDER)
            assert isinstance(result, Refused) and result.status == 503
            assert f"model call failed for folder {FOLDER}: RuntimeError" in caplog.text
            assert "secret model output" not in caplog.text

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "ending", ["completed", "failed", "stopped", "stopped_while_marking"]
)
def test_teacher_marking_done_refreshes_after_the_turn_and_its_extraction(
    tmp_path: Path, ending: str
):
    async def scenario():
        order: list[str] = []
        coverage_prompts: list[str] = []
        extracted: list[str] = []
        replying = asyncio.Event()

        async def respond(messages, info):
            if script_role.get() in ("extractor", "auditor"):
                order.append(script_role.get())
                extracted.append(_prompt_of(messages))
                return _extraction_response()
            if any(
                t.name == MARK_SYLLABUS_BLOCK_DONE_TOOL for t in info.function_tools
            ):
                order.append("teacher")
                if order.count("teacher") == 1:
                    return ModelResponse(
                        parts=[ToolCallPart(MARK_SYLLABUS_BLOCK_DONE_TOOL, {})]
                    )
                replying.set()
                await asyncio.sleep(0.05)
                if ending == "failed":
                    raise RuntimeError("Model unavailable")
                if ending == "stopped":
                    await asyncio.Event().wait()
                return ModelResponse(parts=[TextPart("That closes the block.")])
            order.append("coverage")
            coverage_prompts.append(_prompt_of(messages))
            return _response(info, _requested_ids(messages))

        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            turns = app.state.turn_service
            store = SyllabiStore(app.state.database)
            lesson = await _seed_lesson(app)
            await store.save(FOLDER, _one_block(session_ids=[lesson.id]))
            await turns.entries_store.append(
                lesson.id,
                [
                    entries.MarkerEntry(
                        marker_type="graph-context",
                        content="",
                        details={
                            "syllabus_block": {
                                "folder_id": FOLDER,
                                "block_id": "target",
                            }
                        },
                    )
                ],
            )
            service.resolver_service.resolve = AsyncMock(
                return_value=_resolved(_streaming(respond))
            )

            if ending == "stopped_while_marking":
                get_record = service.syllabi_store.get_record

                async def pause_after_saving(folder_id):
                    record = await get_record(folder_id)
                    if record.syllabus.blocks[0].status != "done":
                        return record
                    service.syllabi_store.get_record = get_record
                    replying.set()
                    await asyncio.Event().wait()

                service.syllabi_store.get_record = pause_after_saving

            turn = await turns.start(lesson.id, TurnInput(type="text", text="Got it"))
            assert isinstance(turn, TurnState) and turn.run is not None
            await asyncio.wait_for(replying.wait(), 5)
            assert not service.refreshes
            if ending.startswith("stopped"):
                turn.run.abort()
            assert turn.run.task is not None
            await asyncio.wait_for(turn.run.task, 5)
            await _refreshed(service)

            teacher_calls = 1 if ending == "stopped_while_marking" else 2
            assert order == ["teacher"] * teacher_calls + [
                "extractor",
                "auditor",
                "coverage",
            ]
            assert ("That closes the block." in extracted[0]) == (ending == "completed")
            assert "Placement decides where data lives." in coverage_prompts[0]
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage is not None
            assert saved.blocks[0].status == "done"
            assert not stale_coverage_ids(FOLDER, saved, await turns.graph_store.read())

    asyncio.run(scenario())


def test_a_block_that_was_not_saved_as_done_is_not_refreshed(tmp_path: Path):
    async def scenario():
        requests: list[str] = []
        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            lesson = await _seed_lesson(app)
            await SyllabiStore(app.state.database).save(
                FOLDER, _one_block(session_ids=[lesson.id])
            )
            _install_model(service, _assessments(requests))
            service.extraction_service.extract_remaining = AsyncMock()

            service.refresh_done_block(FOLDER, "target")
            await _refreshed(service)
            service.extraction_service.extract_remaining.assert_not_awaited()
            assert requests == []

    asyncio.run(scenario())


def test_learner_marking_done_refreshes_only_on_the_transition(tmp_path: Path):
    async def scenario():
        requests: list[str] = []
        async with _seed_folder_app(tmp_path) as (app, graph, _):
            service = app.state.syllabus_service
            await SyllabiStore(app.state.database).save(FOLDER, _syllabus())
            _install_model(service, _assessments(requests))

            done = SyllabusBlockPatch(status="done")
            await service.update_block(FOLDER, "target", done)
            await _refreshed(service)
            assert len(requests) == 1
            assert re.findall(r"^- \[(\w+)\]", requests[0], re.MULTILINE) == ["target"]

            async with graph.transaction() as ledger:
                ledger.nodes.append(GraphNode(id="unrelated", name="N", statement="S"))
            await service.update_block(FOLDER, "other", SyllabusBlockPatch(notes="x"))
            await service.update_block(FOLDER, "target", done)
            assert not service.refreshes

    asyncio.run(scenario())


@pytest.mark.parametrize("extraction", ["disabled", "refused", "failing"])
def test_coverage_is_assessed_when_the_lesson_cannot_be_extracted(
    tmp_path: Path, extraction: str
):
    async def scenario():
        order: list[str] = []

        async def respond(messages, info):
            if script_role.get() in ("extractor", "auditor"):
                order.append(script_role.get())
                raise RuntimeError("Extractor unavailable")
            order.append("coverage")
            return _response(info, _requested_ids(messages))

        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            lesson = await _seed_lesson(app)
            await store.save(FOLDER, _one_block(session_ids=[lesson.id]))
            if extraction == "disabled":
                settings_store = service.extraction_service.settings_store
                settings = await settings_store.read()
                settings.graph.enabled = False
                await settings_store.write(settings)
            service.resolver_service.resolve = AsyncMock(
                side_effect=lambda role, *_: _resolved(
                    _streaming(respond), account=role
                )
            )
            if extraction == "refused":
                service.provider_policy.admit = AsyncMock(
                    side_effect=lambda _, account: account.id == "syllabusCoverage"
                )

            await service.update_block(
                FOLDER, "target", SyllabusBlockPatch(status="done")
            )
            await _refreshed(service)

            assert order == (
                ["extractor", "coverage"] if extraction == "failing" else ["coverage"]
            )
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage is not None

    asyncio.run(scenario())


def test_done_refresh_retries_once_when_its_inputs_change(tmp_path: Path):
    async def scenario():
        requests: list[str] = []
        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            await store.save(FOLDER, _one_block())

            async def assess(messages, info):
                requests.append(_prompt_of(messages))
                if len(requests) == 1:
                    current = await store.get(FOLDER)
                    assert current is not None
                    current.blocks[0].title = "Renamed meanwhile"
                    await store.save(FOLDER, current)
                return _response(info, _requested_ids(messages))

            _install_model(service, assess)
            await service.update_block(
                FOLDER, "target", SyllabusBlockPatch(status="done")
            )
            await _refreshed(service)

            assert len(requests) == 2 and "Renamed meanwhile" in requests[1]
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage is not None

    asyncio.run(scenario())


def test_close_cancels_a_running_refresh_and_starts_no_new_one(tmp_path: Path):
    async def scenario():
        started = asyncio.Event()

        async def hang(messages, info):
            started.set()
            await asyncio.Event().wait()

        async with _seed_folder_app(tmp_path) as (app, _, _):
            service = app.state.syllabus_service
            store = SyllabiStore(app.state.database)
            await store.save(FOLDER, _one_block())
            _install_model(service, hang)
            await service.update_block(
                FOLDER, "target", SyllabusBlockPatch(status="done")
            )
            await asyncio.wait_for(started.wait(), 5)
            (task,) = service.refreshes

            await asyncio.wait_for(service.close(), 5)

            assert task.cancelled() and not service.refreshes
            service.refresh_done_block(FOLDER, "target")
            assert not service.refreshes
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage is None

    asyncio.run(scenario())
