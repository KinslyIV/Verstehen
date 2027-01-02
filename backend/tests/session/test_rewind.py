import asyncio
import os
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.messages import TextPart as ModelText
from pydantic_ai.models.function import AgentInfo, FunctionModel

from backend.tests.session.test_sessions_api import client_for
from backend.tests.teaching.test_questions import ANSWER, PROBE
from backend.tests.teaching.test_teaching_flow import ASSESSMENT, probe_assessment
from verstehen.graph.merge import EmissionStats
from verstehen.session.rewind import RewindTarget, StaleRewind
from verstehen.sidechat.service import SideAskInput, SideChatRefused
from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    MarkerEntry,
    TextPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
    UserImage,
)
from verstehen.store.graph import GraphNode, ProvenancePoint
from verstehen.store.jobs import JobDelivery, JobPatch
from verstehen.store.side_chats import SideAnchor, SideExchange, SideThread
from verstehen.teaching.compaction import new_compaction_marker
from verstehen.teaching.phases import phase_at
from verstehen.teaching.practice.state import (
    concluded_by_dismissal_pair,
    new_problem_dismissed_marker,
)

SLOW = 150


class Lesson:
    """One session of the real app, seeded through its stores and driven through its API."""

    def __init__(self, client: TestClient, session_id: str | None = None):
        assert isinstance(client.app, FastAPI) and client.portal is not None
        self.client, self.state = client, client.app.state
        self.call = client.portal.call
        self.id = session_id or client.post("/api/sessions", json={}).json()["id"]
        self.url = f"/api/sessions/{self.id}"

    def seed(self, *entries: Entry) -> None:
        self.call(self.state.session_service.entries_store.append, self.id, entries)

    def side(self, thread_id: str, anchor: str, *messages: SideExchange) -> SideThread:
        thread = SideThread(id=thread_id, anchor=SideAnchor(entry_id=anchor))
        for message in messages:
            self.call(self.side_store.append, self.id, thread, message)
        return thread

    def saved(self) -> list[Entry]:
        return self.call(self.state.session_service.entries_store.list, self.id)

    @property
    def side_store(self) -> Any:
        return self.state.side_chat_service.side_chats_store

    @property
    def detail(self) -> dict:
        return self.client.get(self.url).json()

    @property
    def entries(self) -> list[dict]:
        return self.detail["entries"]

    @property
    def texts(self) -> list[str]:
        return [
            entry.get("text") or entry["parts"][0].get("text", "")
            for entry in self.entries
            if entry["kind"] in ("user", "assistant")
        ]

    def threads(self) -> dict[str, list[str]]:
        threads = self.client.get(self.url + "/side-chats").json()["threads"]
        return {t["id"]: [m["text"] for m in t["messages"]] for t in threads}

    def send(self, text: str, **fields: object) -> None:
        body = {"type": "text", "text": text, **fields}
        response = self.client.post(self.url + "/input", json=body)
        assert response.status_code == 200, response.text

    def settle(self) -> None:
        self.client.get(self.url + "/stream")

    def preview(self, entry_id: str, thread_id: str | None = None) -> dict:
        body = {"entry_id": entry_id, "thread_id": thread_id}
        response = self.client.post(self.url + "/rewind/preview", json=body)
        assert response.status_code == 200, response.text
        return response.json()

    def confirm(
        self,
        preview: dict,
        entry_id: str,
        thread_id: str | None = None,
        request_id: str = "r1",
    ):
        target = {"entry_id": entry_id, "thread_id": thread_id}
        body = {
            "request_id": request_id,
            "target": target,
            "version": preview["version"],
        }
        return self.client.post(self.url + "/rewind", json=body)

    def revert(
        self, entry_id: str, thread_id: str | None = None, request_id: str = "r1"
    ) -> dict:
        preview = self.preview(entry_id, thread_id)
        response = self.confirm(preview, entry_id, thread_id, request_id)
        assert response.status_code == 200, response.text
        return preview


@contextmanager
def lesson(tmp_path: Path, *replies: dict) -> Iterator[Lesson]:
    with client_for(tmp_path, list(replies)) as client:
        yield Lesson(client)


def until(condition) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "the expected state never came"
        time.sleep(0.01)


def said(text: str) -> AssistantEntry:
    return AssistantEntry(parts=[TextPart(text=text)])


def posed(*call_ids: str, tool: str = "probe", arguments: Any = None) -> AssistantEntry:
    return AssistantEntry(
        parts=[
            ToolCallPart(
                tool_call_id=call_id, tool_name=tool, arguments=arguments or PROBE
            )
            for call_id in call_ids
        ]
    )


