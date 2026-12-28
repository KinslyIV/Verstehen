import json
from collections.abc import Iterator
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from verstehen.plugins.core import CORE_PLUGINS
from verstehen.plugins.loader import forget_backend, load_backend
from verstehen.plugins.manifest import PluginManifest

DIST = CORE_PLUGINS["marimo-visualizer"] / "dist"


@pytest.fixture
def backend() -> Iterator[ModuleType]:
    manifest = PluginManifest.model_validate_json((DIST / "manifest.json").read_text())
    yield load_backend(manifest, DIST)
    forget_backend(manifest.id)


def _draft(backend: ModuleType, code: str = "# v1") -> Any:
    return backend.store.Draft(
        title="Loss & Learning", summary="Tune a rate", code=code, packages=[]
    )


def test_each_revision_is_immutable_and_stale_writers_are_refused(
    backend: ModuleType, tmp_path: Path
):
    store = backend.store.Store(tmp_path)
    first = store.create_visualizer(_draft(backend), "chat")

    second = store.update_visualizer(first.id, _draft(backend, "# v2\r\n"), 1)

    assert first.file == f"loss-learning-{first.id}-v1.py"
    assert second.route_slug == f"loss-learning-{first.id}-v2"
    assert store.read_revision(first.id, 1)["code"] == "# v1"
    assert store.read_revision(first.id, 2)["code"] == "# v2\r\n"
    with pytest.raises(ValueError, match="Visualizer changed"):
        store.update_visualizer(first.id, _draft(backend, "# stale"), 1)
    with pytest.raises(ValueError, match="Visualizer changed"):
        store.delete_visualizer(first.id, 1)
    for revision in (0, 3):
        with pytest.raises(ValueError, match="revision"):
            store.read_revision(first.id, revision)
    saved = json.loads((tmp_path / "visualizers.json").read_text())
    assert saved["version"] == 1
    assert saved["items"][0]["sessionId"] == "chat"
    assert saved["items"][0]["createdAt"] == first.created_at


def test_pruning_and_deleting_only_touch_the_visualizers_own_revisions(
    backend: ModuleType, tmp_path: Path
):
    store = backend.store.Store(tmp_path)
    record = store.create_visualizer(_draft(backend), "chat")
    for revision in range(1, 7):
        record = store.update_visualizer(record.id, _draft(backend), revision)
    (store.notebooks / "mine.py").write_text("user file")

    assert store.prune_revisions(5) == {"removed": 2, "retained": 5, "errors": 0}
    with pytest.raises(ValueError, match="no longer available"):
        store.read_revision(record.id, 2)
    assert store.delete_visualizer(record.id, 7) == 0
    assert [path.name for path in store.notebooks.iterdir()] == ["mine.py"]
    assert store.list_visualizers() == []


def test_an_index_or_notebook_that_points_outside_the_library_is_refused(
    backend: ModuleType, tmp_path: Path
):
    store = backend.store.Store(tmp_path)
    record = store.create_visualizer(_draft(backend), "chat")
    outside = tmp_path / "outside.py"
    outside.write_text("secret")
    notebook = store.notebooks / record.file
    notebook.unlink()
    notebook.symlink_to(outside)

    with pytest.raises(ValueError, match="Unsafe notebook path"):
        store.read_revision(record.id, 1)

    index = json.loads((tmp_path / "visualizers.json").read_text())
    index["items"][0]["file"] = "../outside.py"
    (tmp_path / "visualizers.json").write_text(json.dumps(index))
    with pytest.raises(ValueError, match="unsafe notebook path"):
        store.list_visualizers()


def test_settings_default_to_untrusted_and_a_patch_is_validated_and_revisioned(
    backend: ModuleType, tmp_path: Path
):
    store = backend.store.Store(tmp_path)
    assert store.load_settings().model_dump(by_alias=True) == {
        "version": 1,
        "revision": 0,
        "trustLocalPython": False,
        "allowedExtraPackages": [],
        "preferOverDemo": True,
        "includeCode": True,
        "themeMode": "auto",
        "sessionTtlSeconds": 300,
    }

    saved = store.save_settings(
        {
            "allowedExtraPackages": [" SymPy ", "sympy"],
            "sessionTtlSeconds": 90.4,
            "revision": 40,
        }
    )

    assert (saved.revision, saved.session_ttl_seconds) == (1, 90)
    assert saved.allowed_extra_packages == ["sympy"]
    assert store.load_settings() == saved
    for patch in (
        {"trustLocalPython": "yes"},
        {"sessionTtlSeconds": 10},
        {"themeMode": None},
        {"allowedExtraPackages": ["--index-url"]},
    ):
        with pytest.raises(ValueError):
            store.save_settings(patch)
    assert store.load_settings() == saved


def test_reading_and_updating_an_imported_notebook_preserves_fork_provenance(
    backend: ModuleType, tmp_path: Path
):
    store = backend.store.Store(tmp_path)
    record = store.create_visualizer(_draft(backend), None)
    raw = json.loads(store.index_file.read_text())
    raw["items"][0]["forkOf"] = {"id": "0123456789abcdef", "revision": 1}
    store.index_file.write_text(json.dumps(raw))
    imported = store.get_visualizer(record.id)
    assert imported.fork_of == {"id": "0123456789abcdef", "revision": 1}
    updated = store.update_visualizer(record.id, _draft(backend, "# imported edit"), 1)
    assert updated.fork_of == imported.fork_of
    assert (
        json.loads(store.index_file.read_text())["items"][0]["forkOf"]
        == imported.fork_of
    )
