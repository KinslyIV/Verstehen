import asyncio
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from backend.tests.graph.test_extraction import (
    function_model,
    resolved_model,
    tool_response,
)
from backend.tests.session.test_rewind import Lesson, lesson, said, until
from verstehen.graph.coverage import coverage_of
from verstehen.providers.accounts import AccountUnavailable
from verstehen.providers.fake import script_role
from verstehen.session.results import Refused
from verstehen.session.rewind import RewindTarget
from verstehen.store.entries import AssistantEntry, UserEntry
from verstehen.store.graph import CoverageEntry
from verstehen.store.side_chats import SideAnchor, SideExchange, SideThread


class Extractor:
    """The real extraction pipeline on a scripted model: which lesson text it was asked about."""

    def __init__(self, it: Lesson):
        self.it, self.service = it, it.state.extraction_service
        self.prompts: list[str] = []
        self.fail_on: str | None = None
        self.refusal: Exception | None = None
        self.gate: asyncio.Event | None = None
        self.service.resolver_service = SimpleNamespace(resolve=self.resolve)

    async def resolve(self, role: str) -> Any:
        if self.refusal is not None:
            raise self.refusal
        return resolved_model(function_model(self.respond))

    async def respond(self, messages: Any, info: Any) -> Any:
        if script_role.get() != "extractor":
            return tool_response("submit_review", {"links": []})
        prompt = str(messages[0].parts[-1].content)
        self.prompts.append(prompt)
        if self.gate is not None:
            await self.gate.wait()
        if self.fail_on is not None and self.fail_on in prompt:
            raise RuntimeError("429 rate limit")
        claim = {
            "id": "p1",
            "name": "Claim",
            "statement": f"Claim {len(self.prompts)}",
            "messageId": prompt.split("TEACHER [")[1].split("]")[0],
        }
        return tool_response("submit_findings", {"propositions": [claim], "chains": []})

    def asked(self, word: str) -> int:
        return sum(word in prompt for prompt in self.prompts)

    @property
    def nodes(self) -> int:
        return len(self.it.call(self.service.graph_store.read).nodes)

    @property
    def uncovered(self) -> int:
        return self.it.call(self.service.coverage, self.it.id).uncovered_count

    def configure(self, **graph: object) -> None:
        response = self.it.client.put("/api/settings", json={"graph": graph})
        assert response.status_code == 200, response.text

    def cover(self, reply: AssistantEntry) -> None:
        [slot] = coverage_of([reply], [], self.it.id).slots

        async def save() -> None:
            async with self.service.graph_store.transaction() as ledger:
                ledger.coverage.append(
                    CoverageEntry(
                        session_id=self.it.id,
                        fp=slot.fp,
                        tokens=slot.tokens,
                        folded_at="2026-12-17T00:00:00Z",
                    )
                )

        self.it.call(save)

    def revert(self, entry_id: str, request_id: str = "r1", extract: bool = True):
        body = {
            "request_id": request_id,
            "target": {"entry_id": entry_id},
            "version": self.it.preview(entry_id)["version"],
            "extract_before_revert": extract,
        }
        return self.it.client.post(self.it.url + "/rewind", json=body)


@contextmanager
def extracting(tmp_path: Path, *replies: dict) -> Iterator[tuple[Lesson, Extractor]]:
    with lesson(tmp_path, *replies) as it:
        yield it, Extractor(it)


def refused(response: Any) -> str:
    assert response.status_code == 409, response.text
    assert response.json()["code"] == "extraction_failed"
    assert response.json()["error"].startswith("Nothing was deleted. ")
    return response.json()["error"]


def test_only_the_discarded_teaching_the_graph_lacks_is_extracted(tmp_path: Path):
    with extracting(tmp_path) as (it, extractor):
        extractor.configure(enabled=False)
        second, covered = UserEntry(text="Two"), said("Covered")
        it.seed(UserEntry(text="One"), said("Kept"), second, covered, said("Missing"))
        extractor.cover(covered)
        assert it.preview(second.entry_id)["unextracted_count"] == 1
        assert extractor.revert(second.entry_id).status_code == 200
        assert it.texts == ["One", "Kept"]
        assert len(extractor.prompts) == 1 and extractor.asked("Missing") == 1
        assert extractor.asked("TEACHER") == 1 and not extractor.asked("Kept")
        assert extractor.nodes == 1 and extractor.uncovered == 1


def test_nothing_is_extracted_without_the_choice_or_without_need(tmp_path: Path):
    with extracting(tmp_path) as (it, extractor):
        first, second, reply = UserEntry(text="One"), UserEntry(text="Two"), said("B")
        it.seed(first, said("A"), second, reply)
        assert extractor.revert(second.entry_id, extract=False).status_code == 200
        third = UserEntry(text="Three")
        it.seed(third)
        assert it.preview(third.entry_id)["unextracted_count"] == 0
        extractor.refusal = RuntimeError("must not be resolved")
        assert extractor.revert(third.entry_id, "r2").status_code == 200
        assert it.texts == ["One", "A"] and extractor.prompts == []


