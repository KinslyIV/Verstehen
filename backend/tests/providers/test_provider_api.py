import json
from contextlib import contextmanager
from pathlib import Path
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from verstehen.app import create_app
from verstehen.config import Settings


@contextmanager
def configured_client(tmp_path: Path):
    path = tmp_path / "script.json"
    path.write_text(json.dumps([{"text": "Teacher reply", "title": "Learning plants"}]))
    with TestClient(
        create_app(Settings(tmp_path, fake_model_script=path)),
        base_url="http://localhost",
    ) as client:
        slots = {
            "strong": {"account": "fake", "model": "fake", "thinking_level": "high"},
            "cheap": {
                "account": "fake",
                "model": "fake-title",
                "thinking_level": "low",
            },
            "vision": {"account": "fake", "model": "fake", "thinking_level": "low"},
        }
        assert client.put("/api/settings", json={"models": slots}).status_code == 200
        yield client


def test_catalog_has_no_fake_account_without_script_and_settings_have_defaults(
    tmp_path: Path,
    monkeypatch,
):
    monkeypatch.setattr(
        "verstehen.providers.claude_code.binary.resolve_binary", lambda: None
    )
    with TestClient(
        create_app(Settings(tmp_path)), base_url="http://localhost"
    ) as client:
        settings = client.get("/api/settings").json()
        assert settings == {
            "graph": {
                "enabled": True,
                "rendering": True,
                "extraction_chunk_tokens": 4096,
            },
            "agent": {"graph_tools": True, "session_tools": True},
            "terminal": {
                "font_family": None,
                "font_size": 13,
                "bold_weight": 700,
                "bright_bold": True,
                "ligatures": False,
                "gpu_rendering": False,
                "scrollback_lines": 10_000,
                "screen_reader": False,
                "colors": None,
            },
            "math_symbols": [],
            "models": {"strong": None, "cheap": None, "vision": None},
            "background": {
                "chatgpt": True,
                "claude_code": True,
                "antigravity": True,
                "codex": True,
                "custom": True,
            },
            "quizzing": "choice",
            "tools": {"research": True, "demo": True, "visual": True, "pdf": True},
            "worker_request_concurrency": None,
            "demo_browser": None,
            "search_engine": "native",
            "file_access": {"restricted": False, "folders": []},
            "compaction_limit": None,
            "live_idle_minutes": 5,
        }
        assert client.post("/api/models/refresh").status_code == 204
        saved = client.get("/api/models").json()
        for item in saved["accounts"]:
            assert item.pop("refreshed_at") is not None
        assert saved == {
            "accounts": [
                {
                    "account": {
                        "id": "claude_code",
                        "kind": "claude_code",
                        "label": "Claude Code",
                        "state": "not_installed",
                        "reason": "Install Claude Code, then run claude to sign in.",
                        "session_kinds": None,
                    },
                    "models": [],
                    "refresh_error": None,
                },
                {
                    "account": {
                        "id": "antigravity",
                        "kind": "antigravity",
                        "label": "Google Antigravity",
                        "state": "not_installed",
                        "reason": "Install Google Antigravity (agy), then sign in by running agy.",
                        "session_kinds": None,
                    },
                    "models": [],
                    "refresh_error": None,
                },
                {
                    "account": {
                        "id": "codex",
                        "kind": "codex",
                        "label": "Codex",
                        "state": "not_installed",
                        "reason": "Install the Codex CLI.",
                        "session_kinds": None,
                    },
                    "models": [],
                    "refresh_error": None,
                },
            ],
            "slots": settings["models"],
        }
        response = client.post(
            "/api/settings/default-model", json={"account": "fake", "model": "fake"}
        )
        assert (
            response.status_code == 503
            and response.json()["code"] == "model_unavailable"
        )
        assert client.get("/api/settings").json() == settings


def test_fake_script_exposes_catalog_but_does_not_configure_slots(tmp_path: Path):
    path = tmp_path / "script.json"
    path.write_text('[{"text":"reply"}]')
    with TestClient(
        create_app(Settings(tmp_path, fake_model_script=path)),
        base_url="http://localhost",
    ) as client:
        client.post("/api/models/refresh")
        catalog = client.get("/api/models").json()
        assert catalog["slots"] == {"strong": None, "cheap": None, "vision": None}
        assert catalog["accounts"][0]["account"] == {
            "id": "fake",
            "kind": "fake",
            "label": "Scripted model",
            "state": "ready",
            "reason": None,
            "session_kinds": None,
        }
        models = catalog["accounts"][0]["models"]
        assert models[0]["thinking_levels"] == ["low", "medium", "high"]
        assert models[0]["accepts_images"]
        session_id = client.post("/api/sessions", json={}).json()["id"]
        response = client.post(
            f"/api/sessions/{session_id}/input", json={"type": "text", "text": "hello"}
        )
        assert (
            response.status_code == 503
            and response.json()["code"] == "models_not_configured"
        )