def answered(call_id: str, **changes: object) -> ToolResultEntry:
    answer = ANSWER.model_copy(update=changes)
    return ToolResultEntry(
        tool_call_id=call_id,
        tool_name="probe",
        text="{}",
        details=answer.model_dump(mode="json", exclude_none=True),
    )


def ids(entries: Sequence[Entry]) -> list[str]:
    return [entry.entry_id for entry in entries]


def entry_ids(lesson: Lesson) -> list[str]:
    return [entry["entry_id"] for entry in lesson.entries]


def test_reverting_the_first_message_leaves_the_same_empty_session(tmp_path: Path):
    with lesson(tmp_path, {"text": "Hello", "title": "Title"}) as it:
        it.send("Teach me")
        it.settle()
        before = it.detail
        preview = it.revert(before["entries"][0]["entry_id"])
        assert preview["messages"] == 2 and not preview["stops_reply"]
        after = it.detail
        assert after["entries"] == []
        assert after["rewinds"] == 1 and after["awaiting_learner"]
        assert after["id"] == before["id"] and after["title"] == before["title"]
        assert not after["turn_in_flight"]


def test_a_repeated_confirmation_deletes_nothing_more_even_after_a_restart(
    tmp_path: Path,
):
    with lesson(tmp_path) as it:
        first, second = UserEntry(text="One"), UserEntry(text="Two")
        it.seed(first, said("A"), second, said("B"))
        preview = it.revert(second.entry_id)
        it.seed(UserEntry(text="New"))
        assert it.confirm(preview, second.entry_id).status_code == 200
        assert it.texts == ["One", "A", "New"]
        session_id = it.id
    with client_for(tmp_path) as client:
        again = Lesson(client, session_id)
        assert again.confirm(preview, second.entry_id).status_code == 200
        assert again.texts == ["One", "A", "New"]
        assert again.detail["rewinds"] == 1


def test_a_changed_history_needs_a_new_confirmation(tmp_path: Path):
    with lesson(tmp_path) as it:
        first = UserEntry(text="One")
        it.seed(first, said("A"))
        old = it.preview(first.entry_id)
        it.seed(UserEntry(text="Two"))
        refused = it.confirm(old, first.entry_id)
        assert refused.status_code == 409
        assert refused.json()["code"] == "rewind_stale"
        assert refused.json()["preview"]["messages"] == 3
        assert it.texts == ["One", "A", "Two"]
        fresh = refused.json()["preview"]
        assert it.confirm(fresh, first.entry_id).status_code == 200
        assert it.entries == []


def test_only_learner_actions_of_this_session_can_be_reverted(tmp_path: Path):
    with lesson(tmp_path) as it:
        reply = said("A")
        it.seed(UserEntry(text="One"), reply)
        for target in (reply.entry_id, "missing"):
            body = {"entry_id": target}
            found = it.client.post(it.url + "/rewind/preview", json=body)
            assert found.status_code == 404
        missing = it.client.post(
            "/api/sessions/missing/rewind/preview", json={"entry_id": "x"}
        )
        assert missing.status_code == 404
        assert it.texts == ["One", "A"]


def test_reverting_one_sibling_answer_keeps_the_earlier_ones(tmp_path: Path):
    with lesson(tmp_path, {"text": "Graded"}) as it:
        cards = posed("q1", "q2", "q3")
        a1, a2, a3 = (answered(call) for call in ("q1", "q2", "q3"))
        it.seed(UserEntry(text="Teach"), cards, a1, a2, a3, said("Feedback"))
        preview = it.revert(a2.entry_id)
        assert preview["questions"] == 2 and preview["messages"] == 1
        assert entry_ids(it)[1:] == ids([cards, a1])
        answer = ANSWER.model_dump(mode="json", exclude_none=True)
        accepted = []
        for call_id in ("q3", "q2", "q3"):
            body = {"type": "answer", "tool_call_id": call_id, "answer": answer}
            response = it.client.post(it.url + "/input", json=body)
            accepted.append(response.status_code == 200)
        assert accepted == [False, True, True]
        it.settle()
        results = [e for e in it.entries if e["kind"] == "tool_result"]
        assert [e["tool_call_id"] for e in results] == ["q1", "q2", "q3"]
        assert it.texts[-1] == "Graded"


def test_a_dismissed_question_reopens(tmp_path: Path):
    with lesson(tmp_path) as it:
        cards = posed("q1")
        gone = answered("q1", dismissed=True, answers=[], correct=None)
        it.seed(UserEntry(text="Teach"), cards, gone)
        it.revert(gone.entry_id)
        assert entry_ids(it)[1:] == [cards.entry_id]


