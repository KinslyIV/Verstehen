from pathlib import Path

import pytest

from verstehen.providers.antigravity import binary
from verstehen.providers.claude_code import binary as claude_binary

FAKE_AGY = Path(__file__).parent / "fixtures/fake_agy/fake_agy.py"


@pytest.fixture(autouse=True)
def no_real_agy(monkeypatch: pytest.MonkeyPatch):
    """Tests never find or start the real `agy`; they pass the fake one explicitly."""
    monkeypatch.setattr(binary, "resolve_binary", lambda *args, **kwargs: None)


@pytest.fixture(autouse=True)
def no_real_claude(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, tmp_path: Path
):
    """Offline tests cannot discover host Claude; explicit fixture directories still work."""
    if request.node.get_closest_marker("live"):
        return
    resolve = claude_binary.resolve_binary

    def isolated_binary(env=None, home_dir=None):
        path = resolve(env, home_dir)
        if env is not None and home_dir is not None:
            return path
        return path if path is not None and path.is_relative_to(tmp_path) else None

    monkeypatch.setattr(claude_binary, "resolve_binary", isolated_binary)


@pytest.fixture
def fake_agy(tmp_path: Path):
    """A factory for an executable that runs the fake `agy` logging to `<tmp>/agy.jsonl`."""

    def make(*options: str) -> Path:
        wrapper = tmp_path / "agy-wrapper"
        log = tmp_path / "agy.jsonl"
        arguments = " ".join(["--log", str(log), *options])
        wrapper.write_text(f'#!/bin/sh\nexec python3 {FAKE_AGY} {arguments} "$@"\n')
        wrapper.chmod(0o755)
        return wrapper

    return make
