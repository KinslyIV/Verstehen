import asyncio
import json
import os
import sys
from pathlib import Path

import anyio
import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ProcessError,
    ResultError,
    ResultMessage,
    StreamEvent,
)
from fastapi.testclient import TestClient
from pydantic import JsonValue
from pydantic_ai import Agent
from pydantic_ai.exceptions import ContentFilterError
from pydantic_ai.messages import InstructionPart, ModelRequest
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.toolsets import AbstractToolset

from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.providers.accounts import AccountUnavailable
from verstehen.providers.claude_code import _request, _transport, binary
from verstehen.providers.claude_code.adapter import (
    THINKING_LEVELS,
    ClaudeCodeAccountAdapter,
    discover_model_names,
    lockdown_options,
)
from verstehen.providers.claude_code.binary import BinaryStatus
from verstehen.providers.claude_code.context import (
    context_window,
    initialize_metadata,
)
from verstehen.providers.claude_code.model import ClaudeCodeModel
from verstehen.store.settings import ModelPick


def executable(path: Path, source: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n{source}\n")
    path.chmod(0o700)
    return path


def test_discovery_prefers_path_then_known_directories(tmp_path: Path):
    home = tmp_path / "home"
    env = {"PATH": str(tmp_path / "path")}
    known = executable(home / ".local/bin/claude", "")
    on_path = executable(tmp_path / "path/claude", "")
    assert binary.resolve_binary(env, home) == on_path
    on_path.unlink()
    assert binary.resolve_binary(env, home) == known
    known.chmod(0o600)
    assert binary.resolve_binary(env, home) != known


@pytest.mark.parametrize(
    "directory", [".local/bin", ".claude/local", ".npm-global/bin", ".nix-profile/bin"]
)
def test_discovery_finds_known_home_directories(tmp_path: Path, directory: str):
    path = executable(tmp_path / directory / "claude", "")
    assert binary.resolve_binary({"PATH": ""}, tmp_path) == path


def test_discovery_honors_npm_prefix(tmp_path: Path):
    path = executable(tmp_path / "npm/bin/claude", "")
    assert (
        binary.resolve_binary({"npm_config_prefix": str(tmp_path / "npm")}, tmp_path)
        == path
    )


@pytest.mark.parametrize(
    ("version", "state"),
    [
        (None, "not_installed"),
        ("2.1.258", "too_old"),
        ("2.1.259", "untested"),
        ("2.1.328", "untested"),
        (binary.TESTED_VERSION, "tested"),
        ("invalid", "not_installed"),
    ],
)
def test_version_states(tmp_path: Path, caplog, version, state):
    path = (
        executable(tmp_path / "claude", f"print({version!r} + ' (Claude Code)')")
        if version
        else None
    )
    status = asyncio.run(binary.inspect_binary(path))
    assert status.state == state
    if state == "untested":
        assert "hasn't been tested with Verstehen" in caplog.text
    if state == "too_old":
        assert status.reason == "Update Claude Code with claude update."
    if version is None:
        assert status.reason == "Install Claude Code, then run claude to sign in."
    if version == "invalid":
        assert status.reason == (
            "Cannot determine the Claude Code version. Reinstall Claude Code."
        )


@pytest.mark.parametrize(
    ("output", "expected_version", "expected_state"),
    [
        ("claude 2.1.330.1781", "2.1.330", "untested"),
        ("2.1.330.1781 (Claude Code)", "2.1.330", "untested"),
        ("claude 2.1.327", "2.1.327", "tested"),
        ("claude 2.1.258.9999", "2.1.258", "too_old"),
    ],
)
def test_version_parsing_accepts_claude_prefix_and_four_part_build(
    tmp_path: Path, output: str, expected_version: str, expected_state: str
):
    path = executable(tmp_path / "claude", f"print({output!r})")
    status = asyncio.run(binary.inspect_binary(path))
    assert status.version == expected_version
    assert status.state == expected_state


@pytest.mark.parametrize(
    "output",
    [
        "claude 2.1.330.1781.9",
        "claude-code 2.1.330",
        "2.1.330.beta",
        "claude  2.1.330",
    ],
)
def test_version_parsing_rejects_malformed_outputs(tmp_path: Path, output: str):
    path = executable(tmp_path / "claude", f"print({output!r})")
    status = asyncio.run(binary.inspect_binary(path))
    assert status.state == "not_installed"
    assert status.reason == (
        "Cannot determine the Claude Code version. Reinstall Claude Code."
    )


def test_context_summary_uses_control_messages_only_and_cleans_process(tmp_path: Path):
    report = tmp_path / "report.json"
    path = executable(
        tmp_path / "claude",
        f"""
import json, os, sys
requests = []
for line in sys.stdin:
    request = json.loads(line)
    requests.append(request)
    result = {{"maxTokens": 123456}} if request['request_id'] == 'context' else {{}}
    if request['request_id'] == 'context':
        with open({str(report)!r}, 'w') as output:
            json.dump({{"requests":requests, "cwd":os.getcwd(), "args":sys.argv}}, output)
    print(json.dumps({{"type":"control_response", "response":{{"subtype":"success", "request_id":request['request_id'], "response":result}}}}), flush=True)
""",
    )
    assert asyncio.run(context_window(path, "haiku")) == 123456
    recorded = json.loads(report.read_text())
    assert recorded["requests"][-1]["request"] == {
        "subtype": "get_context_usage",
        "detail": "summary",
    }
    assert all(request["type"] == "control_request" for request in recorded["requests"])
    assert "--no-session-persistence" in recorded["args"]
    assert not Path(recorded["cwd"]).exists()


@pytest.mark.parametrize("tokens", [None, -1, True, "1000"])
def test_context_invalid_report_is_unknown(tmp_path: Path, tokens):
    path = executable(
        tmp_path / "claude",
        f"""
import json, sys
for line in sys.stdin:
    request = json.loads(line)
    print(json.dumps({{"type":"control_response", "response":{{"subtype":"success", "request_id":request['request_id'], "response":{{"maxTokens":{tokens!r}}}}}}}), flush=True)
""",
    )
    assert asyncio.run(context_window(path, "haiku")) is None


def test_adapter_refreshes_without_mutating_account_and_uses_runtime_only(
    tmp_path: Path, monkeypatch
):
    status = binary.BinaryStatus(
        state="tested", path=tmp_path / "claude", version=binary.TESTED_VERSION
    )
    adapter = ClaudeCodeAccountAdapter()
    calls = []

    async def inspect():
        return status

    async def context(path, model):
        calls.append((path, model))
        return 123456

    discovered_calls = []

    async def discovered(path):
        discovered_calls.append(path)
        return {
            "opus": "Claude Opus 5.5",
            "sonnet": "Claude Sonnet 5.5",
            "haiku": "Claude Haiku 5.5",
        }

    monkeypatch.setattr(adapter, "status", inspect)
    monkeypatch.setattr(
        "verstehen.providers.claude_code.adapter.context_window", context
    )
    monkeypatch.setattr(
        "verstehen.providers.claude_code.adapter.discover_model_names", discovered
    )

    async def run():
        account = (await adapter.accounts())[0]
        before = account.model_dump()
        models = await adapter.models(account)
        assert [model.id for model in models] == ["opus", "sonnet", "haiku", "fable"]
        assert [model.name for model in models] == [
            "Claude Opus 5.5",
            "Claude Sonnet 5.5",
            "Claude Haiku 5.5",
            "Claude Fable",
        ]
        await adapter.models(account)
        assert len(discovered_calls) == 1
        adapter.forget_models()
        await adapter.models(account)
        assert len(discovered_calls) == 2
        assert all(
            model.accepts_images
            and model.context_limit is None
            and model.default_thinking_level == "medium"
            and model.thinking_levels == THINKING_LEVELS
            for model in models
        )
        model = await adapter.build_model(
            account, ModelPick(account=account.id, model="haiku", thinking_level="max")
        )
        assert isinstance(model, ClaudeCodeModel)
        fable = await adapter.build_model(
            account, ModelPick(account=account.id, model="fable")
        )
        assert isinstance(fable, ClaudeCodeModel) and fable.model_name == "fable"
        assert await adapter.context_limit(account, "haiku") == 123456
        assert await adapter.context_limit(account, "haiku") == 123456
        assert len(calls) == 1
        status.state = "too_old"
        status.reason = "Update Claude Code"
        for operation in (
            adapter.models(account),
            adapter.build_model(account, ModelPick(account=account.id, model="haiku")),
        ):
            with pytest.raises(AccountUnavailable) as caught:
                await operation
            assert caught.value.state == "too_old"
        assert account.model_dump() == before
        adapter.close()

    asyncio.run(run())


def test_discover_model_names_reads_versioned_cli_labels_and_falls_back(
    tmp_path: Path, monkeypatch
):
    async def info(path: Path):
        assert path == tmp_path / "claude"
        return {
            "models": [
                {"value": "default", "displayName": "Default (recommended)"},
                {
                    "value": "opus",
                    "displayName": "Opus",
                    "resolvedModel": "claude-opus-5-5",
                },
                {
                    "value": "sonnet",
                    "displayName": "Sonnet",
                    "resolvedModel": "claude-sonnet-4-20250514",
                },
                {"value": "fable", "displayName": "Fable 5.2"},
                {
                    "value": "haiku",
                    "displayName": "Haiku",
                    "resolvedModel": "claude-haiku-4-5-20251001",
                },
            ]
        }

    monkeypatch.setattr(
        "verstehen.providers.claude_code.adapter.initialize_metadata", info
    )
    assert asyncio.run(discover_model_names(tmp_path / "claude")) == {
        "opus": "Claude Opus 5.5",
        "sonnet": "Claude Sonnet 4",
        "haiku": "Claude Haiku 4.5",
        "fable": "Claude Fable 5.2",
    }

    async def empty(path: Path):
        return {}

    monkeypatch.setattr(
        "verstehen.providers.claude_code.adapter.initialize_metadata", empty
    )
    assert asyncio.run(discover_model_names(tmp_path / "claude")) == {}


def test_initialize_metadata_kills_stalled_cli_on_timeout(tmp_path: Path, monkeypatch):
    pids: list[int] = []
    create_subprocess = asyncio.create_subprocess_exec

    async def record_pid(*args, **kwargs):
        process = await create_subprocess(*args, **kwargs)
        pids.append(process.pid)
        return process

    monkeypatch.setattr(asyncio, "create_subprocess_exec", record_pid)
    path = executable(tmp_path / "claude", "import time\ntime.sleep(60)")
    assert asyncio.run(initialize_metadata(path, timeout=0.2)) == {}
    (pid,) = pids
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_concurrent_model_lookups_share_probe_and_cache_failures(
    tmp_path: Path, monkeypatch
):
    status = binary.BinaryStatus(
        state="tested", path=tmp_path / "claude", version=binary.TESTED_VERSION
    )
    adapter = ClaudeCodeAccountAdapter()
    probes = 0
    release = asyncio.Event()

    async def inspect():
        return status

    async def discovered(path: Path):
        nonlocal probes
        probes += 1
        await release.wait()
        return {}

    monkeypatch.setattr(adapter, "status", inspect)
    monkeypatch.setattr(
        "verstehen.providers.claude_code.adapter.discover_model_names", discovered
    )

    async def run():
        account = (await adapter.accounts())[0]
        tasks = [asyncio.create_task(adapter.models(account)) for _ in range(3)]
        await asyncio.sleep(0.05)
        release.set()
        results = await asyncio.gather(*tasks)
        assert probes == 1
        assert all(
            [m.name for m in r]
            == [
                "Claude Opus",
                "Claude Sonnet",
                "Claude Haiku",
                "Claude Fable",
            ]
            for r in results
        )
        # Cached failure is not retried on ordinary lookups until forget_models().
        await adapter.models(account)
        assert probes == 1
        adapter.forget_models()
        await adapter.models(account)
        assert probes == 2

        # Invalidation while a probe is in flight prevents stale results from caching.
        release.clear()
        adapter.forget_models()
        stale = asyncio.create_task(adapter.models(account))
        await asyncio.sleep(0.05)
        adapter.forget_models()
        refresh = asyncio.create_task(adapter.models(account))
        release.set()
        await asyncio.gather(stale, refresh)
        assert probes == 4

    asyncio.run(run())


def sdk_events():
    for event in [
        {
            "type": "message_start",
            "message": {
                "id": "test",
                "type": "message",
                "role": "assistant",
                "model": "haiku",
                "content": [],
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 9999, "output_tokens": 0},
            },
        },
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "text", "text": ""},
        },
        {
            "type": "content_block_delta",
            "index": 0,
            "delta": {"type": "text_delta", "text": "Hello"},
        },
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn", "stop_sequence": None},
            "usage": {"output_tokens": 9999},
        },
        {"type": "message_stop"},
    ]:
        yield StreamEvent(uuid="event", session_id="test", event=event)
    yield ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=False,
        num_turns=1,
        session_id="test",
        usage={
            "input_tokens": 11,
            "output_tokens": 7,
            "cache_read_input_tokens": 3,
            "cache_creation_input_tokens": 2,
        },
    )


