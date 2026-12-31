import asyncio
import json
from pathlib import Path

from pydantic_ai.messages import ModelRequest, ModelResponse, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from backend.tests.session.test_turns import completed, scripted, turn_service_context
from verstehen.jobs.markers import marker_id
from verstehen.session.cause import is_background_cause
from verstehen.session.projection import to_llm_messages
from verstehen.session.results import Refused
from verstehen.session.turns import TurnInput, TurnService, TurnState
from verstehen.store.entries import (
    AssistantEntry,
    Entry,
    LessonReference,
    MarkerEntry,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.graph import GraphNode, ProvenancePoint
from verstehen.store.jobs import JobDelivery, JobPatch
from verstehen.teaching.practice.healing import (
    heal_encoded_arguments,
    resolve_target_id,
)
from verstehen.teaching.practice.schemas import (
    CONCLUDE_ACK_TEXT,
    NEXT_PROBLEM_TEXT,
    PROBLEM_ACK_TEXT,
    ConcludeInput,
    ProblemInput,
)
from verstehen.teaching.practice.state import (
    active_problem_of,
    concluded_by_dismissal_pair,
    model_solution_for_conclude,
    new_problem_dismissed_marker,
    pending_problem_dismissal_of,
    problem_input_for_conclude,
)
from verstehen.teaching.questions.inputs import DismissInput
from verstehen.teaching.questions.pending import needs_continuation

PROBLEM = {
    "statement": "Differentiate $x^2$.",
    "mode": "recall",
    "modelSolution": "$2x$",
}
CONCLUDE = {
    "outcome": "solved",
    "verdict": "Correct.",
    "rung": None,
    "missClass": None,
    "retest": False,
}


def calls(*items: tuple[str, dict | str, str]):
    return {
        index: DeltaToolCall(
            name=name,
            json_args=arguments
            if isinstance(arguments, str)
            else json.dumps(arguments),
            tool_call_id=call_id,
        )
        for index, (name, arguments, call_id) in enumerate(items)
    }


def result_parts(request) -> list[ToolReturnPart]:
    assert isinstance(request, ModelRequest)
    return [part for part in request.parts if isinstance(part, ToolReturnPart)]


async def practice_session(service: TurnService) -> str:
    return (await service.sessions_store.create("Practice", kind="practice")).id


async def seed_nodes(service: TurnService) -> None:
    async with service.graph_store.transaction() as ledger:
        for id, name in (("n_chain", "Chain rule"), ("n_power", "Power rule")):
            ledger.nodes.append(
                GraphNode(
                    id=id,
                    name=name,
                    statement=name,
                    provenance=[ProvenancePoint(session_id="s1")],
                    created_at="2026-11-16T00:00:00Z",
                )
            )


async def run_turn(service: TurnService, session_id: str, input: TurnInput):
    result = await service.start(session_id, input)
    assert isinstance(result, TurnState) and result.run is not None
    await completed(result.run)
    return result.run


def text_input(text: str = "Drill me") -> TurnInput:
    return TurnInput(type="text", text=text)


def kinds(entries: list[Entry]) -> list[str]:
    return [
        entry.marker_type if isinstance(entry, MarkerEntry) else entry.kind
        for entry in entries
    ]


def scripted_stream(*replies):
    requests: list[list] = []

    async def stream(messages, info: AgentInfo):
        requests.append(list(messages))
        reply = replies[len(requests) - 1]
        yield reply

    return FunctionModel(stream_function=stream), requests


def test_pose_saves_and_streams_clean_ack_and_ends_turn(tmp_path: Path):
    async def scenario():
        model, requests = scripted_stream(calls(("problem", PROBLEM, "p1")))
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            run = await run_turn(service, session_id, text_input())
            entries = await service.entries_store.list(session_id)
            assert kinds(entries) == ["user", "assistant", "tool_result"]
            ack = entries[-1]
            assert isinstance(ack, ToolResultEntry)
            assert (ack.text, ack.is_error, ack.details) == (
                PROBLEM_ACK_TEXT,
                False,
                None,
            )
            ends = [e for e in run.log if e.type == "message_end"]
            assert [e.results for e in ends] == [[ack]]
            assert len(requests) == 1
            active = active_problem_of(entries)
            assert active is not None and active.tool_call_id == "p1"
            assert not needs_continuation(entries)

    asyncio.run(scenario())


def test_practice_agent_toolset_and_instructions(tmp_path: Path):
    async def scenario():
        seen: list[tuple[set[str], str]] = []

        async def stream(messages, info: AgentInfo):
            seen.append(
                ({tool.name for tool in info.function_tools}, str(info.instructions))
            )
            yield "Hello"

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            tools, instructions = seen[0]
            assert tools == {
                "problem",
                "conclude",
                "practice_summary",
                "show_image",
                "read",
                "ls",
                "find",
                "grep",
                "list_attached_files",
                "research",
                "pdf",
                "list_sessions",
                "list_propositions",
            }
            assert "running practice sessions" in instructions
            assert "Use `show_image` for allowed local images." in instructions
            assert "learner-files" not in instructions.lower()

    asyncio.run(scenario())


def test_pose_heals_arguments_and_canonicalizes_targets_on_the_record(tmp_path: Path):
    async def scenario():
        encoded = {
            **PROBLEM,
            "mode": '"discrimination"',
            "target": '[" chain RULE ", "n_power"]',
        }
        model, _ = scripted_stream(calls(("problem", encoded, "p1")))
        async with turn_service_context(tmp_path, model) as (service, _):
            await seed_nodes(service)
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            entries = await service.entries_store.list(session_id)
            active = active_problem_of(entries)
            assert active is not None
            assert active.input == {
                **PROBLEM,
                "mode": "discrimination",
                "target": ["n_chain", "n_power"],
            }

    asyncio.run(scenario())


def test_empty_target_is_omitted_without_reading_the_graph(tmp_path: Path, monkeypatch):
    async def unexpected_read():
        raise AssertionError("an untagged problem needs no graph")

    async def scenario():
        model, _ = scripted_stream(calls(("problem", {**PROBLEM, "target": []}, "p1")))
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            monkeypatch.setattr(service.graph_store, "read", unexpected_read)
            await run_turn(service, session_id, text_input())
            active = active_problem_of(await service.entries_store.list(session_id))
            assert active is not None and active.input == PROBLEM

    asyncio.run(scenario())


def test_unknown_target_is_retried_without_arming_the_gate(tmp_path: Path):
    async def scenario():
        bad = {**PROBLEM, "target": ["n_missing"]}
        good = {**PROBLEM, "target": ["Power Rule"]}
        model, requests = scripted_stream(
            calls(("problem", bad, "p_bad")), calls(("problem", good, "p_good"))
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            await seed_nodes(service)
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            entries = await service.entries_store.list(session_id)
            assert kinds(entries) == [
                "user",
                "assistant",
                "tool_result",
                "assistant",
                "tool_result",
            ]
            refusal, ack = entries[2], entries[4]
            assert isinstance(refusal, ToolResultEntry) and refusal.is_error
            assert "is not a known proposition" in refusal.text
            assert isinstance(ack, ToolResultEntry) and not ack.is_error
            active = active_problem_of(entries)
            assert active is not None and active.tool_call_id == "p_good"
            assert isinstance(active.input, dict)
            assert active.input["target"] == ["n_power"]
            assert [p.outcome for p in result_parts(requests[1][-1])] == ["retried"]

    asyncio.run(scenario())


def test_second_pose_while_active_is_rejected(tmp_path: Path):
    async def scenario():
        model, _ = scripted_stream(
            calls(("problem", PROBLEM, "p1")),
            calls(("problem", PROBLEM, "p2")),
            "Still on the first problem.",
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            await run_turn(
                service,
                session_id,
                TurnInput(type="thinking", problem_call_id="p1", text="Maybe 2x"),
            )
            entries = await service.entries_store.list(session_id)
            refusal = next(
                e for e in entries if isinstance(e, ToolResultEntry) and e.is_error
            )
            assert refusal.tool_call_id == "p2"
            assert "a problem is already active" in refusal.text
            active = active_problem_of(entries)
            assert active is not None and active.tool_call_id == "p1"

    asyncio.run(scenario())


def test_conclude_requires_an_active_problem(tmp_path: Path):
    async def scenario():
        model, _ = scripted_stream(
            calls(("conclude", CONCLUDE, "c1")), "Nothing to conclude."
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            entries = await service.entries_store.list(session_id)
            refusal = entries[2]
            assert isinstance(refusal, ToolResultEntry) and refusal.is_error
            assert "no active problem to conclude" in refusal.text

    asyncio.run(scenario())


def test_conclude_frees_the_gate_and_the_turn_continues(tmp_path: Path):
    async def scenario():
        model, _ = scripted_stream(
            calls(("problem", PROBLEM, "p1")),
            calls(("conclude", CONCLUDE, "c1")),
            "Well done.",
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            await run_turn(
                service,
                session_id,
                TurnInput(type="thinking", problem_call_id="p1", text="2x"),
            )
            entries = await service.entries_store.list(session_id)
            assert kinds(entries) == [
                "user",
                "assistant",
                "tool_result",
                "practice-thinking",
                "assistant",
                "tool_result",
                "assistant",
            ]
            conclusion = entries[5]
            assert isinstance(conclusion, ToolResultEntry)
            assert conclusion.text == CONCLUDE_ACK_TEXT and not conclusion.is_error
            assert active_problem_of(entries) is None

    asyncio.run(scenario())


def test_mid_turn_conclude_then_pose_pair_works(tmp_path: Path):
    async def scenario():
        second = {**PROBLEM, "statement": "Differentiate $x^3$."}
        voided = {**CONCLUDE, "outcome": "voided"}
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")),
            calls(("conclude", voided, "c1")),
            calls(("problem", second, "p2")),
            calls(("conclude", CONCLUDE, "c2")),
            calls(("problem", second, "p3")),
            "Waiting for next problem.",
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            # voided -> problem works in the same turn
            await run_turn(
                service,
                session_id,
                TurnInput(
                    type="thinking", problem_call_id="p1", text="", action="step-down"
                ),
            )
            entries = await service.entries_store.list(session_id)
            assert not any(
                isinstance(e, ToolResultEntry) and e.is_error for e in entries
            )
            active = active_problem_of(entries)
            assert active is not None and active.tool_call_id == "p2"

            # non-voided -> problem is rejected by the pause law
            await run_turn(
                service,
                session_id,
                TurnInput(type="thinking", problem_call_id="p2", text="3x^2"),
            )
            refused = result_parts(requests[-1][-1])[0]
            assert refused.outcome == "retried"
            assert "[NEXT PROBLEM]" in str(refused.content)
            entries = await service.entries_store.list(session_id)
            assert active_problem_of(entries) is None

    asyncio.run(scenario())


def test_problem_alone_ends_the_turn(tmp_path: Path):
    async def scenario():
        model, requests = scripted_stream(calls(("problem", PROBLEM, "p1")))
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            assert len(requests) == 1

    asyncio.run(scenario())


def test_problem_with_sibling_tools_ends_the_turn_and_keeps_every_result(
    tmp_path: Path,
):
    async def scenario():
        model, requests = scripted_stream(
            calls(("ls", {"path": "."}, "ls1"), ("problem", PROBLEM, "p1")),
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            entries = await service.entries_store.list(session_id)
            assert len(requests) == 1
            assert [
                e.tool_call_id for e in entries if isinstance(e, ToolResultEntry)
            ] == ["ls1", "p1"]
            assert active_problem_of(entries) is not None
            assert not needs_continuation(entries)

    asyncio.run(scenario())


def test_truncated_response_fails_every_call_before_any_runs(tmp_path: Path):
    async def scenario():
        model = scripted(
            tmp_path,
            [
                {
                    "tool_calls": [
                        {"name": "research", "arguments": {"question": "chain rule"}},
                        {"name": "unfinished_tool", "arguments": {}},
                        {"name": "problem", "arguments": PROBLEM},
                    ],
                    "stop_reason": "length",
                },
                {"text": "Retrying."},
            ],
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            entries = await service.entries_store.list(session_id)
            results = [e for e in entries if isinstance(e, ToolResultEntry)]
            assert len(results) == 3 and all(r.is_error for r in results)
            assert all("output token limit" in r.text for r in results)
            assert await service.jobs_store.list(session_id) == []
            assert active_problem_of(entries) is None

    asyncio.run(scenario())


def test_truncated_and_schema_invalid_research_share_the_retry_limit(tmp_path: Path):
    async def scenario():
        invalid = {"tool_calls": [{"name": "research", "arguments": {}}]}
        truncated = {
            "tool_calls": [{"name": "research", "arguments": {"question": "Why?"}}],
            "stop_reason": "length",
        }
        replies = [invalid, truncated] * 5 + [invalid, {"text": "Too many retries"}]
        async with turn_service_context(tmp_path, scripted(tmp_path, replies)) as (
            service,
            _,
        ):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            entries = await service.entries_store.list(session_id)
            failures = [
                entry for entry in entries if isinstance(entry, ToolResultEntry)
            ]
            assert len(failures) == 10 and all(entry.is_error for entry in failures)
            last = entries[-1]
            assert isinstance(last, AssistantEntry) and last.stop_reason == "error"
            assert "exceeded max retries count of 10" in (last.error_text or "")
            assert await service.jobs_store.list(session_id) == []

    asyncio.run(scenario())


def test_thinking_with_a_lesson_quote_saves_it_and_shows_it_to_the_model(
    tmp_path: Path,
):
    async def scenario():
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")), "Close, keep going."
        )
        quote = LessonReference(entry_id="t1", quote="Power rule")
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            await run_turn(
                service,
                session_id,
                TurnInput(
                    type="thinking",
                    problem_call_id="p1",
                    text="Maybe 2x",
                    references=[quote],
                ),
            )
            sent = str(requests[1][-1].parts[-1].content)  # type: ignore[union-attr]
            assert (
                'Your thinking:\n[Quoted from an earlier tutor message]\n"Power rule"\n\nMaybe 2x'
                in sent
            )
            marker = next(
                e
                for e in await service.entries_store.list(session_id)
                if isinstance(e, MarkerEntry)
            )
            assert isinstance(marker.details, dict)
            assert marker.details["references"] == [
                {"entry_id": "t1", "quote": "Power rule"}
            ]

    asyncio.run(scenario())


def test_thinking_reaches_the_model_as_a_labeled_learner_message(tmp_path: Path):
    async def scenario():
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")), "Close, keep going."
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            await run_turn(
                service,
                session_id,
                TurnInput(type="thinking", problem_call_id="p1", text="Maybe 2x"),
            )
            last = requests[1][-1]
            assert isinstance(last, ModelRequest)
            assert "Your thinking:\nMaybe 2x" in str(last.parts[-1].content)  # type: ignore[union-attr]
            assert isinstance(requests[1][1], ModelResponse)

    asyncio.run(scenario())


def test_dismissal_saves_a_marker_without_a_turn_and_the_next_input_carries_the_conclude(
    tmp_path: Path,
):
    async def scenario():
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")), "Fine, moving on."
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            assert (
                await service.dismiss(session_id, DismissInput(problem_call_id="p1"))
                is False
            )
            entries = await service.entries_store.list(session_id)
            assert kinds(entries)[-1] == "problem-dismissed"
            assert len(requests) == 1
            assert active_problem_of(entries) is None
            assert pending_problem_dismissal_of(entries) == "p1"

            await run_turn(service, session_id, text_input("Skip it"))
            entries = await service.entries_store.list(session_id)
            assert kinds(entries)[-5:] == [
                "problem-dismissed",
                "assistant",
                "tool_result",
                "user",
                "assistant",
            ]
            synthetic, ack = entries[-4], entries[-3]
            assert isinstance(synthetic, AssistantEntry)
            assert (synthetic.provider, synthetic.model) == (
                "synthetic",
                "synthetic-conclude",
            )
            assert isinstance(ack, ToolResultEntry)
            assert ack.tool_call_id == "call_conc_p1"
            assert ack.details == {"outcome": "dismissed", "problem_call_id": "p1"}
            assert pending_problem_dismissal_of(entries) is None
            wire = to_llm_messages(entries)
            assert not any("Problem dismissed" in str(message) for message in wire)

    asyncio.run(scenario())


def test_dismissal_requires_the_active_problem(tmp_path: Path):
    async def scenario():
        model, _ = scripted_stream(calls(("problem", PROBLEM, "p1")))
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            refused = await service.dismiss(
                session_id, DismissInput(problem_call_id="other")
            )
            assert isinstance(refused, Refused) and refused.status == 400
            assert refused.reason == {
                "error": "dismiss-problem input targets no active problem"
            }
            mixed = await service.dismiss(
                session_id,
                DismissInput(problem_call_id="p1", tool_call_id="x"),
            )
            assert isinstance(mixed, Refused) and mixed.status == 400

    asyncio.run(scenario())


def test_running_turn_parks_a_problem_dismissal_until_settlement(tmp_path: Path):
    async def scenario():
        gate = asyncio.Event()

        async def stream(messages, info: AgentInfo):
            await gate.wait()
            yield calls(("problem", PROBLEM, "p1"))

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (service, _):
            session_id = await practice_session(service)
            result = await service.start(session_id, text_input())
            assert isinstance(result, TurnState) and result.run is not None
            parked = await service.dismiss(
                session_id, DismissInput(problem_call_id="p1")
            )
            assert parked is True
            gate.set()
            await completed(result.run)
            entries = await service.entries_store.list(session_id)
            assert kinds(entries)[-2:] == ["tool_result", "problem-dismissed"]
            assert active_problem_of(entries) is None

    asyncio.run(scenario())


def test_next_input_appends_the_go_ahead_and_requires_no_active_problem(
    tmp_path: Path,
):
    async def scenario():
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")),
            calls(("conclude", CONCLUDE, "c1")),
            "Closing words.",
            calls(("problem", PROBLEM, "p2")),
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            refused = await service.start(session_id, TurnInput(type="next"))
            assert isinstance(refused, Refused) and refused.status == 400
            assert refused.reason == {"error": "next input requires no active problem"}
            await run_turn(
                service,
                session_id,
                TurnInput(type="thinking", problem_call_id="p1", text="2x"),
            )
            await run_turn(service, session_id, TurnInput(type="next"))
            entries = await service.entries_store.list(session_id)
            marker = next(
                e
                for e in entries
                if isinstance(e, MarkerEntry) and e.marker_type == "practice-next"
            )
            assert marker.content.startswith(NEXT_PROBLEM_TEXT)
            assert "## Live practice state" in marker.content
            last = requests[-1][-1]
            assert isinstance(last, ModelRequest)
            assert NEXT_PROBLEM_TEXT in str(last.parts[-1].content)  # type: ignore[union-attr]

    asyncio.run(scenario())


def test_next_is_refused_in_a_teaching_session(tmp_path: Path):
    async def scenario():
        model, _ = scripted_stream("unused")
        async with turn_service_context(tmp_path, model) as (service, session_id):
            refused = await service.start(session_id, TurnInput(type="next"))
            assert isinstance(refused, Refused)
            assert refused.reason == {
                "error": "next input is a practice-session affordance"
            }

    asyncio.run(scenario())


def test_thinking_input_is_validated(tmp_path: Path):
    async def scenario():
        model, _ = scripted_stream(calls(("problem", PROBLEM, "p1")))
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            for input, error in (
                (
                    TurnInput(type="thinking", text="x"),
                    "thinking input requires problemCallId",
                ),
                (
                    TurnInput(type="thinking", problem_call_id="p1", text="  "),
                    "thinking input requires non-empty text or images",
                ),
                (
                    TurnInput(type="thinking", problem_call_id="zzz", text="x"),
                    "thinking input targets no active problem",
                ),
            ):
                refused = await service.start(session_id, input)
                assert isinstance(refused, Refused) and refused.status == 400
                assert refused.reason == {"error": error}

    asyncio.run(scenario())


def test_continue_after_a_pose_wakes_nothing(tmp_path: Path):
    async def scenario():
        model, requests = scripted_stream(calls(("problem", PROBLEM, "p1")))
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            result = await service.start(session_id, TurnInput(type="continue"))
            assert isinstance(result, TurnState) and result.run is None
            assert len(requests) == 1

    asyncio.run(scenario())


async def finish_research(service: TurnService, session_id: str) -> str:
    job = await service.jobs_store.create(session_id, "research", "research-call", {})
    await service.jobs_store.update(
        job.id,
        JobPatch(
            status="done",
            result={"brief": "Research finished."},
            delivery=JobDelivery(kind="result", status="pending"),
        ),
    )
    return marker_id(job)


def test_job_wake_is_not_blocked_by_an_active_problem(tmp_path: Path):
    async def scenario():
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")), "The research arrived."
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            marker = await finish_research(service, session_id)
            service.delivery_service.focus["open-practice"] = (1, session_id)
            runtime = service.runtimes.get(session_id)
            await service.delivery_service.pump(session_id)
            assert runtime.run is not None
            await completed(runtime.run)
            assert len(requests) == 2
            entries = await service.entries_store.list(session_id)
            assert active_problem_of(entries) is not None
            assert marker in [e.entry_id for e in entries]

    asyncio.run(scenario())


def test_job_result_waits_for_the_learner_after_a_problem_dismissal(tmp_path: Path):
    async def scenario():
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")), "Fine, moving on."
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            session_id = await practice_session(service)
            await run_turn(service, session_id, text_input())
            await service.dismiss(session_id, DismissInput(problem_call_id="p1"))
            marker = await finish_research(service, session_id)
            service.delivery_service.focus["open-practice"] = (1, session_id)
            runtime = service.runtimes.get(session_id)
            await service.delivery_service.pump(session_id)
            assert runtime.run is None and len(requests) == 1
            refused = await service.start(session_id, TurnInput(type="steers"))
            assert isinstance(refused, Refused)

            await run_turn(service, session_id, text_input("Skip it"))
            entries = await service.entries_store.list(session_id)
            assert pending_problem_dismissal_of(entries) is None
            ids = [e.entry_id for e in entries]
            assert "call_conc_p1" in [getattr(e, "tool_call_id", None) for e in entries]
            assert marker in ids

    asyncio.run(scenario())


def assistant_with(call_name: str, call_id: str, arguments: dict) -> AssistantEntry:
    return AssistantEntry(
        parts=[
            ToolCallPart(tool_call_id=call_id, tool_name=call_name, arguments=arguments)
        ]
    )


def result(call_name: str, call_id: str, *, error: bool = False) -> ToolResultEntry:
    return ToolResultEntry(
        tool_call_id=call_id, tool_name=call_name, text="ok", is_error=error
    )


def test_active_problem_counts_only_clean_poses_and_clean_concludes():
    entries: list[Entry] = [
        assistant_with("problem", "p1", PROBLEM),
        result("problem", "p1"),
        assistant_with("problem", "p2", PROBLEM),
        result("problem", "p2", error=True),
    ]
    active = active_problem_of(entries)
    assert active is not None and active.tool_call_id == "p1"
    entries += [
        assistant_with("conclude", "c1", CONCLUDE),
        result("conclude", "c1", error=True),
    ]
    assert active_problem_of(entries) is not None
    entries += [assistant_with("conclude", "c2", CONCLUDE), result("conclude", "c2")]
    assert active_problem_of(entries) is None
    assert active_problem_of([assistant_with("problem", "p3", PROBLEM)]) is None


def test_conclusion_reveals_the_pose_before_it_not_a_later_pose_in_the_batch():
    later = {**PROBLEM, "modelSolution": "later"}
    entries: list[Entry] = [
        assistant_with("problem", "p1", PROBLEM),
        result("problem", "p1"),
        AssistantEntry(
            parts=[
                ToolCallPart(
                    tool_call_id="c1", tool_name="conclude", arguments=CONCLUDE
                ),
                ToolCallPart(tool_call_id="p2", tool_name="problem", arguments=later),
            ]
        ),
        result("conclude", "c1"),
        result("problem", "p2"),
    ]
    assert model_solution_for_conclude(entries, "c1") == "$2x$"
    assert problem_input_for_conclude(entries, "c1") == PROBLEM
    assert model_solution_for_conclude(entries, "missing") is None


def test_pending_dismissal_is_cleared_by_a_conclude_or_a_later_pose():
    marker = new_problem_dismissed_marker("p1")
    base: list[Entry] = [
        assistant_with("problem", "p1", PROBLEM),
        result("problem", "p1"),
        marker,
    ]
    assert pending_problem_dismissal_of(base) == "p1"
    assert (
        pending_problem_dismissal_of([*base, *concluded_by_dismissal_pair("p1")])
        is None
    )
    assert (
        pending_problem_dismissal_of(
            [*base, assistant_with("problem", "p2", PROBLEM), result("problem", "p2")]
        )
        is None
    )


def test_synthetic_dismissal_conclude_does_not_reset_the_request_cause():
    steer = MarkerEntry(marker_type="subagent-steer", content="done", details={})
    learner = UserEntry(text="Skip it")
    synthetic = concluded_by_dismissal_pair("p1")
    assert is_background_cause([steer, *synthetic, learner]) is True
    real = assistant_with("conclude", "c1", CONCLUDE)
    assert is_background_cause([steer, real, learner]) is False


def test_needs_continuation_ignores_a_clean_pose_ack_but_not_other_results():
    pose = [assistant_with("problem", "p1", PROBLEM), result("problem", "p1")]
    assert not needs_continuation(pose)
    read = [assistant_with("read", "r1", {}), result("read", "r1")]
    assert needs_continuation(read)
    refused = [
        assistant_with("problem", "p1", PROBLEM),
        result("problem", "p1", error=True),
    ]
    assert needs_continuation(refused)


def test_heal_encoded_arguments_unwraps_quoted_enums_null_booleans_and_arrays():
    schema = ProblemInput.model_json_schema(by_alias=True)
    assert heal_encoded_arguments(
        {**PROBLEM, "mode": '"composition"', "target": '["a","b"]'}, schema
    ) == {**PROBLEM, "mode": "composition", "target": ["a", "b"]}
    conclude = ConcludeInput.model_json_schema(by_alias=True)
    assert heal_encoded_arguments(
        {**CONCLUDE, "rung": "null", "missClass": '"cue"', "retest": "true"}, conclude
    ) == {**CONCLUDE, "rung": None, "missClass": "cue", "retest": True}
    untouched = dict(PROBLEM)
    assert heal_encoded_arguments(untouched, schema) is untouched


def test_resolve_target_id_prefers_ids_then_trimmed_case_insensitive_names():
    nodes = [
        {"id": "n_1", "name": "Chain rule"},
        {"id": "n_2", "name": "n_1"},
    ]
    assert resolve_target_id("n_1", nodes) == "n_1"
    assert resolve_target_id(' "chain RULE" ', nodes) == "n_1"
    assert resolve_target_id("Product rule", nodes) is None
    assert resolve_target_id("", nodes) is None


def test_practice_v2_actions_validation_and_markers(tmp_path: Path):
    async def run():
        model, _ = scripted_stream(
            calls(("problem", PROBLEM, "p1")),
            "No hint needed yet.",
            "Clarified wording.",
            "Here is a hint.",
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            sid = await practice_session(service)
            await run_turn(service, sid, text_input())

            # action outside thinking is refused
            bad_kind = await service.start(
                sid, TurnInput(type="text", text="hi", action="hint")
            )
            assert isinstance(bad_kind, Refused) and bad_kind.status == 400

            # ask requires non-empty text
            empty_ask = await service.start(
                sid,
                TurnInput(
                    type="thinking",
                    problem_call_id="p1",
                    text="   ",
                    action="ask",
                ),
            )
            assert isinstance(empty_ask, Refused) and empty_ask.status == 400

            # empty hint, show-solution, step-down, flag-bad are accepted
            await run_turn(
                service,
                sid,
                TurnInput(
                    type="thinking",
                    problem_call_id="p1",
                    text="",
                    action="hint",
                ),
            )
            await run_turn(
                service,
                sid,
                TurnInput(
                    type="thinking",
                    problem_call_id="p1",
                    text="What is x?",
                    action="ask",
                ),
            )
            entries = await service.entries_store.list(sid)
            markers = [
                e
                for e in entries
                if isinstance(e, MarkerEntry) and e.marker_type == "practice-thinking"
            ]
            assert len(markers) == 2
            assert markers[0].content == "[HINT REQUEST]"
            assert markers[0].details["action"] == "hint"  # type: ignore[index]
            assert markers[1].content == "[CLARIFYING QUESTION]\nWhat is x?"
            assert markers[1].details["action"] == "ask"  # type: ignore[index]

    asyncio.run(run())


def test_voided_conclude_allows_same_turn_replacement_and_stations_ignore_it(
    tmp_path: Path,
):
    from verstehen.session.stations import practice_attempts
    from verstehen.teaching.practice.schemas import CONCLUDE_VOIDED_ACK_TEXT

    replacement = {
        "statement": "Differentiate $x$.",
        "mode": "recall",
        "modelSolution": "$1$",
    }

    async def run():
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")),
            calls(
                (
                    "conclude",
                    {
                        "outcome": "voided",
                        "verdict": "Stepping down.",
                        "rung": None,
                        "missClass": None,
                        "retest": False,
                    },
                    "c1",
                )
            ),
            calls(("problem", replacement, "p2")),
            calls(("conclude", CONCLUDE, "c2")),
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            sid = await practice_session(service)
            await run_turn(service, sid, text_input())
            await run_turn(
                service,
                sid,
                TurnInput(
                    type="thinking",
                    problem_call_id="p1",
                    text="",
                    action="step-down",
                ),
            )
            ack_parts = result_parts(requests[2][-1])
            assert ack_parts[0].content == CONCLUDE_VOIDED_ACK_TEXT
            entries = await service.entries_store.list(sid)
            active = active_problem_of(entries)
            assert active is not None and active.tool_call_id == "p2"

            await run_turn(
                service,
                sid,
                TurnInput(type="thinking", problem_call_id="p2", text="1"),
            )
            entries = await service.entries_store.list(sid)
            attempts = practice_attempts(sid, entries, [])
            assert len(attempts) == 1
            assert attempts[0].outcome == "solved"

    asyncio.run(run())


def test_wrap_up_and_practice_summary_tool_with_transcript_format(tmp_path: Path):
    from verstehen.teaching.chat.transcript import format_session_transcript
    from verstehen.teaching.practice.schemas import SUMMARY_ACK_TEXT

    async def run():
        model, requests = scripted_stream(
            calls(("problem", PROBLEM, "p1")),
            calls(("conclude", CONCLUDE, "c1")),
            "Done.",
            calls(
                (
                    "practice_summary",
                    {
                        "summary": "Good drill on power rule.",
                        "solid": [
                            {
                                "area": "Power rule",
                                "note": "Solved cleanly.",
                                "targets": ["Power rule", "unknown_id"],
                            }
                        ],
                        "needsPractice": [
                            {
                                "area": "Chain rule",
                                "note": "Needs fresh reps.",
                                "targets": ["n_chain"],
                            }
                        ],
                        "remedialTeach": [
                            {
                                "area": "Product rule",
                                "note": "Confused with sum rule.",
                                "targets": [],
                            }
                        ],
                    },
                    "sum1",
                )
            ),
            "Great work!",
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            await seed_nodes(service)
            sid = await practice_session(service)
            await run_turn(service, sid, text_input())

            # wrap_up refused while a problem is active
            refused = await service.start(sid, TurnInput(type="wrap_up"))
            assert isinstance(refused, Refused) and refused.status == 400

            await run_turn(
                service,
                sid,
                TurnInput(type="thinking", problem_call_id="p1", text="2x"),
            )
            await run_turn(service, sid, TurnInput(type="wrap_up"))

            summary_results = result_parts(requests[-1][-1])
            assert summary_results[0].content == SUMMARY_ACK_TEXT
            entries = await service.entries_store.list(sid)
            summary_call = next(
                part
                for e in entries
                if isinstance(e, AssistantEntry)
                for part in e.parts
                if isinstance(part, ToolCallPart)
                and part.tool_name == "practice_summary"
            )
            assert summary_call.arguments["solid"][0]["targets"] == ["n_power"]  # type: ignore[index]
            assert summary_call.arguments["needsPractice"][0]["targets"] == ["n_chain"]  # type: ignore[index]

            transcript = format_session_transcript(
                entries, session_id=sid, kind="practice"
            )
            assert "[WRAP UP]" in transcript
            assert "[PRACTICE SUMMARY] Good drill on power rule." in transcript
            assert "Needs remedial teaching:" in transcript
            assert "Product rule: Confused with sum rule." in transcript

    asyncio.run(run())


def test_practice_instructions_keep_addendum_static_and_inject_ledger_in_messages(
    tmp_path: Path,
):
    async def run():
        model, _ = scripted_stream(
            calls(("problem", PROBLEM, "p1")),
            calls(("conclude", CONCLUDE, "c1")),
            "Done.",
            calls(("problem", PROBLEM, "p2")),
            "Summary.",
        )
        async with turn_service_context(tmp_path, model) as (service, _):
            sid = await practice_session(service)
            await run_turn(service, sid, text_input())
            first_instructions = await service.turn_instructions(sid, "practice")
            assert (
                "## Practice actions, voided problems, and wrap-up"
                in first_instructions
            )
            assert "## Live practice state" not in first_instructions

            await run_turn(
                service,
                sid,
                TurnInput(type="thinking", problem_call_id="p1", text="2x"),
            )
            second_instructions = await service.turn_instructions(sid, "practice")
            assert second_instructions == first_instructions

            await run_turn(service, sid, TurnInput(type="next"))
            entries = await service.entries_store.list(sid)
            next_marker = next(
                e
                for e in entries
                if isinstance(e, MarkerEntry) and e.marker_type == "practice-next"
            )
            assert "## Live practice state" in next_marker.content
            assert "1 solved" in next_marker.content

            compaction = MarkerEntry(
                marker_type="compaction",
                content="[SESSION HISTORY COMPACTED] summary",
                details={"first_kept_entry_id": entries[-1].entry_id},
            )
            projected = to_llm_messages([*entries, compaction])
            first_text = str(projected[0].parts[0].content)  # type: ignore[union-attr]
            assert "## Live practice state" in first_text
            assert "1 solved" in first_text

    asyncio.run(run())


def test_followup_session_preserves_folder_id_and_links_syllabus_block(
    tmp_path: Path,
):
    from verstehen.graph.context import GraphContext
    from verstehen.session.sessions import SessionService
    from verstehen.store.artifact_views import ArtifactViewsStore
    from verstehen.store.graph import SourceFolder
    from verstehen.store.syllabi import (
        FolderSyllabus,
        SyllabiStore,
        SyllabusBlock,
        SyllabusBlockLink,
    )

    async def run():
        model, _ = scripted_stream()
        async with turn_service_context(tmp_path, model) as (service, _):
            syllabi_store = SyllabiStore(service.entries_store.database)
            async with service.graph_store.transaction() as ledger:
                ledger.organization.folders.append(
                    SourceFolder(
                        id="f1",
                        name="Calculus",
                        parent_id=None,
                        order=0,
                        created_at="2026-12-24T00:00:00Z",
                    )
                )
            await syllabi_store.save(
                "f1",
                FolderSyllabus(
                    title="Calc 1",
                    blocks=[
                        SyllabusBlock(
                            id="b1",
                            title="Derivatives",
                            status="not_started",
                        )
                    ],
                ),
            )
            session_service = SessionService(
                service.sessions_store,
                service.entries_store,
                service.runtimes,
                service.notifications,
                service.resolver_service,
                service.jobs_store,
                ArtifactViewsStore(service.entries_store.database),
                service.data_dir,
                service.extraction_service,
                service.graph_store,
                service.images_lock,
                syllabi_store=syllabi_store,
            )
            created = await session_service.create(
                "Remedial: Derivatives",
                graph_context=GraphContext(
                    syllabus_block=SyllabusBlockLink(folder_id="f1", block_id="b1")
                ),
                kind="teach",
                folder_id="f1",
            )
            assert not isinstance(created, Refused)
            snapshot = await session_service.get(created.id)
            assert not isinstance(snapshot, Refused)
            assert snapshot.folder_id == "f1"
            syllabus = await syllabi_store.get("f1")
            assert syllabus is not None
            assert created.id in syllabus.blocks[0].session_ids
            assert syllabus.blocks[0].status == "in_progress"

    asyncio.run(run())


def test_quote_only_dock_action_preserves_quote_in_notes_and_transcript():
    from verstehen.teaching.chat.transcript import format_session_transcript
    from verstehen.teaching.practice.state import new_thinking_message, thinking_notes

    marker = new_thinking_message(
        "p1",
        "",
        references=[LessonReference(entry_id="tutor-1", quote="Power rule step")],
        action="hint",
    )
    notes = thinking_notes(marker)
    assert notes is not None
    assert "Power rule step" in notes
    transcript = format_session_transcript([marker], kind="practice")
    assert "[HINT REQUEST]" in transcript
    assert "Power rule step" in transcript


def test_post_compaction_ledger_stays_frozen_after_later_turns():
    from verstehen.teaching.practice.state import new_thinking_message

    pose = [assistant_with("problem", "p1", PROBLEM), result("problem", "p1")]
    concluded = [assistant_with("conclude", "c1", CONCLUDE), result("conclude", "c1")]
    pose2 = [assistant_with("problem", "p2", PROBLEM), result("problem", "p2")]
    compaction = MarkerEntry(
        marker_type="compaction",
        content="[SESSION HISTORY COMPACTED] summary",
        details={"first_kept_entry_id": pose2[0].entry_id},
    )
    before = to_llm_messages([*pose, *concluded, compaction, *pose2])
    after = to_llm_messages(
        [
            *pose,
            *concluded,
            compaction,
            *pose2,
            new_thinking_message("p2", "", action="hint"),
        ]
    )
    assert before[0] == after[0]
    assert "1 solved" in str(before[0].parts[0].content)  # type: ignore[union-attr]
    assert "1 hint request" not in str(after[0].parts[0].content)  # type: ignore[union-attr]
