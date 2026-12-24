import asyncio
import base64
import json
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest
from pydantic import JsonValue

from verstehen.plugins.core import CORE_PLUGINS
from verstehen.plugins.service import PluginService
from verstehen.store.plugins import PluginsStore

PLUGIN_ID = "drawing-pad"
TINY_PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01"
    b"\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _service(tmp_path: Path, events: list[tuple[str, str, Any]]) -> PluginService:
    return PluginService(
        PluginsStore(tmp_path),
        tmp_path / "plugins",
        "0.3.10",
        True,
        lambda: None,
        lambda plugin_id, topic, data: events.append((plugin_id, topic, data)),
        core_plugins=CORE_PLUGINS,
    )


@asynccontextmanager
async def _running_pad(
    tmp_path: Path, events: list[tuple[str, str, Any]]
) -> AsyncIterator[tuple[PluginService, httpx.AsyncClient, str]]:
    """The enabled plugin, a client for its LAN server, and the pad's token."""
    service = _service(tmp_path, events)
    await service.discover()
    await service.set_enabled(PLUGIN_ID, True)
    await service.settled()
    try:
        status = await service.call(PLUGIN_ID, "status", None)
        assert isinstance(status, dict)
        token = str(status["url"]).split("token=", 1)[1]
        base_url = f"http://127.0.0.1:{status['port']}"
        async with httpx.AsyncClient(base_url=base_url) as client:
            yield service, client, token
    finally:
        await service.set_enabled(PLUGIN_ID, False)
        await service.settled()
        await service.close()


def test_drawing_pad_discovers_as_disabled_core_plugin(tmp_path: Path):
    async def scenario():
        service = _service(tmp_path, [])
        await service.discover()
        listed = {plugin.id: plugin for plugin in service.installed()}
        assert PLUGIN_ID in listed
        assert listed[PLUGIN_ID].core is True
        assert listed[PLUGIN_ID].enabled is False
        assert listed[PLUGIN_ID].status == "disabled"

    asyncio.run(scenario())


def test_drawing_pad_serves_token_protected_pad_and_delivers_png(tmp_path: Path):
    async def scenario():
        events: list[tuple[str, str, Any]] = []
        service = _service(tmp_path, events)
        await service.discover()
        await service.set_enabled(PLUGIN_ID, True)
        await service.settled()
        try:
            status = await service.call(PLUGIN_ID, "status", None)
            assert isinstance(status, dict)
            port = status["port"]
            assert isinstance(port, int) and port > 0
            qr_svg = str(status["qrSvg"])
            assert (
                "<svg" in qr_svg and 'viewBox="' in qr_svg and 'width="' not in qr_svg
            )
            token = str(status["url"]).split("token=", 1)[1]

            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
                bad = await client.get("/api/health")
                assert bad.status_code == 403

                ok = await client.get("/api/health", params={"token": token})
                assert ok.status_code == 200
                assert ok.json() == {"ok": True}

                not_png = await client.post(
                    "/api/send",
                    headers={"X-Drawing-Pad-Token": token},
                    content=b"not a png",
                )
                assert not_png.status_code == 400

                send_task = asyncio.create_task(
                    client.post(
                        "/api/send",
                        headers={"X-Drawing-Pad-Token": token},
                        content=TINY_PNG,
                    )
                )
                for _ in range(100):
                    if events:
                        break
                    await asyncio.sleep(0.01)
                assert len(events) == 1
                plugin_id, topic, payload = events[0]
                assert plugin_id == PLUGIN_ID
                assert topic == "drawing-received"
                drawing_id = payload["id"]

                fetched = await service.call(PLUGIN_ID, "get_drawing", drawing_id)
                assert isinstance(fetched, dict)
                assert base64.b64decode(str(fetched["base64"])) == TINY_PNG

                ack = await service.call(
                    PLUGIN_ID,
                    "ack_drawing",
                    {"id": drawing_id, "ok": True, "target": "question"},
                )
                assert ack == {"acknowledged": True}

                response = await send_task
                assert response.status_code == 200
                assert response.json() == {"ok": True, "target": "question"}

                rotated = await service.call(PLUGIN_ID, "rotate_token", None)
                assert isinstance(rotated, dict)
                new_token = str(rotated["url"]).split("token=", 1)[1]
                assert new_token != token
                assert (
                    await client.get("/api/health", params={"token": token})
                ).status_code == 403
                assert (
                    await client.get("/api/health", params={"token": new_token})
                ).status_code == 200

            saved = await service.call(
                PLUGIN_ID, "save_settings", {"port": 0, "host": "100.64.0.10"}
            )
            assert isinstance(saved, dict) and "error" not in saved
            assert saved["settings"] == {"port": 0, "host": "100.64.0.10"}
            saved_status = saved["status"]
            assert isinstance(saved_status, dict)
            assert saved_status["host"] == "100.64.0.10"
        finally:
            await service.set_enabled(PLUGIN_ID, False)
            await service.settled()
            await service.close()

    asyncio.run(scenario())


