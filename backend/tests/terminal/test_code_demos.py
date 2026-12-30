import asyncio
import logging
import subprocess
from html import unescape
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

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
from verstehen.jobs.workers.headless import DemoRunResult
from verstehen.local.lifetime import Activity, ActivityMiddleware
from verstehen.logs import HideDemoLinks
from verstehen.session.code_demos import MAX_DEMO_BYTES, MAX_DEMOS_PER_SESSION

COOKIE = {"Cookie": f"{TOKEN_COOKIE}={DESKTOP_TOKEN}"}
GOOD = "<!doctype html><title>t</title><p id=out>slope = 2</p>"
BROKEN = "<!doctype html><p>BROKEN</p>"


class Window:
    """The check the window would run: BROKEN documents fail, and it can be absent."""

    def __init__(self) -> None:
        self.open = True
        self.checked: list[str] = []

    async def __call__(self, html: str) -> DemoRunResult | None:
        if not self.open:
            raise RuntimeError("No Verstehen window is open.")
        self.checked.append(html)
        if "BROKEN" in html:
            return DemoRunResult(console_errors=["ReferenceError: boom"])
        return DemoRunResult()


@pytest.fixture
def window(client: Backend) -> Window:
    window = Window()
    service = client.app.state.code_demo_service
    service.check = window
    client.app.state.terminal_service.set_api_port(8765)
    return window


def call_tool(
    client: Backend, name: str, arguments: dict[str, Any], *, external: bool = False
) -> dict[str, Any]:
    response = client.post(
        "/api/code/external/mcp" if external else "/api/code/mcp",
        content=rpc("tools/call", {"name": name, "arguments": arguments}),
        headers={**MCP_HEADERS, **(COOKIE if external else pane_headers())},
    )
    assert response.status_code == 200
    return response.json()["result"] if external else rpc_result(response)


def answer(result: dict[str, Any]) -> str:
    return result["content"][0]["text"]


def show(client: Backend, **arguments: Any) -> dict[str, Any]:
    return call_tool(client, "show_demo", {"title": "Slope", **arguments})


def demos_of(client: Backend, session_id: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/code/sessions/{session_id}/demos", headers=COOKIE)
    assert response.status_code == 200
    return response.json()["demos"]


def detail_of(client: Backend, session_id: str, demo_id: str) -> dict[str, Any]:
    response = client.get(
        f"/api/code/sessions/{session_id}/demos/{demo_id}", headers=COOKIE
    )
    assert response.status_code == 200
    return response.json()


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
        if message["type"] == "http.response.body" and message.get("body"):
            self.arrived.set()

    async def open(self) -> None:
        """Return once the answer has begun, or has ended."""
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

    async def chat_tool_names() -> set[str]:
        built = await client.app.state.turn_service.build_chat_tools()
        return {tool.name for tool in built}

    assert "show_demo" not in client.run(chat_tool_names)


def test_an_embedded_agents_demo_goes_to_its_own_session_and_shows_in_the_tab(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    published = []
    client.app.state.notifications.publish = published.append

    result = show(client, html=GOOD)

    assert not result["isError"]
    assert "passed its check" in answer(result)
    assert window.checked == [GOOD]
    (item,) = demos_of(client, session_id)
    assert (item["title"], item["state"], item["error"]) == ("Slope", "checked", None)
    assert detail_of(client, session_id, item["id"])["html"] == GOOD
    assert [(e.type, e.session_id) for e in published] == [
        ("code-demos-changed", session_id)
    ]
    assert "link_token" not in item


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


def test_the_check_runs_when_a_window_next_opens_and_a_failure_keeps_the_old_copy(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    window.open = False
    show(client, html=GOOD + "<!-- v2 -->")
    show(client, title="Broken one", html=BROKEN)
    by_title = {item["title"]: item for item in demos_of(client, session_id)}
    assert by_title["Slope"]["state"] == "unchecked"

    path = f"/api/code/sessions/{session_id}/demos/{by_title['Slope']['id']}/check"
    still_closed = client.post(path, headers=COOKIE)
    assert still_closed.json()["state"] == "unchecked"

    window.open = True
    passed = client.post(path, headers=COOKIE)
    assert passed.json()["state"] == "checked"
    assert detail_of(client, session_id, by_title["Slope"]["id"])["html"].endswith(
        "v2 -->"
    )

    broken = client.post(
        f"/api/code/sessions/{session_id}/demos/{by_title['Broken one']['id']}/check",
        headers=COOKIE,
    )
    assert broken.json()["state"] == "rejected"
    assert "boom" in broken.json()["error"]
    assert detail_of(client, session_id, by_title["Broken one"]["id"])["html"] is None


def test_a_failed_deferred_check_never_replaces_the_last_working_copy(
    client: Backend, tmp_path: Path, window: Window
):
    session_id, _ = open_pane(client, tmp_path)
    show(client, html=GOOD)
    window.open = False
    show(client, html=BROKEN)
    window.open = True
    (item,) = demos_of(client, session_id)
    client.post(
        f"/api/code/sessions/{session_id}/demos/{item['id']}/check", headers=COOKIE
    )
    (item,) = demos_of(client, session_id)
    assert item["state"] == "rejected"
    assert detail_of(client, session_id, item["id"])["html"] == GOOD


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
        client.post(
            f"/api/code/sessions/{other}/demos/{item['id']}/check", headers=COOKIE
        ),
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
    assert (
        client.post(
            f"/api/code/sessions/{session_id}/demos/x/check", headers=pane_headers()
        ).status_code
        == 403
    )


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
    assert "srcdoc=" in page.text
    assert page.headers["referrer-policy"] == "no-referrer"
    assert page.headers["cache-control"] == "no-store"
    assert "default-src 'none'" in page.headers["content-security-policy"]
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


def test_a_demo_with_markup_cannot_break_out_of_its_frame_attribute(
    client: Backend, tmp_path: Path
):
    open_pane(client, tmp_path)
    service = client.app.state.code_demo_service
    service.check = Window()
    service.check.open = False
    client.app.state.terminal_service.set_api_port(8765)
    text = answer(
        show(
            client,
            title='"><script>alert(1)</script>',
            html='"><script>alert(1)</script><p title="&amp;">',
        )
    )
    page = visit(client, f"/demos/{link_of(text).rsplit('/', 1)[1]}")
    assert "<script>alert(1)</script>" not in page.text
    assert page.text.count("<iframe") == 1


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


def test_the_open_link_keeps_the_backend_busy_until_the_browser_leaves(
    client: Backend, tmp_path: Path
):
    _, token = private_link(client, tmp_path)
    activity = Activity()

    async def scenario() -> None:
        request = OpenRequest(
            ActivityMiddleware(client.app, activity), f"/demos/{token}"
        )
        request.scope["app"] = client.app
        await request.open()
        await asyncio.sleep(0.05)
        assert not request.task.done() and activity.in_flight == 1
        await request.leave()
        assert activity.in_flight == 0

    client.run(scenario)


def test_the_open_link_ends_with_its_demo(
    client: Backend, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    from verstehen.api import code_demos

    monkeypatch.setattr(code_demos, "KEEP_OPEN_SECONDS", 0.05)
    session_id, token = private_link(client, tmp_path)
    activity = Activity()

    async def scenario() -> None:
        request = OpenRequest(
            ActivityMiddleware(client.app, activity), f"/demos/{token}"
        )
        request.scope["app"] = client.app
        await request.open()
        assert activity.in_flight == 1
        async with client.app.state.database.transaction() as connection:
            await connection.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
        await asyncio.wait_for(request.task, 5)
        assert activity.in_flight == 0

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
