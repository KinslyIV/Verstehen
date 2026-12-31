import asyncio
import json
import os
import stat
import tempfile
import tomllib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from verstehen.store.code_sessions import (
    AgentConversation,
    CodeAgentConversationsStore,
    CodeSessionsStore,
)
from verstehen.store.database import Database, open_database
from verstehen.store.migrate import migrate
from verstehen.store.sessions import SessionsStore
from verstehen.terminal.code_agent import (
    MISSING_CONVERSATION_NOTICE,
    CodeAgentLauncher,
    add_local_no_proxy,
)
from verstehen.terminal.service import TerminalService, build_terminal_env

FAKE_AGENTS = Path(__file__).parent.parent / "fixtures" / "fake_code_agents"
PROMPT = 'Teach "well".\nA backslash \\ and a tab\there.'
HOOK_PORT = 9


class Rig:
    """A terminal service launching the fake agents for one Code session."""

    def __init__(self, database: Database, folder: Path, session_id: str) -> None:
        self.folder = folder
        self.session_id = session_id
        self.conversations = CodeAgentConversationsStore(database)

        async def compose() -> str:
            return PROMPT

        launcher = CodeAgentLauncher(compose, self.conversations)
        launcher.api_port = HOOK_PORT
        self.service = TerminalService(
            which=lambda name: str(FAKE_AGENTS / name), code_agents=launcher
        )

    async def reconcile(self, *panes: tuple[str, str], restart_exited: bool = False):
        return await self.service.reconcile(
            self.session_id, self.folder, list(panes), restart_exited=restart_exited
        )

    async def started(self, agent: str) -> dict:
        """What the fake agent recorded about its launch, once it has started."""
        record = self.folder / f".fake-agent-{agent}.json"
        for _ in range(100):
            if record.exists() and record.read_text().endswith("}"):
                return json.loads(record.read_text())
            await asyncio.sleep(0.05)
        raise AssertionError(f"the fake {agent} never started")

    async def quit(self, pane_id: str) -> None:
        terminal = self.service.find_pane(self.session_id, pane_id)
        assert terminal is not None
        self.service.write(terminal.id, b"q\n")
        for _ in range(100):
            if terminal.exited:
                return
            await asyncio.sleep(0.05)
        raise AssertionError("the fake agent did not exit")

    async def restart_app(self, pane_id: str) -> None:
        """Like quitting and reopening the app: the agent ends and no terminal is left for the pane."""
        terminal = self.service.find_pane(self.session_id, pane_id)
        assert terminal is not None
        await self.quit(pane_id)
        await self.service.close(terminal.id)

    def forget_record(self, agent: str) -> None:
        (self.folder / f".fake-agent-{agent}.json").unlink(missing_ok=True)


@asynccontextmanager
async def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[Rig]:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "run"))
    (tmp_path / "run").mkdir()
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    folder = tmp_path / "project"
    folder.mkdir()
    async with open_database(tmp_path / "test.db") as database:
        await migrate(database)
        sessions_store = SessionsStore(database)
        session = sessions_store.new_session("project", kind="code")
        async with database.transaction() as connection:
            await sessions_store.insert(connection, session)
            await CodeSessionsStore(database).create(
                connection, session.id, str(folder)
            )
        harness = Rig(database, folder, session.id)
        try:
            yield harness
        finally:
            await harness.service.close_all()


def launch_directories(tmp_path: Path) -> list[Path]:
    root = tmp_path / "run" / "verstehen" / "code"
    return list(root.iterdir()) if root.exists() else []


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_a_new_claude_pane_starts_with_the_prompt_the_tools_the_hook_and_a_session_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            [pane] = await rig_.reconcile(("p1", "claude"))
            assert pane.error is None and pane.notice is None
            started = await rig_.started("claude")
            argv = started["argv"]
            [directory] = launch_directories(tmp_path)
            assert argv[:-1] == [
                "--append-system-prompt-file",
                str(directory / "prompt.md"),
                "--mcp-config",
                str(directory / "mcp.json"),
                "--settings",
                str(directory / "settings.json"),
                "--allowedTools",
                "mcp__verstehen__*",
                "--session-id",
            ]
            assert started["conversation_id"] == argv[-1]
            assert (directory / "prompt.md").read_text() == PROMPT
            mcp = json.loads((directory / "mcp.json").read_text())["mcpServers"]
            assert mcp["verstehen"] == {
                "type": "http",
                "url": f"http://127.0.0.1:{HOOK_PORT}/api/code/mcp",
                "headers": {"Authorization": "Bearer ${VERSTEHEN_CODE_TOKEN}"},
            }
            settings = json.loads((directory / "settings.json").read_text())
            hook = settings["hooks"]["Stop"][0]["hooks"][0]["command"]
            assert f"@{directory / 'auth-header'}" in hook
            assert hook.startswith("curl -q -s --noproxy '*' ")
            assert hook.endswith(f"http://127.0.0.1:{HOOK_PORT}/api/code/agent-turn")

    asyncio.run(run())