def test_practice_work_next_and_dismissal_can_each_be_reverted(tmp_path: Path):
    with lesson(tmp_path) as it:
        problem = posed("p1", tool="problem", arguments={"statement": "x"})
        ack = ToolResultEntry(tool_call_id="p1", tool_name="problem", text="Posed")
        thinking = MarkerEntry(marker_type="practice-thinking", content="My work")
        dismissed = new_problem_dismissed_marker("p1")
        conclude = concluded_by_dismissal_pair("p1")
        onward = MarkerEntry(marker_type="practice-next", content="Next")
        it.seed(problem, ack, thinking, dismissed, *conclude, onward, said("Another"))
        it.revert(onward.entry_id, request_id="next")
        assert entry_ids(it)[-1] != onward.entry_id
        it.revert(dismissed.entry_id, request_id="dismissal")
        assert entry_ids(it) == ids([problem, ack, thinking])
        it.revert(thinking.entry_id, request_id="thinking")
        assert entry_ids(it) == ids([problem, ack])


def test_a_message_saved_with_a_pending_dismissal_takes_its_conclusion_along(
    tmp_path: Path,
):
    with lesson(tmp_path) as it:
        problem = posed("p1", tool="problem", arguments={"statement": "x"})
        ack = ToolResultEntry(tool_call_id="p1", tool_name="problem", text="Posed")
        dismissed = new_problem_dismissed_marker("p1")
        message = UserEntry(text="Something else")
        it.seed(problem, ack, dismissed, *concluded_by_dismissal_pair("p1"), message)
        it.revert(message.entry_id)
        assert entry_ids(it) == ids([problem, ack, dismissed])


def test_the_tutor_phase_follows_the_surviving_history(tmp_path: Path):
    with lesson(tmp_path) as it:
        cards, answer = posed("q1"), answered("q1")
        it.seed(UserEntry(text="Teach"), cards, answer, *probe_assessment())
        assert phase_at(it.saved()) == "plan"
        it.revert(answer.entry_id)
        assert phase_at(it.saved()) == "probe"


def test_a_rewind_calls_no_model_until_the_learner_acts(tmp_path: Path):
    with lesson(tmp_path, {"text": "Fresh"}) as it:
        message = UserEntry(text="Two")
        answer = answered("q1")
        it.seed(UserEntry(text="One"), posed("q1"), answer, message, said("B"))
        it.revert(message.entry_id)
        continued = it.client.post(it.url + "/input", json={"type": "continue"})
        assert continued.status_code == 200
        it.call(it.state.turn_service.delivery_service.pump, it.id)
        time.sleep(0.05)
        assert not it.detail["turn_in_flight"]
        assert entry_ids(it)[-1] == answer.entry_id
        it.send("Two again")
        it.settle()
        assert it.texts[-2:] == ["Two again", "Fresh"]
        assert not it.detail["awaiting_learner"]


def test_reverting_stops_the_running_reply_and_nothing_is_saved_late(tmp_path: Path):
    replies = [{"text": "Long reply here", "delay_ms": SLOW}, {"text": "New"}]
    with lesson(tmp_path, *replies) as it:
        first = UserEntry(text="One")
        it.seed(first, said("A"))
        it.send("Two")
        until(lambda: len(it.entries) >= 3)
        message = it.entries[2]["entry_id"]
        preview = it.revert(message)
        assert preview["stops_reply"]
        time.sleep(SLOW * 4 / 1000)
        assert it.texts == ["One", "A"]
        detail = it.detail
        assert not detail["turn_in_flight"] and detail["turn_error"] is None
        it.send("Three")
        it.settle()
        assert it.texts == ["One", "A", "Three", "New"]


def test_a_queued_message_is_withdrawn_without_stopping_the_reply(tmp_path: Path):
    with lesson(tmp_path, {"text": "Whole reply", "delay_ms": SLOW}) as it:
        it.send("One")
        steer = {"id": "steer-1", "text": "And this"}
        assert it.client.post(it.url + "/steer", json=steer).status_code == 200
        preview = it.revert("steer-1")
        assert preview["queued"] == 1 and not preview["stops_reply"]
        assert it.detail["turn_in_flight"]
        it.settle()
        assert it.texts == ["One", "Whole reply"]


