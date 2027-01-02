import asyncio
import json
import logging
import time
import traceback
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai import Agent, BinaryContent

from backend.tests.fixtures.fake_openai.fake_openai import Fake, serve
from verstehen.app import create_app
from verstehen.cli import mint_device_token
from verstehen.config import Settings
from verstehen.providers.accounts import Account, AccountsService, AccountUnavailable
from verstehen.providers.catalog_store import AccountCatalog, ModelCatalogStore
from verstehen.providers.credentials import CredentialsStore, StoredEndpoint
from verstehen.providers.custom import discovery
from verstehen.providers.custom.adapter import (
    CustomEndpointAdapter,
    EnabledModelsInput,
    EndpointInput,
    EndpointRefused,
    OverrideInput,
)
from verstehen.providers.custom.discovery import extract_models, normalize_base_url
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import ResolvedModel, ResolverService
from verstehen.providers.service import ProviderService
from verstehen.session.projection import assistant_response
from verstehen.store.database import DATABASE_FILE, open_database
from verstehen.store.entries import AssistantEntry, TextPart, ThinkingPart
from verstehen.store.migrate import migrate
from verstehen.store.settings import BackgroundSettings, ModelPick, SettingsStore
from verstehen.teaching.compaction import context_budget

pytestmark = pytest.mark.anyio

KEY = "sk-very-secret-endpoint-key"
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def fake() -> Iterator[Fake]:
    endpoint = Fake()
    server = serve(endpoint)
    yield endpoint
    server.shutdown()
    server.server_close()


@pytest.fixture
def second() -> Iterator[Fake]:
    endpoint = Fake(models={"data": [{"id": "small"}]})
    server = serve(endpoint)
    yield endpoint
    server.shutdown()
    server.server_close()


def form(fake: Fake, **fields) -> EndpointInput:
    return EndpointInput(**{"name": "Local", "base_url": fake.base_url} | fields)


def adapter_for(tmp_path: Path) -> CustomEndpointAdapter:
    return CustomEndpointAdapter(CredentialsStore(tmp_path))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" http://localhost:11434/v1/ ", "http://localhost:11434/v1"),
        ("HTTPS://Example.TEST:443/api", "https://example.test/api"),
        ("http://192.168.1.4:8080", "http://192.168.1.4:8080"),
        ("", None),
        ("localhost:8080/v1", None),
        ("ftp://host/v1", None),
        ("http://user:pass@host/v1", None),
        ("http://host/v1?key=1", None),
        ("http://host/v1#part", None),
        ("http://ho st/v1", None),
        ("http://host:99999/v1", None),
    ],
)
def test_addresses_are_http_without_credentials_query_or_added_v1(raw, expected):
    assert normalize_base_url(raw) == expected


@pytest.mark.parametrize(
    "body",
    [
        {"data": [{"id": "b"}, {"id": "a"}]},
        {"models": [{"id": "b"}, {"id": "a"}]},
        [{"id": "b"}, "a", {"id": "  "}, 7],
    ],
)
def test_each_list_shape_is_read_in_id_order(body):
    assert [model.id for model in extract_models(body)] == ["a", "b"]


@pytest.mark.parametrize(
    "row",
    [
        *({key: 40_000} for key in discovery.CONTEXT_KEYS),
        {"meta": {"n_ctx": 40_000, "n_ctx_train": 999}},
        {"limit": {"context": 40_000}},
    ],
)
def test_the_context_size_is_read_from_every_known_key(row):
    assert extract_models([{"id": "m", **row}])[0].context_limit == 40_000


def test_the_training_context_and_invalid_sizes_are_ignored():
    rows = [{"id": "m", "meta": {"n_ctx_train": 9}, "n_ctx": True, "context_window": 0}]
    assert extract_models(rows)[0].context_limit is None


def test_reasoning_comes_from_metadata_only():
    rows = [
        {"id": "a", "supported_parameters": ["reasoning_effort"]},
        {"id": "b", "capabilities": ["thinking"]},
        {"id": "c", "thinking": True},
        {"id": "deepseek-reasoner"},
    ]
    assert [m.reasoning for m in extract_models(rows)] == [True, True, True, False]


