import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, Field, field_validator


DEFAULT_PORT = 8766


class PadSettings(BaseModel):
    """Saved network overrides for the drawing-pad LAN server."""

    port: int = Field(default=DEFAULT_PORT, ge=0, le=65535)
    host: str = ""

    @field_validator("host")
    @classmethod
    def clean_host(cls, value: str) -> str:
        cleaned = value.strip()
        if any(ch in cleaned for ch in ("/", "\\", " ", "\t", "\n", "\r", "@", "?")):
            raise ValueError("Host must be a plain IP address or hostname.")
        return cleaned


class PadSettingsStore:
    """Loads and atomically saves `settings.json` inside the plugin's data folder."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.current = self._load()

    def _load(self) -> PadSettings:
        if not self.path.exists():
            return PadSettings()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            return PadSettings.model_validate(raw)
        except (OSError, ValueError):
            return PadSettings()

    def save(self, data: PadSettings) -> PadSettings:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data.model_dump(mode="json"), indent=2) + "\n"
        with NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=self.path.parent,
            prefix=".settings-",
            suffix=".tmp",
            delete=False,
        ) as tmp:
            tmp.write(payload)
            temp_path = Path(tmp.name)
        os.replace(temp_path, self.path)
        self.current = data
        return data
