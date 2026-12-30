import json
import shlex
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from verstehen.terminal.integrations import (
    AGENTS,
    IntegrationAgent,
    IntegrationManager,
    integration_executable,
)
from verstehen.terminal.integrations.files import FileChange
from verstehen.terminal.integrations.native import HookAgent, native_hook

PERSONAL_MCP = {"mcpServers": {"mine": {"command": "personal"}}}
PERSONAL_HOOK = {
    "matcher": "startup",
    "hooks": [{"type": "command", "command": "mine"}],
}


def save_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload))


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    personal = tmp_path / "home"
    personal.mkdir()
    monkeypatch.setenv("HOME", str(personal))
    monkeypatch.setenv("VERSTEHEN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.delenv("VERSTEHEN_CODE_TOKEN", raising=False)
    return personal


@pytest.fixture
def installer(home: Path) -> IntegrationManager:
    return IntegrationManager(home.parent / "data", home=home, environ={})


def test_install_and_disable_preserve_personal_configurations(
    installer: IntegrationManager, home: Path
):
    original_toml = b'# Personal comment\n[mcp_servers.mine]\ncommand = "personal"'
    claude_hooks = {"hooks": {"SessionStart": [PERSONAL_HOOK]}, "model": "personal"}
    codex_hooks = {
        "hooks": {"SessionStart": [PERSONAL_HOOK]},
        "description": "Personal",
    }
    save_json(home / ".claude/settings.json", claude_hooks)
    save_json(home / ".claude.json", PERSONAL_MCP)
    save_json(home / ".codex/hooks.json", codex_hooks)
    save_json(home / ".omp/agent/mcp.json", PERSONAL_MCP)
    config_toml = home / ".codex/config.toml"
    config_toml.write_bytes(original_toml)
    config_toml.chmod(0o640)

    for agent in AGENTS:
        assert installer.install(agent).state == "installed"
        assert installer.install(agent).state == "installed"

    assert all(result.state == "installed" for result in installer.status_all())
    assert config_toml.stat().st_mode & 0o777 == 0o640
    codex_config = tomllib.loads(config_toml.read_text())
    codex_mcp = codex_config["mcp_servers"]["verstehen_external"]
    assert codex_mcp["command"] == integration_executable()
    assert codex_mcp["args"] == ["mcp", "--native"]
    assert codex_config["mcp_servers"]["mine"] == {"command": "personal"}
    for mcp_file in (home / ".claude.json", home / ".omp/agent/mcp.json"):
        server = json.loads(mcp_file.read_text())["mcpServers"]["verstehen"]
        assert server["args"] == ["mcp", "--native"]
        assert server["env"]["VERSTEHEN_DATA_DIR"] == str(installer.data_dir)
    for agent, hook_file in (
        ("claude", home / ".claude/settings.json"),
        ("codex", home / ".codex/hooks.json"),
    ):
        hooks = json.loads(hook_file.read_text())["hooks"]
        assert hooks["SessionStart"][0] == PERSONAL_HOOK
        assert ("SessionEnd" in hooks) == (agent == "claude")
        for event in ("SessionStart", "UserPromptSubmit", "Stop"):
            command = hooks[event][-1]["hooks"][0]["command"]
            assert shlex.split(command)[-3:] == [
                integration_executable(),
                "agent-native-hook",
                agent,
            ]

    for agent in AGENTS:
        assert installer.disable(agent).state == "disabled"
        assert installer.disable(agent).state == "disabled"
    assert config_toml.read_bytes() == original_toml
    assert json.loads((home / ".claude/settings.json").read_text()) == claude_hooks
    assert json.loads((home / ".codex/hooks.json").read_text()) == codex_hooks
    assert json.loads((home / ".claude.json").read_text()) == PERSONAL_MCP
    assert json.loads((home / ".omp/agent/mcp.json").read_text()) == PERSONAL_MCP
    assert not (home / ".pi/agent/extensions/verstehen.js").exists()


def test_executable_resolution_uses_the_installed_app_or_console_script(
    home: Path, monkeypatch: pytest.MonkeyPatch
):
    executable = home / "python"
    monkeypatch.setattr(sys, "executable", str(executable))
    with monkeypatch.context() as frozen:
        frozen.setattr(sys, "frozen", True, raising=False)
        assert integration_executable() == str(executable)

    console = home / "verstehen"
    console.touch(mode=0o700)
    monkeypatch.setenv("PATH", "")
    assert integration_executable() == str(console)

    (home / "bin").mkdir()
    fallback = home / "bin/verstehen"
    console.rename(fallback)
    monkeypatch.setenv("PATH", str(fallback.parent))
    assert integration_executable() == str(fallback)


def test_repair_restores_missing_files_but_preserves_user_modifications(
    installer: IntegrationManager, home: Path
):
    path = home / ".claude/skills/verstehen/SKILL.md"
    assert installer.install("claude").state == "installed"
    original = path.read_bytes()
    path.unlink()

    assert installer.status("claude").state == "repair_needed"
    assert installer.update("claude").state == "repair_needed"
    assert not path.exists()
    assert installer.repair("claude").state == "installed"
    assert path.read_bytes() == original

    path.write_bytes(b"personal changes")
    assert installer.status("claude").state == "conflict"
    assert installer.repair("claude").state == "conflict"
    assert installer.disable("claude").state == "conflict"
    assert path.read_bytes() == b"personal changes"
    assert (home / ".claude/settings.json").exists()


@pytest.mark.parametrize("linked", [False, True])
def test_unowned_configs_are_never_adopted_or_partly_installed(
    installer: IntegrationManager, home: Path, linked: bool
):
    path = home / ".claude.json"
    payload = {"mcpServers": {"verstehen": {"command": "personal"}}}
    if linked:
        other = home / "other.json"
        save_json(other, payload)
        path.symlink_to(other)
    else:
        save_json(path, payload)

    assert installer.install("claude").state == "conflict"
    assert json.loads(path.read_text()) == payload
    assert not (home / ".claude/settings.json").exists()
    assert not (home / ".claude/skills").exists()


def test_auto_update_uses_ownership_without_enabling_other_integrations(
    installer: IntegrationManager, home: Path
):
    (home / ".claude.json").write_text("invalid JSON")
    assert installer.update_enabled() == []
    assert not installer.state_dir.exists()
    assert installer.install("codex").state == "installed"
    assert installer.install("pi").state == "installed"

    upgraded = IntegrationManager(
        installer.data_dir,
        home=home,
        environ={},
        executable=str(home / "new verstehen"),
    )
    assert upgraded.status("codex").state == "outdated"
    assert [status.agent for status in upgraded.update_enabled()] == ["codex", "pi"]
    assert upgraded.status("codex").state == "installed"
    assert upgraded.status("pi").state == "installed"
    assert not (home / ".omp").exists()
    assert (home / ".claude.json").read_text() == "invalid JSON"


def test_repair_can_finish_a_partially_applied_install(
    installer: IntegrationManager, home: Path, monkeypatch: pytest.MonkeyPatch
):
    apply = FileChange.apply

    def fail_on_mcp(change: FileChange) -> None:
        if change.path == home / ".claude.json":
            raise PermissionError("test write failure")
        apply(change)

    with monkeypatch.context() as patch:
        patch.setattr(FileChange, "apply", fail_on_mcp)
        assert installer.install("claude").state == "conflict"
    assert installer.status("claude").state == "repair_needed"
    assert installer.repair("claude").state == "installed"
    assert installer.disable("claude").state == "disabled"
    assert not (home / ".claude/settings.json").exists()


def test_install_honors_agent_config_directories_and_omp_profiles(home: Path):
    installer = IntegrationManager(
        home.parent / "data",
        home=home,
        environ={
            "CLAUDE_CONFIG_DIR": str(home / "custom-claude"),
            "CODEX_HOME": str(home / "custom-codex"),
            "PI_CODING_AGENT_DIR": str(home / "custom-pi"),
            "PI_CONFIG_DIR": "custom-omp",
            "OMP_PROFILE": "study.group",
        },
    )
    assert all(installer.install(agent).state == "installed" for agent in AGENTS)
    assert (home / "custom-claude/.claude.json").exists()
    assert (home / "custom-codex/hooks.json").exists()
    assert (home / "custom-pi/extensions/verstehen.js").exists()
    assert (home / "custom-omp/profiles/study.group/agent/mcp.json").exists()


@pytest.fixture
def fake_hook(home: Path) -> tuple[Path, Path]:
    hook = home / "fake-verstehen"
    calls = home / "hook-calls.jsonl"
    hook.write_text(
        f"""#!{sys.executable}
import json
import pathlib
import sys

payload = json.load(sys.stdin)
action = sys.argv[3]
with pathlib.Path({str(calls)!r}).open('a') as file:
    file.write(json.dumps([sys.argv[1:], payload]) + '\\n')
print(json.dumps({{
    'active': action not in ('off', 'status'),
    'instructions': 'Teaching instructions',
    'notice': action if action in ('on', 'off', 'status') else '',
}}))
"""
    )
    hook.chmod(0o700)
    return hook, calls


@pytest.mark.parametrize(
    "agent,command", [("claude", "/verstehen"), ("codex", "$verstehen")]
)
def test_command_hooks_use_native_session_id_and_keep_prompts_local(
    agent: HookAgent, command: str, fake_hook: tuple[Path, Path], home: Path
):
    executable, calls = fake_hook
    event = {
        "session_id": "native-session-id",
        "cwd": str(home),
        "transcript_path": "/agent/transcript.jsonl",
    }
    assert (
        native_hook(
            agent, {**event, "hook_event_name": "SessionStart"}, str(executable)
        )
        == {}
    )
    assert (
        native_hook(agent, {**event, "hook_event_name": "Stop"}, str(executable)) == {}
    )
    for prompt, action in (
        ("Activate Verstehen for this conversation.", "on"),
        ("Disable Verstehen for this conversation.", "off"),
        ("Deactivate Verstehen for this conversation.", "off"),
        (command, "on"),
        (f"{command} off", "off"),
        (f"{command} status", "status"),
        ("My private note says: activate Verstehen.", "prompt"),
    ):
        output = native_hook(
            agent,
            {**event, "hook_event_name": "UserPromptSubmit", "prompt": prompt},
            str(executable),
        )
        if action in ("on", "prompt"):
            assert output["hookSpecificOutput"] == {
                "hookEventName": "UserPromptSubmit",
                "additionalContext": "Teaching instructions",
            }
        if action == "off":
            context = output["hookSpecificOutput"]
            assert isinstance(context, dict)
            assert "Disregard" in context["additionalContext"]
        if action in ("on", "off", "status"):
            assert output["systemMessage"] == action

    observed = [json.loads(line) for line in calls.read_text().splitlines()]
    assert [argv for argv, _ in observed] == [
        ["agent-hook", agent, action]
        for action in (
            "start",
            "stop",
            "on",
            "off",
            "off",
            "on",
            "off",
            "status",
            "prompt",
        )
    ]
    assert all(payload == event for _, payload in observed)


def test_native_command_hooks_skip_embedded_and_subagent_callbacks(
    fake_hook: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, home: Path
):
    hook, calls = fake_hook
    event = {"session_id": "sid", "cwd": str(home), "hook_event_name": "Stop"}
    for agent, field in (("claude", "agent_id"), ("codex", "subagent")):
        assert not native_hook(agent, {**event, field: "another-agent"}, str(hook))
    monkeypatch.setenv("VERSTEHEN_CODE_TOKEN", "test-token")
    assert not native_hook("claude", event, str(hook))
    assert not calls.exists()


@pytest.mark.parametrize("agent", ["pi", "omp"])
def test_extension_lifecycle_commands_and_context(
    agent: IntegrationAgent, home: Path, fake_hook: tuple[Path, Path]
):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is required for the native extension fixture")
    hook, calls = fake_hook
    installer = IntegrationManager(
        home.parent / "data", executable=str(hook), home=home, environ={}
    )
    assert installer.install(agent).state == "installed"
    extension = home / f".{agent}/agent/extensions/verstehen.js"
    harness = """
const { default: load } = await import(process.argv[1]);
const agent = process.argv[2];
const isPi = agent === "pi";
const events = {};
const notices = [];
const commands = {};
const mcp = [];
const host = {
  on: (name, handler) => events[name] = handler,
  registerCommand: (name, command) => commands[name] = command,
  registerMcpServer: (name, config) => mcp.push([name, config]),
};
process.env.VERSTEHEN_CODE_TOKEN = "test-token";
load(host);
const embedded = Object.keys(events).length;
delete process.env.VERSTEHEN_CODE_TOKEN;
load(host);
const ctx = {
  cwd: process.env.HOME,
  sessionManager: {
    getSessionId: () => "native-session-id",
    getSessionFile: () => "/tmp/conversation.jsonl",
  },
  hasUI: true,
  ui: { notify: (notice) => notices.push(notice) },
};
await events.session_start({}, ctx);
for (const text of [
  "Activate Verstehen for this conversation.",
  "Disable Verstehen for this conversation.",
  "Deactivate Verstehen for this conversation.",
]) {
  const result = await events.input({ text, source: "interactive" }, ctx);
  if (isPi ? result.action !== "handled" : !result.handled) throw Error("Input was not handled");
}
await events.input({ text: "Activate Verstehen", source: "extension" }, ctx);
for (const args of ["", "status", "off"]) await commands.verstehen.handler(args, ctx);
const prompt = await events.before_agent_start({
  systemPrompt: isPi ? "Personal context" : ["Personal context"],
  prompt: "A private prompt", reason: "prompt",
}, ctx);
await events[isPi ? "agent_settled" : "agent_end"]({}, ctx);
console.log(JSON.stringify({ prompt, notices, embedded, mcp }));
"""
    result = subprocess.run(
        [node, "--input-type=module", "-e", harness, extension.as_uri(), agent],
        env={"HOME": str(home), "VERSTEHEN_DATA_DIR": str(installer.data_dir)},
        timeout=30,
        capture_output=True,
        text=True,
        check=True,
    )
    output = json.loads(result.stdout)
    assert output["prompt"] == {
        "systemPrompt": (
            "Personal context\n\nTeaching instructions"
            if agent == "pi"
            else ["Personal context", "Teaching instructions"]
        )
    }
    assert output["notices"] == ["on", "off", "off", "on", "status", "off"]
    assert output["embedded"] == 0
    if agent == "pi":
        assert output["mcp"][0][1]["args"] == ["mcp", "--native"]
    else:
        assert output["mcp"] == []
    observed = [json.loads(line) for line in calls.read_text().splitlines()]
    assert [argv for argv, _ in observed] == [
        ["agent-hook", agent, action]
        for action in (
            "start",
            "on",
            "off",
            "off",
            "on",
            "status",
            "off",
            "prompt",
            "stop",
        )
    ]
    assert all(
        payload
        == {
            "session_id": "native-session-id",
            "cwd": str(home),
            "transcript_path": "/tmp/conversation.jsonl",
        }
        for _, payload in observed
    )
