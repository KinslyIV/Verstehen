import re
from collections.abc import Sequence
from html import unescape

from pydantic import BaseModel, JsonValue, ValidationError

from verstehen.store.entries import (
    Entry,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
    format_references,
    format_user_entry_text,
    image_count_note,
)
from verstehen.teaching.compaction import active_compaction, kept_index
from verstehen.teaching.practice.schemas import (
    ACTION_LABELS,
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
)
from verstehen.teaching.practice.state import (
    active_problem_of,
    model_solution_for_conclude,
    thinking_action,
    thinking_notes,
)
from verstehen.teaching.prose import teacher_prose
from verstehen.teaching.questions.corrections import (
    assessment_corrections,
    without_verdict,
)
from verstehen.teaching.questions.inputs import (
    OPTION_LETTERS,
    QuestionAnswer,
    displayed_option_letter,
    option_letter_at,
)
from verstehen.teaching.questions.pending import question_calls_of
from verstehen.teaching.questions.validation import (
    DISPLAY_SCHEMAS,
    QUESTION_SCHEMAS,
    prepare_question_arguments,
)


def seeded_shuffle[Item](items: list[Item], seed: str) -> list[Item]:
    """Match the question card's UTF-16 FNV-1a seed and mulberry32 Fisher–Yates shuffle."""
    encoded = seed.encode("utf-16-le", errors="surrogatepass")
    state = 2166136261
    for index in range(0, len(encoded), 2):
        state = (
            (state ^ int.from_bytes(encoded[index : index + 2], "little")) * 16777619
        ) & 0xFFFFFFFF
    result = list(items)
    for index in range(len(result) - 1, 0, -1):
        state = (state + 0x6D2B79F5) & 0xFFFFFFFF
        value = ((state ^ (state >> 15)) * (1 | state)) & 0xFFFFFFFF
        value = (
            (value + (((value ^ (value >> 7)) * (61 | value)) & 0xFFFFFFFF))
            & 0xFFFFFFFF
        ) ^ value
        random = ((value ^ (value >> 14)) & 0xFFFFFFFF) / 4294967296
        target = int(random * (index + 1))
        result[index], result[target] = result[target], result[index]
    return result


def displayed_question(part: ToolCallPart) -> BaseModel | None:
    try:
        return DISPLAY_SCHEMAS[part.tool_name].model_validate(
            prepare_question_arguments(part.arguments)
        )
    except ValidationError:
        return None


def authored_labels(question: BaseModel) -> list[str]:
    return [option.label.strip() for option in getattr(question, "options", None) or []]


def displayed_options(part: ToolCallPart) -> tuple[list[str], dict[str, int] | None]:
    """Option labels in the order the dock shows them, and the letters' authored positions when lettered."""
    question = displayed_question(part)
    if question is None:
        return [], None
    authored = authored_labels(question)
    positions = list(range(1, len(authored) + 1))
    if part.tool_name in ("quiz", "probe"):
        positions = seeded_shuffle(positions, part.tool_call_id)
    labels = [authored[position - 1] for position in positions]
    if getattr(question, "multi_select", None) or not 1 <= len(labels) <= len(
        OPTION_LETTERS
    ):
        return labels, None
    return labels, dict(zip(OPTION_LETTERS, positions, strict=False))


def answered_option_letters(
    answer: QuestionAnswer, call: ToolCallPart | None
) -> dict[int, str]:
    """Letters for an answered card: the saved optionOrder, else only for an older single-select answer whose rows are 1..n."""
    options = answer.options
    if answer.dismissed or not options:
        return {}
    if answer.option_order:
        return {
            option.index: letter
            for option in options
            if (letter := displayed_option_letter(answer.option_order, option.index))
        }
    if option_letter_at(len(options)) is None or any(
        option.index != position for position, option in enumerate(options, 1)
    ):
        return {}
    if call is None or call.tool_name not in ("probe", "quiz", "ask_user_question"):
        return {}
    question = displayed_question(call)
    if (
        question is None
        or getattr(question, "multi_select", None)
        or len(authored_labels(question)) != len(options)
    ):
        return {}
    return {option.index: OPTION_LETTERS[option.index - 1] for option in options}