@pytest.mark.parametrize("level", THINKING_LEVELS)
def test_requests_use_our_prompt_lockdown_and_result_usage(
    tmp_path: Path, monkeypatch, level
):
    captured = []
    preflight = []
    raw_events = []

    async def info(options):
        preflight.append(options)
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        captured.append(options)
        async for frame in prompt:
            assert frame["client_composed"] is True
        for event in sdk_events():
            yield event

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def run():
        options = lockdown_options(tmp_path / "claude", str(tmp_path), level)
        model = ClaudeCodeModel(
            "haiku", sdk_options=options, event_handler=raw_events.append
        )
        response = await Agent(model, instructions="Only our lesson instructions.").run(
            "Hello", model_settings={"thinking": level}
        )
        assert response.output == "Hello"
        usage = response.usage
        assert usage.input_tokens == 16
        assert usage.output_tokens == 7
        assert usage.cache_read_tokens == 3 and usage.cache_write_tokens == 2

    asyncio.run(run())
    assert len(raw_events) == len(list(sdk_events()))
    assert isinstance(raw_events[-1], ResultMessage)
    assert len(preflight) == 1
    for options in [preflight[0], captured[0]]:
        assert options.tools == [] and options.max_turns == 1
        assert options.setting_sources == [] and options.skills == []
        assert options.strict_mcp_config is True
        assert options.extra_args["no-session-persistence"] is None
        assert options.cli_path == str(tmp_path / "claude")
    options = captured[0]
    assert options.system_prompt == "Only our lesson instructions."
    assert options.tools == [] and options.max_turns == 1
    assert options.setting_sources == [] and options.skills == []
    assert options.strict_mcp_config is True
    assert options.extra_args["no-session-persistence"] is None
    assert options.cli_path == str(tmp_path / "claude")
    assert options.thinking == {"type": "adaptive"}
    assert options.effort == level
    body = json.loads(options.env["CLAUDE_CODE_EXTRA_BODY"])
    assert "thinking" not in body and "effort" not in body.get("output_config", {})


