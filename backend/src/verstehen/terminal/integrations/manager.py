import fcntl
import json
import os
import re
import shlex
import shutil
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Literal

from verstehen.store.atomic import atomic_write
from verstehen.terminal.agents import TOOL_CALL_SECONDS
from verstehen.terminal.code_agent import toml_string
from verstehen.terminal.integrations.files import (
    CODEX_SERVER,
    HOOK_LABEL,
    TOML_END,
    TOML_START,
    IntegrationChanges,
    IntegrationConflict,
    config_file,
    fingerprint,
    json_bytes,
    json_object,
)
from verstehen.terminal.integrations.native import (
    EMBEDDED_ENV,
    HOOK_EVENTS,
    HOOK_TIMEOUT,
    INTENTS,
)

IntegrationAgent = Literal["claude", "codex", "pi", "omp"]
IntegrationState = Literal[
    "disabled", "installed", "outdated", "repair_needed", "conflict"
]
AGENTS: tuple[IntegrationAgent, ...] = ("claude", "codex", "pi", "omp")
HINTS = {
    "claude": "Restart Claude Code, then use /verstehen, /verstehen off, or /verstehen status.",
    "codex": "Restart Codex and review the Verstehen hooks with /hooks. Use $verstehen, $verstehen off, or $verstehen status.",
    "pi": "Restart pi or use /reload, then use /verstehen, /verstehen off, or /verstehen status.",
    "omp": "Restart Oh My Pi, then use /verstehen, /verstehen off, or /verstehen status.",
}


@dataclass(frozen=True)
class IntegrationStatus:
    agent: IntegrationAgent
    state: IntegrationState
    enabled: bool
    available: bool
    detail: str
    hint: str


@dataclass(frozen=True)
class IntegrationScope:
    config: Path
    skill: Path | None = None
    mcp: Path | None = None


def integration_executable() -> str:
    if getattr(sys, "frozen", False):
        return str(Path(sys.executable).absolute())
    adjacent = Path(sys.executable).with_name("verstehen")
    candidate = shutil.which(str(adjacent)) or shutil.which("verstehen")
    if candidate is None:
        raise FileNotFoundError("Could not find the Verstehen executable.")
    return str(Path(candidate).absolute())