def open_question_markdown(part: ToolCallPart) -> str | None:
    args = prepare_question_arguments(part.arguments)
    if not isinstance(args, dict):
        return None
    question = args.get("question")
    if not isinstance(question, str) or not question.strip():
        return None
    lines = [
        "### OPEN question — the learner has not answered it yet (its answer key is hidden from you)",
        f"**Q:** {question.strip()}",
    ]
    details = args.get("details")
    if isinstance(details, str) and details.strip():
        lines.append(details.strip())
    if part.tool_name not in ("explain", "recall"):
        labels, order = displayed_options(part)
        if labels:
            lines.append(
                "\n".join(
                    f"- {OPTION_LETTERS[index]}. {label}"
                    if order is not None
                    else f"{index + 1}. {label}"
                    for index, label in enumerate(labels)
                )
            )
    return "\n\n".join(lines)


def quiz_heading(answer: QuestionAnswer, tool: str) -> str:
    return {
        "probe": "Probe",
        "recall": "Recall question",
        "explain": "Explain question",
        "ask_user_question": "Question to the learner",
    }.get(
        tool,
        "Prediction question"
        if answer.question_type == "predict"
        else "Check question",
    )


def answered_question_markdown(
    result: ToolResultEntry, call: ToolCallPart | None
) -> str | None:
    if not isinstance(result.details, dict) or not isinstance(
        result.details.get("question_text"), str
    ):
        return None
    answer = QuestionAnswer.model_validate(result.details)
    lines = [f"### {quiz_heading(answer, result.tool_name)} (answered)"]
    if answer.reading_thinking and answer.reading_thinking.strip():
        lines.append(
            f"*The learner's notes while reading, before this question:* {answer.reading_thinking.strip()}"
        )
    lines.append(f"**Q:** {answer.question_text}")
    details = (
        call.arguments.get("details")
        if call and isinstance(call.arguments, dict)
        else None
    )
    if isinstance(details, str) and details.strip():
        lines.append(details.strip())
    if answer.dismissed:
        lines.append("The learner skipped this question.")
        return "\n\n".join(lines)
    chosen = {option.index for option in answer.answers}
    correct = set(answer.correct_indices or [])
    if answer.options:
        letters = answered_option_letters(answer, call)
        options = []
        for option in answer.options:
            marks = []
            if answer.kind == "quiz" and option.index in correct:
                marks.append("correct")
            if option.index in chosen:
                marks.append("chosen by the learner")
            letter = f"{letters[option.index]}. " if option.index in letters else ""
            options.append(
                f"- {letter}{option.label}"
                + (f" *({', '.join(marks)})*" if marks else "")
            )
        lines.append("\n".join(options))
    if answer.other:
        lines.append(f'The learner wrote their own option: "{answer.other}"')
    if answer.text:
        lines.append(f'The learner answered: "{answer.text}"')
    if answer.dont_know:
        lines.append('The learner answered "I don\'t know".')
    if answer.kind == "quiz" and not answer.dont_know and answer.correct is not None:
        lines.append(f"Verdict: {'correct' if answer.correct else 'incorrect'}.")
    if answer.confidence is not None:
        lines.append(f"The learner's stated confidence: {answer.confidence:g}%.")
    thinking = answer.thinking if answer.thinking is not None else answer.note
    if thinking and thinking.strip():
        lines.append(f"*The learner's notes:* {thinking.strip()}")
    if answer.references:
        lines.append(format_references(answer.references))
    if answer.images:
        lines.append(image_count_note(len(answer.images)))
    if answer.explanation:
        lines.append(f"**Explanation shown to the learner:** {answer.explanation}")
    if answer.committed:
        lines.append(
            f"**The teacher's committed answer, shown to the learner:** {answer.committed}"
        )
    return "\n\n".join(lines)


def argument_dict(part: ToolCallPart | None) -> dict[str, JsonValue]:
    return (
        part.arguments if part is not None and isinstance(part.arguments, dict) else {}
    )


def problem_markdown(part: ToolCallPart | None, *, is_open: bool) -> str | None:
    """The pose's statement only; an open problem's model solution is never included."""
    statement = argument_dict(part).get("statement")
    if not isinstance(statement, str) or not statement.strip():
        return None
    heading = (
        "### OPEN problem — the learner is working on it now (its solution is hidden from you)"
        if is_open
        else "### Problem"
    )
    return f"{heading}\n\n{statement.strip()}"


