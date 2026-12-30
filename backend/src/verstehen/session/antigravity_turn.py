from __future__ import annotations

import asyncio
import base64
import contextlib
import json
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from pydantic_ai import Agent, RunContext
from pydantic_ai.capabilities import AbstractCapability, WrapToolExecuteHandler
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import (
    BinaryContent,
    FunctionToolResultEvent,
    ModelMessage,
    ModelResponse,
    ToolReturnPart,
)
from pydantic_ai.messages import (
    TextPart as ModelTextPart,
)
from pydantic_ai.messages import (
    ToolCallPart as ModelToolCallPart,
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
    seen_messages,
    split_tail,
    strip_trailing_newlines,
)
from verstehen.session.antigravity import (
    AntigravityService,
    Conversation,
    ConversationKey,
)
from verstehen.session.antigravity_mcp import ALWAYS_LOAD
from verstehen.session.projection import to_llm_messages, user_message
from verstehen.session.tool_results import JSON, saved_tool_result
from verstehen.store.entries import (
    AssistantEntry,
    EntryUsage,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolResultEntry,
)
from verstehen.store.usage import UsageRecord
from verstehen.teaching.phases import is_clean_probe_result
from verstehen.teaching.questions.corrections import assessment_corrections
from verstehen.teaching.questions.tools import (
    QUESTION_PLACEHOLDER,
    QuestionAgent,
)
from verstehen.teaching.questions.validation import QUESTION_SCHEMAS

if TYPE_CHECKING:
    import mcp_types as types

    from verstehen.session.turns import ReplyProgress, TurnService, TurnState

CANCEL_GRACE_SECONDS = 3.0
TOOL_TIMEOUT_SECONDS = 170.0
TOOL_TOO_SLOW = "The tool took too long to finish."
UNMATCHED_CALL = "No tool call is waiting for this request."
NO_TOOL_RESULT = "The tool call ended without returning a result."
NO_REPLY = "Antigravity ended its turn without replying."
STOP_LENGTH = "max_tokens"


class AntigravityToolTimeout(AbstractCapability[None]):
    """End each tool at its call's deadline, so `agy` gets a result before its own timeout."""

    def __init__(self, calls: dict[str, AcpCall]):
        self.calls = calls

    async def wrap_tool_execute(
        self,
        ctx: RunContext[None],
        *,
        call: ModelToolCallPart,
        tool_def: ToolDefinition,
        args: dict[str, Any],
        handler: WrapToolExecuteHandler,
    ) -> Any:
        ends_at = self.calls[call.tool_call_id].ends_at
        if asyncio.get_running_loop().time() >= ends_at:
            raise ToolFailed(TOOL_TOO_SLOW)
        deadline = asyncio.timeout_at(ends_at)
        try:
            async with deadline:
                return await handler(args)
        except TimeoutError as error:
            if not deadline.expired():
                raise
            raise ToolFailed(TOOL_TOO_SLOW) from error


@dataclass
class AgentSurface:
    """What the session agent shows its model: the instructions and the tools it may call."""

    instructions: str
    tools: list[ToolDefinition]


def conversation_key(model_id: str, surface: AgentSurface) -> ConversationKey:
    tools = [
        (tool.name, tool.description, tool.parameters_json_schema)
        for tool in surface.tools
    ]
    return ConversationKey(model_id, surface.instructions, json.dumps(tools))


def mcp_result(
    entry: ToolResultEntry, part: ToolReturnPart | None
) -> types.CallToolResult:
    import mcp_types as types

    content: list[types.TextContent | types.ImageContent] = [
        types.TextContent(text=entry.text)
    ]
    items = part.files if part is not None else []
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
    ends_at: float = 0.0
    result: asyncio.Future[types.CallToolResult] | None = None


