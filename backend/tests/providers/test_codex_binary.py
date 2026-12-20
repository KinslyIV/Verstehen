import asyncio
import json
from pathlib import Path

import pytest

from verstehen.providers.codex.binary import inspect_binary, resolve_binary
from verstehen.providers.codex.catalog import CATALOG_FILE
from verstehen.providers.codex.errors import CodexError


def executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\n")
    path.chmod(0o755)
    return path


@pytest.mark.parametrize(
    ("version", "state", "usable"),
    [
        ("0.177.2", "too_old", False),
        ("0.177.3", "tested", True),
        ("0.178.0", "untested", True),
        ("unknown", "not_installed", False),
    ],
)
def test_the_version_decides_whether_codex_is_usable(
    fake_codex, version, state, usable
):
    fake_codex.install("--fake-version", version)
    status = asyncio.run(inspect_binary(fake_codex.command))
    assert (status.state, status.usable) == (state, usable)
    assert (status.reason is None) == (state == "tested")


def test_a_missing_codex_is_not_installed():
    status = asyncio.run(inspect_binary(None))
    assert status.state == "not_installed"
    assert status.reason == "Install the Codex CLI."


def test_codex_is_found_on_path_before_the_install_folders(tmp_path: Path):
    home = tmp_path / "home"
    on_path = executable(tmp_path / "bin/codex")
    local = executable(home / ".local/bin/codex")
    assert resolve_binary({"PATH": str(on_path.parent)}, home) == on_path
    assert resolve_binary({"PATH": ""}, home) == local


def test_the_newest_nvm_node_wins(tmp_path: Path):
    executable(tmp_path / ".nvm/versions/node/v9.9.0/bin/codex")
    newest = executable(tmp_path / ".nvm/versions/node/v22.1.0/bin/codex")
    assert resolve_binary({}, tmp_path) == newest


def test_a_configured_command_is_the_only_candidate(tmp_path: Path):
    local = executable(tmp_path / ".local/bin/codex")
    configured = executable(tmp_path / "custom/codex")
    assert resolve_binary({}, tmp_path, configured) == configured
    assert resolve_binary({}, tmp_path, tmp_path / "missing") is None
    assert resolve_binary({}, tmp_path) == local


def test_the_catalog_keeps_codex_limits_and_the_process_gets_the_patched_file(
    fake_codex,
):
    async def scenario():
        async with fake_codex.client() as client:
            return await client.catalog()

    catalog = asyncio.run(scenario())
    assert [model.id for model in catalog.models] == ["gpt-fake", "gpt-fake-text"]
    model = catalog.find("gpt-fake")
    assert model is not None
    assert model.name == "GPT Fake"
    assert model.context_limit == 258_400
    assert model.thinking_levels == ["low", "medium", "high", "xhigh", "max"]
    assert model.accepts_images
    assert not catalog.find("gpt-fake-text").accepts_images

    path = fake_codex.home / CATALOG_FILE
    patched = json.loads(path.read_text())["models"][0]
    assert patched["context_window"] == patched["max_context_window"] == 872_000
    assert patched["tool_mode"] == "direct"
    assert patched["use_responses_lite"] is False
    assert patched["supports_parallel_tool_calls"] is True
    assert patched["multi_agent_version"] is None
    assert patched["apply_patch_tool_type"] is None
    assert patched["experimental_supported_tools"] == []
    server = next(
        line["command"]
        for line in fake_codex.logged("start")
        if line["command"][0] == "app-server"
    )
    assert server == [
        "app-server",
        "-c",
        f'model_catalog_json="{path}"',
        "-c",
        'cli_auth_credentials_store="file"',
    ]


def test_an_unreadable_model_list_is_a_codex_error(fake_codex, tmp_path: Path):
    models = tmp_path / "models.json"
    models.write_text('[{"visibility": "list"}]')
    fake_codex.install("--fake-models", str(models))

    async def scenario():
        async with fake_codex.client() as client:
            await client.catalog()

    with pytest.raises(CodexError, match="model list Verstehen can't read"):
        asyncio.run(scenario())


def test_nvm_style_env_node_shim_runs_without_node_on_path(tmp_path: Path, monkeypatch):
    nvm_bin = tmp_path / ".nvm/versions/node/v22.1.0/bin"
    nvm_bin.mkdir(parents=True)
    node = nvm_bin / "node"
    node.write_text('#!/bin/sh\necho "codex-cli 0.177.3"\n')
    node.chmod(0o755)
    shim = nvm_bin / "codex"
    shim.write_text("#!/usr/bin/env node\nconsole.log('ignored');\n")
    shim.chmod(0o755)

    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    status = asyncio.run(inspect_binary(shim))
    assert status.state == "tested"
    assert status.version == "0.177.3"
