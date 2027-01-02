from types import SimpleNamespace

from verstehen.session.antigravity import (
    IDLE_SECONDS,
    AntigravityService,
    Conversation,
    ConversationKey,
)

KEY = ConversationKey("gemini-4-neon-low", "instructions", "[]")


def conversation(seen: list[str], key: ConversationKey = KEY, clean: bool = True):
    agy = SimpleNamespace(process=SimpleNamespace(returncode=None))
    return Conversation(key, "token", agy, seen, clean)  # type: ignore[arg-type]


def service_with(conversation: Conversation) -> AntigravityService:
    service = AntigravityService()
    service.conversations["s1"] = conversation
    return service


def test_a_clean_conversation_is_reused_when_the_history_extends_what_it_saw():
    service = service_with(conversation(["a", "b"]))
    assert service.reusable("s1", KEY, ["a", "b", "c"], set()) is not None


def test_a_conversation_is_not_reused_when_anything_it_depends_on_changed():
    other_model = ConversationKey("gemini-4-carbon-low", "instructions", "[]")
    cases = [
        (conversation(["a"], clean=False), KEY, ["a", "b"], set()),
        (conversation(["a"]), other_model, ["a", "b"], set()),
        (conversation(["a"]), KEY, ["a", "b"], {"dropped-entry"}),
        (conversation(["a", "b"]), KEY, ["a", "b"], set()),
        (conversation(["a", "b"]), KEY, ["a", "x", "c"], set()),
    ]
    for existing, key, keys, dropped in cases:
        assert service_with(existing).reusable("s1", key, keys, dropped) is None


def test_a_conversation_whose_process_exited_is_not_reused():
    exited = conversation(["a"])
    exited.agy.process.returncode = 1  # type: ignore[union-attr]
    assert service_with(exited).reusable("s1", KEY, ["a", "b"], set()) is None


def test_only_a_running_turn_is_found_by_its_token():
    existing = conversation([])
    service = service_with(existing)
    assert service.tools_for_token("token") is None
    tools = SimpleNamespace()
    existing.tools = tools  # type: ignore[assignment]
    assert service.tools_for_token("token") is tools
    assert service.tools_for_token("other") is None


def test_callback_url_uses_the_bound_address():
    service = AntigravityService()
    for host, expected in (
        ("127.0.0.1", "127.0.0.1"),
        ("127.0.0.2", "127.0.0.1"),
        ("0.0.0.0", "127.0.0.1"),
        ("::", "127.0.0.1"),
        ("192.0.2.5", "192.0.2.5"),
        ("2001:db8::5", "[2001:db8::5]"),
    ):
        service.set_api_port(1234, host)
        assert service.base_url == f"http://{expected}:1234"


def test_a_queued_idle_close_cannot_remove_a_claimed_conversation():
    import asyncio
    from unittest.mock import AsyncMock, Mock

    async def scenario():
        existing = conversation([])
        existing.agy.close = AsyncMock()
        existing.agy.kill = Mock()
        service = service_with(existing)
        service.keep("s1", existing)
        service.close_later("s1", existing)
        service.begin(existing)
        await asyncio.gather(*service.closing_tasks)
        assert service.conversations["s1"] is existing
        existing.agy.kill.assert_not_called()
        existing.agy.close.assert_not_called()

    asyncio.run(scenario())


def test_releasing_idle_processes_spares_the_one_a_turn_is_using():
    import asyncio
    from unittest.mock import AsyncMock, Mock

    async def scenario():
        idle, running = conversation([]), conversation([])
        kills = {}
        for name, existing in (("idle", idle), ("running", running)):
            existing.agy.close = AsyncMock()
            existing.agy.kill = kills[name] = Mock()
        service = AntigravityService()
        service.conversations = {"idle": idle, "running": running}
        service.keep("idle", idle)
        await service.release_idle()
        assert service.conversations == {"running": running}
        kills["idle"].assert_called_once()
        kills["running"].assert_not_called()

    asyncio.run(scenario())


def test_default_idle_timeout_is_fifteen_minutes():
    assert IDLE_SECONDS == 900.0
    assert AntigravityService().idle_seconds == 900.0
