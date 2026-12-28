import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import Agent
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    BinaryContent,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)

from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.graph.costs import subscription_provider
from verstehen.providers.accounts import Account, AccountUnavailable
from verstehen.providers.antigravity import binary
from verstehen.providers.antigravity.adapter import (
    ACCOUNT_ID,
    AntigravityAccountAdapter,
    group_models,
)
from verstehen.providers.antigravity.binary import (
    resolve_binary as real_resolve_binary,
)
from verstehen.providers.antigravity.client import AvailableModel
from verstehen.providers.antigravity.render import (
    message_key,
    render_messages,
    render_prompt,
    split_tail,
)
from verstehen.providers.policy import ProviderPolicy
from verstehen.store.database import open_database
from verstehen.store.migrate import migrate
from verstehen.store.settings import ModelPick, SettingsStore
from verstehen.store.settings import Settings as StoredSettings

PICK = {"account": "antigravity", "model": "gemini-4-neon", "thinking_level": "low"}


def test_levels_of_one_model_become_one_catalog_model_with_thinking_levels():
    available = [
        AvailableModel("gemini-4-neon-low", "Gemini 4 Neon (Low)"),
        AvailableModel("gemini-4-neon-high", "Gemini 4 Neon (High)"),
        AvailableModel("gemini-4-neon-medium", "Gemini 4 Neon (Medium)"),
        AvailableModel("gemini-pro-orchestrator", "Orchestrator"),
    ]
    neon, orchestrator = group_models(available)
    assert (neon.id, neon.name) == ("gemini-4-neon", "Gemini 4 Neon")
    assert neon.thinking_levels == ["low", "medium", "high"]
    assert neon.default_thinking_level == "medium"
    assert neon.context_limit == 1_048_576 and neon.accepts_images
    assert orchestrator.thinking_levels == []
    assert orchestrator.default_thinking_level is None


def test_account_is_not_installed_without_the_executable(tmp_path: Path):
    adapter = AntigravityAccountAdapter(tmp_path / "missing")
    [account] = asyncio.run(adapter.accounts())
    assert (account.id, account.state) == (ACCOUNT_ID, "not_installed")
    assert account.session_kinds is None
    with pytest.raises(AccountUnavailable) as error:
        asyncio.run(adapter.models(account))
    assert error.value.state == "not_installed"


def test_account_is_untested_until_models_are_listed_then_ready(fake_agy):
    adapter = AntigravityAccountAdapter(fake_agy())

    async def scenario():
        [account] = await adapter.accounts()
        assert account.state == "untested"
        models = await adapter.models(account)
        assert [model.id for model in models] == [
            "gemini-4-neon",
            "gemini-4-carbon",
            "gemini-pro-orchestrator",
        ]
        assert (await adapter.accounts())[0].state == "ready"
        adapter.forget_models()
        assert (await adapter.accounts())[0].state == "untested"

    asyncio.run(scenario())


def test_an_agy_that_wants_a_sign_in_makes_the_account_need_one(fake_agy):
    adapter = AntigravityAccountAdapter(fake_agy("--sign-in-required"))

    async def scenario():
        [account] = await adapter.accounts()
        with pytest.raises(AccountUnavailable) as error:
            await adapter.models(account)
        assert error.value.state == "needs_sign_in"
        [account] = await adapter.accounts()
        assert (account.state, account.reason) == (
            "needs_sign_in",
            str(error.value),
        )
        adapter.forget_models()
        assert (await adapter.accounts())[0].state == "untested"

    asyncio.run(scenario())


def test_an_agy_login_kept_in_a_file_signs_the_account_in(fake_agy):
    adapter = AntigravityAccountAdapter(fake_agy("--login-file-required"))
    login = binary.login_file()

    async def scenario():
        [account] = await adapter.accounts()
        with pytest.raises(AccountUnavailable) as error:
            await adapter.models(account)
        assert error.value.state == "needs_sign_in"
        login.parent.mkdir()
        login.write_text("login")
        adapter.forget_models()
        assert await adapter.models(account)
        assert (await adapter.accounts())[0].state == "ready"

    asyncio.run(scenario())
    assert login.read_text() == "login"


