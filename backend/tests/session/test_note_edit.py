import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelMessage, ModelRequest
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_session_notes_api import notes_client
from backend.tests.session.test_turns import turn_service_context
from verstehen.providers.fake import FakeAccountAdapter, script_role
from verstehen.session.note_edit import (
    CONTEXT_ERROR,
    LENGTH_ERROR,
    MAX_CONTEXT_CHARS,
    MAX_SELECTION_CHARS,
    NoteEditEvent,
    NoteEditInput,
    NoteEditService,
    NoteEditTurn,
)
from verstehen.session.results import Refused
from verstehen.session.stats import session_stats
from verstehen.store.entries import AssistantEntry, TextPart, ToolCallPart
from verstehen.store.settings import ModelPick


class Recorder:
    """Scripted models that remember which model answered and what it was sent."""

    def __init__(self, reply: str = "result"):
        self.reply = reply
        self.calls: list[tuple[str, list[ModelMessage], AgentInfo, str]] = []
        self.run_contexts: list[object] = []

    def model(self, name: str) -> FunctionModel:
        recorder = self

        async def stream(messages: list[ModelMessage], info: AgentInfo):
            recorder.calls.append((name, messages, info, script_role.get()))
            for start in range(0, len(recorder.reply), 3):
                yield recorder.reply[start : start + 3]

        class RecordingModel(FunctionModel):
            @asynccontextmanager
            async def request_stream(
                self,
                messages,
                model_settings,
                model_request_parameters,
                run_context=None,
            ):
                recorder.run_contexts.append(run_context)
                async with super().request_stream(
                    messages, model_settings, model_request_parameters, run_context
                ) as response:
                    yield response

        return RecordingModel(stream_function=stream)

    @property
    def instructions(self) -> str:
        return self.calls[-1][2].instructions or ""

    def texts(self) -> list[tuple[str, str]]:
        return [
            (
                "learner" if isinstance(message, ModelRequest) else "model",
                "".join(str(getattr(part, "content", "")) for part in message.parts),
            )
            for message in self.calls[-1][1]
        ]


@asynccontextmanager
async def edit_context(tmp_path: Path, strong: FunctionModel, others=None):
    """The note service over real stores: `fake` is Main and `fake-title` is Cheap."""
    async with turn_service_context(tmp_path, strong) as (turns, session_id):
        found = await turns.resolver_service.accounts_service.find("fake")
        assert found is not None and isinstance(found[1], FakeAccountAdapter)
        found[1].models_by_id.update(others or {})
        settings = await turns.settings_store.read()
        settings.models.cheap = ModelPick(account="fake", model="fake-title")
        await turns.settings_store.write(settings)

        async def wait_for_compaction(session_id: str) -> None:
            if task := turns.runtimes.get(session_id).compaction:
                await asyncio.shield(task)

        service = NoteEditService(
            turns.sessions_store,
            turns.entries_store,
            turns.resolver_service,
            turns.provider_policy,
            turns.usage_store,
            wait_for_compaction,
        )
        try:
            yield service, turns, session_id
        finally:
            await service.close()


async def collect(
    result: AsyncGenerator[NoteEditEvent] | Refused,
) -> list[NoteEditEvent]:
    assert not isinstance(result, Refused), result
    return [event async for event in result]


def run_edit(tmp_path: Path, recorder: Recorder, **fields) -> list[NoteEditEvent]:
    """One Cheap edit of a Teaching session's note."""

    async def scenario():
        async with edit_context(
            tmp_path, recorder.model("main"), {"fake-title": recorder.model("cheap")}
        ) as (service, _, session_id):
            input = NoteEditInput(session_id=session_id, **fields)
            return await collect(await service.edit(input))

    return asyncio.run(scenario())


