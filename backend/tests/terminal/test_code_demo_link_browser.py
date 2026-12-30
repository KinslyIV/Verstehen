import json
from html import escape

import pytest
from playwright.sync_api import Route, sync_playwright

from verstehen.api.code_demos import (
    LINK_PAGE_POLICY,
    link_headers,
    link_page,
)
from verstehen.jobs.workers.headless import SANDBOXED_FRAME_ARGS

pytestmark = pytest.mark.slow

ORIGIN = "http://127.0.0.1:8765"
TOKEN = "SECRETLINKTOKEN_" + "a1B2c3D4" * 5
SPY = """<!doctype html><pre id="out">waiting</pre><script>
const info = {
  href: location.href,
  url: document.URL,
  base: document.baseURI,
  referrer: document.referrer,
  ancestors: Array.from(location.ancestorOrigins || []),
  entries: performance.getEntries().map((entry) => entry.name),
  name: window.name,
};
try { info.parent = parent.location.href } catch (error) { info.parent = 'blocked' }
const done = (outcome) => {
  info.appOrigin = outcome;
  document.getElementById('out').textContent = JSON.stringify(info);
};
fetch(info.ancestors[0] + '/api/health').then(() => done('reached'), () => done('blocked'));
</script>"""


def reported_by_the_demo(wrapper: str) -> tuple[str, dict]:
    """Open `wrapper` as the link page in Chromium and read what the demo found out about itself."""

    def serve(route: Route) -> None:
        path = route.request.url.removeprefix(ORIGIN)
        if path == f"/demos/{TOKEN}":
            route.fulfill(
                body=wrapper,
                content_type="text/html; charset=utf-8",
                headers={**link_headers(), "Content-Security-Policy": LINK_PAGE_POLICY},
            )
        elif path == f"/demos/{TOKEN}/hold":
            route.fulfill(body="", content_type="text/plain")
        elif path == "/api/health":
            route.fulfill(body="{}", content_type="application/json")
        else:
            route.abort()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=playwright.chromium.executable_path,
            args=SANDBOXED_FRAME_ARGS,
        )
        page = browser.new_page()
        page.route(f"{ORIGIN}/**", serve)
        page.goto(f"{ORIGIN}/demos/{TOKEN}")
        out = page.frame_locator("iframe").locator("#out")
        text = ""
        for _ in range(100):
            text = out.text_content() or ""
            if text.startswith("{"):
                break
            page.wait_for_timeout(50)
        browser.close()
    return text, json.loads(text)


def test_a_demo_in_the_link_page_cannot_read_its_own_link_token_or_reach_the_app():
    text, info = reported_by_the_demo(link_page("Spy", SPY))

    assert TOKEN not in text
    assert info["href"].startswith("blob:") and info["url"] == info["href"]
    assert info["base"] == info["href"]
    assert info["referrer"] == ""
    assert info["parent"] == "blocked"
    assert info["ancestors"] == [ORIGIN]
    assert all("SECRET" not in name for name in info["entries"])
    assert info["appOrigin"] == "blocked"


def test_the_same_check_finds_the_token_when_the_frame_is_a_srcdoc_of_the_page():
    wrapper = (
        "<!doctype html><title>x</title>"
        f'<iframe sandbox="allow-scripts" srcdoc="{escape(SPY)}"></iframe>'
    )

    text, info = reported_by_the_demo(wrapper)

    assert TOKEN in info["base"] and TOKEN in text
