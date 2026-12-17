import asyncio
import json
from pathlib import Path

from backend.tests.sync.test_sync import two_backends
from backend.tests.sync.test_user_images_sync import (
    OTHER_SHA,
    SHA,
    stored_image,
    user_image,
)
from verstehen.store.entries import (
    ENTRY,
    EntriesStore,
    Entry,
    MarkerEntry,
    ToolResultEntry,
    UserImage,
)
from verstehen.store.sessions import SessionsStore
from verstehen.store.sync import SyncChange
from verstehen.sync.images import extract_image_refs
from verstehen.teaching.practice.state import new_thinking_message


def answer_result(images: list[UserImage]) -> ToolResultEntry:
    return ToolResultEntry(
        tool_call_id="q1",
        tool_name="probe",
        text="{}",
        details={"images": [image.model_dump(mode="json") for image in images]},
    )


def change(entry: Entry) -> SyncChange:
    return SyncChange(
        change_seq=1,
        entity="entry",
        op="upsert",
        entity_id=entry.entry_id,
        session_id="s1",
        payload={
            "session_id": "s1",
            "entry_id": entry.entry_id,
            "kind": entry.kind,
            "payload": json.loads(ENTRY.dump_json(entry)),
            "created_at": entry.created_at.isoformat(),
        },
        origin_device_id="peer",
        origin_seq=1,
        created_at=entry.created_at.isoformat(),
    )


def test_answer_and_practice_thinking_images_are_blob_references():
    answer = answer_result([user_image(SHA)])
    thinking = new_thinking_message("p1", "", images=[user_image(OTHER_SHA, "jpeg")])
    assert extract_image_refs([change(answer), change(thinking)]) == [
        (SHA, "png"),
        (OTHER_SHA, "jpeg"),
    ]
    other_marker = MarkerEntry(
        marker_type="practice-next",
        content="",
        details={"images": [user_image(SHA).model_dump(mode="json")]},
    )
    assert extract_image_refs([change(other_marker)]) == []


def test_answer_and_thinking_images_sync_with_their_blobs(tmp_path: Path):
    async def run() -> None:
        async with two_backends(tmp_path) as (server_app, laptop_app, token):
            await laptop_app.state.sync_service.configure("http://server.local", token)
            data_dir = laptop_app.state.data_dir
            answer_image = stored_image(data_dir, b"laptop-answer-image")
            thinking_image = stored_image(data_dir, b"laptop-thinking-image", "jpeg")
            session = await SessionsStore(laptop_app.state.database).create("Docks")
            entries: list[Entry] = [
                answer_result([answer_image]),
                new_thinking_message("p1", "", images=[thinking_image]),
            ]
            await EntriesStore(laptop_app.state.database).append(session.id, entries)

            await laptop_app.state.sync_service.sync_now()

            server_dir = server_app.state.data_dir
            synced = await EntriesStore(server_app.state.database).list(session.id)
            assert synced == entries
            assert (
                server_dir / "images" / f"{answer_image.sha256}.png"
            ).read_bytes() == b"laptop-answer-image"
            assert (
                server_dir / "images" / f"{thinking_image.sha256}.jpeg"
            ).read_bytes() == b"laptop-thinking-image"

    asyncio.run(run())