def test_a_rewrite_streams_growing_text_from_the_cheap_model_without_tools(
    tmp_path: Path,
):
    recorder = Recorder("A **clear** sentence.")
    events = run_edit(
        tmp_path,
        recorder,
        instruction="Make it clear",
        before="# Title",
        selection="muddled words",
        after="The end.",
    )
    assert events[-1] == NoteEditEvent(type="done", text="A **clear** sentence.")
    assert {event.type for event in events[:-1]} == {"text"}
    assert events[-2].text == "A **clear** sentence."
    [(name, _, info, role)] = recorder.calls
    assert (name, role) == ("cheap", "noteEdit")
    assert info.function_tools == [] and info.output_tools == []
    assert recorder.texts() == [
        (
            "learner",
            "<note-before>\n# Title\n</note-before>\n\n"
            "<selection>\nmuddled words\n</selection>\n\n"
            "<note-after>\nThe end.\n</note-after>\n\n"
            "Instruction: Make it clear",
        )
    ]
    assert "Write Markdown." in recorder.instructions
    assert "<lesson>" not in recorder.instructions


def test_an_empty_cursor_sends_no_selection_and_keeps_edge_spaces(tmp_path: Path):
    recorder = Recorder(" inserted ")
    events = run_edit(tmp_path, recorder, instruction="Continue", before="Text")
    assert events[-1].text == " inserted "
    assert "<selection>" not in recorder.texts()[0][1]


def test_only_the_note_text_nearest_the_edit_is_sent(tmp_path: Path):
    recorder = Recorder()
    run_edit(
        tmp_path,
        recorder,
        instruction="Shorten",
        before="FAR" + "b" * (MAX_CONTEXT_CHARS - 4) + "NEAR",
        after="NEXT" + "a" * (MAX_CONTEXT_CHARS - 4) + "LAST",
    )
    [(_, sent)] = recorder.texts()
    assert "NEAR\n</note-before>" in sent and "<note-after>\nNEXT" in sent
    assert "FAR" not in sent and "LAST" not in sent


def test_refinements_replay_earlier_results_after_the_same_first_message(
    tmp_path: Path,
):
    recorder = Recorder()
    run_edit(
        tmp_path,
        recorder,
        instruction="Now in French",
        selection="text",
        turns=[NoteEditTurn(instruction="Shorten", result="short")],
    )
    (first, reply, second) = recorder.texts()
    assert first[0] == "learner" and first[1].endswith("Instruction: Shorten")
    assert reply == ("model", "short")
    assert second == ("learner", "Now in French")


def test_code_blocks_ask_for_raw_source(tmp_path: Path):
    recorder = Recorder("x = 1")
    run_edit(tmp_path, recorder, instruction="Rename", selection="y = 1", in_code=True)
    assert "raw source" in recorder.instructions
    assert "Write Markdown." not in recorder.instructions


@pytest.mark.parametrize(
    ("kind", "answered_by"),
    [("teach", "pinned"), ("practice", "pinned"), ("chat", "pinned"), ("code", "main")],
)
def test_main_is_the_sessions_pinned_model_but_the_global_slot_in_code_sessions(
    tmp_path: Path, kind, answered_by: str
):
    async def scenario():
        recorder = Recorder()
        async with edit_context(
            tmp_path,
            recorder.model("main"),
            {"fake-claude": recorder.model("pinned")},
        ) as (service, turns, _):
            pinned = await turns.sessions_store.create(
                "Pinned", ModelPick(account="fake", model="fake-claude"), kind=kind
            )
            unpinned = await turns.sessions_store.create("Unpinned", kind=kind)
            for session in (pinned, unpinned):
                input = NoteEditInput(
                    session_id=session.id, instruction="Edit", slot="main"
                )
                await collect(await service.edit(input))
            assert [call[0] for call in recorder.calls] == [answered_by, "main"]

    asyncio.run(scenario())


def quiz_entry() -> AssistantEntry:
    quiz = ToolCallPart(
        tool_name="quiz",
        tool_call_id="q1",
        arguments={
            "question": "Which planet is largest?",
            "options": [{"label": name, "value": name} for name in ("Jupiter", "Mars")],
            "correctAnswer": "Jupiter",
            "explanation": "SECRET KEY",
        },
    )
    return AssistantEntry(
        entry_id="lesson", parts=[TextPart(text="Planets orbit stars."), quiz]
    )


