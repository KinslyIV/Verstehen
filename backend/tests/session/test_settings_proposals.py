import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelRequest, UserPromptPart

from backend.tests.session.test_turns import session_service_for
from backend.tests.teaching.test_chat import (
    calls,
    chat_session,
    run_turn,
    scripted_stream,
)
from backend.tests.teaching.test_chat_proposals import (
    COLORS,
    PLUGIN_ID,
    SECRET,
    SERVER,
    proposal,
    proposal_context,
    setting,
)
from verstehen.app import create_app
from verstehen.config import Settings as LaunchSettings
from verstehen.providers.catalog_store import ModelCatalogStore
from verstehen.providers.service import ProviderService
from verstehen.session.results import Refused
from verstehen.session.settings_proposals import (
    ProposalOutcome,
    SettingsProposalService,
)
from verstehen.session.turns import TurnInput, TurnService
from verstehen.store.entries import MarkerEntry, ToolResultEntry
from verstehen.store.graph import SourceFolder
from verstehen.store.settings import ModelPick, Settings, TerminalColors
from verstehen.store.sync import SyncStore
from verstehen.sync.prompt_overrides import PromptOverridesService
from verstehen.teaching.prompts import fragment_text, read_override

MCP_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "mcp_servers.py"
VOICE = "shared/10-voice.md"


@dataclass
class Lesson:
    """A chat session holding one saved proposal, and the service that decides it."""

    turns: TurnService
    proposals: SettingsProposalService
    prompts: PromptOverridesService
    session_id: str
    requests: list[list]
    data: Path

    async def apply(self, *item_ids: str) -> ProposalOutcome | Refused:
        return await self.proposals.apply(self.session_id, "p", item_ids)

    async def statuses(self, *item_ids: str) -> list[str]:
        outcome = await self.apply(*item_ids)
        assert isinstance(outcome, ProposalOutcome), outcome
        return [item.status for item in outcome.items]

    async def markers(self) -> list[MarkerEntry]:
        return [
            entry
            for entry in await self.turns.entries_store.list(self.session_id)
            if isinstance(entry, MarkerEntry)
        ]

    async def servers(self) -> dict:
        saved = await self.turns.plugin_service.call(PLUGIN_ID, "get_servers", None)  # pyrefly: ignore
        assert isinstance(saved, dict)
        return saved


@asynccontextmanager
async def proposed(
    tmp_path: Path,
    *items: dict,
    mcp: bool = True,
    server: dict = SERVER,
    terminal: bool = True,
    folders: list[SourceFolder] | None = None,
):
    model, requests = scripted_stream(
        calls((*proposal(*items), "p")), "Proposed.", "Noted."
    )
    async with proposal_context(
        tmp_path, model, mcp=mcp, server=server, terminal=terminal
    ) as turns:
        if folders:
            async with turns.graph_store.transaction() as ledger:
                ledger.organization.folders.extend(folders)
        session_id = await chat_session(turns)
        await run_turn(turns, session_id, TurnInput(type="text", text="Change"))
        entries = await turns.entries_store.list(session_id)
        (result,) = [e for e in entries if isinstance(e, ToolResultEntry)]
        assert not result.is_error, result.text
        prompts = PromptOverridesService(
            turns.settings_store,
            tmp_path,
            asyncio.Lock(),
            SyncStore(turns.sessions_store.database),
            turns.prompt_edit_lock,
        )
        assert turns.plugin_service is not None
        service = SettingsProposalService(
            turns.sessions_store,
            turns.entries_store,
            turns.settings_store,
            turns.graph_store,
            turns.runtimes,
            turns.notifications,
            ProviderService(
                turns.settings_store,
                turns.resolver_service.accounts_service,
                turns.resolver_service,
                ModelCatalogStore(tmp_path),
            ),
            prompts,
            turns.plugin_service,
            turns.delivery_service,
            tmp_path,
            turns.prompt_edit_lock,
            terminal_available=terminal,
        )
        yield Lesson(turns, service, prompts, session_id, requests, tmp_path)


def run(
    tmp_path: Path,
    items: list[dict],
    check: Callable[[Lesson], Awaitable[None]],
    *,
    mcp: bool = True,
    server: dict = SERVER,
    terminal: bool = True,
):
    async def scenario():
        async with proposed(
            tmp_path, *items, mcp=mcp, server=server, terminal=terminal
        ) as lesson:
            await check(lesson)

    asyncio.run(scenario())


def refusal(result: object, status: int) -> None:
    assert isinstance(result, Refused) and result.status == status, result


def add_server(**changes: object) -> dict:
    return {
        "type": "mcp_add_server",
        "name": "Fixture",
        "command": sys.executable,
        "args": [str(MCP_FIXTURE)],
    } | changes


def edit_server(**changes: object) -> dict:
    return {"type": "mcp_edit_server", "server_id": "zotero"} | changes


