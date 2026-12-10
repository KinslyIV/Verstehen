from types import SimpleNamespace

from verstehen.session.antigravity import (
    AntigravityService,
    Conversation,
    ConversationKey,
    TurnListener,
)

KEY = ConversationKey("gemini-4-neon-low", "instructions", "[]")


def conversation(seen: list[str], key: ConversationKey = KEY, clean: bool = True):
    agy = SimpleNamespace(process=SimpleNamespace(returncode=None))
    return Conversation(key, "token", agy, TurnListener(), seen, clean)  # type: ignore[arg-type]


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