def test_drawing_pad_reports_desktop_rejection_to_tablet(tmp_path: Path):
    async def scenario():
        events: list[tuple[str, str, Any]] = []
        service = _service(tmp_path, events)
        await service.discover()
        await service.set_enabled(PLUGIN_ID, True)
        await service.settled()
        try:
            status = await service.call(PLUGIN_ID, "status", None)
            assert isinstance(status, dict)
            port = status["port"]
            token = str(status["url"]).split("token=", 1)[1]

            async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}") as client:
                send_task = asyncio.create_task(
                    client.post(
                        "/api/send",
                        headers={"X-Drawing-Pad-Token": token},
                        content=TINY_PNG,
                    )
                )
                for _ in range(100):
                    if events:
                        break
                    await asyncio.sleep(0.01)
                drawing_id = events[0][2]["id"]
                await service.call(
                    PLUGIN_ID,
                    "ack_drawing",
                    {
                        "id": drawing_id,
                        "ok": False,
                        "reason": "Open a session in Verstehen to attach a drawing.",
                    },
                )
                response = await send_task
                assert response.status_code == 409
                assert response.json() == {
                    "ok": False,
                    "error": "Open a session in Verstehen to attach a drawing.",
                }
        finally:
            await service.set_enabled(PLUGIN_ID, False)
            await service.settled()
            await service.close()

    asyncio.run(scenario())


def test_drawing_pad_falls_back_when_configured_port_is_in_use(tmp_path: Path):
    async def scenario():
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        blocker.bind(("0.0.0.0", 0))
        blocker.listen(1)
        busy_port = int(blocker.getsockname()[1])
        data_dir = tmp_path / "plugins" / PLUGIN_ID / "data"
        data_dir.mkdir(parents=True)
        (data_dir / "settings.json").write_text(
            json.dumps({"port": busy_port, "host": ""}), encoding="utf-8"
        )
        service = _service(tmp_path, [])
        try:
            await service.discover()
            await service.set_enabled(PLUGIN_ID, True)
            await service.settled()
            listed = {plugin.id: plugin for plugin in service.installed()}
            assert listed[PLUGIN_ID].status == "active"
            status = await service.call(PLUGIN_ID, "status", None)
            assert isinstance(status, dict)
            assert status["port"] != busy_port
            assert f"Configured port {busy_port}" in str(status["portWarning"])
        finally:
            await service.set_enabled(PLUGIN_ID, False)
            await service.settled()
            await service.close()
            blocker.close()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("header", "target"),
    [
        (None, "lesson"),
        ("lesson", "lesson"),
        ("side-chat", "side-chat"),
        ("notes", "notes"),
        ("elsewhere", "lesson"),
    ],
)
def test_drawing_pad_forwards_the_chosen_target(
    tmp_path: Path, header: str | None, target: str
):
    async def scenario():
        events: list[tuple[str, str, Any]] = []
        async with _running_pad(tmp_path, events) as (service, client, token):
            headers = {"X-Drawing-Pad-Token": token}
            if header:
                headers["X-Drawing-Pad-Target"] = header
            send = asyncio.create_task(
                client.post("/api/send", headers=headers, content=TINY_PNG)
            )
            while not events:
                await asyncio.sleep(0.01)
            payload = events[0][2]
            assert payload["target"] == target
            drawing = await service.call(PLUGIN_ID, "get_drawing", payload["id"])
            assert isinstance(drawing, dict) and drawing["target"] == target
            await service.call(
                PLUGIN_ID,
                "ack_drawing",
                {"id": payload["id"], "ok": True, "target": target},
            )
            assert (await send).json() == {"ok": True, "target": target}

    asyncio.run(asyncio.wait_for(scenario(), 20))


