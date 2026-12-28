import asyncio
import base64
import json
from hashlib import sha256
from pathlib import Path

import pytest
from pydantic import JsonValue

from backend.tests.store.test_lh_transfer import (
    NOW,
    apply,
    chat,
    json_bytes,
    save_chat,
    seed,
    transfer,
)
from verstehen.lh_transfer import records as lh
from verstehen.lh_transfer.notes import continues
from verstehen.lh_transfer.readable import (
    argument_object,
    readable_answer,
    readable_answer_text,
    without_empty_paragraphs,
)
from verstehen.lh_transfer.reader import read_folder
from verstehen.store.graph import GraphStore, SourceFolder, SourcePlacement
from verstehen.store.session_notes import SessionNotesStore

ARGUMENTS = {"type": "check", "question": "Why?", "correctAnswer": "C", "nodeId": "n"}
PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAAAAAA6fptVAAAACklEQVR4nGNgAAAAAgABSK+kcQAAAABJRU5ErkJggg=="
)
ANSWER = "First\n\n<br />\n\nSecond"


def lesson(id="session"):
    """A lesson with the argument text and answer lines Verstehen stores."""
    record = chat(("a",), id=id, title=f"Lesson {id}")
    record.messages += [
        lh.AssistantMessage(
            id=f"{id}-call",
            role="assistant",
            provider="chatgpt",
            model="m",
            stop_reason="toolUse",
            timestamp=1796119200001,
            content=[
                lh.ToolCallBlock(
                    type="toolCall",
                    id=f"{id}-explain",
                    name="explain",
                    arguments=json.dumps(ARGUMENTS),
                )
            ],
        ),
        lh.ToolResultMessage(
            id=f"{id}-answer",
            role="toolResult",
            tool_call_id=f"{id}-explain",
            tool_name="explain",
            is_error=False,
            timestamp=1796119200002,
            content=[lh.TextBlock(type="text", text=json.dumps({"text": ANSWER}))],
            details={"kind": "explain", "text": ANSWER, "answeredAt": NOW},
        ),
    ]
    return record


def assert_readable(folder, id):
    messages = json.loads((folder / "chats" / f"{id}.json").read_text())["messages"]
    assert messages[1]["content"][0]["arguments"] == ARGUMENTS
    assert messages[2]["details"]["text"] == "First\n\nSecond"
    assert json.loads(messages[2]["content"][0]["text"]) == {"text": "First\n\nSecond"}


def test_exported_questions_have_argument_objects_and_no_editor_breaks(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, lesson())
            await apply(service, folder, "export")
            assert_readable(folder, "session")

    asyncio.run(scenario())


def test_exporting_again_repairs_every_chat_an_older_export_wrote(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, lesson())
            ahead = lesson()
            ahead.messages.append(chat(("later",)).messages[0])
            save_chat(folder, ahead)
            save_chat(folder, lesson("unrelated"))
            _, result = await apply(service, folder, "export")
            assert any("Repairs 2" in warning for warning in result.warnings)
            assert_readable(folder, "session")
            assert_readable(folder, "unrelated")
            assert len(read_folder(folder).chats[0].messages) == 4
            before = (folder / "chats" / "session.json").read_bytes()
            _, again = await apply(service, folder, "export")
            assert not any("Repairs" in warning for warning in again.warnings)
            assert (folder / "chats" / "session.json").read_bytes() == before

    asyncio.run(scenario())


def test_exported_folders_leave_out_unset_optional_fields(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, chat())
            await seed(service, chat(("c",), id="unfiled", title="Unfiled"))
            async with GraphStore(service.database).transaction() as ledger:
                ledger.organization.folders = [
                    SourceFolder(id="f", name="Folder", parent_id=None, created_at=NOW)
                ]
                ledger.organization.placements = {
                    "session": SourcePlacement(folder_id="f"),
                    "unfiled": SourcePlacement(folder_id=None),
                }
            await apply(service, folder, "export")
            saved = json.loads(
                (folder / "graph" / "source-organization.json").read_text()
            )
            assert saved == {
                "version": 1,
                "folders": [
                    {"id": "f", "name": "Folder", "parentId": None, "createdAt": NOW}
                ],
                "placements": {
                    "session": {"folderId": "f"},
                    "unfiled": {"folderId": None},
                },
            }

    asyncio.run(scenario())


