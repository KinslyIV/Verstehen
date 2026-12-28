import json
import re

from pydantic import JsonValue

from verstehen.lh_transfer import records as lh

EMPTY_PARAGRAPH = re.compile(r'(?:^|(?<=\n)|(?<=\\n)|(?<="))<br />(?:\n|\\n|$|(?="))+')


def without_empty_paragraphs(value: JsonValue) -> JsonValue:
    """Drop the `<br />` lines the answer editor saves for blank lines."""
    if isinstance(value, str):
        return EMPTY_PARAGRAPH.sub("", value)
    if isinstance(value, list):
        return [without_empty_paragraphs(item) for item in value]
    if isinstance(value, dict):
        return {key: without_empty_paragraphs(item) for key, item in value.items()}
    return value


def argument_object(arguments: JsonValue) -> JsonValue:
    """Providers stream arguments as JSON text; LearnHarness reads only objects."""
    if not isinstance(arguments, str):
        return arguments
    try:
        parsed = json.loads(arguments or "{}")
    except ValueError:
        return arguments
    return parsed if isinstance(parsed, dict) else arguments


def without_job_internals(details: JsonValue) -> JsonValue:
    """Drop what only Verstehen records about a job and its annotated picture."""
    if not isinstance(details, dict):
        return details
    result = {key: value for key, value in details.items() if key != "attempt"}
    if "result" in result:
        result["result"] = job_result(result["result"])
    return result


def job_result(result: JsonValue) -> JsonValue:
    if not isinstance(result, dict) or not isinstance(result.get("image"), dict):
        return result
    image = {key: value for key, value in result["image"].items() if key != "extension"}
    return {**result, "image": image}


def readable_job(job: lh.JobRecord) -> lh.JobRecord:
    return job.model_copy(update={"result": job_result(job.result)})


def readable_chat(chat: lh.ChatRecord) -> lh.ChatRecord:
    """The chat as LearnHarness can show it; also repairs chats older exports wrote."""
    result = chat.model_copy(deep=True)
    for message in result.messages:
        if isinstance(message, lh.AssistantMessage):
            for block in message.content:
                if isinstance(block, lh.ToolCallBlock):
                    block.arguments = argument_object(block.arguments)
        elif (
            isinstance(message, lh.ToolResultMessage)
            and isinstance(message.details, dict)
            and "answeredAt" in message.details
        ):
            message.details = without_empty_paragraphs(message.details)
            for block in message.content:
                if isinstance(block, lh.TextBlock):
                    block.text = EMPTY_PARAGRAPH.sub("", block.text)
        elif isinstance(message, lh.MarkerMessage):
            if message.custom_type in ("subagent-steer", "subagent-abort"):
                message.details = without_job_internals(message.details)
        elif isinstance(message, lh.UserMessage):
            if isinstance(message.content, str):
                message.content = EMPTY_PARAGRAPH.sub("", message.content)
            else:
                for block in message.content:
                    if isinstance(block, lh.TextBlock):
                        block.text = EMPTY_PARAGRAPH.sub("", block.text)
    return result
