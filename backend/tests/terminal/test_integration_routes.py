import json
from dataclasses import asdict
from functools import partial
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from verstehen.api import integrations
from verstehen.app import create_app
from verstehen.config import TOKEN_COOKIE, Settings
from verstehen.terminal.integrations import IntegrationManager

ROUTE = "/api/code/integrations"
TOKEN = "window-test-token-" * 5
WINDOW = {"Cookie": f"{TOKEN_COOKIE}={TOKEN}"}


@pytest.mark.parametrize(
    ("mode", "headers", "status"),
    [
        ("browser", WINDOW, 404),
        ("server", WINDOW, 404),
        ("desktop", {}, 403),
        ("desktop", {"X-Verstehen-Token": TOKEN}, 403),
        ("desktop", {"Authorization": f"Bearer {TOKEN}"}, 403),
        ("desktop", {**WINDOW, "Origin": "http://127.0.0.1:7777"}, 403),
        ("desktop", {**WINDOW, "Sec-Fetch-Site": "same-site"}, 403),
    ],
)
def test_external_agent_management_requires_the_trusted_window(
    mode: str,
    headers: dict[str, str],
    status: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    manager = Mock()
    monkeypatch.setattr(integrations, "IntegrationManager", manager)
    app = create_app(
        Settings(
            tmp_path,
            desktop=mode == "desktop",
            server=mode == "server",
            token=TOKEN if mode == "desktop" else None,
        )
    )
    client = TestClient(app, base_url="http://127.0.0.1:8765")
    assert client.post(f"{ROUTE}/claude/install", headers=headers).status_code == status
    if "Origin" not in headers and "Sec-Fetch-Site" not in headers:
        assert client.get(ROUTE, headers=headers).status_code == status
    manager.assert_not_called()


def test_external_agent_management_routes_use_the_local_installer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    manager = Mock()
    status = integrations.IntegrationStatus(
        agent="claude",
        state="conflict",
        enabled=False,
        available=True,
        detail="A personal configuration already exists.",
        hint="Move the existing entry before installing.",
    )
    manager.executable = "/app/bin/verstehen"
    manager.status_all.return_value = [status]
    for action in ("install", "disable", "repair", "update"):
        getattr(manager, action).return_value = status
    factory = Mock(return_value=manager)
    monkeypatch.setattr(integrations, "IntegrationManager", factory)
    settings = Settings(tmp_path, desktop=True, token=TOKEN)
    client = TestClient(create_app(settings), base_url="http://127.0.0.1:8765")

    assert client.get(ROUTE, headers=WINDOW).json() == {
        "agents": [asdict(status)],
        "executable": "/app/bin/verstehen",
        "data_dir": str(tmp_path),
    }
    manager.status_all.assert_called_once_with()
    for action in ("install", "disable", "repair", "update"):
        response = client.post(f"{ROUTE}/claude/{action}", headers=WINDOW)
        assert response.status_code == 200
        assert response.json() == asdict(status)
        getattr(manager, action).assert_called_once_with("claude")
    factory.assert_called_with(tmp_path)
    manager.reset_mock()
    assert client.post(f"{ROUTE}/unknown/install", headers=WINDOW).status_code == 400
    assert client.post(f"{ROUTE}/claude/status_all", headers=WINDOW).status_code == 400
    assert manager.mock_calls == []


def test_external_agent_update_preserves_personal_settings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    home = tmp_path / "home"
    data = tmp_path / "data"
    settings_path = home / ".claude/settings.json"
    settings_path.parent.mkdir(parents=True)
    settings_path.write_text('{"theme":"dark"}', encoding="utf-8")
    local_manager = partial(IntegrationManager, home=home, environ={"PATH": ""})
    assert (
        local_manager(data, executable="previous-verstehen").install("claude").enabled
    )
    monkeypatch.setattr(integrations, "IntegrationManager", local_manager)
    settings = Settings(data, desktop=True, token=TOKEN)
    client = TestClient(create_app(settings), base_url="http://127.0.0.1:8765")

    statuses = client.get(ROUTE, headers=WINDOW).json()["agents"]
    assert (
        next(row for row in statuses if row["agent"] == "claude")["state"] == "outdated"
    )
    updated = client.post(f"{ROUTE}/claude/update", headers=WINDOW)
    assert updated.status_code == 200
    assert updated.json()["state"] == "installed"
    assert json.loads(settings_path.read_text(encoding="utf-8"))["theme"] == "dark"
