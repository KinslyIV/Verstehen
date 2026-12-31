import asyncio
import json
import os
import secrets
import shlex
import shutil
import tempfile
from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import uuid4

from verstehen.store.code_sessions import AgentConversation, CodeAgentConversationsStore
from verstehen.terminal.agents import TOOL_CALL_SECONDS, TerminalRefused
from verstehen.terminal.transcript_files import (
    claude_transcript_path,
    find_codex_rollout,
)

CODE_MCP_PATH = "/api/code/mcp"
AGENT_TURN_PATH = "/api/code/agent-turn"
TOKEN_ENV = "VERSTEHEN_CODE_TOKEN"
MISSING_CONVERSATION_NOTICE = "Previous conversation not found, started a new one"
AgentKind = Literal["claude", "codex", "pi"]


@dataclass(frozen=True)
class CodeAgentLaunch:
    """How one agent pane starts: its argv, its token (valid while the pane runs), and its private files.
    `notice` tells the learner why the pane did not resume its conversation.
    """

    argv: list[str]
    token: str
    directory: Path
    notice: str | None = None

    @property
    def env(self) -> dict[str, str]:
        """Added to the agent pane's environment only; never put in `argv`."""
        return {TOKEN_ENV: self.token}

    def remove(self) -> None:
        shutil.rmtree(self.directory, ignore_errors=True)


PI_EXTENSION = """\
export default function (pi: any) {{
  const authorization = `Bearer ${{process.env.{token_env}}}`;
  pi.registerMcpServer("verstehen", {{
    url: {mcp_url},
    headers: {{ Authorization: authorization }},
    exposure: "direct",
  }});
  pi.on("agent_settled", (_event: any, ctx: any) => {{
    const body = JSON.stringify({{
      session_id: ctx.sessionManager.getSessionId(),
      session_file: ctx.sessionManager.getSessionFile() ?? null,
    }});
    const headers = {{ Authorization: authorization, "Content-Type": "application/json" }};
    fetch({turn_url}, {{ method: "POST", headers, body }}).catch(() => {{}});
  }});
}}
"""


def add_local_no_proxy(env: dict[str, str]) -> None:
    """Keep the agents' own HTTP clients from proxying the app's local address. Each spelling keeps
    its own list (the other one fills a missing list), so either client keeps the learner's exclusions.
    """
    upper, lower = env.get("NO_PROXY") or "", env.get("no_proxy") or ""
    env["NO_PROXY"] = with_loopback(upper or lower)
    env["no_proxy"] = with_loopback(lower or upper)


def with_loopback(no_proxy: str) -> str:
    hosts = [host.strip() for host in no_proxy.split(",") if host.strip()]
    return "*" if hosts == ["*"] else ",".join([*hosts, "127.0.0.1", "localhost"])


def toml_string(text: str) -> str:
    """A TOML basic string: JSON's escapes are TOML's, apart from DEL."""
    return json.dumps(text, ensure_ascii=False).replace("\x7f", "\\u007f")


