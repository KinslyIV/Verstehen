import re
from typing import Literal

PRIVATE_PLUGIN_PAGE = r"http://127\.0\.0\.2:[1-9][0-9]{0,4}/n/[0-9a-f]{64}/"
ALLOWED_EXTERNAL_URL = re.compile(
    rf"https://auth\.openai\.com/.*|https://code\.claude\.com/docs/en/setup|{PRIVATE_PLUGIN_PAGE}"
)
BLANK_PAGES = ("about:blank", "about:srcdoc")

Navigation = Literal["load", "open-externally", "block"]


def navigation_for(url: str, origin: str | None, *, is_main_frame: bool) -> Navigation:
    """Decide what the window does with a navigation: stay on the app, open a link, or refuse."""
    if not is_main_frame or url in BLANK_PAGES:
        return "load"
    if origin is not None and (url == origin or url.startswith(f"{origin}/")):
        return "load"
    if ALLOWED_EXTERNAL_URL.fullmatch(url):
        return "open-externally"
    return "block"