def test_initialize_failure_is_an_account_refresh_error_and_other_models_are_saved(
    tmp_path: Path, fake_agy
):
    script = tmp_path / "script.json"
    script.write_text("[]")
    app = create_app(
        Settings(
            tmp_path,
            fake_model_script=script,
            agy_command=fake_agy("--initialize-error"),
        )
    )
    with TestClient(app, base_url="http://localhost") as client:
        assert client.post("/api/models/refresh").status_code == 204
        accounts = client.get("/api/models").json()["accounts"]
        agy = next(entry for entry in accounts if entry["account"]["id"] == ACCOUNT_ID)
        assert "Antigravity refused initialization" in agy["refresh_error"]
        assert "Initialization failed" in agy["refresh_error"]
        assert agy["models"] == []
        assert any(entry["models"] for entry in accounts if entry != agy)


def test_first_successful_refresh_saves_the_ready_account_with_its_models(
    tmp_path: Path, fake_agy
):
    script = tmp_path / "script.json"
    script.write_text("[]")
    settings = Settings(tmp_path, fake_model_script=script, agy_command=fake_agy())
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        assert client.post("/api/models/refresh").status_code == 204
        accounts = client.get("/api/models").json()["accounts"]
        agy = next(entry for entry in accounts if entry["account"]["id"] == ACCOUNT_ID)
        assert agy["account"]["state"] == "ready"
        assert agy["models"] and agy["refresh_error"] is None
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        accounts = client.get("/api/models").json()["accounts"]
        agy = next(entry for entry in accounts if entry["account"]["id"] == ACCOUNT_ID)
        assert agy["account"]["state"] == "ready"
        assert agy["models"]


def test_the_executable_is_found_on_path_or_in_local_bin(tmp_path: Path):
    local = tmp_path / ".local/bin"
    local.mkdir(parents=True)
    (local / "agy").write_text("#!/bin/sh\n")
    (local / "agy").chmod(0o755)
    assert real_resolve_binary({"PATH": ""}, tmp_path) == local / "agy"
    assert real_resolve_binary({"PATH": str(local)}, tmp_path / "x") == local / "agy"
    assert real_resolve_binary({"PATH": "/nonexistent"}, tmp_path / "x") is None


def test_a_model_answers_a_plain_request_and_requires_mcp_host_for_tools(fake_agy):
    adapter = AntigravityAccountAdapter(fake_agy())

    async def scenario():
        [account] = await adapter.accounts()
        await adapter.models(account)
        model = await adapter.build_model(account, ModelPick.model_validate(PICK))
        agent = Agent(model, instructions="Be brief.")
        result = await agent.run("THINK hmm\nSAY hello")
        assert result.output == "hello\n"
        thinking = [
            part.content
            for message in result.all_messages()
            for part in getattr(message, "parts", [])
            if part.part_kind == "thinking"
        ]
        assert thinking == ["hmm"]
        assert result.usage.output_tokens == 7

        @agent.tool_plain
        def lookup() -> str:
            return "x"

        with pytest.raises(UserError, match="MCP server"):
            await agent.run("hi")

    asyncio.run(scenario())


