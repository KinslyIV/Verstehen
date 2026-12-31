"""Scripted OpenAI-compatible test endpoint. Run with a JSON fixture to print and serve its URL."""

import json
import sys
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


@dataclass
class Fake:
    """What the endpoint answers; change the fields between requests."""

    models: object = field(default_factory=lambda: {"data": [{"id": "small"}]})
    replies: list[dict] = field(default_factory=list)
    codex_models: dict | None = None
    models_status: int = 200
    chat_status: int = 200
    error_message: str = "Scripted failure"
    models_delay: float = 0
    key: str | None = None
    requests: list[dict] = field(default_factory=list)
    base_url: str = ""

    def chats(self) -> list[dict]:
        return [r["body"] for r in self.requests if r["body"] is not None]

    def reply(self, body: dict) -> dict:
        """The first script entry whose `when` is in the request and fits its last message."""
        text = json.dumps(body["messages"])
        after_tool = body["messages"][-1]["role"] == "tool"
        for entry in self.replies:
            if entry.get("when", "") in text and entry.get("after_tool") in (
                None,
                after_tool,
            ):
                return entry
        return {"text": "Scripted reply."}


def tool_calls(reply: dict) -> list[dict]:
    return [
        {
            "index": index,
            "id": call["id"],
            "type": "function",
            "function": {
                "name": call["name"],
                "arguments": json.dumps(call["args"]),
            },
        }
        for index, call in enumerate(reply.get("calls", []))
    ]


class Handler(BaseHTTPRequestHandler):
    fake: Fake

    def log_message(self, format, *args):
        pass

    def record(self, body: dict | None) -> None:
        self.fake.requests.append(
            {"path": self.path, "headers": dict(self.headers), "body": body}
        )

    def send(self, status: int, content: bytes, content_type: str, **headers) -> None:
        self.send_response(status)
        self.send_header("content-type", content_type)
        self.send_header("content-length", str(len(content)))
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(content)
        except BrokenPipeError, ConnectionResetError:
            pass

    def refused(self, status: int) -> bool:
        if (
            self.fake.key
            and self.headers.get("authorization") != f"Bearer {self.fake.key}"
        ):
            status = 401
        if status == 200:
            return False
        headers = {"location": "/elsewhere"} if 300 <= status < 400 else {}
        error = {"error": {"message": self.fake.error_message, "code": None}}
        self.send(status, json.dumps(error).encode(), "application/json", **headers)
        return True

    def do_GET(self):
        self.record(None)
        time.sleep(self.fake.models_delay)
        path, _, query = self.path.partition("?")
        if path != "/v1/models" or (query and self.fake.codex_models is None):
            self.send(404, b"{}", "application/json")
        elif not self.refused(self.fake.models_status):
            models = self.fake.codex_models if query else self.fake.models
            content = (
                models if isinstance(models, bytes) else json.dumps(models).encode()
            )
            self.send(200, content, "application/json")

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.record(body)
        if self.refused(self.fake.chat_status):
            return
        reply = self.fake.reply(body)
        time.sleep(reply.get("delay", 0))
        calls = tool_calls(reply)
        finish = "tool_calls" if calls else "stop"
        usage = {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19}
        head = {"id": "chatcmpl-fake", "created": 0, "model": body["model"]}
        if not body.get("stream"):
            message = {"role": "assistant", "content": reply.get("text")}
            if calls:
                message["tool_calls"] = calls
            if "thinking" in reply:
                message["reasoning_content"] = reply["thinking"]
            choice = {"index": 0, "message": message, "finish_reason": finish}
            result = head | {"object": "chat.completion", "choices": [choice]}
            self.send(
                200,
                json.dumps(result | {"usage": usage}).encode(),
                "application/json",
            )
            return
        deltas: list[dict[str, Any]] = [{"role": "assistant"}]
        if "thinking" in reply:
            deltas.append({"reasoning_content": reply["thinking"]})
        if "text" in reply:
            text = reply["text"]
            deltas += [
                {"content": text[: len(text) // 2]},
                {"content": text[len(text) // 2 :]},
            ]
        if calls:
            deltas.append({"tool_calls": calls})
        chunks: list[dict[str, Any]] = [
            {"choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
            for delta in deltas
        ]
        chunks.append({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
        chunks.append({"choices": [], "usage": usage})
        events = [
            f"data: {json.dumps(head | {'object': 'chat.completion.chunk'} | chunk)}\n\n"
            for chunk in chunks
        ]
        self.send(
            200,
            "".join([*events, "data: [DONE]\n\n"]).encode(),
            "text/event-stream",
        )


def serve(fake: Fake) -> ThreadingHTTPServer:
    """Start on a free port in a thread; the caller shuts the server down."""
    handler = type("BoundHandler", (Handler,), {"fake": fake})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    fake.base_url = f"http://127.0.0.1:{server.server_address[1]}/v1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


if __name__ == "__main__":
    fake = Fake(**json.loads(Path(sys.argv[1]).read_text()))
    serve(fake)
    print(fake.base_url, flush=True)
    threading.Event().wait()
