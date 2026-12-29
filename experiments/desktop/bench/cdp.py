"""A minimal Chrome DevTools Protocol client; only the domains we call are ever enabled."""

import json
import time
import urllib.request
from collections.abc import Callable

from websockets.sync.client import ClientConnection, connect


class CDPError(Exception):
    pass


def http_json(port: int, path: str) -> object:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}/json/{path}", timeout=2) as response:
        return json.load(response)


class CDP:
    """One websocket to a page or browser target; events are delivered while calls wait."""

    def __init__(self, url: str) -> None:
        self.socket: ClientConnection = connect(url, max_size=None, compression=None)
        self.handlers: dict[str, Callable[[dict], None]] = {}
        self._id = 0

    def call(
        self,
        method: str,
        params: dict | None = None,
        timeout: float = 30,
        session: str | None = None,
    ) -> dict:
        self._id += 1
        message = {"id": self._id, "method": method, "params": params or {}}
        if session:
            message["sessionId"] = session
        self.socket.send(json.dumps(message))
        deadline = time.monotonic() + timeout
        while True:
            reply = self._receive(deadline, method)
            if reply.get("id") != self._id:
                continue
            if "error" in reply:
                raise CDPError(f"{method}: {reply['error'].get('message')}")
            return reply.get("result", {})

    def wait_event(self, method: str, timeout: float = 30) -> None:
        deadline = time.monotonic() + timeout
        while self._receive(deadline, method).get("method") != method:
            pass

    def _receive(self, deadline: float, waiting_for: str) -> dict:
        timed_out = CDPError(f"Timed out waiting for {waiting_for}")
        if time.monotonic() > deadline:
            raise timed_out
        try:
            raw = self.socket.recv(timeout=max(0, deadline - time.monotonic()))
        except TimeoutError:
            raise timed_out from None
        message = json.loads(raw)
        if handler := self.handlers.get(message.get("method", "")):
            handler(message.get("params", {}))
        return message

    def close(self) -> None:
        self.socket.close()
