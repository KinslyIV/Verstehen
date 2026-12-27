import asyncio
import json
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic_ai import Agent

from backend.tests.sync.test_server_setup import (
    connect_laptop_to_server,
    laptop_and_servers,
    laptop_client,
)
from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.graph.costs import subscription_provider
from verstehen.providers.accounts import AccountUnavailable
from verstehen.providers.codex import adapter as codex_adapter
from verstehen.providers.codex import sign_in as codex_sign_in
from verstehen.providers.codex.adapter import ACCOUNT_ID, CodexAccountAdapter
from verstehen.providers.codex.client import CodexProcess
from verstehen.providers.codex.model import CodexModel
from verstehen.providers.codex.sign_in import CodexSignInBusy, CodexSignInService
from verstehen.providers.policy import ProviderPolicy
from verstehen.store.database import open_database
from verstehen.store.migrate import migrate
from verstehen.store.settings import ModelPick, SettingsStore
from verstehen.store.settings import Settings as StoredSettings

PICK = {"account": "codex", "model": "gpt-fake", "thinking_level": "low"}


@asynccontextmanager
async def running(tmp_path: Path, fake_codex, *, signed_in: bool = True):
    """The adapter on the fake Codex, with the sign-in service Settings uses."""
    if signed_in:
        fake_codex.sign_in(tmp_path / "codex-data/codex")
    invalidated: list[str] = []
    adapter = CodexAccountAdapter(
        tmp_path / "codex-data", fake_codex.command, invalidated.append
    )
    service = CodexSignInService(adapter)
    try:
        yield adapter, service, invalidated
    finally:
        await service.close()
        await adapter.close()


async def state(adapter: CodexAccountAdapter) -> str:
    return (await adapter.accounts())[0].state


async def ended(service: CodexSignInService, sign_in_id: str):
    async with asyncio.timeout(10):
        while True:
            sign_in = service.status(sign_in_id)
            assert sign_in is not None
            if sign_in.status != "pending":
                return sign_in
            await asyncio.sleep(0.01)


def app_client(tmp_path: Path, fake_codex, *, signed_in: bool = True) -> TestClient:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    if signed_in:
        fake_codex.sign_in(data_dir / "codex")
    script = tmp_path / "script.json"
    script.write_text("[]")
    settings = Settings(
        data_dir, fake_model_script=script, codex_command=fake_codex.command
    )
    return TestClient(create_app(settings), base_url="http://localhost")


@pytest.mark.parametrize(
    ("version", "expected", "usable"),
    [
        (None, "not_installed", False),
        ("0.150.0", "too_old", False),
        ("0.177.3", "untested", True),
        ("0.999.0", "untested", True),
    ],
)
def test_the_account_reports_its_program_without_starting_codex(
    tmp_path: Path, fake_codex, version, expected, usable
):
    if version is None:
        fake_codex.command.unlink()
    else:
        fake_codex.install("--fake-version", version)

    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            [account] = await adapter.accounts()
            assert (account.id, account.kind, account.label) == (
                ACCOUNT_ID,
                "codex",
                "Codex",
            )
            assert (account.state, account.usable) == (expected, usable)
            assert account.session_kinds is None
            assert (account.reason is None) == (version == "0.177.3")
            if not usable:
                with pytest.raises(AccountUnavailable) as error:
                    await adapter.models(account)
                assert error.value.state == expected

    asyncio.run(scenario())
    assert fake_codex.servers() == []


def test_without_a_login_the_account_needs_sign_in_and_codex_stays_off(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex, signed_in=False) as (adapter, _, _):
            [account] = await adapter.accounts()
            assert account.state == "needs_sign_in"
            with pytest.raises(AccountUnavailable) as error:
                await adapter.models(account)
            assert error.value.state == "needs_sign_in"

    asyncio.run(scenario())
    assert fake_codex.servers() == []