def test_a_model_runs_tools_images_and_structured_output_over_mcp(
    tmp_path: Path, fake_agy
):
    from pydantic import BaseModel
    from pydantic_ai.tools import ToolReturn

    from backend.tests.session.test_antigravity_turn import running_app

    class Answer(BaseModel):
        value: str

    async def scenario():
        async with running_app(tmp_path, fake_agy()) as app:
            service = app.state.antigravity_service
            adapter = AntigravityAccountAdapter(fake_agy(), mcp_host=service)
            [account] = await adapter.accounts()
            await adapter.models(account)
            model = await adapter.build_model(account, ModelPick.model_validate(PICK))

            called: list[str] = []

            async def render_chart(topic: str) -> ToolReturn[str]:
                called.append(f"chart:{topic}")
                return ToolReturn(
                    return_value=f"Rendered {topic}",
                    content=[
                        "Look at this chart.",
                        BinaryContent(data=b"\x89PNG", media_type="image/png"),
                    ],
                )

            async def fetch_note(name: str) -> str:
                called.append(f"note:{name}")
                return f"Note {name}"

            agent = Agent(
                model,
                system_prompt="You are a helper.",
                tools=[render_chart, fetch_note],
            )
            async with model:
                result = await agent.run(
                    'PCALL render_chart {"topic": "waves"}\n'
                    'PCALL fetch_note {"name": "a"}\n'
                    "SAY Finished."
                )
            assert "Finished." in result.output
            assert sorted(called) == ["chart:waves", "note:a"]
            assert service.ephemeral == {}

            structured = Agent(model, instructions="Return JSON.", output_type=Answer)
            async with model:
                out = await structured.run('CALL final_result {"value": "42"}')
            assert out.output == Answer(value="42")
            assert service.ephemeral == {}

    asyncio.run(scenario())
    log = [
        json.loads(line) for line in (tmp_path / "agy.jsonl").read_text().splitlines()
    ]
    new_sessions = [entry for entry in log if entry["event"] == "new_session"]
    assert any(
        "You are a helper." in (entry.get("agent") or "") for entry in new_sessions
    )


def test_each_request_starts_its_own_process_with_the_instructions(
    fake_agy, tmp_path: Path
):
    adapter = AntigravityAccountAdapter(fake_agy())

    async def scenario():
        [account] = await adapter.accounts()
        await adapter.models(account)
        model = await adapter.build_model(account, ModelPick.model_validate(PICK))
        agent = Agent(model, instructions="Be brief and kind.")
        await agent.run("SAY a")
        await agent.run("SAY b")

    asyncio.run(scenario())
    sessions = [
        json.loads(line)
        for line in (tmp_path / "agy.jsonl").read_text().splitlines()
        if '"new_session"' in line
    ]
    assert len(sessions) == 3
    assert "Be brief and kind." in sessions[1]["agent"]
    assert len({item["pid"] for item in sessions}) == 3


def test_history_renders_as_a_labelled_transcript_before_the_new_message():
    history = [
        ModelRequest(parts=[UserPromptPart("Hi")]),
        ModelResponse(parts=[TextPart("Hello"), ToolCallPart("look", {"q": 1}, "c1")]),
        ModelRequest(parts=[ToolReturnPart("look", "found", "c1")]),
        ModelResponse(parts=[TextPart("Done")]),
    ]
    new = [ModelRequest(parts=[UserPromptPart("Next")])]
    first, tail = split_tail([*history, *new])
    assert len(first) == 4 and len(tail) == 1
    text = "".join(block["text"] for block in render_prompt(first, tail))
    assert text.startswith("Earlier in this conversation")
    assert "User:\nHi" in text
    assert 'Assistant called look with {"q": 1}' in text
    assert "Result of look (success):\nfound" in text
    assert text.endswith("The new message:\n\nNext")


def test_a_prompt_without_history_is_just_the_message_and_images_are_blocks():
    image = BinaryContent(b"\x89PNG", media_type="image/png")
    new = [ModelRequest(parts=[UserPromptPart(["Look", image])])]
    blocks = render_prompt([], new)
    assert blocks[0] == {"type": "text", "text": "Look"}
    assert blocks[1]["type"] == "image" and blocks[1]["mimeType"] == "image/png"
    assert render_prompt([], []) == [{"type": "text", "text": "Continue."}]


def test_message_keys_differ_by_content_and_ignore_nothing_visible():
    one = ModelRequest(parts=[UserPromptPart("a")])
    assert message_key(one) == message_key(ModelRequest(parts=[UserPromptPart("a")]))
    assert message_key(one) != message_key(ModelRequest(parts=[UserPromptPart("b")]))
    assert render_messages([one], labelled=False)[0]["text"].startswith("a")


