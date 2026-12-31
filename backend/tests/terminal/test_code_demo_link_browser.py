import json
from collections.abc import Callable
from html import escape

import pytest
from playwright.sync_api import Page, Route, expect, sync_playwright

from verstehen.api import code_demos
from verstehen.api.code_demos import (
    LINK_PAGE_POLICY,
    link_headers,
    link_page,
)
from verstehen.app import DESKTOP_CSP
from verstehen.jobs.workers.headless import (
    SANDBOXED_FRAME_ARGS,
    demo_frame_document,
    sandboxed_host_page,
)
from verstehen.store.code_demos import CodeDemo

pytestmark = pytest.mark.slow

ORIGIN = "http://127.0.0.1:8765"
OUT = '<!doctype html><p id="out">{}</p>'
AUDIO = """<!doctype html><pre id="out">waiting</pre><script>
const rate = 8000, samples = 800, bytes = new DataView(new ArrayBuffer(44 + samples * 2));
const text = (at, value) => [...value].forEach((c, i) => bytes.setUint8(at + i, c.charCodeAt(0)));
text(0, 'RIFF'); bytes.setUint32(4, 36 + samples * 2, true); text(8, 'WAVEfmt ');
bytes.setUint32(16, 16, true); bytes.setUint16(20, 1, true); bytes.setUint16(22, 1, true);
bytes.setUint32(24, rate, true); bytes.setUint32(28, rate * 2, true); bytes.setUint16(32, 2, true);
bytes.setUint16(34, 16, true); text(36, 'data'); bytes.setUint32(40, samples * 2, true);
const audio = new Audio(URL.createObjectURL(new Blob([bytes], { type: 'audio/wav' })));
const done = (outcome) => { document.getElementById('out').textContent = outcome; };
audio.addEventListener('loadedmetadata', () => done('loaded'));
audio.addEventListener('error', () => done('blocked'));
</script>"""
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


def demo(title: str, html: str) -> CodeDemo:
    return CodeDemo(
        id="d1",
        session_id="s1",
        title=title,
        html=html,
        draft=None,
        draft_error=None,
        link_token=TOKEN,
        revision=1,
        created_at="2026-12-30T00:00:00+00:00",
        updated_at="2026-12-30T00:00:00+00:00",
    )


def audio_outcome_in_the_demos_tab(page_policy: str) -> str:
    """Show the audio demo the way the desktop's Demos tab does, under `page_policy`."""
    host = sandboxed_host_page(demo_frame_document(AUDIO))

    def serve(route: Route) -> None:
        if route.request.url == f"{ORIGIN}/":
            route.fulfill(
                body=host,
                content_type="text/html; charset=utf-8",
                headers={"Content-Security-Policy": page_policy},
            )
        else:
            route.abort()

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=playwright.chromium.executable_path,
            args=SANDBOXED_FRAME_ARGS,
        )
        page = browser.new_page()
        page.route(f"{ORIGIN}/**", serve)
        page.goto(f"{ORIGIN}/")
        out = page.frame_locator("iframe").locator("#out")
        text = ""
        for _ in range(100):
            text = out.text_content() or ""
            if text in {"loaded", "blocked"}:
                break
            page.wait_for_timeout(50)
        browser.close()
    return text


def reported_by_the_demo(wrapper: str) -> tuple[str, dict, list[str]]:
    """Open `wrapper` as the link page in Chromium and read what the demo found out about itself,
    with every request the page made to the app's own routes.
    """
    app_requests: list[str] = []

    def serve(route: Route) -> None:
        path = route.request.url.removeprefix(ORIGIN)
        if path.startswith("/api/"):
            app_requests.append(path)
        if path == f"/demos/{TOKEN}":
            route.fulfill(
                body=wrapper,
                content_type="text/html; charset=utf-8",
                headers={**link_headers(), "Content-Security-Policy": LINK_PAGE_POLICY},
            )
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
    return text, json.loads(text), app_requests