async def test_missing_context_sizes_come_from_the_codex_format_list(
    tmp_path: Path, fake: Fake
):
    fake.models = {"data": [{"id": "vendor/a"}, {"id": "b"}]}
    fake.codex_models = {
        "models": [
            {"slug": "vendor/a", "context_window": 272_000},
            {"slug": "unlisted", "context_window": 9},
            {"slug": 1, "context_window": 9},
            "junk",
        ]
    }
    added = await adapter_for(tmp_path).add(form(fake))
    assert [(m.id, m.context_limit, m.context_source) for m in added.models] == [
        ("b", 8192, "default"),
        ("vendor/a", 272_000, "reported"),
    ]


async def test_a_list_with_sizes_is_never_asked_again(tmp_path: Path, fake: Fake):
    fake.models = {"data": [{"id": "a", "context_length": 5_000}, {"id": "b"}]}
    await adapter_for(tmp_path).add(form(fake))
    assert [request["path"] for request in fake.requests] == ["/v1/models"]


@pytest.mark.parametrize(
    ("count", "typed", "expected"),
    [(10, "", None), (11, "", []), (11, "typed", ["typed"])],
)
async def test_auto_enable_depends_on_list_size(
    tmp_path: Path, fake: Fake, count: int, typed: str, expected: list[str] | None
):
    fake.models = [{"id": f"model-{i}", "context_length": 32768} for i in range(count)]
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake, model_ids=typed))
    assert adapter.endpoint(added.id).enabled_models == expected
    assert {model.id for model in added.models if model.enabled} == (
        {model.id for model in added.models} if expected is None else set(expected)
    )


async def test_legacy_endpoint_keeps_all_models_enabled_through_same_address_edits(
    tmp_path: Path, fake: Fake
):
    adapter = adapter_for(tmp_path)
    legacy = StoredEndpoint.model_validate(
        {
            "id": "custom:legacy",
            "name": "Legacy",
            "base_url": fake.base_url,
            "reasoning_identity": "legacy",
            "models": [{"id": "old"}],
        }
    )
    adapter.credentials_store.save_endpoint(legacy)
    assert adapter.listing()[0].models[0].enabled
    fake.models = [f"model-{i}" for i in range(11)]
    updated = await adapter.update(legacy.id, form(fake))
    assert len(updated.models) == 11
    assert all(model.enabled for model in updated.models)
    assert adapter.endpoint(legacy.id).enabled_models is None


async def test_edit_preserves_enabled_models_at_the_same_address_and_resets_at_a_new_one(
    tmp_path: Path, fake: Fake, second: Fake
):
    fake.models = ["keep", "gone", "hidden"]
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake, model_ids="old-typed"))
    await adapter.set_enabled_models(
        added.id, EnabledModelsInput(models=["keep", "gone"])
    )
    fake.models = ["keep", "hidden", "new"]
    updated = await adapter.update(
        added.id, form(fake, model_ids="old-typed hidden new-typed")
    )
    assert {model.id for model in updated.models if model.enabled} == {
        "keep",
        "hidden",
        "new-typed",
    }

    second.models = ["keep", *[f"model-{i}" for i in range(10)]]
    moved = await adapter.update(added.id, form(second, model_ids="new-typed"))
    assert {model.id for model in moved.models if model.enabled} == {"new-typed"}
    assert adapter.endpoint(added.id).enabled_models == ["new-typed"]


