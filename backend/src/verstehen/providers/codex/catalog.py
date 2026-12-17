import asyncio
import json
import os
from pathlib import Path
from typing import Any, cast

from pydantic import BaseModel
from pydantic_ai.settings import ThinkingEffort

from verstehen.providers.catalog import CatalogModel, default_thinking_level
from verstehen.providers.codex.errors import CodexError

CATALOG_SECONDS = 20.0
CATALOG_FILE = "verstehen-models.json"
THINKING_LEVELS = ("low", "medium", "high", "xhigh", "max")
RAISED_CONTEXT_WINDOW = 872_000
TOOL_OUTPUT_TOKENS = 200_000
MODEL_PATCH: dict[str, Any] = {
    "tool_mode": "direct",
    "multi_agent_version": None,
    "apply_patch_tool_type": None,
    "experimental_supported_tools": [],
    "supports_parallel_tool_calls": True,
    "use_responses_lite": False,
    "context_window": RAISED_CONTEXT_WINDOW,
    "max_context_window": RAISED_CONTEXT_WINDOW,
}
DISABLED_FEATURES = (
    "shell_tool",
    "unified_exec",
    "view_image",
    "multi_agent",
    "multi_agent_v2",
    "apps",
    "sleep_tool",
    "image_generation",
    "plugins",
    "goals",
    "tool_suggest",
    "browser_use",
    "computer_use",
    "in_app_browser",
    "memories",
    "hooks",
    "workspace_dependencies",
)


class CodexCatalog(BaseModel):
    """The models one Codex version offers, with the context limits from before our patch."""

    version: str
    models: list[CatalogModel]

    def find(self, model_id: str) -> CatalogModel | None:
        return next((model for model in self.models if model.id == model_id), None)


def thread_config(native_web_search: bool) -> dict[str, Any]:
    """The `thread/start` settings that leave the model only our instructions and tools."""
    return {
        "agents.enabled": False,
        "tools.experimental_request_user_input.enabled": False,
        "tool_output_token_limit": TOOL_OUTPUT_TOKENS,
        "web_search": "live" if native_web_search else "disabled",
        "project_doc_max_bytes": 0,
        "skills.include_instructions": False,
        "skills.bundled.enabled": False,
        "include_permissions_instructions": False,
        "include_environment_context": False,
        "include_apps_instructions": False,
        "include_collaboration_mode_instructions": False,
        **{f"features.{name}": False for name in DISABLED_FEATURES},
    }


def catalog_model(raw: dict[str, Any]) -> CatalogModel:
    offered = {level["effort"] for level in raw.get("supported_reasoning_levels") or []}
    levels = [
        cast(ThinkingEffort, level) for level in THINKING_LEVELS if level in offered
    ]
    percent = raw.get("effective_context_window_percent") or 100
    window = raw.get("context_window")
    return CatalogModel(
        id=raw["slug"],
        name=raw.get("display_name") or raw["slug"],
        thinking_levels=levels,
        default_thinking_level=default_thinking_level(levels),
        accepts_images="image" in (raw.get("input_modalities") or []),
        context_limit=window * percent // 100 if window else None,
    )


def parse_catalog(raw: dict[str, Any], version: str) -> CodexCatalog:
    return CodexCatalog(
        version=version,
        models=[
            catalog_model(model)
            for model in raw["models"]
            if model.get("visibility") == "list"
        ],
    )


def patched_catalog(raw: dict[str, Any]) -> dict[str, Any]:
    return {**raw, "models": [{**model, **MODEL_PATCH} for model in raw["models"]]}


async def read_raw_catalog(command: Path, env: dict[str, str]) -> dict[str, Any]:
    process = None
    try:
        async with asyncio.timeout(CATALOG_SECONDS):
            process = await asyncio.create_subprocess_exec(
                str(command),
                "debug",
                "models",
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await process.communicate()
    except (OSError, TimeoutError) as error:
        raise CodexError("Codex did not list its models.") from error
    finally:
        if process is not None and process.returncode is None:
            process.kill()
            await process.wait()
    if process.returncode != 0:
        raise CodexError("Codex did not list its models.")
    return json.loads(stdout)


def write_if_changed(path: Path, text: str) -> bool:
    """Replace the file in one step; False when it already holds this text."""
    if path.exists() and path.read_text() == text:
        return False
    temporary = path.with_suffix(".tmp")
    temporary.write_text(text)
    os.replace(temporary, path)
    return True


async def load_catalog(
    command: Path, home: Path, env: dict[str, str], version: str
) -> tuple[CodexCatalog, bool]:
    """Read Codex's models and write the patched file; also says whether that file changed."""
    try:
        raw = await read_raw_catalog(command, env)
        catalog = parse_catalog(raw, version)
        patched = json.dumps(patched_catalog(raw))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise CodexError("Codex returned a model list Verstehen can't read.") from error
    return catalog, write_if_changed(home / CATALOG_FILE, patched)
