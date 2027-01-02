import asyncio
import contextlib
import logging
from collections.abc import Sequence
from dataclasses import dataclass, field

from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelRequestPart,
    ToolReturnPart,
)

from verstehen.providers.codex.client import CodexThread
from verstehen.providers.codex.errors import CodexError
from verstehen.providers.codex.render import (
    HistoryKey,
    Item,
    tool_result,
    unseen_parts,
    user_input,
)
from verstehen.providers.images import IMAGE_BYTE_BUDGET, image_bytes
from verstehen.store.database import wait_for_completion

CLEANUP_SECONDS = 3.0
OPEN_CONVERSATIONS = 30
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConversationKey:
    """What a Codex thread is fixed to when it starts."""

    model: str
    instructions: str
    tools: str
    native_web_search: bool


@dataclass
class CodexRequest:
    """One Pydantic AI model request, prepared for Codex."""

    messages: list[ModelMessage]
    history: list[HistoryKey]
    key: ConversationKey
    tools: list[Item]
    effort: str | None


@dataclass
class Conversation:
    """A Codex thread, the history it has seen, and the tool calls it is waiting on.
    One step uses it at a time; between steps it belongs to a pool.
    """

    key: ConversationKey
    thread: CodexThread
    effort: str | None
    seen: list[HistoryKey] = field(default_factory=list)
    image_bytes: int = 0
    turn_id: str | None = None
    held: dict[str, object] = field(default_factory=dict)
    starting: asyncio.Task[str] | None = None

    def unseen(self, request: CodexRequest) -> list[ModelRequestPart] | None:
        """The parts still to send, or None when this thread can't continue the request's history."""
        if not self.thread.alive or self.key != request.key:
            return None
        if self.held and (
            self.effort != request.effort or self.thread.active_turn != self.turn_id
        ):
            return None
        if request.history[: len(self.seen)] != self.seen:
            return None
        parts = unseen_parts(request.messages, len(self.seen))
        if not parts:
            return None
        answered = {
            part.tool_call_id for part in parts if isinstance(part, ToolReturnPart)
        }
        if answered != self.held.keys():
            return None
        if self.image_bytes + parts_image_bytes(parts) > IMAGE_BYTE_BUDGET:
            return None
        return parts

    async def start_turn(self, items: list[Item], effort: str | None) -> None:
        """Start a turn; if cancelled meanwhile, `close` still learns which turn to interrupt."""
        self.effort = effort
        self.starting = asyncio.create_task(
            self.thread.start_turn(items, self.key.model, effort)
        )
        self.turn_id = await asyncio.shield(self.starting)
        self.starting = None

    async def send(self, parts: Sequence[ModelRequestPart], effort: str | None) -> None:
        """Continue with new input, and answer every held call after it."""
        self.image_bytes += parts_image_bytes(parts)
        items = user_input(
            [part for part in parts if not isinstance(part, ToolReturnPart)]
        )
        if not self.held:
            await self.start_turn(items, effort)
            return
        assert self.turn_id is not None
        if items:
            await self.thread.steer(self.turn_id, items)
        for part in parts:
            if isinstance(part, ToolReturnPart):
                request_id = self.held.pop(part.tool_call_id)
                await self.thread.answer(request_id, tool_result(part))

    async def close(self) -> None:
        """Interrupt any open turn and drop the thread, within seconds and despite cancellation."""
        if await wait_for_completion(asyncio.create_task(self.clean_up())):
            raise asyncio.CancelledError

    async def clean_up(self) -> None:
        try:
            if not self.thread.alive:
                return
            async with asyncio.timeout(CLEANUP_SECONDS):
                if self.starting is not None:
                    with contextlib.suppress(CodexError):
                        self.turn_id = await self.starting
                if self.turn_id is not None:
                    with contextlib.suppress(CodexError):
                        await self.thread.interrupt(self.turn_id)
                await self.thread.unsubscribe()
        except (CodexError, TimeoutError) as error:
            logger.warning("Codex thread cleanup failed: %s", error)
        finally:
            self.thread.forget()


def parts_image_bytes(parts: Sequence[ModelRequestPart]) -> int:
    return image_bytes([ModelRequest(parts=parts)])


class CodexConversationPool:
    """The live Codex thread of each conversation between its model requests.
    A step takes the thread out, so nothing else can use it; a failed step never returns it.
    """

    def __init__(self, limit: int = OPEN_CONVERSATIONS):
        self.limit = limit
        self.conversations: dict[str, Conversation] = {}

    def take(self, conversation_id: str) -> Conversation | None:
        return self.conversations.pop(conversation_id, None)

    async def put(self, conversation_id: str, conversation: Conversation) -> None:
        """Keep a thread for its next request, dropping the oldest beyond the limit."""
        dropped = [self.take(conversation_id)]
        self.conversations[conversation_id] = conversation
        while len(self.conversations) > self.limit:
            dropped.append(self.take(next(iter(self.conversations))))
        await close_all([item for item in dropped if item is not None])
        await self.drop_retired()

    async def drop_retired(self) -> None:
        """Let a replaced Codex process end, except where it still waits on a question."""
        retired = [
            conversation_id
            for conversation_id, conversation in self.conversations.items()
            if conversation.thread.process.retired and not conversation.held
        ]
        await close_all([self.conversations.pop(item) for item in retired])

    async def close_unheld(self) -> None:
        """Drop the threads no question waits on; their next request starts a new one."""
        unheld = [
            conversation_id
            for conversation_id, conversation in self.conversations.items()
            if not conversation.held
        ]
        await close_all([self.conversations.pop(item) for item in unheld])

    async def close(self) -> None:
        conversations = list(self.conversations.values())
        self.conversations.clear()
        await close_all(conversations)


async def close_all(conversations: Sequence[Conversation]) -> None:
    await asyncio.gather(*(conversation.close() for conversation in conversations))
