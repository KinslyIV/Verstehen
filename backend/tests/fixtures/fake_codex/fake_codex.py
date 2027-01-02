#!/usr/bin/env python3
"""A scripted stand-in for `codex`: `--version`, `debug models`, and `app-server` over JSON-RPC.
Each simulated model request takes the first matching reply from the script file and is logged."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import sys
import uuid
from pathlib import Path

LINE_LIMIT = 64 * 1024 * 1024
EFFORTS = ["low", "medium", "high", "xhigh", "max", "ultra"]
USAGE = {
    "inputTokens": 100,
    "cachedInputTokens": 60,
    "cacheWriteInputTokens": 0,
    "outputTokens": 20,
    "reasoningOutputTokens": 5,
    "totalTokens": 120,
}


def fake_model(slug: str, name: str, **fields: object) -> dict:
    return {
        "slug": slug,
        "display_name": name,
        "visibility": "list",
        "context_window": 272_000,
        "max_context_window": 872_000,
        "effective_context_window_percent": 95,
        "input_modalities": ["text", "image"],
        "supported_reasoning_levels": [{"effort": effort} for effort in EFFORTS],
        "default_reasoning_level": "low",
        "tool_mode": "code_mode_only",
        "multi_agent_version": "v2",
        "apply_patch_tool_type": "freeform",
        "experimental_supported_tools": ["clock"],
        "use_responses_lite": True,
        **fields,
    }


MODELS = [
    fake_model("gpt-fake", "GPT Fake"),
    fake_model("gpt-fake-text", "GPT Fake Text", input_modalities=["text"]),
    fake_model("gpt-fake-hidden", "Hidden", visibility="hide"),
]


def parse_options() -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--fake-log", type=Path)
    parser.add_argument("--fake-script", type=Path)
    parser.add_argument("--fake-models", type=Path)
    parser.add_argument("--fake-version", default="0.177.3")
    parser.add_argument("--fake-served-version")
    parser.add_argument("--fake-login", default="pending")
    parser.add_argument("--fake-login-seconds", type=float, default=0.0)
    parser.add_argument("--fake-login-file", type=Path)
    parser.add_argument("--fake-logout-fails", action="store_true")
    parser.add_argument("--fake-no-experimental", action="store_true")
    parser.add_argument("--fake-crash-on-start", action="store_true")
    return parser.parse_known_args()


options, command = parse_options()


def record(event: str, **fields: object) -> None:
    if options.fake_log is not None:
        with options.fake_log.open("a") as stream:
            stream.write(
                json.dumps({"event": event, "pid": os.getpid(), **fields}) + "\n"
            )


def send(message: dict) -> None:
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def take_reply(thread: Thread) -> dict:
    """Remove and return the first scripted reply whose `when` text the request contains."""
    if options.fake_script is None or not options.fake_script.exists():
        return {"text": "Fake Codex reply."}
    replies = json.loads(options.fake_script.read_text())
    request = thread.instructions + json.dumps(thread.items, ensure_ascii=False)
    for index, reply in enumerate(replies):
        if reply.get("when", "") in request:
            replies.pop(index)
            options.fake_script.write_text(json.dumps(replies))
            return reply
    return {"text": "Fake Codex reply."}


class RpcError(Exception):
    def __init__(self, message: str, code: int = -32600):
        super().__init__(message)
        self.code = code


class Thread:
    """One conversation: what the model would be sent, its running turn, and unanswered calls."""

    def __init__(self, params: dict):
        self.id = str(uuid.uuid4())
        self.instructions = params.get("baseInstructions") or ""
        self.tools = [tool["name"] for tool in params.get("dynamicTools") or []]
        self.config = params.get("config") or {}
        self.model = params.get("model")
        self.effort: str | None = None
        self.items: list[dict] = []
        self.steered: list[dict] = []
        self.answers: dict[str, asyncio.Future] = {}
        self.turn_id: str | None = None
        self.task: asyncio.Task | None = None
        self.voice_updates: list[dict] = []
        self.voice_update_after = ""

    def notify(self, method: str, **params: object) -> None:
        send({"method": method, "params": {"threadId": self.id, **params}})

    def event(self, method: str, **params: object) -> None:
        self.notify(method, turnId=self.turn_id, **params)

    def raw_item(self, item: dict) -> None:
        self.items.append(item)
        self.event("rawResponseItem/completed", item=item)

    def complete(self, status: str, error: dict | None = None) -> None:
        turn_id, self.turn_id = self.turn_id, None
        turn = {"id": turn_id, "status": status, "error": error, "items": []}
        self.notify("turn/completed", turn=turn)


def user_message(items: list[dict]) -> dict:
    content = [
        {"type": "input_text", "text": item["text"]}
        if item["type"] == "text"
        else {"type": "input_image", "image_url": item["url"]}
        for item in items
    ]
    return {"type": "message", "role": "user", "content": content}


def tool_output(call_id: str, result: dict) -> dict:
    output = [
        {"type": "input_text", "text": item["text"]}
        if item["type"] == "inputText"
        else {"type": "input_image", "image_url": item["imageUrl"]}
        for item in result["contentItems"]
    ]
    return {"type": "function_call_output", "call_id": call_id, "output": output}


class Server:
    def __init__(self) -> None:
        self.threads: dict[str, Thread] = {}
        self.calls: dict[int, asyncio.Future] = {}
        self.last_call = 0
        self.experimental = False
        self.logins: dict[str, asyncio.TimerHandle] = {}
        self.account_file = Path(os.environ["CODEX_HOME"]) / "auth.json"

    async def serve(self) -> None:
        reader = asyncio.StreamReader(limit=LINE_LIMIT)
        await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(reader), sys.stdin
        )
        while line := await reader.readline():
            message = json.loads(line)
            if "method" not in message:
                self.answered(message)
            elif "id" in message:
                self.respond(message)

    def answered(self, message: dict) -> None:
        record("client_reply", reply=message)
        waiting = self.calls.pop(message["id"], None)
        if waiting is not None and not waiting.done():
            waiting.set_result(message)

    def respond(self, message: dict) -> None:
        method, params = message["method"], message.get("params") or {}
        record("request", method=method, params=params)
        try:
            handler = getattr(self, method.replace("/", "_"), None)
            if handler is None:
                raise RpcError(f"unknown method {method}", -32601)
            result, after = handler(params)
        except RpcError as error:
            send(
                {
                    "id": message["id"],
                    "error": {"code": error.code, "message": str(error)},
                }
            )
            return
        send({"id": message["id"], "result": result})
        if after is not None:
            after()

    def thread(self, params: dict) -> Thread:
        thread = self.threads.get(params["threadId"])
        if thread is None:
            raise RpcError("thread not found")
        return thread

    def initialize(self, params: dict):
        self.experimental = (
            params["capabilities"].get("experimentalApi") is True
            and not options.fake_no_experimental
        )
        version = options.fake_served_version or options.fake_version
        return {"userAgent": f"verstehen/{version} (Fake OS) fake"}, None

    def account(self) -> dict | None:
        if self.account_file.exists():
            return json.loads(self.account_file.read_text())
        return None

    def account_read(self, params: dict):
        return {"account": self.account(), "requiresOpenaiAuth": True}, None

    def account_login_start(self, params: dict):
        login_id = str(uuid.uuid4())

        def finish() -> None:
            self.logins.pop(login_id, None)
            success = options.fake_login == "ok"
            if success:
                account = {"type": "chatgpt", "email": None, "planType": "plus"}
                self.account_file.write_text(json.dumps(account))
            self.login_completed(login_id, None if success else "Sign-in was refused.")

        def wait_for_file() -> None:
            """Finish once a test creates the login file, however long the test takes."""
            if options.fake_login_file.exists():
                finish()
                return
            self.logins[login_id] = asyncio.get_running_loop().call_later(
                0.1, wait_for_file
            )

        def wait() -> None:
            """Finish after the scripted time; a "pending" login only ends by being cancelled."""
            if options.fake_login_file is not None:
                wait_for_file()
                return
            never = options.fake_login == "pending"
            seconds = 86_400 if never else options.fake_login_seconds
            self.logins[login_id] = asyncio.get_running_loop().call_later(
                seconds, finish
            )

        return {
            "type": "chatgptDeviceCode",
            "loginId": login_id,
            "userCode": "FAKE-CODE",
            "verificationUrl": "https://auth.openai.com/codex/device",
        }, wait

    def login_completed(self, login_id: str, error: str | None) -> None:
        params = {"loginId": login_id, "success": error is None, "error": error}
        send({"method": "account/login/completed", "params": params})

    def account_login_cancel(self, params: dict):
        login_id = params["loginId"]
        login = self.logins.pop(login_id, None)
        if login is None:
            return {"status": "notFound"}, None
        login.cancel()
        return {"status": "canceled"}, lambda: self.login_completed(
            login_id, "Login was cancelled."
        )

    def account_logout(self, params: dict):
        if options.fake_logout_fails:
            raise RpcError("logout failed")
        self.account_file.unlink(missing_ok=True)
        return {}, None

    def model_list(self, params: dict):
        models = [
            {
                "id": model["slug"],
                "model": model["slug"],
                "displayName": model.get("display_name", model["slug"]),
            }
            for model in model_catalog()
            if model["visibility"] == "list"
        ]
        return {"data": models, "nextCursor": None}, None

    def thread_start(self, params: dict):
        if not self.experimental:
            raise RpcError("dynamicTools requires experimentalApi capability")
        thread = Thread(params)
        self.threads[thread.id] = thread
        return {"thread": {"id": thread.id}}, lambda: thread.notify(
            "thread/started", thread={"id": thread.id}
        )

    def thread_inject_items(self, params: dict):
        thread = self.thread(params)
        thread.items.extend(params["items"])

        def echo() -> None:
            for item in params["items"]:
                thread.notify(
                    "rawResponseItem/completed", turnId="auto-compact-0", item=item
                )

        return {}, echo

    def thread_realtime_start(self, params: dict):
        thread = self.thread(params)
        reply = take_reply(thread)
        thread.voice_updates = list(reply.get("voice_updates", []))
        thread.voice_update_after = reply.get("voice_update_after", "")

        def speak() -> None:
            thread.notify("thread/realtime/sdp", sdp="test answer")
            for event in reply.get("voice", []):
                thread.notify("thread/realtime/" + event["method"], **event["params"])

        return {}, speak

    def thread_realtime_appendText(self, params: dict):
        thread = self.thread(params)
        if thread.voice_update_after not in params["text"]:
            return {}, None
        events, thread.voice_updates = thread.voice_updates, []

        def emit_updates():
            for event in events:
                thread.notify("thread/realtime/" + event["method"], **event["params"])

        return {}, emit_updates

    def thread_realtime_appendSpeech(self, params: dict):
        thread = self.thread(params)
        return {}, lambda: thread.notify(
            "thread/realtime/transcript/done",
            role="assistant",
            text="Side Chat has answered.",
        )

    def thread_realtime_stop(self, params: dict):
        thread = self.thread(params)
        return {}, lambda: thread.notify("thread/realtime/closed", reason=None)

    def thread_unsubscribe(self, params: dict):
        self.thread(params)
        del self.threads[params["threadId"]]
        return {"status": "unsubscribed"}, None

    def turn_start(self, params: dict):
        thread = self.thread(params)
        if thread.turn_id is not None:
            raise RpcError("a turn is already running")
        thread.turn_id = turn_id = str(uuid.uuid4())
        thread.model = params.get("model") or thread.model
        thread.effort = params.get("effort")
        thread.steered = [user_message(params["input"])] if params["input"] else []

        def start() -> None:
            thread.notify("turn/started", turn={"id": turn_id, "status": "inProgress"})
            thread.task = asyncio.create_task(self.run_turn(thread))

        return {"turn": {"id": turn_id, "status": "inProgress"}}, start

    def turn_steer(self, params: dict):
        thread = self.thread(params)
        if not params["input"]:
            raise RpcError("input must not be empty")
        if params["expectedTurnId"] != thread.turn_id:
            raise RpcError("no active turn to steer")
        thread.steered.append(user_message(params["input"]))
        return {"turnId": thread.turn_id}, None

    def turn_interrupt(self, params: dict):
        thread = self.thread(params)
        if params["turnId"] != thread.turn_id or thread.task is None:
            raise RpcError("no active turn to interrupt")
        thread.task.cancel()
        return {}, lambda: thread.complete("interrupted")

    async def run_turn(self, thread: Thread) -> None:
        """Ask the scripted model until a reply makes no calls, as Codex's own loop does."""
        try:
            while True:
                for item in thread.steered:
                    thread.raw_item(item)
                    thread.event("item/started", item={"type": "userMessage"})
                thread.steered = []
                record(
                    "model_request",
                    thread=thread.id,
                    model=thread.model,
                    effort=thread.effort,
                    instructions=thread.instructions,
                    tools=thread.tools,
                    web_search=thread.config.get("web_search"),
                    items=thread.items,
                )
                reply = take_reply(thread)
                calls = await self.play(thread, reply)
                if calls is None:
                    return
                if not reply.get("calls") and not thread.steered:
                    thread.complete("completed")
                    return
                results = await asyncio.gather(*calls.values())
                for call_id, result in zip(calls, results):
                    thread.raw_item(tool_output(call_id, result["result"]))
        except Exception as error:
            record("fake_failure", error=repr(error))
            raise

    async def play(
        self, thread: Thread, reply: dict
    ) -> dict[str, asyncio.Future] | None:
        """Send one model reply's events; None when it ended the turn itself."""
        if reply.get("hang"):
            await asyncio.Event().wait()
        if reply.get("delay"):
            await asyncio.sleep(reply["delay"])
        if item_type := reply.get("item"):
            thread.event("item/started", item={"type": item_type, "id": "item"})
        if method := reply.get("request"):
            await self.ask(thread, method, {"itemId": "item"})
        if dropped := reply.get("dropped"):
            self.stream_text(thread, dropped, "msg_dropped")
        if "dropped" in reply or reply.get("retry"):
            error = {"message": "Reconnecting... 1/5", "codexErrorInfo": "other"}
            thread.event("error", error=error, willRetry=True)
        if error := reply.get("error"):
            thread.event("error", error=error, willRetry=False)
            thread.complete("failed", error)
            return None
        self.think(thread, reply)
        self.say(thread, reply)
        if reply.get("crash"):
            os._exit(1)
        for item in reply.get("raw_items", []):
            thread.raw_item(item)
        calls = reply.get("calls", [])
        for call in calls:
            item = {
                "type": "function_call",
                "call_id": call["id"],
                "name": call["name"],
                "arguments": json.dumps(call.get("args", {})),
                "namespace": call.get("namespace"),
            }
            if not reply.get("omit_raw"):
                thread.raw_item(item)
        if not reply.get("omit_raw"):
            usage = {**USAGE, **reply.get("usage", {})}
            thread.event(
                "rawResponse/completed", responseId=str(uuid.uuid4()), usage=usage
            )
        return {
            call["id"]: self.request_tool(thread, call)
            for call in calls
            if call.get("namespace") is None
        }

    def request_tool(self, thread: Thread, call: dict) -> asyncio.Future:
        fields = {"tool": call["name"], "arguments": call.get("args", {})}
        thread.event("item/started", item={"type": "dynamicToolCall", "id": call["id"]})
        return self.ask(
            thread,
            "item/tool/call",
            {"callId": call["id"], "namespace": None, **fields},
        )

    def ask(self, thread: Thread, method: str, params: dict) -> asyncio.Future:
        self.last_call += 1
        waiting = asyncio.get_running_loop().create_future()
        self.calls[self.last_call] = waiting
        fields = {"threadId": thread.id, "turnId": thread.turn_id, **params}
        send({"method": method, "id": self.last_call, "params": fields})
        return waiting

    def stream_text(self, thread: Thread, text: str, item_id: str) -> None:
        thread.event("item/started", item={"type": "agentMessage", "id": item_id})
        for index, word in enumerate(text.split(" ")):
            delta = f" {word}" if index else word
            thread.event("item/agentMessage/delta", itemId=item_id, delta=delta)

    def think(self, thread: Thread, reply: dict) -> None:
        if "thinking" not in reply:
            return
        item_id = f"rs_{uuid.uuid4()}"
        sections = reply["thinking"]
        thread.event("item/started", item={"type": "reasoning", "id": item_id})
        for index, section in enumerate(sections):
            thread.event(
                "item/reasoning/summaryTextDelta",
                itemId=item_id,
                summaryIndex=index,
                delta=section,
            )
        thread.raw_item(
            {
                "type": "reasoning",
                "id": item_id,
                "summary": [
                    {"type": "summary_text", "text": text} for text in sections
                ],
                "encrypted_content": reply.get("signature", f"enc-{item_id}"),
            }
        )

    def say(self, thread: Thread, reply: dict) -> None:
        if not (text := reply.get("text")):
            return
        item_id = f"msg_{uuid.uuid4()}"
        self.stream_text(thread, text, item_id)
        if not reply.get("omit_raw"):
            content = [{"type": "output_text", "text": text}]
            thread.raw_item(
                {
                    "type": "message",
                    "id": item_id,
                    "role": "assistant",
                    "content": content,
                }
            )


def model_catalog() -> list[dict]:
    if options.fake_models is not None:
        return json.loads(options.fake_models.read_text())
    return MODELS


def main() -> None:
    record("start", command=command, codex_home=os.environ.get("CODEX_HOME"))
    if command == ["--version"]:
        print(f"codex-cli {options.fake_version}")
    elif command == ["debug", "models"]:
        print(json.dumps({"models": model_catalog()}))
    elif command[:1] == ["app-server"]:
        if options.fake_crash_on_start:
            sys.exit(1)
        with contextlib.suppress(KeyboardInterrupt):
            asyncio.run(Server().serve())
    else:
        sys.exit(f"unsupported command: {command}")


if __name__ == "__main__":
    main()
