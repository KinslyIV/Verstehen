import json
from pathlib import Path

from pydantic import BaseModel

from verstehen.lh_transfer.backup import FileChanges, safe_path
from verstehen.teaching.prompts import all_segment_agents

LH_PROMPT_KEYS = frozenset(
    (
        "system-prompt.md",
        "practice/00-base.md",
        "practice/10-doctrine.md",
        "prober/10-probe-doctrine.md",
        "shared/10-voice.md",
        "shared/15-accuracy.md",
        "shared/16-mental-model.md",
        "shared/17-learning-evidence.md",
        "shared/18-saved-session-evidence.md",
        "shared/20-question-tools.md",
        "shared/25-confidence.md",
        "shared/30-learner-files.md",
        "shared/35-side-conversations.md",
        "shared/40-formatting.md",
        "teacher/05-method.md",
        "teacher/10-planning.md",
        "teacher/20-teaching.md",
        "teacher/28-predictions.md",
        "teacher/30-question-principles.md",
        "teacher/40-jobs.md",
        "teacher/50-demos.md",
        "teacher/55-images.md",
    )
)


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
        if (
            path.is_file()
            and path.relative_to(directory).as_posix()
            in LH_PROMPT_KEYS & all_segment_agents().keys()
        ):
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
        or (switches.get(key) is True)
        != ((destination_switches or {}).get(key) is True)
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
    agent = settings.get("agent", {})
    if not isinstance(agent, dict):
        raise ValueError("agent must be an object")
    value = agent.get("prompts", {})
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
        agent = dict(settings.get("agent", {}))
        agent["prompts"] = switches
        settings["agent"] = agent
        changes.put(root / "settings.json", json.dumps(settings, indent=2).encode())