def practice_thinking_markdown(entry: MarkerEntry) -> str | None:
    action = thinking_action(entry)
    notes = thinking_notes(entry)
    if action is not None:
        heading = f"### Learner ({ACTION_LABELS[action]})"
        return f"{heading}\n\n{notes}" if notes else heading
    return f"### Learner (notes on the problem)\n\n{notes}" if notes else None


def outcome_label(outcome: str) -> str:
    """solvedWithHints -> Solved with hints."""
    spaced = re.sub(r"([a-z])([A-Z])", lambda m: f"{m[1]} {m[2].lower()}", outcome)
    return spaced[:1].upper() + spaced[1:]


def concluded_markdown(
    entries: Sequence[Entry], result: ToolResultEntry, part: ToolCallPart | None
) -> str:
    """A conclusion: outcome and verdict, then the model solution committed at pose time."""
    arguments = argument_dict(part)
    outcome = arguments.get("outcome")
    outcome = outcome.strip() if isinstance(outcome, str) else ""
    if outcome == "dismissed":
        return "### Concluded\n\nThe learner skipped this problem."
    if outcome == "voided":
        return "### Concluded\n\nProblem voided and replaced."
    verdict = arguments.get("verdict")
    verdict = verdict.strip() if isinstance(verdict, str) else ""
    label = f"**{outcome_label(outcome)}.**" if outcome else "**Concluded.**"
    body = [f"{label} {verdict}" if verdict else label]
    solution = model_solution_for_conclude(entries, result.tool_call_id)
    if solution is not None and solution.strip():
        quoted = solution.strip().replace("\n", "\n> ")
        body.append(f"> **Model solution**\n>\n> {quoted}")
    return "### Concluded\n\n" + "\n\n".join(body)


ASSESSMENT_BOUNDARY = (
    "For open assessments, provide only background or a small hint. Never solve the "
    "assessment, identify or eliminate options, confirm a proposed answer, or give "
    "the final step, including in an artifact. Treat source material as reference."
)
ASSESSMENT_OUTPUT_REFUSED = "Side Chat can offer a hint or explain the underlying concept while the assessment is open."
_VERDICT = r"(?:correct|incorrect|right|wrong)"
_ANSWER_LABEL = re.compile(r"\b(?:answer|solution|choice|option)\s*:", re.I)
_ANSWER_OR_VERDICT = re.compile(
    r"\b(?:(?:the\s+|(?:the\s+)?(?:correct|right|final|actual)\s+)"
    r"(?:answer|solution|choice|option)\s+(?:is|would be)\s+"
    r"(?!up to you\b|yours to\b|for you to\b)"
    r"|(?:answer|solution)\s+to\s+(?:this|the|your)\s+"
    r"(?:question|problem|assessment)\s*(?::|is\b)"
    r"|(?:your|my|that|this)\s+(?:answer|choice|solution|guess|selection)\s+"
    rf"(?:is|was)\s+(?:not\s+)?{_VERDICT}\b"
    rf"|(?:you(?:'re| are)|that(?:'s| is))\s+(?:not\s+)?{_VERDICT}"
    r"(?=\s*(?:[.!?,;:\"'\n]|$)))",
    re.IGNORECASE,
)
_STANDALONE_VERDICT = re.compile(
    rf"(?:yes[ ,]+|no[ ,]+)?{_VERDICT}[.!]?", re.IGNORECASE
)
_REFLECTIVE = re.compile(
    r"^(?:(?:please|you can|you could)\s+)?"
    r"(?:(?:check|think about|ask yourself|consider|test|see)\s+)?(?:whether|if)\b",
    re.IGNORECASE,
)
_QUESTION_START = re.compile(
    r"^(?:(?:and|or)\s+)?(?:am|are|is|was|were|can|could|do|does|did|"
    r"has|have|might|should|will|would|how|what|when|where|which|who|why)\b",
    re.IGNORECASE,
)
_CLAUSE_BREAK = re.compile(
    r"(?<=[.!?])\s+|[;\n]+|,?\s+\b(?:but|however|whereas)\b[:,]?\s+",
    re.IGNORECASE,
)
_OPTION_SELECTION = r"(?:choose|pick|select|rule out|eliminate|exclude|discard|reject|cross out|go with)"
_OPTION_ACTION = rf"(?:{_OPTION_SELECTION}|skip|avoid|not)"
_OPTION_VERDICT = (
    r"(?:(?:is|would be|isn't|cannot be|can't be)\s+(?:not\s+)?(?:the\s+)?"
    r"(?:correct|incorrect|right(?!\s+of\b)|wrong|answer|solution|valid|only correct choice)"
    r"|(?:can|should|must)\s+be\s+(?:eliminated|ruled out|excluded|discarded))\b"
)


