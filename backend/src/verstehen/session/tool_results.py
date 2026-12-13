from pydantic import JsonValue, TypeAdapter
from pydantic_ai.messages import ToolReturnPart

from verstehen.store.entries import ToolResultEntry
from verstehen.teaching.questions.tools import QUESTION_PLACEHOLDER

JSON = TypeAdapter(JsonValue)


def saved_tool_result(part: ToolReturnPart) -> ToolResultEntry | None:
    """The result entry a tool's return becomes; None for a posed question, which has no result yet."""
    text = part.model_response_str(wrap_if_error=False)
    if (
        isinstance(part.content, list)
        and isinstance(part.metadata, dict)
        and "image" in part.metadata
    ):
        text = next((value for value in part.content if isinstance(value, str)), text)
    if part.outcome == "success" and part.metadata == QUESTION_PLACEHOLDER:
        return None
    return ToolResultEntry(
        tool_call_id=part.tool_call_id,
        tool_name=part.tool_name,
        text=text,
        is_error=part.outcome != "success",
        details=JSON.validate_python(part.metadata),
    )
