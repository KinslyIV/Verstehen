"""A second subscriber to one turn's events, to time when the backend sends a piece of text."""

import http.client
import json
import threading
import time
from collections.abc import Iterator

from bench.page import StepFailed

TIMEOUT_SECONDS = 60


class TurnWatch:
    """Listens for the turn to start, then reads its stream until `marker` arrives.
    The page is not involved, so its own delays do not move the recorded time.
    """

    def __init__(self, port: int, cookie: str, session_id: str, marker: str) -> None:
        self.port = port
        self.cookie = cookie
        self.session_id = session_id
        self.marker = marker
        self.found: float | None = None
        self.error: str | None = None
        self.subscribed = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "TurnWatch":
        self.thread.start()
        if not self.subscribed.wait(TIMEOUT_SECONDS):
            raise StepFailed(f"could not subscribe to the backend: {self.error}")
        return self

    def __exit__(self, *_: object) -> None:
        self.thread.join(1)

    def sent_at(self) -> float:
        """This process's wall clock when the text arrived."""
        self.thread.join(TIMEOUT_SECONDS)
        if self.found is None:
            raise StepFailed(f"the backend never sent {self.marker}: {self.error}")
        return self.found

    def _lines(self, path: str) -> Iterator[str]:
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=TIMEOUT_SECONDS
        )
        try:
            connection.request("GET", path, headers={"Cookie": self.cookie})
            response = connection.getresponse()
            if response.status != 200:
                raise OSError(f"GET {path.split('/')[2]} answered {response.status}")
            for raw in response:
                yield raw.decode().rstrip("\r\n")
        finally:
            connection.close()

    def _run(self) -> None:
        try:
            event = None
            for line in self._lines("/api/events"):
                self.subscribed.set()
                if line.startswith("event: "):
                    event = line.removeprefix("event: ")
                elif line.startswith("data: ") and event == "turn-started":
                    if json.loads(line[6:]).get("session_id") == self.session_id:
                        break
            stream = f"/api/sessions/{self.session_id}/stream"
            for line in self._lines(stream):
                if line.startswith("data: ") and self.marker in line:
                    self.found = time.time()
                    return
            self.error = "the turn's stream ended without it"
        except (OSError, http.client.HTTPException, ValueError) as error:
            self.error = str(error)