def select(agent: str, tools: list[str]) -> dict:
    return {
        "type": "mcp_tool_selection",
        "server_id": "zotero",
        "agent": agent,
        "tools": tools,
    }


async def change_saved_server(lesson: Lesson, **changes: object) -> None:
    server = (await lesson.servers())["zotero"] | changes
    server.pop("id")
    assert lesson.turns.plugin_service is not None
    reply = await lesson.turns.plugin_service.call(
        PLUGIN_ID, "save_server", {"id": "zotero", "server": server}
    )
    assert isinstance(reply, dict) and "server" in reply, reply


def test_apply_writes_only_ticked_items_and_dismisses_the_rest(tmp_path: Path):
    async def check(lesson: Lesson):
        assert await lesson.statuses("item-1") == ["applied", "dismissed"]
        settings = await lesson.turns.settings_store.read()
        assert settings.quizzing == "free" and settings.graph.enabled is True
        (marker,) = await lesson.markers()
        assert marker.marker_type == "settings-proposal-outcome"
        assert marker.details == {
            "tool_call_id": "p",
            "items": [
                {"id": "item-1", "status": "applied"},
                {"id": "item-2", "status": "dismissed"},
            ],
        }
        assert (
            len(lesson.requests) == 2
            and not lesson.turns.runtimes.get(lesson.session_id).turn_in_flight
        )

    run(
        tmp_path,
        [
            setting("lesson", "quizzing", "free"),
            setting("lesson", "graph.enabled", False),
        ],
        check,
    )


def test_nested_settings_keep_their_sibling_fields(tmp_path: Path):
    async def check(lesson: Lesson):
        store = lesson.turns.settings_store
        later = await store.read()
        later.graph.rendering = False
        later.tools.pdf = False
        await store.write(later, fields={"graph", "tools"})
        assert (
            await lesson.statuses("item-1", "item-2", "item-3", "item-4")
            == ["applied"] * 4
        )
        saved = await store.read()
        assert saved.graph.enabled is False and saved.graph.rendering is False
        assert saved.graph.extraction_chunk_tokens == 900
        assert saved.tools.research is False and saved.tools.pdf is False
        assert saved.agent.graph_tools is False

    run(
        tmp_path,
        [
            setting("lesson", "graph.enabled", False),
            setting("lesson", "graph.extraction_chunk_tokens", 900),
            setting("tool", "tools.research", False),
            setting("lesson", "agent.graph_tools", False),
        ],
        check,
    )


def test_a_stale_item_is_refused_while_the_others_apply(tmp_path: Path):
    async def check(lesson: Lesson):
        store = lesson.turns.settings_store
        await store.write(Settings(quizzing="free"), fields={"quizzing"})
        outcome = await lesson.apply("item-1", "item-2")
        assert isinstance(outcome, ProposalOutcome)
        stale, applied = outcome.items
        assert (stale.status, stale.current) == ("stale", "free")
        assert applied.status == "applied"
        assert (await store.read()).search_engine == "brave"
        (marker,) = await lesson.markers()
        assert 'Now: "free"' in marker.content

    run(
        tmp_path,
        [
            setting("lesson", "quizzing", "free"),
            setting("tool", "search_engine", "brave"),
        ],
        check,
    )


def test_a_proposal_is_decided_only_once(tmp_path: Path):
    async def check(lesson: Lesson):
        first, second = await asyncio.gather(
            lesson.apply("item-1"), lesson.apply("item-1")
        )
        assert isinstance(first, ProposalOutcome)
        refusal(second, 409)
        refusal(await lesson.apply("item-1"), 409)
        refusal(await lesson.proposals.dismiss(lesson.session_id, "p"), 409)
        assert len(await lesson.markers()) == 1

    run(tmp_path, [setting("lesson", "quizzing", "free")], check)


def test_dismiss_changes_nothing_and_closes_the_proposal(tmp_path: Path):
    async def check(lesson: Lesson):
        outcome = await lesson.proposals.dismiss(lesson.session_id, "p")
        assert isinstance(outcome, ProposalOutcome)
        assert [item.status for item in outcome.items] == ["dismissed"]
        assert (await lesson.turns.settings_store.read()).quizzing == "choice"
        (marker,) = await lesson.markers()
        assert "dismissed your proposal; nothing changed" in marker.content
        refusal(await lesson.apply("item-1"), 409)

    run(tmp_path, [setting("lesson", "quizzing", "free")], check)


def test_deciding_is_refused_while_a_turn_or_compaction_runs(tmp_path: Path):
    async def check(lesson: Lesson):
        runtime = lesson.turns.runtimes.get(lesson.session_id)
        claimed = runtime.claim_turn()
        assert claimed is not None
        refusal(await lesson.apply("item-1"), 409)
        refusal(await lesson.proposals.dismiss(lesson.session_id, "p"), 409)
        runtime.release_turn(claimed)
        runtime.compaction = asyncio.create_task(asyncio.sleep(0))
        refusal(await lesson.apply("item-1"), 409)
        await runtime.compaction
        runtime.compaction = None
        assert await lesson.markers() == []
        assert await lesson.statuses("item-1") == ["applied"]

    run(tmp_path, [setting("lesson", "quizzing", "free")], check)