def test_a_demo_in_the_link_page_cannot_read_its_own_link_token_or_reach_the_app():
    text, info, app_requests = reported_by_the_demo(link_page(demo("Spy", SPY)))

    assert TOKEN not in text
    assert info["href"].startswith("blob:") and info["url"] == info["href"]
    assert info["base"] == info["href"]
    assert info["referrer"] == ""
    assert info["parent"] == "blocked"
    assert info["ancestors"] == [ORIGIN]
    assert all("SECRET" not in name for name in info["entries"])
    assert info["appOrigin"] == "blocked"
    assert app_requests == []


def test_the_same_check_finds_the_token_when_the_frame_is_a_srcdoc_of_the_page():
    wrapper = (
        "<!doctype html><title>x</title>"
        f'<iframe sandbox="allow-scripts" srcdoc="{escape(SPY)}"></iframe>'
    )

    text, info, _ = reported_by_the_demo(wrapper)

    assert TOKEN in info["base"] and TOKEN in text


def test_a_blob_audio_demo_loads_in_the_desktop_demos_tab():
    assert audio_outcome_in_the_demos_tab(DESKTOP_CSP) == "loaded"


def test_the_audio_check_fails_when_the_page_policy_has_no_media_source():
    without_media = "; ".join(
        directive
        for directive in DESKTOP_CSP.split("; ")
        if not directive.startswith("media-src")
    )

    assert audio_outcome_in_the_demos_tab(without_media) == "blocked"


class LinkServer:
    """The backend side of one link: the page and status it would serve for the demo's current state."""

    def __init__(self, demo_: CodeDemo) -> None:
        self.demo = demo_
        self.page_loads = 0
        self.status_error = False
        self.deleted = False

    def change(self, **fields: object) -> None:
        """Change the demo as the store does: the revision grows when the served copy changes."""
        changed = self.demo.model_copy(update=fields)
        grown = self.demo.revision + (changed.shown != self.demo.shown)
        self.demo = changed.model_copy(update={"revision": grown})

    def serve(self, route: Route) -> None:
        path = route.request.url.removeprefix(ORIGIN)
        if self.deleted or path not in {f"/demos/{TOKEN}", f"/demos/{TOKEN}/status"}:
            route.fulfill(status=404, body="Not found")
        elif path.endswith("/status"):
            if self.status_error:
                route.fulfill(status=500, body="")
                return
            route.fulfill(
                json={
                    "has_copy": self.demo.shown is not None,
                    "revision": self.demo.revision,
                }
            )
        else:
            self.page_loads += 1
            route.fulfill(
                body=link_page(self.demo),
                content_type="text/html; charset=utf-8",
                headers={**link_headers(), "Content-Security-Policy": LINK_PAGE_POLICY},
            )


def watching_a_link(
    monkeypatch: pytest.MonkeyPatch, server: LinkServer, act: Callable[[Page], None]
) -> None:
    monkeypatch.setattr(code_demos, "STATUS_POLL_SECONDS", 0.05)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=playwright.chromium.executable_path,
            args=SANDBOXED_FRAME_ARGS,
        )
        page = browser.new_page()
        page.add_init_script(RECORD_BLOB_URLS)
        page.route(f"{ORIGIN}/**", server.serve)
        page.goto(f"{ORIGIN}/demos/{TOKEN}")
        act(page)
        browser.close()


RECORD_BLOB_URLS = """
window.blobUrls = { created: [], revoked: [] };
for (const name of ['createObjectURL', 'revokeObjectURL']) {
  const original = URL[name];
  const list = name === 'createObjectURL' ? 'created' : 'revoked';
  URL[name] = function (value) {
    const result = original.call(URL, value);
    window.blobUrls[list].push(typeof value === 'string' ? value : result);
    return result;
  };
}
"""


def frame_is_gone_and_its_blob_url_revoked(page: Page) -> None:
    expect(page.locator("iframe")).to_have_count(0)
    urls = page.evaluate("window.blobUrls")
    assert urls["created"] and urls["created"][0] in urls["revoked"]


def shows(page: Page, text: str) -> None:
    expect(page.frame_locator("iframe").locator("#out")).to_have_text(
        text, timeout=5000
    )


def settled(page: Page) -> None:
    page.wait_for_timeout(500)


def test_the_link_page_reloads_when_the_working_copy_changes(
    monkeypatch: pytest.MonkeyPatch,
):
    server = LinkServer(demo("Copy", OUT.format("one")))

    def act(page: Page) -> None:
        shows(page, "one")
        server.change(html=OUT.format("two"))
        shows(page, "two")
        assert server.page_loads == 2

    watching_a_link(monkeypatch, server, act)