IMAGE_ITEM: dict[str, JsonValue] = {
    "kind": "image",
    "mimeType": "image/png",
    "dataUrl": "data:image/png;base64,AA==",
    "width": 40,
    "height": 20,
    "label": "Figure",
}
MERMAID_ITEM: dict[str, JsonValue] = {
    "kind": "mermaid",
    "source": "graph LR\n A --> B",
    "svgDataUrl": "data:image/svg+xml,%3Csvg%2F%3E",
}


async def _next_item(lines: AsyncIterator[str]) -> dict[str, Any]:
    async for line in lines:
        if line.startswith("data: "):
            return json.loads(line.removeprefix("data: "))
    raise AssertionError("The event stream ended without an item.")


def test_pushed_figures_reach_every_open_pad_until_the_link_is_rotated(tmp_path: Path):
    async def scenario():
        async with _running_pad(tmp_path, []) as (service, client, token):
            assert (await client.get("/api/events")).status_code == 403
            assert (
                await client.get("/api/events", params={"token": "wrong"})
            ).status_code == 403
            assert await service.call(PLUGIN_ID, "push_to_pad", IMAGE_ITEM) == {
                "ok": True,
                "clients": 0,
            }
            query = client.stream("GET", "/api/events", params={"token": token})
            header = client.stream(
                "GET", "/api/events", headers={"X-Drawing-Pad-Token": token}
            )
            async with query as first, header as second:
                assert first.headers["content-type"].startswith("text/event-stream")
                pads = [first.aiter_lines(), second.aiter_lines()]
                for pad in pads:
                    assert await anext(pad) == ": connected"
                pushed = await service.call(PLUGIN_ID, "push_to_pad", IMAGE_ITEM)
                assert pushed == {"ok": True, "clients": 2}
                await service.call(PLUGIN_ID, "push_to_pad", MERMAID_ITEM)
                for pad in pads:
                    assert await _next_item(pad) == {**IMAGE_ITEM, "id": 2}
                    assert await _next_item(pad) == {**MERMAID_ITEM, "id": 3}
                await service.call(PLUGIN_ID, "rotate_token", None)
                for pad in pads:
                    assert [line async for line in pad if line] == [
                        "event: expired",
                        "data: {}",
                    ]
            after = await service.call(PLUGIN_ID, "push_to_pad", IMAGE_ITEM)
            assert after == {"ok": True, "clients": 0}

    asyncio.run(asyncio.wait_for(scenario(), 20))


def test_a_pad_that_disconnects_is_no_longer_counted(tmp_path: Path):
    async def scenario():
        async with _running_pad(tmp_path, []) as (service, client, token):
            params = {"token": token}
            async with client.stream("GET", "/api/events", params=params) as pad:
                assert await anext(pad.aiter_lines()) == ": connected"
            while True:
                result = await service.call(PLUGIN_ID, "push_to_pad", IMAGE_ITEM)
                if result == {"ok": True, "clients": 0}:
                    break
                await asyncio.sleep(0.01)

    asyncio.run(asyncio.wait_for(scenario(), 20))


def test_a_figure_that_is_not_an_image_is_refused(tmp_path: Path):
    async def scenario():
        async with _running_pad(tmp_path, []) as (service, _client, _token):
            refused: list[dict[str, JsonValue]] = [
                {**IMAGE_ITEM, "dataUrl": "https://example.com/a.png"},
                {"kind": "video"},
            ]
            for item in refused:
                result = await service.call(PLUGIN_ID, "push_to_pad", item)
                assert isinstance(result, dict) and "error" in result

    asyncio.run(asyncio.wait_for(scenario(), 20))


