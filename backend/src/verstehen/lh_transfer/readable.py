import json
import re
from collections.abc import Iterator

from pydantic import JsonValue

from verstehen.lh_transfer import records as lh

JOB_MARKERS = ("subagent-steer", "subagent-abort")
LEARNER_FIELDS = ("text", "thinking")
FENCE = re.compile(r"^(?:[ \t>]|[-*+] |\d+[.)] )*(`{3,}(?=[^`]*$)|~{3,})")


def lines_with_code(text: str) -> Iterator[tuple[str, bool]]:
    """Each line with its ending, and whether it belongs to a fenced code block."""
    fence = ""
    for line in text.splitlines(keepends=True):
        opened = FENCE.match(line.rstrip())
        if not fence:
            fence = opened[1] if opened else ""
            yield line, bool(fence)
            continue
        yield line, True
        mark = line.strip(" \t>\r\n")
        if len(mark) >= len(fence) and set(mark) == {fence[0]}:
            fence = ""


def without_empty_paragraphs(text: str) -> str:
    """Drop the `<br />` lines the answer editor saves for blank lines, outside code."""
    result: list[str] = []
    dropped = False
    for line, code in lines_with_code(text):
        if not code and line.rstrip("\r\n") == "<br />":
            dropped = True
        elif not (dropped and not line.strip()):
            dropped = False
            result.append(line)
    return "".join(result)


def readable_answer(details: JsonValue) -> JsonValue:
    if not isinstance(details, dict):
        return details
    return {
        key: without_empty_paragraphs(value)
        if key in LEARNER_FIELDS and isinstance(value, str)
        else value
        for key, value in details.items()
    }


def readable_answer_text(text: str) -> str:
    """The same for the answer's JSON text, left byte for byte when nothing changes."""
    try:
        saved = json.loads(text)
    except ValueError:
        return without_empty_paragraphs(text)
    cleaned = readable_answer(saved)
    if cleaned == saved:
        return text
    return json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))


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


def left_unreadable(chat: lh.ChatRecord) -> bool:
    """Whether an older export wrote this chat: LearnHarness never saves these shapes."""
    return any(
        isinstance(block, lh.ToolCallBlock)
        and argument_object(block.arguments) != block.arguments
        for message in chat.messages
        if isinstance(message, lh.AssistantMessage)
        for block in message.content
    ) or any(
        without_job_internals(message.details) != message.details
        for message in chat.messages
        if isinstance(message, lh.MarkerMessage) and message.custom_type in JOB_MARKERS
    )


def repaired_chat(chat: lh.ChatRecord) -> lh.ChatRecord:
    """A LearnHarness chat, rewritten only when an older export left it unreadable."""
    return readable_chat(chat) if left_unreadable(chat) else chat


def readable_chat(chat: lh.ChatRecord) -> lh.ChatRecord:
    """The chat as LearnHarness can show it."""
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
            message.details = readable_answer(message.details)
            for block in message.content:
                if isinstance(block, lh.TextBlock):
                    block.text = readable_answer_text(block.text)
        elif isinstance(message, lh.MarkerMessage):
            if message.custom_type in JOB_MARKERS:
                message.details = without_job_internals(message.details)
        elif isinstance(message, lh.UserMessage):
            if isinstance(message.content, str):
                message.content = without_empty_paragraphs(message.content)
            else:
                for block in message.content:
                    if isinstance(block, lh.TextBlock):
                        block.text = without_empty_paragraphs(block.text)
    return result
