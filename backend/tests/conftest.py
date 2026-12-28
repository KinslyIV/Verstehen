import json
import shlex
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from verstehen.providers.antigravity import binary
from verstehen.providers.claude_code import binary as claude_binary
from verstehen.providers.codex import binary as codex_binary
from verstehen.providers.codex.client import CodexClient
from verstehen.providers.codex.conversations import CodexConversationPool
from verstehen.providers.codex.model import CodexModel

FAKE_AGY = Path(__file__).parent / "fixtures/fake_agy/fake_agy.py"
FAKE_CODEX = Path(__file__).parent / "fixtures/fake_codex/fake_codex.py"


@pytest.fixture(autouse=True)
def no_real_agy(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Tests never find the real `agy` or its login; they pass the fake one explicitly."""
    monkeypatch.setattr(binary, "resolve_binary", lambda *args, **kwargs: None)
    login = tmp_path / "agy-home/antigravity-oauth-token"
    monkeypatch.setattr(binary, "login_file", lambda: login)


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


@pytest.fixture(autouse=True)
def no_real_codex(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest, tmp_path: Path
):
    """Offline tests never find the host `codex`, and no test reaches the user's `~/.codex`."""
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "no-codex-home"))
    monkeypatch.delenv("VERSTEHEN_CODEX_COMMAND", raising=False)
    if not request.node.get_closest_marker("slow"):
        resolve = codex_binary.resolve_binary

        def configured_binary(env=None, home_dir=None, command=None):
            return resolve(command=command) if command is not None else None

        monkeypatch.setattr(codex_binary, "resolve_binary", configured_binary)


class FakeCodex:
    """The fake `codex` executable for one test, its scripted replies, and what it logged."""

    def __init__(self, directory: Path):
        self.command = directory / "codex"
        self.home = directory / "codex-home"
        self.script_path = directory / "codex-script.json"
        self.log = directory / "codex.jsonl"
        self.install()
        self.script()

    def install(self, *options: str) -> None:
        """Write the executable, as an installation or update with these options would."""
        files = ["--fake-log", str(self.log), "--fake-script", str(self.script_path)]
        arguments = shlex.join([str(FAKE_CODEX), *files, *options])
        self.command.write_text(f'#!/bin/sh\nexec python3 {arguments} "$@"\n')
        self.command.chmod(0o755)

    def sign_in(self, home: Path) -> None:
        """Leave the login an earlier sign-in would have saved in a Codex home."""
        home.mkdir(parents=True, exist_ok=True)
        account = {"type": "chatgpt", "email": None, "planType": "plus"}
        (home / "auth.json").write_text(json.dumps(account))

    def servers(self) -> list[dict[str, Any]]:
        """Each app-server process started so far."""
        return [
            line for line in self.logged("start") if line["command"][0] == "app-server"
        ]

    def script(self, *replies: dict[str, Any]) -> None:
        self.script_path.write_text(json.dumps(replies))

    def logged(self, event: str) -> list[dict[str, Any]]:
        if not self.log.exists():
            return []
        lines = [json.loads(line) for line in self.log.read_text().splitlines()]
        assert not [line for line in lines if line["event"] == "fake_failure"]
        return [line for line in lines if line["event"] == event]

    def requests(self, method: str) -> list[dict[str, Any]]:
        """The params of each request for a method, without the client's own start-up check."""
        found = [
            line["params"]
            for line in self.logged("request")
            if line["method"] == method
        ]
        if method == "thread/start":
            return [params for params in found if "baseInstructions" in params]
        return found

    def model_requests(self) -> list[dict[str, Any]]:
        return self.logged("model_request")

    @asynccontextmanager
    async def client(self) -> AsyncGenerator[CodexClient]:
        client = CodexClient(self.home, lambda: self.command)
        try:
            yield client
        finally:
            await client.close()

    @asynccontextmanager
    async def model(self, **options: Any) -> AsyncGenerator[CodexModel]:
        async with self.client() as client:
            pool = CodexConversationPool()
            client.on_retired = pool.drop_retired
            try:
                yield CodexModel(client, pool, "gpt-fake", "medium", **options)
            finally:
                await pool.close()


@pytest.fixture
def fake_codex(tmp_path: Path) -> FakeCodex:
    return FakeCodex(tmp_path)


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
