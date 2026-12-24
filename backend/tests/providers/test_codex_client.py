import asyncio
import json
import os
import signal
from pathlib import Path

import pytest

from verstehen.providers.codex import client as codex_client
from verstehen.providers.codex.client import codex_environment
from verstehen.providers.codex.errors import CodexError, CodexStopped

TOOL = {
    "type": "function",
    "name": "look",
    "description": "",
    "inputSchema": {"type": "object", "properties": {}},
}


async def next_event(thread, method: str) -> dict:
    async with asyncio.timeout(5):
        while (event := await thread.events.get())["method"] != method:
            assert event["method"] != "verstehen/stopped"
        return event["params"]


async def until(condition) -> None:
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


def test_concurrent_threads_share_one_process_and_get_only_their_own_events(fake_codex):
    fake_codex.script(
        {"when": "first", "text": "one", "delay": 0.1},
        {"when": "second", "text": "two"},
    )

    async def ask(client, text):
        thread = await client.start_thread("gpt-fake", "base", [])
        await thread.start_turn([{"type": "text", "text": text}], "gpt-fake", "low")
        delta = await next_event(thread, "item/agentMessage/delta")
        assert delta["threadId"] == thread.id
        await next_event(thread, "turn/completed")
        return delta["delta"]

    async def scenario():
        async with fake_codex.client() as client:
            assert await asyncio.gather(
                ask(client, "first"), ask(client, "second")
            ) == [
                "one",
                "two",
            ]

    asyncio.run(scenario())
    assert len(fake_codex.servers()) == 1


def test_codex_runs_in_the_private_home_without_inherited_settings(
    fake_codex, monkeypatch
):
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-leak")
    monkeypatch.setenv("CODEX_API_KEY", "must-not-leak")
    environment = codex_environment(fake_codex.home)
    assert environment["CODEX_HOME"] == str(fake_codex.home)
    assert "must-not-leak" not in environment.values()
    assert environment["PATH"] == os.environ["PATH"]

    async def scenario():
        async with fake_codex.client() as client:
            await client.connect()

    asyncio.run(scenario())
    assert fake_codex.servers()[0]["codex_home"] == str(fake_codex.home)
    start = fake_codex.logged("request")[1]["params"]
    assert start["ephemeral"] is True
    assert start["environments"] == []
    assert start["sandbox"] == "read-only"
    assert start["approvalPolicy"] == "never"
    assert start["cwd"] == str(fake_codex.home / "empty-cwd")


@pytest.mark.parametrize(
    "options",
    [["--fake-served-version", "0.150.0"], ["--fake-no-experimental"]],
)
def test_the_self_check_refuses_an_unsupported_server(fake_codex, options):
    fake_codex.install(*options)

    async def scenario():
        async with fake_codex.client() as client:
            with pytest.raises(CodexError):
                await client.connect()
            assert client.current is None
            assert not client.processes

    asyncio.run(scenario())


def test_a_stopped_server_is_unregistered_before_reader_waiters_resume(fake_codex):
    async def scenario():
        async with fake_codex.client() as client:
            process = await client.connect()
            process.process.kill()
            await process.reader
            assert process.process.returncode is not None
            assert process not in client.processes

    asyncio.run(scenario())


def test_a_crash_ends_open_threads_and_the_next_request_starts_codex_again(fake_codex):
    fake_codex.script({"text": "partial", "crash": True})

    async def scenario():
        async with fake_codex.client() as client:
            thread = await client.start_thread("gpt-fake", "base", [])
            await thread.start_turn([{"type": "text", "text": "x"}], "gpt-fake", None)
            async with asyncio.timeout(5):
                while (await thread.events.get())["method"] != "verstehen/stopped":
                    pass
            assert not thread.alive
            with pytest.raises(CodexStopped):
                await thread.unsubscribe()
            again = await client.start_thread("gpt-fake", "base", [])
            assert again.process.generation == 2
            await client.close()
            assert thread.process.process.returncode is not None
            assert not client.processes

    asyncio.run(scenario())


