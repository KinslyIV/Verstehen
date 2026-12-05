import re
import subprocess
from pathlib import Path

import pytest

from verstehen.sync import provision

BACKEND = Path(__file__).parents[2]
BUILD_SCRIPT = BACKEND.parent / "packaging" / "server-bundle.sh"


def assert_server_requirements(requirements: str) -> None:
    names = {
        re.split(r"[=<>~!\[; ]", line, maxsplit=1)[0].lower()
        for line in requirements.splitlines()
        if line and not line.startswith((" ", "#"))
    }
    assert "playwright" in names
    assert not names & {
        "pyside6",
        "pyside6-essentials",
        "pyside6-webengine",
        "shiboken6",
    }


def test_the_development_server_bundle_has_playwright_and_no_qt(
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.delenv("VERSTEHEN_SERVER_BUNDLE", raising=False)
    monkeypatch.setattr(provision, "_cached_dev_bundle", None)
    bundle = provision.locate_server_bundle()
    assert_server_requirements((bundle / "requirements.txt").read_text("utf-8"))


def test_the_packaged_server_bundle_export_has_playwright_and_no_qt(tmp_path: Path):
    subprocess.run(
        ["bash", str(BUILD_SCRIPT), str(tmp_path)],
        cwd=BACKEND.parent,
        check=True,
        capture_output=True,
    )
    assert_server_requirements((tmp_path / "requirements.txt").read_text("utf-8"))
    assert len(list(tmp_path.glob("verstehen-*.whl"))) == 1


def test_frozen_desktop_finds_the_server_bundle_in_its_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    resources = tmp_path / "Frameworks"
    bundle = resources / "server-bundle"
    bundle.mkdir(parents=True)
    (bundle / "requirements.txt").touch()
    (bundle / "verstehen-test.whl").touch()
    monkeypatch.delenv("VERSTEHEN_SERVER_BUNDLE", raising=False)
    monkeypatch.setattr(
        provision.sys, "executable", str(tmp_path / "MacOS" / "verstehen")
    )
    monkeypatch.setattr(provision.sys, "frozen", True, raising=False)
    monkeypatch.setattr(provision.sys, "_MEIPASS", str(resources), raising=False)
    assert provision.locate_server_bundle() == bundle
