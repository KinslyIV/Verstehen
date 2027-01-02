from pathlib import Path

import pytest

from tools.check_native_selects import MESSAGE, check


@pytest.mark.parametrize(
    ("rel_path", "source"),
    [
        (
            "backend/src/verstehen/core_plugins/demo/main.js",
            "el.innerHTML = '<select></select>';\n",
        ),
        (
            "backend/src/verstehen/core_plugins/demo/main.js",
            "doc.createElement('select');\n",
        ),
        ("app/src/lib/demo.ts", "const html = `<select name='a'></select>`;\n"),
        ("app/src/lib/demo.svelte", "<select><option>One</option></select>\n"),
        ("app/src/lib/demo.ts", "el.ownerDocument.createElement('select');\n"),
    ],
)
def test_native_select_is_flagged_in_plugins_and_app_src(
    tmp_path: Path, rel_path: str, source: str
):
    path = tmp_path / rel_path
    path.parent.mkdir(parents=True)
    path.write_text(source, encoding="utf-8")
    assert check(tmp_path) == [f"{rel_path}:1: {MESSAGE}"]


@pytest.mark.parametrize(
    "rel_path",
    [
        "app/src/lib/demo.test.ts",
        "app/src/lib/demo.svelte.test.ts",
        "app/src/lib/node_modules/pkg/index.js",
        "backend/src/verstehen/core_plugins/demo/tests/test_ui.py",
    ],
)
def test_tests_and_node_modules_are_excluded(tmp_path: Path, rel_path: str):
    path = tmp_path / rel_path
    path.parent.mkdir(parents=True)
    path.write_text("<select></select>\n", encoding="utf-8")
    assert check(tmp_path) == []


def test_svelte_select_component_is_allowed(tmp_path: Path):
    path = tmp_path / "app/src/lib/demo.svelte"
    path.parent.mkdir(parents=True)
    path.write_text("<Select value={choice} options={items} />\n", encoding="utf-8")
    assert check(tmp_path) == []
