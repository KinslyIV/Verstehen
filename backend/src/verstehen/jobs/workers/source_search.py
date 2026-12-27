from pydantic_ai import Agent, Tool
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import UsageLimits

from verstehen.jobs.workers.common import WorkerModel


async def find_job_sources(
    model: Model,
    settings: ModelSettings,
    tools: tuple[Tool[None], ...],
    filename: str,
    guidance: str,
) -> list[str]:
    agent = Agent[None, list[str]](
        WorkerModel(model, "noteEdit"),
        tools=[tool for tool in tools if tool.name in ("find", "ls")],
        deps_type=type(None),
        output_type=list[str],
        instructions="Find candidate files for the learner to choose from. Use the file tools. "
        "Return up to five existing absolute paths. Never choose or change a source.",
    )
    async with model:
        result = await agent.run(
            f"Expected filename: {filename}\nLearner guidance: {guidance}",
            model_settings=settings,
            usage_limits=UsageLimits(request_limit=8),
        )
    return result.output[:5]
