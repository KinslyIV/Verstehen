"""A step succeeds only when the learner could see its text."""

from collections.abc import Iterator

import pytest
from playwright.sync_api import Page, sync_playwright

from bench.page import INSTRUMENT

THREAD = """<style>#thread { height: 200px; overflow: auto } p { margin: 0 }</style>
<div id="thread"><div style="height: 600px"></div><p id="answer">BENCH-MARKER</p></div>"""


@pytest.fixture(scope="module")
def page() -> Iterator[Page]:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chromium")
        yield browser.new_page()
        browser.close()


def shown(page: Page, change: str = "") -> bool:
    page.set_content(THREAD)
    page.evaluate(INSTRUMENT)
    page.evaluate(change or "1")
    return page.evaluate("__bench.holds({root: '#thread', text: 'BENCH-MARKER'})")


SCROLLED = "document.querySelector('#thread').scrollTop = 1000"


def test_text_in_the_document_but_scrolled_away_is_not_seen(page: Page) -> None:
    assert not shown(page)
    assert shown(page, SCROLLED)


@pytest.mark.parametrize(
    "hide",
    [
        "answer.style.opacity = 0",
        "answer.style.visibility = 'hidden'",
        "answer.style.display = 'none'",
        "document.body.insertAdjacentHTML('beforeend', "
        "'<div style=\\'position:fixed;inset:0;background:white\\'></div>')",
    ],
)
def test_hidden_or_covered_text_is_not_seen(page: Page, hide: str) -> None:
    assert not shown(page, f"{SCROLLED}; {hide}")


def test_outside_the_thread_does_not_count(page: Page) -> None:
    assert not shown(page, "document.body.prepend(answer)")