async def test_a_keyless_probe_sends_no_authorization(tmp_path: Path, fake: Fake):
    await adapter_for(tmp_path).add(form(fake))
    assert "authorization" not in {k.lower() for k in fake.requests[0]["headers"]}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"models_status": 302}, "redirected"),
        ({"models_status": 401}, "refused access"),
        ({"models_status": 403}, "refused access"),
        ({"models": b" " * (discovery.MAX_RESPONSE_BYTES + 1)}, "8 MiB"),
        ({"models": [str(i) for i in range(10_001)]}, "10000"),
    ],
)
async def test_fatal_failures_save_nothing_even_with_typed_models(
    tmp_path: Path, fake: Fake, change: dict, message: str
):
    for name, value in change.items():
        setattr(fake, name, value)
    adapter = adapter_for(tmp_path)
    with pytest.raises(EndpointRefused, match=message):
        await adapter.add(form(fake, model_ids="typed"))
    assert adapter.listing() == []
    assert [r["path"] for r in fake.requests] == ["/v1/models"]


@pytest.mark.parametrize(
    "change",
    [{"models_status": 500}, {"models": b"<html>"}, {"models_delay": 0.5}],
)
async def test_other_failures_fall_back_to_typed_models(
    tmp_path: Path, fake: Fake, change: dict, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(discovery, "TIMEOUT_SECONDS", 0.2)
    for name, value in change.items():
        setattr(fake, name, value)
    adapter = adapter_for(tmp_path)
    with pytest.raises(EndpointRefused, match="enter model IDs"):
        await adapter.add(form(fake))
    assert adapter.listing() == []
    added = await adapter.add(form(fake, model_ids="one, two one"))
    assert [(m.id, m.context_limit, m.context_source) for m in added.models] == [
        ("one", 8192, "default"),
        ("two", 8192, "default"),
    ]


async def test_fallback_keeps_the_last_discovered_models_at_the_same_address(
    tmp_path: Path, fake: Fake
):
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake))
    fake.models_status = 500
    edited = await adapter.update(added.id, form(fake, model_ids="typed"))
    assert [m.id for m in edited.models] == ["small", "typed"]


async def test_a_failed_edit_saves_nothing(tmp_path: Path, fake: Fake):
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake, api_key=KEY))
    saved = adapter.credentials_store.path.read_bytes()
    fake.models_status = 500
    with pytest.raises(EndpointRefused):
        await adapter.update(added.id, form(fake, name="Renamed"))
    assert adapter.credentials_store.path.read_bytes() == saved


async def test_a_new_address_drops_the_saved_key_and_corrections(
    tmp_path: Path, fake: Fake, second: Fake
):
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake, api_key=KEY))
    await adapter.set_override(
        added.id, OverrideInput(model="small", context_limit=4096)
    )
    same = await adapter.update(added.id, form(fake, name="Renamed"))
    assert same.has_key and same.models[0].context_source == "set"
    assert fake.requests[-1]["headers"]["authorization"] == f"Bearer {KEY}"

    moved = await adapter.update(added.id, form(second))
    assert not moved.has_key and moved.models[0].context_source == "default"
    assert "authorization" not in {k.lower() for k in second.requests[-1]["headers"]}


async def test_the_saved_key_can_be_removed(tmp_path: Path, fake: Fake):
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake, api_key=KEY))
    edited = await adapter.update(added.id, form(fake, remove_key=True))
    assert not edited.has_key


async def test_corrections_work_offline_and_clear(tmp_path: Path, fake: Fake):
    fake.models = {"data": [{"id": "m", "context_length": 32_000}]}
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake))
    fake.models_status = 500
    probes = len(fake.requests)
    set_ = await adapter.set_override(
        added.id, OverrideInput(model="m", context_limit=1000, thinking=True)
    )
    account = (await adapter.accounts())[0]
    model = (await adapter.models(account))[0]
    assert (set_.models[0].context_source, model.context_limit) == ("set", 1000)
    assert model.thinking_levels == ["minimal", "low", "medium", "high"]
    assert model.default_thinking_level == "medium"
    cleared = await adapter.set_override(added.id, OverrideInput(model="m"))
    assert (cleared.models[0].context_source, cleared.models[0].thinking) == (
        "reported",
        False,
    )
    assert len(fake.requests) == probes


