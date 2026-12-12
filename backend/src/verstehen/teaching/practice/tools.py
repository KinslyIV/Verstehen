from __future__ import annotations

import json
from collections.abc import (
    AsyncIterable,
    AsyncIterator,
    Awaitable,
    Callable,
    Mapping,
    Sequence,
)
from dataclasses import dataclass

from pydantic_ai import CallDeferred, RunContext, Tool
from pydantic_ai.capabilities.abstract import ValidatedToolArgs
from pydantic_ai.messages import (
    AgentStreamEvent,
    FunctionToolResultEvent,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.tools import (
    DeferredToolRequests,
    DeferredToolResults,
    ToolDefinition,
    ToolReturn,
)

from verstehen.store.entries import Entry
from verstehen.teaching.practice.healing import (
    GraphNodeTarget,
    heal_encoded_arguments,
    resolve_target_id,
)
from verstehen.teaching.practice.schemas import (
    CONCLUDE_ACK_TEXT,
    PRACTICE_CONCLUDE_TOOL,
    PRACTICE_PROBLEM_TOOL,
    PROBLEM_ACK_TEXT,
    ConcludeInput,
    ProblemInput,
)
from verstehen.teaching.practice.state import active_problem_of
from verstehen.teaching.questions.tools import (
    ConversationAgentConfig,
    ConversationToolErrors,
    QuestionAgent,
    deferred_returns,
    ends_turn,
)
from verstehen.teaching.questions.validation import (
    ToolArgumentsError,
    arguments_object,
    validate_arguments,
)
from verstehen.teaching.tool_schema import ToolInputShape

PROBLEM_DESCRIPTION = (
    "Pose one practice problem. Ends the turn — the learner works in the thinking field; their thinking "
    "traces and answer commits arrive back as labeled messages. The modelSolution rides this call's "
    "arguments and stays hidden from the learner until you conclude (conclude shows it verbatim — the "
    "reveal needs no new field). Only one problem may be active — conclude it before posing the next."
)
CONCLUDE_DESCRIPTION = (
    "Conclude the active problem: records the outcome + verdict, reveals the committed solution, and frees "
    "the learner's composer. After the result, say your closing words about the learner's work if useful, then "
    "END YOUR TURN — no further tool calls. The next problem is NEVER posed here: it waits for the learner's "
    "explicit go-ahead (a *Next problem* message, or their own words asking for the next one). Between problems, "
    "answer their questions about the concluded one. Nothing may conclude unless a problem is active."
)

PROBLEM_SCHEMA = ToolInputShape(ProblemInput.model_json_schema(by_alias=True)).walk()
CONCLUDE_SCHEMA = ToolInputShape(ConcludeInput.model_json_schema(by_alias=True)).walk()

GraphNodesSequence = Sequence[GraphNodeTarget | Mapping[str, str]]
GraphNodesLookup = Callable[[], Awaitable[GraphNodesSequence]]


@dataclass
class PracticeGate:
    """Track intra-turn active problem state so mid-turn conclude -> problem pairs work."""

    problem_active: bool = False


def create_practice_gate(entries: Sequence[Entry]) -> PracticeGate:
    return PracticeGate(problem_active=active_problem_of(entries) is not None)


class PracticeTools(ConversationToolErrors):
    """Own practice argument healing, target canonicalization, gate enforcement, and turn stop."""

    def __init__(self, gate: PracticeGate, graph_nodes: GraphNodesLookup | None = None):
        super().__init__()
        self.gate = gate
        self.graph_nodes = graph_nodes
        self.stopped_problems: list[str] = []

    async def for_run(self, ctx: RunContext[None]) -> PracticeTools:
        return PracticeTools(self.gate, self.graph_nodes)

    async def before_tool_validate(
        self,
        ctx: RunContext[None],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: str | dict[str, object],
    ) -> str | dict[str, object]:
        self.reject_truncated_call(ctx, tool_def.name)
        if tool_def.name in (PRACTICE_PROBLEM_TOOL, PRACTICE_CONCLUDE_TOOL):
            return {}
        if isinstance(args, dict):
            healed = heal_encoded_arguments(args, tool_def.parameters_json_schema)
            if isinstance(healed, dict):
                return healed
        return args

    async def before_tool_execute(
        self,
        ctx: RunContext[None],
        *,
        call: ToolCallPart,
        tool_def: ToolDefinition,
        args: ValidatedToolArgs,
    ) -> ValidatedToolArgs:
        if tool_def.name == PRACTICE_PROBLEM_TOOL:
            await self.validate_problem(call)
        elif tool_def.name == PRACTICE_CONCLUDE_TOOL:
            self.validate_conclude(call)
        return args

    async def validate_problem(self, call: ToolCallPart) -> None:
        name = PRACTICE_PROBLEM_TOOL
        try:
            arguments = arguments_object(name, call.args or {})
            prepared = heal_encoded_arguments(arguments, PROBLEM_SCHEMA)
            if isinstance(prepared, dict):
                target = prepared.get("target")
                if not isinstance(target, list) or not target:
                    prepared = {
                        key: value for key, value in prepared.items() if key != "target"
                    }
            problem = validate_arguments(name, ProblemInput, prepared, arguments)
        except ToolArgumentsError as error:
            self.retry_invalid_call(name, str(error))

        unknown = []
        if problem.target and self.graph_nodes is not None:
            nodes = await self.graph_nodes()
            for index, item in enumerate(problem.target):
                resolved = resolve_target_id(item, nodes)
                if resolved is None:
                    unknown.append(item)
                else:
                    problem.target[index] = resolved
        call.args = problem.model_dump(mode="json", by_alias=True, exclude_none=True)
        if self.gate.problem_active:
            self.reject_problems(
                call,
                name,
                [
                    "a problem is already active — call conclude on it before posing the next one"
                ],
            )
        if unknown:
            formatted = json.dumps(unknown, ensure_ascii=False, separators=(",", ":"))
            self.reject_problems(
                call,
                name,
                [
                    f"target {formatted} is not a known proposition — targets must be proposition ids from the "
                    "session context; if the material is not in the map, omit target entirely"
                ],
            )
        self.gate.problem_active = True

    def validate_conclude(self, call: ToolCallPart) -> None:
        name = PRACTICE_CONCLUDE_TOOL
        try:
            arguments = arguments_object(name, call.args or {})
            healed = heal_encoded_arguments(arguments, CONCLUDE_SCHEMA)
            conclude_input = validate_arguments(name, ConcludeInput, healed, arguments)
        except ToolArgumentsError as error:
            self.retry_invalid_call(name, str(error))
        call.args = conclude_input.model_dump(mode="json", by_alias=True)
        if not self.gate.problem_active:
            self.reject_problems(
                call, name, ["no active problem to conclude — pose one first"]
            )
        self.gate.problem_active = False

    async def wrap_run_event_stream(
        self, ctx: RunContext[None], *, stream: AsyncIterable[AgentStreamEvent]
    ) -> AsyncIterator[AgentStreamEvent]:
        self.stopped_problems = []
        async for event in super().wrap_run_event_stream(ctx, stream=stream):
            yield event
        for tool_call_id in self.stopped_problems:
            yield FunctionToolResultEvent(
                ToolReturnPart(
                    tool_name=PRACTICE_PROBLEM_TOOL,
                    content=PROBLEM_ACK_TEXT,
                    tool_call_id=tool_call_id,
                )
            )

    async def handle_deferred_tool_calls(
        self, ctx: RunContext[None], *, requests: DeferredToolRequests
    ) -> DeferredToolResults | None:
        if ends_turn(ctx, requests, (PRACTICE_PROBLEM_TOOL,)):
            self.stopped_problems = [
                call.tool_call_id
                for call in requests.calls
                if call.tool_name == PRACTICE_PROBLEM_TOOL
            ]
            return None
        return deferred_returns(requests, (PRACTICE_PROBLEM_TOOL,), PROBLEM_ACK_TEXT)


async def defer_problem() -> None:
    raise CallDeferred


async def execute_conclude() -> ToolReturn[str]:
    return ToolReturn(CONCLUDE_ACK_TEXT)


def build_practitioner(
    config: ConversationAgentConfig,
    *,
    gate: PracticeGate | None = None,
    graph_nodes: GraphNodesLookup | None = None,
    extra_tools: tuple[Tool[None], ...] = (),
) -> QuestionAgent:
    """Build the practice agent with problem and conclude tools and turn-scoped gate."""
    practice_gate = gate if gate is not None else PracticeGate()
    tools: list[Tool[None]] = [
        Tool.from_schema(
            defer_problem,
            PRACTICE_PROBLEM_TOOL,
            PROBLEM_DESCRIPTION,
            dict(PROBLEM_SCHEMA),
            sequential=True,
        ),
        Tool.from_schema(
            execute_conclude,
            PRACTICE_CONCLUDE_TOOL,
            CONCLUDE_DESCRIPTION,
            dict(CONCLUDE_SCHEMA),
            sequential=True,
        ),
        *extra_tools,
    ]
    return config.build(tools, [PracticeTools(practice_gate, graph_nodes)])
