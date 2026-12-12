from pydantic_ai import Tool

from verstehen.teaching.questions.tools import (
    ConversationAgentConfig,
    ConversationToolErrors,
    QuestionAgent,
)


def build_chat(
    config: ConversationAgentConfig,
    *,
    extra_tools: tuple[Tool[None], ...] = (),
) -> QuestionAgent:
    """Build the general chat agent with inspection tools, prepare_session, and retry guard."""
    return config.build(extra_tools, [ConversationToolErrors()])
