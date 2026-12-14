import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_turns import turn_service_context
from backend.tests.teaching.test_practice import run_turn, text_input
from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.graph.organization import (
    MAX_FOLDER_INSTRUCTIONS,
    apply_organization_action,
    parse_organization_action,
)
from verstehen.store.graph import (
    GraphStore,
    SourceFolder,
    SourceOrganization,
    SourcePlacement,
)
from verstehen.store.sessions import SessionKind
from verstehen.teaching.prompts import folder_instructions_block


async def folders(graph: GraphStore, session_id: str, folder_id: str | None) -> None:
    """Shelf ⊃ Row ⊃ Leaf, each with its own instructions except Row; the session sits in `folder_id`."""
    async with graph.transaction() as ledger:
        if not ledger.organization.folders:
            ledger.organization.folders = [
                SourceFolder(
                    id="shelf",
                    name="Shelf",
                    parent_id=None,
                    created_at="2026-12-14",
                    instructions="Use SI units.",
                ),
                SourceFolder(
                    id="row", name="Row", parent_id="shelf", created_at="2026-12-14"
                ),
                SourceFolder(
                    id="leaf",
                    name="Leaf",
                    parent_id="row",
                    created_at="2026-12-14",
                    instructions="Answer in German.",
                ),
            ]
        ledger.organization.placements[session_id] = SourcePlacement(
            folder_id=folder_id
        )


def test_a_folder_without_instructions_keeps_its_saved_payload():
    folder = SourceFolder(id="f", name="F", parent_id=None, created_at="2026-12-14")
    assert "instructions" not in folder.model_dump_json()
    folder.instructions = "Be brief."
    assert '"instructions":"Be brief."' in folder.model_dump_json()


def test_setting_instructions_saves_them_and_blank_clears_them():
    state = SourceOrganization(
        folders=[SourceFolder(id="f", name="F", parent_id=None, created_at="x")]
    )
    raw = {"action": "set-folder-instructions", "id": "f", "instructions": "  Hi\n"}
    apply_organization_action(state, parse_organization_action(raw), set())
    assert state.folders[0].instructions == "  Hi\n"
    raw["instructions"] = "  \n"
    apply_organization_action(state, parse_organization_action(raw), set())
    assert state.folders[0].instructions is None


@pytest.mark.parametrize(
    "raw",
    [
        {"action": "set-folder-instructions", "id": "f"},
        {"action": "set-folder-instructions", "id": "f", "instructions": 3},
        {
            "action": "set-folder-instructions",
            "id": "f",
            "instructions": "x" * (MAX_FOLDER_INSTRUCTIONS + 1),
        },
    ],
)
def test_missing_or_too_long_instructions_are_refused(raw: dict):
    with pytest.raises(ValueError):
        parse_organization_action(raw)


def test_instructions_for_an_unknown_folder_are_refused():
    action = parse_organization_action(
        {"action": "set-folder-instructions", "id": "gone", "instructions": "x"}
    )
    with pytest.raises(ValueError, match="Folder no longer exists"):
        apply_organization_action(SourceOrganization(), action, set())


def test_the_folder_chain_gives_instructions_outermost_first_and_follows_a_move(
    tmp_path: Path,
):
    async def scenario():
        async with turn_service_context(tmp_path) as (service, session_id):
            graph = service.graph_store
            assert await graph.folder_instructions(session_id) == []
            await folders(graph, session_id, "leaf")
            assert await graph.folder_instructions(session_id) == [
                "Use SI units.",
                "Answer in German.",
            ]
            await folders(graph, session_id, "row")
            assert await graph.folder_instructions(session_id) == ["Use SI units."]
            await folders(graph, session_id, None)
            assert await graph.folder_instructions(session_id) == []

    asyncio.run(scenario())


def test_the_block_names_the_nearest_folder_as_taking_precedence():
    assert folder_instructions_block([]) == ""
    one = folder_instructions_block(["Be brief."])
    assert one.startswith("\n\n---\n\n## Folder instructions\n")
    assert one.endswith("\n\nBe brief.") and "Level" not in one
    two = folder_instructions_block(["Outer.", "Inner."])
    assert two.endswith(
        "### Level 1 (outermost)\nOuter.\n\n"
        "### Level 2 (nearest, takes precedence)\nInner."
    )


@pytest.mark.parametrize("kind", ["teach", "practice", "chat"])
def test_every_lesson_kind_reads_its_folder_instructions_on_the_next_turn(
    tmp_path: Path, kind: SessionKind
):
    async def scenario():
        seen: list[str] = []

        async def stream(messages, info: AgentInfo):
            seen.append(str(info.instructions))
            yield "Hello"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, _):
            session_id = (await service.sessions_store.create("S", kind=kind)).id
            await run_turn(service, session_id, text_input())
            await folders(service.graph_store, session_id, "leaf")
            await run_turn(service, session_id, text_input("Again"))
            assert "Folder instructions" not in seen[0]
            assert seen[1].endswith(
                folder_instructions_block(["Use SI units.", "Answer in German."])
            )

    asyncio.run(scenario())


def test_the_teacher_role_reads_folder_instructions(tmp_path: Path):
    async def scenario():
        async with turn_service_context(tmp_path) as (service, session_id):
            await folders(service.graph_store, session_id, "shelf")
            instructions = await service.turn_instructions(session_id, "teacher")
            assert instructions.endswith(folder_instructions_block(["Use SI units."]))

    asyncio.run(scenario())


def test_the_organization_api_saves_instructions_on_the_folder(tmp_path: Path):
    with TestClient(
        create_app(Settings(tmp_path)), headers={"host": "localhost"}
    ) as client:
        created = client.post(
            "/api/graph/sources",
            json={"action": "create-folder", "name": "Physics", "parent_id": None},
        ).json()["created_folder_id"]
        body = {"action": "set-folder-instructions", "id": created}
        saved = client.post(
            "/api/graph/sources", json={**body, "instructions": "Use SI units."}
        )
        assert saved.status_code == 200
        [folder] = saved.json()["organization"]["folders"]
        assert folder["instructions"] == "Use SI units."
        cleared = client.post("/api/graph/sources", json={**body, "instructions": ""})
        assert "instructions" not in cleared.json()["organization"]["folders"][0]
        too_long = client.post(
            "/api/graph/sources",
            json={**body, "instructions": "x" * (MAX_FOLDER_INSTRUCTIONS + 1)},
        )
        assert too_long.status_code == 400
