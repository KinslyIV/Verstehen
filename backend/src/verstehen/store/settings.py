import math
import re
from pathlib import Path
from typing import Annotated, Literal

from aiosqlite import Connection
from aiosqlite import Error as DatabaseError
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError

from verstehen.store.database import Database
from verstehen.store.sync_log import (
    SYNCED_SETTINGS_KEYS,
    append_sync_log,
    utc_now,
)

JSON = TypeAdapter(JsonValue)
ThinkingLevel = Literal["minimal", "low", "medium", "high", "xhigh", "max"]
SlotName = Literal["strong", "cheap", "vision"]
Quizzing = Literal["choice", "free", "both"]
COMPACTION_LIMIT_FLOOR = 32_000


class ModelPick(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account: str = Field(min_length=1)
    model: str = Field(min_length=1)
    thinking_level: ThinkingLevel | None = None


class ModelSlots(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strong: ModelPick | None = None
    cheap: ModelPick | None = None
    vision: ModelPick | None = None


class BackgroundSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chatgpt: bool = True
    claude_code: bool = True
    antigravity: bool = True
    codex: bool = True
    custom: bool = True


FILE_ACCESS_UNREADABLE = (
    "File-access configuration cannot be read reliably. Learner-file access is blocked."
)
FILE_ACCESS_ERROR = (
    FILE_ACCESS_UNREADABLE + " Repair File access in Settings → Agent → Tools."
)


class FileAccessSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    restricted: bool = False
    folders: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def normalize_policy(cls, value: object) -> object:
        if not isinstance(value, dict):
            raise PydanticCustomError(
                "file_access_policy", "fileAccess must be an object"
            )
        if value.keys() - {"restricted", "folders"}:
            raise PydanticCustomError(
                "file_access_policy", "fileAccess contains unsupported fields"
            )
        if "restricted" in value and not isinstance(value["restricted"], bool):
            raise PydanticCustomError(
                "file_access_policy", "fileAccess.restricted must be a boolean"
            )
        entries = value.get("folders", [])
        if not isinstance(entries, list):
            raise PydanticCustomError(
                "file_access_policy", "fileAccess.folders must be an array"
            )
        folders: list[str] = []
        for entry in entries:
            folder = entry.strip() if isinstance(entry, str) else ""
            if "\0" in folder or not (
                folder == "~"
                or folder.startswith(("~/", "/", "\\\\"))
                or re.match(r"^[A-Za-z]:[\\/]", folder)
            ):
                raise PydanticCustomError(
                    "file_access_policy",
                    "fileAccess.folders entries must be absolute paths (or start with ~/), without NUL characters",
                )
            if not (
                folder == "~" or folder.startswith("~/") or Path(folder).is_absolute()
            ):
                raise PydanticCustomError(
                    "file_access_policy",
                    "fileAccess.folders must be absolute on the server filesystem (or start with ~/)",
                )
            if folder not in folders:
                folders.append(folder)
        return {**value, "folders": folders}


SearchEngine = Literal["native", "tavily", "brave"]


class ToolSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    research: bool = True
    demo: bool = True
    visual: bool = True
    pdf: bool = True


class GraphSettings(BaseModel):
    enabled: bool = True
    rendering: bool = True
    extraction_chunk_tokens: int = 4096

    @field_validator("enabled", "rendering", mode="before")
    @classmethod
    def sanitize_boolean(cls, value: object) -> bool:
        return value if isinstance(value, bool) else True

    @field_validator("extraction_chunk_tokens", mode="before")
    @classmethod
    def sanitize_chunk_tokens(cls, value: object) -> int:
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and value > 0
        ):
            return max(500, math.floor(value))
        return 4096


class AgentSettings(BaseModel):
    graph_tools: bool = True
    session_tools: bool = True

    @field_validator("graph_tools", "session_tools", mode="before")
    @classmethod
    def sanitize_tool_switch(cls, value: object) -> bool:
        return value if isinstance(value, bool) else True


HexColor = Annotated[
    str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$", to_lower=True)
]


BoldWeight = Literal[500, 600, 700]


class TerminalColors(BaseModel):
    """A full terminal color scheme: strict #rrggbb colors and the 16 ANSI palette entries.
    Without `selection_foreground`, selected text keeps its own colors.
    """

    model_config = ConfigDict(extra="forbid")
    background: HexColor
    foreground: HexColor
    cursor: HexColor
    selection_background: HexColor
    selection_foreground: HexColor | None = None
    palette: list[HexColor] = Field(min_length=16, max_length=16)


class TerminalSettings(BaseModel):
    """Code-session terminal appearance; laptop-only, never synced."""

    model_config = ConfigDict(extra="forbid")
    font_family: str | None = None
    font_size: int = Field(default=13, ge=8, le=32)
    bold_weight: BoldWeight = 700
    bright_bold: bool = True
    ligatures: bool = False
    gpu_rendering: bool = False
    scrollback_lines: int = Field(default=10_000, ge=1_000, le=50_000)
    screen_reader: bool = False
    colors: TerminalColors | None = None

    @field_validator("font_family", mode="before")
    @classmethod
    def blank_family_is_default(cls, value: object) -> object:
        return (value.strip() or None) if isinstance(value, str) else value


def floor_compaction_limit(value: int | None) -> int | None:
    return None if value is None else max(value, COMPACTION_LIMIT_FLOOR)


CompactionLimit = Annotated[
    int | None, Field(strict=True), AfterValidator(floor_compaction_limit)
]
COMPACTION_LIMIT_ADAPTER = TypeAdapter(CompactionLimit)


MAX_CUSTOM_MATH_SYMBOLS = 200


class MathSymbol(BaseModel):
    """A learner-added math symbol merged into the Notes symbol picker."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=80)
    latex: str = Field(min_length=1, max_length=120)
    aliases: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("name", "latex", mode="before")
    @classmethod
    def clean_text(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if not cleaned or "\0" in cleaned or "\n" in cleaned or "\r" in cleaned:
            raise ValueError("must be a non-empty single-line string")
        return cleaned

    @field_validator("aliases", mode="before")
    @classmethod
    def clean_aliases(cls, value: object) -> object:
        if not isinstance(value, list):
            return value
        cleaned: list[str] = []
        seen: set[str] = set()
        for item in value:
            if not isinstance(item, str):
                raise ValueError("aliases must be strings")
            text = item.strip()
            if not text:
                continue
            if "\0" in text or "\n" in text or "\r" in text or len(text) > 80:
                raise ValueError("each alias must be a single line up to 80 characters")
            key = text.casefold()
            if key not in seen:
                seen.add(key)
                cleaned.append(text)
        return cleaned


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    graph: GraphSettings = Field(default_factory=GraphSettings)
    agent: AgentSettings = Field(default_factory=AgentSettings)
    terminal: TerminalSettings = Field(default_factory=TerminalSettings)
    math_symbols: list[MathSymbol] = Field(
        default_factory=list, max_length=MAX_CUSTOM_MATH_SYMBOLS
    )
    models: ModelSlots = Field(default_factory=ModelSlots)
    background: BackgroundSettings = Field(default_factory=BackgroundSettings)
    tools: ToolSettings = Field(default_factory=ToolSettings)
    worker_request_concurrency: int | None = None
    demo_browser: str | None = None
    search_engine: SearchEngine = Field(default_factory=lambda: "native")
    quizzing: Quizzing = Field(default_factory=lambda: "choice")
    file_access: FileAccessSettings = Field(default_factory=FileAccessSettings)
    compaction_limit: CompactionLimit = None
    live_idle_minutes: int = Field(default_factory=lambda: 5, ge=0, le=1440)

    @field_validator("math_symbols", mode="after")
    @classmethod
    def unique_math_symbols(cls, value: list[MathSymbol]) -> list[MathSymbol]:
        by_latex: dict[str, MathSymbol] = {}
        for symbol in value:
            by_latex[symbol.latex] = symbol
        return list(by_latex.values())

    @field_validator("worker_request_concurrency", mode="before")
    @classmethod
    def sanitize_concurrency(cls, value: object) -> int | None:
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and 0 < value <= 2**53 - 1
            and int(value) == value
        ):
            return int(value)
        return None

    @field_validator("demo_browser", mode="before")
    @classmethod
    def sanitize_browser(cls, value: object) -> str | None:
        return (value.strip() or None) if isinstance(value, str) else None


def decode_file_access(encoded: str | None) -> FileAccessSettings:
    return (
        FileAccessSettings()
        if encoded is None
        else FileAccessSettings.model_validate_json(encoded)
    )


NOTES_DIR_KEY = "notes_dir"
KEEP_RUNNING_KEY = "keep_running"


class SettingsStore:
    """Persist whole top-level settings fields, with fresh typed reads and defaults.
    The key interface also retains prompt-override switches used by prompt composition.
    """

    def __init__(self, database: Database, *, default_restricted: bool = False):
        self.database = database
        self.default_restricted = default_restricted

    async def read(self) -> Settings:
        settings, _ = await self.read_with_file_access_status()
        return settings

    async def read_with_file_access_status(self) -> tuple[Settings, str | None]:
        async with self.database.read() as connection:
            async with connection.execute("SELECT key, value FROM settings") as cursor:
                rows = {key: value for key, value in await cursor.fetchall()}
        values = {
            key: JSON.validate_json(value)
            for key, value in rows.items()
            if key in Settings.model_fields and key != "file_access"
        }
        error = None
        try:
            policy = self.decode_file_policy(rows.get("file_access"))
        except ValidationError:
            policy = FileAccessSettings(restricted=True)
            error = FILE_ACCESS_UNREADABLE
        return Settings.model_validate({**values, "file_access": policy}), error

    async def read_file_access(self) -> FileAccessSettings:
        try:
            return self.decode_file_policy(await self._get_encoded("file_access"))
        except (DatabaseError, ValidationError) as error:
            raise ValueError(FILE_ACCESS_ERROR) from error

    def decode_file_policy(self, encoded: str | None) -> FileAccessSettings:
        return (
            FileAccessSettings(restricted=self.default_restricted)
            if encoded is None
            else decode_file_access(encoded)
        )

    async def read_models(self) -> ModelSlots:
        encoded = await self._get_encoded("models")
        return (
            ModelSlots() if encoded is None else ModelSlots.model_validate_json(encoded)
        )

    async def read_agent(self) -> AgentSettings:
        encoded = await self._get_encoded("agent")
        return (
            AgentSettings()
            if encoded is None
            else AgentSettings.model_validate_json(encoded)
        )

    async def read_compaction_limit(self) -> int | None:
        return COMPACTION_LIMIT_ADAPTER.validate_python(
            await self.get("compaction_limit")
        )

    async def write(
        self, settings: Settings, *, fields: set[str] | None = None
    ) -> None:
        now = utc_now()
        async with self.database.transaction() as connection:
            async with connection.execute("SELECT key, value FROM settings") as cursor:
                previous = {str(k): str(v) for k, v in await cursor.fetchall()}
            dirty = False
            for key, value in settings.model_dump(mode="json", include=fields).items():
                if value is None:
                    cursor = await connection.execute(
                        "DELETE FROM settings WHERE key = ?", (key,)
                    )
                    deleted = cursor.rowcount > 0
                    await cursor.close()
                    if deleted and key in SYNCED_SETTINGS_KEYS:
                        await append_sync_log(
                            connection,
                            entity="setting",
                            op="delete",
                            entity_id=key,
                            payload={"key": key},
                        )
                        dirty = True
                    continue
                if key == "compaction_limit":
                    value = floor_compaction_limit(settings.compaction_limit)
                encoded = JSON.dump_json(value).decode()
                await connection.execute(
                    "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                    (key, encoded, now),
                )
                if key in SYNCED_SETTINGS_KEYS and previous.get(key) != encoded:
                    await append_sync_log(
                        connection,
                        entity="setting",
                        op="upsert",
                        entity_id=key,
                        payload={"key": key, "value": value, "updated_at": now},
                    )
                    dirty = True
            if dirty:
                self.database.mark_sync_dirty()

    async def set_model_slot(self, slot: SlotName, pick: ModelPick) -> None:
        async with self.database.transaction() as connection:
            async with connection.execute(
                "SELECT value FROM settings WHERE key = 'models'"
            ) as cursor:
                row = await cursor.fetchone()
            models = ModelSlots.model_validate_json(row[0]) if row else ModelSlots()
            setattr(models, slot, pick)
            await connection.execute(
                "INSERT INTO settings (key, value, updated_at) VALUES ('models', ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (models.model_dump_json(), utc_now()),
            )

    async def read_notes_dir(self) -> str | None:
        """The learner's chosen notes collection on this computer; never synced."""
        value = await self.get(NOTES_DIR_KEY)
        return value if isinstance(value, str) else None

    async def set_notes_dir(
        self, path: str, connection: Connection | None = None
    ) -> None:
        await self.set(NOTES_DIR_KEY, path, connection)

    async def read_keep_running(self) -> bool:
        """Whether this computer keeps the desktop's backend running; never synced."""
        return await self.get(KEEP_RUNNING_KEY) is True

    async def set_keep_running(self, on: bool) -> None:
        await self.set(KEEP_RUNNING_KEY, on)

    async def get(self, key: str) -> JsonValue:
        encoded = await self._get_encoded(key)
        return None if encoded is None else JSON.validate_json(encoded)

    async def _get_encoded(self, key: str) -> str | None:
        async with self.database.read() as connection:
            async with connection.execute(
                "SELECT value FROM settings WHERE key = ?", (key,)
            ) as cursor:
                row = await cursor.fetchone()
            return None if row is None else row[0]

    async def set(
        self, key: str, value: JsonValue, connection: Connection | None = None
    ) -> None:
        """Store a setting; pass the connection of an open transaction to join it."""
        if value is None:
            raise ValueError(
                f"Setting {key!r} cannot be stored as null: None from get() means "
                "the key is missing. Store a non-null value instead."
            )
        if connection is not None:
            await self._set_in(connection, key, value)
            return
        async with self.database.transaction() as own:
            await self._set_in(own, key, value)

    async def _set_in(self, connection: Connection, key: str, value: JsonValue) -> None:
        validated = JSON.validate_python(value)
        encoded = JSON.dump_json(validated).decode()
        now = utc_now()
        await connection.execute(
            "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, encoded, now),
        )
        if key in SYNCED_SETTINGS_KEYS:
            await append_sync_log(
                connection,
                entity="setting",
                op="upsert",
                entity_id=key,
                payload={"key": key, "value": validated, "updated_at": now},
            )
            self.database.mark_sync_dirty()