def test_a_copy_that_passed_and_was_followed_by_a_failing_draft_between_two_polls_is_shown(
    monkeypatch: pytest.MonkeyPatch,
):
    server = LinkServer(demo("Copy", OUT.format("one")))

    def act(page: Page) -> None:
        shows(page, "one")
        server.change(html=OUT.format("two"))
        server.change(draft=OUT.format("bad"), draft_error="boom")
        shows(page, "two")
        assert server.page_loads == 2

    watching_a_link(monkeypatch, server, act)


def test_an_unchecked_demo_that_passes_with_the_same_content_is_not_reloaded(
    monkeypatch: pytest.MonkeyPatch,
):
    waiting = demo("Copy", OUT.format("same")).model_copy(
        update={"html": None, "draft": OUT.format("same")}
    )
    server = LinkServer(waiting)

    def act(page: Page) -> None:
        shows(page, "same")
        server.change(html=OUT.format("same"), draft=None)
        settled(page)
        shows(page, "same")
        assert server.page_loads == 1

    watching_a_link(monkeypatch, server, act)


def test_a_rejected_draft_beside_a_working_copy_does_not_reload_the_page(
    monkeypatch: pytest.MonkeyPatch,
):
    server = LinkServer(demo("Copy", OUT.format("one")))

    def act(page: Page) -> None:
        shows(page, "one")
        server.change(draft=OUT.format("bad"), draft_error="boom")
        settled(page)
        server.change(draft=OUT.format("worse"), draft_error="boom again")
        settled(page)
        shows(page, "one")
        assert server.page_loads == 1

    watching_a_link(monkeypatch, server, act)


def test_a_demo_rejected_before_it_ever_passed_says_so_and_shows_the_fix_when_it_comes(
    monkeypatch: pytest.MonkeyPatch,
):
    waiting = demo("Copy", OUT.format("draft")).model_copy(
        update={"html": None, "draft": OUT.format("draft")}
    )
    server = LinkServer(waiting)

    def act(page: Page) -> None:
        shows(page, "draft")
        server.change(draft_error="boom")
        expect(page.get_by_text("This demo failed its check.")).to_be_visible(
            timeout=5000
        )
        frame_is_gone_and_its_blob_url_revoked(page)
        server.change(html=OUT.format("fixed"), draft=None, draft_error=None)
        shows(page, "fixed")

    watching_a_link(monkeypatch, server, act)


def test_a_link_opened_after_the_first_draft_failed_says_so_and_shows_the_fix(
    monkeypatch: pytest.MonkeyPatch,
):
    failed = demo("Copy", OUT.format("draft")).model_copy(
        update={"html": None, "draft": OUT.format("draft"), "draft_error": "boom"}
    )
    server = LinkServer(failed)

    def act(page: Page) -> None:
        expect(page.get_by_text("This demo failed its check.")).to_be_visible()
        expect(page.locator("iframe")).to_have_count(0)
        settled(page)
        assert server.page_loads == 1
        server.change(html=OUT.format("fixed"), draft=None, draft_error=None)
        shows(page, "fixed")

    watching_a_link(monkeypatch, server, act)


def test_a_deleted_demo_is_said_to_be_deleted(monkeypatch: pytest.MonkeyPatch):
    server = LinkServer(demo("Copy", OUT.format("one")))

    def act(page: Page) -> None:
        shows(page, "one")
        server.deleted = True
        expect(page.get_by_text("This demo was deleted.")).to_be_visible(timeout=5000)
        frame_is_gone_and_its_blob_url_revoked(page)

    watching_a_link(monkeypatch, server, act)


def test_a_backend_that_does_not_answer_leaves_the_demo_on_screen_and_polling_goes_on(
    monkeypatch: pytest.MonkeyPatch,
):
    server = LinkServer(demo("Copy", OUT.format("one")))

    def act(page: Page) -> None:
        shows(page, "one")
        server.status_error = True
        settled(page)
        shows(page, "one")
        server.status_error = False
        server.change(html=OUT.format("two"))
        shows(page, "two")

    watching_a_link(monkeypatch, server, act)
