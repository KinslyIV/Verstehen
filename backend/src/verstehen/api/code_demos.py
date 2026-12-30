"""The Demos tab's routes (window cookie) and the private browser link (its token is the credential)."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import suppress
from html import escape
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from starlette.responses import (
    HTMLResponse,
    JSONResponse,
    PlainTextResponse,
    StreamingResponse,
)

from verstehen.api.access import demo_link_allowed
from verstehen.api.deps import get_code_demo_service, get_code_sessions_store
from verstehen.api.sessions import ApiError
from verstehen.config import DEMO_LINK_PATH
from verstehen.jobs.workers.headless import demo_frame_document
from verstehen.session.code_demos import CodeDemoService, DemoState, demo_state
from verstehen.store.code_demos import CodeDemo
from verstehen.store.code_sessions import CodeSessionsStore

router = APIRouter(responses={404: {"model": ApiError}})

CodeDemoServiceDependency = Annotated[CodeDemoService, Depends(get_code_demo_service)]
CodeSessionsStoreDependency = Annotated[
    CodeSessionsStore, Depends(get_code_sessions_store)
]
HOLD_POLL_SECONDS = 2
HOLD_GONE = "gone"
# The wrapper may run its own script and hold one request to this origin. The blob frame
# inherits this policy together with its own, so it can load no more than the demo policy allows.
LINK_PAGE_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline' https:; style-src 'unsafe-inline' https:; "
    "img-src data: blob: https:; font-src data: https:; media-src data: blob: https:; "
    "connect-src 'self' https:; frame-src blob:; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'none'"
)
LINK_PAGE_SCRIPT = r"""(function () {
  var document_ = JSON.parse(document.getElementById('demo').textContent);
  var frame = document.getElementById('frame');
  frame.src = URL.createObjectURL(new Blob([document_], { type: 'text/html' }));
  var holdUrl = location.pathname.replace(/\/$/, '') + '/hold';
  var wait = function (ms) { return new Promise(function (done) { setTimeout(done, ms); }); };
  var gone = function () {
    frame.remove();
    document.getElementById('gone').hidden = false;
  };
  (async function hold() {
    for (;;) {
      try {
        var response = await fetch(holdUrl, { cache: 'no-store' });
        if (response.status === 404) return gone();
        if ((await response.text()).indexOf('__GONE__') !== -1) return gone();
      } catch (error) {}
      await wait(3000);
    }
  })();
})();""".replace("__GONE__", HOLD_GONE)


class DemoItem(BaseModel):
    id: str
    title: str
    state: DemoState
    error: str | None
    updated_at: str


class DemoDetail(DemoItem):
    html: str | None  # The last copy that passed its check, behind the frame policy.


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
    html = None if demo.html is None else demo_frame_document(demo.html)
    return DemoDetail(**demo_item(demo).model_dump(), html=html)


def link_page(title: str, html: str) -> str:
    """The page behind a demo's link. The demo runs in a sandboxed blob frame, so its own address
    holds no token and it cannot act as the app; the page's script holds one request open.
    """
    name = escape(title)
    document = json.dumps(demo_frame_document(html)).replace("<", "\\u003c")
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{name}</title>"
        "<style>html,body{margin:0;height:100%;background:#fff;font-family:sans-serif}"
        "iframe{display:block;border:0;width:100%;height:100%}"
        "p{padding:2rem;color:#555}</style>"
        f'<iframe id="frame" sandbox="allow-scripts" title="{name}"></iframe>'
        '<p id="gone" hidden>This demo was deleted.</p>'
        f'<script type="application/json" id="demo">{document}</script>'
        f"<script>{LINK_PAGE_SCRIPT}</script></html>"
    )


async def hold_open(demos: CodeDemoService, token: str) -> AsyncIterator[str]:
    """Nothing, for as long as the demo exists, so the open request keeps an idle backend running;
    the word `gone` when it is deleted. A stopping backend ends it without a word.
    """
    while not demos.closing.is_set():
        if await demos.store.by_link_token(token) is None:
            yield HOLD_GONE
            return
        with suppress(TimeoutError):
            await asyncio.wait_for(demos.closing.wait(), HOLD_POLL_SECONDS)


def link_headers() -> dict[str, str]:
    return {
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
    }


def link_not_found() -> PlainTextResponse:
    return PlainTextResponse(
        "Not found", status_code=404, headers={"Cache-Control": "no-store"}
    )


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
        return link_not_found()
    return HTMLResponse(
        link_page(demo.title, html),
        headers={**link_headers(), "Content-Security-Policy": LINK_PAGE_POLICY},
    )


@router.get(f"{DEMO_LINK_PATH}/{{token}}/hold", include_in_schema=False)
async def hold_demo_link(
    token: str, request: Request, demos: CodeDemoServiceDependency
):
    allowed = demo_link_allowed(request, request.app.state.settings)
    if not allowed or await demos.store.by_link_token(token) is None:
        return link_not_found()
    return StreamingResponse(
        hold_open(demos, token), media_type="text/plain", headers=link_headers()
    )
