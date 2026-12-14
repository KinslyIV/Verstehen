import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from pydantic_ai import Agent, RunContext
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
    """Capture the single admitted response, including partial usage on stop or failure."""

    def __init__(self, resolved: ResolvedModel):
        super().__init__(resolved.model)
        self.response: ModelResponse | None = None

    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncIterator[StreamedResponse]:
        async with self.wrapped.request_stream(
            messages, model_settings, model_request_parameters, run_context
        ) as stream:
            try:
                yield stream
            finally:
                self.response = stream.get()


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
    response: ModelResponse | None = None


async def stream_side_answer(
    resolved: ResolvedModel,
    instructions: str,
    turns: list[SideModelTurn],
    on_text: Callable[[str], None],
    data_dir: Path,
    *,
    session_id: str | None = None,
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
            instructions=instructions,
            retries=0,
            model_settings=settings,
        )
        async with agent.run_stream(message_history=history) as result:
            async for text in result.stream_text(debounce_by=None):
                coalesced.push(text)
    except asyncio.CancelledError:
        outcome = "aborted"
    except Exception as failure:
        outcome = "error"
        error = str(failure) or "The model call failed."
    finally:
        coalesced.flush()
        script_role.reset(token)
    if model.response is not None:
        captured = "".join(
            part.content for part in model.response.parts if isinstance(part, TextPart)
        )
        if captured and captured != text:
            text = captured
            on_text(text)
    return SideAnswerResult(text, outcome, error, model.response)