def test_sessions_and_all_slots_accept_antigravity(tmp_path: Path, fake_agy):
    script = tmp_path / "script.json"
    script.write_text("[]")
    app = create_app(
        Settings(tmp_path, fake_model_script=script, agy_command=fake_agy())
    )
    with TestClient(app, base_url="http://localhost") as client:
        for kind in ("teach", "practice", "chat"):
            created = client.post("/api/sessions", json={"kind": kind, "model": PICK})
            assert created.status_code == 200
            session_id = created.json()["id"]
            assert (
                client.patch(
                    f"/api/sessions/{session_id}", json={"model": PICK}
                ).status_code
                == 200
            )
        for slot in ("strong", "cheap", "vision"):
            assert (
                client.put(f"/api/settings/models/{slot}", json=PICK).status_code == 200
            )
        assert client.post("/api/settings/default-model", json=PICK).status_code == 200
        assert (
            client.put(
                "/api/settings",
                json={"models": {"strong": PICK, "cheap": PICK, "vision": PICK}},
            ).status_code
            == 200
        )
        models = client.get("/api/settings").json()["models"]
        assert models == {"strong": PICK, "cheap": PICK, "vision": PICK}


def test_background_use_follows_the_antigravity_switch(tmp_path: Path):
    async def scenario():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            settings_store = SettingsStore(database)
            policy = ProviderPolicy(settings_store)
            account = Account(id=ACCOUNT_ID, kind="antigravity", label="Antigravity")
            assert await policy.admit("background", account)
            await settings_store.write(
                StoredSettings.model_validate({"background": {"antigravity": False}})
            )
            assert not await policy.admit("background", account)
            assert await policy.admit("foreground", account)

    asyncio.run(scenario())


def test_antigravity_usage_is_labelled_as_a_subscription_plan():
    assert subscription_provider(ACCOUNT_ID) == "Antigravity"


@pytest.mark.parametrize("phase", ["initialize", "session/new", "session/set_model"])
def test_startup_has_one_deadline_and_tears_down_the_process(
    fake_agy, monkeypatch: pytest.MonkeyPatch, phase: str
):
    from verstehen.providers.antigravity import client

    closed = []
    deadlines = []
    reached = []
    close = client.AgyProcess.close
    request = client.AgyProcess.request
    timeout = asyncio.timeout

    def track_timeout(delay):
        deadline = timeout(delay)
        if delay == client.START_SECONDS:
            deadlines.append(deadline)
        return deadline

    async def expire_at_phase(self, method, params):
        if method == phase:
            reached.append(method)
            assert len(deadlines) == 1
            deadlines[0].reschedule(asyncio.get_running_loop().time())
        return await request(self, method, params)

    async def track_close(self):
        await close(self)
        closed.append(self)

    monkeypatch.setattr(asyncio, "timeout", track_timeout)
    monkeypatch.setattr(client.AgyProcess, "request", expire_at_phase)
    monkeypatch.setattr(client.AgyProcess, "close", track_close)

    async def scenario():
        with pytest.raises(TimeoutError):
            await client.AgyProcess.start(
                fake_agy("--stall", phase),
                "test",
                client.AgyListener(),
                model_id="gemini-4-neon-low",
            )
        assert len(closed) == 1
        assert reached == [phase] and deadlines[0].expired()
        assert closed[0].process.returncode is not None
        assert closed[0].directory is None

    asyncio.run(scenario())


def test_a_one_shot_request_has_a_total_deadline(
    fake_agy, monkeypatch: pytest.MonkeyPatch
):
    from verstehen.providers.antigravity import model

    monkeypatch.setattr(model, "REQUEST_SECONDS", 0.3)

    async def scenario():
        agy = model.AntigravityModel(
            fake_agy("--stall", "session/prompt"), "gemini-4-neon", "low"
        )
        with pytest.raises(TimeoutError):
            await Agent(agy).run("SAY hello")

    asyncio.run(scenario())


def test_prompt_signals_its_write_while_the_reply_is_pending(fake_agy):
    from verstehen.providers.antigravity.client import AgyListener, AgyProcess

    async def scenario():
        agy = await AgyProcess.start(
            fake_agy("--stall", "session/prompt"), "test", AgyListener()
        )
        written = asyncio.Event()
        prompt = asyncio.create_task(
            agy.prompt([{"type": "text", "text": "test"}], written)
        )
        try:
            await asyncio.wait_for(written.wait(), timeout=2)
            assert not prompt.done()
        finally:
            prompt.cancel()
            await asyncio.gather(prompt, return_exceptions=True)
            await agy.close()

    asyncio.run(scenario())