async def test_edit_during_a_refresh_cannot_restore_old_models(
    tmp_path: Path, fake: Fake
):
    catalog_store = ModelCatalogStore(tmp_path)
    adapter = CustomEndpointAdapter(
        CredentialsStore(tmp_path), on_invalidated=catalog_store.forget
    )
    added = await adapter.add(form(fake))
    reading, release = asyncio.Event(), asyncio.Event()
    models = adapter.models

    async def slow_models(account: Account):
        result = await models(account)
        reading.set()
        await release.wait()
        return result

    adapter.models = slow_models
    accounts_service = AccountsService([adapter])
    async with open_database(tmp_path / DATABASE_FILE) as database:
        await migrate(database)
        settings_store = SettingsStore(database)
        service = ProviderService(
            settings_store,
            accounts_service,
            ResolverService(settings_store, accounts_service),
            catalog_store,
        )
        refresh = asyncio.create_task(service.refresh())
        await reading.wait()
        fake.models = {"data": [{"id": "new"}]}
        await adapter.update(added.id, form(fake))
        release.set()
        await refresh
    assert catalog_store.get(added.id) is None


async def resolved(adapter: CustomEndpointAdapter, pick: ModelPick) -> ResolvedModel:
    account = next(a for a in await adapter.accounts() if a.id == pick.account)
    model = await adapter.build_model(account, pick)
    limit = await adapter.context_limit(account, pick.model)
    return ResolvedModel(model, account, pick, False, limit)


async def run_streamed(agent: Agent, prompt, **kwargs) -> str:
    async with agent.run_stream(prompt, **kwargs) as result:
        return await result.get_output()


async def test_streamed_tool_calls_thinking_and_images(tmp_path: Path, fake: Fake):
    fake.replies = [
        {
            "after_tool": False,
            "thinking": "Let me look.",
            "calls": [{"id": "c1", "name": "look", "args": {"word": "leaf"}}],
        },
        {"after_tool": True, "text": "A leaf."},
    ]
    fake.models = {"data": [{"id": "vendor/o3", "reasoning": True}]}
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake))
    used = await resolved(
        adapter,
        ModelPick(account=added.id, model="vendor/o3", thinking_level="low"),
    )
    agent = Agent(used.model, instructions="Teach.")
    words: list[str] = []

    @agent.tool_plain
    def look(word: str) -> str:
        words.append(word)
        return "seen"

    output = await run_streamed(
        agent,
        ["Look", BinaryContent(PNG, media_type="image/png")],
        model_settings=used.settings,
    )
    assert (output, words) == ("A leaf.", ["leaf"])
    first, last = fake.chats()
    assert first["reasoning_effort"] == "low"
    assert not {"max_tokens", "max_completion_tokens"} & first.keys()
    assert "strict" not in first["tools"][0]["function"]
    assert first["messages"][0]["role"] == "system"
    assert first["messages"][1]["content"][1]["type"] == "image_url"
    assert last["messages"][2]["reasoning_content"] == "Let me look."
    headers = fake.requests[-1]["headers"]
    assert headers["authorization"] == "Bearer not-needed"
    assert used.identity.provider == adapter.endpoint(added.id).reasoning_identity
    assert used.identity.model == "vendor/o3"


async def test_no_effort_is_sent_without_thinking_support(tmp_path: Path, fake: Fake):
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake))
    used = await resolved(adapter, ModelPick(account=added.id, model="small"))
    await run_streamed(Agent(used.model), "Hello", model_settings={"thinking": "high"})
    assert "reasoning_effort" not in fake.chats()[0]