def test_models_carry_levels_images_and_the_limit_from_before_our_patch(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            [account] = await adapter.accounts()
            model, text_only = await adapter.models(account)
            assert (model.id, model.name) == ("gpt-fake", "GPT Fake")
            assert model.thinking_levels == ["low", "medium", "high", "xhigh", "max"]
            assert model.default_thinking_level == "medium"
            assert model.accepts_images and not text_only.accepts_images
            assert model.context_limit == 272_000 * 95 // 100
            assert await adapter.context_limit(account, "gpt-fake") == 258_400
            assert await state(adapter) == "ready"
            assert await adapter.models(account) == [model, text_only]
            assert len(fake_codex.requests("model/list")) == 1
            adapter.forget_models()
            assert await state(adapter) == "untested"
            await adapter.models(account)
            assert len(fake_codex.requests("model/list")) == 2

    asyncio.run(scenario())
    assert len(fake_codex.servers()) == 2


def test_listing_models_stops_codex_when_nothing_else_uses_it(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            [account] = await adapter.accounts()
            await adapter.models(account)
            assert adapter.client.current is None
            async with asyncio.timeout(5):
                while adapter.client.processes:
                    await asyncio.sleep(0.01)
            assert adapter.client.failures == 0

    asyncio.run(scenario())
    assert len(fake_codex.servers()) == 1


def test_listing_models_keeps_codex_running_for_an_open_thread(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            [account] = await adapter.accounts()
            await adapter.models(account)
            thread = await adapter.client.start_thread("gpt-fake", "base", [])
            adapter.forget_models()
            await adapter.models(account)
            assert thread.alive and adapter.client.current is thread.process
            await thread.unsubscribe()
            thread.forget()

    asyncio.run(scenario())


def test_listing_models_keeps_codex_running_for_a_pending_sign_in(
    tmp_path: Path, fake_codex
):
    login = tmp_path / "login-finished"
    fake_codex.install("--fake-login", "ok", "--fake-login-file", str(login))

    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, service, _):
            started = await service.start()
            [account] = await adapter.accounts()
            await adapter.models(account)
            assert service.pending
            assert adapter.client.current is service.process
            login.touch()
            assert (await ended(service, started.sign_in_id)).status == "completed"
            await adapter.models(account)
            assert adapter.client.current is None

    asyncio.run(scenario())


@pytest.mark.parametrize("outcome", ["ok", "refused"])
def test_a_sign_in_that_ends_at_once_does_not_keep_codex_running(
    tmp_path: Path, fake_codex, outcome
):
    fake_codex.install("--fake-login", outcome)

    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, service, _):
            started = await service.start()
            await ended(service, started.sign_in_id)
            [account] = await adapter.accounts()
            await adapter.models(account)
            assert adapter.client.current is None

    asyncio.run(scenario())


def test_replacing_codex_does_not_interrupt_a_sign_in_that_is_starting(
    tmp_path: Path, fake_codex, monkeypatch: pytest.MonkeyPatch
):
    fake_codex.install("--fake-login", "ok")

    async def scenario():
        async with running(tmp_path, fake_codex, signed_in=False) as context:
            adapter, service, _ = context
            request = CodexProcess.request

            async def replaced_meanwhile(process, method, **params):
                if method == "account/login/start":
                    await adapter.client.retire()
                    await asyncio.sleep(0.2)
                return await request(process, method, **params)

            monkeypatch.setattr(CodexProcess, "request", replaced_meanwhile)
            started = await service.start()
            assert (await ended(service, started.sign_in_id)).status == "completed"
            async with asyncio.timeout(5):
                while adapter.client.processes:
                    await asyncio.sleep(0.01)

    asyncio.run(scenario())


def test_a_login_codex_no_longer_accepts_needs_sign_in_until_refreshed(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            adapter.auth_file.write_text("null")
            [account] = await adapter.accounts()
            with pytest.raises(AccountUnavailable) as error:
                await adapter.models(account)
            assert error.value.state == "needs_sign_in"
            assert await state(adapter) == "needs_sign_in"
            fake_codex.sign_in(adapter.client.home)
            adapter.forget_models()
            assert len(await adapter.models(account)) == 2

    asyncio.run(scenario())


def test_codex_that_does_not_start_is_a_temporary_failure(tmp_path: Path, fake_codex):
    fake_codex.install("--fake-crash-on-start")

    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            [account] = await adapter.accounts()
            with pytest.raises(AccountUnavailable) as error:
                await adapter.models(account)
            assert error.value.state == "unavailable"

    asyncio.run(scenario())


def test_updating_codex_lists_models_again_while_an_open_question_keeps_its_process(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            [account] = await adapter.accounts()
            await adapter.models(account)
            old = await adapter.client.start_thread("gpt-fake", "base", [])
            fake_codex.install("--fake-version", "0.178.0")
            await adapter.models(account)
            assert adapter.cached is not None and adapter.cached.version == "0.178.0"
            [updated] = await adapter.accounts()
            assert updated.state == "untested" and "0.178.0" in (updated.reason or "")
            new = await adapter.client.start_thread("gpt-fake", "base", [])
            assert old.alive and old.process is not new.process
            await old.unsubscribe()
            old.forget()

    asyncio.run(scenario())


def test_a_refresh_drops_idle_conversations_of_the_replaced_process(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            [account] = await adapter.accounts()
            await adapter.models(account)
            model = await adapter.build_model(account, ModelPick.model_validate(PICK))
            async with Agent(model).run_stream("Hi", conversation_id="lesson") as reply:
                assert await reply.get_output() == "Fake Codex reply."
            assert list(adapter.pool.conversations) == ["lesson"]
            models = tmp_path / "models.json"
            models.write_text(json.dumps([{"slug": "new", "visibility": "list"}]))
            fake_codex.install("--fake-models", str(models))
            adapter.forget_models()
            assert [item.id for item in await adapter.models(account)] == ["new"]
            assert adapter.pool.conversations == {}

    asyncio.run(scenario())


def test_built_models_share_one_process_and_unknown_ones_are_refused(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            [account] = await adapter.accounts()
            pick = ModelPick.model_validate(PICK)
            with pytest.raises(AccountUnavailable):
                await adapter.build_model(account, pick)
            await adapter.models(account)
            model = await adapter.build_model(account, pick)
            assert isinstance(model, CodexModel)
            assert model.client is adapter.client and model.pool is adapter.pool
            assert model.thinking_level == "low"
            assert model.profile.get("context_window") == 258_400
            listing = len(fake_codex.servers())
            await Agent(model).run("Hello")
            await Agent(model).run("Hello again")
            assert len(fake_codex.servers()) == listing + 1
            with pytest.raises(AccountUnavailable):
                await adapter.build_model(
                    account, pick.model_copy(update={"model": "gone"})
                )

    asyncio.run(scenario())


def test_a_device_code_sign_in_makes_the_models_available(tmp_path: Path, fake_codex):
    fake_codex.install("--fake-login", "ok", "--fake-login-seconds", "0.5")

    async def scenario():
        async with running(tmp_path, fake_codex, signed_in=False) as context:
            adapter, service, invalidated = context
            assert not (await service.binary_status()).signed_in
            started = await service.start()
            assert adapter.client.home.stat().st_mode & 0o777 == 0o700
            assert started.status == "pending" and started.user_code == "FAKE-CODE"
            assert started.verification_url.startswith("https://")
            assert "FAKE-CODE" not in repr(started)
            status = await service.binary_status()
            assert status.sign_in == started and not status.signed_in
            assert (await ended(service, started.sign_in_id)).status == "completed"
            assert invalidated == [ACCOUNT_ID]
            status = await service.binary_status()
            assert status.signed_in and status.sign_in is None
            [account] = await adapter.accounts()
            assert len(await adapter.models(account)) == 2

    asyncio.run(scenario())


def test_an_immediate_outcome_is_not_missed(tmp_path: Path, fake_codex):
    fake_codex.install("--fake-login", "refused")

    async def scenario():
        async with running(tmp_path, fake_codex, signed_in=False) as context:
            adapter, service, _ = context
            started = await service.start()
            failed = await ended(service, started.sign_in_id)
            assert (failed.status, failed.error) == ("failed", "Sign-in was refused.")
            assert await state(adapter) == "needs_sign_in"

    asyncio.run(scenario())


def test_only_one_sign_in_is_pending_and_a_cancelled_one_frees_the_place(
    tmp_path: Path, fake_codex
):
    async def scenario():
        async with running(tmp_path, fake_codex, signed_in=False) as (_, service, _):
            first, second = await asyncio.gather(
                service.start(), service.start(), return_exceptions=True
            )
            assert isinstance(second, CodexSignInBusy)
            assert not isinstance(first, BaseException)
            with pytest.raises(CodexSignInBusy):
                await service.start()
            cancelled = await service.cancel(first.sign_in_id)
            assert cancelled is not None and cancelled.status == "cancelled"
            assert await service.cancel("unknown") is None
            again = await service.start()
            await asyncio.sleep(0.1)
            assert again.status == "pending"

    asyncio.run(scenario())
    assert len(fake_codex.requests("account/login/cancel")) == 1


def test_a_sign_in_expires_and_ends_with_its_process(
    tmp_path: Path, fake_codex, monkeypatch: pytest.MonkeyPatch
):
    async def scenario():
        async with running(tmp_path, fake_codex, signed_in=False) as context:
            adapter, service, _ = context
            started = await service.start()
            await adapter.client.reset()
            stopped = await ended(service, started.sign_in_id)
            assert stopped.status == "failed" and "stopped" in (stopped.error or "")
            monkeypatch.setattr(codex_sign_in, "SIGN_IN_SECONDS", 0.05)
            started = await service.start()
            expired = await ended(service, started.sign_in_id)
            assert expired.status == "failed" and "expired" in (expired.error or "")

    asyncio.run(scenario())


@pytest.mark.parametrize("options", [[], ["--fake-logout-fails"]])
def test_signing_out_stops_codex_and_leaves_no_login(
    tmp_path: Path, fake_codex, options
):
    fake_codex.install(*options)

    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, service, invalidated):
            [account] = await adapter.accounts()
            await adapter.models(account)
            await service.sign_out()
            assert adapter.client.processes == set()
            assert not adapter.auth_file.exists()
            assert adapter.cached is None and invalidated == [ACCOUNT_ID]
            assert await state(adapter) == "needs_sign_in"

    asyncio.run(scenario())
    assert len(fake_codex.requests("account/logout")) == 1


def test_signing_out_works_when_codex_was_uninstalled(tmp_path: Path, fake_codex):
    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, service, _):
            fake_codex.command.unlink()
            await service.sign_out()
            assert not adapter.auth_file.exists()

    asyncio.run(scenario())


def test_models_that_answer_too_late_are_a_temporary_failure(
    tmp_path: Path, fake_codex, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(codex_adapter, "MODELS_SECONDS", 0.001)

    async def scenario():
        async with running(tmp_path, fake_codex) as (adapter, _, _):
            with pytest.raises(AccountUnavailable) as error:
                await adapter.models((await adapter.accounts())[0])
            assert error.value.state == "unavailable"

    asyncio.run(scenario())


def test_every_slot_and_session_kind_accepts_codex(tmp_path: Path, fake_codex):
    with app_client(tmp_path, fake_codex) as client:
        assert client.get("/api/models").json()["accounts"] == []
        assert fake_codex.servers() == []
        for slot in ("strong", "cheap", "vision"):
            assert (
                client.put(f"/api/settings/models/{slot}", json=PICK).status_code == 200
            )
        refused = client.put(
            "/api/settings/models/vision", json={**PICK, "model": "gpt-fake-text"}
        )
        assert refused.status_code == 503 and "images" in refused.json()["reason"]
        for kind in ("teach", "practice", "chat"):
            created = client.post("/api/sessions", json={"kind": kind, "model": PICK})
            assert created.status_code == 200
        assert client.post("/api/models/refresh").status_code == 204
        [_, codex] = client.get("/api/models").json()["accounts"]
        assert codex["account"]["state"] == "ready"
        assert [model["id"] for model in codex["models"]] == [
            "gpt-fake",
            "gpt-fake-text",
        ]


def test_a_settings_proposal_accepts_codex_for_every_slot(tmp_path: Path):
    from verstehen.teaching.chat import ChatAccountCatalog, ChatCatalogModel
    from verstehen.teaching.chat.proposals import (
        LiveState,
        ModelSlotChange,
        check_model_slot,
    )

    account = ChatAccountCatalog(
        account_id="codex",
        label="Codex",
        usable=True,
        models=[ChatCatalogModel(id="gpt-fake", name="GPT", accepts_images=True)],
        session_kinds=None,
    )
    live = LiveState(
        settings=StoredSettings(),
        prompt_switches={},
        data_dir=tmp_path,
        catalog=[account],
        mcp=None,
    )
    for slot in ("strong", "cheap", "vision"):
        change = {"type": "model_slot", "slot": slot, **PICK, "thinking_level": None}
        check_model_slot(ModelSlotChange.model_validate(change), live)


def test_background_use_follows_the_codex_switch(tmp_path: Path, fake_codex):
    async def scenario():
        async with (
            running(tmp_path, fake_codex) as (adapter, _, _),
            open_database(tmp_path / "test.db") as database,
        ):
            await migrate(database)
            settings_store = SettingsStore(database)
            policy = ProviderPolicy(settings_store)
            [account] = await adapter.accounts()
            assert await policy.admit("background", account)
            await settings_store.write(
                StoredSettings.model_validate({"background": {"codex": False}})
            )
            assert not (await settings_store.read()).background.codex
            assert not await policy.admit("background", account)
            assert await policy.admit("foreground", account)

    asyncio.run(scenario())


def test_codex_usage_is_labelled_as_a_subscription_plan():
    assert subscription_provider(ACCOUNT_ID) == "Codex"


def test_the_routes_sign_in_cancel_and_sign_out(tmp_path: Path, fake_codex):
    with app_client(tmp_path, fake_codex, signed_in=False) as client:
        status = client.get("/api/accounts/codex").json()
        assert (status["installed"], status["version"], status["state"]) == (
            True,
            "0.177.3",
            "tested",
        )
        assert not status["signed_in"] and status["sign_in"] is None
        assert fake_codex.servers() == []

        started = client.post("/api/accounts/codex/sign-in")
        assert started.status_code == 200
        assert started.headers["cache-control"] == "no-store"
        path = f"/api/accounts/codex/sign-in/{started.json()['sign_in_id']}"
        assert client.get(path).json()["user_code"] == "FAKE-CODE"
        assert client.post("/api/accounts/codex/sign-in").status_code == 409
        assert client.get("/api/accounts/codex/sign-in/other").status_code == 404
        assert client.delete("/api/accounts/codex/sign-in/other").status_code == 404
        assert client.delete(path).json()["status"] == "cancelled"
        assert client.get(path).json()["status"] == "cancelled"

        fake_codex.sign_in(tmp_path / "data/codex")
        client.post("/api/models/refresh")
        assert len(client.get("/api/models").json()["accounts"]) == 2
        assert client.delete("/api/accounts/codex").status_code == 204
        assert not client.get("/api/accounts/codex").json()["signed_in"]
        assert len(client.get("/api/models").json()["accounts"]) == 1


def test_signing_in_without_codex_says_what_to_install(tmp_path: Path, fake_codex):
    fake_codex.command.unlink()
    with app_client(tmp_path, fake_codex) as client:
        assert not client.get("/api/accounts/codex").json()["installed"]
        refused = client.post("/api/accounts/codex/sign-in")
        assert refused.status_code == 503
        assert refused.json() == {"error": "Install the Codex CLI."}


def test_the_laptop_signs_a_server_in_to_codex_through_the_proxy(
    tmp_path: Path, fake_codex
):
    fake_codex.install("--fake-login", "ok", "--fake-login-seconds", "0.5")

    async def scenario():
        async with laptop_and_servers(tmp_path, "server") as (laptop, apps, _):
            server = apps["server"]
            server.state.codex_sign_in_service.adapter.command = fake_codex.command
            async with laptop_client(laptop) as client:
                root = "/api/server/accounts/codex"
                missing = await client.get(root)
                assert missing.json()["code"] == "server_not_configured"
                await connect_laptop_to_server(client, server)
                assert (await client.get(root)).json()["state"] == "tested"
                local = (await client.get("/api/accounts/codex")).json()
                assert local["state"] == "not_installed"

                started = await client.post(f"{root}/sign-in")
                assert started.headers["cache-control"] == "no-store"
                busy = await client.post(f"{root}/sign-in")
                assert busy.status_code == 409 and "pending" in busy.json()["error"]
                path = f"{root}/sign-in/{started.json()['sign_in_id']}"
                cancelled = await client.delete(path)
                assert cancelled.json()["status"] == "cancelled"

                started = await client.post(f"{root}/sign-in")
                path = f"{root}/sign-in/{started.json()['sign_in_id']}"
                await wait_for_completion(client, path)
                assert (await client.get(root)).json()["signed_in"]
                assert (await client.delete(root)).status_code == 204
                assert not (await client.get(root)).json()["signed_in"]
                assert (await client.get(f"{root}/sign-in/x")).status_code == 404

    asyncio.run(scenario())


async def wait_for_completion(client: httpx2.AsyncClient, path: str) -> None:
    deadline = time.monotonic() + 10
    while (await client.get(path)).json()["status"] != "completed":
        assert time.monotonic() < deadline
        await asyncio.sleep(0.05)
