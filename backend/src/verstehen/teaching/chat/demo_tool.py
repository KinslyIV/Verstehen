from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Annotated

from pydantic import Field
from pydantic_ai import Tool

from verstehen.teaching.tool_schema import TeachingToolSchema

# The Code session of the embedded agent pane whose MCP request is being served, if any.
calling_pane_session: ContextVar[str | None] = ContextVar(
    "calling_pane_session", default=None
)


class DemoRefused(Exception):
    """A `show_demo` call the agent must change; the message says how."""


SHOW_DEMO_DESCRIPTION = """Show the learner an interactive demo: one self-contained HTML document that runs in \
Verstehen's Demos tab beside your terminal. Use it when something moves, changes or can be explored better than it \
can be described, such as a slider on a function. Calling it again with the same title updates that demo.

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


def demo_tool(
    show: Callable[
        [str | None, str | None, str, str | None, str | None, str | None],
        Awaitable[str],
    ],
) -> Tool[None]:
    """The Code agents' `show_demo`, offered by both Code MCP servers and never to the Chat agent.
    `show` gets the calling pane's session (None for an external agent) first.
    """

    async def show_demo(
        title: Annotated[
            str,
            Field(
                min_length=1,
                max_length=120,
                description="Names the demo in the Demos tab; the same title updates it.",
            ),
        ],
        html: Annotated[
            str | None,
            Field(
                description="The complete HTML document. Required for a new demo or a full rewrite."
            ),
        ] = None,
        before: Annotated[
            str | None,
            Field(
                description="With `after`, an edit of the latest copy: text that occurs exactly once."
            ),
        ] = None,
        after: Annotated[
            str | None,
            Field(description="What replaces `before`; an empty string deletes it."),
        ] = None,
        cwd: Annotated[
            str | None,
            Field(
                description="Only outside a Verstehen terminal: the absolute path of the project "
                "directory you are working in."
            ),
        ] = None,
    ) -> str:
        try:
            return await show(
                calling_pane_session.get(), cwd, title, html, before, after
            )
        except DemoRefused as refusal:
            from mcp.server.mcpserver.exceptions import ToolError

            raise ToolError(str(refusal)) from refusal

    return Tool(
        show_demo,
        description=SHOW_DEMO_DESCRIPTION,
        schema_generator=TeachingToolSchema,
    )
