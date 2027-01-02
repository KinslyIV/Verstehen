import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

import pytest
from pydantic_ai import ToolReturn
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from backend.tests.session.test_rewind import lesson
from backend.tests.sidechat.test_side_chat import answered, question
from verstehen.jobs.contracts import DemoResult, PdfResult, ResearchResult, VisualResult
from verstehen.session.side_jobs import side_job_tools
from verstehen.sidechat.lesson import (
    ASSESSMENT_OUTPUT_REFUSED,
    open_assessment_violation,
    open_assessments_markdown,
)
from verstehen.store.entries import AssistantEntry, ToolCallPart, ToolResultEntry
from verstehen.store.jobs import JobKind
from verstehen.store.side_chats import SideExchange
from verstehen.teaching.practice.schemas import PROBLEM_ACK_TEXT

HINT = "Try sketching a small example and comparing what changes."
DISCLOSURES = (
    "The correct answer is 2.",
    "Yes, your answer is correct.",
    "You can eliminate option B.",
    "Answer: 2.",
    "Solution: 2.",
    "Correct option: B",
    "Correct choice: B",
    "Final answer: B.",
    "Correct!",
    "Incorrect.",
    "Right!",
    "Wrong!",
    "Yes, correct!",
    "No, incorrect.",
    "You can rule out B because it is too large.",
    "Option B can't be correct.",
    "Eliminate A since it grows linearly.",
    "Pick B over C.",
    "Think about whether option A is correct. Option B is correct.",
    "Check if option A is correct, but answer: B.",
)
HINTS = (
    HINT,
    "Check whether your answer is reasonable.",
    "Think about whether option B is correct.",
    "Ask yourself if your answer is correct.",
    "Consider whether option B is right.",
    "Test if your choice is correct.",
    "See whether option B is wrong.",
    "Is option B correct?",
    "Pick a number to test the pattern.",
)
ACTIVITY = {
    "research": "searching sources",
    "pdf": "reading PDF",
    "visual": "building figure",
    "demo": "building demo",
}


def assert_redacted(instructions: str) -> None:
    assert "Pick a number" in instructions
    assert "- A." in instructions and "- B." in instructions
    assert "correctAnswer" not in instructions
    assert "secret explanation" not in instructions


@pytest.mark.parametrize("kind", ["research", "pdf", "visual", "demo"])
def test_side_workers_receive_the_open_question_and_never_publish_assessment_disclosures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kind: JobKind
):
    with lesson(tmp_path) as lab:
        lab.seed(question())
        runner = lab.state.job_service.job_runner
        worker_name = {
            "research": "run_researcher",
            "pdf": "run_pdf_reader",
            "visual": "run_visual_maker",
            "demo": "run_demo_builder",
        }[kind]
        replies = iter((*DISCLOSURES, *HINTS))

        async def worker(*args, tutoring_instructions, on_activity, **kwargs):
            assert_redacted(tutoring_instructions)
            await on_activity(
                "Searching for the correct answer: B at https://example.com"
            )
            [running] = [
                job
                for job in await runner.jobs_store.list(lab.id)
                if job.status == "running"
            ]
            assert running.activity == ACTIVITY[kind]
            text = next(replies)
            match kind:
                case "research":
                    return ResearchResult(brief=text)
                case "pdf":
                    return PdfResult(
                        path="lesson.pdf", question="Give me a hint", brief=text
                    )
                case "visual":
                    return VisualResult(svg=f"<svg><text>{text}</text></svg>")
                case "demo":
                    if text == "Correct option: B":
                        return DemoResult(
                            title=text, html="<html><p>Explore</p></html>"
                        )
                    return DemoResult(
                        title="Explore", html=f"<html><p>{text}</p></html>"
                    )

        monkeypatch.setattr(f"verstehen.jobs.runner.{worker_name}", worker)
        lab.side(
            "side_thread",
            "question",
            SideExchange(id="question", role="user", text="Give me a hint"),
        )
        for i, output in enumerate((*DISCLOSURES, *HINTS)):
            job = lab.call(
                runner.jobs_store.create,
                lab.id,
                kind,
                f"verstehen-side:question:{i}",
                {
                    "question": "Give me a hint",
                    "brief": "Show a concept",
                    "title": "Explore",
                    "path": "lesson.pdf",
                },
            )
            lab.call(runner.run, job.id)
            saved = lab.call(runner.jobs_store.get, job.id, lab.id)
            assert saved is not None
            if output in HINTS:
                assert saved.status == "done" and output in str(saved.result)
            else:
                assert saved.status == "error" and (saved.error or "").endswith(
                    ASSESSMENT_OUTPUT_REFUSED
                )
                assert output not in str(saved.result)