def test_pad_prefs_and_library_persist_across_restarts(tmp_path: Path):
    async def scenario():
        async with _running_pad(tmp_path, []) as (_service, client, token):
            headers = {"X-Drawing-Pad-Token": token}
            assert (await client.get("/api/state")).status_code == 403
            assert (
                await client.put("/api/prefs", json={"target": "notes"})
            ).status_code == 403
            assert (
                await client.put("/api/library", json={"libraryItems": []})
            ).status_code == 403

            initial = await client.get("/api/state", headers=headers)
            assert initial.status_code == 200
            assert initial.json() == {
                "ok": True,
                "prefs": {"target": "lesson", "appState": {}},
                "libraryItems": [],
                "drawings": [],
            }

            saved_prefs = await client.put(
                "/api/prefs",
                headers=headers,
                json={
                    "target": "notes",
                    "appState": {
                        "theme": "dark",
                        "currentItemStrokeColor": "#e03131",
                        "currentItemStrokeWidth": 4,
                    },
                },
            )
            assert saved_prefs.status_code == 200
            assert saved_prefs.json()["prefs"]["target"] == "notes"

            bad_lib = await client.put(
                "/api/library", headers=headers, json={"libraryItems": "not-a-list"}
            )
            assert bad_lib.status_code == 400

            library_items = [
                {
                    "id": "lib-axes",
                    "status": "unpublished",
                    "created": 1,
                    "elements": [],
                }
            ]
            saved_lib = await client.put(
                "/api/library", headers=headers, json={"libraryItems": library_items}
            )
            assert saved_lib.status_code == 200

        async with _running_pad(tmp_path, []) as (_service, client, token):
            restored = await client.get(
                "/api/state", headers={"X-Drawing-Pad-Token": token}
            )
            assert restored.status_code == 200
            body = restored.json()
            assert body["prefs"] == {
                "target": "notes",
                "appState": {
                    "theme": "dark",
                    "currentItemStrokeColor": "#e03131",
                    "currentItemStrokeWidth": 4,
                },
            }
            assert body["libraryItems"] == [
                {
                    "id": "lib-axes",
                    "status": "unpublished",
                    "created": 1,
                    "elements": [],
                }
            ]

    asyncio.run(asyncio.wait_for(scenario(), 20))


def test_saved_drawings_crud_and_validation(tmp_path: Path):
    async def scenario():
        async with _running_pad(tmp_path, []) as (_service, client, token):
            headers = {"X-Drawing-Pad-Token": token}
            assert (await client.get("/api/drawings")).status_code == 403
            assert (
                await client.post(
                    "/api/drawings", headers=headers, json={"elements": "bad"}
                )
            ).status_code == 400
            assert (
                await client.get("/api/drawings/..%2Fsecret", headers=headers)
            ).status_code == 404

            created = await client.post(
                "/api/drawings",
                headers=headers,
                json={
                    "name": "  Axes   template  ",
                    "elements": [
                        {"id": "e1", "type": "line", "isDeleted": False},
                        {"id": "e2", "type": "line", "isDeleted": True},
                    ],
                    "appState": {
                        "viewBackgroundColor": "#f8f9fa",
                        "gridModeEnabled": True,
                    },
                    "files": {
                        "f1": {
                            "id": "f1",
                            "mimeType": "image/png",
                            "dataURL": "data:image/png;base64,AA==",
                        }
                    },
                },
            )
            assert created.status_code == 201
            summary = created.json()["drawing"]
            drawing_id = summary["id"]
            assert summary["name"] == "Axes template"
            assert summary["elementCount"] == 1

            listed = await client.get("/api/drawings", headers=headers)
            assert listed.status_code == 200
            assert [item["id"] for item in listed.json()["drawings"]] == [drawing_id]

            loaded = await client.get(f"/api/drawings/{drawing_id}", headers=headers)
            assert loaded.status_code == 200
            drawing = loaded.json()["drawing"]
            assert drawing["name"] == "Axes template"
            assert len(drawing["elements"]) == 2
            assert drawing["appState"] == {
                "viewBackgroundColor": "#f8f9fa",
                "gridModeEnabled": True,
            }
            assert "f1" in drawing["files"]

            updated = await client.put(
                f"/api/drawings/{drawing_id}",
                headers=headers,
                json={
                    "name": "Updated axes",
                    "elements": [
                        {"id": "e1", "type": "line", "isDeleted": False},
                        {"id": "e3", "type": "freedraw", "isDeleted": False},
                    ],
                },
            )
            assert updated.status_code == 200
            assert updated.json()["drawing"]["name"] == "Updated axes"
            assert updated.json()["drawing"]["elementCount"] == 2

        async with _running_pad(tmp_path, []) as (_service, client, token):
            headers = {"X-Drawing-Pad-Token": token}
            reloaded = await client.get(f"/api/drawings/{drawing_id}", headers=headers)
            assert reloaded.status_code == 200
            assert reloaded.json()["drawing"]["name"] == "Updated axes"

            deleted = await client.delete(
                f"/api/drawings/{drawing_id}", headers=headers
            )
            assert deleted.status_code == 200
            assert (
                await client.get(f"/api/drawings/{drawing_id}", headers=headers)
            ).status_code == 404
            assert (
                await client.delete(f"/api/drawings/{drawing_id}", headers=headers)
            ).status_code == 404

    asyncio.run(asyncio.wait_for(scenario(), 20))


