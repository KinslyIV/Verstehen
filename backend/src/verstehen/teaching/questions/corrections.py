import json
from collections.abc import Sequence

from pydantic_ai import ModelRetry, Tool
from pydantic_ai.tools import ToolReturn

from verstehen.store.entries import Entry, ToolResultEntry
from verstehen.teaching.tool_schema import TeachingToolSchema


def assessment_corrections(entries: Sequence[Entry]) -> dict[str, str]:
    """Index successful corrections by answer entry, since providers can reuse call ids."""
    corrections = {}
    for entry in entries:
        if (
            isinstance(entry, ToolResultEntry)
            and entry.tool_name == "invalidate_assessment"
            and not entry.is_error
            and isinstance(entry.details, dict)
            and isinstance(answer_id := entry.details.get("answer_id"), str)
        ):
            corrections[answer_id] = entry.text
    return corrections


def without_verdict(answer: ToolResultEntry) -> ToolResultEntry:
    """Keep the original learner response while hiding a withdrawn grade and key from readers."""
    if not isinstance(answer.details, dict):
        return answer
    details = dict(answer.details)
    for field in ("correct", "correct_indices", "committed", "explanation"):
        details.pop(field, None)
    compact = json.loads(answer.text)
    compact.pop("correct", None)
    compact["assessment"] = "withdrawn"
    return answer.model_copy(
        update={"details": details, "text": json.dumps(compact, ensure_ascii=False)}
    )


def correction_tool(entries: Sequence[Entry]) -> Tool[None]:
    corrected = assessment_corrections(entries)

    async def invalidate_assessment(
        question: str, reason: str, correction: str, occurrence: int | None = None
    ) -> ToolReturn[str]:
        if not question.strip() or not reason.strip() or not correction.strip():
            raise ModelRetry(
                "Supply the question, why the assessment failed and the correction."
            )
        matches = [
            entry
            for entry in entries
            if isinstance(entry, ToolResultEntry)
            and entry.tool_name in ("probe", "recall", "quiz", "explain")
            and not entry.is_error
            and isinstance(entry.details, dict)
            and entry.details.get("kind") in ("quiz", "explain")
            and not entry.details.get("dismissed")
            and entry.details.get("question_text") == question
        ]
        if not matches:
            raise ModelRetry(
                "Quote the exact text of an answered graded question in this lesson."
            )
        if occurrence is None and len(matches) > 1:
            raise ModelRetry(
                f"Specify occurrence from 1 to {len(matches)}, oldest first."
            )
        if occurrence is not None and not 1 <= occurrence <= len(matches):
            raise ModelRetry("Choose an existing occurrence, numbered from 1.")
        answer_id = matches[(occurrence or 1) - 1].entry_id
        if answer_id in corrected:
            raise ModelRetry(
                "This assessment is already invalid. Explain the existing correction."
            )
        which = f" (answered occurrence {occurrence})" if len(matches) > 1 else ""
        text = (
            f"Invalid assessment — disregard the original key and verdict for “{question}”{which}."
            f"\n\n{reason.strip()}\n\n{correction.strip()}"
        )
        corrected[answer_id] = text
        return ToolReturn(
            text,
            metadata={
                "answer_id": answer_id,
                "reason": reason.strip(),
                "correction": correction.strip(),
            },
        )

    return Tool(
        invalidate_assessment,
        description=(
            "Invalidate a faulty key or ungradable question after independently verifying the error. "
            "Quote the exact question without details. For repeated identical questions, occurrence counts "
            "answered instances from 1, oldest first. Give the specific reason and the corrected answer or "
            "conditions needed. The learner sees both fields in the conversation. Never invalidate merely because of "
            "pushback or an equivalent valid solution. Ignore the invalid assessment in all judgments."
        ),
        schema_generator=TeachingToolSchema,
        sequential=True,
    )
