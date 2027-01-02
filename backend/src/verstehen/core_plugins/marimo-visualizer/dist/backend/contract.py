"""Names, limits, settings and validation shared by the store, the tools and the frontend calls."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

from .runtime import DEFAULT_PACKAGES, normalize_package_list

VISUALIZE = "marimo_visualize"
UPDATE = "marimo_update_visualizer"
READ = "marimo_read_visualizer"
WIDGET_HELP = "marimo_widget_help"
INSTALL_PACKAGE = "marimo_install_package"
AGENTS = ("teacher", "practice")
SHOW_NOTEBOOK = "marimo_show_notebook"
CODE_AGENTS = ("code",)
MAX_CODE_NOTEBOOKS = 50
"""A Code session keeps this many notebooks; updating one that exists is always allowed."""

MAX_TITLE_LENGTH = 120
MAX_SUMMARY_LENGTH = 400
KEPT_REVISIONS = 5
"""Pruning keeps this many of a lesson's newest revisions, so chat cards can rely on them."""

VISUALIZER_ID = re.compile(r"[a-z0-9][a-z0-9-]{2,63}")
ROUTE_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{2,80}")
SESSION_ID = re.compile(r"[\w-]{1,100}")


def visualizer_id(value: object) -> str:
    if not isinstance(value, str) or not VISUALIZER_ID.fullmatch(value):
        raise ValueError("Invalid visualizer ID")
    return value


def session_id(value: object) -> str:
    if not isinstance(value, str) or not SESSION_ID.fullmatch(value):
        raise ValueError("Invalid session ID")
    return value


def positive(value: object, field: str) -> int:
    whole = isinstance(value, int) or isinstance(value, float) and value.is_integer()
    if isinstance(value, bool) or not whole or not 1 <= value <= 2**53 - 1:
        raise ValueError(f"{field} must be a positive integer")
    return int(value)


def package_key(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name.lower())


def package_list(names: object) -> list[str]:
    """Trimmed, lowercased, unique distribution names; anything that is not a list is empty."""
    return normalize_package_list(names) if isinstance(names, list) else []


class CamelModel(BaseModel):
    """A record saved and sent to the frontend with camelCase keys."""

    model_config = ConfigDict(alias_generator=to_camel, strict=True, frozen=True)


class Preferences(CamelModel):
    """The settings the learner can change; unknown keys in a patch are ignored."""

    trust_local_python: bool = False
    allowed_extra_packages: list[str] = []
    prefer_over_demo: bool = True
    include_code: bool = True
    theme_mode: Literal["auto", "light", "dark"] = "auto"
    session_ttl_seconds: int = Field(default=300, ge=30, le=3600)

    @field_validator("allowed_extra_packages")
    @classmethod
    def clean_packages(cls, names: list[str]) -> list[str]:
        return package_list(names)

    @field_validator("session_ttl_seconds", mode="before")
    @classmethod
    def whole_seconds(cls, seconds: object) -> object:
        if isinstance(seconds, float) and 30 <= seconds <= 3600:
            return round(seconds)
        return seconds


class PluginSettings(Preferences):
    version: Literal[1] = 1
    revision: int = Field(default=0, ge=0)

    def permits(self, packages: list[str]) -> bool:
        allowed = {
            package_key(name)
            for name in (*DEFAULT_PACKAGES, *self.allowed_extra_packages)
        }
        return all(package_key(name) in allowed for name in packages)