def test_a_toolsets_instructions_reach_the_claude_code_system_prompt(
    tmp_path: Path, monkeypatch
):
    captured = []

    class Advised(AbstractToolset[None]):
        @property
        def id(self) -> str | None:
            return None

        async def get_tools(self, ctx):
            return {}

        async def call_tool(self, name, tool_args, ctx, tool):
            raise NotImplementedError

        async def get_instructions(self, ctx):
            return [InstructionPart("Plugin rule: from a toolset.")]

    async def info(options):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        captured.append(options)
        async for _ in prompt:
            pass
        for event in sdk_events():
            yield event

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def run():
        options = lockdown_options(tmp_path / "claude", str(tmp_path), "low")
        agent = Agent(
            ClaudeCodeModel("haiku", sdk_options=options),
            deps_type=type(None),
            instructions="Built-in prompt.",
            toolsets=[Advised()],
        )
        await agent.run("Hello", model_settings={"thinking": "low"})

    asyncio.run(run())
    prompt = captured[0].system_prompt
    assert "Built-in prompt." in prompt and "Plugin rule: from a toolset." in prompt


def test_cancelled_request_waits_for_sdk_query_cleanup(tmp_path: Path, monkeypatch):
    async def info(_):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def run():
        started = asyncio.Event()
        closed = asyncio.Event()

        async def query(prompt, options):
            try:
                started.set()
                await asyncio.Future()
                for event in sdk_events():
                    yield event
            finally:
                with anyio.CancelScope(shield=True):
                    await asyncio.sleep(0)
                    closed.set()

        monkeypatch.setattr(_transport, "inspect_cli", info)
        monkeypatch.setattr(_transport, "_query", query)
        model = ClaudeCodeModel(
            "haiku",
            sdk_options=lockdown_options(tmp_path / "claude", str(tmp_path), "low"),
        )
        async with asyncio.timeout(5):
            running = asyncio.create_task(Agent(model).run("Hello"))
            await started.wait()
            running.cancel()
            with pytest.raises(asyncio.CancelledError):
                await running
            assert closed.is_set()

    asyncio.run(run())


