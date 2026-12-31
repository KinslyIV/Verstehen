"""The Demos tab's routes (window cookie) and the private browser link (its token is the credential)."""

import json
from html import escape
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse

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
STATUS_POLL_SECONDS = 10
# The wrapper may run its own script and ask this origin for the demo's status. The blob frame
# inherits this policy together with its own, so it can load no more than the demo policy allows.
LINK_PAGE_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline' https:; style-src 'unsafe-inline' https:; "
    "img-src data: blob: https:; font-src data: https:; media-src data: blob: https:; "
    "connect-src 'self' https:; frame-src blob:; frame-ancestors 'none'; base-uri 'none'; "
    "form-action 'none'"
)
# Polls the status route. A new served copy reloads the page; a demo with no working copy or a
# deleted one removes the frame and says so; no answer from the backend changes nothing.
LINK_PAGE_SCRIPT = r"""(function () {
  var shown = JSON.parse(document.getElementById('demo').textContent);
  var frame = document.getElementById('frame');
  var note = document.getElementById('note');
  var address = '';
  var statusUrl = location.pathname.replace(/\/$/, '') + '/status';
  var say = function (text) {
    frame.remove();
    URL.revokeObjectURL(address);
    note.textContent = text;
    note.hidden = false;
  };
  if (shown.document === null) say('This demo failed its check.');
  else {
    address = URL.createObjectURL(new Blob([shown.document], { type: 'text/html' }));
    frame.src = address;
  }
  var wait = function (ms) { return new Promise(function (done) { setTimeout(done, ms); }); };
  (async function poll() {
    for (;;) {
      await wait(shown.poll_ms);
      try {
        var response = await fetch(statusUrl, { cache: 'no-store' });
        if (response.status === 404) return say('This demo was deleted.');
        if (!response.ok) continue;
        var status = await response.json();
        if (!status.has_copy) say('This demo failed its check.');
        else if (status.revision !== shown.revision) return location.reload();
      } catch (error) {}
    }
  })();
})();"""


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


def link_page(demo: CodeDemo) -> str:
    """The page behind a demo's link. The sandboxed blob frame's address holds no token, and the
    page's script polls for a newer copy. With no copy to show, it says the demo failed its check.
    """
    html = demo.shown
    name = escape(demo.title)
    shown = {
        "document": None if html is None else demo_frame_document(html),
        "revision": demo.revision,
        "poll_ms": int(STATUS_POLL_SECONDS * 1000),
    }
    data = json.dumps(shown).replace("<", "\\u003c")
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{name}</title>"
        "<style>html,body{margin:0;height:100%;background:#fff;font-family:sans-serif}"
        "iframe{display:block;border:0;width:100%;height:100%}[hidden]{display:none}"
        "p{padding:2rem;color:#555}</style>"
        f'<iframe id="frame" sandbox="allow-scripts" title="{name}"></iframe>'
        '<p id="note" hidden></p>'
        f'<script type="application/json" id="demo">{data}</script>'
        f"<script>{LINK_PAGE_SCRIPT}</script></html>"
    )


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
    if demo is None:
        return link_not_found()
    return HTMLResponse(
        link_page(demo),
        headers={**link_headers(), "Content-Security-Policy": LINK_PAGE_POLICY},
    )


@router.get(f"{DEMO_LINK_PATH}/{{token}}/status", include_in_schema=False)
async def demo_link_status(
    token: str, request: Request, demos: CodeDemoServiceDependency
):
    allowed = demo_link_allowed(request, request.app.state.settings)
    status = await demos.store.link_status(token) if allowed else None
    if status is None:
        return link_not_found()
    return JSONResponse(status.model_dump(), headers=link_headers())
