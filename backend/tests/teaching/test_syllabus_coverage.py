import asyncio
import re
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from backend.tests.teaching.test_syllabi import _seed_folder_app
from verstehen.providers.accounts import Account
from verstehen.providers.resolve import ResolutionError, ResolvedModel
from verstehen.session.results import Refused
from verstehen.session.syllabi import (
    SyllabusLaunchInput,
    SyllabusLaunchResult,
    stale_coverage_ids,
)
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
                                    "objective": "Learn data placement",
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


def _install_model(service, function):
    service.resolver_service.resolve = AsyncMock(
        return_value=ResolvedModel(
            model=FunctionModel(function=function),
            account=Account(id="fake", label="Fake", kind="fake", usable=True),
            pick=ModelPick(account="fake", model="m-cheap"),
            priced=False,
            context_limit=None,
        )
    )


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
            saved = await store.get(FOLDER)
            assert saved is not None and saved.coverage == first.coverage
            assert stale_coverage_ids(FOLDER, saved, await graph.read()) == {"target"}

    asyncio.run(scenario())


@pytest.mark.parametrize("change", ["add_prerequisite", "rename_target"])
def test_launch_warns_when_scope_changes_during_assessment(tmp_path: Path, change: str):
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

            async def edit_scope(messages, info):
                current = await store.get(FOLDER)
                assert current is not None
                if change == "add_prerequisite":
                    current.blocks[2].depends_on.append("other")
                else:
                    current.blocks[2].title = "Renamed during assessment"
                await store.save(FOLDER, current)
                return _response(info, _requested_ids(messages))

            _install_model(service, edit_scope)
            result = await service.launch_block_session(
                FOLDER, "target", SyllabusLaunchInput(objective="Learn data placement")
            )
            assert isinstance(result, SyllabusLaunchResult)
            assert result.coverage_warning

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