def test_the_token_is_only_in_the_agent_panes_environment_and_the_private_header_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.reconcile(("p1", "claude"))
            started = await rig_.started("claude")
            [directory] = launch_directories(tmp_path)
            header = (directory / "auth-header").read_text()
            token = header.removeprefix("Authorization: Bearer ").strip()
            assert started["token_in_environment"] is True
            assert not any(token in argument for argument in started["argv"])
            for name in ("prompt.md", "mcp.json", "settings.json"):
                assert token not in (directory / name).read_text()
            assert mode(directory) == 0o700
            assert {mode(path) for path in directory.iterdir()} == {0o600}
            assert rig_.service.pane_for_token(token) is not None
            assert rig_.service.pane_for_token("not-" + token) is None

    asyncio.run(run())


def test_launch_files_and_the_token_end_with_the_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.reconcile(("p1", "claude"))
            await rig_.started("claude")
            [directory] = launch_directories(tmp_path)
            token = (
                (directory / "auth-header")
                .read_text()
                .removeprefix("Authorization: Bearer ")
                .strip()
            )
            await rig_.quit("p1")
            assert launch_directories(tmp_path) == []
            assert rig_.service.pane_for_token(token) is None

    asyncio.run(run())


def test_closing_all_terminals_removes_every_launch_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.reconcile(("p1", "claude"), ("p2", "codex"))
            assert len(launch_directories(tmp_path)) == 2
            await rig_.service.close_all()
            assert launch_directories(tmp_path) == []

    asyncio.run(run())


def test_without_a_runtime_directory_the_launch_files_are_in_a_private_temp_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            monkeypatch.delenv("XDG_RUNTIME_DIR")
            (tmp_path / "tmp").mkdir()
            monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
            await rig_.reconcile(("p1", "claude"))
            started = await rig_.started("claude")
            directory = Path(started["argv"][1]).parent
            assert directory.parent == tmp_path / "tmp"
            assert mode(directory) == 0o700
            await rig_.service.close_all()
            assert not directory.exists()

    asyncio.run(run())


def test_a_claude_pane_resumes_its_recorded_conversation_when_the_transcript_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.reconcile(("p1", "claude"))
            first = await rig_.started("claude")
            transcript = (
                rig_.folder / ".fake-agent" / f"{first['conversation_id']}.jsonl"
            )
            await rig_.conversations.record(
                AgentConversation(
                    session_id=rig_.session_id,
                    pane_id="p1",
                    agent="claude",
                    conversation_id=first["conversation_id"],
                    transcript_path=str(transcript),
                )
            )
            await rig_.restart_app("p1")
            rig_.forget_record("claude")
            [pane] = await rig_.reconcile(("p1", "claude"), restart_exited=True)
            assert pane.notice is None
            second = await rig_.started("claude")
            assert second["argv"][-2:] == ["--resume", first["conversation_id"]]

    asyncio.run(run())


def test_a_claude_pane_whose_transcript_is_gone_starts_fresh_with_a_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.reconcile(("p1", "claude"))
            first = await rig_.started("claude")
            transcript = (
                rig_.folder / ".fake-agent" / f"{first['conversation_id']}.jsonl"
            )
            await rig_.conversations.record(
                AgentConversation(
                    session_id=rig_.session_id,
                    pane_id="p1",
                    agent="claude",
                    conversation_id=first["conversation_id"],
                    transcript_path=str(transcript),
                )
            )
            await rig_.restart_app("p1")
            transcript.unlink()
            rig_.forget_record("claude")
            [pane] = await rig_.reconcile(("p1", "claude"), restart_exited=True)
            assert pane.notice == MISSING_CONVERSATION_NOTICE
            second = await rig_.started("claude")
            assert second["argv"][-2] == "--session-id"
            assert second["argv"][-1] != first["conversation_id"]
            assert await rig_.conversations.get(rig_.session_id, "p1") is None
            [again] = await rig_.reconcile(("p1", "claude"))
            assert again.notice == MISSING_CONVERSATION_NOTICE

    asyncio.run(run())


