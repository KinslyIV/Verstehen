import asyncio
from pathlib import Path

from verstehen.store.database import open_database
from verstehen.store.entries import EntriesStore, ToolResultEntry, UserImage
from verstehen.store.migrate import migrate
from verstehen.store.sessions import SessionsStore
from verstehen.teaching.practice.state import new_thinking_message


def image(digit: str) -> UserImage:
    return UserImage(sha256=digit * 64, extension="png", width=1, height=1)


def answer_result(images: list[UserImage]) -> ToolResultEntry:
    return ToolResultEntry(
        tool_call_id="q1",
        tool_name="probe",
        text="{}",
        details={"images": [item.model_dump(mode="json") for item in images]},
    )


def test_answer_and_thinking_images_are_referenced_and_freed_with_their_session(
    tmp_path: Path,
):
    async def run():
        async with open_database(tmp_path / "test.db") as database:
            await migrate(database)
            sessions = SessionsStore(database)
            entries = EntriesStore(database)
            first = await sessions.create("First")
            second = await sessions.create("Second")
            await entries.append(
                first.id,
                [
                    answer_result([image("1"), image("2")]),
                    new_thinking_message("p1", "", images=[image("3")]),
                ],
            )
            await entries.append(second.id, [answer_result([image("2")])])
            assert await sessions.list_referenced_image_hashes() == {
                "1" * 64,
                "2" * 64,
                "3" * 64,
            }
            assert await sessions.unreferenced_image_hashes(first.id) == {
                "1" * 64,
                "3" * 64,
            }

    asyncio.run(run())