def test_a_steer_the_reply_already_used_stops_and_truncates_it(tmp_path: Path):
    replies = [{"text": "First", "delay_ms": 60}, {"text": "Second", "delay_ms": SLOW}]
    with lesson(tmp_path, *replies) as it:
        it.send("One")
        it.client.post(it.url + "/steer", json={"id": "steer-1", "text": "And this"})
        it.settle()
        it.send("Two")
        until(lambda: it.preview("steer-1")["stops_reply"])
        it.revert("steer-1")
        assert it.texts == ["One", "First", "Two"]


def test_a_main_rewind_deletes_only_the_side_threads_of_deleted_segments(
    tmp_path: Path,
):
    with lesson(tmp_path) as it:
        kept, gone, second = said("A"), said("B"), UserEntry(text="Two")
        it.seed(UserEntry(text="One"), kept, second, gone)
        late = SideExchange(role="user", text="Later question")
        it.side("side_kept", kept.entry_id, SideExchange(role="user", text="Why?"))
        it.side("side_gone", gone.entry_id, SideExchange(role="user", text="Huh?"))
        it.side("side_kept", kept.entry_id, late)
        preview = it.revert(second.entry_id)
        assert preview["side_threads"] == 1 and preview["side_messages"] == 1
        assert it.threads() == {"side_kept": ["Why?", "Later question"]}


def test_a_side_rewind_changes_only_its_own_thread(tmp_path: Path):
    with lesson(tmp_path, {"role": "sideQuestion", "text": "New answer"}) as it:
        reply = said("A")
        it.seed(UserEntry(text="One"), reply)
        q1, a1, q2, a2 = (
            SideExchange(role=role, text=text)
            for role, text in (
                ("user", "Q1"),
                ("assistant", "A1"),
                ("user", "Q2"),
                ("assistant", "A2"),
            )
        )
        it.side("side_a", reply.entry_id, q1, a1, q2, a2)
        it.side("side_b", reply.entry_id, SideExchange(role="user", text="Other"))
        preview = it.revert(q2.id, "side_a")
        assert preview["side_messages"] == 2 and preview["messages"] == 0
        assert it.threads() == {"side_a": ["Q1", "A1"], "side_b": ["Other"]}
        assert it.texts == ["One", "A"]
        assert not it.detail["awaiting_learner"]
        body = {"thread_id": "side_a", "text": "Q2 again", "request_id": "x"}
        assert it.client.post(it.url + "/side-chats", json=body).status_code == 200
        it.client.get(it.url + "/side-chats/side_a/stream")
        assert it.threads()["side_a"] == ["Q1", "A1", "Q2 again", "New answer"]


def test_reverting_a_side_question_discards_its_running_answer(tmp_path: Path):
    answer = {"role": "sideQuestion", "text": "Slow answer", "delay_ms": SLOW}
    with lesson(tmp_path, answer) as it:
        reply = said("A")
        it.seed(UserEntry(text="One"), reply)
        ask = {
            "anchor": {"entry_id": reply.entry_id},
            "text": "Why?",
            "request_id": "ask",
        }
        thread = it.client.post(it.url + "/side-chats", json=ask).json()
        question = thread["messages"][0]["id"]
        assert it.revert(question, thread["id"])["stops_reply"]
        time.sleep(SLOW * 4 / 1000)
        assert it.threads() == {thread["id"]: []}


def test_a_side_rewind_leaves_the_running_lesson_reply_alone(tmp_path: Path):
    with lesson(tmp_path, {"text": "Whole reply", "delay_ms": SLOW}) as it:
        reply = said("A")
        it.seed(UserEntry(text="One"), reply)
        question = SideExchange(role="user", text="Why?")
        it.side("side_a", reply.entry_id, question)
        it.send("Two")
        it.revert(question.id, "side_a")
        assert it.detail["turn_in_flight"]
        it.settle()
        assert it.texts[-1] == "Whole reply"


def test_delivered_side_exchanges_stay_with_the_tutor_without_a_correction(
    tmp_path: Path,
):
    with lesson(tmp_path, {"text": "R1"}, {"text": "R2"}) as it:
        reply = said("A")
        it.seed(UserEntry(text="One"), reply)
        question = SideExchange(role="user", text="Old side question")
        thread = it.side("side_a", reply.entry_id, question)
        it.send("Two")
        it.settle()
        it.revert(question.id, "side_a")
        it.call(
            it.side_store.append,
            it.id,
            thread,
            SideExchange(role="user", text="New side question"),
        )
        it.send("Three")
        it.settle()
        markers = [
            entry["content"]
            for entry in it.entries
            if entry["kind"] == "marker" and entry["entry_id"].startswith("exchange_")
        ]
        assert len(markers) == 2
        assert "Old side question" in markers[0] and "New side question" in markers[1]