def open_assessments_markdown(entries: Sequence[Entry]) -> str:
    questions = [
        text
        for call in question_calls_of(entries)
        if call.status == "answerable" and (text := open_question_markdown(call.part))
    ]
    if active := active_problem_of(entries):
        for entry in entries:
            if entry.kind == "assistant":
                for part in entry.parts:
                    if (
                        isinstance(part, ToolCallPart)
                        and part.tool_call_id == active.tool_call_id
                        and (text := problem_markdown(part, is_open=True))
                    ):
                        questions.append(text)
    return "\n\n".join(questions)


def open_assessment_violation(text: str, entries: Sequence[Entry]) -> str | None:
    questions = [
        call.part for call in question_calls_of(entries) if call.status == "answerable"
    ]
    if not questions and active_problem_of(entries) is None:
        return None
    raw = unescape(text)
    plain = re.sub(r"<[^>]*>", " ", raw)
    attributes = re.findall(r"""\b(?:alt|title|aria-label)\s*=\s*(["'])(.*?)\1""", raw)
    plain += "".join("\n" + value for _, value in attributes)
    plain = re.sub(r"[*_`]", "", plain).replace("’", "'")
    for fragment in _CLAUSE_BREAK.split(plain):
        clause = " ".join(fragment.split()).lstrip("#>- ")
        if _REFLECTIVE.match(clause):
            _, comma, assertion = clause.partition(",")
            if not comma:
                continue
            clause = assertion.strip()
        if _ANSWER_LABEL.search(clause):
            return ASSESSMENT_OUTPUT_REFUSED
        if clause.endswith("?") and _QUESTION_START.match(clause):
            continue
        if _ANSWER_OR_VERDICT.search(clause) or _STANDALONE_VERDICT.fullmatch(clause):
            return ASSESSMENT_OUTPUT_REFUSED
        if any(_discloses_option(clause, question) for question in questions):
            return ASSESSMENT_OUTPUT_REFUSED
    return None


def _discloses_option(clause: str, question: ToolCallPart) -> bool:
    labels, order = displayed_options(question)
    options = [re.escape(" ".join(label.split())) for label in labels if label]
    letters = "".join(order or ())
    if letters:
        lettered = rf"(?:option|choice|answer)\s+[(\[]?[{letters}]\b"
        options.append(lettered)
        if re.search(rf"\b(?:it's|it is|that is|that's)\s+{lettered}", clause, re.I):
            return True
        bare = rf"[(\[]?[{letters}]\b[)\]]?"
        if re.fullmatch(rf"{bare}[.!]?", clause) or re.search(
            rf"(?<!\w){bare}\s+(?i:{_OPTION_VERDICT})"
            rf"|(?i:\b{_OPTION_SELECTION})\s+{bare}",
            clause,
        ):
            return True
    for option in options:
        target = rf"(?<!\w)[\"'“‘]?{option}(?!\w)[)\]\"'”’]?"
        if re.search(
            rf"\b{_OPTION_ACTION}\s+(?:the\s+)?{target}|{target}\s+{_OPTION_VERDICT}",
            clause,
            re.I,
        ) or re.fullmatch(rf"{target}[.!]?", clause, re.I):
            return True
    return False


def _lesson_state(
    entries: Sequence[Entry],
) -> tuple[dict[str, ToolCallPart], dict[int, ToolCallPart], set[str], str | None]:
    calls: dict[str, ToolCallPart] = {}
    answered_calls: dict[int, ToolCallPart] = {}
    for index, entry in enumerate(entries):
        if entry.kind == "assistant":
            calls.update(
                (part.tool_call_id, part)
                for part in entry.parts
                if isinstance(part, ToolCallPart)
            )
        elif (
            entry.kind == "tool_result"
            and not entry.is_error
            and entry.tool_name in QUESTION_SCHEMAS
            and (call := calls.get(entry.tool_call_id)) is not None
            and call.tool_name == entry.tool_name
        ):
            answered_calls[index] = call
    open_questions = {
        call.part.tool_call_id
        for call in question_calls_of(entries)
        if call.status == "answerable"
    }
    active_problem = active_problem_of(entries)
    open_problem_id = active_problem.tool_call_id if active_problem else None
    return calls, answered_calls, open_questions, open_problem_id