def test_no_turn_or_delete_starts_while_an_apply_writes(tmp_path: Path):
    async def check(lesson: Lesson):
        write = lesson.proposals.write
        refused: list[object] = []

        async def while_writing(item):
            refused.append(
                await lesson.turns.start(
                    lesson.session_id, TurnInput(type="text", text="Wait")
                )
            )
            refused.append(
                await session_service_for(lesson.turns).delete(lesson.session_id)
            )
            return await write(item)

        lesson.proposals.write = while_writing
        assert await lesson.statuses("item-1") == ["applied"]
        for result in refused:
            refusal(result, 409)
        assert not lesson.turns.runtimes.get(lesson.session_id).applying_proposal

    run(tmp_path, [setting("lesson", "quizzing", "free")], check)


def test_only_chat_sessions_and_their_successful_proposals_apply(tmp_path: Path):
    async def check(lesson: Lesson):
        service, entries = lesson.proposals, lesson.turns.entries_store
        saved = await entries.list(lesson.session_id)
        (result,) = [e for e in saved if isinstance(e, ToolResultEntry)]
        teaching = await lesson.turns.sessions_store.create("Teach")
        await entries.append(teaching.id, [result.model_copy(update={"entry_id": "t"})])
        refusal(await service.apply(teaching.id, "p", ["item-1"]), 404)
        refusal(await service.dismiss(teaching.id, "p"), 404)
        refusal(await service.apply("nope", "p", ["item-1"]), 404)
        refusal(await service.apply(lesson.session_id, "nope", ["item-1"]), 404)
        await entries.append(
            lesson.session_id,
            [
                result.model_copy(
                    update={"entry_id": "f", "tool_call_id": "x", "is_error": True}
                ),
                result.model_copy(
                    update={"entry_id": "o", "tool_call_id": "y", "tool_name": "read"}
                ),
            ],
        )
        refusal(await service.dismiss(lesson.session_id, "x"), 404)
        refusal(await service.dismiss(lesson.session_id, "y"), 404)
        refusal(await lesson.apply(), 400)
        refusal(await lesson.apply("item-1", "item-9"), 400)
        assert await lesson.markers() == []

    run(tmp_path, [setting("lesson", "quizzing", "free")], check)


def test_model_slot_applies_and_a_model_no_longer_offered_fails(tmp_path: Path):
    def slot(name: str, model: str) -> dict:
        return {"type": "model_slot", "slot": name, "account": "fake", "model": model}

    async def check(lesson: Lesson):
        outcome = await lesson.apply("item-1", "item-2")
        assert isinstance(outcome, ProposalOutcome)
        cheap, vision = outcome.items
        assert cheap.status == "applied"
        assert vision.status == "failed" and vision.error
        models = (await lesson.turns.settings_store.read()).models
        assert models.cheap == ModelPick(
            account="fake", model="fake", thinking_level="medium"
        )
        assert models.vision is None
        assert models.strong == ModelPick(account="fake", model="fake")

    run(tmp_path, [slot("cheap", "fake"), slot("vision", "eyes")], check)


def test_terminal_appearance_changes_only_what_it_gives_and_keeps_the_rest(
    tmp_path: Path,
):
    change = {"type": "terminal_appearance", "font_size": 17, "colors": COLORS}

    async def check(lesson: Lesson):
        store = lesson.turns.settings_store
        before = await store.read()
        before.terminal = before.terminal.model_copy(
            update={"font_family": "Fira Code", "gpu_rendering": True}
        )
        await store.write(before, fields={"terminal"})
        assert await lesson.statuses("item-1") == ["applied"]
        terminal = (await store.read()).terminal
        assert (terminal.font_family, terminal.gpu_rendering) == ("Fira Code", True)
        assert terminal.font_size == 17 and terminal.ligatures is False
        assert terminal.colors is not None and terminal.colors.background == "#1a1b26"
        (marker,) = await lesson.markers()
        assert "change the terminal appearance (font_size, colors)" in marker.content

    run(tmp_path, [change], check)


def test_dismissing_a_terminal_appearance_proposal_changes_nothing(tmp_path: Path):
    async def check(lesson: Lesson):
        outcome = await lesson.proposals.dismiss(lesson.session_id, "p")
        assert isinstance(outcome, ProposalOutcome)
        assert [item.status for item in outcome.items] == ["dismissed"]
        assert (await lesson.turns.settings_store.read()).terminal.font_size == 13

    run(tmp_path, [{"type": "terminal_appearance", "font_size": 17}], check)


