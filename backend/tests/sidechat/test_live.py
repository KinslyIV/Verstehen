import asyncio
from pathlib import Path

import pytest

from backend.tests.session.test_turns import scripted
from backend.tests.sidechat.test_side_chat import (
    answered,
    prose,
    question,
    side_context,
)
from verstehen.sidechat.delivery import side_conversation_entries
from verstehen.sidechat.live import LIVE_CONTEXT_CHARS, LiveLesson
from verstehen.sidechat.service import SideReservation
from verstehen.store.entries import UserEntry
from verstehen.store.side_chats import SideAnchor, SideThread
from verstehen.teaching.compaction import text_chars


def model(tmp_path: Path):
    return scripted(tmp_path, [])


def test_live_context_hides_open_answer_keys_and_shows_answered_questions(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            await turns.entries_store.append(sid, [question()])
            lesson = await service.prepare_live(sid)
            assert lesson.anchor.entry_id == "first"
            assert "Pick a number" in lesson.context
            assert "answer key is hidden" in lesson.context
            assert "secret explanation" not in lesson.context
            entries = await turns.entries_store.list(sid)
            await turns.entries_store.append(
                sid, [answered(entries), prose(id="second")]
            )
            lesson = await service.prepare_live(sid)
            assert lesson.anchor.entry_id == "second"
            assert "(answered)" in lesson.context
            assert "secret explanation" in lesson.context
            assert "answer key is hidden" not in lesson.context

    asyncio.run(scenario())


def test_live_context_keeps_the_newest_blocks_within_the_budget(tmp_path: Path):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            await turns.entries_store.append(
                sid,
                [
                    UserEntry(text="go on"),
                    prose("old " * 3000, id="old"),
                    UserEntry(text="and more"),
                    prose("newest teaching", id="new"),
                ],
            )
            lesson = await service.prepare_live(sid)
            assert lesson.anchor.entry_id == "new"
            assert text_chars(lesson.context) <= LIVE_CONTEXT_CHARS + 1
            assert lesson.context.startswith("### Earlier lesson history")
            assert lesson.context.endswith("newest teaching")
            assert "old old" not in lesson.context

    asyncio.run(scenario())


def test_live_context_clips_one_block_longer_than_the_budget(tmp_path: Path):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            await turns.entries_store.append(sid, [prose("x" * 30000, id="long")])
            lesson = await service.prepare_live(sid)
            assert text_chars(lesson.context) <= LIVE_CONTEXT_CHARS + 1

    asyncio.run(scenario())


def test_prepare_live_refuses_an_unknown_lesson_and_a_lesson_without_a_segment(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            with pytest.raises(ValueError, match="not available"):
                await service.prepare_live("missing")
            await turns.entries_store.append(sid, [UserEntry(text="my answer")])
            with pytest.raises(ValueError, match="no teaching segment"):
                await service.prepare_live(sid)

    asyncio.run(scenario())


def test_live_turns_are_saved_verbatim_in_order_as_one_shared_side_chat(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (
            service,
            turns,
            sid,
            notifications,
        ):
            before = await turns.entries_store.list(sid)
            lesson = await service.prepare_live(sid)
            await service.save_live(
                lesson,
                [
                    ("user", "  Why is it so? "),
                    ("user", "Also, one more thing"),
                    ("assistant", "Because.\n\n- of **this**"),
                    ("assistant", "   "),
                    ("user", "And then…"),
                ],
            )
            [thread] = await service.side_chats_store.list(sid)
            assert thread.id == "side_first" and thread.share_with_tutor
            assert thread.anchor == lesson.anchor
            assert [(m.role, m.text) for m in thread.messages] == [
                ("user", "  Why is it so? "),
                ("user", "Also, one more thing"),
                ("assistant", "Because.\n\n- of **this**"),
                ("user", "And then…"),
            ]
            assert len({m.id for m in thread.messages}) == 4
            assert notifications == [sid]
            assert await turns.entries_store.list(sid) == before
            assert not service.runs

            await service.save_live(lesson, [("assistant", "Later")])
            [thread] = await service.side_chats_store.list(sid)
            assert [m.text for m in thread.messages][-1] == "Later"
            assert len(thread.messages) == 5

    asyncio.run(scenario())


def test_a_live_call_with_nothing_said_saves_no_thread(tmp_path: Path):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, _, sid, notes):
            lesson = await service.prepare_live(sid)
            await service.save_live(lesson, [])
            await service.save_live(lesson, [("user", " \n")])
            assert await service.side_chats_store.list(sid) == []
            assert notes == []

    asyncio.run(scenario())


def test_rewind_rejects_late_speech_even_if_the_teaching_step_survives(tmp_path: Path):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, _, sid, _):
            lesson = await service.prepare_live(sid)
            await service.save_live(lesson, [("user", "Before rewind")])
            async with service.session_lock(sid):
                service.reserve(sid, SideReservation(threads=frozenset({"side_first"})))
                service.release(sid)
            with pytest.raises(ValueError, match="was rewound"):
                await service.save_live(lesson, [("assistant", "Late answer")])
            with pytest.raises(ValueError, match="was rewound"):
                await service.live_position(lesson)
            [thread] = await service.side_chats_store.list(sid)
            assert [message.text for message in thread.messages] == ["Before rewind"]

    asyncio.run(scenario())


def test_long_voice_delivery_keeps_evidence_and_does_not_repeat(tmp_path: Path):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            lesson = await service.prepare_live(sid)
            text = "My initial reasoning. " + "Detail. " * 1200 + "My final conclusion."
            await service.save_live(lesson, [("user", text)])
            threads = await service.snapshot(sid)
            entries = await turns.entries_store.list(sid)
            [marker] = side_conversation_entries(entries, threads)
            assert "Learner:\nMy initial reasoning." in marker.content
            assert "My final conclusion." in marker.content
            assert len(marker.content) < len(text) // 2
            assert threads[0].messages[0].text == text
            assert side_conversation_entries([*entries, marker], threads) == []

    asyncio.run(scenario())


def test_live_exchanges_reach_the_teacher_once_without_a_teaching_turn(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            lesson = await service.prepare_live(sid)
            await service.save_live(
                lesson, [("user", "Why?"), ("assistant", "Because."), ("user", "Hm")]
            )
            threads = await service.snapshot(sid)
            entries = await turns.entries_store.list(sid)
            markers = side_conversation_entries(entries, threads)
            assert [
                label in marker.content
                for marker, label in zip(
                    markers,
                    ["Learner:\nWhy?", "Helper:\nBecause.", "Learner:\nHm"],
                    strict=True,
                )
            ] == [True] * 3
            assert side_conversation_entries([*entries, *markers], threads) == []
            assert await turns.entries_store.list(sid) == entries

    asyncio.run(scenario())


def test_live_calls_join_the_existing_segment_thread_and_keep_its_sharing_choice(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            store = service.side_chats_store
            private = SideThread(
                id="typed",
                anchor=SideAnchor(entry_id="first", block_text="Teacher"),
                share_with_tutor=False,
            )
            await store.append(sid, private, None)
            lesson = await service.prepare_live(sid)
            await service.save_live(lesson, [("user", "Hello")])
            [thread] = await store.list(sid)
            assert thread.id == "typed" and not thread.share_with_tutor
            assert [m.text for m in thread.messages] == ["Hello"]
            entries = await turns.entries_store.list(sid)
            assert side_conversation_entries(entries, [thread]) == []

    asyncio.run(scenario())


def test_a_deleted_or_rewound_lesson_receives_no_live_exchanges(tmp_path: Path):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            lesson = await service.prepare_live(sid)
            gone = LiveLesson("missing", lesson.anchor, lesson.context)
            with pytest.raises(ValueError, match="not available"):
                await service.save_live(gone, [("user", "Hello")])
            moved = LiveLesson(sid, SideAnchor(entry_id="removed"), "")
            with pytest.raises(ValueError, match="not available"):
                await service.save_live(moved, [("user", "Hello")])
            assert await service.side_chats_store.list(sid) == []
            assert await service.side_chats_store.list("missing") == []

    asyncio.run(scenario())


def test_share_with_tutor_off_sets_a_new_live_thread_private_but_never_changes_an_existing_one(
    tmp_path: Path,
):
    async def scenario():
        async with side_context(tmp_path, model(tmp_path)) as (service, turns, sid, _):
            store = service.side_chats_store
            lesson = await service.prepare_live(sid)
            await service.save_live(
                lesson, [("user", "Private?")], share_with_tutor=False
            )
            [thread] = await store.list(sid)
            assert not thread.share_with_tutor
            entries = await turns.entries_store.list(sid)
            assert side_conversation_entries(entries, [thread]) == []
            await service.save_live(lesson, [("user", "Again")], share_with_tutor=True)
            [thread] = await store.list(sid)
            assert not thread.share_with_tutor and len(thread.messages) == 2
            await store.set_share_with_tutor(sid, thread.id, True)
            with pytest.raises(ValueError, match="Turn off Send to main"):
                await service.prepare_live(sid, share_with_tutor=False)
            with pytest.raises(ValueError, match="private transcript was not saved"):
                await service.save_live(
                    lesson, [("assistant", "Private")], share_with_tutor=False
                )
            [thread] = await store.list(sid)
            assert thread.share_with_tutor and len(thread.messages) == 2
            assert len(side_conversation_entries(entries, [thread])) == 2

    asyncio.run(scenario())