def test_a_main_rewind_delivers_surviving_side_exchanges_again(tmp_path: Path):
    with lesson(tmp_path, {"text": "R1"}, {"text": "R2"}) as it:
        reply = said("A")
        it.seed(UserEntry(text="One"), reply)
        it.side("side_a", reply.entry_id, SideExchange(role="user", text="Why?"))
        it.send("Two")
        it.settle()
        target = next(e for e in it.entries if e.get("text") == "Two")
        it.revert(target["entry_id"])
        it.send("Two again")
        it.settle()
        markers = [e for e in it.entries if e["entry_id"].startswith("exchange_")]
        assert len(markers) == 1 and "Why?" in markers[0]["content"]


def test_jobs_of_the_deleted_history_go_and_the_others_stay(tmp_path: Path):
    with lesson(tmp_path) as it:
        jobs = it.state.job_service.jobs_store
        second = UserEntry(text="Two")
        call = {"task": "Look"}
        it.seed(
            UserEntry(text="One"),
            posed("early", tool="research", arguments=call),
            second,
            posed("late", tool="research", arguments=call),
        )
        kept = it.call(jobs.create, it.id, "research", "early", {})
        gone = it.call(jobs.create, it.id, "research", "late", {})
        delivery = JobDelivery(kind="result", status="pending")
        for job in (kept, gone):
            patch = JobPatch(status="done", result={"brief": "x"}, delivery=delivery)
            it.call(jobs.update, job.id, patch)
        assert it.revert(second.entry_id)["jobs"] == 1
        assert [job.id for job in it.call(jobs.list, it.id)] == [kept.id]


def test_images_of_the_restored_draft_outlive_the_orphan_sweep(tmp_path: Path):
    with lesson(tmp_path) as it:
        image = UserImage(
            sha256="a" * 64, extension="png", width=1, height=1, name="x.png"
        )
        blob = tmp_path / "images" / f"{image.sha256}.{image.extension}"
        blob.parent.mkdir(exist_ok=True)
        blob.write_bytes(b"x")
        os.utime(blob, (1, 1))
        message = UserEntry(text="Look", images=[image])
        it.seed(message)
        it.revert(message.entry_id)
        assert blob.stat().st_mtime > time.time() - 60


def test_an_earlier_checkpoint_is_reused_when_a_later_one_is_deleted(tmp_path: Path):
    with lesson(tmp_path) as it:
        one, two, three = (UserEntry(text=text) for text in ("One", "Two", "Three"))

        def checkpoint(last: Entry) -> MarkerEntry:
            return MarkerEntry(
                marker_type="compaction",
                content="summary",
                details={
                    "first_kept_entry_id": last.entry_id,
                    "last_summarized_entry_id": last.entry_id,
                },
            )

        early, late = checkpoint(one), checkpoint(three)
        it.seed(one, two, early, three, late)
        it.revert(three.entry_id, request_id="later")
        assert entry_ids(it) == ids([one, two, early])
        it.revert(two.entry_id, request_id="earlier")
        assert entry_ids(it) == ids([one, early])


def test_a_rewind_while_another_is_confirmed_twice_applies_once(tmp_path: Path):
    with lesson(tmp_path) as it:
        first = UserEntry(text="One")
        it.seed(first, said("A"))
        preview = it.preview(first.entry_id)
        assert it.confirm(preview, first.entry_id, request_id="a").status_code == 200
        second = it.confirm(preview, first.entry_id, request_id="b")
        assert second.status_code == 404
        assert it.detail["rewinds"] == 1


def test_simultaneous_retries_of_one_confirmation_apply_it_once(tmp_path: Path):
    with lesson(tmp_path) as it:
        first = UserEntry(text="One")
        it.seed(first, said("A"))
        version = it.preview(first.entry_id)["version"]
        target = RewindTarget(entry_id=first.entry_id)

        async def both() -> list[object]:
            rewind = it.state.rewind_service.rewind
            return await asyncio.gather(
                *(rewind(it.id, "same", target, version) for _ in range(2))
            )

        assert it.call(both) == [None, None]
        assert it.detail["rewinds"] == 1


