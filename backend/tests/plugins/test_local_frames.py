import pytest
from playwright.sync_api import Route, sync_playwright

from verstehen.app import DESKTOP_CSP
from verstehen.config import TOKEN_COOKIE


@pytest.mark.slow
def test_desktop_embeds_plugin_loopback_without_sharing_the_app_cookie():
    app = "http://127.0.0.1:8420/"
    plugin = "http://127.0.0.2:38421/"
    requests: dict[str, str | None] = {}

    def serve(route: Route) -> None:
        url = route.request.url
        requests[url] = route.request.header_value("cookie")
        if url == app:
            route.fulfill(
                content_type="text/html",
                headers={"Content-Security-Policy": DESKTOP_CSP},
                body=f'<iframe id="plugin" src="{plugin}"></iframe>'
                '<iframe src="http://127.0.0.1:38421/"></iframe>'
                '<iframe src="https://example.org/"></iframe>',
            )
        else:
            route.fulfill(content_type="text/html", body="Loaded")

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.context.add_cookies(
            [
                dict(
                    name=TOKEN_COOKIE,
                    value="test",
                    url=app,
                    httpOnly=True,
                    sameSite="Strict",
                )
            ]
        )
        page.route("**/*", serve)
        page.goto(app)
        assert (
            page.frame_locator("#plugin").locator("body").inner_text(timeout=3000)
            == "Loaded"
        )
        assert requests[app] == f"{TOKEN_COOKIE}=test"
        assert requests[plugin] is None
        assert "http://127.0.0.1:38421/" not in requests
        assert "https://example.org/" not in requests
        browser.close()