def test_export_leaves_a_chat_learnharness_wrote_untouched(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            await seed(service, lesson())
            native = chat(("own",), id="native", title="HTML")
            message = native.messages[0]
            assert isinstance(message, lh.UserMessage)
            message.content = "A\n\n<br />\n\nB\n\n```html\n<br />\n```"
            save_chat(folder, native)
            before = (folder / "chats" / "native.json").read_bytes()
            _, result = await apply(
                service, folder, "export", selected=["session"], graph=False
            )
            assert (folder / "chats" / "native.json").read_bytes() == before
            assert not any("Repairs" in warning for warning in result.warnings)

    asyncio.run(scenario())


@pytest.mark.parametrize(
    "code",
    [
        "```html\n<br />\n```",
        "~~~~\n~~~\n<br />\n~~~~",
        "- ```html\n  <br />\n  ```",
        "> ```\n> a\n> ```",
    ],
)
def test_break_lines_inside_code_are_kept(code):
    assert without_empty_paragraphs(f"{code}\n\n<br />\n\nEnd") == f"{code}\n\nEnd"


def test_only_what_the_learner_typed_loses_its_break_lines():
    saved: dict[str, JsonValue] = {
        "text": ANSWER,
        "options": ["<br />"],
        "answers": [{"label": "<br />"}],
    }
    cleaned = {**saved, "text": "First\n\nSecond"}
    assert readable_answer(saved) == cleaned
    assert json.loads(readable_answer_text(json.dumps(saved))) == cleaned
    untouched = '{"text": "a"}'
    assert readable_answer_text(untouched) == untouched


@pytest.mark.parametrize(
    "saved,repaired",
    [
        ("a\n\n<br />\n\nb\n", "a\n\nb\n"),
        ("<br />\n\nHello", "Hello"),
        ("a\r\n\r\n<br />\r\n\r\nb", "a\r\n\r\nb"),
        ("> a\n>\n> <br />\n>\n> b", "> a\n>\n>\n>\n> b"),
        ("| a | <br /> |\n| - | - |", "| a |  |\n| - | - |"),
        (
            "![1.00](A%2C%20b.assets/20261227-222222-6bd39e-image.png)",
            "![](A,%20b.assets/20261227-222222-6bd39e-image.png)",
        ),
    ],
)
def test_a_note_the_editor_repaired_is_still_the_same_note(saved, repaired):
    assert continues(saved, repaired) and continues(repaired, saved)
    assert continues(f"{repaired}\n\nMore", saved)
    assert not continues(saved, f"Edited {repaired}")


def test_code_in_a_note_is_compared_literally():
    assert not continues("```\n<br />\n```", "```\n\n```")


def test_a_repaired_note_imports_again_without_a_copy_and_exports_its_additions(
    tmp_path,
):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            save_chat(folder, chat())
            note = folder / "core-plugin-data" / "session-notes" / "session.md"
            note.parent.mkdir(parents=True)
            note.write_text("a\n\n<br />\n\nb")
            store = SessionNotesStore(service.database)
            for _ in range(3):
                await apply(service, folder, "import", notes=True)
                paths = (await store.get("session")).paths
                assert len(paths) == 1
                Path(paths[0]).write_text("a\n\nb")
            Path(paths[0]).write_text("a\n\nb\n\nc")
            preview, _ = await apply(service, folder, "export", notes=True)
            assert not preview.note_warnings
            assert note.read_text() == "a\n\nb\n\nc"

    asyncio.run(scenario())


def test_only_whole_break_lines_and_json_objects_are_changed():
    assert without_empty_paragraphs("<br />\n\n- a<br />b") == "- a<br />b"
    assert without_empty_paragraphs("<br />") == ""
    assert argument_object('{"broken') == '{"broken'
    assert argument_object("") == {}
    assert json_bytes(argument_object({"a": None})) == b'{"a": null}'


def annotated(*, internal: bool):
    """A finished figure drawn over a saved picture, with or without Verstehen's own fields."""
    record = chat(("a",))
    picture: dict[str, JsonValue] = {
        "path": "/a.png",
        "snapshotId": sha256(PIXEL).hexdigest(),
    }
    result: JsonValue = {
        "svg": "<svg/>",
        "image": {**picture, "extension": "png"} if internal else picture,
    }
    record.messages.append(
        lh.MarkerMessage(
            id="steer",
            role="custom",
            custom_type="subagent-steer",
            content="Done",
            display=False,
            timestamp=1796119200001,
            details={
                "jobId": "job",
                "kind": "visual",
                "toolCallId": "call",
                "result": result,
                **({"attempt": 1} if internal else {}),
            },
        )
    )
    job = lh.JobRecord(
        id="job",
        kind="visual",
        chat_id="session",
        tool_call_id="call",
        status="done",
        input={"brief": "Draw"},
        activity="",
        created_at=NOW,
        updated_at=NOW,
        result=result,
    )
    return record, job


def save_job(folder, job):
    (folder / "jobs").mkdir(exist_ok=True)
    (folder / "jobs" / f"{job.id}.json").write_bytes(json_bytes(job))


def test_an_older_exports_job_messages_import_and_are_repaired(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            record, job = annotated(internal=True)
            save_chat(folder, record)
            save_job(folder, job)
            preview, _ = await apply(service, folder, "import")
            assert [(row.action, row.reason) for row in preview.sessions] == [
                ("new", None)
            ]
            await apply(service, folder, "export")
            clean, clean_job = annotated(internal=False)
            saved = read_folder(folder)
            message = saved.chats[0].messages[1]
            assert isinstance(message, lh.MarkerMessage)
            expected = clean.messages[1]
            assert isinstance(expected, lh.MarkerMessage)
            assert message.details == expected.details
            assert saved.jobs[0].result == clean_job.result

    asyncio.run(scenario())


def test_an_annotated_picture_travels_with_its_session(tmp_path):
    async def scenario():
        async with transfer(tmp_path) as (service, folder):
            record, _ = annotated(internal=False)
            await seed(service, record)
            images = service.data_dir / "images"
            images.mkdir()
            digest = sha256(PIXEL).hexdigest()
            (images / f"{digest}.png").write_bytes(PIXEL)
            await apply(service, folder, "export")
            snapshots = read_folder(folder).chats[0].image_snapshots
            assert snapshots is not None
            assert base64.b64decode(snapshots[digest].data) == PIXEL

    asyncio.run(scenario())
