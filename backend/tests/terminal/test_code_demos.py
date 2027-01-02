import asyncio
import base64
import json
import logging
import subprocess
import time
from collections.abc import Callable
from html import unescape
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import JsonValue

from backend.tests.terminal.test_code_agent_routes import (
    BASE_URL,
    DESKTOP_TOKEN,
    MCP_HEADERS,
    Backend,
    open_pane,
    pane_headers,
    rpc,
    rpc_result,
)
from backend.tests.terminal.test_code_agent_routes import client as client
from verstehen.app import create_app
from verstehen.config import TOKEN_COOKIE, Settings
from verstehen.jobs.workers.headless import (
    DEMO_FRAME_POLICY,
    DemoRunResult,
    demo_frame_document,
)
from verstehen.local.lifetime import Activity, ActivityMiddleware
from verstehen.local.server import check_demos_when_a_window_attaches
from verstehen.local.window_link import WindowLink, Windows
from verstehen.logs import HideDemoLinks
from verstehen.session.code_demos import (
    MAX_DEMO_BYTES,
    MAX_DEMOS_PER_SESSION,
    MAX_TESTED_DRAFTS,
)
from verstehen.session.events import Notification, Notifications, ShownDemo
from verstehen.store.code_demos import TooManyDemos
from verstehen.teaching.chat.demo_tool import DemoRefused

COOKIE = {"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"}
GOOD = "<!doctype html><title>t</title><p id=out>slope = 2</p>"
BROKEN = "<!doctype html><p>BROKEN</p>"
PNG = b"\x89PNG a screenshot"


class Window:
    """The check the window would run: BROKEN documents fail, and it can be absent."""

    def __init__(self) -> None:
        self.open = True
        self.checked: list[str] = []
        self.runs: list[tuple[str | None, bool]] = []  # (probe, screenshot)
        self.probe_value: JsonValue = None

    async def __call__(
        self, html: str, probe: str | None = None, screenshot: bool = False
    ) -> DemoRunResult | None:
        if not self.open:
            raise RuntimeError("No Verstehen window is open.")
        self.checked.append(html)
        self.runs.append((probe, screenshot))
        errors = ["ReferenceError: boom"] if "BROKEN" in html else []
        return DemoRunResult(
            console_errors=errors,
            probed=bool(probe),
            probe_result=self.probe_value,
            screenshot=base64.b64encode(PNG).decode() if screenshot else None,
        )


@pytest.fixture
def window(client: Backend) -> Window:
    window = Window()
    service = client.app.state.code_demo_service
    service.check = window
    client.app.state.terminal_service.set_api_port(8765)
    return window


def call_tool(
    client: Backend,
    name: str,
    arguments: dict[str, Any],
    *,
    external: bool = False,
    folder: Path | None = None,
) -> dict[str, Any]:
    """`folder` is the working folder an external agent's bridge reports."""
    working = {} if folder is None else {"X-Verstehen-Cwd": str(folder)}
    response = client.post(
        "/api/code/external/mcp" if external else "/api/code/mcp",
        content=rpc("tools/call", {"name": name, "arguments": arguments}),
        headers={**MCP_HEADERS, **(COOKIE if external else pane_headers()), **working},
    )
    assert response.status_code == 200
    return response.json()["result"] if external else rpc_result(response)


def answer(result: dict[str, Any]) -> str:
    return result["content"][0]["text"]


def show(client: Backend, **arguments: Any) -> dict[str, Any]:
    return call_tool(client, "show_demo", {"title": "Slope", **arguments})


def try_out(client: Backend, **arguments: Any) -> dict[str, Any]:
    return call_tool(client, "test_demo", {"title": "Slope", **arguments})


def code_sessions_of(client: Backend) -> list[dict[str, Any]]:
    sessions = client.get("/api/sessions", headers=COOKIE).json()["sessions"]
    return [session for session in sessions if session["kind"] == "code"]


def demos_of(client: Backend, session_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/code/sessions/{session_id}/demos", headers=COOKIE)
    assert response.status_code == 200
    return response.json()["demos"]


def detail_of(client: Backend, session_id: str, demo_id: str) -> dict[str, Any]:
    """The detail with `html` as the agent wrote it; the tab is served it behind the frame policy."""
    response = client.get(
        f"/api/code/sessions/{session_id}/demos/{demo_id}", headers=COOKIE
    )
    assert response.status_code == 200
    detail = response.json()
    if detail["html"] is not None:
        assert detail["html"].startswith(demo_frame_document(""))
        detail["html"] = detail["html"].removeprefix(demo_frame_document(""))
    return detail


def run_waiting_checks(client: Backend) -> None:
    client.run(client.app.state.code_demo_service.check_all_pending)


class OpenRequest:
    """One GET to the app that stays open until the browser leaves, as a browser tab does."""

    def __init__(self, app: Any, path: str, host: str = "127.0.0.1:8765") -> None:
        self.app = app
        self.messages: list[dict[str, Any]] = []
        self.arrived = asyncio.Event()
        self.left = asyncio.Event()
        self.scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", host.encode())],
            "client": ("127.0.0.1", 1),
            "server": ("127.0.0.1", 8765),
            "app": app,
        }

    async def receive(self) -> dict[str, Any]:
        await self.left.wait()
        return {"type": "http.disconnect"}

    async def send(self, message: dict[str, Any]) -> None:
        self.messages.append(message)
        if message["type"] == "http.response.start":
            self.arrived.set()

    async def open(self) -> None:
        """Return once the answer's headers are in, or it has ended."""
        self.task = asyncio.create_task(self.app(self.scope, self.receive, self.send))
        arrived = asyncio.create_task(self.arrived.wait())
        await asyncio.wait(
            {self.task, arrived}, timeout=5, return_when=asyncio.FIRST_COMPLETED
        )
        arrived.cancel()

    async def leave(self) -> None:
        self.left.set()
        await asyncio.wait_for(self.task, 5)

    @property
    def status(self) -> int:
        return next(m for m in self.messages if m["type"] == "http.response.start")[
            "status"
        ]

    @property
    def headers(self) -> dict[str, str]:
        start = next(m for m in self.messages if m["type"] == "http.response.start")
        return {k.decode().lower(): v.decode() for k, v in start["headers"]}

    @property
    def text(self) -> str:
        return b"".join(
            m.get("body", b"")
            for m in self.messages
            if m["type"] == "http.response.body"
        ).decode()


