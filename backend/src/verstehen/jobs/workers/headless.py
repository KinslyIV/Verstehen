import asyncio
import json
from collections.abc import Callable
from html import escape
from typing import Protocol

from pydantic import BaseModel, Field, JsonValue

ALLOWED_SCHEMES = frozenset({"http", "https", "data", "blob", "about"})
SETTLE_SECONDS = 2
LOAD_TIMEOUT_SECONDS = 30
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


class DemoRunResult(BaseModel):
    console_errors: list[str] = Field(default_factory=list)
    page_errors: list[str] = Field(default_factory=list)
    failed_requests: list[str] = Field(default_factory=list)
    probe_result: JsonValue = None
    probed: bool = False

    @property
    def ok(self) -> bool:
        return not (self.console_errors or self.page_errors or self.failed_requests)


class DemoRunner(Protocol):
    """Loads a demo document in a browser and reports what went wrong, like Playwright's `run_demo`.
    `sandboxed` runs it in a sandboxed frame, as the Demos tab does, and takes no probe.
    """

    async def __call__(
        self, html: str, probe: str | None = None, sandboxed: bool = False
    ) -> DemoRunResult: ...


# Gives the runner for the configured demo browser path, or None when no browser is available.
DemoRunnerProvider = Callable[[str | None], DemoRunner | None]


class PlaywrightDemoRunner:
    """Runs demos in the Chromium-family browser at `executable`, for server mode."""

    def __init__(self, executable: str) -> None:
        self.executable = executable

    async def __call__(
        self, html: str, probe: str | None = None, sandboxed: bool = False
    ) -> DemoRunResult:
        return await run_demo(html, self.executable, probe, sandboxed)


async def run_demo(
    html: str, executable: str, probe: str | None = None, sandboxed: bool = False
) -> DemoRunResult:
    from playwright.async_api import async_playwright

    if sandboxed and probe:
        raise ValueError("A sandboxed demo cannot be probed.")

    result = DemoRunResult(probed=bool(probe))
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(
            executable_path=executable,
            headless=True,
            args=SANDBOXED_FRAME_ARGS if sandboxed else [],
        )
        try:
            context = await browser.new_context()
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
            try:
                await page.set_content(
                    sandboxed_host_page(html) if sandboxed else html,
                    wait_until="load",
                    timeout=LOAD_TIMEOUT_SECONDS * 1000,
                )
                await asyncio.sleep(SETTLE_SECONDS)
                if probe:
                    try:
                        result.probe_result = await page.evaluate(probe)
                    except Exception as error:
                        result.page_errors.append(f"probe failed: {error}")
            except Exception as error:
                result.page_errors.append(str(error))
            await context.close()
        finally:
            await browser.close()
    return result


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