def test_only_the_terminal_fields_a_change_gives_can_make_it_stale(tmp_path: Path):
    async def edit(lesson: Lesson, **fields: object):
        store = lesson.turns.settings_store
        later = await store.read()
        later.terminal = later.terminal.model_copy(update=fields)
        await store.write(later, fields={"terminal"})

    async def unrelated(lesson: Lesson):
        await edit(lesson, ligatures=True)
        assert await lesson.statuses("item-1") == ["applied"]

    async def given(lesson: Lesson):
        await edit(lesson, font_size=20)
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        (item,) = outcome.items
        assert (item.status, item.current) == ("stale", {"font_size": 20})
        assert (await lesson.turns.settings_store.read()).terminal.font_size == 20

    change = [{"type": "terminal_appearance", "font_size": 17}]
    run(tmp_path / "unrelated", change, unrelated)
    run(tmp_path / "given", change, given)


def test_colors_recorded_before_selection_foreground_existed_are_not_stale(
    tmp_path: Path,
):
    colors = TerminalColors.model_validate(COLORS)
    recorded = json.dumps(colors.model_dump(exclude={"selection_foreground"}))

    async def check(lesson: Lesson):
        store = lesson.turns.settings_store
        saved = await store.read()
        saved.terminal = saved.terminal.model_copy(update={"colors": colors})
        await store.write(saved, fields={"terminal"})
        async with lesson.turns.sessions_store.database.transaction() as connection:
            cursor = await connection.execute(
                "UPDATE entries SET payload = json_set(payload, "
                "'$.details.items[0].snapshot.look.colors', json(?)) "
                "WHERE session_id = ? AND kind = 'tool_result'",
                (recorded, lesson.session_id),
            )
            assert cursor.rowcount == 1
        assert await lesson.statuses("item-1") == ["applied"]

    change = {"type": "terminal_appearance", "colors": COLORS | {"cursor": "#ffffff"}}
    run(tmp_path, [change], check)


def test_a_terminal_proposal_is_left_open_on_a_server_without_terminals(
    tmp_path: Path,
):
    async def check(lesson: Lesson):
        lesson.proposals.terminal_available = False
        for decide in (
            lesson.apply("item-1", "item-2"),
            lesson.proposals.dismiss(lesson.session_id, "p"),
        ):
            refusal(await decide, 409)
        assert await lesson.markers() == []
        store = lesson.turns.settings_store
        assert (await store.read()).terminal.font_size == 13
        assert (await store.read()).quizzing == "choice"
        lesson.proposals.terminal_available = True
        assert await lesson.statuses("item-1", "item-2") == ["applied", "applied"]
        assert (await store.read()).terminal.font_size == 17

    run(
        tmp_path,
        [
            {"type": "terminal_appearance", "font_size": 17},
            setting("lesson", "quizzing", "free"),
        ],
        check,
    )


def test_prompt_text_is_saved_and_switched_on_and_a_switch_applies(tmp_path: Path):
    override = tmp_path / "prompts" / "chat" / "00-base.md"
    override.parent.mkdir(parents=True)
    override.write_text("Kept")

    async def check(lesson: Lesson):
        assert await lesson.statuses("item-1", "item-2") == ["applied", "applied"]
        switches = await lesson.turns.settings_store.get("agent.prompts")
        assert fragment_text(VOICE, switches, lesson.data) == "A new voice"
        assert fragment_text("chat/00-base.md", switches, lesson.data) == "Kept"

    run(
        tmp_path,
        [
            {"type": "prompt_text", "path": VOICE, "text": "A new voice"},
            {"type": "prompt_switch", "path": "chat/00-base.md", "enabled": True},
        ],
        check,
    )


def test_an_override_edited_since_the_proposal_is_stale(tmp_path: Path):
    async def check(lesson: Lesson):
        await lesson.prompts.save(VOICE, "Edited by hand")
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        (item,) = outcome.items
        assert item.status == "stale" and isinstance(item.current, dict)
        assert item.current["has_override"] is True
        assert read_override(lesson.data, VOICE) == "Edited by hand"

    run(
        tmp_path,
        [{"type": "prompt_text", "path": VOICE, "text": "A new voice"}],
        check,
    )


def test_mcp_add_discovers_tools_and_saves_with_empty_selections(tmp_path: Path):
    async def check(lesson: Lesson):
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        assert outcome.items[0].status == "applied", outcome
        (added,) = [s for key, s in (await lesson.servers()).items() if key != "zotero"]
        assert added["name"] == "Fixture" and added["env"] == {"FLAG": "on"}
        assert [tool["name"] for tool in added["tools"]] == ["echo", "shout"]
        assert added["selections"] == {}
        (marker,) = await lesson.markers()
        assert "no tools selected" in marker.content

    run(tmp_path, [add_server(env={"FLAG": "on"})], check)


