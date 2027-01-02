import hashlib
import json
import stat
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from verstehen.store.atomic import atomic_write

HOOK_LABEL = "Verstehen lifecycle"
TOML_START = b"# BEGIN Verstehen MCP\n"
TOML_END = b"# END Verstehen MCP\n"
CODEX_SERVER = "verstehen_external"


class IntegrationConflict(Exception):
    pass


def config_file(path: Path) -> bytes | None:
    for parent in path.parents:
        if parent.is_symlink():
            raise IntegrationConflict(f"Linked configuration directory: {parent}")
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(mode):
        raise IntegrationConflict(f"Configuration is not a regular file: {path}")
    return path.read_bytes()


def distinct_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("Duplicate JSON setting")
    return value


def json_object(raw: bytes | None, path: Path) -> dict[str, Any]:
    try:
        decoded = (
            {} if raw is None else json.loads(raw, object_pairs_hook=distinct_keys)
        )
    except ValueError:
        raise IntegrationConflict(f"Invalid JSON in {path}") from None
    if not isinstance(decoded, dict):
        raise IntegrationConflict(f"Expected a JSON object in {path}")
    return decoded


def json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=True, indent=2) + "\n").encode()


def fingerprint(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def json_piece(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=True).encode()


@dataclass(frozen=True)
class FileChange:
    path: Path
    before: bytes | None
    after: bytes | None

    def apply(self) -> None:
        if self.before == self.after:
            return
        if config_file(self.path) != self.before:
            raise IntegrationConflict(
                f"Configuration changed during the operation: {self.path}"
            )
        if self.after is None:
            self.path.unlink()
        else:
            mode = (
                0o600 if self.before is None else stat.S_IMODE(self.path.stat().st_mode)
            )
            atomic_write(self.path, self.after, mode=mode)


@dataclass
class IntegrationChanges:
    owned: dict[str, list[str]]
    created: set[str]
    enabled: bool
    changes: list[FileChange] = field(default_factory=list)
    desired: dict[str, list[str]] = field(default_factory=dict)
    missing: bool = False
    outdated: bool = False
    present: bool = False

    def piece(
        self, key: str, current: bytes | None, desired: bytes, path: Path
    ) -> bool:
        if current is None:
            if key in self.owned:
                self.missing = True
            else:
                self.outdated = True
        else:
            self.present = True
            if fingerprint(current) not in self.owned.get(key, []):
                raise IntegrationConflict(
                    f"Conflicting Verstehen entry ({key}) in {path}"
                )
            if current != desired:
                self.outdated = True
        digest = fingerprint(desired)
        if self.enabled:
            self.desired[key] = [digest]
            fingerprints = self.owned.setdefault(key, [])
            if digest not in fingerprints:
                fingerprints.append(digest)
        return self.enabled

    def asset(self, key: str, path: Path, desired: bytes) -> None:
        current = config_file(path)
        keep = self.piece(key, current, desired, path)
        self.changes.append(FileChange(path, current, desired if keep else None))

    def mcp(self, path: Path, server: dict[str, object]) -> None:
        self.json_entries(path, "mcpServers", {"verstehen": server})

    def hooks(self, path: Path, handlers: dict[str, dict[str, object]]) -> None:
        self.json_entries(path, "hooks", handlers)

    def json_entries(
        self, path: Path, namespace: str, entries: dict[str, dict[str, object]]
    ) -> None:
        raw = config_file(path)
        document = json_object(raw, path)
        before = json_piece(document)
        if (
            self.enabled
            and namespace == "hooks"
            and document.get("disableAllHooks") is True
        ):
            raise IntegrationConflict(f"Hooks are disabled in {path}")
        original = document.get(namespace, {})
        if not isinstance(original, dict):
            raise IntegrationConflict(f"Expected a {namespace} object in {path}")
        container_created = f"{namespace} container"
        file_created = f"{namespace} file"
        if self.enabled and raw is None:
            self.created.add(file_created)
        if self.enabled and namespace not in document:
            self.created.add(container_created)
        for key, desired in entries.items():
            entry = f"{namespace}.{key}"
            if namespace == "hooks":
                self.hook_group(path, original, entry, key, desired)
            else:
                value = json_piece(original[key]) if key in original else None
                if self.piece(entry, value, json_piece(desired), path):
                    original[key] = desired
                else:
                    original.pop(key, None)
        if original or (
            namespace in document and container_created not in self.created
        ):
            document[namespace] = original
        else:
            document.pop(namespace, None)
        after = raw if json_piece(document) == before else json_bytes(document)
        if not document and not self.enabled and file_created in self.created:
            after = None
        self.changes.append(FileChange(path, raw, after))

    def hook_group(
        self,
        path: Path,
        hooks: dict[str, Any],
        entry: str,
        event: str,
        desired: dict[str, object],
    ) -> None:
        groups = hooks.get(event, [])
        if not isinstance(groups, list):
            raise IntegrationConflict(f"Expected a hook list for {event} in {path}")
        owned_groups = [
            index for index, group in enumerate(groups) if has_verstehen_hook(group)
        ]
        if len(owned_groups) > 1:
            raise IntegrationConflict(f"Multiple Verstehen hooks for {event} in {path}")
        index = owned_groups[0] if owned_groups else None
        current = json_piece(groups[index]) if index is not None else None
        keep = self.piece(entry, current, json_piece(desired), path)
        if keep:
            if event not in hooks:
                self.created.add(entry)
            if index is None:
                groups.append(desired)
            else:
                groups[index] = desired
        elif index is not None:
            del groups[index]
        if groups or (event in hooks and entry not in self.created):
            hooks[event] = groups
        else:
            hooks.pop(event, None)

    def codex_mcp(self, path: Path, desired: bytes) -> None:
        raw = config_file(path)
        source = raw or b""
        config = parse_toml(source, path)
        servers = config.get("mcp_servers", {})
        if not isinstance(servers, dict):
            raise IntegrationConflict(f"Expected an MCP server table in {path}")
        before, current, after = split_toml_block(source, path)
        if (CODEX_SERVER in servers) != (current is not None):
            raise IntegrationConflict(f"Conflicting {CODEX_SERVER} server in {path}")
        if self.enabled and codex_hooks_disabled(config):
            raise IntegrationConflict(f"Hooks are disabled in {path}")
        if self.enabled and "verstehen" in servers:
            raise IntegrationConflict(
                f"A personal Verstehen MCP server exists in {path}"
            )
        hooks = config.get("hooks", {})
        if (
            self.enabled
            and isinstance(hooks, dict)
            and any(
                has_verstehen_hook(group)
                for groups in hooks.values()
                if isinstance(groups, list)
                for group in groups
            )
        ):
            raise IntegrationConflict(f"A personal Verstehen hook exists in {path}")
        keep = self.piece("mcp server", current, desired, path)
        if self.enabled and raw is None:
            self.created.add("toml file")
        changed = before + (desired if keep else b"") + after
        updated = parse_toml(changed, path)
        if without_managed_server(config) != without_managed_server(updated):
            raise IntegrationConflict(
                f"The Verstehen MCP block shares settings in {path}"
            )
        data = (
            changed
            if changed or ("toml file" not in self.created and raw is not None)
            else None
        )
        self.changes.append(FileChange(path, raw, data))


def has_verstehen_hook(group: object) -> bool:
    if not isinstance(group, dict) or not isinstance(
        handlers := group.get("hooks"), list
    ):
        return False
    return any(
        isinstance(handler, dict)
        and (
            handler.get("statusMessage") == HOOK_LABEL
            or (
                isinstance(command := handler.get("command"), str)
                and " agent-native-hook " in command
            )
        )
        for handler in handlers
    )


def parse_toml(raw: bytes, path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(raw.decode("utf-8"))
    except ValueError:
        raise IntegrationConflict(
            f"Invalid or overlapping MCP settings in {path}"
        ) from None


def split_toml_block(source: bytes, path: Path) -> tuple[bytes, bytes | None, bytes]:
    if TOML_START not in source and TOML_END not in source:
        return source, None, b""
    begin, end = source.find(TOML_START), source.find(TOML_END)
    if (
        source.count(TOML_START) != 1
        or source.count(TOML_END) != 1
        or begin < 1
        or source[begin - 1 : begin] != b"\n"
        or end < begin
    ):
        raise IntegrationConflict(f"Conflicting Verstehen MCP block in {path}")
    end += len(TOML_END)
    return source[: begin - 1], source[begin - 1 : end], source[end:]


def codex_hooks_disabled(config: dict[str, Any]) -> bool:
    features = config.get("features", {})
    return (
        isinstance(features, dict)
        and features.get("hooks", features.get("codex_hooks")) is False
    )


def without_managed_server(config: dict[str, Any]) -> dict[str, Any]:
    config = dict(config)
    servers = dict(config.get("mcp_servers", {}))
    servers.pop(CODEX_SERVER, None)
    if servers:
        config["mcp_servers"] = servers
    else:
        config.pop("mcp_servers", None)
    return config
