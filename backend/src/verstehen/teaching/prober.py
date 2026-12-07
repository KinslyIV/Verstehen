import json
from collections.abc import Callable
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai import Tool
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.tools import ToolReturn
from pydantic_ai.toolsets import AbstractToolset

from verstehen.store.settings import Quizzing
from verstehen.teaching.questions.tools import QuestionAgent, build_question_agent
from verstehen.teaching.tool_schema import TeachingToolSchema

PROBE_DESCRIPTION = (
    "Conclude the probing phase and hand off to the teaching phase. Call this ONCE, when the learner's "
    "goal is clear and the evidence about their understanding is sufficient to choose a starting point and "
    "plan a path. A topic request alone isn't that evidence. The input IS the learner assessment: for the "
    "strands the lesson depends on, report what the learner can reason from, how they connect the ideas, "
    "where their reasoning ran out, and what still needs checking. Report bounds supported by the evidence; "
    "don't force a miss once the learner has demonstrated what the lesson needs. The assessment streams to the learner live and "
    "becomes the handoff artifact the teacher plans from. Refused while a question is still open, and after "
    "the probe is already concluded. Calling it cleanly ends your turn immediately and hands off to the teaching phase — do not send a duplicate closing summary."
)

PROBE_DONE_ACK_TEXT = "Assessment recorded — it is shown to the learner now and the teacher plans from it. The turn ends here; the teaching phase takes over from here."


def build_prober(
    model: Model,
    instructions: str,
    settings: ModelSettings | None = None,
    quizzing: Quizzing = "choice",
    *,
    question_pending: Callable[[], bool] = lambda: False,
    extra_tools: tuple[Tool[None], ...] = (),
    extra_toolsets: tuple[AbstractToolset[None], ...] = (),
    deliver_prose: bool = False,
    extra_capabilities: tuple[AbstractCapability[None], ...] = (),
) -> QuestionAgent:
    return build_question_agent(
        model,
        instructions,
        settings,
        ("recall" if quizzing == "free" else "probe", "ask_user_question"),
        extra_tools=(*extra_tools, probe_done_tool(question_pending)),
        extra_toolsets=extra_toolsets,
        deliver_prose=deliver_prose,
        extra_capabilities=extra_capabilities,
    )


class ProbeStrand(BaseModel):
    model_config = ConfigDict(strict=True)
    strand: str = Field(
        description="The dependency strand (e.g. 'the derivative as a limit') — a name the plan can hang a node on."
    )
    assessment: str = Field(
        description=(
            "Describe what the learner reliably reasons from (the floor) and where their reasoning runs out (the ceiling), "
            "as supported by the evidence. Include relevant misconceptions and distinguish untested bounds from observed gaps."
        )
    )


class ProbeAssessment(BaseModel):
    model_config = ConfigDict(strict=True)
    strands: list[ProbeStrand] = Field(
        min_length=1,
        description="The strands the lesson depends on, with what the evidence shows and what still needs checking.",
    )
    summary: str = Field(
        default_factory=str,
        description="Optional overall synthesis: the learner's goal and where teaching should start.",
    )


def probe_done_tool(
    question_pending: Callable[[], bool], concluded: bool = False
) -> Tool[None]:
    async def probe_done(
        assessment: Annotated[
            ProbeAssessment,
            Field(description="The learner assessment — the probe's distilled output."),
        ],
    ) -> ToolReturn[str]:
        nonlocal concluded
        if question_pending():
            error = (
                "A question is still open — resolve it (or let him answer) before concluding the probe. "
                "probe_done only fires with no question outstanding."
            )
        elif concluded:
            error = "The probe is already concluded — probe_done fires exactly once."
        else:
            concluded = True
            return ToolReturn(PROBE_DONE_ACK_TEXT, metadata={"ok": True})
        details = {"ok": False, "error": error}
        return ToolReturn(
            json.dumps(details, ensure_ascii=False, separators=(",", ":")),
            metadata=details,
        )

    return Tool(
        probe_done,
        description=PROBE_DESCRIPTION,
        schema_generator=TeachingToolSchema,
        sequential=True,
    )