def test_missing_result_usage_does_not_use_partial_counts(tmp_path: Path, monkeypatch):
    async def info(_):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        for event in sdk_events():
            if isinstance(event, ResultMessage):
                event.usage = None
            yield event

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def run():
        model = ClaudeCodeModel(
            "haiku",
            sdk_options=lockdown_options(tmp_path / "claude", str(tmp_path), "low"),
        )
        result = await Agent(model).run("Hello")
        assert result.usage.input_tokens == result.usage.output_tokens == 0

    asyncio.run(run())


def test_lockdown_starts_claude_code_in_default_permission_mode(tmp_path: Path):
    options = lockdown_options(tmp_path / "claude", str(tmp_path), "low")
    assert options.permission_mode == "default"


def test_unset_sdk_effort_matches_catalog_default(tmp_path: Path):
    assert lockdown_options(tmp_path / "claude", str(tmp_path), None).effort == "medium"


def version_counting_binary(path: Path, counter: Path) -> Path:
    return executable(
        path,
        f"from pathlib import Path\n"
        f"with Path({str(counter)!r}).open('a') as output: output.write('version\\n')\n"
        "print('2.1.328 (Claude Code)')",
    )


def test_repeated_and_concurrent_lookups_inspect_binary_and_warn_once(
    tmp_path: Path, monkeypatch, caplog
):
    counter = tmp_path / "versions"
    installed = version_counting_binary(tmp_path / "path/claude", counter)
    monkeypatch.setenv("PATH", str(installed.parent))
    adapter = ClaudeCodeAccountAdapter()

    async def context(path, model):
        return 123456

    async def discovered(path):
        return {}

    monkeypatch.setattr(
        "verstehen.providers.claude_code.adapter.context_window", context
    )
    monkeypatch.setattr(
        "verstehen.providers.claude_code.adapter.discover_model_names", discovered
    )

    async def run():
        accounts = await asyncio.gather(*(adapter.accounts() for _ in range(3)))
        account = accounts[0][0]
        for _ in range(3):
            await adapter.accounts()
            models = await adapter.models(account)
            model = await adapter.build_model(
                account, ModelPick(account=account.id, model="haiku")
            )
            assert model is not None
            assert models[0].default_thinking_level == "medium"
            assert await adapter.context_limit(account, "haiku") == 123456
        adapter.close()

    asyncio.run(run())
    assert counter.read_text().splitlines() == ["version"]
    assert caplog.text.count("hasn't been tested with Verstehen") == 1