@pytest.mark.parametrize("key", [None, KEY])
async def test_openai_environment_never_sets_the_endpoint_address_or_auth(
    tmp_path: Path, fake: Fake, monkeypatch: pytest.MonkeyPatch, key: str | None
):
    for name in ("HTTP_PROXY", "ALL_PROXY", "http_proxy", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")
    for name in ("NO_PROXY", "no_proxy"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("OPENAI_API_KEY", "ambient-key")
    monkeypatch.setenv("OPENAI_BASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("OPENAI_ORG_ID", "org-fake")
    monkeypatch.setenv("OPENAI_PROJECT_ID", "proj_fake")
    monkeypatch.setenv(
        "OPENAI_CUSTOM_HEADERS",
        "Authorization: Bearer ambient\nX-Api-Key: ambient\nCookie: ambient=1\nHost: ambient.test",
    )
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake, api_key=key))
    used = await resolved(adapter, ModelPick(account=added.id, model="small"))
    await run_streamed(Agent(used.model), "Hello")
    *probes, chat = (request["headers"] for request in fake.requests)
    assert len(probes) == 2
    for probe in probes:
        assert probe.get("authorization") == (f"Bearer {key}" if key else None)
    assert chat["authorization"] == f"Bearer {key or 'not-needed'}"
    for headers in (*probes, chat):
        headers = {name.lower(): value for name, value in headers.items()}
        assert headers["host"] == fake.base_url.split("/")[2]
        assert (
            not {"openai-organization", "openai-project", "cookie", "x-api-key"}
            & headers.keys()
        )


async def test_editing_the_address_rotates_thinking_identity_but_preserves_the_pick(
    tmp_path: Path, fake: Fake, second: Fake
):
    for endpoint in (fake, second):
        endpoint.models = {"data": [{"id": "small", "reasoning": True}]}
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake))
    pick = ModelPick(account=added.id, model="small")
    original = await resolved(adapter, pick)
    entry = AssistantEntry(
        provider=original.identity.provider,
        model=pick.model,
        parts=[
            ThinkingPart(thinking="First destination only", id="reasoning_content"),
            TextPart(text="Earlier"),
        ],
    )
    await adapter.update(pick.account, form(fake, name="Same destination"))
    same = await resolved(adapter_for(tmp_path), pick)
    assert same.identity == original.identity
    await run_streamed(
        Agent(same.model),
        "Again",
        message_history=[assistant_response(entry, same.identity)],
    )
    assert "First destination only" in json.dumps(fake.chats()[-1])

    await adapter.update(pick.account, form(second))
    moved = await resolved(adapter_for(tmp_path), pick)
    assert moved.account.id == pick.account and moved.identity != original.identity
    await run_streamed(
        Agent(moved.model),
        "Again",
        message_history=[assistant_response(entry, moved.identity)],
    )
    assert "First destination only" not in json.dumps(second.chats()[-1])


async def test_two_endpoints_work_side_by_side_without_sharing_thinking(
    tmp_path: Path, fake: Fake, second: Fake
):
    adapter = adapter_for(tmp_path)
    first = await adapter.add(form(fake, api_key=KEY))
    other = await adapter.add(form(second, name="Other"))
    fake.replies = [{"text": "From one"}]
    second.replies = [{"text": "From two"}]
    first_model = await resolved(adapter, ModelPick(account=first.id, model="small"))
    other_model = await resolved(adapter, ModelPick(account=other.id, model="small"))
    history = [
        assistant_response(
            AssistantEntry(
                entry_id="a",
                created_at=datetime.now(UTC),
                provider=first_model.identity.provider,
                model="small",
                parts=[
                    ThinkingPart(thinking="private thought", id="reasoning_content"),
                    TextPart(text="Earlier"),
                ],
            ),
            other_model.identity,
        )
    ]
    for endpoint, text in ((first, "From one"), (other, "From two")):
        used = await resolved(adapter, ModelPick(account=endpoint.id, model="small"))
        assert await run_streamed(Agent(used.model), "Hi") == text
    used = await resolved(adapter, ModelPick(account=other.id, model="small"))
    await run_streamed(Agent(used.model), "Again", message_history=history)
    assert "private thought" not in json.dumps(second.chats()[-1])
    assert KEY not in json.dumps(second.requests)


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (302, "HTTP 302"),
        (401, "Check its API key"),
        (404, "did not find"),
        (413, "too long"),
        (429, "rate limiting"),
        (500, "HTTP 500"),
    ],
)
async def test_failures_name_the_endpoint_and_never_the_key(
    tmp_path: Path, fake: Fake, status: int, message: str
):
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(fake, api_key=KEY))
    fake.chat_status = status
    used = await resolved(adapter, ModelPick(account=added.id, model="small"))
    with pytest.raises(AccountUnavailable) as error:
        await Agent(used.model).run("Hello")
    assert message in error.value.reason and "Local" in error.value.reason
    assert KEY not in error.value.reason
    assert "/elsewhere" not in {r["path"] for r in fake.requests}


