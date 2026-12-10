import asyncio
import base64
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import mcp_types as types
from pydantic_ai import Agent
from pydantic_ai.messages import (
    BinaryContent,
    FunctionToolResultEvent,
    ModelMessage,
    ModelResponse,
    ToolReturnPart,
)
from pydantic_ai.models.function import (
    AgentInfo,
    DeltaToolCall,
    DeltaToolCalls,
    FunctionModel,
)
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.usage import UsageLimits

from verstehen.providers.antigravity.adapter import agy_model_id
from verstehen.providers.antigravity.client import (
    TOOL_PREFIX,
    AgyError,
    AgyListener,
    AgyToolCall,
    PromptResult,
)
from verstehen.providers.antigravity.model import AntigravityModel
from verstehen.providers.antigravity.render import (
    Block,
    message_key,
    render_messages,
    render_prompt,
    split_tail,
    strip_trailing_newlines,
)
from verstehen.session.antigravity import (
    AntigravityService,
    Conversation,
    ConversationKey,
)
from verstehen.session.antigravity_mcp import ALWAYS_LOAD
from verstehen.session.events import TurnEvent
from verstehen.session.projection import to_llm_messages, user_message
from verstehen.session.tool_results import saved_tool_result
from verstehen.store.entries import (
    AssistantEntry,
    EntryUsage,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.store.usage import UsageRecord
from verstehen.teaching.questions.tools import QuestionAgent

if TYPE_CHECKING:
    from verstehen.session.turns import ReplyProgress, TurnService, TurnState

CANCEL_GRACE_SECONDS = 3.0
UNMATCHED_CALL = "No tool call is waiting for this request."
NOT_RUN = "The tool call ended before it ran."
NO_REPLY = "Antigravity ended its turn without replying."
STOP_LENGTH = "max_tokens"


@dataclass
class AgentSurface:
    """What the Chat agent shows its model: the instructions and the tools it may call."""

    instructions: str
    tools: list[ToolDefinition]


async def describe_agent(agent: QuestionAgent) -> AgentSurface:
    """Run the agent once against a model that reports what it was given and answers at once."""
    seen: list[AgentSurface] = []

    async def report(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str]:
        seen.append(AgentSurface(info.instructions or "", list(info.function_tools)))
        yield "ok"

    await agent.run(
        "Describe yourself.",
        model=FunctionModel(stream_function=report),
        usage_limits=UsageLimits(request_limit=None),
    )
    return seen[0]


def conversation_key(model_id: str, surface: AgentSurface) -> ConversationKey:
    tools = [
        (tool.name, tool.description, tool.parameters_json_schema)
        for tool in surface.tools
    ]
    return ConversationKey(model_id, surface.instructions, json.dumps(tools))


def single_call(name: str, args: dict[str, Any], call_id: str) -> FunctionModel:
    async def respond(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        if any(isinstance(message, ModelResponse) for message in messages):
            yield "done"
        else:
            yield {0: DeltaToolCall(name, json.dumps(args), tool_call_id=call_id)}

    return FunctionModel(stream_function=respond)


def mcp_result(
    entry: ToolResultEntry, part: ToolReturnPart | None
) -> types.CallToolResult:
    content: list[types.TextContent | types.ImageContent] = [
        types.TextContent(text=entry.text)
    ]
    items = part.content if part is not None and isinstance(part.content, list) else []
    for item in items:
        if isinstance(item, BinaryContent) and item.media_type.startswith("image/"):
            content.append(
                types.ImageContent(
                    data=base64.b64encode(item.data).decode(),
                    mime_type=item.media_type,
                )
            )
    return types.CallToolResult(content=content, is_error=entry.is_error)


@dataclass
class AcpCall:
    id: str
    name: str
    args: dict[str, Any]
    started: bool = False
    done: bool = False


@dataclass(eq=False)
class AgyTurn(AgyListener):
    """Run one Chat turn on `agy`: its text, thoughts, and tool calls become saved replies, its
    tool calls run through the turn's Chat agent, and steers reach it between its steps.
    """

    turns: TurnService
    state: TurnState
    agent: QuestionAgent
    surface: AgentSurface
    service: AntigravityService
    model: AntigravityModel
    progress: ReplyProgress = field(init=False)
    conversation: Conversation = field(init=False)
    calls: dict[str, AcpCall] = field(default_factory=dict)
    announced: set[str] = field(default_factory=set)
    handlers: set[asyncio.Task[Any]] = field(default_factory=set)
    background: set[asyncio.Task[None]] = field(default_factory=set)
    prompts: set[asyncio.Task[PromptResult]] = field(default_factory=set)
    finished: asyncio.Queue[asyncio.Task[PromptResult] | BaseException] = field(
        default_factory=asyncio.Queue
    )
    in_flight: int = 0
    used: int = 0
    records: int = 0
    last_reply: AssistantEntry | None = None
    final: PromptResult | None = None

    @property
    def tool_names(self) -> set[str]:
        return {tool.name for tool in self.surface.tools}

    @property
    def message_options(self) -> dict[str, Any]:
        assert self.state.resolved is not None
        return {
            "model": self.state.resolved.identity,
            "drops": self.state.dropped,
            "data_dir": self.turns.data_dir,
            "accepts_images": self.state.resolved.accepts_images,
        }

    async def run(self, progress: ReplyProgress) -> None:
        self.progress = progress
        session_id = self.state.session_id
        key = conversation_key(
            agy_model_id(self.model.base_model, self.model.thinking_level), self.surface
        )
        messages = to_llm_messages(self.state.entries, **self.message_options)
        message_keys = [message_key(message) for message in messages]
        reused = self.service.reusable(
            session_id, key, message_keys, self.state.dropped
        )
        if reused is None:
            self.conversation = await self.service.start(
                session_id, self.model.command, key
            )
            history, new = split_tail(messages)
            blocks = render_prompt(history, new)
        else:
            self.conversation = reused
            blocks = render_messages(messages[len(reused.seen) :], labelled=False)
        conversation = self.conversation
        self.service.begin(conversation)
        conversation.listener.turn = self
        conversation.tools = self
        try:
            updates = await self.take_updates()
            self.send_prompt([*blocks, *updates])
            await self.wait_for_prompts()
            self.finish_reply()
        except BaseException:
            await self.stop()
            raise
        finally:
            conversation.listener.turn = None
            conversation.tools = None
            for task in [*self.handlers, *self.background]:
                task.cancel()
        projected = to_llm_messages(
            [*self.state.entries, *self.state.saved], **self.message_options
        )
        conversation.seen = [message_key(message) for message in projected]
        self.service.keep(session_id, conversation)

    async def stop(self) -> None:
        """Ask `agy` to stop, give it a moment, and end its process: a stopped conversation isn't reused."""
        await self.conversation.agy.cancel()
        if self.prompts:
            await asyncio.wait(self.prompts, timeout=CANCEL_GRACE_SECONDS)
        await self.service.discard(self.state.session_id, self.conversation)

    def send_prompt(self, blocks: list[Block]) -> None:
        self.in_flight += 1
        task = asyncio.create_task(
            self.conversation.agy.prompt(strip_trailing_newlines(blocks))
        )
        self.prompts.add(task)
        task.add_done_callback(self.finished.put_nowait)

    async def wait_for_prompts(self) -> None:
        while self.in_flight:
            item = await self.finished.get()
            self.in_flight -= 1
            if isinstance(item, BaseException):
                raise item
            self.prompts.discard(item)
            result = item.result()
            await self.record_usage(result)
            self.final = result

    async def record_usage(self, result: PromptResult) -> None:
        usage = result.usage
        if usage is None:
            return
        self.records += 1
        state = self.state
        assert state.run is not None and state.resolved is not None
        await self.turns.usage_store.append(
            UsageRecord(
                request_id=f"{state.run.id}#{self.records}",
                session_id=state.session_id,
                role=state.role,
                account=state.resolved.account.id,
                model=state.resolved.pick.model,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens,
                cache_write_tokens=usage.cache_write_tokens,
                reasoning_tokens=usage.reasoning_tokens,
            )
        )

    def finish_reply(self) -> None:
        """End the last reply with the turn's stop reason and context size, or fail without one."""
        result = self.final
        assert result is not None
        if result.stop_reason == "refusal":
            raise AgyError("Antigravity refused to answer.")
        if result.stop_reason not in ("end_turn", STOP_LENGTH):
            raise AgyError("Antigravity stopped before finishing.")
        reply = self.progress.reply
        if reply is not None:
            if result.stop_reason == STOP_LENGTH:
                reply.stop_reason = "length"
            self.end_reply()
        if self.last_reply is None or not self.last_reply.parts:
            raise AgyError(NO_REPLY)
        if result.stop_reason == STOP_LENGTH:
            self.last_reply.stop_reason = "length"
        if result.usage is not None:
            output = result.usage.output_tokens
            self.last_reply.usage = EntryUsage(
                input_tokens=max(self.used - output, 0),
                output_tokens=output,
                cache_read_tokens=result.usage.cache_read_tokens,
                cache_write_tokens=result.usage.cache_write_tokens,
                reasoning_tokens=result.usage.reasoning_tokens,
            )

    def reply_finished(self) -> bool:
        reply = self.progress.reply
        if reply is None:
            return False
        calls = [part for part in reply.parts if isinstance(part, ToolCallPart)]
        answered = {result.tool_call_id for result in self.progress.results}
        return bool(calls) and all(call.tool_call_id in answered for call in calls)

    def end_reply(self) -> None:
        reply = self.progress.reply
        assert reply is not None and self.state.run is not None
        self.turns.end_response(
            self.state.run, self.state.saved, reply, self.progress.results
        )
        self.last_reply = reply
        self.progress.reply = None
        self.progress.results = []

    def open_reply(self) -> AssistantEntry:
        """The reply content goes into: the open one, unless all its tool calls have results."""
        if self.reply_finished():
            self.end_reply()
        reply = self.progress.reply
        if reply is None:
            assert self.state.run is not None and self.state.resolved is not None
            reply = self.turns.start_response(self.state.run)
            reply.provider = self.state.resolved.identity.provider
            reply.model = self.state.resolved.identity.model
            self.progress.reply = reply
            self.state.response = reply
        return reply

    def publish(self, completed: list[str] | None = None) -> None:
        run, reply = self.state.run, self.progress.reply
        assert run is not None and reply is not None
        run.publish(
            TurnEvent(
                type="message_update",
                message=reply.model_copy(deep=True),
                completed_tool_call_ids=completed,
            )
        )

    def add_chunk(self, chunk: str, thinking: bool) -> None:
        if not chunk:
            return
        reply = self.open_reply()
        last = reply.parts[-1] if reply.parts else None
        if thinking and isinstance(last, ThinkingPart):
            last.thinking += chunk
        elif not thinking and isinstance(last, TextPart):
            last.text += chunk
        else:
            reply.parts.append(
                ThinkingPart(thinking=chunk) if thinking else TextPart(text=chunk)
            )
        self.publish()

    def text(self, chunk: str) -> None:
        self.add_chunk(chunk, thinking=False)

    def thought(self, chunk: str) -> None:
        self.add_chunk(chunk, thinking=True)

    def context_used(self, tokens: int) -> None:
        self.used = tokens

    def tool_started(self, call: AgyToolCall) -> None:
        if call.name.startswith(TOOL_PREFIX):
            self.announced.add(call.id)

    async def permit(self, call: AgyToolCall) -> bool:
        name = call.name.removeprefix(TOOL_PREFIX)
        if not call.name.startswith(TOOL_PREFIX) or name not in self.tool_names:
            self.announced.discard(call.id)
            return False
        args = {key: value for key, value in call.args.items() if key != "toolSummary"}
        reply = self.open_reply()
        reply.parts.append(
            ToolCallPart(tool_call_id=call.id, tool_name=name, arguments=args)
        )
        self.calls[call.id] = AcpCall(call.id, name, args)
        self.announced.add(call.id)
        self.publish()
        return True

    def tool_update(self, tool_call_id: str, status: str) -> None:
        call = self.calls.get(tool_call_id)
        if call is None or call.started or call.done or status != "failed":
            return
        call.done = True
        entry = ToolResultEntry(
            tool_call_id=call.id, tool_name=call.name, text=NOT_RUN, is_error=True
        )
        task = asyncio.create_task(self.record(call, entry))
        self.background.add(task)
        task.add_done_callback(self.background.discard)

    def mcp_tools(self) -> list[types.Tool]:
        return [
            types.Tool(
                name=tool.name,
                description=tool.description or "",
                input_schema=tool.parameters_json_schema,
                meta=ALWAYS_LOAD,
            )
            for tool in self.surface.tools
        ]

    def match(self, name: str, arguments: dict[str, Any]) -> AcpCall | None:
        waiting = [
            call
            for call in self.calls.values()
            if call.name == name and not call.started and not call.done
        ]
        same = [call for call in waiting if call.args == arguments]
        return (same or waiting or [None])[0]

    async def mcp_call(
        self, name: str, arguments: dict[str, Any]
    ) -> types.CallToolResult:
        call = self.match(name, arguments)
        if call is None:
            return types.CallToolResult(
                content=[types.TextContent(text=UNMATCHED_CALL)], is_error=True
            )
        call.started = True
        handler = asyncio.current_task()
        assert handler is not None
        self.handlers.add(handler)
        try:
            part = await self.execute(call)
        finally:
            self.handlers.discard(handler)
        entry = saved_tool_result(part) if part is not None else None
        if entry is None:
            entry = ToolResultEntry(
                tool_call_id=call.id,
                tool_name=call.name,
                text="This tool cannot run here.",
                is_error=True,
            )
        result = mcp_result(entry, part)
        await self.record(call, entry)
        return result

    async def execute(self, call: AcpCall) -> ToolReturnPart | None:
        async with self.agent.iter(
            "Run the requested tool.",
            model=single_call(call.name, call.args, call.id),
            usage_limits=UsageLimits(request_limit=None),
        ) as agent_run:
            async for node in agent_run:
                if Agent.is_call_tools_node(node):
                    async with node.stream(agent_run.ctx) as events:
                        async for event in events:
                            if isinstance(event, FunctionToolResultEvent):
                                return event.part  # type: ignore[return-value]
        return None

    async def record(self, call: AcpCall, entry: ToolResultEntry) -> None:
        call.done = True
        self.announced.discard(call.id)
        self.progress.results.append(entry)
        self.publish([result.tool_call_id for result in self.progress.results])
        assert self.state.run is not None
        self.state.run.flush()
        await self.after_step()

    async def after_step(self) -> None:
        """When a reply's last tool call has its result, hand `agy` what arrived meanwhile as a new prompt."""
        if self.announced or not self.reply_finished():
            return
        self.end_reply()
        try:
            blocks = await self.take_updates()
        except ValueError as error:
            self.finished.put_nowait(error)
            return
        if blocks:
            self.send_prompt(blocks)

    async def take_updates(self) -> list[Block]:
        taken = await self.turns.take_context_updates(self.state)
        assert self.state.resolved is not None
        return render_messages(
            [
                user_message(
                    entry,
                    self.turns.data_dir,
                    accepts_images=self.state.resolved.accepts_images,
                )
                for entry in taken
            ],
            labelled=False,
        )
