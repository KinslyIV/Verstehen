import asyncio
import base64
import json
import logging
from collections.abc import Callable
from html import escape
from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel, Field, JsonValue

if TYPE_CHECKING:
    from playwright.async_api import Page

logger = logging.getLogger(__name__)

ALLOWED_SCHEMES = frozenset({"http", "https", "data", "blob", "about"})
SETTLE_SECONDS = 2
LOAD_TIMEOUT_SECONDS = 30
PROBE_TIMED_OUT = "probe failed: the probe did not finish"
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 720
SCREENSHOT_MAX_HEIGHT = 1600
SCREENSHOT_SETTLE_SECONDS = 0.5
SCREENSHOT_TIMEOUT_SECONDS = 10
DEMO_HEIGHT = (
    "Math.max(document.documentElement.scrollHeight, document.body?.scrollHeight ?? 0)"
)
NO_BROWSER = "No render engine available: no Chromium-family browser was found. Set one in Settings → Tools → Demo browser, install Chromium, or use “Download Chromium for demos” there. (Verification is mandatory — demos are never delivered untested.)"


# What a Code demo may load and run, wherever it is shown: https scripts, styles and images,
# and no eval, plain http, workers or framed web pages. The check, the tab and the link all use it.
DEMO_FRAME_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline' https:; style-src 'unsafe-inline' https:; "
    "img-src data: blob: https:; font-src data: https:; media-src data: blob: https:; "
    "connect-src https:; base-uri 'none'; form-action 'none'"
)


# Playwright switches site isolation off, and Chromium then aborts on a sandboxed frame.
SANDBOXED_FRAME_ARGS = ["--disable-features=IsolateSandboxedIframes"]


def demo_frame_document(html: str) -> str:
    """The demo behind the frame policy. The policy comes first, so nothing in the demo can precede it."""
    meta = f'<meta http-equiv="Content-Security-Policy" content="{DEMO_FRAME_POLICY}">'
    return f"<!doctype html>{meta}{html}"


def sandboxed_host_page(document: str) -> str:
    """A page holding `document` in `sandbox="allow-scripts"`, as the Demos tab shows it."""
    return (
        '<!doctype html><meta charset="utf-8"><style>html,body{margin:0;height:100%}'
        "iframe{border:0;width:100%;height:100%}</style>"
        f'<iframe sandbox="allow-scripts" srcdoc="{escape(document)}"></iframe>'
    )


def scheme_allowed(url: str) -> bool:
    """Whether a demo may load `url`: only the schemes in `ALLOWED_SCHEMES`."""
    return url.split(":", 1)[0] in ALLOWED_SCHEMES


def screenshot_height(demo_height: float) -> int:
    """As tall as the demo, so content below the fold shows, within the screenshot's limits."""
    return min(max(int(demo_height), VIEWPORT_HEIGHT), SCREENSHOT_MAX_HEIGHT)


def sandboxed_probe(probe: str) -> str:
    """Wrap a sandboxed probe as one parenthesized expression so both engines evaluate it alike."""
    expression = probe.strip().rstrip(";")
    return f"(\n{expression}\n)"


def probe_as_json(probed: str) -> str:
    """JavaScript promising the value of the expression `probed`, called if it is a function, as JSON."""
    return f"""Promise.resolve().then(() => {probed}).then(async (probed) => {{
  const value = await (typeof probed === 'function' ? probed() : probed);
  return JSON.stringify(value, (key, item) => typeof item === 'bigint' ? Number(item) : item) ?? null;
}})"""


class DemoRunResult(BaseModel):
    console_errors: list[str] = Field(default_factory=list)
    page_errors: list[str] = Field(default_factory=list)
    failed_requests: list[str] = Field(default_factory=list)
    probe_result: JsonValue = None
    probed: bool = False
    screenshot: str | None = None  # A base64 PNG, so it crosses the window channel.
    screenshot_cut: bool = False  # The demo is taller than the screenshot.

    @property
    def ok(self) -> bool:
        return not (self.console_errors or self.page_errors or self.failed_requests)


class DemoRunner(Protocol):
    """Loads a demo document in a browser and reports what went wrong, like Playwright's `run_demo`.
    `sandboxed` runs it in a sandboxed frame, as the Demos tab does, and probes inside that frame.
    """

    async def __call__(
        self,
        html: str,
        probe: str | None = None,
        sandboxed: bool = False,
        screenshot: bool = False,
    ) -> DemoRunResult: ...


# Gives the runner for the configured demo browser path, or None when no browser is available.
DemoRunnerProvider = Callable[[str | None], DemoRunner | None]


class PlaywrightDemoRunner:
    """Runs demos in the Chromium-family browser at `executable`, for server mode."""

    def __init__(self, executable: str) -> None:
        self.executable = executable

    async def __call__(
        self,
        html: str,
        probe: str | None = None,
        sandboxed: bool = False,
        screenshot: bool = False,
    ) -> DemoRunResult:
        return await run_demo(html, self.executable, probe, sandboxed, screenshot)


