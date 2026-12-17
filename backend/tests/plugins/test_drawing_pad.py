import asyncio
import base64
import json
import socket
from pathlib import Path
from typing import Any

import httpx2 as httpx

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
