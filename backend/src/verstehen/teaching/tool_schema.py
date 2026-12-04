from typing import Literal

from pydantic.json_schema import JsonSchemaValue
from pydantic_ai import InlineDefsJsonSchemaTransformer
from pydantic_ai.tools import GenerateToolJsonSchema
from pydantic_core import CoreSchema

NULL_SCHEMA: JsonSchemaValue = {"type": "null"}


class ToolInputShape(InlineDefsJsonSchemaTransformer):
    def transform(self, schema: JsonSchemaValue) -> JsonSchemaValue:
        shape = {
            key: value
            for key, value in schema.items()
            if key not in {"title", "default", "additionalProperties", "discriminator"}
        }
        options = shape.get("anyOf")
        if isinstance(options, list) and len(options) == 2 and NULL_SCHEMA in options:
            inner = next(option for option in options if option != NULL_SCHEMA)
            return {**{k: v for k, v in shape.items() if k != "anyOf"}, **inner}
        return shape


class TeachingToolSchema(GenerateToolJsonSchema):
    """Publish LearnHarness's inline input schema with Pydantic runtime validation."""

    def generate(
        self,
        schema: CoreSchema,
        mode: Literal["validation", "serialization"] = "validation",
    ) -> JsonSchemaValue:
        return ToolInputShape(super().generate(schema, mode=mode)).walk()