def test_a_rewind_waits_for_compaction_and_then_asks_again(tmp_path: Path):
    with lesson(tmp_path) as it:
        first, second = UserEntry(text="One"), UserEntry(text="Two")
        it.seed(first, said("A"), second)
        version = it.preview(first.entry_id)["version"]
        target = RewindTarget(entry_id=first.entry_id)
        runtime = it.state.runtimes.get(it.id)

        async def compact() -> None:
            await asyncio.sleep(0.1)
            checkpoint = new_compaction_marker("Sum", second, first, 10, "fake:fake")
            store = it.state.session_service.entries_store
            await store.append(it.id, [checkpoint])
            runtime.compaction = None

        async def race() -> tuple[object, list[Entry]]:
            runtime.compaction = asyncio.create_task(compact())
            result = await it.state.rewind_service.rewind(it.id, "r1", target, version)
            return result, await it.state.session_service.entries_store.list(it.id)

        result, entries = it.call(race)
        assert isinstance(result, StaleRewind)
        assert len(entries) == 4


def test_a_running_job_of_deleted_history_stops_without_a_notice(tmp_path: Path):
    research = {"question": "Why?", "context": "Lesson"}
    replies = [
        {
            "role": "teacher",
            "tool_calls": [{"name": "research", "id": "r1", "arguments": research}],
        },
        {"role": "teacher", "text": "Dispatched"},
        {"role": "researcher", "text": "Too late", "delay_ms": 2000},
    ]
    with lesson(tmp_path, *replies) as it:
        it.seed(
            UserEntry(text="Teach"),
            *probe_assessment(),
            MarkerEntry(marker_type="probe-handoff", content="handoff"),
            said("Let us begin."),
        )
        it.send("Look it up")
        it.settle()
        runner = it.state.rewind_service.job_runner
        until(lambda: runner.live)
        target = next(e for e in it.entries if e.get("text") == "Look it up")
        assert it.revert(target["entry_id"])["jobs"] == 1
        until(lambda: not runner.live)
        time.sleep(0.05)
        assert it.texts[-1] == "Let us begin."
        assert it.call(runner.jobs_store.list, it.id) == []
        assert not it.detail["turn_in_flight"]


def test_a_rewind_cancels_extraction_but_keeps_what_the_graph_already_has(
    tmp_path: Path,
):
    with lesson(tmp_path) as it:
        first = UserEntry(text="One")
        it.seed(first, said("A"))
        service = it.state.extraction_service
        node = GraphNode(
            id="n_kept",
            name="Kept",
            statement="Kept",
            provenance=[ProvenancePoint(session_id=it.id)],
            created_at="2026-11-16T00:00:00Z",
        )
        merged: list[str] = []

        async def two_batches() -> EmissionStats:
            async with service.graph_store.transaction() as ledger:
                ledger.nodes.append(node)
            merged.append("first")
            await asyncio.sleep(30)
            merged.append("second")
            return EmissionStats()

        async def start() -> None:
            service.tasks[it.id] = asyncio.create_task(two_batches())

        it.call(start)
        until(lambda: merged)
        it.revert(first.entry_id)
        assert it.entries == [] and merged == ["first"]
        graph = it.call(service.graph_store.read)
        assert [kept.id for kept in graph.nodes] == ["n_kept"]


def test_a_failed_reply_is_forgotten_with_its_message(tmp_path: Path):
    with lesson(tmp_path, {"error": "provider down"}) as it:
        it.send("One")
        it.settle()
        assert it.detail["turn_error"] is not None
        it.revert(it.entries[0]["entry_id"])
        detail = it.detail
        assert detail["turn_error"] is None and detail["entries"] == []


def test_a_second_handoff_after_a_rewind_is_saved_under_a_fresh_id(tmp_path: Path):
    done = {"tool_calls": [{"name": "probe_done", "arguments": ASSESSMENT}]}
    replies = [done, {"text": "First plan"}, done, {"text": "Second plan"}]
    with lesson(tmp_path, *replies) as it:

        def handoffs() -> list[str]:
            return [
                entry["entry_id"]
                for entry in it.entries
                if entry.get("marker_type") == "probe-handoff"
            ]

        it.send("Teach")
        until(lambda: "First plan" in it.texts and not it.detail["turn_in_flight"])
        assert handoffs() == [f"steer_probe_{it.id}"]
        it.revert(it.entries[0]["entry_id"])
        it.send("Teach again")
        until(lambda: "Second plan" in it.texts and not it.detail["turn_in_flight"])
        assert handoffs() == [f"steer_probe_{it.id}_2"]