async def test_an_unreachable_endpoint_says_so(tmp_path: Path):
    endpoint = Fake()
    server = serve(endpoint)
    adapter = adapter_for(tmp_path)
    added = await adapter.add(form(endpoint))
    server.shutdown()
    server.server_close()
    used = await resolved(adapter, ModelPick(account=added.id, model="small"))
    with pytest.raises(AccountUnavailable, match="could not be reached"):
        await Agent(used.model).run("Hello")


async def test_the_background_switch_covers_every_endpoint(tmp_path: Path):
    async with open_database(tmp_path / DATABASE_FILE) as database:
        await migrate(database)
        settings_store = SettingsStore(database)
        policy = ProviderPolicy(settings_store)
        account = Account(id="custom:one", kind="custom", label="Local")
        assert await policy.admit("background", account)
        settings = await settings_store.read()
        settings.background = BackgroundSettings(custom=False)
        await settings_store.write(settings)
        assert not await policy.admit("background", account)
        assert await policy.admit("foreground", account)


def script(tmp_path: Path) -> Path:
    path = tmp_path / "script.json"
    path.write_text(json.dumps([{"text": "Reply"}]))
    return path


def test_the_api_never_returns_logs_or_saves_the_key_outside_credentials(
    tmp_path: Path, fake: Fake, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.DEBUG)
    body = {"name": "Local", "base_url": fake.base_url, "api_key": KEY}
    app = create_app(
        Settings(tmp_path, fake_model_script=script(tmp_path), provider_events=True)
    )
    with TestClient(app, base_url="http://localhost") as client:
        added = client.post("/api/accounts/custom", json=body)
        assert added.status_code == 200, added.text
        account = added.json()["id"]
        assert client.post("/api/models/refresh").status_code == 204
        pick = {"account": account, "model": "small"}
        assert client.put("/api/settings/models/strong", json=pick).status_code == 200
        assert client.put("/api/settings/models/cheap", json=pick).status_code == 200
        assert client.put("/api/settings/models/vision", json=pick).status_code == 200
        session = client.post(
            "/api/sessions", json={"title": "Local", "kind": "chat"}
        ).json()["id"]
        fake.chat_status = 401
        fake.error_message = f"Rejected bearer {KEY}"
        posted = client.post(
            f"/api/sessions/{session}/input", json={"type": "text", "text": "Hi"}
        )
        assert posted.status_code == 200, posted.text
        deadline = time.monotonic() + 10
        while True:
            detail = client.get(f"/api/sessions/{session}")
            if not detail.json()["turn_in_flight"]:
                break
            assert time.monotonic() < deadline
            time.sleep(0.01)
        assert "Check its API key" in detail.text
        assert fake.chats()

        adapter = app.state.custom_adapter
        assert client.portal is not None
        used = client.portal.call(resolved, adapter, ModelPick(**pick))
        with pytest.raises(AccountUnavailable) as failure:
            client.portal.call(Agent(used.model).run, "Hi")
        assert failure.value.__context__ is None
        texts = [
            added.text,
            posted.text,
            detail.text,
            str(failure.value),
            "".join(traceback.format_exception(failure.value)),
            client.get("/api/accounts/custom").text,
            client.get("/api/models").text,
            (tmp_path / "model-catalog.json").read_text(),
            caplog.text,
            repr(CredentialsStore(tmp_path).read()),
            repr(EndpointInput(**body)),
        ]
        assert added.json()["has_key"]
        assert all(KEY not in text for text in texts)
        assert KEY in (tmp_path / "credentials.json").read_text()

        refused = client.post("/api/accounts/custom", json=body | {"base_url": "x"})
        assert refused.status_code == 400
        assert client.delete(f"/api/accounts/custom/{account}").status_code == 204
        assert client.delete(f"/api/accounts/custom/{account}").status_code == 404
        refusal = client.put("/api/settings/models/cheap", json=pick)
        assert refusal.status_code == 503
        assert client.get("/api/models").json()["slots"]["strong"] == pick | {
            "thinking_level": None
        }