def visit(client: Backend, path: str, host: str = "127.0.0.1:8765") -> OpenRequest:
    """Open the link as a browser would, read what the page sends first, then leave."""

    async def scenario() -> OpenRequest:
        request = OpenRequest(client.app, path, host)
        await request.open()
        await request.leave()
        return request

    return client.run(scenario)


def demo_json(page: str) -> str:
    """The data the wrapper page carries for its script (the demo document, its state), as JSON text."""
    marker = '<script type="application/json" id="demo">'
    start = page.index(marker) + len(marker)
    return page[start : page.index("</script>", start)].replace("\\u003c", "<")


def link_of(text: str) -> str:
    return next(word for word in text.split() if "/demos/" in word)


def test_both_code_mcp_endpoints_offer_show_demo_with_its_runtime_contract_and_the_chat_agent_does_not(
    client: Backend, tmp_path: Path
):
    open_pane(client, tmp_path)
    embedded = client.post(
        "/api/code/mcp",
        content=rpc("tools/list"),
        headers={**MCP_HEADERS, **pane_headers()},
    )
    external = client.post(
        "/api/code/external/mcp",
        content=rpc("tools/list"),
        headers={**MCP_HEADERS, **COOKIE},
    )
    tools = {
        tool["name"]: tool
        for tool in rpc_result(embedded)["tools"] + external.json()["result"]["tools"]
    }
    assert "show_demo" in {tool["name"] for tool in rpc_result(embedded)["tools"]}
    assert "show_demo" in {tool["name"] for tool in external.json()["result"]["tools"]}
    description = tools["show_demo"]["description"]
    for rule in ('sandbox="allow-scripts"', "localStorage", "document.cookie", "https"):
        assert rule in description
    assert set(tools["show_demo"]["inputSchema"]["properties"]) == {
        "title",
        "html",
        "before",
        "after",
        "cwd",
    }
    assert set(tools["test_demo"]["inputSchema"]["properties"]) == {
        "title",
        "html",
        "before",
        "after",
        "probe",
        "cwd",
    }
    assert "test_demo" in description
    assert "screenshot" in tools["test_demo"]["description"]

    async def chat_tool_names() -> set[str]:
        built = await client.app.state.turn_service.build_chat_tools()
        return {tool.name for tool in built}

    assert not {"show_demo", "test_demo"} & client.run(chat_tool_names)