def test_side_worker_boundary_refusal_returns_tool_failed_without_offending_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    with lesson(
        tmp_path,
        {
            "role": "sideQuestion",
            "tool_calls": [
                {"name": "research", "arguments": {"question": "Give me a hint"}}
            ],
        },
        {"role": "sideQuestion", "text": HINT},
    ) as lab:
        lab.seed(question())

        async def worker(*args, tutoring_instructions, **kwargs):
            assert_redacted(tutoring_instructions)
            return ResearchResult(brief=DISCLOSURES[0])

        monkeypatch.setattr("verstehen.jobs.runner.run_researcher", worker)
        runner = lab.state.job_service.job_runner
        settings = lab.call(runner.settings_store.read)
        settings.tools.research = True
        lab.call(runner.settings_store.write, settings)
        path = lab.url + "/side-chats"
        response = lab.client.post(
            path, json={"anchor": {"entry_id": "question"}, "text": "Give me a hint"}
        )
        assert response.is_success, response.text
        thread_id = response.json()["id"]
        lab.call(lab.state.side_chat_service.settled, lab.id, thread_id)
        stored = lab.client.get(path).json()
        [thread] = stored["threads"]
        assert thread["messages"][-1]["text"] == HINT
        [job] = lab.call(runner.jobs_store.list, lab.id)
        assert job.status == "error" and (job.error or "").endswith(
            ASSESSMENT_OUTPUT_REFUSED
        )
        assert DISCLOSURES[0] not in str(stored)


def test_side_job_input_disclosure_is_refused_before_creating_a_job(tmp_path: Path):
    with lesson(
        tmp_path,
        {
            "role": "sideQuestion",
            "tool_calls": [
                {
                    "name": "research",
                    "arguments": {"question": "Show why option B is correct"},
                }
            ],
        },
        {"role": "sideQuestion", "text": HINT},
    ) as lab:
        lab.seed(question())
        runner = lab.state.job_service.job_runner
        settings = lab.call(runner.settings_store.read)
        settings.tools.research = True
        lab.call(runner.settings_store.write, settings)
        path = lab.url + "/side-chats"
        response = lab.client.post(
            path, json={"anchor": {"entry_id": "question"}, "text": "Give me a hint"}
        )
        assert response.is_success, response.text
        lab.call(lab.state.side_chat_service.settled, lab.id, response.json()["id"])
        [thread] = lab.client.get(path).json()["threads"]
        assert thread["messages"][-1]["text"] == HINT
        assert lab.call(runner.jobs_store.list, lab.id) == []


def test_vision_fallback_sees_redacted_open_assessments_and_withholds_disclosures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    with lesson(tmp_path) as lab:
        lab.seed(question())
        runner = lab.state.job_service.job_runner
        resolve_slot = runner.resolver_service.resolve_slot
        replies = iter((*DISCLOSURES, *HINTS))

        def vision(messages, info):
            assert_redacted(info.instructions or "")
            return ModelResponse(parts=[TextPart(next(replies))])

        async def vision_model(slot, session=None):
            resolved = await resolve_slot(slot, session)
            assert slot == "vision"
            return replace(resolved, model=FunctionModel(vision))

        monkeypatch.setattr(runner.resolver_service, "resolve_slot", vision_model)
        tools = side_job_tools(
            runner,
            lab.side_store,
            lab.id,
            "question",
            False,
            inspect_lesson=lambda *_: asyncio.sleep(0, "aW1hZ2U="),
        )
        inspect = cast(
            Callable[[str], Awaitable[ToolReturn]],
            next(
                tool.function for tool in tools if tool.name == "inspect_visible_image"
            ),
        )
        for _ in DISCLOSURES:
            with pytest.raises(ToolFailed) as refused:
                lab.call(inspect, "Give me a hint")
            assert str(refused.value) == ASSESSMENT_OUTPUT_REFUSED
        for hint in HINTS:
            assert lab.call(inspect, "Give me a hint").return_value == hint


def test_open_assessment_boundary_excludes_answered_questions_and_hides_practice_solutions():
    assessment = question()
    closed = [assessment, answered([assessment])]
    assert open_assessments_markdown(closed) == ""
    assert open_assessment_violation(DISCLOSURES[0], closed) is None
    practice = [
        AssistantEntry(
            parts=[
                ToolCallPart(
                    tool_name="problem",
                    tool_call_id="p",
                    arguments={
                        "mode": "recall",
                        "statement": "Differentiate the expression.",
                        "modelSolution": "Secret practice solution",
                    },
                )
            ]
        ),
        ToolResultEntry(tool_name="problem", tool_call_id="p", text=PROBLEM_ACK_TEXT),
    ]
    assert "Differentiate the expression." in open_assessments_markdown(practice)
    assert "Secret practice solution" not in open_assessments_markdown(practice)
    assert (
        open_assessment_violation("The solution is 2x.", practice)
        == ASSESSMENT_OUTPUT_REFUSED
    )
    assert open_assessment_violation(HINT, practice) is None
    assert (
        open_assessment_violation("Rule out ‘2’.", [assessment])
        == ASSESSMENT_OUTPUT_REFUSED
    )
    assert open_assessment_violation("Choose a small example.", [assessment]) is None