def test_the_lesson_waits_for_compaction_and_hides_open_answers(tmp_path: Path):
    async def scenario():
        recorder = Recorder()
        async with edit_context(
            tmp_path, recorder.model("main"), {"fake-title": recorder.model("cheap")}
        ) as (service, turns, session_id):
            gate = asyncio.Event()

            async def compact():
                await gate.wait()
                await turns.entries_store.append(session_id, [quiz_entry()])

            turns.runtimes.get(session_id).compaction = asyncio.create_task(compact())
            input = NoteEditInput(
                session_id=session_id, instruction="Summarize", include_lesson=True
            )
            editing = asyncio.create_task(service.edit(input))
            await asyncio.sleep(0.05)
            assert not editing.done()
            gate.set()
            await collect(await editing)
            assert "Planets orbit stars." in recorder.instructions
            assert "Which planet is largest?" in recorder.instructions
            assert "SECRET KEY" not in recorder.instructions

    asyncio.run(scenario())


def test_code_sessions_ignore_include_lesson(tmp_path: Path):
    async def scenario():
        recorder = Recorder()
        async with edit_context(
            tmp_path, recorder.model("main"), {"fake-title": recorder.model("cheap")}
        ) as (service, turns, _):
            code = await turns.sessions_store.create("Code", kind="code")
            await turns.entries_store.append(code.id, [quiz_entry()])
            input = NoteEditInput(
                session_id=code.id, instruction="Edit", include_lesson=True
            )
            await collect(await service.edit(input))
            assert "<lesson>" not in recorder.instructions

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("fields", "error"),
    [
        ({"instruction": "  "}, "Say what to change"),
        ({"instruction": "x" * 4001}, "Instructions are limited"),
        ({"selection": "x" * (MAX_SELECTION_CHARS + 1)}, "Select at most 50,000"),
        (
            {"turns": [NoteEditTurn(instruction="a", result="b")] * 21},
            "Accept or discard",
        ),
    ],
)
def test_bad_input_is_refused_before_any_model_call(
    tmp_path: Path, fields: dict, error: str
):
    async def scenario():
        recorder = Recorder()
        async with edit_context(tmp_path, recorder.model("main")) as (
            service,
            _,
            session_id,
        ):
            input = NoteEditInput.model_validate(
                {"session_id": session_id, "instruction": "Edit", **fields}
            )
            result = await service.edit(input)
            assert isinstance(result, Refused) and result.status == 400
            assert str(result.reason["error"]).startswith(error)
            assert recorder.calls == []

    asyncio.run(scenario())


def test_an_edit_over_the_known_context_limit_is_refused(tmp_path: Path):
    async def scenario():
        recorder = Recorder()
        async with edit_context(
            tmp_path, recorder.model("main"), {"fake-title": recorder.model("cheap")}
        ) as (service, turns, session_id):
            resolve = turns.resolver_service.resolve

            async def limited(role, session=None):
                return replace(await resolve(role, session), context_limit=17_000)

            service.resolver_service.resolve = limited
            input = NoteEditInput(session_id=session_id, instruction="Edit")
            input.selection = "x" * 10_000
            result = await service.edit(input)
            assert result == Refused(400, {"error": CONTEXT_ERROR})

    asyncio.run(scenario())


def test_usage_counts_toward_the_session_but_is_not_a_lesson_turn(tmp_path: Path):
    async def scenario():
        recorder = Recorder()
        async with edit_context(
            tmp_path, recorder.model("main"), {"fake-title": recorder.model("cheap")}
        ) as (service, turns, session_id):
            input = NoteEditInput(session_id=session_id, instruction="Edit")
            await collect(await service.edit(input))
            [record] = await turns.usage_store.list(session_id)
            assert (record.role, record.model) == ("noteEdit", "fake-title")
            assert record.output_tokens > 0
            stopped = record.model_copy(update={"request_id": "x:aborted"})
            stats = session_stats([], [record, stopped], {})
            assert stats.totals.runs == 1 and stats.turns == []
            assert stats.totals.tokens["output_tokens"] == record.output_tokens
            assert await turns.entries_store.list(session_id) == []
            assert recorder.run_contexts == [None]

    asyncio.run(scenario())