def test_mcp_edit_clears_selections_and_keeps_saved_values(tmp_path: Path):
    async def check(lesson: Lesson):
        assert await lesson.statuses("item-1") == ["applied"]
        server = (await lesson.servers())["zotero"]
        assert server["args"] == [str(MCP_FIXTURE)]
        assert server["env"] == {"TOKEN": SECRET}
        assert [tool["name"] for tool in server["tools"]] == ["echo", "shout"]
        assert server["selections"] == {}

    run(
        tmp_path,
        [edit_server(args=[str(MCP_FIXTURE)], env={"TOKEN": None})],
        check,
    )


def test_mcp_discovery_failure_saves_nothing(tmp_path: Path):
    async def check(lesson: Lesson):
        before = await lesson.servers()
        outcome = await lesson.apply("item-1", "item-2")
        assert isinstance(outcome, ProposalOutcome)
        for item in outcome.items:
            assert item.status == "failed"
            assert item.error == "Missing server configuration"
        assert await lesson.servers() == before

    broken = ["-c", "raise SystemExit('Missing server configuration')"]
    run(tmp_path, [add_server(args=broken), edit_server(args=broken)], check)


def test_a_changed_saved_env_value_makes_mcp_items_stale(tmp_path: Path):
    async def check(lesson: Lesson):
        await change_saved_server(
            lesson, env={"TOKEN": "ROTATED-VALUE", "MODE": "SAVED-MODE-VALUE"}
        )
        before = await lesson.servers()
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        (item,) = outcome.items
        assert item.status == "stale" and isinstance(item.current, dict)
        assert item.current["changed"] == ["environment"]
        assert await lesson.servers() == before
        (marker,) = await lesson.markers()
        stored = marker.model_dump_json()
        assert "ROTATED-VALUE" not in stored and SECRET not in stored
        assert "sha256" not in stored

    run(tmp_path, [edit_server(args=[str(MCP_FIXTURE)])], check)


def test_the_env_hash_is_saved_but_never_reaches_the_model(tmp_path: Path):
    digest = sha256(
        json.dumps(
            {"MODE": "SAVED-MODE-VALUE", "TOKEN": SECRET}, sort_keys=True
        ).encode()
    ).hexdigest()

    async def check(lesson: Lesson):
        entries = await lesson.turns.entries_store.list(lesson.session_id)
        (result,) = [e for e in entries if isinstance(e, ToolResultEntry)]
        assert digest in json.dumps(result.details)
        await lesson.apply("item-1")
        await run_turn(
            lesson.turns, lesson.session_id, TurnInput(type="text", text="Done?")
        )
        sent = "".join(
            str(getattr(part, "content", getattr(part, "args", "")))
            for request in lesson.requests
            for message in request
            for part in message.parts
        )
        assert "[Settings proposal outcome]" in sent
        assert digest not in sent and SECRET not in sent

    run(tmp_path, [select("chat", ["read"])], check)


def test_a_changed_resolved_program_makes_mcp_items_stale(tmp_path: Path):
    for folder in ("first", "second"):
        program = tmp_path / folder / "my-server"
        program.parent.mkdir()
        program.write_text("#!/bin/sh\n")
        program.chmod(0o755)
    search = f"{tmp_path / 'later'}:{tmp_path / 'second'}"

    async def check(lesson: Lesson):
        (tmp_path / "later").symlink_to(tmp_path / "first")
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        (item,) = outcome.items
        assert (item.status, item.current) == (
            "stale",
            {"executable": str(tmp_path / "later" / "my-server")},
        )
        assert list(await lesson.servers()) == ["zotero"]

    run(
        tmp_path,
        [add_server(command="my-server", args=[], env={"PATH": search})],
        check,
    )


@pytest.mark.parametrize("kind", ["add", "edit"])
def test_a_retargeted_executable_link_makes_mcp_items_stale(tmp_path: Path, kind: str):
    link = tmp_path / "bin" / "my-server"
    link.parent.mkdir()
    targets = [tmp_path / f"my-server-{version}" for version in (1, 2)]
    for target in targets:
        target.write_text("#!/bin/sh\n")
        target.chmod(0o755)
    link.symlink_to(targets[0])
    change = add_server if kind == "add" else edit_server

    async def check(lesson: Lesson):
        link.unlink()
        link.symlink_to(targets[1])
        before = await lesson.servers()
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        (item,) = outcome.items
        assert (item.status, item.current) == (
            "stale",
            {"executable": str(targets[1].resolve())},
        )
        assert await lesson.servers() == before

    run(tmp_path, [change(command=str(link), args=[])], check)