def test_patching_lesson_settings_keeps_model_slots(tmp_path: Path):
    with configured_client(tmp_path) as client:
        before = client.get("/api/settings").json()["models"]
        response = client.patch("/api/settings", json={"quizzing": "free"})
        assert response.status_code == 200
        assert response.json()["models"] == before
        assert response.json()["quizzing"] == "free"


def test_settings_writes_validate_catalog_vision_and_whole_fields(tmp_path: Path):
    with configured_client(tmp_path) as client:
        before = client.get("/api/settings").json()
        for body in (
            {"models": None},
            {"appearance": "light"},
            {"unknown": 1},
            {"models": {"strong": {"account": "fake"}}},
        ):
            assert client.put("/api/settings", json=body).status_code == 400
            assert client.get("/api/settings").json() == before
        response = client.put(
            "/api/settings",
            json={"models": {"vision": {"account": "fake", "model": "fake-title"}}},
        )
        assert response.status_code == 503 and "images" in response.json()["reason"]
        assert client.get("/api/settings").json() == before
        assert client.put("/api/settings", json={}).json() == {
            "graph": {
                "enabled": True,
                "rendering": True,
                "extraction_chunk_tokens": 4096,
            },
            "agent": {"graph_tools": True, "session_tools": True},
            "terminal": {
                "font_family": None,
                "font_size": 13,
                "bold_weight": 700,
                "bright_bold": True,
                "ligatures": False,
                "gpu_rendering": False,
                "scrollback_lines": 10_000,
                "screen_reader": False,
                "colors": None,
            },
            "math_symbols": [],
            "models": {"strong": None, "cheap": None, "vision": None},
            "background": {
                "chatgpt": True,
                "claude_code": True,
                "antigravity": True,
                "codex": True,
                "custom": True,
            },
            "quizzing": "choice",
            "tools": {"research": True, "demo": True, "visual": True, "pdf": True},
            "worker_request_concurrency": None,
            "demo_browser": None,
            "search_engine": "native",
            "file_access": {"restricted": False, "folders": []},
            "compaction_limit": None,
            "live_idle_minutes": 5,
        }


def test_settings_api_floors_clears_and_validates_the_compaction_limit(tmp_path: Path):
    with configured_client(tmp_path) as client:
        settings = client.get("/api/settings").json()
        invalid = client.put(
            "/api/settings", json={**settings, "compaction_limit": "50000"}
        )
        assert invalid.status_code == 400
        assert client.get("/api/settings").json()["compaction_limit"] is None
        saved = client.put("/api/settings", json={**settings, "compaction_limit": 5})
        assert saved.status_code == 200 and saved.json()["compaction_limit"] == 32_000
        assert client.get("/api/settings").json()["compaction_limit"] == 32_000
        reset = client.put("/api/settings", json={**settings, "compaction_limit": None})
        assert reset.status_code == 200 and reset.json()["compaction_limit"] is None
        assert client.get("/api/settings").json()["compaction_limit"] is None


