import json
from pathlib import Path

from pydantic import BaseModel

from verstehen.lh_transfer.backup import FileChanges, safe_path


class PromptChoice(BaseModel):
    key: str
    incoming: str
    destination: str | None
    enabled: bool
    checked: bool


def prompt_files(root: Path) -> dict[str, str]:
    directory = root / "prompts"
    paths = [directory / "system-prompt.md"]
    for name in ("shared", "prober", "teacher", "practice"):
        safe_path(directory / name)
        paths.extend(sorted((directory / name).glob("*.md")))
    result = {}
    for path in paths:
        safe_path(path)
        if path.is_file():
            result[path.relative_to(directory).as_posix()] = path.read_text()
    return result


def prompt_choices(
    source: Path,
    destination: Path,
    switches: dict,
    destination_switches: dict | None = None,
) -> list[PromptChoice]:
    target = prompt_files(destination)
    return [
        PromptChoice(
            key=key,
            incoming=text,
            destination=target.get(key),
            enabled=switches.get(key) is True,
            checked=key not in target,
        )
        for key, text in prompt_files(source).items()
        if target.get(key) != text
        or switches.get(key) != (destination_switches or {}).get(key)
    ]


def read_settings(root: Path) -> dict:
    path = root / "settings.json"
    safe_path(path)
    if not path.exists():
        return {}
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError("settings.json must be an object")
    return value


def switches_of(settings: dict) -> dict:
    value = settings.get("agent.prompts", {})
    if not isinstance(value, dict):
        raise ValueError("agent.prompts must be an object")
    return value


def export_prompts(
    changes: FileChanges, root: Path, choices: list[PromptChoice], selected: list[str]
) -> None:
    settings = read_settings(root)
    switches = dict(switches_of(settings))
    for choice in choices:
        if choice.key in selected:
            changes.put(root / "prompts" / choice.key, choice.incoming.encode())
            switches[choice.key] = choice.enabled
    if selected:
        settings["agent.prompts"] = switches
        changes.put(root / "settings.json", json.dumps(settings, indent=2).encode())