def test_closing_the_stream_cancels_the_model_and_records_an_aborted_call(
    tmp_path: Path,
):
    async def scenario():
        waiting, cancelled = asyncio.Event(), asyncio.Event()

        async def endless(messages, info):
            yield "partial"
            waiting.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise

        async with edit_context(
            tmp_path,
            Recorder().model("main"),
            {"fake-title": FunctionModel(stream_function=endless)},
        ) as (service, turns, session_id):
            result = await service.edit(
                NoteEditInput(session_id=session_id, instruction="Edit")
            )
            assert not isinstance(result, Refused)
            assert (await anext(result)).text == "partial"
            [task] = service.tasks
            await asyncio.wait_for(waiting.wait(), 3)
            await result.aclose()
            await asyncio.wait([task], timeout=3)
            assert cancelled.is_set() and service.tasks == set()
            [record] = await turns.usage_store.list(session_id)
            assert record.request_id.endswith(":aborted")

    asyncio.run(scenario())


def test_a_failed_empty_or_cut_off_reply_ends_with_an_error(tmp_path: Path):
    replies = [
        {"role": "noteEdit", "text": "half", "error": "The model broke."},
        {"role": "noteEdit", "text": " \n"},
        {"role": "noteEdit", "text": "cut", "stop_reason": "length"},
    ]
    expected = ["The model broke.", "The model returned no text.", LENGTH_ERROR]
    (tmp_path / "script.json").write_text(json.dumps(replies))

    async def scenario():
        async with edit_context(tmp_path, Recorder().model("main")) as (
            service,
            _,
            session_id,
        ):
            for error in expected:
                input = NoteEditInput(session_id=session_id, instruction="Edit")
                events = await collect(await service.edit(input))
                assert events[-1] == NoteEditEvent(type="error", error=error)

    asyncio.run(scenario())


def test_the_route_streams_events_and_refuses_with_a_status_before_streaming(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    script = tmp_path / "script.json"
    script.write_text(json.dumps([{"role": "noteEdit", "text": "Better text"}]))
    route = "/api/files/notes/edit"
    with notes_client(tmp_path, fake_model_script=script) as client:
        session_id = client.post("/api/sessions", json={}).json()["id"]
        body = {"session_id": session_id, "instruction": "Improve"}
        unconfigured = client.post(route, json=body)
        assert unconfigured.status_code == 503
        assert unconfigured.json()["missing"] == ["cheap"]
        pick = {"account": "fake", "model": "fake-title"}
        client.put("/api/settings", json={"models": {"cheap": pick}})
        response = client.post(route, json=body)
        assert response.headers["content-type"].startswith("text/event-stream")
        frames = [line[6:] for line in response.text.splitlines() if line]
        assert frames[-1] == "[DONE]"
        assert json.loads(frames[-2]) == {"type": "done", "text": "Better text"}
        missing = client.post(route, json={**body, "session_id": "missing"})
        assert missing.status_code == 404
        assert client.post(route, json={**body, "instruction": ""}).status_code == 400


def test_folder_scoped_note_edit_runs_without_session_or_lesson_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    script = tmp_path / "script.json"
    script.write_text(json.dumps([{"role": "noteEdit", "text": "Folder edit"}]))
    route = "/api/files/notes/edit"
    with notes_client(tmp_path, fake_model_script=script) as client:
        pick = {"account": "fake", "model": "fake-title"}
        client.put("/api/settings", json={"models": {"cheap": pick}})
        folder_id = client.post(
            "/api/graph/sources",
            json={"action": "create-folder", "name": "Course", "parent_id": None},
        ).json()["created_folder_id"]
        assert client.post(route, json={"instruction": "Edit"}).status_code == 400
        assert (
            client.post(
                route,
                json={
                    "session_id": "s1",
                    "folder_id": folder_id,
                    "instruction": "Edit",
                },
            ).status_code
            == 400
        )
        assert (
            client.post(
                route, json={"folder_id": "missing", "instruction": "Edit"}
            ).status_code
            == 404
        )
        response = client.post(
            route,
            json={
                "folder_id": folder_id,
                "instruction": "Polish",
                "include_lesson": True,
            },
        )
        assert response.status_code == 200
        frames = [line[6:] for line in response.text.splitlines() if line]
        assert json.loads(frames[-2]) == {"type": "done", "text": "Folder edit"}
