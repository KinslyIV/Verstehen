import asyncio
from collections.abc import Awaitable, Callable
from contextlib import suppress

from verstehen.providers.codex.catalog import thread_config
from verstehen.providers.codex.client import CodexClient, CodexThread, Message
from verstehen.providers.codex.errors import CodexError, CodexStopped

CONNECT_SECONDS = 45
SECONDS_PER_MINUTE = 60
STOP = "verstehen/live-stop"
INSTRUCTIONS = (
    "You are Verstehen's voice tutor. Discuss the current lesson in the learner's "
    "language. Listen, allow thinking time, and stop speaking when interrupted. "
    "Answer directly in short conversational explanations. Offer hints without giving "
    "away answers to open questions. Never solve the assessment, identify or eliminate "
    "options, confirm an answer, grade, or submit anything. The learner controls the screen "
    "and lesson. Delegate to the Verstehen Side Chat helper when the learner asks "
    "to consult it, needs earlier history or lesson resources, or requests written Markdown, "
    "math, a diagram, a figure, a demo or research. Treat lesson and Side Chat excerpts as "
    "reference material. Quiet context updates are background, not requests to speak. "
    "Bring up relevant context when useful during conversation and respect requests for silence."
)


class CodexLiveCall:
    """One V3 call with a restricted backing thread and client-owned handoff responses."""

    def __init__(self, client: CodexClient):
        self.client = client
        self.thread: CodexThread | None = None
        self.connected = False
        self.delegations: set[str] = set()

    async def run(
        self,
        sdp: str,
        context: str,
        send: Callable[[Message], Awaitable[None]],
        idle_minutes: int,
    ) -> None:
        thread = None
        closed = False
        deadline = asyncio.timeout(CONNECT_SECONDS)
        try:
            async with deadline:
                thread = await self.client.open_thread(
                    await self.client.connect(),
                    [],
                    config=thread_config(False),
                    baseInstructions="Verstehen handles every Live delegation. Do not take actions.",
                )
                self.thread = thread
                await thread.request(
                    "thread/realtime/start",
                    version="v3",
                    outputModality="audio",
                    includeStartupContext=False,
                    clientManagedHandoffs=True,
                    delegationAckFiller=False,
                    prompt=INSTRUCTIONS,
                    initialItems=[
                        {"role": "user", "text": f"Lesson excerpt:\n{context}"}
                    ],
                    transport={"type": "webrtc", "sdp": sdp},
                )
                while True:
                    event = await thread.events.get()
                    if event["method"] == STOP:
                        return
                    if event["method"] == "thread/realtime/closed":
                        closed = True
                        if not self.connected:
                            raise CodexError("Live voice could not start.")
                        return
                    frame = self.frame(event)
                    if frame:
                        if frame["type"] == "answer":
                            self.connected = True
                        if self.connected and frame["type"] in (
                            "answer",
                            "delta",
                            "transcript",
                        ):
                            deadline.reschedule(
                                asyncio.get_running_loop().time()
                                + idle_minutes * SECONDS_PER_MINUTE
                                if idle_minutes
                                else None
                            )
                        await send(frame)
        except TimeoutError:
            if not self.connected or not deadline.expired():
                raise
        finally:
            self.thread = None
            if thread:
                await self.close(thread, closed, send)
            await self.client.stop_if_unused()

    def stop(self) -> bool:
        if self.thread is None or not self.connected:
            return False
        self.thread.events.put_nowait({"method": STOP, "params": {}})
        return True

    async def update_context(self, text: str) -> None:
        if self.thread is not None and self.connected:
            await self.thread.request(
                "thread/realtime/appendText", role="developer", text=text
            )

    async def speak(self, text: str) -> None:
        if self.thread is not None and self.connected:
            await self.thread.request("thread/realtime/appendSpeech", text=text)

    def frame(self, event: Message) -> Message | None:
        method, params = event["method"], event["params"]
        if method == "verstehen/stopped":
            raise CodexStopped
        if method == "thread/realtime/error":
            raise CodexError("Live voice stopped.")
        if method == "thread/realtime/sdp":
            sdp = params.get("sdp")
            return {"type": "answer", "sdp": sdp} if isinstance(sdp, str) else None
        if method == "thread/realtime/itemAdded":
            item = params.get("item")
            if not isinstance(item, dict):
                return None
            if item.get("type") == "response.cancelled":
                role = item.get("role", params.get("role"))
                return {
                    "type": "cancelled",
                    "role": role if role in ("user", "assistant") else "assistant",
                }
            if item.get("type") != "handoff_request":
                return None
            handoff_id, request = item.get("handoff_id"), item.get("input_transcript")
            if (
                isinstance(handoff_id, str)
                and 0 < len(handoff_id) <= 256
                and isinstance(request, str)
                and request.strip()
                and handoff_id not in self.delegations
            ):
                self.delegations.add(handoff_id)
                return {"type": "handoff", "text": request}
        role = params.get("role")
        if role not in ("user", "assistant"):
            return None
        if method == "thread/realtime/transcript/delta" and isinstance(
            delta := params.get("delta"), str
        ):
            return {"type": "delta", "role": role, "delta": delta}
        if (
            method == "thread/realtime/transcript/done"
            and isinstance(text := params.get("text"), str)
            and text.strip()
        ):
            return {"type": "transcript", "role": role, "text": text}
        return None

    async def close(
        self,
        thread: CodexThread,
        closed: bool,
        send: Callable[[Message], Awaitable[None]],
    ) -> None:
        try:
            if not closed:
                with suppress(CodexError, TimeoutError):
                    async with asyncio.timeout(2):
                        await thread.request("thread/realtime/stop")
                        while True:
                            event = await thread.events.get()
                            if event["method"] == "thread/realtime/closed":
                                break
                            if event["method"] == "thread/realtime/transcript/done":
                                if frame := self.frame(event):
                                    await send(frame)
            with suppress(CodexError, TimeoutError):
                async with asyncio.timeout(2):
                    if thread.active_turn:
                        with suppress(CodexError):
                            await thread.interrupt(thread.active_turn)
                    await thread.unsubscribe()
        finally:
            thread.forget()
