from collections.abc import Awaitable, Callable
from typing import Annotated

from pydantic import Field
from pydantic_ai import BinaryContent, Tool
from pydantic_ai.exceptions import ToolFailed

from verstehen.teaching.chat.knowledge_tools import current_mcp_context
from verstehen.teaching.tool_schema import TeachingToolSchema


class DemoRefused(Exception):
    """A demo call the agent must change; the message says how."""


SHOW_DEMO_DESCRIPTION = """Show the learner an interactive demo: one self-contained HTML document that runs in \
Verstehen's Demos tab beside your terminal. Use it when something moves, changes or can be explored better than it \
can be described, such as a slider on a function. Calling it again with the same title updates that demo. Test \
with test_demo first, look at its screenshot and work the controls with a probe; then call show_demo with the title \
alone to show the tested draft.

Runtime contract (the document runs in a sandboxed iframe, sandbox="allow-scripts", with an opaque origin):
- One file with CSS and JS inline. Vanilla JS with Canvas 2D or SVG; CDN imports over https are allowed when they \
genuinely help, but prefer none: you own the failure if one does not load.
- localStorage, sessionStorage and document.cookie throw in the sandbox. Do not use them.
- The frame is sized to the document's height automatically: build a normal flowing layout that fills the width.
- Every control has a label and every slider or input shows its current value, so a learner can use it unguided.
- Pick a clean light background so the demo reads on any theme.

The demo is run before it is shown. Console errors, uncaught errors and failed requests reject it: the answer lists \
them and the last working copy stays. A rejected draft is kept, so fix either one with a single exact edit: pass \
`before` (text that occurs exactly once in the latest copy) and `after` instead of `html`. Without an open Verstehen \
window the demo is saved unchecked and the answer gives a link for the browser; say it has not been run."""

TEST_DEMO_DESCRIPTION = """Run a demo draft without showing it to the learner: you get the errors, the result of \
your probe and a screenshot. Always test before show_demo: look at the screenshot, fix what is wrong or unreadable, \
and use a probe to work the controls. Then call show_demo with the same title and no document.

The document and its rules are show_demo's: one self-contained HTML file in a sandboxed iframe. Send `html`, or \
`before` and `after` to edit the tested draft (else the saved demo), or neither to run the newest copy again with \
another probe. The screenshot is taken after the probe, 1280 px wide and as tall as the demo, up to 1600 px.

`probe` is JavaScript run inside the demo's frame once it has loaded: one expression, a function or an async \
function, such as `async () => { const s = document.querySelector('input'); s.value = 80; \
s.dispatchEvent(new Event('input')); await new Promise(r => setTimeout(r, 200)); \
return document.querySelector('output').textContent }`. `eval` and `new Function` are refused there."""

Title = Annotated[
    str,
    Field(
        min_length=1,
        max_length=120,
        description="Names the demo in the Demos tab; the same title updates it.",
    ),
]
Before = Annotated[
    str | None,
    Field(
        description="With `after`, an edit of the latest copy: text that occurs exactly once."
    ),
]
After = Annotated[
    str | None,
    Field(description="What replaces `before`; an empty string deletes it."),
]
Cwd = Annotated[
    str | None,
    Field(
        description="Absolute project directory, only outside a Verstehen terminal. "
        "Default: the directory this agent runs in."
    ),
]


def demo_tools(
    show: Callable[
        [str | None, str | None, str, str | None, str | None, str | None],
        Awaitable[str],
    ],
    test: Callable[
        [str | None, str | None, str, str | None, str | None, str | None, str | None],
        Awaitable[tuple[str, bytes | None]],
    ],
) -> tuple[Tool[None], ...]:
    """The Code agents' demo tools, offered by both Code MCP servers and never to the Chat agent.
    `show` and `test` get the calling pane's session (None for an external agent) first.
    """

    async def show_demo(
        title: Title,
        html: Annotated[
            str | None,
            Field(
                description="The complete HTML document. Leave it out to show the draft you tested."
            ),
        ] = None,
        before: Before = None,
        after: After = None,
        cwd: Cwd = None,
    ) -> str:
        caller = current_mcp_context.get()
        try:
            return await show(
                caller.session_id, cwd or caller.cwd, title, html, before, after
            )
        except DemoRefused as refusal:
            raise ToolFailed(str(refusal)) from refusal

    async def test_demo(
        title: Title,
        html: Annotated[
            str | None,
            Field(
                description="The complete HTML document. Required for a new demo or a full rewrite."
            ),
        ] = None,
        before: Before = None,
        after: After = None,
        probe: Annotated[
            str | None,
            Field(
                description="One JavaScript expression, function or async function, run in the demo."
            ),
        ] = None,
        cwd: Cwd = None,
    ) -> list[str | BinaryContent]:
        caller = current_mcp_context.get()
        try:
            text, png = await test(
                caller.session_id,
                cwd or caller.cwd,
                title,
                html,
                before,
                after,
                probe,
            )
        except DemoRefused as refusal:
            raise ToolFailed(str(refusal)) from refusal
        if png is None:
            return [text]
        return [text, BinaryContent(data=png, media_type="image/png")]

    return (
        Tool(
            test_demo,
            description=TEST_DEMO_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            show_demo,
            description=SHOW_DEMO_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
    )