def test_permission_without_allow_once_never_accepts_the_call():
    from verstehen.providers.antigravity.client import AgyListener, AgyProcess

    class Listener(AgyListener):
        accepted = False

        async def permit(self, call):
            self.accepted = True
            return True

    listener = Listener()
    agy = AgyProcess(listener)
    response = asyncio.run(
        agy.permission(
            {
                "toolCall": {"toolCallId": "c1", "name": "mcp_verstehen_list_prompts"},
                "options": [{"optionId": "deny", "kind": "reject_once"}],
            }
        )
    )
    assert not listener.accepted
    assert response["outcome"] == {"outcome": "selected", "optionId": "deny"}


@pytest.mark.parametrize("state", ["not_installed", "needs_sign_in", "untested"])
def test_forbidden_targets_are_refused_before_any_model_listing(
    tmp_path: Path, fake_agy, monkeypatch: pytest.MonkeyPatch, state: str
):
    async def accounts(self):
        return [
            Account(
                id="antigravity",
                kind="antigravity",
                label="Antigravity",
                state=state,
                session_kinds=["chat", "teach", "practice"],
            )
        ]

    async def models(self, account):
        pytest.fail("A forbidden target must not fetch models")

    monkeypatch.setattr(AntigravityAccountAdapter, "accounts", accounts)
    monkeypatch.setattr(AntigravityAccountAdapter, "models", models)
    script = tmp_path / "script.json"
    script.write_text("[]")
    settings = Settings(tmp_path, fake_model_script=script, agy_command=fake_agy())
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        for slot in ("cheap", "vision"):
            response = client.put(f"/api/settings/models/{slot}", json=PICK)
            assert response.status_code == 400
            assert "Main slot only" in response.json()["error"]


def test_a_settings_proposal_accepts_antigravity_for_all_slots_and_blocks_restricted(
    tmp_path: Path,
):
    from verstehen.teaching.chat import ChatAccountCatalog, ChatCatalogModel
    from verstehen.teaching.chat.proposals import (
        LiveState,
        ModelSlotChange,
        ProposalRefused,
        check_model_slot,
    )

    antigravity = ChatAccountCatalog(
        account_id="antigravity",
        label="Antigravity",
        usable=True,
        models=[ChatCatalogModel(id="gemini-4-neon", name="Neon", accepts_images=True)],
        session_kinds=None,
    )
    restricted = ChatAccountCatalog(
        account_id="restricted",
        label="Restricted",
        usable=True,
        models=[ChatCatalogModel(id="m1", name="M1")],
        session_kinds=["chat", "teach", "practice"],
    )
    live = LiveState(
        settings=StoredSettings(),
        prompt_switches={},
        data_dir=tmp_path,
        catalog=[antigravity, restricted],
        mcp=None,
    )
    for slot in ("strong", "cheap", "vision"):
        check_model_slot(
            ModelSlotChange.model_validate(
                {
                    "type": "model_slot",
                    "slot": slot,
                    "account": "antigravity",
                    "model": "gemini-4-neon",
                }
            ),
            live,
        )
        restricted_change = ModelSlotChange.model_validate(
            {
                "type": "model_slot",
                "slot": slot,
                "account": "restricted",
                "model": "m1",
            }
        )
        if slot == "strong":
            check_model_slot(restricted_change, live)
        else:
            with pytest.raises(ProposalRefused, match="Main slot only"):
                check_model_slot(restricted_change, live)


def test_antigravity_add_content_separates_adjacent_text_items():
    from pydantic_ai.messages import BinaryContent

    from verstehen.providers.antigravity.render import add_content

    blocks: list[dict[str, object]] = []
    add_content(
        blocks,
        [
            '{"kind":"ask","text":"done"}',
            "Answer images:",
            BinaryContent(data=b"png", media_type="image/png"),
        ],
    )
    assert blocks[0] == {
        "type": "text",
        "text": '{"kind":"ask","text":"done"}\nAnswer images:',
    }
    assert blocks[1]["type"] == "image"