class IntegrationManager:
    """Manages user-level native integrations and records ownership in the Verstehen data directory."""

    def __init__(
        self,
        data_dir: Path,
        *,
        executable: str | None = None,
        home: Path | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.home = (Path.home() if home is None else home).absolute()
        self.environ = os.environ if environ is None else environ
        self.executable = integration_executable() if executable is None else executable
        self.data_dir = data_dir.absolute()
        self.state_dir = self.data_dir / "native-integrations"

    def status(self, agent: IntegrationAgent) -> IntegrationStatus:
        return self._operation(agent, "status")

    def status_all(self) -> list[IntegrationStatus]:
        return [self.status(agent) for agent in AGENTS]

    def install(self, agent: IntegrationAgent) -> IntegrationStatus:
        return self._operation(agent, "install")

    def disable(self, agent: IntegrationAgent) -> IntegrationStatus:
        return self._operation(agent, "disable")

    def repair(self, agent: IntegrationAgent) -> IntegrationStatus:
        return self._operation(agent, "repair")

    def update(self, agent: IntegrationAgent) -> IntegrationStatus:
        return self._operation(agent, "update")

    def update_enabled(self) -> list[IntegrationStatus]:
        if not self.state_dir.is_dir():
            return []
        updated: list[IntegrationStatus] = []
        for agent in AGENTS:
            try:
                record = self._record_path(agent, self._scope(agent))
                memo = self._memo(record)
            except (OSError, IntegrationConflict) as error:
                updated.append(self._result(agent, "conflict", False, str(error)))
                continue
            if memo.enabled:
                updated.append(self.update(agent))
        return updated

    def _operation(
        self,
        agent: IntegrationAgent,
        operation: Literal["status", "install", "disable", "repair", "update"],
    ) -> IntegrationStatus:
        enabled = False
        try:
            scope = self._scope(agent)
            record = self._record_path(agent, scope)
            if operation == "status" or (
                operation != "install" and not self.state_dir.is_dir()
            ):
                memo = self._memo(record)
                enabled = memo.enabled
                changes = self._changes(agent, scope, memo, enabled)
                return self._status(agent, memo.enabled, changes)

            self.state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
            lock_path = self.state_dir / "install.lock"
            descriptor = os.open(
                lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
            )
            with os.fdopen(descriptor, "rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                memo = self._memo(record)
                enabled = memo.enabled
                target = operation == "install" or (enabled and operation != "disable")
                changes = self._changes(agent, scope, memo, target)
                if operation == "update" and (not target or changes.missing):
                    return self._status(agent, enabled, changes)
                if (
                    target
                    and enabled
                    and changes.desired == changes.owned
                    and all(change.before == change.after for change in changes.changes)
                ):
                    return self._result(agent, "installed", True)
                if not target and not changes.present and not memo.enabled:
                    record.unlink(missing_ok=True)
                    return self._status(agent, False, changes)
                self._save(record, target, changes.owned, changes.created)
                enabled = target
                for change in changes.changes:
                    change.apply()
                if target:
                    self._save(record, True, changes.desired, changes.created)
                else:
                    record.unlink(missing_ok=True)
                return self._result(
                    agent, "installed" if target else "disabled", target
                )
        except (OSError, IntegrationConflict) as error:
            return self._result(agent, "conflict", enabled, str(error))

    def _status(
        self, agent: IntegrationAgent, enabled: bool, changes: IntegrationChanges
    ) -> IntegrationStatus:
        if not enabled:
            if changes.present:
                return self._result(
                    agent, "repair_needed", False, "Finish removing the integration."
                )
            return self._result(agent, "disabled", False)
        if changes.missing:
            return self._result(
                agent,
                "repair_needed",
                True,
                "One or more integration entries are missing.",
            )
        if changes.outdated:
            return self._result(
                agent,
                "outdated",
                True,
                "Installed integration does not match this Verstehen version.",
            )
        return self._result(agent, "installed", True)

    def _result(
        self,
        agent: IntegrationAgent,
        state: IntegrationState,
        enabled: bool,
        detail: str = "",
    ) -> IntegrationStatus:
        available = shutil.which(agent, path=self.environ.get("PATH", "")) is not None
        return IntegrationStatus(agent, state, enabled, available, detail, HINTS[agent])

    def _scope(self, agent: IntegrationAgent) -> IntegrationScope:
        if agent == "claude":
            configured = self.environ.get("CLAUDE_CONFIG_DIR")
            config = self._path(configured) if configured else self.home / ".claude"
            mcp = (config if configured else self.home) / ".claude.json"
            return IntegrationScope(config, config / "skills/verstehen/SKILL.md", mcp)
        if agent == "codex":
            config = self._env_path("CODEX_HOME", self.home / ".codex")
            return IntegrationScope(
                config, self.home / ".agents/skills/verstehen/SKILL.md"
            )
        if agent == "pi":
            return IntegrationScope(
                self._env_path("PI_CODING_AGENT_DIR", self.home / ".pi/agent")
            )
        root = self._env_path("PI_CONFIG_DIR", self.home / ".omp")
        profile = self.environ.get("OMP_PROFILE", self.environ.get("PI_PROFILE", ""))
        profile = profile.strip()
        if profile and profile != "default":
            if (
                re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,63}", profile) is None
                or profile.endswith(".")
                or re.fullmatch(
                    r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", profile
                )
            ):
                raise IntegrationConflict("Invalid Oh My Pi profile name.")
            return IntegrationScope(root / "profiles" / profile / "agent")
        return IntegrationScope(self._env_path("PI_CODING_AGENT_DIR", root / "agent"))

    def _env_path(self, name: str, default: Path) -> Path:
        value = self.environ.get(name)
        return self._path(value) if value else default

    def _path(self, value: str) -> Path:
        if value == "~":
            return self.home
        if value.startswith("~/"):
            return self.home / value[2:]
        path = Path(value)
        return path if path.is_absolute() else self.home / path

    def _record_path(self, agent: IntegrationAgent, scope: IntegrationScope) -> Path:
        scope_id = fingerprint(str(scope.config).encode())
        return self.state_dir / f"{agent}-{scope_id}.json"

    def _memo(self, path: Path) -> "IntegrationMemo":
        stored = json_object(config_file(path), path)
        if not stored:
            return IntegrationMemo(False, {}, set())
        try:
            enabled, owned, created = (
                stored["enabled"],
                stored["owned"],
                stored["created"],
            )
            if (
                not isinstance(enabled, bool)
                or not isinstance(owned, dict)
                or not isinstance(created, list)
            ):
                raise ValueError
            if not all(isinstance(item, str) for item in created):
                raise ValueError
            if not all(
                isinstance(digests, list)
                and all(isinstance(digest, str) for digest in digests)
                for digests in owned.values()
            ):
                raise ValueError
            return IntegrationMemo(enabled, owned, set(created))
        except KeyError, ValueError:
            raise IntegrationConflict(f"Invalid integration record: {path}") from None

    def _save(
        self,
        record: Path,
        enabled: bool,
        owned: dict[str, list[str]],
        created: set[str],
    ) -> None:
        atomic_write(
            record,
            json_bytes(
                {"enabled": enabled, "owned": owned, "created": sorted(created)}
            ),
            mode=0o600,
        )

    def _changes(
        self,
        agent: IntegrationAgent,
        scope: IntegrationScope,
        memo: "IntegrationMemo",
        enabled: bool,
    ) -> IntegrationChanges:
        changes = IntegrationChanges(memo.owned, memo.created, enabled)
        server: dict[str, object] = {
            "command": self.executable,
            "args": ["mcp", "--native"],
            "env": self._data_env,
        }
        if scope.skill is not None:
            skill = files(__package__).joinpath("assets", "SKILL.md").read_bytes()
            changes.asset("skill", scope.skill, skill)
        if agent == "claude" and scope.mcp is not None:
            if (
                enabled
                and config_file(scope.config / "commands/verstehen.md") is not None
            ):
                raise IntegrationConflict(
                    "Claude Code already has a personal /verstehen command."
                )
            changes.hooks(scope.config / "settings.json", self._hooks(agent))
            changes.mcp(scope.mcp, {**server, "type": "stdio"})
        elif agent == "codex":
            changes.hooks(scope.config / "hooks.json", self._hooks(agent))
            changes.codex_mcp(scope.config / "config.toml", self._codex_mcp())
        else:
            extension = scope.config / "extensions/verstehen.js"
            if enabled and any(
                config_file(path) is not None
                for path in (
                    extension.with_suffix(".ts"),
                    extension.with_suffix("") / "index.ts",
                    extension.with_suffix("") / "index.js",
                )
            ):
                raise IntegrationConflict(
                    f"A personal Verstehen extension exists in {extension.parent}"
                )
            if enabled:
                self._check_mcp_collision(scope.config, agent)
            changes.asset("extension", extension, self._extension(agent))
            if agent == "omp":
                changes.mcp(scope.config / "mcp.json", server)
        return changes

    @property
    def _data_env(self) -> dict[str, str]:
        return {"VERSTEHEN_DATA_DIR": str(self.data_dir)}

    def _hooks(self, agent: IntegrationAgent) -> dict[str, dict[str, object]]:
        command = shlex.join(
            [
                "env",
                f"VERSTEHEN_DATA_DIR={self.data_dir}",
                self.executable,
                "agent-native-hook",
                agent,
            ]
        )
        return {
            event: {
                "hooks": [
                    {
                        "type": "command",
                        "command": command,
                        "statusMessage": HOOK_LABEL,
                        "timeout": HOOK_TIMEOUT + 2,
                    }
                ]
            }
            for event in HOOK_EVENTS
            if event != "SessionEnd" or agent == "claude"
        }

    def _codex_mcp(self) -> bytes:
        declaration = (
            f"[mcp_servers.{CODEX_SERVER}]\n"
            f"command = {toml_string(self.executable)}\n"
            'args = ["mcp", "--native"]\n'
            f"tool_timeout_sec = {TOOL_CALL_SECONDS}\n"
            f"env = {{ VERSTEHEN_DATA_DIR = {toml_string(str(self.data_dir))} }}\n"
        )
        return b"\n" + TOML_START + declaration.encode() + TOML_END

    def _extension(self, agent: IntegrationAgent) -> bytes:
        settings = {
            "agent": agent,
            "command": self.executable,
            "env": self._data_env,
            "embeddedEnv": EMBEDDED_ENV,
            "intents": INTENTS,
            "timeout": HOOK_TIMEOUT,
        }
        source = (
            files(__package__)
            .joinpath("assets", "extension.js")
            .read_text(encoding="utf-8")
        )
        return source.replace("__VERSTEHEN_CONFIG__", json.dumps(settings), 1).encode()

    def _check_mcp_collision(self, config: Path, agent: IntegrationAgent) -> None:
        path = config / ("mcp.json" if agent == "pi" else ".mcp.json")
        servers = json_object(config_file(path), path).get("mcpServers", {})
        if not isinstance(servers, dict) or "verstehen" in servers:
            raise IntegrationConflict(f"Conflicting MCP configuration in {path}")


@dataclass
class IntegrationMemo:
    enabled: bool
    owned: dict[str, list[str]]
    created: set[str]