def test_version_probe_uses_the_binary_found_during_discovery(
    tmp_path: Path, monkeypatch
):
    first = executable(tmp_path / "first/claude", "print('2.1.327 (Claude Code)')")
    second = executable(tmp_path / "second/claude", "print('2.1.258 (Claude Code)')")
    discovered = iter((first, second))
    monkeypatch.setattr(binary, "resolve_binary", lambda: next(discovered))
    status = asyncio.run(ClaudeCodeAccountAdapter().status())
    assert status.path == first and status.state == "tested"


@pytest.mark.parametrize("change", ["mtime", "size", "inode", "symlink"])
def test_changed_binary_is_reinspected(tmp_path: Path, monkeypatch, change: str):
    counter = tmp_path / "versions"
    installed = version_counting_binary(tmp_path / "path/claude", counter)
    monkeypatch.setenv("PATH", str(installed.parent))
    adapter = ClaudeCodeAccountAdapter()

    async def run():
        before = await adapter.status()
        stat = installed.stat()
        if change == "mtime":
            os.utime(installed, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1))
        elif change == "size":
            with installed.open("a") as output:
                output.write("\n")
            os.utime(installed, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        elif change == "inode":
            replacement = version_counting_binary(tmp_path / "replacement", counter)
            os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            replacement.replace(installed)
        else:
            replacement = tmp_path / "replacement"
            replacement.hardlink_to(installed)
            installed.unlink()
            installed.symlink_to(replacement)
        after = await adapter.status()
        assert after.state == before.state == "untested"
        assert await adapter.status() is after

    asyncio.run(run())
    assert counter.read_text().splitlines() == ["version", "version"]


def test_status_and_catalog_use_safe_metadata(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(binary, "resolve_binary", lambda: None)
    with TestClient(
        create_app(Settings(tmp_path)), base_url="http://localhost"
    ) as client:
        status = client.get("/api/accounts/claude-code").json()
        assert status["state"] == "not_installed"
        assert status["minimum_version"] == binary.MINIMUM_VERSION
        assert status["tested_version"] == binary.TESTED_VERSION
        client.post("/api/models/refresh")
        catalog = client.get("/api/models").json()
        assert catalog["accounts"][0]["account"]["state"] == "not_installed"
        assert catalog["accounts"][0]["models"] == []


def test_seen_limits_cover_only_the_binary_already_inspected():
    adapter = ClaudeCodeAccountAdapter()
    adapter.runtime_limits = {
        ("/a/claude", "1.0", "haiku"): 100,
        ("/a/claude", "0.9", "opus"): 200,
        ("/b/claude", "1.0", "sonnet"): 300,
    }
    assert adapter.seen_limits() == {}
    adapter.binary_status = BinaryStatus(
        state="tested", path=Path("/a/claude"), version="1.0"
    )
    assert adapter.seen_limits() == {"haiku": 100}
    adapter.binary_status = BinaryStatus(
        state="too_old", path=Path("/a/claude"), version="1.0"
    )
    assert adapter.seen_limits() == {}
    adapter.binary_status = BinaryStatus(state="not_installed")
    assert adapter.seen_limits() == {}


def test_tool_use_deltas_stream_before_the_result_but_termination_waits_for_it(
    tmp_path: Path, monkeypatch
):
    seen_live = asyncio.Event()
    result_sent = False
    streamed_before_result = False

    async def info(_):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        nonlocal result_sent, streamed_before_result
        async for _ in prompt:
            pass
        start, *_, stop = [e for e in sdk_events() if isinstance(e, StreamEvent)]
        yield start
        for event in [
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {
                    "type": "tool_use",
                    "id": "tool-1",
                    "name": "mcp__pydantic_ai__say",
                    "input": {},
                },
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": '{"text": "Hi'},
            },
        ]:
            yield StreamEvent(uuid="event", session_id="test", event=event)
        try:
            await asyncio.wait_for(seen_live.wait(), 5)
            streamed_before_result = True
        except TimeoutError:
            pass
        for event in [
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {"stop_reason": "tool_use", "stop_sequence": None},
                "usage": {"output_tokens": 1},
            },
            {"type": "message_stop"},
        ]:
            yield StreamEvent(uuid="event", session_id="test", event=event)
        result_sent = True
        yield next(e for e in sdk_events() if isinstance(e, ResultMessage))

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def run():
        model = ClaudeCodeModel(
            "haiku",
            sdk_options=lockdown_options(tmp_path / "claude", str(tmp_path), "low"),
        )
        agent = Agent(model)

        @agent.tool_plain
        def say(text: str) -> str:
            return text

        async with model.request_stream(
            [ModelRequest.user_text_prompt("Hello")],
            None,
            ModelRequestParameters(
                function_tools=[agent._function_toolset.tools["say"].tool_def]
            ),
        ) as stream:
            async for _ in stream:
                if not seen_live.is_set():
                    seen_live.set()
                    assert not result_sent
        assert streamed_before_result and result_sent

    asyncio.run(run())