@pytest.mark.parametrize("kind", ["settings", "graph"])
@pytest.mark.parametrize("decision", ["apply", "dismiss"])
def test_a_proposal_decided_after_the_reverted_message_stays_decided(
    tmp_path: Path, kind: str, decision: str
):
    with client_for(tmp_path) as client:
        chat = client.post("/api/sessions", json={"kind": "chat"}).json()["id"]
        it = Lesson(client, chat)
        marker = f"{kind}-proposal-outcome"
        proposal = ToolResultEntry(
            tool_call_id="p",
            tool_name="propose_graph_changes"
            if kind == "graph"
            else "propose_settings_change",
            text="Shown",
            details={"summary": "Change", "items": []},
        )
        later = UserEntry(text="Later")
        outcome = MarkerEntry(
            entry_id=f"{kind}_outcome_{chat}_p",
            marker_type=f"{kind}-proposal-outcome",  # type: ignore[arg-type]
            content=decision,
            details={"tool_call_id": "p", "items": []},
        )
        it.seed(UserEntry(text="One"), proposal, later, said("B"), outcome)
        assert it.revert(later.entry_id)["messages"] == 2
        assert entry_ids(it)[1:] == ids([proposal, outcome])
        assert it.entries[-1]["marker_type"] == marker and it.detail["awaiting_learner"]
        url = f"{it.url}/{kind}-proposals/p/{decision}"
        again = client.post(url, json={"item_ids": ["x"]})
        assert again.status_code == 409 and "already" in again.json()["error"]
        it.revert(it.entries[0]["entry_id"], request_id="all")
        assert it.entries == []


def ask_body(entry_id: str, request_id: str) -> SideAskInput:
    anchor = {"entry_id": entry_id}
    return SideAskInput.model_validate(
        {"anchor": anchor, "text": "Why?", "request_id": request_id}
    )


def slow_extraction(it: Lesson) -> tuple[asyncio.Event, asyncio.Event]:
    """Extraction that ends only once released, so a rewind stays in its wind-down."""
    winding_down, release = asyncio.Event(), asyncio.Event()

    async def extract() -> EmissionStats:
        try:
            await asyncio.sleep(30)
        except asyncio.CancelledError:
            winding_down.set()
            await release.wait()
        return EmissionStats()

    it.state.extraction_service.launch(it.id, extract)
    return winding_down, release


def test_no_side_question_joins_deleted_history_while_a_rewind_winds_down(
    tmp_path: Path,
):
    answer = {"role": "sideQuestion", "text": "Because"}
    with lesson(tmp_path, answer) as it:
        kept, gone, second = said("A"), said("B"), UserEntry(text="Two")
        it.seed(UserEntry(text="One"), kept, second, gone)
        version = it.preview(second.entry_id)["version"]

        async def race() -> list[object]:
            winding_down, release = slow_extraction(it)
            await asyncio.sleep(0)
            rewinding = asyncio.create_task(
                it.state.rewind_service.rewind(
                    it.id, "r1", RewindTarget(entry_id=second.entry_id), version
                )
            )
            await winding_down.wait()
            service = it.state.side_chat_service
            asked = [
                await service.ask(it.id, ask_body(entry.entry_id, f"ask-{i}"))
                for i, entry in enumerate((gone, kept))
            ]
            release.set()
            assert await rewinding is None
            await service.settled(it.id, f"side_{kept.entry_id}")
            return asked

        refused, accepted = it.call(race)
        assert isinstance(refused, SideChatRefused) and refused.status == 409
        assert isinstance(accepted, SideThread)
        assert it.texts == ["One", "A"]
        assert it.threads() == {f"side_{kept.entry_id}": ["Why?", "Because"]}
        assert it.state.side_chat_service.reservations == {}


@pytest.mark.parametrize("main", [True, False])
def test_learner_work_that_arrives_during_the_wind_down_needs_a_new_confirmation(
    tmp_path: Path, main: bool
):
    with lesson(tmp_path) as it:
        message, reply = UserEntry(text="One"), said("A")
        it.seed(message, reply)
        question = SideExchange(role="user", text="Why?")
        thread = it.side("side_a", reply.entry_id, question)
        target = (message.entry_id, None) if main else (question.id, "side_a")
        version = it.preview(*target)["version"]
        service = it.state.rewind_service
        stop = service.stop_side_answers

        async def stop_while_work_arrives(session_id: str, threads: set[str]) -> None:
            await stop(session_id, threads)
            arrived = SideExchange(role="user", text="From the phone")
            await it.side_store.append(session_id, thread, arrived)

        service.stop_side_answers = stop_while_work_arrives
        refused = it.confirm({"version": version}, *target)
        assert refused.status_code == 409
        assert refused.json()["code"] == "rewind_stale"
        assert refused.json()["preview"]["side_messages"] == 2
        assert it.texts == ["One", "A"]
        assert it.threads() == {"side_a": ["Why?", "From the phone"]}

        service.stop_side_answers = stop
        assert it.confirm(refused.json()["preview"], *target).status_code == 200
        assert it.threads() == ({} if main else {"side_a": []})