def test_an_embedded_agents_demo_goes_to_its_own_session_and_shows_in_the_tab(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    published = []
    client.app.state.notifications.publish = published.append

    result = show(client, html=GOOD)

    assert not result["isError"]
    assert "passed its check" in answer(result)
    assert window.checked == [demo_frame_document(GOOD)]
    assert DEMO_FRAME_POLICY in window.checked[0]
    (item,) = demos_of(client, session_id)
    assert (item["title"], item["state"], item["error"]) == ("Slope", "checked", None)
    assert detail_of(client, session_id, item["id"])["html"] == GOOD
    assert [(e.type, e.session_id) for e in published] == [
        ("code-demos-changed", session_id)
    ]
    assert "link_token" not in item


def test_a_demo_that_passed_names_itself_in_the_notification(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    published = []
    client.app.state.notifications.publish = published.append

    show(client, html=GOOD)
    show(client, html=GOOD + "<!-- v2 -->")

    (item,) = demos_of(client, session_id)
    assert [(e.session_id, e.demo) for e in published] == [
        (session_id, ShownDemo(id=item["id"], title="Slope"))
    ] * 2


def test_a_demo_that_failed_its_check_names_nothing_in_the_notification(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    published = []
    client.app.state.notifications.publish = published.append

    show(client, html=BROKEN)

    assert [(e.type, e.session_id, e.demo) for e in published] == [
        ("code-demos-changed", session_id, None)
    ]


def test_an_unchecked_demo_names_itself_only_when_its_check_passes_later(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False
    published = []
    client.app.state.notifications.publish = published.append
    show(client, html=GOOD)
    show(client, title="Broken one", html=BROKEN)
    assert [e.demo for e in published] == [None, None]

    published.clear()
    window.open = True
    run_waiting_checks(client)

    by_title = {item["title"]: item["id"] for item in demos_of(client, session_id)}
    assert [(e.session_id, e.demo) for e in published] == [
        (session_id, ShownDemo(id=by_title["Slope"], title="Slope")),
        (session_id, None),
    ]


def test_a_session_deleted_while_its_demo_is_checked_announces_nothing(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False
    show(client, html=GOOD)
    service = client.app.state.code_demo_service
    check = service.check

    async def deleted_meanwhile(html: str, *run: object):
        async with service.store.database.transaction() as connection:
            await connection.execute(
                "DELETE FROM code_demos WHERE session_id = ?", (session_id,)
            )
        return await check(html, *run)

    service.check = deleted_meanwhile
    published = []
    client.app.state.notifications.publish = published.append
    window.open = True
    run_waiting_checks(client)
    assert published == []


def test_a_new_notification_stream_never_replays_a_shown_demo():
    async def scenario() -> list[Notification | None]:
        notifications = Notifications()
        notifications.publish(
            Notification(
                type="code-demos-changed",
                session_id="s1",
                demo=ShownDemo(id="d1", title="Slope"),
            )
        )
        stream = notifications.subscribe()
        first = await anext(stream)
        notifications.close()
        return [first, *[event async for event in stream]]

    assert asyncio.run(scenario()) == [None]


def test_updating_a_demo_keeps_its_entry_and_the_list_is_newest_first(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, title="First", html=GOOD)
    show(client, title="Second", html=GOOD)
    show(client, title="First", html=GOOD + "<!-- v2 -->")
    items = demos_of(client, session_id)
    assert [item["title"] for item in items] == ["Second", "First"]
    assert detail_of(client, session_id, items[1]["id"])["html"].endswith("<!-- v2 -->")


def test_an_agent_fixes_a_demo_with_one_exact_edit(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)

    result = show(client, before="slope = 2", after="slope = 3")

    assert not result["isError"]
    (item,) = demos_of(client, session_id)
    assert detail_of(client, session_id, item["id"])["html"] == GOOD.replace("2", "3")


def test_an_edit_that_does_not_match_exactly_once_is_refused_and_changes_nothing(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD + "<p>x</p><p>x</p>")
    twice = show(client, before="<p>x</p>", after="y")
    missing = show(client, before="not in the demo", after="y")
    assert "matches 2 places" in answer(twice) and twice["isError"]
    assert "is not in the demo" in answer(missing) and missing["isError"]
    both = show(client, html=GOOD, before="x", after="y")
    nothing = show(client, before="x")
    assert both["isError"] and nothing["isError"]
    (item,) = demos_of(client, session_id)
    assert (
        detail_of(client, session_id, item["id"])["html"] == GOOD + "<p>x</p><p>x</p>"
    )
    assert show(client, title="Unknown", before="x", after="y")["isError"]


def test_a_failed_check_keeps_the_last_working_copy_and_the_draft_is_fixable_by_an_edit(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)

    rejected = show(client, html=BROKEN)

    assert not rejected["isError"]
    text = answer(rejected)
    assert "did not pass its check" in text
    assert "ReferenceError: boom" in text
    assert "last working copy is still the one shown" in text
    (item,) = demos_of(client, session_id)
    assert item["state"] == "rejected"
    assert "boom" in item["error"]
    assert detail_of(client, session_id, item["id"])["html"] == GOOD

    fixed = show(client, before="BROKEN", after="repaired")

    assert "passed its check" in answer(fixed)
    (item,) = demos_of(client, session_id)
    assert item["state"] == "checked"
    assert detail_of(client, session_id, item["id"])["html"] == BROKEN.replace(
        "BROKEN", "repaired"
    )


def test_a_rejected_first_draft_shows_nothing_but_can_still_be_fixed_by_an_edit(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)

    rejected = show(client, html=BROKEN)

    assert "Nothing is shown yet" in answer(rejected)
    (item,) = demos_of(client, session_id)
    assert item["state"] == "rejected"
    assert detail_of(client, session_id, item["id"])["html"] is None
    show(client, before="BROKEN", after="fine")
    (item,) = demos_of(client, session_id)
    assert item["state"] == "checked"


def test_without_a_window_the_demo_is_saved_unchecked_and_the_agent_gets_a_private_link(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False

    result = show(client, html=GOOD)

    text = answer(result)
    assert "without a check" in text and "has not been run" in text
    link = link_of(text)
    assert link.startswith("http://127.0.0.1:8765/demos/")
    assert len(link.rsplit("/", 1)[1]) >= 43
    (item,) = demos_of(client, session_id)
    assert item["state"] == "unchecked"
    assert detail_of(client, session_id, item["id"])["html"] is None
    page = visit(client, f"/demos/{link.rsplit('/', 1)[1]}")
    assert page.status == 200
    assert "slope = 2" in unescape(page.text)


def test_waiting_demos_are_checked_when_the_engine_is_back_and_a_failure_keeps_the_old_copy(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    window.open = False
    show(client, html=GOOD + "<!-- v2 -->")
    show(client, title="Broken one", html=BROKEN)
    by_title = {item["title"]: item for item in demos_of(client, session_id)}
    assert by_title["Slope"]["state"] == "unchecked"

    run_waiting_checks(client)
    assert {i["state"] for i in demos_of(client, session_id)} == {"unchecked"}

    window.open = True
    run_waiting_checks(client)

    after = {item["title"]: item for item in demos_of(client, session_id)}
    assert after["Slope"]["state"] == "checked"
    assert detail_of(client, session_id, after["Slope"]["id"])["html"].endswith(
        "v2 -->"
    )
    assert after["Broken one"]["state"] == "rejected"
    assert "boom" in after["Broken one"]["error"]
    assert detail_of(client, session_id, after["Broken one"]["id"])["html"] is None


def test_a_failed_deferred_check_never_replaces_the_last_working_copy(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    window.open = False
    show(client, html=BROKEN)
    window.open = True
    run_waiting_checks(client)
    (item,) = demos_of(client, session_id)
    assert item["state"] == "rejected"
    assert detail_of(client, session_id, item["id"])["html"] == GOOD


def wait_for(condition: Callable[[], bool]) -> None:
    for _ in range(200):
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("The condition never held.")


def test_the_background_recheck_runs_when_started_and_stops_at_an_engine_that_is_missing(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False
    show(client, title="One", html=GOOD)
    show(client, title="Two", html=GOOD)
    service = client.app.state.code_demo_service

    async def start() -> None:
        service.start_pending_checks()
        await service._rechecking

    client.run(start)
    assert window.checked == []
    assert {d["state"] for d in demos_of(client, session_id)} == {"unchecked"}

    window.open = True
    client.run(start)
    assert {d["state"] for d in demos_of(client, session_id)} == {"checked"}
    assert len(window.checked) == 2


def test_a_check_that_arrives_while_one_runs_is_not_lost(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False
    show(client, title="One", html=GOOD)
    service = client.app.state.code_demo_service
    started, release = asyncio.Event(), asyncio.Event()

    async def slow(document: str, *run: object) -> DemoRunResult | None:
        started.set()
        await release.wait()
        raise RuntimeError("No Verstehen window is open.")

    async def scenario() -> None:
        service.check = slow
        service.start_pending_checks()
        await started.wait()
        service.check = window
        window.open = True
        service.start_pending_checks()
        release.set()
        await service._rechecking

    client.run(scenario)
    assert {d["state"] for d in demos_of(client, session_id)} == {"checked"}


def test_testing_a_demo_answers_with_the_probe_result_and_a_screenshot_and_saves_nothing(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    published = []
    client.app.state.notifications.publish = published.append
    window.probe_value = {"slope": 2}

    result = try_out(client, html=GOOD, probe="slope()")

    assert not result["isError"]
    text, image = result["content"]
    assert "PASSED" in text["text"] and 'Probe result: {"slope": 2}' in text["text"]
    assert image["type"] == "image" and image["mimeType"] == "image/png"
    assert base64.b64decode(image["data"]) == PNG
    assert "structuredContent" not in result
    assert window.runs == [("slope()", True)]
    assert window.checked == [demo_frame_document(GOOD)]
    assert demos_of(client, session_id) == [] and published == []


def test_a_failed_test_lists_the_errors_and_a_long_probe_result_is_cut(
    client: Backend, tmp_path: Path, window: Window
):
    open_pane(client, tmp_path)
    window.probe_value = "x" * 5000

    result = try_out(client, html=BROKEN, probe="everything()")

    text = answer(result)
    assert not result["isError"]
    assert "FAILED: 1 console error" in text and "ReferenceError: boom" in text
    value = text.split("Probe result: ")[1].splitlines()[0]
    assert value == '"' + "x" * 3999 + "… (cut)"


def test_an_external_agents_test_creates_no_code_session(
    client: Backend, tmp_path: Path, window: Window
):
    project = tmp_path / "external"
    project.mkdir()
    published = []
    client.app.state.notifications.publish = published.append
    place = {"title": "Slope", "cwd": str(project)}

    tested = call_tool(client, "test_demo", {**place, "html": GOOD}, external=True)

    assert not tested["isError"] and "PASSED" in answer(tested)
    assert tested["content"][1]["type"] == "image"
    assert code_sessions_of(client) == [] and published == []

    shown = call_tool(client, "show_demo", place, external=True)

    assert "passed its check" in answer(shown)
    (session,) = code_sessions_of(client)
    (item,) = demos_of(client, session["id"])
    assert detail_of(client, session["id"], item["id"])["html"] == GOOD
    assert window.runs[-1] == (None, False)


def test_an_external_show_without_a_tested_draft_creates_no_code_session(
    client: Backend, tmp_path: Path, window: Window
):
    project = tmp_path / "external"
    project.mkdir()
    published = []
    client.app.state.notifications.publish = published.append

    refused = call_tool(
        client, "show_demo", {"title": "Slope", "cwd": str(project)}, external=True
    )

    assert refused["isError"] and "Send the complete `html`" in answer(refused)
    assert code_sessions_of(client) == [] and published == []
    assert window.checked == []


def test_a_tested_draft_is_edited_probed_again_and_shown_by_its_title_alone(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    try_out(client, html=GOOD)
    try_out(client, before="slope = 2", after="slope = 3")
    try_out(client, probe="another()")
    edited_draft = GOOD.replace("slope = 2", "slope = 3")
    assert window.checked[-1] == demo_frame_document(edited_draft)
    assert window.runs[-1] == ("another()", True)

    shown = show(client, before="slope = 3", after="slope = 4")

    assert "passed its check" in answer(shown)
    (item,) = demos_of(client, session_id)
    assert detail_of(client, session_id, item["id"])["html"] == edited_draft.replace(
        "slope = 3", "slope = 4"
    )
    assert window.runs[-1] == (None, False)
    again = show(client)
    assert again["isError"] and "Send the complete `html`" in answer(again)


def test_the_title_alone_shows_the_tested_draft_over_the_saved_demo(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    try_out(client, before="slope = 2", after="slope = 5")

    show(client)

    (item,) = demos_of(client, session_id)
    assert "slope = 5" in detail_of(client, session_id, item["id"])["html"]


def test_without_a_tested_draft_edits_start_from_the_saved_demo_and_a_title_alone_is_refused(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    try_out(client, html=BROKEN)
    client.app.state.code_demo_service._tested.clear()  # As after a restart.

    refused = show(client)

    assert refused["isError"] and "Send the complete `html`" in answer(refused)
    try_out(client, before="slope = 2", after="slope = 7")
    assert window.checked[-1] == demo_frame_document(GOOD.replace("2", "7"))
    nothing = try_out(client, title="Unknown")
    assert nothing["isError"] and "Send the complete `html`" in answer(nothing)
    (item,) = demos_of(client, session_id)
    assert detail_of(client, session_id, item["id"])["html"] == GOOD


def test_without_a_window_a_demo_is_not_reported_as_tested_and_the_draft_is_kept(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False

    result = try_out(client, html=GOOD)

    assert len(result["content"]) == 1
    text = answer(result)
    assert "could not be tested: no Verstehen window is open" in text
    assert "PASSED" not in text
    assert demos_of(client, session_id) == []
    window.open = True
    assert "PASSED" in answer(try_out(client))


def test_only_the_newest_tested_drafts_are_kept(
    client: Backend, tmp_path: Path, window: Window
):
    open_pane(client, tmp_path)
    for number in range(MAX_TESTED_DRAFTS):
        try_out(client, title=f"Demo {number}", html=GOOD)
    try_out(client, title="Demo 0")  # Testing again makes it the newest.

    try_out(client, title="One more", html=GOOD)

    assert not try_out(client, title="Demo 0")["isError"]
    assert try_out(client, title="Demo 1")["isError"]


def test_an_external_agent_names_its_project_directory_and_reuses_one_session(
    client: Backend, tmp_path: Path, window: Window
):
    project = tmp_path / "external"
    (project / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(project)], check=True)

    first = call_tool(
        client,
        "show_demo",
        {"title": "Slope", "html": GOOD, "cwd": str(project)},
        external=True,
    )
    second = call_tool(
        client,
        "show_demo",
        {"title": "Other", "html": GOOD, "cwd": str(project / "src")},
        external=True,
    )

    assert not first["isError"] and not second["isError"], (first, second)
    code_sessions = [
        s
        for s in client.get("/api/sessions", headers=COOKIE).json()["sessions"]
        if s["kind"] == "code"
    ]
    assert [s["title"] for s in code_sessions] == ["external"]
    assert {d["title"] for d in demos_of(client, code_sessions[0]["id"])} == {
        "Slope",
        "Other",
    }


def test_an_external_agent_reuses_the_code_session_a_project_already_has(
    client: Backend, tmp_path: Path, window: Window
):
    project = tmp_path / "existing"
    project.mkdir()
    created = client.post(
        "/api/code/sessions", json={"folder": str(project)}, headers=COOKIE
    ).json()
    call_tool(
        client,
        "show_demo",
        {"title": "Slope", "html": GOOD, "cwd": str(project)},
        external=True,
    )
    assert [d["title"] for d in demos_of(client, created["id"])] == ["Slope"]


def test_an_external_demo_without_a_cwd_goes_to_the_folder_its_agent_runs_in(
    client: Backend, tmp_path: Path, window: Window
):
    project = tmp_path / "existing"
    project.mkdir()
    created = client.post(
        "/api/code/sessions", json={"folder": str(project)}, headers=COOKIE
    ).json()
    demo = {"title": "Slope", "html": GOOD}
    result = call_tool(client, "show_demo", demo, external=True, folder=project)
    assert not result["isError"], answer(result)
    assert [d["title"] for d in demos_of(client, created["id"])] == ["Slope"]


def test_an_external_demo_without_a_usable_directory_is_refused(
    client: Backend, tmp_path: Path, window: Window
):
    for cwd in (None, "relative/dir", str(tmp_path / "missing")):
        arguments: dict[str, Any] = {"title": "Slope", "html": GOOD}
        if cwd is not None:
            arguments["cwd"] = cwd
        result = call_tool(client, "show_demo", arguments, external=True)
        assert result["isError"]
        assert "cwd" in answer(result)
    assert window.checked == []


def test_an_embedded_demo_ignores_a_cwd_and_stays_in_its_own_session(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD, cwd=str(tmp_path / "elsewhere"))
    assert [d["title"] for d in demos_of(client, session_id)] == ["Slope"]


def test_a_demo_over_the_size_bound_or_past_the_session_limit_is_refused(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    big = show(client, html="<p>" + "x" * MAX_DEMO_BYTES + "</p>")
    assert big["isError"] and "MiB" in answer(big)
    assert show(client, html="  ")["isError"]
    assert show(client, title="x" * 121, html=GOOD)["isError"]
    assert window.checked == []

    for number in range(MAX_DEMOS_PER_SESSION):
        assert not show(client, title=f"Demo {number}", html=GOOD)["isError"]
    over = show(client, title="One too many", html=GOOD)
    assert over["isError"] and "already has" in answer(over)
    assert not show(client, title="Demo 0", html=GOOD + "<!-- again -->")["isError"]
    assert len(demos_of(client, session_id)) == MAX_DEMOS_PER_SESSION


def test_demos_never_leave_the_device_and_sync_knows_nothing_of_them(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)

    async def synced() -> str:
        async with client.app.state.database.read() as connection:
            async with connection.execute(
                "SELECT group_concat(payload) FROM sync_log"
            ) as cursor:
                row = await cursor.fetchone()
        return row[0] or ""

    log = client.run(synced)
    assert GOOD not in log and "slope = 2" not in log
    assert "code_demos" not in log


def test_deleting_the_session_deletes_its_demos_and_ends_the_link(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False
    token = link_of(answer(show(client, html=GOOD))).rsplit("/", 1)[1]
    assert visit(client, f"/demos/{token}").status == 200

    assert (
        client.http.delete(f"/api/sessions/{session_id}", headers=COOKIE).status_code
        == 200
    )

    assert visit(client, f"/demos/{token}").status == 404
    assert client.run(client.app.state.code_demo_service.store.count, session_id) == 0


def test_a_demo_is_reachable_only_through_its_own_session(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    other = client.post(
        "/api/code/sessions", json={"folder": str(tmp_path)}, headers=COOKIE
    ).json()["id"]
    (item,) = demos_of(client, session_id)

    assert demos_of(client, other) == []
    for response in (
        client.get(f"/api/code/sessions/{other}/demos/{item['id']}", headers=COOKIE),
        client.get("/api/code/sessions/missing/demos", headers=COOKIE),
    ):
        assert response.status_code == 404


def test_the_demo_routes_need_the_window_cookie_and_the_pane_token_is_not_enough(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    for path in (
        f"/api/code/sessions/{session_id}/demos",
        f"/api/code/sessions/{session_id}/demos/anything",
    ):
        assert client.get(path).status_code == 403
        assert client.get(path, headers=pane_headers()).status_code == 403


def private_link(client: Backend, tmp_path: Path) -> tuple[str, str]:
    session_id, _ = open_pane(client, tmp_path)
    client.app.state.code_demo_service.check = Window()
    client.app.state.code_demo_service.check.open = False
    client.app.state.terminal_service.set_api_port(8765)
    text = answer(show(client, html=GOOD))
    return session_id, link_of(text).rsplit("/", 1)[1]


def test_the_link_page_runs_the_demo_in_a_sandbox_and_sets_nothing_in_the_browser(
    client: Backend, tmp_path: Path
):
    session_id, token = private_link(client, tmp_path)
    client.http.cookies.clear()

    page = visit(client, f"/demos/{token}")

    assert page.status == 200
    assert 'sandbox="allow-scripts"' in page.text
    assert "allow-same-origin" not in page.text
    assert "srcdoc" not in page.text
    assert "createObjectURL" in page.text
    assert token not in page.text
    shown = json.loads(demo_json(page.text))
    assert shown["document"] == demo_frame_document(GOOD)
    assert shown["revision"] == 1 and shown["poll_ms"] == 10_000
    assert page.headers["referrer-policy"] == "no-referrer"
    assert page.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in page.headers["content-security-policy"]
    assert "connect-src 'self' https:" in page.headers["content-security-policy"]
    assert "set-cookie" not in page.headers
    assert not client.http.cookies
    # The page grants no other route.
    for path in (
        f"/api/code/sessions/{session_id}",
        f"/api/code/sessions/{session_id}/demos",
        "/api/sessions",
        "/api/health",
    ):
        assert client.get(path).status_code in {401, 403}, path
    assert (
        client.post(
            "/api/code/mcp", content=rpc("tools/list"), headers=MCP_HEADERS
        ).status_code
        == 401
    )


def test_a_wrong_or_revoked_link_is_a_plain_404(client: Backend, tmp_path: Path):
    session_id, token = private_link(client, tmp_path)
    for candidate in (
        "wrong",
        token[:-1] + ("A" if token[-1] != "A" else "B"),
        token + "x",
        token.swapcase(),
    ):
        response = visit(client, f"/demos/{candidate}")
        assert response.status == 404
        assert response.text == "Not found"
        assert "set-cookie" not in response.headers
    client.http.delete(f"/api/sessions/{session_id}", headers=COOKIE)
    assert visit(client, f"/demos/{token}").status == 404


def test_a_demo_with_markup_cannot_break_out_of_the_link_page(
    client: Backend, tmp_path: Path
):
    open_pane(client, tmp_path)
    service = client.app.state.code_demo_service
    service.check = Window()
    service.check.open = False
    client.app.state.terminal_service.set_api_port(8765)
    hostile = '</script><script>alert(1)</script><!-- "><img src=x onerror=alert(2)>'
    text = answer(show(client, title='"><script>alert(1)</script>', html=hostile))
    page = visit(client, f"/demos/{link_of(text).rsplit('/', 1)[1]}")
    assert "<script>alert(1)" not in page.text
    assert "</script><script>alert" not in page.text
    assert "<img" not in page.text
    assert page.text.count("<iframe") == 1
    assert hostile in json.loads(demo_json(page.text))["document"]


def test_the_link_answers_only_a_loopback_host(client: Backend, tmp_path: Path):
    _, token = private_link(client, tmp_path)
    for host in ("127.0.0.1:8765", "localhost:8765", "[::1]:8765", "127.0.0.2"):
        assert visit(client, f"/demos/{token}", host).status == 200
    for host in (
        "example.com",
        "192.168.1.5:8765",
        "100.64.0.1",
        "evil.localhost",
        "0.0.0.0",
    ):
        assert visit(client, f"/demos/{token}", host).status == 404


def test_the_link_does_not_exist_in_server_mode(tmp_path: Path):
    (tmp_path / "data").mkdir()
    app = create_app(Settings(tmp_path / "data", server=True))
    with TestClient(app, base_url=BASE_URL) as http:
        assert http.get("/demos/anything").status_code == 404


def test_the_link_page_itself_finishes_loading(client: Backend, tmp_path: Path):
    _, token = private_link(client, tmp_path)
    activity = Activity()

    async def scenario() -> None:
        request = OpenRequest(
            ActivityMiddleware(client.app, activity), f"/demos/{token}"
        )
        request.scope["app"] = client.app
        await request.open()
        await asyncio.wait_for(request.task, 5)
        assert activity.in_flight == 0
        assert not request.messages[-1].get("more_body")

    client.run(scenario)


def link_status(client: Backend, token: str) -> dict[str, Any]:
    response = visit(client, f"/demos/{token}/status")
    assert response.status == 200
    return json.loads(response.text)


def test_the_status_route_answers_the_state_without_the_html_or_the_token(
    client: Backend, tmp_path: Path, window: Window
):
    open_pane(client, tmp_path)
    text = answer(show(client, html=GOOD))
    window.open = False
    token = link_of(answer(show(client, title="Later", html=GOOD))).rsplit("/", 1)[1]

    status = link_status(client, token)

    assert status == {"has_copy": True, "revision": 1}
    assert "passed" in text
    page = visit(client, f"/demos/{token}/status")
    assert token not in page.text and GOOD not in page.text
    assert page.headers["cache-control"] == "no-store"
    assert page.headers["content-type"].startswith("application/json")


def test_the_revision_stays_when_the_same_content_passes_its_check_later(
    client: Backend, tmp_path: Path, window: Window
):
    open_pane(client, tmp_path)
    window.open = False
    token = link_of(answer(show(client, html=GOOD))).rsplit("/", 1)[1]
    waiting = link_status(client, token)

    window.open = True
    run_waiting_checks(client)

    assert link_status(client, token) == waiting


def test_the_revision_grows_with_each_new_served_copy_and_not_with_a_rejected_draft(
    client: Backend, tmp_path: Path, window: Window
):
    open_pane(client, tmp_path)
    window.open = False
    token = link_of(answer(show(client, html=GOOD))).rsplit("/", 1)[1]
    first = link_status(client, token)

    show(client, html=GOOD + "<p>more</p>")
    second = link_status(client, token)
    window.open = True
    run_waiting_checks(client)
    show(client, html=BROKEN)

    assert second["revision"] == first["revision"] + 1
    assert link_status(client, token) == second


def test_a_demo_rejected_before_it_ever_passed_has_no_copy_to_show(
    client: Backend, tmp_path: Path, window: Window
):
    open_pane(client, tmp_path)
    window.open = False
    token = link_of(answer(show(client, html=BROKEN))).rsplit("/", 1)[1]
    window.open = True
    run_waiting_checks(client)

    assert link_status(client, token)["has_copy"] is False
    page = visit(client, f"/demos/{token}")
    assert page.status == 200
    assert json.loads(demo_json(page.text))["document"] is None


def test_the_status_of_a_deleted_demo_is_a_plain_404(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, token = private_link(client, tmp_path)
    client.http.delete(f"/api/sessions/{session_id}", headers=COOKIE)

    response = visit(client, f"/demos/{token}/status")

    assert response.status == 404 and response.text == "Not found"


def test_the_status_of_a_wrong_link_or_host_is_a_plain_404(
    client: Backend, tmp_path: Path
):
    _, token = private_link(client, tmp_path)
    for path, host in (
        ("/demos/wrong/status", "127.0.0.1:8765"),
        (f"/demos/{token}/status", "example.com"),
        (f"/demos/{token}x/status", "127.0.0.1:8765"),
    ):
        response = visit(client, path, host)
        assert response.status == 404 and response.text == "Not found"
        assert "set-cookie" not in response.headers


def test_a_status_poll_ends_at_once_so_the_idle_timer_is_the_only_thing_it_touches(
    client: Backend, tmp_path: Path
):
    _, token = private_link(client, tmp_path)
    activity = Activity()
    activity.last -= 100

    async def scenario() -> None:
        request = OpenRequest(
            ActivityMiddleware(client.app, activity), f"/demos/{token}/status"
        )
        request.scope["app"] = client.app
        await request.open()
        await asyncio.wait_for(request.task, 5)
        assert activity.in_flight == 0
        assert activity.idle_seconds() < 50

    client.run(scenario)


def test_the_access_log_never_holds_a_demo_link_token():
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:1", "GET", "/demos/SECRET_token-123?x=1", "1.1", 200),
        None,
    )
    assert HideDemoLinks().filter(record)
    assert "SECRET" not in record.getMessage()
    assert "/demos/…?x=1" in record.getMessage()


def test_the_access_log_drops_the_link_pages_status_polls():
    def record(path: str) -> logging.LogRecord:
        return logging.LogRecord(
            "uvicorn.access",
            logging.INFO,
            __file__,
            1,
            '%s - "%s %s HTTP/%s" %d',
            ("127.0.0.1:1", "GET", path, "1.1", 200),
            None,
        )

    assert not HideDemoLinks().filter(record("/demos/SECRET_token-123/status"))
    assert HideDemoLinks().filter(record("/demos/SECRET_token-123"))
    assert HideDemoLinks().filter(record("/api/status"))


def test_concurrent_calls_cannot_pass_the_session_limit_but_updates_still_work(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    for number in range(MAX_DEMOS_PER_SESSION - 3):
        show(client, title=f"Demo {number}", html=GOOD)
    service = client.app.state.code_demo_service
    started = 0
    everyone_checking = asyncio.Event()
    release = asyncio.Event()

    async def gated(document: str, *run: object) -> DemoRunResult | None:
        nonlocal started
        started += 1
        if started == 8:
            everyone_checking.set()
        await release.wait()
        return DemoRunResult()

    async def scenario() -> list[object]:
        service.check = gated
        calls = [
            asyncio.create_task(service.show(session_id, f"New {n}", GOOD, None, None))
            for n in range(8)
        ]
        await everyone_checking.wait()
        release.set()
        return await asyncio.gather(*calls, return_exceptions=True)

    results = client.run(scenario)

    assert sum(isinstance(r, DemoRefused) for r in results) == 5
    assert client.run(service.store.count, session_id) == MAX_DEMOS_PER_SESSION
    service.check = window
    assert not show(client, title="Demo 0", html=GOOD + "<!-- again -->")["isError"]
    assert client.run(service.store.count, session_id) == MAX_DEMOS_PER_SESSION


def test_the_store_refuses_a_new_title_at_the_limit_and_keeps_the_session_unchanged(
    client: Backend, tmp_path: Path
):
    session_id, _ = open_pane(client, tmp_path)
    store = client.app.state.code_demo_service.store

    async def scenario() -> None:
        for title in ("a", "b"):
            await store.save(
                session_id, title, html=GOOD, draft=None, draft_error=None, limit=2
            )
        with pytest.raises(TooManyDemos):
            await store.save(
                session_id, "c", html=GOOD, draft=None, draft_error=None, limit=2
            )
        again = await store.save(
            session_id, "a", html=BROKEN, draft=None, draft_error=None, limit=2
        )
        assert again is not None and again.html == BROKEN
        assert await store.count(session_id) == 2

    client.run(scenario)


def test_attaching_a_window_starts_the_waiting_checks(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False
    show(client, html=GOOD)
    (item,) = demos_of(client, session_id)
    assert item["state"] == "unchecked"
    windows = Windows()

    async def current_loop() -> asyncio.AbstractEventLoop:
        return asyncio.get_running_loop()

    check_demos_when_a_window_attaches(windows, client.app, client.run(current_loop))
    window.open = True

    windows.attach(WindowLink("window", lambda message: None))

    wait_for(lambda: demos_of(client, session_id)[0]["state"] == "checked")
    assert window.checked[-1] == demo_frame_document(GOOD)


def test_a_window_attaching_before_the_unchecked_save_commits_still_gets_the_demo_checked(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    service = client.app.state.code_demo_service
    attached = False

    async def window_attaching_during_the_check(
        document: str, *run: object
    ) -> DemoRunResult | None:
        nonlocal attached
        if not attached:
            attached = True
            service.start_pending_checks()  # The attach trigger: nothing is saved yet.
            await service._rechecking
            raise RuntimeError("The window attached too late for this call.")
        return await window(document)

    service.check = window_attaching_during_the_check

    assert "without a check" in answer(show(client, html=GOOD))

    wait_for(lambda: demos_of(client, session_id)[0]["state"] == "checked")


def test_a_failing_engine_is_tried_once_per_unchecked_save_and_not_in_a_loop(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False
    calls = 0
    service = client.app.state.code_demo_service

    async def failing(document: str, *run: object) -> DemoRunResult | None:
        nonlocal calls
        calls += 1
        raise RuntimeError("No engine.")

    service.check = failing
    show(client, html=GOOD)

    async def settle() -> None:
        await service._rechecking
        await asyncio.sleep(0.1)

    client.run(settle)

    assert calls == 2  # the agent's own check, then one sweep
    assert demos_of(client, session_id)[0]["state"] == "unchecked"


def test_a_window_that_attaches_before_the_app_has_started_is_ignored():
    windows = Windows()

    async def scenario() -> None:
        check_demos_when_a_window_attaches(
            windows, FastAPI(), asyncio.get_running_loop()
        )
        windows.attach(WindowLink("window", lambda message: None))
        await asyncio.sleep(0.05)

    asyncio.run(scenario())


def test_a_demo_checks_again_when_the_settings_change_or_chromium_arrives(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    window.open = False
    show(client, html=GOOD)
    window.open = True

    saved = client.http.put("/api/settings", json={}, headers=COOKIE)
    assert saved.status_code == 200

    wait_for(lambda: demos_of(client, session_id)[0]["state"] == "checked")


def test_a_finished_chromium_download_starts_the_waiting_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    """A mocked driver installs the browser; the app's own wiring must then start the sweep."""
    from verstehen.jobs.workers import browser

    (tmp_path / "data").mkdir()
    app = create_app(Settings(tmp_path / "data", token=DESKTOP_TOKEN))

    class Driver:
        returncode = 0

        def __init__(self) -> None:
            self.stdout = asyncio.StreamReader()
            self.stdout.feed_eof()

        async def wait(self) -> int:
            return 0

    async def install(*args: Any, **kwargs: Any) -> Driver:
        path = browser.downloaded_browser(tmp_path / "data")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\nexit 0\n")
        path.chmod(0o700)
        return Driver()

    monkeypatch.setattr(browser.asyncio, "create_subprocess_exec", install)
    with TestClient(app, base_url=BASE_URL) as http:
        sweeps: list[int] = []
        app.state.code_demo_service.start_pending_checks = lambda: sweeps.append(1)
        download = app.state.browser_download_service

        async def scenario() -> None:
            assert sweeps == []
            download.start()
            assert download.task is not None
            await download.task

        Backend(app, http).run(scenario)

        assert download.progress.state == "complete"
        assert sweeps == [1]


def csp_sources(policy: str) -> dict[str, set[str]]:
    directives = (part.split() for part in policy.split(";") if part.strip())
    return {name: set(sources) for name, *sources in directives}


def test_the_desktop_page_policy_is_never_stricter_than_the_demo_policy():
    """A demo's frame inherits the page's policy, so what the check allows must load in the tab."""
    from verstehen.app import DESKTOP_CSP

    page, demo = csp_sources(DESKTOP_CSP), csp_sources(DEMO_FRAME_POLICY)
    for name, sources in demo.items():
        if name in {"base-uri", "form-action"} or sources == {"'none'"}:
            continue
        allowed = page.get(name, page["default-src"])
        assert sources <= allowed, (
            f"{name}: the page allows {allowed}, the demo {sources}"
        )
