import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Any, cast

from pydantic import ValidationError
from pydantic_ai import ModelRetry, RunContext, Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import ToolReturn
from pydantic_core import to_json

from verstehen.plugins.context import (
    AgentContribution,
    CodeToolCall,
    PluginContext,
    PluginTurnContext,
    Stopped,
    code_tool_call,
    failure_text,
    own_cancellation,
)
from verstehen.teaching.chat.dynamic_mcp import OfferedTool

logger = logging.getLogger(__name__)

CWD_DESCRIPTION = (
    "Absolute project directory, only outside a Verstehen terminal. "
    "Default: the directory this agent runs in."
)
ReportWarnings = Callable[[str, list[str]], None]


@dataclass
class AdmittedCodePlugin:
    """What one plugin adds to the Code agents right now: its prompt sections and its tools."""

    plugin_id: str
    instructions: list[str]
    tools: list[OfferedTool]


def admit_code_plugin(
    plugin_id: str,
    context: PluginContext,
    chosen: list[AgentContribution],
    taken: set[str],
    report: ReportWarnings,
) -> AdmittedCodePlugin | None:
    """The plugin whole, or None with a warning on it: a failing factory, a tool Code cannot run as
    written or describe to an agent, or a name already in `taken` adds nothing. A clean pass clears the warning.
    """
    try:
        instructions, tools = gather(chosen)
        problem = tool_problem(tools, taken)
        offered = (
            []
            if problem
            else [offered_tool(plugin_id, context, tool, report) for tool in tools]
        )
    except Exception as error:
        report(plugin_id, [f"Added nothing to a code turn: {failure_text(error)}"])
        return None
    if problem:
        report(plugin_id, [f"Added nothing to a code turn: {problem}"])
        return None
    report(plugin_id, [])
    taken.update(tool.name for tool in tools)
    return AdmittedCodePlugin(plugin_id, instructions, offered)


def gather(chosen: list[AgentContribution]) -> tuple[list[str], list[Tool[None]]]:
    instructions: list[str] = []
    tools: list[Tool[None]] = []
    turn = PluginTurnContext(None, "code")
    for item in chosen:
        text = item.instructions() if callable(item.instructions) else item.instructions
        if text and text.strip():
            instructions.append(text)
        if item.create_tools:
            tools.extend(
                tool if isinstance(tool, Tool) else Tool(tool)
                for tool in item.create_tools(turn)
            )
    return instructions, tools


def tool_problem(tools: list[Tool[None]], taken: set[str]) -> str | None:
    seen: set[str] = set()
    for tool in tools:
        if tool.name in taken or tool.name in seen:
            return f"tool name already in use: {tool.name}"
        seen.add(tool.name)
        if tool.takes_ctx:
            return (
                f"tool {tool.name} takes a run context, which Code agents have none of"
            )
        if tool.requires_approval or tool.args_validator or tool.prepare:
            return (
                f"tool {tool.name} needs approval, an args validator or a prepare function, "
                "which Code agents do not run"
            )
        if "cwd" in tool.tool_def.parameters_json_schema.get("properties", {}):
            return f"tool {tool.name} has its own `cwd`: Verstehen adds that parameter to every Code tool"
    return None


def offered_tool(
    plugin_id: str, context: PluginContext, tool: Tool[None], report: ReportWarnings
) -> OfferedTool:
    """The tool as an agent sees it, built here so a malformed one fails at admission, not when listing."""
    import mcp_types as types

    schema = dict(tool.tool_def.parameters_json_schema)
    schema["properties"] = {
        **schema.get("properties", {}),
        "cwd": {"type": "string", "description": CWD_DESCRIPTION},
    }

    async def run(arguments: dict[str, Any]) -> str:
        arguments = dict(arguments)
        cwd = arguments.pop("cwd", None)
        if cwd is not None and not isinstance(cwd, str):
            raise ToolFailed("`cwd` must be a string.")
        try:
            validated = tool.function_schema.validator.validate_python(arguments)
        except ValidationError as error:
            fields = ", ".join(
                ".".join(str(part) for part in problem["loc"])
                for problem in error.errors()
            )
            raise ToolFailed(f"Invalid arguments for {tool.name}: {fields}") from None
        call = CodeToolCall(plugin_id, cwd)
        token = code_tool_call.set(call)
        try:
            result = await context.operate(partial(call_tool, tool, validated, call))
        except Stopped:
            raise ToolFailed(
                f"Plugin {plugin_id} is no longer running: {tool.name}"
            ) from None
        except ToolFailed:
            raise
        except ModelRetry as retry:
            raise ToolFailed(retry.message) from retry
        except asyncio.CancelledError:
            if own_cancellation():
                raise
            raise failure(plugin_id, tool.name, "Cancelled", report) from None
        except Exception as error:
            logger.warning(
                "Plugin %s tool %s failed", plugin_id, tool.name, exc_info=True
            )
            raise failure(plugin_id, tool.name, failure_text(error), report) from error
        finally:
            code_tool_call.reset(token)
        return as_text(result)

    definition = types.Tool(
        name=tool.name, description=tool.description or "", input_schema=schema
    )
    return OfferedTool(definition, run)


async def call_tool(tool: Tool[None], validated: Any, call: CodeToolCall) -> Any:
    """Run the tool, ending the call before any task it started can run again."""
    try:
        return await tool.function_schema.call(validated, cast(RunContext[None], None))
    finally:
        call.running = False


def failure(plugin_id: str, name: str, text: str, report: ReportWarnings) -> ToolFailed:
    message = f"Tool {name} failed: {text}"
    report(plugin_id, [message])
    return ToolFailed(message)


def as_text(result: Any) -> str:
    """The text an MCP client reads: a string as it is, a tool return's value, anything else as JSON."""
    if isinstance(result, ToolReturn):
        result = result.return_value
    return result if isinstance(result, str) else to_json(result).decode()
