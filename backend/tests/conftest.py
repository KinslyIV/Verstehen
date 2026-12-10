from pathlib import Path

import pytest

from verstehen.providers.antigravity import binary

FAKE_AGY = Path(__file__).parent / "fixtures/fake_agy/fake_agy.py"


@pytest.fixture(autouse=True)
def no_real_agy(monkeypatch: pytest.MonkeyPatch):
    """Tests never find or start the real `agy`; they pass the fake one explicitly."""
    monkeypatch.setattr(binary, "resolve_binary", lambda *args, **kwargs: None)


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
