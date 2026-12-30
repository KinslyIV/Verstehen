"""The Demos tab's routes (window cookie) and the private browser link (its token is the credential)."""

import asyncio
from collections.abc import AsyncIterator
from html import escape
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from starlette.responses import JSONResponse, PlainTextResponse, StreamingResponse

from verstehen.api.access import demo_link_allowed
from verstehen.api.deps import get_code_demo_service, get_code_sessions_store
from verstehen.api.sessions import ApiError
from verstehen.config import DEMO_LINK_PATH
from verstehen.session.code_demos import CodeDemoService, DemoState, demo_state
from verstehen.store.code_demos import CodeDemo
from verstehen.store.code_sessions import CodeSessionsStore

router = APIRouter(responses={404: {"model": ApiError}})

CodeDemoServiceDependency = Annotated[CodeDemoService, Depends(get_code_demo_service)]
CodeSessionsStoreDependency = Annotated[
    CodeSessionsStore, Depends(get_code_sessions_store)
]
KEEP_OPEN_SECONDS = 20
# The demo's own limits: it may load https scripts, styles and images, and nothing else.
LINK_PAGE_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline' https:; style-src 'unsafe-inline' https:; "
    "img-src data: blob: https:; font-src data: https:; media-src data: blob: https:; "
    "connect-src https:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)


class DemoItem(BaseModel):
    id: str
    title: str
    state: DemoState
    error: str | None
    updated_at: str


class DemoDetail(DemoItem):
    html: str | None


class DemoList(BaseModel):
    demos: list[DemoItem]


def demo_item(demo: CodeDemo) -> DemoItem:
    return DemoItem(
        id=demo.id,
        title=demo.title,
        state=demo_state(demo),
        error=demo.draft_error,
        updated_at=demo.updated_at,
    )


def not_found() -> JSONResponse:
    return JSONResponse({"error": "Not found"}, status_code=404)


@router.get("/api/code/sessions/{session_id}/demos", response_model=DemoList)
async def list_demos(
    session_id: str,
    demos: CodeDemoServiceDependency,
    code_sessions_store: CodeSessionsStoreDependency,
):
    if await code_sessions_store.get(session_id) is None:
        return not_found()
    return DemoList(demos=[demo_item(demo) for demo in await demos.list(session_id)])


@router.get(
    "/api/code/sessions/{session_id}/demos/{demo_id}", response_model=DemoDetail
)
async def get_demo(session_id: str, demo_id: str, demos: CodeDemoServiceDependency):
    demo = await demos.store.get(session_id, demo_id)
    if demo is None:
        return not_found()
    return DemoDetail(**demo_item(demo).model_dump(), html=demo.html)


@router.post(
    "/api/code/sessions/{session_id}/demos/{demo_id}/check", response_model=DemoItem
)
async def check_demo(session_id: str, demo_id: str, demos: CodeDemoServiceDependency):
    """Run the check an unchecked demo waits for, in the window that asks."""
    demo = await demos.check_pending(session_id, demo_id)
    return not_found() if demo is None else demo_item(demo)


def link_page(demo: CodeDemo, html: str) -> str:
    """The page behind a demo's link: the demo alone in a sandboxed frame, so it cannot act as the app."""
    title = escape(demo.title)
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{title}</title>"
        "<style>html,body{margin:0;height:100%;background:#fff}"
        "iframe{display:block;border:0;width:100%;height:100%}</style>"
        f'<iframe sandbox="allow-scripts" title="{title}" srcdoc="{escape(html)}"></iframe></html>'
    )


async def keep_open(
    demos: CodeDemoService, token: str, page: str
) -> AsyncIterator[str]:
    """The page, then a blank line every few seconds for as long as the browser holds the link
    and the demo exists. The open request keeps an idle backend running.
    """
    yield page
    while True:
        await asyncio.sleep(KEEP_OPEN_SECONDS)
        if await demos.store.by_link_token(token) is None:
            return
        yield "\n"


@router.get(f"{DEMO_LINK_PATH}/{{token}}", include_in_schema=False)
async def open_demo_link(
    token: str, request: Request, demos: CodeDemoServiceDependency
):
    demo = (
        await demos.store.by_link_token(token)
        if demo_link_allowed(request, request.app.state.settings)
        else None
    )
    html = None if demo is None else demo.shown
    if demo is None or html is None:
        return PlainTextResponse(
            "Not found", status_code=404, headers={"Cache-Control": "no-store"}
        )
    return StreamingResponse(
        keep_open(demos, token, link_page(demo, html)),
        media_type="text/html; charset=utf-8",
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": LINK_PAGE_POLICY,
            "X-Content-Type-Options": "nosniff",
        },
    )
