import time
from collections.abc import Callable

UPLOAD_PIN_SECONDS = 24 * 60 * 60


class UploadPins:
    """Hashes uploaded recently enough that an unsent draft may still use them; deletion keeps them."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self._expires: dict[str, float] = {}

    def pin(self, sha256: str) -> None:
        self._expires[sha256] = self.clock() + UPLOAD_PIN_SECONDS

    def live_hashes(self) -> set[str]:
        now = self.clock()
        self._expires = {h: until for h, until in self._expires.items() if until > now}
        return set(self._expires)