async def run_demo(
    html: str,
    executable: str,
    probe: str | None = None,
    sandboxed: bool = False,
    screenshot: bool = False,
) -> DemoRunResult:
    from playwright.async_api import async_playwright

    result = DemoRunResult(probed=bool(probe))
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=executable,
            headless=True,
            args=SANDBOXED_FRAME_ARGS if sandboxed else [],
        )
        try:
            context = await browser.new_context(
                viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT}
            )
            page = await context.new_page()
            page.on(
                "console",
                lambda message: (
                    result.console_errors.append(message.text)
                    if message.type == "error"
                    else None
                ),
            )
            page.on("pageerror", lambda error: result.page_errors.append(str(error)))
            page.on(
                "requestfailed",
                lambda request: result.failed_requests.append(
                    f"{request.url} ({request.failure or 'failed'})"
                ),
            )

            async def guard(route):
                if scheme_allowed(route.request.url):
                    await route.continue_()
                else:
                    await route.abort("accessdenied")

            await page.route("**/*", guard)
            loaded = False
            try:
                await page.set_content(
                    sandboxed_host_page(html) if sandboxed else html,
                    wait_until="load",
                    timeout=LOAD_TIMEOUT_SECONDS * 1000,
                )
                loaded = True
                await asyncio.sleep(SETTLE_SECONDS)
                if probe:
                    await probe_page(page, probe, sandboxed, result)
            except Exception as error:
                result.page_errors.append(str(error))
            if loaded and screenshot:
                await capture_page(page, sandboxed, result)
            await context.close()
        finally:
            await browser.close()
    return result


async def probe_page(
    page: Page, probe: str, sandboxed: bool, result: DemoRunResult
) -> None:
    """A sandboxed demo is probed inside its frame, which gets the same time as a load to answer."""
    try:
        if sandboxed:
            async with asyncio.timeout(LOAD_TIMEOUT_SECONDS):
                frame = page.main_frame.child_frames[0]
                value = await frame.evaluate(probe_as_json(sandboxed_probe(probe)))
                result.probe_result = None if value is None else json.loads(value)
        else:
            result.probe_result = await page.evaluate(probe)
    except TimeoutError:
        result.page_errors.append(PROBE_TIMED_OUT)
    except Exception as error:
        result.page_errors.append(f"probe failed: {error}")


async def capture_page(page: Page, sandboxed: bool, result: DemoRunResult) -> None:
    """Add the screenshot; one that cannot be taken never fails the check."""
    try:
        async with asyncio.timeout(SCREENSHOT_TIMEOUT_SECONDS):
            demo = page.main_frame.child_frames[0] if sandboxed else page
            demo_height = await demo.evaluate(DEMO_HEIGHT)
            height = screenshot_height(demo_height)
            await page.set_viewport_size({"width": VIEWPORT_WIDTH, "height": height})
            await asyncio.sleep(SCREENSHOT_SETTLE_SECONDS)
            result.screenshot = base64.b64encode(await page.screenshot()).decode()
            result.screenshot_cut = demo_height > SCREENSHOT_MAX_HEIGHT
    except Exception:
        logger.info("A demo screenshot could not be taken", exc_info=True)


def summarize_counts(result: DemoRunResult) -> str:
    counts = []
    for values, label in [
        (result.console_errors, "console error"),
        (result.page_errors, "page error"),
        (result.failed_requests, "failed request"),
    ]:
        if values:
            counts.append(f"{len(values)} {label}{'s' if len(values) != 1 else ''}")
    return ", ".join(counts) or "ok"


def failure_summary(result: DemoRunResult | None) -> str:
    if result is None:
        return "never tested"
    details = (result.console_errors + result.page_errors + result.failed_requests)[:5]
    return summarize_counts(result) + (" — " + " | ".join(details) if details else "")


def failure_sections(result: DemoRunResult) -> list[str]:
    """The failed check's summary line and each list of errors, ready to join with newlines."""
    sections = [f"FAILED: {summarize_counts(result)}."]
    for label, values in [
        ("Console errors", result.console_errors),
        ("Uncaught errors", result.page_errors),
        ("Failed requests", result.failed_requests),
    ]:
        if values:
            sections.append(
                label + ":\n" + "\n".join(f"- {value}" for value in values[:10])
            )
    return sections


def format_run_result(result: DemoRunResult) -> str:
    if result.ok:
        probe = (
            f" Probe result: {json.dumps(result.probe_result, separators=(',', ':'))}."
            if result.probed
            else ""
        )
        return f"PASSED: no console errors, no uncaught errors, no failed requests.{probe} If you are satisfied, finish with your notes; otherwise keep improving and re-test."
    return "\n".join(
        [
            *failure_sections(result),
            "Fix the document (write_demo) and re-test (run_demo).",
        ]
    )