@pytest.mark.parametrize("kind", ["add", "edit"])
def test_retargeting_a_linked_parent_before_dotdot_makes_mcp_items_stale(
    tmp_path: Path, kind: str
):
    """`current/../my-server` leaves the folder `current` links to, not `tmp_path`."""
    releases = [tmp_path / f"release-{version}" for version in (1, 2)]
    for release in releases:
        (release / "bin").mkdir(parents=True)
        program = release / "my-server"
        program.write_text("#!/bin/sh\n")
        program.chmod(0o755)
    current = tmp_path / "current"
    current.symlink_to(releases[0] / "bin")
    command = f"{current}/../my-server"
    change = add_server if kind == "add" else edit_server

    async def check(lesson: Lesson):
        current.unlink()
        current.symlink_to(releases[1] / "bin")
        before = await lesson.servers()
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        (item,) = outcome.items
        assert (item.status, item.current) == (
            "stale",
            {"executable": str((releases[1] / "my-server").resolve())},
        )
        assert await lesson.servers() == before

    run(tmp_path, [change(command=command, args=[])], check)


@pytest.mark.parametrize("kind", ["add", "edit"])
def test_a_command_proposal_without_executable_fields_can_no_longer_be_read(
    tmp_path: Path, kind: str
):
    change = add_server() if kind == "add" else edit_server(args=[])

    async def check(lesson: Lesson):
        async with lesson.turns.sessions_store.database.transaction() as connection:
            cursor = await connection.execute(
                "UPDATE entries SET payload = json_remove(payload, "
                "'$.details.items[0].snapshot.executable', "
                "'$.details.items[0].snapshot.executable_target') "
                "WHERE session_id = ? AND kind = 'tool_result'",
                (lesson.session_id,),
            )
            assert cursor.rowcount == 1
        before = await lesson.servers()
        for result in (
            await lesson.apply("item-1"),
            await lesson.proposals.dismiss(lesson.session_id, "p"),
        ):
            assert result == Refused(
                409, {"error": "This proposal can no longer be read"}
            )
        assert await lesson.servers() == before and await lesson.markers() == []

    run(tmp_path, [change], check)


def test_an_applied_server_keeps_the_linked_command(tmp_path: Path):
    wrapper = tmp_path / "python-wrapper"
    wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    wrapper.chmod(0o755)
    link = tmp_path / "python-link"
    link.symlink_to(wrapper)

    async def check(lesson: Lesson):
        assert await lesson.statuses("item-1") == ["applied"]
        commands = [s["command"] for s in (await lesson.servers()).values()]
        assert str(link) in commands

    run(tmp_path, [add_server(command=str(link))], check)


def test_a_server_edited_during_discovery_is_not_overwritten(tmp_path: Path):
    async def check(lesson: Lesson):
        original = lesson.proposals.check
        checks = 0

        async def edit_before_second_check(item):
            nonlocal checks
            checks += 1
            if checks == 2:
                await change_saved_server(lesson, args=["by-hand"])
            return await original(item)

        lesson.proposals.check = edit_before_second_check
        assert await lesson.statuses("item-1") == ["stale"]
        assert (await lesson.servers())["zotero"]["args"] == ["by-hand"]

    run(tmp_path, [edit_server(args=[str(MCP_FIXTURE)])], check)


def test_hidden_arguments_are_restored_on_apply(tmp_path: Path):
    async def check(lesson: Lesson):
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        assert outcome.items[0].status == "applied", outcome
        server = (await lesson.servers())["zotero"]
        assert server["args"] == [str(MCP_FIXTURE), "--token", "SAVED-ARG-SECRET"]

    run(
        tmp_path,
        [edit_server(args=[str(MCP_FIXTURE), "--token", "<hidden>"])],
        check,
        server=SERVER | {"args": ["--token", "SAVED-ARG-SECRET"]},
    )


def test_stale_markers_never_show_hidden_arguments(tmp_path: Path):
    async def check(lesson: Lesson):
        await change_saved_server(lesson, args=["--token", "ROTATED-ARG-SECRET"])
        outcome = await lesson.apply("item-1", "item-2")
        assert isinstance(outcome, ProposalOutcome)
        edit, added = outcome.items
        assert edit.status == "stale" and isinstance(edit.current, dict)
        assert edit.current["changed"] == ["args"]
        assert edit.current["args"] == ["--token", "<hidden>"]
        assert added.status == "applied", outcome
        (marker,) = await lesson.markers()
        await run_turn(
            lesson.turns, lesson.session_id, TurnInput(type="text", text="Done?")
        )
        sent = "".join(
            str(getattr(part, "content", getattr(part, "args", "")))
            for request in lesson.requests
            for message in request
            for part in message.parts
        )
        assert '"--token", "<hidden>"' in marker.content
        stored = marker.model_dump_json() + sent + outcome.model_dump_json()
        assert "ARG-SECRET" not in stored

    run(
        tmp_path,
        [edit_server(env={}), add_server()],
        check,
        server=SERVER | {"args": ["--token", "SAVED-ARG-SECRET"]},
    )


def test_a_name_taken_meanwhile_is_reported_without_its_hidden_arguments(
    tmp_path: Path,
):
    async def check(lesson: Lesson):
        await change_saved_server(
            lesson, name="Fixture", args=["--password=TAKEN-ARG-SECRET"]
        )
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        (item,) = outcome.items
        assert item.status == "stale" and isinstance(item.current, dict)
        assert item.current["args"] == ["--password=<hidden>"]
        (marker,) = await lesson.markers()
        assert "ARG-SECRET" not in marker.model_dump_json()

    run(tmp_path, [add_server()], check)