def launch_directory() -> Path:
    """A new `0700` directory under `$XDG_RUNTIME_DIR/verstehen/code`, or a private temp one."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime:
        return Path(tempfile.mkdtemp(prefix="verstehen-code-"))
    root = Path(runtime) / "verstehen" / "code"
    root.mkdir(parents=True, exist_ok=True)
    for directory in (root.parent, root):
        directory.chmod(0o700)
    return Path(tempfile.mkdtemp(dir=root))


def write_private(path: Path, text: str) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)


class CodeAgentLauncher:
    """Builds the `CodeAgentLaunch` of each Claude Code, Codex, or pi pane and decides what it resumes."""

    def __init__(
        self,
        compose_prompt: Callable[[], Awaitable[str]],
        conversations: CodeAgentConversationsStore,
    ) -> None:
        self.compose_prompt = compose_prompt
        self.conversations = conversations
        self.api_port: int | None = None

    async def prepare(
        self,
        session_id: str,
        pane_id: str,
        agent: AgentKind,
        executable: str,
        folder: str | Path,
    ) -> CodeAgentLaunch:
        """Compose the prompt, choose resume or a new conversation, and write the pane's files."""
        prompt = await self.compose_prompt()
        resumed, notice = await self._conversation_to_resume(
            session_id, pane_id, agent, folder
        )
        resumed_id = None if resumed is None else resumed.conversation_id
        token = secrets.token_urlsafe(32)
        directory = launch_directory()
        try:
            write_private(directory / "auth-header", f"Authorization: Bearer {token}\n")
            if agent == "claude":
                argv = self._claude_argv(
                    executable,
                    directory,
                    prompt,
                    resumed_id or str(uuid4()),
                    resumed is not None,
                )
            elif agent == "pi":
                session_file = None if resumed is None else resumed.transcript_path
                argv = self._pi_argv(executable, directory, prompt, session_file)
            else:
                argv = self._codex_argv(executable, directory, prompt, resumed_id)
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        return CodeAgentLaunch(argv, token, directory, notice)

    async def forget_other_panes(self, session_id: str, keep: Collection[str]) -> None:
        """Delete the saved conversations of panes the layout no longer has."""
        await self.conversations.delete_other_panes(session_id, keep)

    async def _conversation_to_resume(
        self, session_id: str, pane_id: str, agent: AgentKind, folder: str | Path
    ) -> tuple[AgentConversation | None, str | None]:
        saved = await self.conversations.get(session_id, pane_id)
        if saved is None:
            return None, None
        if saved.agent == agent and await asyncio.to_thread(
            transcript_exists, saved, folder
        ):
            return saved, None
        await self.conversations.delete_pane(session_id, pane_id)
        return None, MISSING_CONVERSATION_NOTICE

    @property
    def _url(self) -> str:
        if self.api_port is None:
            raise TerminalRefused(
                "The app's address is not known yet.", status_code=503
            )
        return f"http://127.0.0.1:{self.api_port}"

    def _claude_argv(
        self,
        executable: str,
        directory: Path,
        prompt: str,
        conversation_id: str,
        resume: bool,
    ) -> list[str]:
        write_private(directory / "prompt.md", prompt)
        mcp_config = {
            "mcpServers": {
                "verstehen": {
                    "type": "http",
                    "url": f"{self._url}{CODE_MCP_PATH}",
                    "headers": {"Authorization": f"Bearer ${{{TOKEN_ENV}}}"},
                }
            }
        }
        write_private(directory / "mcp.json", json.dumps(mcp_config, indent=2))
        hook = " ".join(
            [
                "curl -q -s --noproxy '*' -X POST",
                "-H",
                shlex.quote(f"@{directory / 'auth-header'}"),
                '-H "Content-Type: application/json" --data-binary @-',
                shlex.quote(f"{self._url}{AGENT_TURN_PATH}"),
            ]
        )
        settings = {
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": hook}]}]}
        }
        write_private(directory / "settings.json", json.dumps(settings, indent=2))
        return [
            executable,
            "--append-system-prompt-file",
            str(directory / "prompt.md"),
            "--mcp-config",
            str(directory / "mcp.json"),
            "--settings",
            str(directory / "settings.json"),
            "--allowedTools",
            "mcp__verstehen__*",
            "--resume" if resume else "--session-id",
            conversation_id,
        ]

    def _codex_argv(
        self, executable: str, directory: Path, prompt: str, resumed: str | None
    ) -> list[str]:
        notify = [
            "curl",
            "-q",
            "-s",
            "--noproxy",
            "*",
            "-H",
            f"@{directory / 'auth-header'}",
            f"{self._url}{AGENT_TURN_PATH}",
            "--data-binary",
        ]
        overrides = [
            f"developer_instructions={toml_string(prompt)}",
            f"mcp_servers.verstehen.url={toml_string(f'{self._url}{CODE_MCP_PATH}')}",
            f"mcp_servers.verstehen.bearer_token_env_var={toml_string(TOKEN_ENV)}",
            'mcp_servers.verstehen.default_tools_approval_mode="approve"',
            f"mcp_servers.verstehen.tool_timeout_sec={TOOL_CALL_SECONDS}",
            f"notify=[{', '.join(toml_string(part) for part in notify)}]",
        ]
        flags = [part for override in overrides for part in ("-c", override)]
        if resumed is None:
            return [executable, *flags]
        return [executable, "resume", *flags, resumed]

    def _pi_argv(
        self, executable: str, directory: Path, prompt: str, session_file: str | None
    ) -> list[str]:
        write_private(directory / "prompt.md", prompt)
        extension = PI_EXTENSION.format(
            mcp_url=json.dumps(f"{self._url}{CODE_MCP_PATH}"),
            turn_url=json.dumps(f"{self._url}{AGENT_TURN_PATH}"),
            token_env=TOKEN_ENV,
        )
        write_private(directory / "verstehen.ts", extension)
        return [
            executable,
            "-e",
            str(directory / "verstehen.ts"),
            "--append-system-prompt",
            str(directory / "prompt.md"),
            *(
                ["--session-id", str(uuid4())]
                if session_file is None
                else ["--session", session_file]
            ),
        ]


def transcript_exists(saved: AgentConversation, folder: str | Path) -> bool:
    """Whether the saved conversation's transcript is still on disk, looked up when its path was never recorded."""
    if saved.transcript_path is not None:
        return Path(saved.transcript_path).is_file()
    if saved.agent == "claude":
        return claude_transcript_path(folder, saved.conversation_id).is_file()
    if saved.agent == "codex":
        return find_codex_rollout(saved.conversation_id) is not None
    return False
