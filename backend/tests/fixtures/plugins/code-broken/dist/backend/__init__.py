from typing import Any

from pydantic_ai import Tool


def activate(ctx):
    def numbered() -> str:
        return "never"

    number: Any = 7
    ctx.register_tools(["code"], lambda turn: [Tool(numbered, description=number)])