def test_codex_that_keeps_stopping_is_paused_until_reset(fake_codex):
    fake_codex.install("--fake-crash-on-start")

    async def scenario():
        async with fake_codex.client() as client:
            for _ in range(3):
                with pytest.raises(CodexStopped):
                    await client.connect()
                if client.resume_at:
                    break
            started = len(fake_codex.servers())
            with pytest.raises(CodexError, match="Codex keeps stopping"):
                await client.connect()
            assert len(fake_codex.servers()) == started
            fake_codex.install()
            await client.reset()
            assert (await client.connect()).alive

    asyncio.run(scenario())


def test_a_changed_catalog_moves_new_work_while_the_old_process_drains(
    fake_codex, tmp_path: Path
):
    async def scenario():
        async with fake_codex.client() as client:
            old = await client.start_thread("gpt-fake", "base", [])
            await client.refresh_catalog()
            assert client.current is old.process
            models = tmp_path / "models.json"
            models.write_text(json.dumps([{"slug": "new", "visibility": "list"}]))
            fake_codex.install("--fake-models", str(models))
            catalog = await client.refresh_catalog()
            assert [model.id for model in catalog.models] == ["new"]
            new = await client.start_thread("new", "base", [])
            assert new.process is not old.process
            await old.unsubscribe()
            old.forget()
            await until(lambda: not old.process.alive)
            assert new.alive

    asyncio.run(scenario())


def test_anything_but_our_tools_is_declined(fake_codex):
    fake_codex.script({"request": "item/commandExecution/requestApproval", "text": "x"})

    async def scenario():
        async with fake_codex.client() as client:
            thread = await client.start_thread("gpt-fake", "base", [TOOL])
            await thread.start_turn([{"type": "text", "text": "x"}], "gpt-fake", None)
            await next_event(thread, "turn/completed")

    asyncio.run(scenario())
    assert fake_codex.logged("client_reply")[0]["reply"]["result"] == {
        "decision": "decline"
    }


def test_device_login_reports_its_outcome_and_logout_signs_out(fake_codex):
    fake_codex.install("--fake-login", "ok")

    async def scenario():
        async with fake_codex.client() as client:
            events = asyncio.Queue()
            client.on_account_event = lambda *event: events.put_nowait(event)
            assert (await client.read_account())["account"] is None
            login = await (await client.connect()).start_device_login()
            assert login["userCode"] == "FAKE-CODE"
            method, params = await asyncio.wait_for(events.get(), 5)
            assert method == "account/login/completed"
            assert params["loginId"] == login["loginId"] and params["success"]
            assert (await client.read_account())["account"]["planType"] == "plus"
            assert len(await client.list_models()) == 2
            await client.logout()
            assert (await client.read_account())["account"] is None

    asyncio.run(scenario())


def test_closing_stops_a_process_that_ignores_its_input_closing(
    fake_codex, monkeypatch
):
    monkeypatch.setattr(codex_client, "STOP_SECONDS", 0.05)

    async def scenario():
        async with fake_codex.client() as client:
            process = await client.connect()
            os.kill(process.process.pid, signal.SIGSTOP)
            await client.close()
            assert process.process.returncode is not None
            with pytest.raises(CodexError, match="shutting down"):
                await client.connect()

    asyncio.run(scenario())


def test_a_retired_process_waits_for_an_in_flight_thread_start(fake_codex):
    async def scenario():
        async with fake_codex.client() as client:
            process = await client.connect()
            started = asyncio.Event()
            release = asyncio.Event()
            real_request = process.request

            async def delayed_request(method: str, **params):
                if method == "thread/start":
                    started.set()
                    await release.wait()
                return await real_request(method, **params)

            process.request = delayed_request  # type: ignore[method-assign]
            opening = asyncio.create_task(client.open_thread(process, []))
            await started.wait()
            await client.retire()
            assert process.alive
            assert process.stopping is None
            release.set()
            thread = await opening
            assert process.alive
            await thread.unsubscribe()
            thread.forget()
            await until(lambda: not process.alive)

    asyncio.run(scenario())