def test_input_frames_adds_1h_cache_breakpoint_on_last_cacheable_replayed_block():
    single = _request.input_frames(
        {"messages": [{"role": "user", "content": [{"type": "text", "text": "hi"}]}]}
    )
    single_msg = _request.object_value(single[0]["message"])
    single_blocks = single_msg["content"]
    assert isinstance(single_blocks, list) and isinstance(single_blocks[0], dict)
    assert "cache_control" not in single_blocks[0]

    reply_block: dict[str, JsonValue] = {"type": "text", "text": "reply"}
    frames = _request.input_frames(
        {
            "messages": [
                {"role": "user", "content": [{"type": "text", "text": "first"}]},
                {
                    "role": "assistant",
                    "content": [
                        reply_block,
                        {"type": "thinking", "thinking": "hmm", "signature": "sig"},
                    ],
                },
                {"role": "user", "content": [{"type": "text", "text": "second"}]},
            ]
        }
    )
    assert frames[0]["shouldQuery"] is False
    assistant_msg = _request.object_value(frames[1]["message"])
    assistant_blocks = assistant_msg["content"]
    assert isinstance(assistant_blocks, list)
    assert isinstance(assistant_blocks[0], dict) and isinstance(
        assistant_blocks[1], dict
    )
    assert assistant_blocks[0]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert "cache_control" not in assistant_blocks[1]
    final_msg = _request.object_value(frames[2]["message"])
    final_blocks = final_msg["content"]
    assert isinstance(final_blocks, list) and isinstance(final_blocks[0], dict)
    assert "cache_control" not in final_blocks[0]
    assert "cache_control" not in reply_block