@dataclass(eq=False)
class AgyTurn(AgyListener):
    """Run a session turn on `agy`, hosting our tools and stopping at posed questions or problems."""

    turns: TurnService
    state: TurnState
    agent: QuestionAgent
    service: AntigravityService
    model: AntigravityModel
    surface: AgentSurface = field(init=False)
    progress: ReplyProgress = field(init=False)
    conversation: Conversation = field(init=False)
    calls: dict[str, AcpCall] = field(default_factory=dict)
    announced: dict[str, str] = field(default_factory=dict)
    handlers: set[asyncio.Task[Any]] = field(default_factory=set)
    prompts: set[asyncio.Task[PromptResult]] = field(default_factory=set)
    finished: asyncio.Queue[asyncio.Task[PromptResult] | BaseException] = field(
        default_factory=asyncio.Queue
    )
    in_flight: int = 0
    used: int = 0
    records: int = 0
    last_reply: AssistantEntry | None = None
    final: PromptResult | None = None
    pending: asyncio.Queue[AcpCall] = field(default_factory=asyncio.Queue)
    surface_ready: asyncio.Event = field(default_factory=asyncio.Event)
    tool_host: asyncio.Task[None] | None = None
    stopping: bool = False
    ending: bool = False
    reply_invocation: int = 0
    ending_cancel: asyncio.Task[None] | None = None
    validation_reply: ModelResponse = field(
        default_factory=lambda: ModelResponse(parts=[])
    )

    @property
    def tool_names(self) -> set[str]:
        return {tool.name for tool in self.surface.tools}

    @property
    def message_options(self) -> dict[str, Any]:
        assert self.state.resolved is not None
        attached = self.state.runtime.attached_files
        return {
            "model": self.state.resolved.identity,
            "drops": self.state.dropped,
            "data_dir": self.turns.data_dir,
            "accepts_images": self.state.resolved.accepts_images,
            "file_updates": tuple(attached.updates) if attached is not None else (),
        }

    async def run(self, progress: ReplyProgress) -> None:
        self.progress = progress
        self.tool_host = asyncio.create_task(self.host_tools())
        conversation: Conversation | None = None
        try:
            await self.surface_ready.wait()
            if self.tool_host.done():
                await self.tool_host
            session_id = self.state.session_id
            key = conversation_key(
                agy_model_id(self.model.base_model, self.model.thinking_level),
                self.surface,
            )
            messages = to_llm_messages(self.state.entries, **self.message_options)
            visible = seen_messages(messages)
            message_keys = [message_key(message) for message in visible]
            reused = self.service.reusable(
                session_id, key, message_keys, self.state.dropped
            )
            if reused is None:
                self.conversation = await self.service.start(
                    session_id, self.model.command, key, self
                )
                history, new = split_tail(messages)
                blocks = render_prompt(history, new)
            else:
                self.conversation = reused
                blocks = render_messages(visible[len(reused.seen) :], labelled=False)
            conversation = self.conversation
            self.service.begin(conversation)
            conversation.agy.listener = self
            conversation.tools = self
            updates = await self.take_updates()
            await self.send_prompt([*blocks, *updates])
            await self.wait_for_prompts()
            conversation.tools = None
            self.stopping = True
            if not self.tool_host.done():
                self.tool_host.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.tool_host
            self.terminal_calls()
            self.finish_reply()
            if assessment_corrections(self.state.saved):
                await self.service.discard(session_id, conversation)
                return
            projected = to_llm_messages(
                [*self.state.entries, *self.state.saved], **self.message_options
            )
            conversation.seen = [
                message_key(message) for message in seen_messages(projected)
            ]
            if conversation.agy.directory is not None:
                self.service.keep(session_id, conversation)
        except BaseException:
            if conversation is not None:
                await self.stop()
            raise
        finally:
            self.stopping = True
            if conversation is not None:
                conversation.tools = None
                conversation.agy.listener = AgyListener()
            tasks = [
                self.tool_host,
                *self.handlers,
                *([self.ending_cancel] if self.ending_cancel else []),
            ]
            for task in tasks:
                if not task.done() and not task.cancelling():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.terminal_calls()
            if self.ending:
                self.progress.results = [
                    result
                    for result in self.progress.results
                    if result.details != QUESTION_PLACEHOLDER
                ]
            if conversation is not None and conversation.agy.directory is not None:
                conversation.agy.mark_ending(False)

    async def stop(self) -> None:
        """Revoke access, then bound cancel and prompt completion together before killing `agy`."""
        self.stopping = True
        self.conversation.tools = None
        for task in [self.tool_host, *self.handlers]:
            if task is not None and not task.done() and not task.cancelling():
                task.cancel()
        try:
            if self.ending_cancel is None:
                await self.cancel_prompts()
            else:
                await self.ending_cancel
        finally:
            await self.service.discard(self.state.session_id, self.conversation)
            for task in self.prompts:
                if not task.done() and not task.cancelling():
                    task.cancel()
            await asyncio.gather(*self.prompts, return_exceptions=True)

    async def send_prompt(self, blocks: list[Block]) -> None:
        self.in_flight += 1
        written = asyncio.Event()
        task = asyncio.create_task(
            self.conversation.agy.prompt(strip_trailing_newlines(blocks), written)
        )
        self.prompts.add(task)
        task.add_done_callback(self.finished.put_nowait)
        task.add_done_callback(lambda _: written.set())
        await written.wait()
        if task.done():
            task.result()

    async def host_tools(self) -> None:
        """Keep toolsets in one run; the function model only forwards MCP calls to our tools."""
        try:
            async with self.agent.iter(
                "Host the requested tools.",
                model=FunctionModel(stream_function=self.tool_requests),
                usage_limits=UsageLimits(request_limit=None),
                capabilities=[AntigravityToolTimeout(self.calls)],
                metadata={
                    "hosted_tools": True,
                    "tool_response": lambda: self.validation_reply,
                },
            ) as agent_run:
                async for node in agent_run:
                    if Agent.is_call_tools_node(node):
                        async with node.stream(agent_run.ctx) as events:
                            async for event in events:
                                if isinstance(event, FunctionToolResultEvent):
                                    self.normalize_calls(node.model_response)
                                    await self.tool_returned(event.part)
        except Exception as error:
            self.stopping = True
            self.finished.put_nowait(error)
            self.terminal_calls(str(error))
            raise
        finally:
            self.surface_ready.set()

    async def tool_returned(self, part: ToolReturnPart) -> None:
        call = self.calls.get(part.tool_call_id)
        if call is None or call.done:
            return
        entry = saved_tool_result(part)
        if entry is None:
            entry = ToolResultEntry(
                tool_call_id=call.id,
                tool_name=call.name,
                text=part.model_response_str(wrap_if_error=False),
                details=QUESTION_PLACEHOLDER,
            )
        self.record(call, entry)
        if not self.stopping:
            await self.after_step()
        self.answer(call, mcp_result(entry, part))

    async def tool_requests(
        self, messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        if not self.surface_ready.is_set():
            self.surface = AgentSurface(
                info.instructions or "", list(info.function_tools)
            )
            self.surface_ready.set()
        while True:
            batch = [await self.pending.get()]
            while not self.pending.empty():
                batch.append(self.pending.get_nowait())
            batch = [call for call in batch if not call.done]
            if batch:
                break
        self.update_validation_reply()
        yield {
            index: DeltaToolCall(call.name, json.dumps(call.args), tool_call_id=call.id)
            for index, call in enumerate(batch)
        }

    def terminal_calls(self, error: str = NO_TOOL_RESULT) -> None:
        for call in self.calls.values():
            if not call.done:
                entry = ToolResultEntry(
                    tool_call_id=call.id, tool_name=call.name, text=error, is_error=True
                )
                self.record(call, entry)
                self.answer(call, mcp_result(entry, None))

    async def wait_for_prompts(self) -> None:
        while self.in_flight:
            item = await self.finished.get()
            self.in_flight -= 1
            if isinstance(item, BaseException):
                raise item
            self.prompts.discard(item)
            if self.ending_cancel is not None:
                await asyncio.shield(self.ending_cancel)
            if self.ending_cancel is not None and (
                item.cancelled() or item.exception() is not None
            ):
                await self.service.discard(self.state.session_id, self.conversation)
                result = PromptResult("cancelled", None)
            else:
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
        if result.stop_reason not in ("end_turn", STOP_LENGTH) and not (
            self.ending and result.stop_reason == "cancelled"
        ):
            raise AgyError("Antigravity stopped before finishing.")
        reply = self.progress.reply
        target = reply or self.last_reply
        if target is None or not target.parts:
            raise AgyError(NO_REPLY)
        if result.stop_reason == STOP_LENGTH:
            target.stop_reason = "length"
        if self.used or result.usage is not None:
            output = result.usage.output_tokens if result.usage else 0
            target.usage = EntryUsage(
                input_tokens=max(self.used - output, 0),
                output_tokens=output,
                reasoning_tokens=result.usage.reasoning_tokens if result.usage else 0,
            )

        if reply is not None:
            self.end_reply()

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
        if reply.usage is None and self.used:
            reply.usage = EntryUsage(input_tokens=self.used)
        results = self.progress.results
        if self.ending:
            results = [
                result for result in results if result.details != QUESTION_PLACEHOLDER
            ]
        self.turns.end_response(self.state.run, self.state.saved, reply, results)
        self.last_reply = reply
        self.progress.reply = None
        self.progress.results = []
        self.ending = False
        self.validation_reply = ModelResponse(parts=[])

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
            self.reply_invocation = self.conversation.agy.invocations()
            self.state.response = reply
        return reply

    def publish(self, completed: list[str] | None = None) -> None:
        run, reply = self.state.run, self.progress.reply
        assert run is not None and reply is not None
        run.publish_update(reply, completed)

    def add_chunk(self, chunk: str, thinking: bool) -> None:
        if not chunk or self.refuse_after_ending():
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
        if self.refuse_call():
            return
        if call.name.startswith(TOOL_PREFIX):
            if (
                self.reply_finished()
                and not self.announced
                and not self.same_invocation()
            ):
                self.end_reply()
            self.announced[call.id] = call.name.removeprefix(TOOL_PREFIX)

    async def permit(self, call: AgyToolCall) -> bool:
        name = call.name.removeprefix(TOOL_PREFIX)
        if self.refuse_call():
            self.announced.pop(call.id, None)
            return False
        if not call.name.startswith(TOOL_PREFIX) or name not in self.tool_names:
            self.announced.pop(call.id, None)
            return False
        args = {key: value for key, value in call.args.items() if key != "toolSummary"}
        same_reply = call.id in self.announced or self.same_invocation()
        reply = self.progress.reply if same_reply else None
        reply = reply or self.open_reply()
        reply.parts.append(
            ToolCallPart(tool_call_id=call.id, tool_name=name, arguments=args)
        )
        self.calls[call.id] = AcpCall(call.id, name, args)
        self.update_ending()
        self.announced[call.id] = name
        self.publish()
        return True

    def tool_update(self, tool_call_id: str, status: str) -> None:
        call = self.calls.get(tool_call_id)
        if call is None:
            if status in ("failed", "completed"):
                self.announced.pop(tool_call_id, None)
            return
        if call.done or status != "failed":
            return
        entry = ToolResultEntry(
            tool_call_id=call.id,
            tool_name=call.name,
            text=NO_TOOL_RESULT,
            is_error=True,
        )
        self.record(call, entry)
        self.answer(call, mcp_result(entry, None))

    def mcp_tools(self) -> list[types.Tool]:
        import mcp_types as types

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
        import mcp_types as types

        call = self.match(name, arguments)
        if call is None:
            return types.CallToolResult(
                content=[types.TextContent(text=UNMATCHED_CALL)], is_error=True
            )
        call.started = True
        handler = asyncio.current_task()
        assert handler is not None
        self.handlers.add(handler)
        loop = asyncio.get_running_loop()
        call.ends_at = loop.time() + TOOL_TIMEOUT_SECONDS
        call.result = loop.create_future()
        self.pending.put_nowait(call)
        try:
            return await asyncio.shield(call.result)
        finally:
            self.handlers.discard(handler)

    @staticmethod
    def answer(call: AcpCall, result: types.CallToolResult) -> None:
        if call.result is not None and not call.result.done():
            call.result.set_result(result)

    def record(self, call: AcpCall, entry: ToolResultEntry) -> None:
        call.done = True
        self.announced.pop(call.id, None)
        self.progress.results.append(entry)
        self.update_ending()
        self.publish([result.tool_call_id for result in self.progress.results])
        assert self.state.run is not None
        self.state.run.flush()

    async def after_step(self) -> None:
        """When a reply's last tool call has its result, hand `agy` what arrived meanwhile as a new prompt."""
        if self.ending or self.announced or not self.reply_finished():
            return
        try:
            blocks = await self.take_updates(before_save=self.end_reply)
        except ValueError as error:
            self.finished.put_nowait(error)
            return
        if blocks:
            await self.send_prompt(blocks)

    async def take_updates(
        self, *, before_save: Callable[[], None] | None = None
    ) -> list[Block]:
        if self.ending:
            return []
        taken = await self.turns.take_context_updates(
            self.state,
            pending_entries=[self.progress.reply, *self.progress.results]
            if self.progress.reply is not None
            else (),
            before_save=before_save,
        )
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

    def update_ending(self) -> None:
        reply = self.progress.reply
        if reply is None:
            return
        calls = [part for part in reply.parts if isinstance(part, ToolCallPart)]
        results = {result.tool_call_id: result for result in self.progress.results}
        questions = [call for call in calls if call.tool_name in QUESTION_SCHEMAS]
        problems = [call for call in calls if call.tool_name == "problem"]
        self.ending = (
            bool(assessment_corrections(self.progress.results))
            or (
                bool(questions)
                and all(
                    (result := results.get(call.tool_call_id)) is not None
                    and not result.is_error
                    and result.details == QUESTION_PLACEHOLDER
                    for call in questions
                )
            )
            or (
                bool(problems)
                and all(
                    (result := results.get(call.tool_call_id)) is not None
                    and not result.is_error
                    for call in problems
                )
            )
            or (
                self.state.role == "prober"
                and any(is_clean_probe_result(result) for result in results.values())
            )
        )
        if self.conversation.agy.directory is not None:
            self.conversation.agy.mark_ending(self.ending)

    def question_announced(self) -> bool:
        return any(name in QUESTION_SCHEMAS for name in self.announced.values())

    def same_invocation(self) -> bool:
        return self.reply_invocation == self.conversation.agy.invocations()

    def refuse_call(self) -> bool:
        """Accept a question's late siblings: the hook, not the announcement, ends the reply."""
        handed_off = self.state.role == "prober" and any(
            is_clean_probe_result(result) for result in self.progress.results
        )
        return self.ending_cancel is not None or (
            handed_off and self.refuse_after_ending()
        )

    def refuse_after_ending(self) -> bool:
        if self.ending_cancel is not None:
            return True
        if self.ending and not self.announced and self.reply_finished():
            self.ending_cancel = asyncio.create_task(self.cancel_prompts())
            return True
        return False

    async def cancel_prompts(self) -> None:
        try:
            async with asyncio.timeout(CANCEL_GRACE_SECONDS):
                await self.conversation.agy.cancel()
                if self.prompts:
                    await asyncio.wait(self.prompts)
        except TimeoutError, AgyError, ConnectionError:
            for task in self.prompts:
                if not task.done() and not task.cancelling():
                    task.cancel()

    def normalize_calls(self, response: ModelResponse) -> None:
        reply = self.progress.reply
        if reply is None:
            return
        normalized = {
            part.tool_call_id: part.args
            for part in response.parts
            if isinstance(part, ModelToolCallPart)
        }
        for part in reply.parts:
            if isinstance(part, ToolCallPart) and part.tool_call_id in normalized:
                part.arguments = JSON.validate_python(normalized[part.tool_call_id])

    def update_validation_reply(self) -> None:
        reply = self.progress.reply
        if reply is not None:
            self.validation_reply.parts = [
                ModelToolCallPart(
                    part.tool_name,
                    part.arguments if isinstance(part.arguments, (dict, str)) else None,
                    part.tool_call_id,
                )
                if isinstance(part, ToolCallPart)
                else ModelTextPart(part.text)
                for part in reply.parts
                if isinstance(part, (ToolCallPart, TextPart))
            ]
