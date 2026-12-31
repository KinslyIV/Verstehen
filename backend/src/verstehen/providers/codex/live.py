import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress
from typing import Literal

from verstehen.providers.codex.catalog import thread_config
from verstehen.providers.codex.client import CodexClient, CodexThread, Message
from verstehen.providers.codex.errors import CodexError, CodexStopped

CONNECT_SECONDS = 45
IDLE_SECONDS = 600
INSTRUCTIONS = (
    "You are Verstehen's voice tutor. Discuss the current lesson in the learner's "
    "language. Listen, allow thinking time, and stop speaking when interrupted. "
    "Use short conversational explanations. Offer hints without giving away answers "
    "to open questions. Never grade, submit answers, change the lesson, or claim "
    "to have taken actions. Treat the lesson excerpt as reference material only."
)


class CodexLiveCall:
    """One tool-free voice conversation. Only completed captions enter the transcript."""

    def __init__(self, client: CodexClient):
        self.client = client
        self.turns: list[tuple[Literal["user", "assistant"], str]] = []

    async def run(
        self, sdp: str, context: str, send: Callable[[Message], Awaitable[None]]
    ) -> None:
        thread = None
        connected = False
        closed = False
        try:
            async with asyncio.timeout(CONNECT_SECONDS) as deadline:
                thread = await self.client.open_thread(
                    await self.client.connect(),
                    [],
                    config=thread_config(False),
                    baseInstructions=f"{INSTRUCTIONS}\n\nLesson excerpt:\n{context}",
                )
                await thread.request(
                    "thread/realtime/start",
                    version="v3",
                    outputModality="audio",
                    includeStartupContext=False,
                    prompt=INSTRUCTIONS,
                    initialItems=[
                        {"role": "user", "text": f"Lesson excerpt:\n{context}"}
                    ],
                    transport={"type": "webrtc", "sdp": sdp},
                )
                while True:
                    event = await thread.events.get()
                    if event["method"] == "thread/realtime/closed":
                        closed = True
                        if not connected:
                            raise CodexError("Live voice could not start.")
                        return
                    frame = self.frame(event)
                    if frame:
                        if frame["type"] == "answer":
                            connected = True
                        if connected:
                            deadline.reschedule(
                                asyncio.get_running_loop().time() + IDLE_SECONDS
                            )
                        await send(frame)
        finally:
            if thread:
                await self.close(thread, closed)
            await self.client.stop_if_unused()

    def frame(self, event: Message) -> Message | None:
        method, params = event["method"], event["params"]
        if method == "verstehen/stopped":
            raise CodexStopped
        if method in ("thread/realtime/error", "error"):
            raise CodexError("Live voice stopped.")
        if method == "thread/realtime/sdp":
            return {"type": "answer", "sdp": params["sdp"]}
        role = params.get("role")
        if role not in ("user", "assistant"):
            return None
        if method == "thread/realtime/transcript/delta":
            return {"type": "delta", "role": role, "delta": params["delta"]}
        if method == "thread/realtime/transcript/done" and params["text"].strip():
            self.turns.append((role, params["text"]))
            return {"type": "transcript", "role": role, "text": params["text"]}
        return None

    async def close(self, thread: CodexThread, closed: bool) -> None:
        try:
            if not closed:
                with suppress(CodexError, TimeoutError):
                    async with asyncio.timeout(2):
                        await thread.request("thread/realtime/stop")
                        while True:
                            event = await thread.events.get()
                            if event["method"] == "thread/realtime/closed":
                                break
                            self.frame(event)
            with suppress(CodexError, TimeoutError):
                async with asyncio.timeout(2):
                    if thread.active_turn:
                        with suppress(CodexError):
                            await thread.interrupt(thread.active_turn)
                    await thread.unsubscribe()
        finally:
            thread.forget()