@pytest.mark.parametrize(
    ("stop_details", "expected_message"),
    [
        (
            {"category": "cyber", "explanation": "Policy violation"},
            "The model refused to complete the request (cyber): Policy violation",
        ),
        (
            {"category": "cyber", "explanation": "  "},
            "The model refused to complete the request (cyber)",
        ),
        (
            {"explanation": "Policy violation"},
            "The model refused to complete the request: Policy violation",
        ),
        ({}, "The model refused to complete the request."),
        (None, "The model refused to complete the request."),
    ],
)
def test_streamed_refusals_surface_stop_details(
    tmp_path: Path, monkeypatch, stop_details, expected_message: str
):
    async def info(_):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        async for _ in prompt:
            pass
        delta: dict[str, JsonValue] = {"stop_reason": "refusal", "stop_sequence": None}
        if stop_details is not None:
            delta["stop_details"] = stop_details
        events = [
            {
                "type": "message_start",
                "message": {
                    "id": "test",
                    "type": "message",
                    "role": "assistant",
                    "model": "haiku",
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 1, "output_tokens": 0},
                },
            },
            {
                "type": "message_delta",
                "delta": delta,
                "usage": {"output_tokens": 0},
            },
            {"type": "message_stop"},
        ]
        for event in events:
            yield StreamEvent(uuid="event", session_id="test", event=event)
        yield next(e for e in sdk_events() if isinstance(e, ResultMessage))

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def run():
        model = ClaudeCodeModel(
            "haiku",
            sdk_options=lockdown_options(tmp_path / "claude", str(tmp_path), "low"),
        )
        with pytest.raises(ContentFilterError) as exc_info:
            await Agent(model).run("Hello")
        assert str(exc_info.value) == expected_message

    asyncio.run(run())