def test_a_codex_pane_gets_its_instructions_tools_and_hook_as_config_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.reconcile(("p1", "codex"))
            started = await rig_.started("codex")
            argv = started["argv"]
            [directory] = launch_directories(tmp_path)
            assert argv[0::2] == ["-c"] * 6
            overrides = {
                key: tomllib.loads(f"v = {value}")["v"]
                for key, _, value in (pair.partition("=") for pair in argv[1::2])
            }
            assert overrides == {
                "developer_instructions": PROMPT,
                "mcp_servers.verstehen.url": f"http://127.0.0.1:{HOOK_PORT}/api/code/mcp",
                "mcp_servers.verstehen.bearer_token_env_var": "VERSTEHEN_CODE_TOKEN",
                "mcp_servers.verstehen.default_tools_approval_mode": "approve",
                "mcp_servers.verstehen.tool_timeout_sec": 300,
                "notify": [
                    "curl",
                    "-q",
                    "-s",
                    "--noproxy",
                    "*",
                    "-H",
                    f"@{directory / 'auth-header'}",
                    f"http://127.0.0.1:{HOOK_PORT}/api/code/agent-turn",
                    "--data-binary",
                ],
            }
            token = (directory / "auth-header").read_text().split("Bearer ")[1].strip()
            assert not any(token in argument for argument in argv)
            assert started["token_in_environment"] is True

    asyncio.run(run())


def test_a_codex_pane_resumes_a_recorded_thread_whose_rollout_file_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            rollout = (
                tmp_path
                / "codex-home/sessions/2026/12/02/rollout-2026-12-02T10-00-00-thread-1.jsonl"
            )
            rollout.parent.mkdir(parents=True)
            rollout.write_text("{}\n")
            await rig_.conversations.record(
                AgentConversation(
                    session_id=rig_.session_id,
                    pane_id="p1",
                    agent="codex",
                    conversation_id="thread-1",
                )
            )
            [pane] = await rig_.reconcile(("p1", "codex"))
            assert pane.notice is None
            started = await rig_.started("codex")
            assert started["argv"][0] == "resume"
            assert started["argv"][-1] == "thread-1"
            assert started["conversation_id"] == "thread-1"

    asyncio.run(run())


def test_a_codex_pane_looks_for_its_rollout_in_the_home_of_the_codex_it_launched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            rollout = (
                tmp_path
                / "home/.codex/sessions/rollout-2026-12-02T10-00-00-thread-1.jsonl"
            )
            rollout.parent.mkdir(parents=True)
            rollout.write_text("{}\n")
            await rig_.conversations.record(
                AgentConversation(
                    session_id=rig_.session_id,
                    pane_id="p1",
                    agent="codex",
                    conversation_id="thread-1",
                )
            )
            [pane] = await rig_.reconcile(("p1", "codex"))
            assert pane.notice == MISSING_CONVERSATION_NOTICE

    asyncio.run(run())


def test_an_agent_pane_never_proxies_the_local_app_and_keeps_an_existing_no_proxy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            monkeypatch.setenv("NO_PROXY", "corp.example")
            await rig_.reconcile(("p1", "claude"))
            started = await rig_.started("claude")
            assert started["no_proxy"] == "corp.example,127.0.0.1,localhost"

    asyncio.run(run())


def test_a_failed_start_removes_the_launch_files_and_never_registers_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:

            def broken_openpty():
                raise RuntimeError("no ptys left")

            monkeypatch.setattr(os, "openpty", broken_openpty)
            with pytest.raises(RuntimeError):
                await rig_.reconcile(("p1", "claude"))
            assert launch_directories(tmp_path) == []
            assert rig_.service._launches == {}

    asyncio.run(run())


def test_a_non_ascii_token_is_just_an_unknown_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.reconcile(("p1", "claude"))
            assert rig_.service.pane_for_token("tökén-é") is None

    asyncio.run(run())


def test_a_codex_pane_whose_rollout_file_is_gone_starts_fresh_with_a_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.conversations.record(
                AgentConversation(
                    session_id=rig_.session_id,
                    pane_id="p1",
                    agent="codex",
                    conversation_id="thread-1",
                )
            )
            [pane] = await rig_.reconcile(("p1", "codex"))
            assert pane.notice == MISSING_CONVERSATION_NOTICE
            started = await rig_.started("codex")
            assert started["argv"][0] == "-c"
            assert started["conversation_id"] != "thread-1"

    asyncio.run(run())


def test_removing_a_pane_from_the_layout_deletes_its_saved_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            for pane_id in ("p1", "p2"):
                await rig_.conversations.record(
                    AgentConversation(
                        session_id=rig_.session_id,
                        pane_id=pane_id,
                        agent="claude",
                        conversation_id=f"conv-{pane_id}",
                        transcript_path="/nowhere.jsonl",
                    )
                )
            await rig_.reconcile(("p2", "shell"))
            assert await rig_.conversations.get(rig_.session_id, "p1") is None
            assert await rig_.conversations.get(rig_.session_id, "p2") is not None

    asyncio.run(run())


