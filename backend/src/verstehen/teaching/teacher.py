from pydantic_ai import Tool

from verstehen.store.settings import Quizzing
from verstehen.teaching.questions.tools import (
    ConversationAgentConfig,
    QuestionAgent,
    build_question_agent,
)
from verstehen.teaching.questions.validation import PlanNodeLookup


def build_teacher(
    config: ConversationAgentConfig,
    *,
    quizzing: Quizzing = "choice",
    plan_nodes: PlanNodeLookup | None = None,
    extra_tools: tuple[Tool[None], ...] = (),
    deliver_prose: bool = False,
) -> QuestionAgent:
    question_tools = (
        ("quiz", "explain", "ask_user_question")
        if quizzing == "both"
        else ("explain" if quizzing == "free" else "quiz", "ask_user_question")
    )
    return build_question_agent(
        config,
        question_tools,
        plan_nodes,
        extra_tools=extra_tools,
        deliver_prose=deliver_prose,
        guard_narration=True,
    )