@pytest.mark.parametrize("kind", ["practice", "chat"])
def test_only_lessons_count_unextracted_teaching(tmp_path: Path, kind: str):
    with extracting(tmp_path) as (it, extractor):
        created = it.client.post("/api/sessions", json={"kind": kind}).json()
        other = Lesson(it.client, created["id"])
        message = UserEntry(text="One")
        other.seed(message, said("A"))
        assert other.preview(message.entry_id)["unextracted_count"] == 0
        extractor.it = other
        assert extractor.revert(message.entry_id).status_code == 200
        assert other.entries == [] and extractor.prompts == []


def test_a_failed_batch_deletes_nothing_and_a_retry_extracts_only_the_rest(
    tmp_path: Path,
):
    with extracting(tmp_path) as (it, extractor):
        extractor.configure(extraction_chunk_tokens=500)
        first = UserEntry(text="One")
        good, bad = (said(word + "x" * 2100) for word in ("GOOD", "BAD"))
        it.seed(first, good, bad)
        extractor.fail_on = "BAD"
        assert "rate-limited" in refused(extractor.revert(first.entry_id))
        assert len(it.entries) == 3 and it.detail["rewinds"] == 0
        assert extractor.nodes == 1
        assert it.preview(first.entry_id)["unextracted_count"] == 1
        assert not it.detail["turn_in_flight"]
        assert it.state.side_chat_service.reservations == {}

        extractor.fail_on = None
        extractor.prompts.clear()
        assert extractor.revert(first.entry_id).status_code == 200
        assert it.entries == [] and extractor.nodes == 2
        assert extractor.asked("BAD") == 1 and not extractor.asked("GOODx")

        it.seed(UserEntry(text="New"), said("New teaching"))
        body = {
            "request_id": "r1",
            "target": {"entry_id": first.entry_id},
            "version": "any",
            "extract_before_revert": True,
        }
        assert it.client.post(it.url + "/rewind", json=body).status_code == 200
        assert it.texts == ["New", "New teaching"] and len(extractor.prompts) == 1


def test_extraction_that_cannot_run_refuses_before_stopping_the_reply(tmp_path: Path):
    reply = {"text": "Whole reply", "delay_ms": 150}
    with extracting(tmp_path, reply) as (it, extractor):
        first = UserEntry(text="One")
        it.seed(first, said("A"))
        it.send("Two")
        extractor.refusal = AccountUnavailable("Sign in again.")
        assert "Sign in again." in refused(extractor.revert(first.entry_id))
        assert it.detail["turn_in_flight"]
        it.settle()
        assert it.texts == ["One", "A", "Two", "Whole reply"]


def test_a_running_reply_ends_first_and_its_text_is_extracted_too(tmp_path: Path):
    reply = {"text": "Streaming words that take a while", "delay_ms": 150}
    with extracting(tmp_path, reply) as (it, extractor):
        it.send("One")
        message = it.entries[0]["entry_id"]
        until(lambda: it.preview(message)["unextracted_count"] == 1)
        assert extractor.revert(message).status_code == 200
        assert it.entries == [] and extractor.asked("Streaming") == 1


@pytest.mark.parametrize("stopped", [False, True])
def test_a_run_already_in_flight_is_awaited_instead_of_overlapped(
    tmp_path: Path, stopped: bool
):
    with extracting(tmp_path) as (it, extractor):
        first = UserEntry(text="One")
        it.seed(first, said("Teaching"))
        version = it.preview(first.entry_id)["version"]

        async def race() -> tuple[object, int]:
            extractor.gate = asyncio.Event()
            assert await extractor.service.start(it.id) is not None
            while not extractor.prompts:
                await asyncio.sleep(0)
            rewind = asyncio.create_task(
                it.state.rewind_service.rewind(
                    it.id, "r1", RewindTarget(entry_id=first.entry_id), version, True
                )
            )
            await asyncio.sleep(0.05)
            running = len(extractor.prompts)
            if stopped:
                extractor.service.abort(it.id)
                while len(extractor.prompts) < 2:
                    await asyncio.sleep(0)
                extractor.service.abort(it.id)
            extractor.gate.set()
            return await rewind, running

        result, running = it.call(race)
        assert running == 1
        if stopped:
            assert isinstance(result, Refused)
            assert "Extraction was stopped." in str(result.reason["error"])
            assert it.texts == ["One", "Teaching"]
        else:
            assert result is None and len(extractor.prompts) == 1
            assert it.entries == []


def test_side_work_that_appears_during_extraction_needs_a_new_confirmation(
    tmp_path: Path,
):
    with extracting(tmp_path) as (it, extractor):
        first, reply = UserEntry(text="One"), said("Teaching")
        it.seed(first, reply)
        extract = extractor.service.extract_entries

        async def extract_while_work_arrives(session_id: str, ids: set[str]) -> None:
            await extract(session_id, ids)
            thread = SideThread(id="side_a", anchor=SideAnchor(entry_id=reply.entry_id))
            question = SideExchange(role="user", text="From the phone")
            await it.side_store.append(session_id, thread, question)

        extractor.service.extract_entries = extract_while_work_arrives
        response = extractor.revert(first.entry_id)
        assert response.status_code == 409
        assert response.json()["code"] == "rewind_stale"
        assert response.json()["preview"]["side_messages"] == 1
        assert response.json()["preview"]["unextracted_count"] == 0
        assert it.texts == ["One", "Teaching"]