def test_tool_selection_keeps_the_other_agents_selections(tmp_path: Path):
    async def check(lesson: Lesson):
        await change_saved_server(
            lesson, selections={"chat": ["search"], "prober": ["read"]}
        )
        assert await lesson.statuses("item-1", "item-2") == ["applied", "applied"]
        assert (await lesson.servers())["zotero"]["selections"] == {
            "chat": ["read"],
            "teacher": ["search"],
            "prober": ["read"],
        }

    run(tmp_path, [select("chat", ["read"]), select("teacher", ["search"])], check)


def test_a_changed_selection_for_the_same_agent_is_stale(tmp_path: Path):
    async def check(lesson: Lesson):
        await change_saved_server(lesson, selections={"chat": []})
        assert await lesson.statuses("item-1") == ["stale"]

    run(tmp_path, [select("chat", ["read"])], check)


def test_mcp_items_fail_when_the_plugin_stopped_running(tmp_path: Path):
    async def check(lesson: Lesson):
        assert lesson.turns.plugin_service is not None
        await lesson.turns.plugin_service.set_enabled(PLUGIN_ID, False)
        outcome = await lesson.apply("item-1", "item-2")
        assert isinstance(outcome, ProposalOutcome)
        failed, applied = outcome.items
        assert failed.status == "failed"
        assert failed.error == "MCP Servers isn't enabled here (desktop app only)."
        assert applied.status == "applied"

    run(
        tmp_path,
        [select("chat", ["read"]), setting("lesson", "quizzing", "free")],
        check,
    )


def test_the_outcome_reaches_the_model_next_turn_and_is_synced(tmp_path: Path):
    async def check(lesson: Lesson):
        await lesson.apply("item-1")
        (marker,) = await lesson.markers()
        async with lesson.turns.sessions_store.database.read() as connection:
            async with connection.execute(
                "SELECT payload FROM sync_log WHERE entity = 'entry' AND entity_id = ?",
                (marker.entry_id,),
            ) as cursor:
                (row,) = await cursor.fetchall()
        assert json.loads(row[0])["payload"]["marker_type"] == marker.marker_type
        await run_turn(
            lesson.turns, lesson.session_id, TurnInput(type="text", text="And?")
        )
        texts = [
            part.content
            for message in lesson.requests[-1]
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, UserPromptPart)
        ]
        assert texts[-2:] == [marker.content, "And?"]
        assert 'set quizzing to "free": applied' in marker.content

    run(tmp_path, [setting("lesson", "quizzing", "free")], check)


def test_the_routes_map_results_to_status_codes(tmp_path: Path):
    app = create_app(LaunchSettings(tmp_path))
    with TestClient(app, headers={"host": "localhost"}) as client:
        assert client.portal is not None
        change = {"type": "lesson_setting", "setting": "quizzing", "value": "free"}
        details = {
            "summary": "Free answers",
            "items": [
                {
                    "id": "item-1",
                    "change": change,
                    "snapshot": {"kind": "setting", "value": "choice"},
                    "preview": {
                        "kind": "setting",
                        "current": "choice",
                        "proposed": "free",
                    },
                }
            ],
        }

        async def seed() -> str:
            turns = app.state.turn_service
            session_id = await chat_session(turns)
            await turns.entries_store.append(
                session_id,
                [
                    ToolResultEntry(
                        tool_call_id=call_id,
                        tool_name="propose_settings_change",
                        text="Shown",
                        details=details,
                    )
                    for call_id in ("one", "two")
                ],
            )
            return session_id

        base = f"/api/sessions/{client.portal.call(seed)}/settings-proposals"
        applied = client.post(f"{base}/one/apply", json={"item_ids": ["item-1"]})
        assert applied.status_code == 200
        assert applied.json() == {
            "tool_call_id": "one",
            "items": [{"id": "item-1", "status": "applied"}],
        }
        assert client.get("/api/settings").json()["quizzing"] == "free"
        again = client.post(f"{base}/one/apply", json={"item_ids": ["item-1"]})
        assert again.status_code == 409 and again.json()["error"]
        assert client.post(f"{base}/one/dismiss").status_code == 409
        unticked = client.post(f"{base}/two/apply", json={"item_ids": []})
        assert unticked.status_code == 400
        assert client.post(f"{base}/two/apply", json={}).status_code == 400
        assert client.post(f"{base}/nope/dismiss").status_code == 404
        dismissed = client.post(f"{base}/two/dismiss")
        assert dismissed.json()["items"] == [{"id": "item-1", "status": "dismissed"}]