def test_token_persists_across_restarts_and_api_rejects_unauthenticated_calls(
    tmp_path: Path,
):
    async def scenario():
        async with _running_pad(tmp_path, []) as (service, client, first_token):
            token_file = tmp_path / "plugins" / PLUGIN_ID / "data" / "token.json"
            assert token_file.is_file()
            assert (token_file.stat().st_mode & 0o777) == 0o600

            health = await client.get("/api/health", params={"token": first_token})
            assert health.status_code == 200
            assert "set-cookie" not in health.headers

            assert (await client.get("/api/health")).status_code == 403
            assert (await client.get("/api/state")).status_code == 403

            rotated = await service.call(PLUGIN_ID, "rotate_token", None)
            assert isinstance(rotated, dict)
            rotated_token = str(rotated["url"]).split("token=", 1)[1]
            assert rotated_token != first_token
            assert (
                await client.get("/api/health", params={"token": first_token})
            ).status_code == 403
            assert (
                await client.get("/api/health", params={"token": rotated_token})
            ).status_code == 200

        async with _running_pad(tmp_path, []) as (_service, _client, restarted_token):
            assert restarted_token == rotated_token

    asyncio.run(asyncio.wait_for(scenario(), 20))


def test_list_pending_and_connected_pads_status(tmp_path: Path):
    async def scenario():
        events: list[tuple[str, str, Any]] = []
        async with _running_pad(tmp_path, events) as (service, client, token):
            status_idle = await service.call(PLUGIN_ID, "status", None)
            assert isinstance(status_idle, dict) and status_idle["connectedPads"] == 0

            async with client.stream(
                "GET", "/api/events", params={"token": token}
            ) as pad:
                lines = pad.aiter_lines()
                assert await anext(lines) == ": connected"
                status_live = await service.call(PLUGIN_ID, "status", None)
                assert (
                    isinstance(status_live, dict) and status_live["connectedPads"] == 1
                )

                send_task = asyncio.create_task(
                    client.post(
                        "/api/send",
                        headers={"X-Drawing-Pad-Token": token},
                        content=TINY_PNG,
                    )
                )
                while not any(topic == "drawing-received" for _, topic, _ in events):
                    await asyncio.sleep(0.01)
                drawing_events = [
                    data for _, topic, data in events if topic == "drawing-received"
                ]
                pending = await service.call(PLUGIN_ID, "list_pending", None)
                assert isinstance(pending, list) and len(pending) == 1
                first_pending = pending[0]
                assert isinstance(first_pending, dict)
                drawing_id = str(first_pending["id"])
                assert drawing_id == drawing_events[0]["id"]

                await service.call(
                    PLUGIN_ID,
                    "ack_drawing",
                    {"id": drawing_id, "ok": True, "target": "composer"},
                )
                assert (await send_task).status_code == 200
                assert await service.call(PLUGIN_ID, "list_pending", None) == []

    asyncio.run(asyncio.wait_for(scenario(), 20))
