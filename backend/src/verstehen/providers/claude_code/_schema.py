"""Tool input schemas as Claude receives them."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic_ai import JsonSchemaTransformer


@dataclass(init=False)
class ToolSchemaTransformer(JsonSchemaTransformer):
    """Drops titles, and never claims the API's strict mode, which the SDK's tools lack."""

    def walk(self) -> dict[str, object]:
        schema = super().walk()
        self.is_strict_compatible = False
        return schema

    def transform(self, schema: dict[str, object]) -> dict[str, object]:
        schema.pop("title", None)
        schema.pop("$schema", None)
        return schema