def test_applying_and_removing_math_symbols_with_stale_check(tmp_path: Path):
    async def check(lesson: Lesson):
        assert await lesson.statuses("item-1", "item-2") == ["applied", "applied"]
        saved = (await lesson.turns.settings_store.read()).math_symbols
        assert [s.model_dump() for s in saved] == [
            {
                "name": "entails",
                "latex": "\\models",
                "aliases": ["semantic entailment"],
            },
            {"name": "proves", "latex": "\\vdash", "aliases": ["derives"]},
        ]

    run(
        tmp_path / "apply",
        [
            {
                "type": "math_symbol_set",
                "name": "entails",
                "latex": "\\models",
                "aliases": ["semantic entailment"],
            },
            {
                "type": "math_symbol_set",
                "name": "proves",
                "latex": "\\vdash",
                "aliases": ["derives"],
            },
        ],
        check,
    )

    async def check_stale_and_remove(lesson: Lesson):
        await lesson.turns.settings_store.write(
            Settings.model_validate(
                {
                    "math_symbols": [
                        {
                            "name": "already there",
                            "latex": "\\models",
                            "aliases": ["models"],
                        }
                    ]
                }
            ),
            fields={"math_symbols"},
        )
        outcome = await lesson.apply("item-1")
        assert isinstance(outcome, ProposalOutcome)
        (item,) = outcome.items
        assert item.status == "stale"
        assert item.current == {
            "name": "already there",
            "latex": "\\models",
            "aliases": ["models"],
        }

    run(
        tmp_path / "stale",
        [
            {
                "type": "math_symbol_set",
                "name": "entails",
                "latex": "\\models",
                "aliases": [],
            }
        ],
        check_stale_and_remove,
    )


def test_applying_and_clearing_folder_instructions_with_stale_and_deleted_checks(
    tmp_path: Path,
):
    def make_folder(instructions: str | None = None) -> SourceFolder:
        return SourceFolder(
            id="f_phys",
            name="Physics",
            parent_id=None,
            created_at="2026-01-01T00:00:00Z",
            instructions=instructions,
        )

    async def apply_set():
        async with proposed(
            tmp_path / "set",
            {
                "type": "folder_instructions",
                "folder_id": "f_phys",
                "instructions": "Use SI units.",
            },
            folders=[make_folder()],
        ) as lesson:
            queue: asyncio.Queue = asyncio.Queue()
            lesson.turns.notifications.subscribers.add(queue)
            try:
                assert await lesson.statuses("item-1") == ["applied"]
            finally:
                lesson.turns.notifications.subscribers.discard(queue)
            events: list[str] = []
            while not queue.empty():
                events.append(queue.get_nowait().type)
            assert "graph-changed" in events
            ledger = await lesson.turns.graph_store.read()
            assert ledger.organization.folders[0].instructions == "Use SI units."
            (marker,) = await lesson.markers()
            assert "set folder instructions for 'Physics'" in marker.content

    async def apply_clear():
        async with proposed(
            tmp_path / "clear",
            {
                "type": "folder_instructions",
                "folder_id": "f_phys",
                "instructions": "",
            },
            folders=[make_folder("Use SI units.")],
        ) as lesson:
            assert await lesson.statuses("item-1") == ["applied"]
            ledger = await lesson.turns.graph_store.read()
            assert ledger.organization.folders[0].instructions is None
            (marker,) = await lesson.markers()
            assert "clear folder instructions for 'Physics'" in marker.content

    async def stale_edited():
        async with proposed(
            tmp_path / "stale_edited",
            {
                "type": "folder_instructions",
                "folder_id": "f_phys",
                "instructions": "Answer in German.",
            },
            folders=[make_folder("Use SI units.")],
        ) as lesson:
            async with lesson.turns.graph_store.transaction() as ledger:
                ledger.organization.folders[0].instructions = "Edited elsewhere."
            outcome = await lesson.apply("item-1")
            assert isinstance(outcome, ProposalOutcome)
            (item,) = outcome.items
            assert item.status == "stale"
            assert item.current == {
                "deleted": False,
                "instructions": "Edited elsewhere.",
            }
            (marker,) = await lesson.markers()
            assert "Edited elsewhere." not in marker.content
            assert '"has_instructions": true' in marker.content

    async def stale_deleted():
        async with proposed(
            tmp_path / "stale_deleted",
            {
                "type": "folder_instructions",
                "folder_id": "f_phys",
                "instructions": "Answer in German.",
            },
            folders=[make_folder("Use SI units.")],
        ) as lesson:
            async with lesson.turns.graph_store.transaction() as ledger:
                ledger.organization.folders.clear()
            outcome = await lesson.apply("item-1")
            assert isinstance(outcome, ProposalOutcome)
            (item,) = outcome.items
            assert item.status == "stale"
            assert item.current == {"deleted": True}

    asyncio.run(apply_set())
    asyncio.run(apply_clear())
    asyncio.run(stale_edited())
    asyncio.run(stale_deleted())