def test_session_model_pick_and_patch_do_not_change_default_and_default_route_does(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    with configured_client(tmp_path) as client:
        before = client.get("/api/settings").json()
        chosen = {"account": "fake", "model": "fake", "thinking_level": "low"}
        session_id = client.post(
            "/api/sessions", json={"title": "Plants", "model": chosen}
        ).json()["id"]
        url = f"/api/sessions/{session_id}"
        assert client.get(url).json()["thinking_level"] == "low"
        assert client.get("/api/settings").json() == before
        state = cast(FastAPI, client.app).state
        service = state.session_service
        normalize = service.resolver_service.normalize

        async def normalize_after_rename(pick, kind):
            assert await service.sessions_store.rename(session_id, "Newer title")
            return await normalize(pick, kind)

        with monkeypatch.context() as patch:
            patch.setattr(service.resolver_service, "normalize", normalize_after_rename)
            assert client.patch(
                url, json={"model": {"account": "fake", "model": "fake-title"}}
            ).json() == {"title": "Newer title", "archived": False}
        saved = client.get(url).json()
        assert saved["title"] == "Newer title"
        assert saved["model_id"] == "fake-title"
        assert saved["thinking_level"] == "low"

        published = []
        monkeypatch.setattr(service.notifications, "publish", published.append)
        assert client.patch(
            url, json={"title": "  More plants  ", "model": chosen}
        ).json() == {"title": "More plants", "archived": False}
        assert [
            event.session_id for event in published if event.type == "chats-changed"
        ] == [session_id]
        assert client.portal is not None
        changes, _, _ = client.portal.call(state.sync_store.list_changes_since, 0)
        rows = [change for change in changes if change.entity_id == session_id]
        assert len(rows) == 4  # Create, concurrent rename, model-only, combined.
        payload = rows[-1].payload
        assert (payload["title"], payload["model_id"], payload["thinking_level"]) == (
            "More plants",
            "fake",
            "low",
        )
        assert client.get("/api/settings").json() == before
        assert client.post("/api/settings/default-model", json=chosen).json() == chosen
        after = client.get("/api/settings").json()
        assert after["models"]["strong"] == chosen
        assert after["models"]["cheap"] == before["models"]["cheap"]
        assert after["models"]["vision"] == before["models"]["vision"]


def test_unusable_model_create_patch_and_input_return_reason_without_mutation(
    tmp_path: Path,
):
    with configured_client(tmp_path) as client:
        session_id = client.post("/api/sessions", json={"title": "Plants"}).json()["id"]
        url = f"/api/sessions/{session_id}"
        before = client.get(url).json()
        invalid = {"account": "removed", "model": "fake"}
        response = client.post("/api/sessions", json={"model": invalid})
        assert (
            response.status_code == 503
            and response.json()["code"] == "model_unavailable"
        )
        assert len(client.get("/api/sessions").json()["sessions"]) == 1
        response = client.patch(url, json={"title": "Do not rename", "model": invalid})
        assert response.status_code == 503 and response.json()["reason"]
        assert client.get(url).json() == before
        response = client.patch(
            url,
            json={"title": " ", "model": invalid},
        )
        assert response.status_code == 400
        assert client.get(url).json() == before
        cast(
            FastAPI, client.app
        ).state.provider_service.accounts_service.adapters.clear()
        response = client.post(url + "/input", json={"type": "text", "text": "Hello"})
        assert (
            response.status_code == 503
            and response.json()["code"] == "model_unavailable"
        )
        assert client.get(url).json() == before


def test_next_turn_uses_session_model_pick_and_normalized_thinking_level(
    tmp_path: Path,
):
    with configured_client(tmp_path) as client:
        session_id = client.post("/api/sessions", json={"title": "Plants"}).json()["id"]
        url = f"/api/sessions/{session_id}"
        assert (
            client.patch(
                url, json={"model": {"account": "fake", "model": "fake-title"}}
            ).status_code
            == 200
        )
        detail = client.get(url).json()
        assert detail["model_id"] == "fake-title" and detail["thinking_level"] == "low"
        assert (
            client.post(
                url + "/input", json={"type": "text", "text": "Hello"}
            ).status_code
            == 200
        )
        assert client.get(url + "/stream").status_code == 200
        reply = client.get(url).json()["entries"][-1]
        assert reply["parts"][0]["text"] == "Learning plants"
        assert client.get("/api/settings").json()["models"]["strong"]["model"] == "fake"


def test_background_and_slot_repairs_allow_unchanged_unavailable_pins(tmp_path: Path):
    with configured_client(tmp_path) as client:
        service = cast(FastAPI, client.app).state.provider_service
        settings = client.get("/api/settings").json()
        service.accounts_service.adapters.clear()
        settings["background"]["chatgpt"] = False
        response = client.put("/api/settings", json=settings)
        assert response.status_code == 200
        assert response.json() == settings
        settings["models"]["cheap"] = None
        assert client.put("/api/settings", json=settings).status_code == 200
        settings["models"]["cheap"] = {"account": "removed", "model": "fake"}
        assert client.put("/api/settings", json=settings).status_code == 503


def test_patching_only_the_terminal_group_keeps_other_settings_changed_since(
    tmp_path: Path,
):
    with configured_client(tmp_path) as client:
        client.patch("/api/settings", json={"quizzing": "free"})
        terminal = {
            "font_family": None,
            "font_size": 14,
            "bold_weight": 600,
            "bright_bold": False,
            "ligatures": True,
            "gpu_rendering": True,
            "scrollback_lines": 10_000,
            "screen_reader": False,
            "colors": None,
        }
        assert (
            client.patch("/api/settings", json={"terminal": terminal}).status_code
            == 200
        )
        saved = client.get("/api/settings").json()
        assert saved["quizzing"] == "free"
        assert saved["terminal"] == terminal


def test_terminal_settings_round_trip_validate_and_default_a_blank_font(tmp_path: Path):
    with configured_client(tmp_path) as client:
        terminal = {"font_family": " Fira Code ", "font_size": 16, "ligatures": True}
        saved = client.patch("/api/settings", json={"terminal": terminal})
        assert saved.status_code == 200
        expected = {
            "font_family": "Fira Code",
            "font_size": 16,
            "bold_weight": 700,
            "bright_bold": True,
            "ligatures": True,
            "gpu_rendering": False,
            "scrollback_lines": 10_000,
            "screen_reader": False,
            "colors": None,
        }
        assert saved.json()["terminal"] == expected
        assert client.get("/api/settings").json()["terminal"] == expected
        blank = {**expected, "font_family": "  "}
        reset = client.patch("/api/settings", json={"terminal": blank})
        assert reset.json()["terminal"]["font_family"] is None
        for size in (7, 33):
            bad = client.patch(
                "/api/settings", json={"terminal": {**expected, "font_size": size}}
            )
            assert bad.status_code == 400
        bad = client.patch(
            "/api/settings", json={"terminal": {**expected, "bold_weight": 650}}
        )
        assert bad.status_code == 400
        for lines in (999, 50_001):
            bad = client.patch(
                "/api/settings",
                json={"terminal": {**expected, "scrollback_lines": lines}},
            )
            assert bad.status_code == 400
        assert client.get("/api/settings").json()["terminal"]["font_size"] == 16


def test_terminal_screen_reader_defaults_off_and_round_trips(tmp_path: Path):
    with configured_client(tmp_path) as client:
        terminal = client.get("/api/settings").json()["terminal"]
        assert terminal["screen_reader"] is False
        for enabled in (True, False):
            saved = client.patch(
                "/api/settings",
                json={"terminal": {**terminal, "screen_reader": enabled}},
            )
            assert saved.status_code == 200
            assert saved.json()["terminal"]["screen_reader"] is enabled
            assert (
                client.get("/api/settings").json()["terminal"]["screen_reader"]
                is enabled
            )


TERMINAL_COLORS = {
    "background": "#1A1B26",
    "foreground": "#c0caf5",
    "cursor": "#C0CAF5",
    "selection_background": "#33467c",
    "palette": [f"#{n:02X}{n:02x}{n:02x}" for n in range(0, 256, 16)],
}


def test_terminal_colors_round_trip_lowercased_and_reset_with_null(tmp_path: Path):
    with configured_client(tmp_path) as client:
        client.patch("/api/settings", json={"quizzing": "free"})
        saved = client.patch(
            "/api/settings", json={"terminal": {"colors": TERMINAL_COLORS}}
        )
        assert saved.status_code == 200
        colors = saved.json()["terminal"]["colors"]
        assert colors["background"] == "#1a1b26" and colors["cursor"] == "#c0caf5"
        assert colors["palette"][15] == "#f0f0f0" and len(colors["palette"]) == 16
        assert colors["selection_foreground"] is None
        assert client.get("/api/settings").json()["terminal"]["colors"] == colors
        assert client.get("/api/settings").json()["quizzing"] == "free"
        reset = client.patch("/api/settings", json={"terminal": {"colors": None}})
        assert reset.json()["terminal"]["colors"] is None


@pytest.mark.parametrize(
    "colors",
    [
        {**TERMINAL_COLORS, "background": "#fff"},
        {**TERMINAL_COLORS, "cursor": "red"},
        {**TERMINAL_COLORS, "foreground": "#c0caf5ff"},
        {**TERMINAL_COLORS, "selection_background": "#33467g"},
        {**TERMINAL_COLORS, "palette": TERMINAL_COLORS["palette"][:15]},
        {**TERMINAL_COLORS, "palette": [*TERMINAL_COLORS["palette"], "#000000"]},
        {**TERMINAL_COLORS, "palette": ["#000000"] * 15 + ["nope"]},
        {**TERMINAL_COLORS, "extra": "#000000"},
    ],
)
def test_invalid_terminal_colors_are_rejected_and_nothing_is_saved(
    tmp_path: Path, colors: dict
):
    with configured_client(tmp_path) as client:
        bad = client.patch("/api/settings", json={"terminal": {"colors": colors}})
        assert bad.status_code == 400
        assert client.get("/api/settings").json()["terminal"]["colors"] is None
