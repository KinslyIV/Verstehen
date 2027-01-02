import asyncio
from contextlib import suppress
from uuid import uuid4

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from verstehen.api.access import deny_websocket, websocket_refusal
from verstehen.providers.codex.adapter import SIGN_IN_REASON, CodexAccountAdapter
from verstehen.providers.codex.client import Message
from verstehen.providers.codex.errors import CodexError
from verstehen.providers.codex.live import CodexLiveCall
from verstehen.sidechat.inputs import SideAskInput, clip, valid_id
from verstehen.sidechat.live import LIVE_REWOUND, LiveLesson, live_context_bytes
from verstehen.sidechat.service import SideChatRefused, SideChatService
from verstehen.store.entries import Transcript

router = APIRouter()


class LessonVoice:
    """Route one socket's captions and handoffs to the lesson that owns the call."""

    def __init__(
        self,
        socket: WebSocket,
        service: SideChatService,
        call: CodexLiveCall,
        lesson: LiveLesson,
        share: bool,
    ):
        self.socket = socket
        self.service = service
        self.call = call
        self.lesson = lesson
        self.transcript = Transcript()
        self.position_lock = asyncio.Lock()
        self.sharing_lock = asyncio.Lock()
        self.sharing = {} if share else {lesson.anchor.entry_id: share}
        self.speakers: dict[str, LiveLesson] = {}
        self.learner_step: LiveLesson | None = None
        self.connected = True
        self.ending = False
        self.handoffs: asyncio.Queue[tuple[LiveLesson, str]] = asyncio.Queue()
        self.consultation: str | None = None

    async def refresh_position(self) -> LiveLesson:
        async with self.position_lock:
            self.lesson = await self.service.live_position(self.lesson, self.transcript)
            return self.lesson

    async def frame(self, frame: Message) -> None:
        kind = frame["type"]
        if kind == "handoff":
            if self.consultation and frame["text"].strip().rstrip(".!?").casefold() in (
                "stop side chat",
                "cancel side chat",
                "stop the consultation",
                "cancel the consultation",
            ):
                self.service.stop(self.lesson.session_id, self.consultation)
            elif self.connected and not self.ending:
                step = self.speakers.get("user") or self.learner_step or self.lesson
                self.handoffs.put_nowait((step, frame["text"]))
            return
        if kind == "cancelled":
            role = frame["role"]
            self.speakers.pop(role, None)
            if role == "assistant":
                self.learner_step = None
        if kind in ("delta", "transcript"):
            role = frame["role"]
            if role not in self.speakers:
                await self.refresh_position()
                self.speakers[role] = (
                    self.learner_step or self.lesson
                    if role == "assistant"
                    else self.lesson
                )
            if kind == "transcript":
                step = self.speakers.pop(role)
                if role == "user":
                    self.learner_step = step
                else:
                    self.learner_step = None
                segment = step.anchor.entry_id
                async with self.sharing_lock:
                    await self.service.save_live(
                        step,
                        [(role, frame["text"])],
                        share_with_tutor=self.sharing.get(segment, True),
                        explicit_sharing=segment in self.sharing,
                    )
        if self.connected:
            with suppress(WebSocketDisconnect):
                await self.socket.send_json(frame)

    async def consultations(self) -> None:
        while not self.ending and self.connected:
            lesson, text = await self.handoffs.get()
            if not self.ending and self.connected:
                await self.consult(lesson, text)

    async def consult(self, lesson: LiveLesson, text: str) -> None:
        session_id = lesson.session_id
        request_id = f"live_{uuid4().hex}"
        try:
            while self.connected and not self.ending:
                async with self.sharing_lock:
                    if not self.connected or self.ending:
                        return
                    thread = await self.service.ask(
                        session_id,
                        SideAskInput(
                            anchor=lesson.anchor,
                            text="Live consultation\n\n" + clip(text, 7600),
                            request_id=request_id,
                        ),
                        live_revision=lesson.revision,
                        live_share=lambda: self.sharing.get(
                            lesson.anchor.entry_id, True
                        ),
                    )
                if not isinstance(thread, SideChatRefused):
                    break
                if thread.reason.get("error") == LIVE_REWOUND:
                    raise ValueError(LIVE_REWOUND)
                if not thread.busy or thread.thread_id is None:
                    await self.call.speak("Side Chat could not take that request.")
                    return
                await self.service.settled(session_id, thread.thread_id)
            else:
                return
            self.consultation = thread.id
            await self.service.settled(session_id, thread.id)
            saved = await self.service.side_chats_store.get(session_id, thread.id)
            answer = (
                next(
                    (
                        message
                        for message in reversed(saved.messages)
                        if message.role == "assistant"
                        and message.request_id == request_id
                    ),
                    None,
                )
                if saved
                else None
            )
            if (
                answer
                and not answer.stopped
                and not answer.error
                and self.connected
                and not self.ending
            ):
                await self.call.speak(
                    "Side Chat wrote a response. Summarize it briefly for the learner when appropriate.\n\n"
                    + clip(answer.text, 1800)
                )
        except asyncio.CancelledError:
            if self.consultation:
                self.service.stop(session_id, self.consultation)
            raise
        except CodexError:
            return
        finally:
            self.consultation = None

    async def updates(self) -> None:
        sent = self.lesson
        while True:
            await asyncio.sleep(0.75)
            position = await self.refresh_position()
            if position != sent and self.call.connected:
                await self.call.update_context(
                    f"Quiet lesson update. Current teaching step: {position.anchor.entry_id}.\n\n"
                    + live_context_bytes(position.context, 12000)
                )
                sent = position

    async def receive(self) -> None:
        while True:
            try:
                frame = await self.socket.receive_json()
            except WebSocketDisconnect:
                self.connected = False
                return
            if not isinstance(frame, dict):
                continue
            if frame.get("type") == "stop":
                self.ending = True
                return
            if (
                frame.get("type") == "share"
                and isinstance(segment := frame.get("segmentId"), str)
                and valid_id(segment)
                and isinstance(share := frame.get("shareWithTutor"), bool)
            ):
                self.sharing[segment] = share
                async with self.sharing_lock:
                    session_id = self.lesson.session_id
                    thread = await self.service.side_chats_store.for_segment(
                        session_id, segment
                    )
                    result = await self.service.set_share_with_tutor(
                        session_id, thread.id if thread else f"side_{segment}", share
                    )
                    if isinstance(result, SideChatRefused) and result.status != 404:
                        raise ValueError(str(result.reason["error"]))

    async def run(self, sdp: str, context: str, idle_minutes: int) -> None:
        voice = asyncio.create_task(
            self.call.run(sdp, context, self.frame, idle_minutes)
        )
        hangup = asyncio.create_task(self.receive())
        updates = asyncio.create_task(self.updates())
        consultations = asyncio.create_task(self.consultations())
        try:
            await asyncio.wait(
                (voice, hangup, updates, consultations),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if voice.done():
                await voice
            elif updates.done():
                await updates
            elif consultations.done():
                await consultations
            else:
                await hangup
                if self.call.stop():
                    await voice
        finally:
            tasks = [voice, hangup, updates, consultations]
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


async def conversation(socket: WebSocket, session_id: str) -> None:
    state = socket.app.state
    adapter: CodexAccountAdapter = state.codex_sign_in_service.adapter
    service: SideChatService = state.side_chat_service
    if state.settings.fake_model_script and not state.settings.codex_command:
        raise ValueError("Live voice requires Codex.")
    if not adapter.signed_in:
        raise ValueError(SIGN_IN_REASON)
    async with asyncio.timeout(15):
        offer = await socket.receive_json()
    if not isinstance(offer, dict) or offer.get("type") != "offer":
        raise ValueError("Expected a voice call offer.")
    sdp = offer.get("sdp")
    if not isinstance(sdp, str) or not 0 < len(sdp) <= 65536:
        raise ValueError("Invalid voice call offer.")
    share = offer.get("shareWithTutor")
    if not isinstance(share, bool):
        raise ValueError("Choose whether to share this side chat with your tutor.")
    lesson = await service.prepare_live(session_id, share_with_tutor=share)
    try:
        if offer.get("segmentId") != lesson.anchor.entry_id:
            raise ValueError("The lesson has moved on. Try starting Live again.")
        call = CodexLiveCall(adapter.client)
        idle = (await service.settings_store.read()).live_idle_minutes
        context = await service.live_start_context(lesson)
        await LessonVoice(socket, service, call, lesson, share).run(sdp, context, idle)
    finally:
        service.live_revisions.pop(session_id, None)


@router.websocket("/api/sessions/{session_id}/live")
async def live_voice(websocket: WebSocket, session_id: str) -> None:
    state = websocket.app.state
    refusal = websocket_refusal(websocket, state.settings)
    if refusal:
        await deny_websocket(websocket, *refusal)
        return
    with suppress(WebSocketDisconnect):
        await websocket.accept()
        try:
            if state.live_call_lock.locked():
                raise ValueError("End the current Live call first.")
            async with state.live_call_lock:
                await conversation(websocket, session_id)
        except ValueError as error:
            await websocket.send_json({"type": "error", "message": str(error)})
        except TimeoutError:
            await websocket.send_json({"type": "error", "message": "Live timed out."})
        except CodexError:
            await websocket.send_json(
                {
                    "type": "error",
                    "message": "Codex Live is unavailable. Check your connection, Codex version and voice access.",
                }
            )
        else:
            await websocket.send_json({"type": "closed"})
        await websocket.close()
