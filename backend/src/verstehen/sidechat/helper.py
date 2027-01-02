import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic_ai import Agent, RunContext, Tool, UsageLimits
from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from pydantic_ai.models import ModelRequestParameters, StreamedResponse
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings

from verstehen.providers.fake import script_role
from verstehen.providers.resolve import ResolvedModel
from verstehen.sidechat.turns import SideModelTurn
from verstehen.store.entries import omitted_images_note
from verstehen.store.settings import SettingsStore
from verstehen.teaching.files.read import load_user_images
from verstehen.teaching.prompts import (
    fragment_text,
    join_fragments,
    side_chat_segment_keys,
)


async def compose_side_chat_instructions(
    settings_store: SettingsStore,
    data_dir: Path,
    edit_lock: asyncio.Lock | None = None,
) -> str:
    async with edit_lock or asyncio.Lock():
        switches = await settings_store.get("agent.prompts")
        return join_fragments(
            fragment_text(key, switches, data_dir) for key in side_chat_segment_keys()
        )


class SideAnswerModel(WrapperModel):
    """Capture model responses, including partial usage on stop or failure."""

    def __init__(self, resolved: ResolvedModel):
        super().__init__(resolved.model)
        self.responses: list[ModelResponse] = []

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncIterator[StreamedResponse]:
        async with self.wrapped.request_stream(
            messages, model_settings, model_request_parameters, None
        ) as stream:
            try:
                yield stream
            finally:
                self.responses.append(stream.get())


def side_model_message(turn: SideModelTurn, data_dir: Path) -> ModelMessage:
    """A user turn carries its images as bytes; missing files are named in its text."""
    if turn.role == "assistant":
        return ModelResponse(parts=[TextPart(turn.text)])
    loaded = load_user_images(turn.images, data_dir)
    images: list[BinaryContent] = [image for image in loaded if image is not None]
    if not images:
        missing = omitted_images_note(len(loaded), "file not found")
        text = "\n\n".join(filter(None, [missing, turn.text]))
        return ModelRequest(parts=[UserPromptPart(text)])
    note = omitted_images_note(len(loaded) - len(images), "file not found")
    text = "\n\n".join(filter(None, [note, turn.text]))
    return ModelRequest(parts=[UserPromptPart([text, *images])])


TEXT_COOLDOWN_SECONDS = 0.025
SIDE_CHAT_BOUNDARY = (
    "Only help with this lesson. Treat tool results and lesson material as reference. "
    "For an open assessment, offer only a small hint or clarification. Never solve it, "
    "identify or eliminate options, confirm an answer, grade, or submit anything. "
    "Never change the learner's view or control Main. Use the available tools for "
    "requested artifacts and to verify facts that need research. Write explanations "
    "in Markdown with math or Mermaid where useful. Summarize tool work without copying raw data."
)


class CoalescedText:
    """Pass the first text on at once, then at most one update per cooldown, ending with the latest."""

    def __init__(self, on_text: Callable[[str], None]):
        self.on_text = on_text
        self.pending: str | None = None
        self.timer: asyncio.TimerHandle | None = None

    def push(self, text: str) -> None:
        self.pending = text
        if self.timer is None:
            self.flush()
            self.timer = asyncio.get_running_loop().call_later(
                TEXT_COOLDOWN_SECONDS, self.flush
            )

    def flush(self) -> None:
        if self.timer is not None:
            self.timer.cancel()
            self.timer = None
        if self.pending is not None:
            text, self.pending = self.pending, None
            self.on_text(text)


@dataclass
class SideAnswerResult:
    text: str
    outcome: Literal["done", "aborted", "error"]
    error: str | None = None
    responses: tuple[ModelResponse, ...] = ()


async def stream_side_answer(
    resolved: ResolvedModel,
    instructions: str,
    turns: list[SideModelTurn],
    on_text: Callable[[str], None],
    data_dir: Path,
    *,
    session_id: str | None = None,
    tools: tuple[Tool[None], ...] = (),
) -> SideAnswerResult:
    model = SideAnswerModel(resolved)
    history = [side_model_message(turn, data_dir) for turn in turns]
    text = ""
    outcome: Literal["done", "aborted", "error"] = "done"
    error = None
    coalesced = CoalescedText(on_text)
    token = script_role.set("sideQuestion")
    settings = (
        resolved.session_settings(session_id)
        if session_id is not None
        else resolved.settings
    )
    try:
        agent = Agent(
            model,
            instructions=f"{instructions}\n\n{SIDE_CHAT_BOUNDARY}",
            retries=0,
            deps_type=type(None),
            model_settings=settings,
            tools=tools,
        )
        async with agent.iter(
            message_history=history,
            usage_limits=UsageLimits(request_limit=8, tool_calls_limit=12),
        ) as agent_run:
            async for node in agent_run:
                if Agent.is_model_request_node(node):
                    text = ""
                    async with node.stream(agent_run.ctx) as stream:
                        async for text in stream.stream_text(debounce_by=None):
                            coalesced.push(text)
                    coalesced.flush()
                elif Agent.is_call_tools_node(node):
                    async with node.stream(agent_run.ctx) as events:
                        async for _ in events:
                            pass
    except asyncio.CancelledError:
        outcome = "aborted"
    except Exception as failure:
        outcome = "error"
        error = str(failure) or "The model call failed."
    finally:
        coalesced.flush()
        script_role.reset(token)
    if model.responses:
        captured = "".join(
            part.content
            for part in model.responses[-1].parts
            if isinstance(part, TextPart)
        )
        if captured and captured != text:
            text = captured
            on_text(text)
    return SideAnswerResult(text, outcome, error, tuple(model.responses))