def test_a_shell_pane_starts_plain_without_a_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("VERSTEHEN_CODE_TOKEN", "leaked")

    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            [pane] = await rig_.reconcile(("p1", "shell"))
            assert pane.terminal is not None and pane.notice is None
            assert launch_directories(tmp_path) == []
            assert "VERSTEHEN_CODE_TOKEN" not in build_terminal_env()

    asyncio.run(run())


def test_terminals_do_not_inherit_the_session_markers_of_a_claude_code_that_started_the_app(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setenv("CLAUDE_CODE_CHILD_SESSION", "1")
    monkeypatch.setenv("CLAUDE_CODE_MESSAGING_TOKEN", "secret")
    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("CLAUDE_CODE_MAX_OUTPUT_TOKENS", "4096")

    env = build_terminal_env()

    assert {
        "CLAUDE_CODE_CHILD_SESSION",
        "CLAUDE_CODE_MESSAGING_TOKEN",
        "CLAUDECODE",
    }.isdisjoint(env)
    assert env["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == "4096"


@pytest.mark.parametrize(
    ("given", "upper", "lower"),
    [
        (
            {"NO_PROXY": "internal.example"},
            "internal.example,127.0.0.1,localhost",
            "internal.example,127.0.0.1,localhost",
        ),
        (
            {"no_proxy": "a.example, b.example"},
            "a.example,b.example,127.0.0.1,localhost",
            "a.example,b.example,127.0.0.1,localhost",
        ),
        (
            {"NO_PROXY": "internal.example", "no_proxy": "localhost"},
            "internal.example,127.0.0.1,localhost",
            "localhost,127.0.0.1,localhost",
        ),
        ({"NO_PROXY": "*"}, "*", "*"),
        ({}, "127.0.0.1,localhost", "127.0.0.1,localhost"),
    ],
)
def test_both_no_proxy_spellings_keep_the_learners_exclusions(
    given: dict[str, str], upper: str, lower: str
):
    env = dict(given)

    add_local_no_proxy(env)

    assert (env["NO_PROXY"], env["no_proxy"]) == (upper, lower)


def test_a_new_pi_pane_starts_with_the_extension_the_prompt_and_a_session_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            [pane] = await rig_.reconcile(("p1", "pi"))
            assert pane.error is None and pane.notice is None
            started = await rig_.started("pi")
            argv = started["argv"]
            [directory] = launch_directories(tmp_path)
            assert argv[:-1] == [
                "-e",
                str(directory / "verstehen.ts"),
                "--append-system-prompt",
                str(directory / "prompt.md"),
                "--session-id",
            ]
            assert started["conversation_id"] == argv[-1]
            assert (directory / "prompt.md").read_text() == PROMPT
            assert started["pi_mcp"] == {
                "name": "verstehen",
                "url": f"http://127.0.0.1:{HOOK_PORT}/api/code/mcp",
                "headers": {"Authorization": "pane token"},
                "exposure": "direct",
            }
            token = (directory / "auth-header").read_text().split("Bearer ")[1].strip()
            assert started["token_in_environment"] is True
            assert not any(token in argument for argument in argv)
            for name in ("prompt.md", "verstehen.ts"):
                assert token not in (directory / name).read_text()

    asyncio.run(run())


def test_a_pi_pane_resumes_its_recorded_session_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.reconcile(("p1", "pi"))
            first = await rig_.started("pi")
            session_file = (
                rig_.folder / ".fake-agent" / f"{first['conversation_id']}.jsonl"
            )
            await rig_.conversations.record(
                AgentConversation(
                    session_id=rig_.session_id,
                    pane_id="p1",
                    agent="pi",
                    conversation_id=first["conversation_id"],
                    transcript_path=str(session_file),
                )
            )
            await rig_.restart_app("p1")
            rig_.forget_record("pi")
            [pane] = await rig_.reconcile(("p1", "pi"), restart_exited=True)
            assert pane.notice is None
            second = await rig_.started("pi")
            assert second["argv"][-2:] == ["--session", str(session_file)]
            assert second["conversation_id"] == first["conversation_id"]

    asyncio.run(run())


def test_a_pi_pane_without_a_recorded_session_file_starts_fresh_with_a_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    async def run():
        async with rig(tmp_path, monkeypatch) as rig_:
            await rig_.conversations.record(
                AgentConversation(
                    session_id=rig_.session_id,
                    pane_id="p1",
                    agent="pi",
                    conversation_id="pi-session-1",
                )
            )
            [pane] = await rig_.reconcile(("p1", "pi"))
            assert pane.notice == MISSING_CONVERSATION_NOTICE
            started = await rig_.started("pi")
            assert started["argv"][-2] == "--session-id"

    asyncio.run(run())