def test_enabled_models_api_filters_the_catalog_and_keeps_saved_picks_working(
    tmp_path: Path, fake: Fake
):
    fake.models = [{"id": "hide", "context_length": 32768}, {"id": "a"}, {"id": "b"}]
    app = create_app(Settings(tmp_path, fake_model_script=script(tmp_path)))
    with TestClient(app, base_url="http://localhost") as client:
        added = client.post("/api/accounts/custom", json=form(fake).model_dump())
        assert added.status_code == 200
        account_id = added.json()["id"]
        pick = {"account": account_id, "model": "hide"}
        assert client.put("/api/settings/models/strong", json=pick).status_code == 200
        assert client.post("/api/models/refresh").status_code == 204
        path = f"/api/accounts/custom/{account_id}/enabled-models"
        assert client.put(path, json={"models": ["unknown"]}).status_code == 400
        assert client.get("/api/accounts/custom").json() == [added.json()]
        assert (
            client.put(
                "/api/accounts/custom/custom:missing/enabled-models",
                json={"models": []},
            ).status_code
            == 404
        )

        updated = client.put(path, json={"models": ["b", "a", "b"]})
        assert updated.status_code == 200
        assert {
            model["id"]: model["enabled"] for model in updated.json()["models"]
        } == {"a": True, "b": True, "hide": False}
        adapter = app.state.custom_adapter
        assert adapter.endpoint(account_id).enabled_models == ["b", "a"]
        assert app.state.provider_service.catalog_store.get(account_id) is None
        assert client.post("/api/models/refresh").status_code == 204
        catalog = client.get("/api/models").json()
        entry = next(
            entry
            for entry in catalog["accounts"]
            if entry["account"]["id"] == account_id
        )
        assert [model["id"] for model in entry["models"]] == ["a", "b"]
        assert client.put("/api/settings/models/cheap", json=pick).status_code == 503

        assert client.portal is not None
        built = client.portal.call(resolved, adapter, ModelPick(**pick))
        assert (built.model.model_name, built.context_limit) == ("hide", 32768)
        dispatched = client.portal.call(
            app.state.provider_service.resolver_service.resolve_slot, "strong"
        )
        assert (dispatched.model.model_name, dispatched.context_limit) == (
            "hide",
            32768,
        )


def test_server_mode_refuses_custom_endpoints(tmp_path: Path, fake: Fake):
    token = asyncio.run(mint_device_token("Laptop", tmp_path))["token"]
    ModelCatalogStore(tmp_path).write(
        [
            AccountCatalog(
                account=Account(id="custom:local", kind="custom", label="Local"),
                models=[],
            )
        ]
    )
    app = create_app(Settings(tmp_path, server=True))
    with TestClient(app, base_url="http://localhost") as client:
        headers = {"Authorization": f"Bearer {token}"}
        for method, path, body in (
            ("GET", "/api/accounts/custom", None),
            ("POST", "/api/accounts/custom", {"name": "a", "base_url": fake.base_url}),
            ("PUT", "/api/accounts/custom/custom:x/enabled-models", {"models": []}),
            ("DELETE", "/api/accounts/custom/custom:x", None),
        ):
            response = client.request(method, path, json=body, headers=headers)
            assert response.status_code == 404
            assert "this computer" in response.json()["error"]
        assert client.get("/api/models", headers=headers).json()["accounts"] == []
        assert not fake.requests


@pytest.mark.parametrize(
    ("limit", "budget"), [(1, 1), (8192, 4096), (32_768, 16_384), (200_000, 183_616)]
)
def test_the_reserve_never_takes_more_than_half_of_a_small_context(limit, budget):
    assert context_budget(limit) == budget