def test_a_late_title_of_a_reverted_first_message_is_dropped(tmp_path: Path):
    with lesson(tmp_path, {"text": "Hello"}, {"text": "Hello again"}) as it:
        titles = it.state.turn_service.title_service
        releases: dict[str, asyncio.Event] = {}
        generate = titles.generate

        async def held(session_id: str, first_message: UserEntry) -> None:
            releases[first_message.text] = asyncio.Event()
            await generate(session_id, first_message)

        async def title(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
            text = next(text for text in releases if text in str(messages))
            await releases[text].wait()
            return ModelResponse(parts=[ModelText(f"About {text}")])

        async def finish(text: str) -> None:
            releases[text].set()
            while any(not task.done() for task in titles.tasks) and all(
                event.is_set() for event in releases.values()
            ):
                await asyncio.sleep(0.01)

        async def resolve(role: str) -> Any:
            resolved = await resolver(role)
            return replace(resolved, model=FunctionModel(title))

        resolver = titles.resolver_service.resolve
        titles.generate = held
        titles.resolver_service = SimpleNamespace(resolve=resolve)
        it.send("Geometry")
        it.settle()
        until(lambda: "Geometry" in releases)
        it.revert(it.entries[0]["entry_id"])
        it.send("Algebra")
        it.settle()
        until(lambda: "Algebra" in releases)
        it.call(finish, "Algebra")
        until(lambda: it.detail["title"] == "About Algebra")
        it.call(finish, "Geometry")
        assert it.detail["title"] == "About Algebra"


@pytest.mark.parametrize("side_only", [True, False])
def test_rewind_deletes_side_job_links_tombstones_and_workers_across_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, side_only: bool
):
    with lesson(tmp_path) as lab:
        session_id = lab.id
        learner = UserEntry(text="Teach me")
        teaching = said("Lesson to rewind")
        lab.seed(learner, teaching)
        question = SideExchange(role="user", text="Could you show an example?")
        thread = lab.side("side_thread", teaching.entry_id, question)
        target = question.id if side_only else learner.entry_id
        thread_id = thread.id if side_only else None
        before = lab.preview(target, thread_id)
        runner = lab.state.job_service.job_runner
        started = asyncio.Event()
        stopped = asyncio.Event()

        async def hold(job):
            started.set()
            try:
                await asyncio.Future()
            finally:
                stopped.set()

        monkeypatch.setattr(runner, "work", hold)
        call_ids = [f"verstehen-side:{question.id}:{number}" for number in range(2)]
        jobs = [
            lab.call(
                runner.jobs_store.create, lab.id, "research", call_id, {"question": "Q"}
            )
            for call_id in call_ids
        ]
        lab.call(runner.start, jobs[0].id)
        lab.call(asyncio.wait_for, started.wait(), 3)
        preview = lab.revert(target, thread_id)
        assert preview["jobs"] == 2 and preview["version"] != before["version"]
        lab.call(asyncio.wait_for, stopped.wait(), 3)

        async def stored():
            async with runner.jobs_store.database.read() as connection:
                links = await connection.execute_fetchall(
                    "SELECT job_id FROM session_jobs WHERE session_id = ?", (lab.id,)
                )
                executions = await connection.execute_fetchall("SELECT id FROM jobs")
                tombstones = await connection.execute_fetchall(
                    "SELECT entity, entity_id FROM sync_tombstones"
                )
            return list(links), list(executions), {tuple(row) for row in tombstones}

        links, executions, tombstones = lab.call(stored)
        assert links == [] and executions == []
        assert {("session_job", f"{lab.id}:{job.id}") for job in jobs} <= tombstones
        assert {
            ("job_call", f"{lab.id}:{call_id}") for call_id in call_ids
        } <= tombstones
        removed = lab.call(lab.state.rewind_service.rewinds_store.removed, lab.id)
        assert set(removed.jobs) == {job.id for job in jobs}
        assert set(removed.job_calls) == set(call_ids)

    with client_for(tmp_path, []) as client:
        reopened = Lesson(client, session_id)
        service = reopened.state.job_service
        started_again = []
        monkeypatch.setattr(service.job_runner, "start", started_again.append)
        service.last_sweep = -float("inf")
        reopened.call(service.sweep)
        assert started_again == []
        assert reopened.call(service.jobs_store.list, session_id) == []