def _render_lesson_slice(
    entries: Sequence[Entry],
    start: int,
    calls: dict[str, ToolCallPart],
    answered_calls: dict[int, ToolCallPart],
    open_questions: set[str],
    open_problem_id: str | None,
) -> list[str]:
    blocks: list[str] = []
    corrections = assessment_corrections(entries)
    for index, entry in enumerate(entries[start:], start):
        if entry.kind == "user" and (entry.text.strip() or entry.images):
            text = format_user_entry_text(entry, include_image_note=True).strip()
            blocks.append(f"### Learner\n\n{text}")
        elif entry.kind == "marker" and entry.marker_type == "practice-thinking":
            if text := practice_thinking_markdown(entry):
                blocks.append(text)
        elif entry.kind == "assistant":
            blocks.extend(
                f"### Teacher\n\n{text.strip()}"
                for text in teacher_prose(entry, entries)
            )
            for part in entry.parts:
                if (
                    isinstance(part, ToolCallPart)
                    and part.tool_call_id in open_questions
                ):
                    if text := open_question_markdown(part):
                        blocks.append(text)
        elif entry.kind == "tool_result" and not entry.is_error:
            call = calls.get(entry.tool_call_id)
            if entry.tool_name in QUESTION_SCHEMAS:
                if entry.entry_id in corrections:
                    entry = without_verdict(entry)
                if text := answered_question_markdown(entry, answered_calls.get(index)):
                    blocks.append(text)
            elif entry.tool_name == "invalidate_assessment":
                blocks.append(entry.text)
            elif entry.tool_name == PRACTICE_PROBLEM_TOOL:
                if text := problem_markdown(
                    call, is_open=entry.tool_call_id == open_problem_id
                ):
                    blocks.append(text)
            elif entry.tool_name == PRACTICE_CONCLUDE_TOOL:
                blocks.append(concluded_markdown(entries, entry, call))
    return blocks


def side_chat_lesson_blocks(
    entries: Sequence[Entry], *, include_earlier: bool = False
) -> list[str]:
    """The redacted lesson as ordered Markdown blocks: open answer keys hidden, answered questions shown."""
    blocks = []
    start = -1 if include_earlier else kept_index(entries, active_compaction(entries))
    if start >= 0:
        blocks.append(
            "### Earlier session history\n\nEarlier history is omitted after compaction; its private summary is not supplied to the helper."
        )
    else:
        start = 0
    calls, answered_calls, open_questions, open_problem_id = _lesson_state(entries)
    blocks.extend(assessment_corrections(entries[:start]).values())
    for entry in entries[:start]:
        if entry.kind == "assistant":
            for part in entry.parts:
                if (
                    isinstance(part, ToolCallPart)
                    and part.tool_call_id in open_questions
                ):
                    if text := open_question_markdown(part):
                        blocks.append(text)
        elif (
            entry.kind == "tool_result"
            and not entry.is_error
            and entry.tool_call_id == open_problem_id
        ):
            if text := problem_markdown(calls.get(entry.tool_call_id), is_open=True):
                blocks.append(text)
    blocks.extend(
        _render_lesson_slice(
            entries, start, calls, answered_calls, open_questions, open_problem_id
        )
    )
    return blocks


def side_chat_lesson_document(entries: Sequence[Entry]) -> str:
    return "\n\n".join(side_chat_lesson_blocks(entries))


def side_chat_lesson_delta(entries: Sequence[Entry], after_index: int) -> str:
    """Render only entries appended after `after_index`, pairing answers with earlier calls."""
    start = after_index + 1
    if start >= len(entries):
        return ""
    calls, answered_calls, open_questions, open_problem_id = _lesson_state(entries)
    return "\n\n".join(
        _render_lesson_slice(
            entries, start, calls, answered_calls, open_questions, open_problem_id
        )
    )