def test_non_streamed_assistant_refusal_raises_content_filter_error(
    tmp_path: Path, monkeypatch
):
    async def info(_):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        async for _ in prompt:
            pass
        yield AssistantMessage(content=[], model="haiku", stop_reason="refusal")
        yield next(e for e in sdk_events() if isinstance(e, ResultMessage))

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def run():
        model = ClaudeCodeModel(
            "haiku",
            sdk_options=lockdown_options(tmp_path / "claude", str(tmp_path), "low"),
        )
        with pytest.raises(ContentFilterError) as exc_info:
            await Agent(model).run("Hello")
        assert str(exc_info.value) == "The model refused to complete the request."

    asyncio.run(run())


def test_refusal_takes_precedence_over_later_result_error(tmp_path: Path, monkeypatch):
    async def info(_):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        async for _ in prompt:
            pass
        yield AssistantMessage(content=[], model="haiku", stop_reason="refusal")
        raise ResultError("Claude SDK error", data={"is_error": True})

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def run():
        model = ClaudeCodeModel(
            "haiku",
            sdk_options=lockdown_options(tmp_path / "claude", str(tmp_path), "low"),
        )
        with pytest.raises(ContentFilterError):
            await Agent(model).run("Hello")

    asyncio.run(run())


def test_refusal_takes_precedence_over_a_nonzero_exit_without_a_result(
    tmp_path: Path, monkeypatch
):
    async def info(_):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        async for _ in prompt:
            pass
        yield AssistantMessage(content=[], model="haiku", stop_reason="refusal")
        raise ProcessError("Command failed", exit_code=1)

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def run():
        model = ClaudeCodeModel(
            "haiku",
            sdk_options=lockdown_options(tmp_path / "claude", str(tmp_path), "low"),
        )
        with pytest.raises(ContentFilterError):
            await Agent(model).run("Hello")

    asyncio.run(run())


def test_a_run_can_enter_the_model_and_later_runs_still_work(
    tmp_path: Path, monkeypatch
):
    async def info(_):
        return {"account": {"apiProvider": "firstParty", "subscriptionType": "pro"}}

    async def query(prompt, options):
        async for _ in prompt:
            pass
        for event in sdk_events():
            yield event

    monkeypatch.setattr(_transport, "inspect_cli", info)
    monkeypatch.setattr(_transport, "_query", query)

    async def scenario():
        options = lockdown_options(tmp_path / "claude", str(tmp_path), "low")
        model = ClaudeCodeModel("haiku", sdk_options=options)
        async with model:
            assert (await Agent(model).run("Hello")).output == "Hello"
        assert (await Agent(model).run("Hello")).output == "Hello"

    asyncio.run(scenario())
