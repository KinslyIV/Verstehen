import asyncio
import json
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from typing import cast
from unittest.mock import AsyncMock

import pytest
from pydantic_ai.messages import ModelResponse, ToolReturnPart
from pydantic_ai.messages import ToolCallPart as ModelToolCall
from pydantic_ai.models.function import DeltaToolCall, FunctionModel

from verstehen.graph.auditor import prepare_auditor_review, review_tool
from verstehen.graph.candidates import CandidateNode
from verstehen.graph.code_transcripts import (
    external_message_id,
    read_claude_transcript,
    read_code_session_messages,
)
from verstehen.graph.context import (
    GraphContext,
    GraphContextPick,
    graph_context_message,
)
from verstehen.graph.coverage import (
    batch_runs,
    coverage_of,
    message_view_lines,
)
from verstehen.graph.errors import GraphRefused
from verstehen.graph.extraction_service import (
    MAX_FAILURE_REASONS,
    ExtractionService,
    NotesImportError,
    chunk_notes,
    format_extraction_error,
)
from verstehen.graph.extractor import (
    findings_tool,
    run_submit_agent,
)
from verstehen.graph.merge import (
    AuditVerdicts,
    EmissionStats,
    Link,
    Proposition,
    SessionFindings,
    SessionProposition,
)
from verstehen.graph.model import get_graph
from verstehen.graph.notes import read_notes_file
from verstehen.graph.service import GraphService
from verstehen.pdf.markdown import (
    Line,
    lines_to_markdown,
)
from verstehen.providers.accounts import Account, AccountUnavailable
from verstehen.providers.codex.errors import CodexError
from verstehen.providers.fake import script_role
from verstehen.providers.policy import ProviderPolicy
from verstehen.providers.resolve import ResolutionError, ResolvedModel, ResolverService
from verstehen.providers.usage import UsageModel
from verstehen.session.external_conversations import (
    ConversationKey,
    ExternalConversationService,
    NativeTranscript,
    SubmittedMessage,
    SubmittedTranscript,
)
from verstehen.store.code_sessions import (
    AgentConversation,
    CodeAgentConversationsStore,
    CodeSessionsStore,
)
from verstehen.store.database import open_database
from verstehen.store.entries import (
    AssistantEntry,
    EntriesStore,
    Entry,
    MarkerEntry,
    TextPart,
    ThinkingPart,
    ToolCallPart,
    ToolResultEntry,
    UserEntry,
)
from verstehen.store.graph import (
    CoverageEntry,
    GraphNode,
    GraphStore,
    NotesSource,
    ProvenancePoint,
    SourcePlacement,
)
from verstehen.store.migrate import migrate
from verstehen.store.sessions import SessionsStore
from verstehen.store.settings import GraphSettings, ModelPick, Settings, SettingsStore
from verstehen.store.usage import UsageStore
from verstehen.teaching.prompts import source_text


async def start_run(
    service: ExtractionService, session_id: str
) -> "asyncio.Task[EmissionStats]":
    task = await service.start(session_id)
    assert task is not None
    return task


@asynccontextmanager
async def admission():
    yield


def tool_response(name, args):
    return ModelResponse(parts=[ModelToolCall(name, args, "call")])


def function_model(respond):
    async def stream(messages, info):
        response = await respond(messages, info)
        for i, part in enumerate(response.parts):
            if isinstance(part, ModelToolCall):
                yield {
                    i: DeltaToolCall(
                        name=part.tool_name,
                        json_args=json.dumps(part.args),
                        tool_call_id=part.tool_call_id,
                    )
                }

    return FunctionModel(respond, stream_function=stream)


def resolved_model(model):
    return ResolvedModel(
        model,
        Account(id="fake", kind="fake", label="Fake"),
        ModelPick(account="fake", model="fake"),
        False,
        None,
    )


@asynccontextmanager
async def pipeline(tmp_path, respond=None, *, model=None):
    async with open_database(tmp_path / "test.db") as database:
        await migrate(database)
        settings_store = SettingsStore(database)
        sessions_store = SessionsStore(database)
        entries_store = EntriesStore(database)
        graph_store = GraphStore(database)
        usage_store = UsageStore(database)
        resolved = resolved_model(model or function_model(respond))

        async def resolve(role):
            return resolved

        changed = []
        service = ExtractionService(
            graph_store,
            sessions_store,
            entries_store,
            CodeAgentConversationsStore(database),
            settings_store,
            cast(
                ResolverService,
                type("TestResolver", (), {"resolve": staticmethod(resolve)})(),
            ),
            ProviderPolicy(settings_store),
            usage_store,
            admission,
            lambda: changed.append(True),
            data_dir=tmp_path,
            prompt_edit_lock=asyncio.Lock(),
        )
        yield service
        await service.close()


def test_only_teacher_prose_counts_and_changed_prose_reopens_coverage():
    teacher = AssistantEntry(
        entry_id="message",
        parts=[
            ThinkingPart(thinking="hidden"),
            TextPart(text="  a true claim  "),
            ToolCallPart(
                tool_name="send_to_user",
                tool_call_id="delivered",
                arguments={"message": " another claim "},
            ),
            ToolCallPart(
                tool_name="quiz", tool_call_id="quiz", arguments={"question": "hidden"}
            ),
        ],
    )
    hidden = [
        UserEntry(text="answer"),
        MarkerEntry(marker_type="compaction", content="summary"),
        ToolResultEntry(tool_call_id="quiz", tool_name="quiz", text="answer"),
    ]
    cov = coverage_of([*hidden, teacher], [], "session")
    assert cov.uncovered_count == 1
    assert cov.slots[-1].lines == [
        "TEACHER [message] a true claim",
        "TEACHER [message] another claim",
    ]
    covered = [
        CoverageEntry(
            session_id="session",
            fp=cov.slots[-1].fp,
            tokens=cov.uncovered_tokens,
            folded_at="now",
        )
    ]
    assert coverage_of([*hidden, teacher], covered, "session").uncovered_count == 0
    assert isinstance(teacher.parts[0], ThinkingPart)
    teacher.parts[0].thinking = "changed hidden text"
    assert coverage_of([teacher], covered, "session").uncovered_count == 0
    teacher.parts.append(TextPart(text="new teaching"))
    assert coverage_of([teacher], covered, "session").uncovered_count == 1
    teacher.stop_reason = "aborted"
    assert len(message_view_lines(teacher)) == 2


def test_failed_delivery_is_invisible_and_batches_never_split_a_message():
    messages: list[Entry] = [
        AssistantEntry(entry_id=str(i), parts=[TextPart(text="x" * size)])
        for i, size in enumerate([20, 20, 300, 20])
    ]
    messages.append(
        AssistantEntry(
            parts=[
                ToolCallPart(
                    tool_name="send_to_user",
                    tool_call_id="failed",
                    arguments={"message": "hidden"},
                )
            ]
        )
    )
    messages.append(
        ToolResultEntry(
            tool_call_id="failed",
            tool_name="send_to_user",
            text="failure",
            is_error=True,
        )
    )
    cov = coverage_of(messages, [], "session")
    runs = batch_runs(cov.slots, cov.uncovered, 30)
    assert [[s.message_id for s in batch] for batch in runs] == [
        ["0", "1"],
        ["2"],
        ["3"],
    ]
    assert cov.uncovered_count == 4


def test_submit_heals_stringified_arrays_and_retries_unknown_endpoints(tmp_path):
    async def scenario():
        calls = 0

        async def respond(messages, info):
            nonlocal calls
            calls += 1
            if calls == 2:
                retry = [
                    p.content
                    for m in messages
                    if hasattr(m, "parts")
                    for p in m.parts
                    if isinstance(p, ToolReturnPart) and p.outcome == "failed"
                ]
                assert any(
                    '"unknown" is neither a submitted proposition id nor an existing idea id from THE GRAPH SO FAR'
                    in str(r)
                    for r in retry
                )
            return tool_response(
                "submit_findings",
                {
                    "propositions": json.dumps(
                        [
                            {
                                "id": "p1",
                                "name": "Claim",
                                "statement": "True",
                                "messageId": "m1",
                            }
                        ]
                    ),
                    "chains": json.dumps(
                        [{"premises": ["unknown"], "conclusion": "p1"}]
                        if calls == 1
                        else []
                    ),
                },
            )

        async with pipeline(tmp_path, respond) as service:
            resolved = await service.resolver_service.resolve("extractor")
            result = await run_submit_agent(
                resolved,
                UsageModel(resolved, service.usage_store, "source", "extractor"),
                admission,
                "extractor",
                "instructions",
                "source",
                findings_tool(set(), {"m1"}),
            )
            assert result.propositions[0].message_id == "m1"
            assert result.propositions[0].aliases == []
            assert calls == 2

    asyncio.run(scenario())


@pytest.mark.parametrize("max_turns", [None, 3])
def test_submit_agent_has_no_default_turn_cap_and_honors_an_explicit_one(
    tmp_path, max_turns
):
    async def scenario():
        calls = 0

        async def respond(messages, info):
            nonlocal calls
            calls += 1
            if calls <= 6:
                return tool_response("explore", {})
            return tool_response("submit_findings", {"propositions": [], "chains": []})

        async with pipeline(tmp_path, respond) as service:
            resolved = await service.resolver_service.resolve("extractor")
            submit = partial(
                run_submit_agent,
                resolved,
                UsageModel(resolved, service.usage_store, "source", "extractor"),
                admission,
                "extractor",
                "instructions",
                "source",
                findings_tool(set(), {"m1"}),
            )
            run = submit() if max_turns is None else submit(max_turns=max_turns)
            if max_turns is None:
                assert (await run).propositions == []
                assert calls == 7
            else:
                with pytest.raises(RuntimeError, match="never submitted findings"):
                    await run
                assert calls == max_turns

    asyncio.run(scenario())


def test_pipeline_extractor_and_auditor_run_past_their_former_turn_caps(tmp_path):
    async def scenario():
        calls = {"extractor": 0, "auditor": 0}

        async def respond(messages, info):
            role = script_role.get()
            calls[role] += 1
            if calls[role] <= {"extractor": 5, "auditor": 17}[role]:
                return tool_response("explore", {})
            if role == "extractor":
                prompt = str(messages[0].parts[-1].content)
                mid = prompt.split("TEACHER [")[1].split("]")[0]
                return tool_response(
                    "submit_findings",
                    {
                        "propositions": [
                            {
                                "id": "p1",
                                "name": "Claim",
                                "statement": "True",
                                "messageId": mid,
                            }
                        ],
                        "chains": [],
                    },
                )
            return tool_response("submit_review", {"links": []})

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="Some teaching")])]
            )
            await (await start_run(service, session.id))
            assert calls == {"extractor": 6, "auditor": 18}
            assert [
                n.name for n in get_graph(await service.graph_store.read()).nodes
            ] == ["Claim"]

    asyncio.run(scenario())


def test_codex_runs_each_extraction_stage_on_one_thread_and_closes_it(
    tmp_path, fake_codex
):
    finding = {
        "id": "p1",
        "name": "Claim",
        "statement": "True",
        "messageId": "message",
    }

    def submit(name, args, call_id="call"):
        return {"calls": [{"id": call_id, "name": name, "args": args}]}

    fake_codex.script(
        submit("submit_findings", {"propositions": "wrong", "chains": []}, "first"),
        submit("submit_findings", {"propositions": [finding], "chains": []}),
        submit("submit_review", {"links": []}),
    )

    async def scenario():
        async with (
            fake_codex.model() as model,
            pipeline(tmp_path, model=model) as service,
        ):
            session = await service.sessions_store.create("Lesson")
            entry = AssistantEntry(
                entry_id="message", parts=[TextPart(text="Some teaching")]
            )
            await service.entries_store.append(session.id, [entry])
            await (await start_run(service, session.id))
            nodes = get_graph(await service.graph_store.read()).nodes
            assert [node.name for node in nodes] == ["Claim"]
            assert not model.client.current.threads

    asyncio.run(scenario())
    assert len(fake_codex.model_requests()) == 3
    assert len(fake_codex.requests("thread/start")) == 2
    assert len(fake_codex.requests("turn/interrupt")) == 2


def test_session_anchor_validation_and_notes_strip_stray_anchors():
    async def scenario():
        tool = findings_tool(set(), {"m1"})
        raw = tool.schema.model_validate(
            {
                "propositions": [
                    {"id": "p1", "name": "N", "statement": "S", "messageId": "other"}
                ],
                "chains": [],
            }
        )
        with pytest.raises(ValueError, match="not a passage of THIS stretch"):
            await tool.execute(raw)
        notes = findings_tool(set(), None)
        raw = notes.schema.model_validate(
            {
                "propositions": [
                    {"id": "p1", "name": "N", "statement": "S", "messageId": "stray"}
                ],
                "chains": [],
            }
        )
        assert not hasattr((await notes.execute(raw)).propositions[0], "message_id")

    asyncio.run(scenario())


def test_auditor_sees_findings_and_candidates_without_source_or_anchors(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError("no model calls")

        async with pipeline(tmp_path, respond) as service:
            async with service.graph_store.transaction() as ledger:
                ledger.nodes.append(
                    GraphNode(
                        id="n_old",
                        name="Claim",
                        statement="A true claim",
                        provenance=[ProvenancePoint(session_id="old")],
                    )
                )
            findings = SessionFindings(
                propositions=[
                    SessionProposition(
                        id="p1",
                        name="Claim",
                        statement="A true claim",
                        message_id="secret-source-passage",
                    )
                ],
                chains=[],
            )
            prompt, tools = await prepare_auditor_review(
                service.graph_store, service.sessions_store, findings
            )
            assert "n_old" in prompt and "p1" in prompt
            assert (
                "secret-source-passage" not in prompt
                and "message_id" not in prompt
                and "messageId" not in prompt
                and "chains" not in prompt
            )
            assert {t.name for t in tools} == {
                "find_candidates",
                "list_sessions",
                "list_propositions",
            }

    asyncio.run(scenario())


def test_pipeline_links_aliases_and_saves_coverage_and_usage(tmp_path):
    async def scenario():
        async def respond(messages, info):
            if script_role.get() == "extractor":
                prompt = str(messages[0].parts[-1].content)
                mid = prompt.split("TEACHER [")[1].split("]")[0]
                return tool_response(
                    "submit_findings",
                    {
                        "propositions": [
                            {
                                "id": "p1",
                                "name": "Alternate",
                                "statement": "Same claim differently",
                                "messageId": mid,
                            }
                        ],
                        "chains": [],
                    },
                )
            return tool_response(
                "submit_review", {"links": [{"id": "p1", "linkTo": "n_old"}]}
            )

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="Some teaching")])]
            )
            async with service.graph_store.transaction() as ledger:
                ledger.nodes.append(
                    GraphNode(
                        id="n_old",
                        name="Original",
                        statement="Same claim",
                        provenance=[ProvenancePoint(session_id="old")],
                    )
                )
            await (await start_run(service, session.id))
            graph = get_graph(await service.graph_store.read())
            assert len(graph.nodes) == 1
            assert graph.nodes[0].name == "Original"
            assert "Same claim differently" in graph.nodes[0].aliases
            assert (await service.coverage(session.id)).uncovered_count == 0
            assert {r.role for r in await service.usage_store.list(session.id)} == {
                "extractor",
                "auditor",
            }
            assert not service.running() and not service.statuses()

    asyncio.run(scenario())


@pytest.mark.parametrize("kind", ["teach", "code"])
def test_a_session_deleted_just_before_the_merge_writes_nothing_to_the_graph(
    tmp_path, kind
):
    async def scenario():
        async def respond(messages, info):
            if script_role.get() == "auditor":
                return tool_response("submit_review", {"links": []})
            prompt = str(messages[0].parts[-1].content)
            label = "AGENT" if kind == "code" else "TEACHER"
            return tool_response(
                "submit_findings",
                {
                    "propositions": [
                        {
                            "id": "p1",
                            "name": "Claim",
                            "statement": "A true claim.",
                            "messageId": prompt.split(f"{label} [")[1].split("]")[0],
                        }
                    ],
                    "chains": [],
                },
            )

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson", kind=kind)
            if kind == "code":
                transcript = copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl")
                await record_conversation(
                    service, session.id, "p1", "claude", "conv-1", transcript
                )
            else:
                await service.entries_store.append(
                    session.id, [AssistantEntry(parts=[TextPart(text="Teaching")])]
                )
            real = service.graph_store.transaction_with_session_ids

            @asynccontextmanager
            async def deleted_first():
                await service.sessions_store.delete(session.id)
                async with real() as opened:
                    yield opened

            service.graph_store.transaction_with_session_ids = deleted_first

            task = await start_run(service, session.id)
            await asyncio.gather(task, return_exceptions=True)

            ledger = await service.graph_store.read()
            assert ledger.nodes == []
            assert ledger.coverage == []

    asyncio.run(scenario())


def test_failed_batch_stays_uncovered_and_later_batches_continue_with_digest(tmp_path):
    async def scenario():
        prompts = []

        async def respond(messages, info):
            if script_role.get() == "extractor":
                prompt = str(messages[0].parts[-1].content)
                prompts.append(prompt)
                if "FAIL" in prompt:
                    raise RuntimeError("failure")
                mid = prompt.split("TEACHER [")[1].split("]")[0]
                return tool_response(
                    "submit_findings",
                    {
                        "propositions": [
                            {
                                "id": "p1",
                                "name": "Claim",
                                "statement": "True",
                                "messageId": mid,
                            }
                        ],
                        "chains": [],
                    },
                )
            return tool_response("submit_review", {"links": []})

        async with pipeline(tmp_path, respond) as service:
            settings = Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            await service.settings_store.write(settings)
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id,
                [
                    AssistantEntry(parts=[TextPart(text=text + "x" * 2100)])
                    for text in ["GOOD", "FAIL", "LATER"]
                ],
            )
            await (await start_run(service, session.id))
            coverage = await service.coverage(session.id)
            assert coverage.covered_count == 2 and coverage.uncovered_count == 1
            assert "THE GRAPH SO FAR" not in prompts[0]
            assert "THE GRAPH SO FAR" in prompts[-1]

    asyncio.run(scenario())


def test_run_failure_reason_is_reported_in_coverage_until_the_next_start(tmp_path):
    async def scenario():
        denied = True

        async def respond(messages, info):
            if denied:
                raise AccountUnavailable("Sign in again.")
            if script_role.get() == "extractor":
                return tool_response(
                    "submit_findings", {"propositions": [], "chains": []}
                )
            return tool_response("submit_review", {"links": []})

        async with pipeline(tmp_path, respond) as service:
            await service.settings_store.write(Settings())
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="x" * 2100)])]
            )
            await (await start_run(service, session.id))
            assert (await service.coverage(session.id)).failure_reason == (
                "Sign in again."
            )
            denied = False
            await (await start_run(service, session.id))
            assert (await service.coverage(session.id)).failure_reason is None

    asyncio.run(scenario())


def test_failure_reason_survives_a_refused_start_and_a_deletion_that_has_not_committed(
    tmp_path,
):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            service.failure_reasons[session.id] = "Sign in again."

            async def wait():
                await asyncio.Event().wait()
                return EmissionStats()

            service.launch(session.id, wait)
            with pytest.raises(GraphRefused) as refused:
                await service.start(session.id)
            assert refused.value.status == 409
            assert service.failure_reasons[session.id] == "Sign in again."
            async with service.deleting_source(session.id) as wound_down:
                assert wound_down
                assert service.failure_reasons[session.id] == "Sign in again."
            service.forget_failure(session.id)
            assert session.id not in service.failure_reasons

    asyncio.run(scenario())


def test_failure_reason_survives_a_conflict_that_appears_during_readiness(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="Teaching")])]
            )
            service.failure_reasons[session.id] = "Sign in again."
            checking, release = asyncio.Event(), asyncio.Event()
            refuse_ready = False

            async def ready(purpose):
                checking.set()
                await release.wait()
                if refuse_ready:
                    raise ResolutionError("No model configured", missing=["cheap"])

            service.ready = ready
            starting = asyncio.create_task(service.start(session.id))
            await checking.wait()
            assert service.running(session.id)
            assert [r.phase for r in service.statuses()] == ["queued"]
            with pytest.raises(GraphRefused) as conflict:
                await service.start(session.id)
            assert conflict.value.status == 409
            refuse_ready = True
            release.set()
            with pytest.raises(ResolutionError):
                await starting
            assert not service.running(session.id)
            assert not service.statuses()
            assert service.failure_reasons[session.id] == "Sign in again."

    asyncio.run(scenario())


def test_two_sources_audit_one_at_a_time_and_abort_cancels_waiter(tmp_path):
    async def scenario():
        first_audit = asyncio.Event()
        release = asyncio.Event()
        audits = 0

        async def respond(messages, info):
            nonlocal audits
            if script_role.get() == "extractor":
                return tool_response(
                    "submit_findings", {"propositions": [], "chains": []}
                )
            audits += 1
            first_audit.set()
            await release.wait()
            return tool_response("submit_review", {"links": []})

        async with pipeline(tmp_path, respond) as service:
            sessions = [await service.sessions_store.create(str(i)) for i in range(2)]
            for session in sessions:
                await service.entries_store.append(
                    session.id, [AssistantEntry(parts=[TextPart(text="Teaching")])]
                )
            first = await start_run(service, sessions[0].id)
            await first_audit.wait()
            second = await start_run(service, sessions[1].id)
            for _ in range(100):
                if any(
                    r.session_id == sessions[1].id and r.phase == "waiting"
                    for r in service.statuses()
                ):
                    break
                await asyncio.sleep(0.001)
            assert audits == 1
            assert service.abort(sessions[1].id)
            with pytest.raises(asyncio.CancelledError):
                await second
            release.set()
            await first
            assert audits == 1
            assert (await service.coverage(sessions[1].id)).uncovered_count == 1

    asyncio.run(scenario())


def test_import_reuses_path_identity_and_reports_busy_and_abort(tmp_path):
    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()

        async def respond(messages, info):
            if script_role.get() == "extractor":
                started.set()
                await release.wait()
                return tool_response(
                    "submit_findings", {"propositions": [], "chains": []}
                )
            return tool_response("submit_review", {"links": []})

        async with pipeline(tmp_path, respond) as service:
            first = asyncio.create_task(service.import_notes("folder/notes.md", "text"))
            await started.wait()
            with pytest.raises(NotesImportError, match="already being imported"):
                await service.import_notes("folder/notes.md", "other")
            source = (await service.graph_store.read()).sources[0].id
            service.abort(source)
            with pytest.raises(NotesImportError) as failure:
                await first
            assert failure.value.outcome == "aborted"
            release.set()
            await service.import_notes("folder/notes.md", "text")
            await service.import_notes("folder/notes.md", "text")
            ledger = await service.graph_store.read()
            assert [s.id for s in ledger.sources] == [source]
            assert len(ledger.checkpoints) == 2
            assert ledger.organization.placements[source].folder_id is not None

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("filename", "data", "error"),
    [
        ("notes.md", b"zero\0byte", "plain text"),
        ("notes.exe", b"text", "isn't supported"),
        ("empty.pdf", b"%PDF-invalid", "Could not open"),
    ],
)
def test_import_refuses_binary_and_disallowed_or_unreadable_files(
    filename, data, error
):
    with pytest.raises(ValueError, match=error):
        asyncio.run(read_notes_file(filename, data))


@pytest.mark.parametrize("value", [None, False, 0, -1, "500", float("inf")])
def test_invalid_chunk_settings_use_factory_default(value):
    assert GraphSettings(extraction_chunk_tokens=value).extraction_chunk_tokens == 4096


def test_chunk_setting_floors_and_notes_preserve_whole_lines():
    assert GraphSettings(extraction_chunk_tokens=499.9).extraction_chunk_tokens == 500
    assert GraphSettings(extraction_chunk_tokens=1234.9).extraction_chunk_tokens == 1234
    assert chunk_notes("first\n" + "x" * 100 + "\nlast", 10) == [
        "first",
        "x" * 100,
        "last",
    ]


def test_pdf_headings_lists_and_page_markers():
    markdown = lines_to_markdown(
        [
            Line("A title", 24, 0, 100, False),
            Line(
                "Body prose carries most of the characters in this page",
                12,
                0,
                60,
                False,
            ),
            Line("• first", 12, 0, 40, False),
            Line("• nested", 12, 20, 20, False),
            Line("# of examples", 12, 0, 0, False),
        ]
    )
    assert "# A title" in markdown
    assert "- first\n  - nested" in markdown
    assert "\\# of examples" in markdown


def test_graph_context_text_and_chains_come_from_current_graph(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError

        async with pipeline(tmp_path, respond) as service:
            async with service.graph_store.transaction() as ledger:
                ledger.nodes.append(
                    GraphNode(id="n_one", name="Name", statement="Current")
                )
            marker = await graph_context_message(
                GraphContext(
                    propositions=[
                        GraphContextPick(
                            id="n_one", name="Picked", statement="At pick time"
                        )
                    ],
                    chains=["untrusted"],
                ),
                service.graph_store,
            )
            assert marker.content.startswith(
                "[Session context] — picked from the learner's knowledge map when starting this session:"
            )
            assert "- [n_one] Picked: At pick time" in marker.content
            assert "- Name (no premises)" in marker.content
            assert "untrusted" not in marker.content

    asyncio.run(scenario())


def test_trigger_runs_at_chunk_budget_and_skips_disabled_and_practice(tmp_path):
    async def scenario():
        requests = []

        async def respond(messages, info):
            requests.append(script_role.get())
            return (
                tool_response("submit_findings", {"propositions": [], "chains": []})
                if script_role.get() == "extractor"
                else tool_response("submit_review", {"links": []})
            )

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="small")])]
            )
            await service.trigger(session.id)
            assert not service.running()
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="x" * 2000)])]
            )
            await service.settings_store.write(
                Settings(
                    graph=GraphSettings(enabled=False, extraction_chunk_tokens=500)
                )
            )
            await service.trigger(session.id)
            assert not service.running()
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            original_get = service.sessions_store.get

            async def practice_get(session_id):
                found = await original_get(session_id)
                assert found is not None
                return found.model_copy(update={"kind": "practice"})

            service.sessions_store.get = practice_get
            await service.trigger(session.id)
            assert not service.running()
            service.sessions_store.get = original_get
            await service.trigger(session.id)
            assert service.running()
            await asyncio.gather(*service.tasks.values())
            assert requests == ["extractor", "auditor", "extractor", "auditor"]

    asyncio.run(scenario())


def make_notes_pdf() -> bytes:
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
    ]
    stream = b"BT /F1 24 Tf 20 740 Td (Knowledge title) Tj /F1 12 Tf 0 -50 Td (Some body text describing the idea and carrying enough characters.) Tj ET"
    objects += [
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    data = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        data.extend(f"{offset:010} 00000 n \n".encode())
    data.extend(
        f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(data)


def test_pdf_bytes_become_headed_markdown_and_enforce_page_limit():
    from verstehen.graph.pdf_markdown import convert_pdf, join_pages

    markdown = join_pages(convert_pdf(make_notes_pdf()))
    assert "--- Page 1 ---" in markdown
    assert "# Knowledge title" in markdown
    assert "Some body text" in markdown
    with pytest.raises(ValueError, match="Max 1,000 pages"):
        convert_pdf(make_notes_pdf(), 0)


def test_pdf_scan_keeps_size_position_rotation_and_nested_bullets():
    import pymupdf

    from verstehen.graph.pdf_markdown import convert_pdf

    with pymupdf.open() as document:
        page = document.new_page(width=600, height=800)
        page.insert_text((50, 60), "Big title", fontsize=28)
        for row in range(3):
            page.insert_text(
                (50, 110 + row * 16),
                "Body prose carries most of the characters on this page.",
                fontsize=11,
            )
        page.insert_text((50, 200), "- first", fontsize=11)
        page.insert_text((80, 216), "- nested", fontsize=11)
        page.insert_text((50, 232), "- parent\n    - child", fontsize=11)
        page.insert_text((300, 400), "side label", fontsize=11, rotate=90)
        data = document.tobytes()
    [result] = convert_pdf(data)
    assert result.markdown.startswith("# Big title\n\nBody prose")
    assert "- first\n  - nested\n- parent\n  - child" in result.markdown
    assert "side label" in result.markdown
    assert "# side label" not in result.markdown


def test_pdf_list_markers_drawn_apart_from_their_text_stay_list_items():
    import pymupdf

    from verstehen.graph.pdf_markdown import convert_pdf

    with pymupdf.open() as document:
        page = document.new_page(width=600, height=800)
        for row in range(3):
            page.insert_text(
                (50, 110 + row * 16),
                "Body prose carries most of the characters on this page.",
                fontsize=11,
            )
        for x, y, text in ((50, 200, "first"), (80, 216, "nested")):
            page.insert_text((x, y), "-", fontsize=11)
            page.insert_text((x + 22, y), text, fontsize=11)
        data = document.tobytes()
    [result] = convert_pdf(data)
    assert "- first\n  - nested" in result.markdown


def pdf_page_markdown(draw) -> str:
    import pymupdf

    from verstehen.graph.pdf_markdown import convert_pdf

    with pymupdf.open() as document:
        page = document.new_page(width=600, height=800)
        for row in range(3):
            page.insert_text(
                (50, 110 + row * 16),
                "Body prose carries most of the characters on this page.",
                fontsize=11,
            )
        draw(page)
        [result] = convert_pdf(document.tobytes())
    return result.markdown


def test_pdf_list_text_drawn_before_its_marker_stays_a_list_item():
    def draw(page):
        for x, y, text in ((50, 200, "first"), (80, 216, "nested")):
            page.insert_text((x + 22, y), text, fontsize=11)
            page.insert_text((x, y), "-", fontsize=11)

    assert "- first\n  - nested" in pdf_page_markdown(draw)


def test_pdf_symbol_font_bullets_stay_list_items_inline_and_apart():
    def draw(page):
        page.insert_text((50, 200), "\u00b7", fontsize=11, fontname="symb")
        page.insert_text((62, 200), "inline", fontsize=11)
        page.insert_text((80, 216), "\u00b7", fontsize=11, fontname="symb")
        page.insert_text((102, 216), "apart", fontsize=11)
        page.insert_text((50, 260), "a \u00b7 b", fontsize=11)

    markdown = pdf_page_markdown(draw)
    assert "- inline\n  - apart" in markdown
    assert "a \u00b7 b" in markdown


def test_pdf_dash_does_not_absorb_text_on_another_baseline():
    def draw(page):
        page.insert_text((50, 200), "-", fontsize=11)
        page.insert_text((350, 205), "other column text", fontsize=11)

    markdown = pdf_page_markdown(draw)
    assert "- other column text" not in markdown
    assert "\n\nother column text" in markdown


def test_pdf_padded_table_cells_stay_on_their_row():
    def draw(page):
        for y, cells in (
            (200, ("CPU", "Apple M2", "Eight cores")),
            (216, ("RAM", "16 GB", "Unified")),
        ):
            for x, cell in zip((50, 200, 350), cells, strict=True):
                page.insert_text((x, y), cell, fontsize=11)

    markdown = pdf_page_markdown(draw)
    assert "CPU Apple M2 Eight cores" in markdown
    assert "RAM 16 GB Unified" in markdown


SHALOM, OLAM = "\u05e9\u05dc\u05d5\u05dd", "\u05e2\u05d5\u05dc\u05dd"


def test_pdf_right_to_left_words_drawn_apart_keep_their_reading_order():
    import pymupdf

    def draw(page):
        page.insert_htmlbox(
            pymupdf.Rect(200, 180, 300, 220), f'<p dir="rtl">{SHALOM}</p>'
        )
        page.insert_htmlbox(pymupdf.Rect(50, 180, 150, 220), f'<p dir="rtl">{OLAM}</p>')

    assert pdf_page_markdown(draw).endswith(f"\n\n{SHALOM} {OLAM}")


def test_pdf_mixed_direction_line_stays_one_line():
    import pymupdf

    def draw(page):
        page.insert_htmlbox(
            pymupdf.Rect(50, 180, 550, 220), f"<p>English {SHALOM} paragraph</p>"
        )

    assert pdf_page_markdown(draw).endswith(f"\n\nEnglish {SHALOM} paragraph")


def test_pdf_rotated_dash_does_not_absorb_horizontal_text():
    def draw(page):
        page.insert_text((50, 200), "-", fontsize=11, rotate=90)
        page.insert_text((70, 200), "horizontal text", fontsize=11)

    markdown = pdf_page_markdown(draw)
    assert "- horizontal text" not in markdown
    assert "\n\nhorizontal text" in markdown


def test_pdf_widely_spaced_mixed_font_title_stays_one_heading_before_the_body():
    import pymupdf

    def draw(page):
        x = 50
        for word, font in (("Wide", "hebo"), ("spaced", "helv"), ("title", "tibo")):
            page.insert_text((x, 60), word, fontsize=28, fontname=font)
            x += pymupdf.get_text_length(word, fontname=font, fontsize=28) + 56

    assert pdf_page_markdown(draw).startswith("# Wide spaced title\n\nBody prose")


def test_non_pdf_bytes_are_refused():
    import pymupdf

    from verstehen.graph.pdf_markdown import convert_pdf

    with pymupdf.open() as document:
        document.new_page(width=10, height=10)
        png = document[0].get_pixmap().tobytes("png")
    with pytest.raises(ValueError, match="not a PDF"):
        convert_pdf(png)


def test_abort_before_first_task_step_clears_source_registry(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError

        async with pipeline(tmp_path, respond) as service:

            async def wait():
                await asyncio.Event().wait()
                return EmissionStats()

            task = service.launch("source", wait)
            service.abort("source")
            with pytest.raises(asyncio.CancelledError):
                await task
            await asyncio.sleep(0)
            assert not service.running()

    asyncio.run(scenario())


def test_background_consent_blocks_automatic_extraction_and_foreground_remains_allowed(
    tmp_path,
):
    async def scenario():
        async def respond(messages, info):
            return (
                tool_response("submit_findings", {"propositions": [], "chains": []})
                if script_role.get() == "extractor"
                else tool_response("submit_review", {"links": []})
            )

        async with pipeline(tmp_path, respond) as service:
            resolved = await service.resolver_service.resolve("extractor")
            resolved.account.kind = "claude_code"
            settings = Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            settings.background.claude_code = False
            await service.settings_store.write(settings)
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="x" * 2100)])]
            )
            await service.trigger(session.id)
            assert not service.running()
            await (await start_run(service, session.id))
            assert (await service.coverage(session.id)).uncovered_count == 0

    asyncio.run(scenario())


def test_simultaneous_extract_remaining_calls_all_wait_for_the_same_run(tmp_path):
    async def scenario():
        async def respond(messages, info):
            await asyncio.sleep(0.02)
            if script_role.get() == "auditor":
                return tool_response("submit_review", {"links": []})
            return tool_response("submit_findings", {"propositions": [], "chains": []})

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="a claim")])]
            )

            async def uncovered_after_extracting():
                await service.extract_remaining(session.id)
                return (await service.coverage(session.id)).uncovered_count

            assert await asyncio.wait_for(
                asyncio.gather(
                    uncovered_after_extracting(), uncovered_after_extracting()
                ),
                5,
            ) == [0, 0]

    asyncio.run(scenario())


@pytest.mark.parametrize("disabled_meanwhile", [False, True])
def test_extract_remaining_waits_for_the_run_in_flight_then_extracts_the_rest(
    tmp_path, disabled_meanwhile
):
    async def scenario():
        extracting, release = asyncio.Event(), asyncio.Event()

        async def respond(messages, info):
            if script_role.get() == "auditor":
                return tool_response("submit_review", {"links": []})
            extracting.set()
            await release.wait()
            return tool_response("submit_findings", {"propositions": [], "chains": []})

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")

            async def teach(text):
                await service.entries_store.append(
                    session.id, [AssistantEntry(parts=[TextPart(text=text)])]
                )

            await teach("first claim")
            running = await start_run(service, session.id)
            await extracting.wait()
            await teach("second claim")
            remaining = asyncio.create_task(service.extract_remaining(session.id))
            await asyncio.sleep(0.05)
            assert not remaining.done()
            if disabled_meanwhile:
                settings = await service.settings_store.read()
                settings.graph.enabled = False
                service.settings_store.read = AsyncMock(return_value=settings)
            release.set()
            await asyncio.wait_for(remaining, 5)
            assert running.done()
            assert (await service.coverage(session.id)).uncovered_count == int(
                disabled_meanwhile
            )

    asyncio.run(scenario())


def test_whole_extraction_prompts_preserve_the_old_constants_byte_for_byte():
    import hashlib

    from verstehen.graph.prompts import AUDITOR_INSTRUCTIONS

    fixture = Path(__file__).resolve().parents[1] / "fixtures"
    expected = json.loads((fixture / "extraction-prompt-hashes.json").read_text())
    assert {
        name: hashlib.sha256(source_text("extraction/" + name).encode()).hexdigest()
        for name in expected
    } == expected
    lh = json.loads((fixture / "lh-extraction-prompts.json").read_text())
    assert expected["10-lessons.md"] == lh["EXTRACTOR_INSTRUCTIONS"]
    assert expected["20-notes.md"] == lh["NOTES_EXTRACTOR_INSTRUCTIONS"]
    assert (
        hashlib.sha256(AUDITOR_INSTRUCTIONS.encode()).hexdigest()
        == lh["AUDITOR_INSTRUCTIONS"]
    )


def test_notes_partial_failure_keeps_successful_chunk_checkpoint(tmp_path):
    async def scenario():
        async def respond(messages, info):
            if script_role.get() == "auditor":
                return tool_response("submit_review", {"links": []})
            if "FAIL" in str(messages[0].parts[-1].content):
                raise RuntimeError("failed chunk")
            return tool_response(
                "submit_findings",
                {
                    "propositions": [{"id": "p1", "name": "Idea", "statement": "True"}],
                    "chains": [],
                },
            )

        async with pipeline(tmp_path, respond) as service:
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            with pytest.raises(NotesImportError) as error:
                await service.import_notes(
                    "notes.md", "GOOD" + "x" * 2100 + "\nFAIL" + "x" * 2100
                )
            assert error.value.outcome == "partial"
            assert error.value.stats.nodes == 1
            assert len((await service.graph_store.read()).checkpoints) == 1

    asyncio.run(scenario())


def test_code_runs_name_the_learner_and_agent_labels_in_the_schema_and_retry_messages():
    async def scenario():
        tool = findings_tool(set(), {"m1"}, code=True)
        schema = json.dumps(tool.definition.parameters_json_schema)
        assert "LEARNER [id]" in schema and "AGENT [id]" in schema
        assert "TEACHER" not in schema
        raw = tool.schema.model_validate(
            {
                "propositions": [
                    {"id": "p1", "name": "N", "statement": "S", "messageId": "other"}
                ],
                "chains": [],
            }
        )
        with pytest.raises(
            ValueError, match=r"LEARNER \[id\] or AGENT \[id\] passages"
        ):
            await tool.execute(raw)
        blank = tool.schema.model_validate(
            {
                "propositions": [
                    {"id": "p1", "name": "N", "statement": "S", "messageId": " "}
                ],
                "chains": [],
            }
        )
        with pytest.raises(ValueError, match=r"\(LEARNER \[id\] or AGENT \[id\]\)"):
            await tool.execute(blank)
        teaching = json.dumps(
            findings_tool(set(), {"m1"}).definition.parameters_json_schema
        )
        assert "TEACHER [id]" in teaching

    asyncio.run(scenario())


def test_tool_schemas_and_candidate_serialization_use_camel_case_wire_names():
    expected = json.loads(
        (
            Path(__file__).resolve().parents[1] / "fixtures/lh-extraction-schemas.json"
        ).read_text()
    )
    assert (
        findings_tool(set(), None).definition.parameters_json_schema
        == expected["notes"]
    )
    assert (
        findings_tool(set(), {"m1"}).definition.parameters_json_schema
        == expected["session"]
    )
    assert review_tool().definition.parameters_json_schema == expected["review"]
    assert Link.model_validate({"id": "p1", "linkTo": "n_1"}) == Link(
        id="p1", link_to="n_1"
    )
    assert (
        AuditVerdicts.model_validate({"links": [{"id": "p1", "linkTo": "n_1"}]})
        .links[0]
        .link_to
        == "n_1"
    )

    candidate = CandidateNode(
        id="n_1",
        name="Idea",
        statement="Statement",
        matched_aliases=["Alias"],
        sessions=["s1"],
    )
    assert candidate.model_dump(by_alias=True) == {
        "id": "n_1",
        "name": "Idea",
        "statement": "Statement",
        "matchedAliases": ["Alias"],
        "sessions": ["s1"],
    }
    assert Proposition(id="p1", name="N", statement="S").model_dump() == {
        "id": "p1",
        "name": "N",
        "statement": "S",
        "aliases": [],
    }


def test_notes_import_refused_before_readiness_persists_no_source_or_folders(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError("no model calls")

        async with pipeline(tmp_path, respond) as service:

            async def unconfigured(role, session=None):
                raise ResolutionError("No model configured", missing=["cheap"])

            service.resolver_service.resolve = unconfigured
            with pytest.raises(ResolutionError):
                await service.import_notes("course/topic/notes.md", "Some notes")
            ledger = await service.graph_store.read()
            assert ledger.sources == []
            assert ledger.organization.folders == []
            assert ledger.organization.placements == {}

    asyncio.run(scenario())


def test_deleting_source_times_out_blocks_launch_and_clears_fence(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError("no model calls")

        async with pipeline(tmp_path, respond) as service:
            started, release = asyncio.Event(), asyncio.Event()

            async def stuck():
                started.set()
                try:
                    await asyncio.Event().wait()
                finally:
                    await release.wait()
                return EmissionStats()

            task = service.launch("src_stuck", stuck)
            await started.wait()

            async with service.deleting_source("src_stuck", timeout=0.01) as wound_down:
                assert wound_down is False
                with pytest.raises(GraphRefused) as refused:
                    service.launch("src_stuck", stuck)
                assert refused.value.status == 503

            assert "src_stuck" not in service.deleting
            release.set()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(scenario())


def test_submit_agent_rejects_snake_case_wire_names_and_allows_retry(tmp_path):
    async def scenario():
        phase = "findings"
        calls = 0

        async def respond(messages, info):
            nonlocal calls
            calls += 1
            if phase == "findings":
                if calls == 2:
                    retry = [
                        p.content
                        for m in messages
                        if hasattr(m, "parts")
                        for p in m.parts
                        if isinstance(p, ToolReturnPart) and p.outcome == "failed"
                    ]
                    assert any("messageId" in str(r) for r in retry)
                return tool_response(
                    "submit_findings",
                    {
                        "propositions": [
                            {
                                "id": "p1",
                                "name": "Claim",
                                "statement": "True",
                                "message_id" if calls == 1 else "messageId": "m1",
                            }
                        ],
                        "chains": [],
                    },
                )
            if calls == 2:
                retry = [
                    p.content
                    for m in messages
                    if hasattr(m, "parts")
                    for p in m.parts
                    if isinstance(p, ToolReturnPart) and p.outcome == "failed"
                ]
                assert any("linkTo" in str(r) for r in retry)
            return tool_response(
                "submit_review",
                {
                    "links": [
                        {
                            "id": "p1",
                            "link_to" if calls == 1 else "linkTo": "n_1",
                        }
                    ]
                },
            )

        async with pipeline(tmp_path, respond) as service:
            resolved = await service.resolver_service.resolve("extractor")
            findings = await run_submit_agent(
                resolved,
                UsageModel(resolved, service.usage_store, "source", "extractor"),
                admission,
                "extractor",
                "instructions",
                "source",
                findings_tool(set(), {"m1"}),
            )
            assert findings.propositions[0].message_id == "m1"
            assert calls == 2

            phase = "review"
            calls = 0
            verdicts = await run_submit_agent(
                resolved,
                UsageModel(resolved, service.usage_store, "source", "auditor"),
                admission,
                "auditor",
                "instructions",
                "source",
                review_tool(),
            )
            assert verdicts.links[0].link_to == "n_1"
            assert calls == 2

    asyncio.run(scenario())


CODE_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/code_transcripts"


async def record_conversation(
    service: ExtractionService,
    session_id: str,
    pane_id: str,
    agent: str,
    conversation_id: str,
    transcript: Path,
) -> None:
    await service.conversations_store.record(
        AgentConversation.model_validate(
            {
                "session_id": session_id,
                "pane_id": pane_id,
                "agent": agent,
                "conversation_id": conversation_id,
                "transcript_path": str(transcript),
            }
        )
    )


def copy_fixture(tmp_path: Path, name: str, to: str) -> Path:
    path = tmp_path / to
    path.write_text((CODE_FIXTURES / name).read_text())
    return path


def code_extractor(prompts: list[str], system: list[str]):
    async def respond(messages, info):
        if script_role.get() == "auditor":
            return tool_response("submit_review", {"links": []})
        system.append(str(messages[0].parts[0].content))
        prompt = str(messages[0].parts[-1].content)
        prompts.append(prompt)
        anchor = prompt.split("AGENT [")[1].split("]")[0]
        return tool_response(
            "submit_findings",
            {
                "propositions": [
                    {
                        "id": "p1",
                        "name": "Generators are lazy",
                        "statement": "Calling a generator function builds the generator without running its body.",
                        "messageId": anchor,
                    }
                ],
                "chains": [],
            },
        )

    return respond


def test_code_session_extracts_conversation_prose_and_never_tool_output(tmp_path):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            session = await service.sessions_store.create("app", kind="code")
            await record_conversation(
                service,
                session.id,
                "p1",
                "claude",
                "conv-1",
                copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl"),
            )
            before = await service.code_coverage(session.id)
            assert (before.total_messages, before.uncovered_count) == (4, 4)

            await (await start_run(service, session.id))

            assert system == [source_text("extraction/30-code-sessions.md")]
            assert "LEARNER [c-u1] Why does a Python generator not run" in prompts[0]
            assert "AGENT [c-a1] Calling a generator function" in prompts[0]
            assert "SECRET_TOOL" not in prompts[0] and "SIDECHAIN" not in prompts[0]
            graph = get_graph(await service.graph_store.read())
            assert [n.name for n in graph.nodes] == ["Generators are lazy"]
            assert graph.nodes[0].provenance[0].session_id == session.id
            after = await service.code_coverage(session.id)
            assert (after.covered_count, after.uncovered_count) == (4, 0)

    asyncio.run(scenario())


def test_a_deleted_transcript_is_skipped_and_its_coverage_rows_are_kept(tmp_path):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            session = await service.sessions_store.create("app", kind="code")
            transcript = copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl")
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", transcript
            )
            await (await start_run(service, session.id))
            rows = (await service.graph_store.read()).coverage

            transcript.unlink()
            gone = await service.code_coverage(session.id)
            assert await service.start(session.id) is None

            assert (gone.total_messages, gone.uncovered_count) == (0, 0)
            assert (await service.graph_store.read()).coverage == rows
            assert len(prompts) == 1

    asyncio.run(scenario())


@pytest.mark.parametrize("already_bound", [False, True])
def test_external_capture_preserves_embedded_coverage_after_the_file_is_deleted(
    tmp_path,
    already_bound,
):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            database = service.sessions_store.database
            session = service.sessions_store.new_session("app", kind="code")
            async with database.transaction() as connection:
                await service.sessions_store.insert(connection, session)
                await CodeSessionsStore(database).create(
                    connection, session.id, str(tmp_path)
                )

            transcript = copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl")
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", transcript
            )
            await (await start_run(service, session.id))

            external = ExternalConversationService(database)
            newer = service.sessions_store.new_session("Newer", kind="code")
            async with database.transaction() as connection:
                await service.sessions_store.insert(connection, newer)
                await CodeSessionsStore(database).create(
                    connection, newer.id, str(tmp_path)
                )
            if already_bound:
                bound = await external.activate(
                    ConversationKey(agent="generic", conversation_id="initialize"),
                    tmp_path,
                    SubmittedTranscript(
                        [
                            SubmittedMessage(
                                id="1", role="user", text="Unrelated conversation"
                            )
                        ]
                    ),
                )
                assert bound.session_id == newer.id

            key = ConversationKey(agent="claude", conversation_id="conv-1")
            snapshot = NativeTranscript(transcript)
            active = await external.activate(key, tmp_path, snapshot)
            assert active.session_id == (newer.id if already_bound else session.id)
            assert await external.capture(key, snapshot) == active
            overlapping = await service.code_coverage(active.session_id)
            assert (overlapping.total_messages, overlapping.covered_count) == (
                4 + already_bound,
                4,
            )

            transcript.unlink()
            retained = await service.code_coverage(active.session_id)
            assert (retained.total_messages, retained.covered_count) == (
                4 + already_bound,
                4,
            )
            if not already_bound:
                assert await service.start(active.session_id) is None
            assert len(prompts) == 1
            assert set(
                await external.conversations_store.history(
                    session.id, embedded_fallback=True
                )
            ) == {key}
            graph_service = GraphService(
                service.graph_store,
                service.sessions_store,
                service.settings_store,
                service.usage_store,
                service,
                AsyncMock(),
                AsyncMock(),
            )
            graph = get_graph(await service.graph_store.read())
            source = await graph_service.conversation_source(
                graph.nodes[0].id, session.id
            )
            assert source.missing_count == 0
            assert any(
                message.matched and "Calling a generator" in message.text
                for excerpt in source.excerpts
                for message in excerpt
            )

    asyncio.run(scenario())


@pytest.mark.parametrize("older_embedded_session", [False, True])
def test_paused_external_conversation_hides_new_embedded_prose(
    tmp_path, older_embedded_session
):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            database = service.sessions_store.database
            embedded = service.sessions_store.new_session("Embedded", kind="code")
            async with database.transaction() as connection:
                await service.sessions_store.insert(connection, embedded)
                await CodeSessionsStore(database).create(
                    connection, embedded.id, str(tmp_path)
                )

            external = ExternalConversationService(database)
            if older_embedded_session:
                newer = service.sessions_store.new_session("Newer", kind="code")
                async with database.transaction() as connection:
                    await service.sessions_store.insert(connection, newer)
                    await CodeSessionsStore(database).create(
                        connection, newer.id, str(tmp_path)
                    )
                await external.activate(
                    ConversationKey(agent="generic", conversation_id="initialize"),
                    tmp_path,
                    SubmittedTranscript([]),
                )

            transcript = tmp_path / "claude.jsonl"
            transcript.write_text(
                json.dumps(
                    {"type": "user", "uuid": "question", "message": {"content": "Why?"}}
                )
                + "\n"
                + json.dumps(
                    {
                        "type": "assistant",
                        "uuid": "answer",
                        "message": {"content": "Generators are lazy."},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            await record_conversation(
                service, embedded.id, "p1", "claude", "conv-1", transcript
            )
            key = ConversationKey(agent="claude", conversation_id="conv-1")
            snapshot = NativeTranscript(transcript)
            active = await external.activate(key, tmp_path, snapshot)
            assert (active.session_id != embedded.id) == older_embedded_session
            await (await start_run(service, embedded.id))
            await external.pause(key)

            private_prose = "An explanation written during the pause."
            with transcript.open("a", encoding="utf-8") as file:
                file.write(
                    json.dumps(
                        {
                            "type": "assistant",
                            "uuid": "during-pause",
                            "message": {"content": private_prose},
                        }
                    )
                    + "\n"
                )

            coverage = await service.code_coverage(embedded.id)
            assert (coverage.total_messages, coverage.uncovered_count) == (2, 0)
            assert await service.start(embedded.id) is None
            assert len(prompts) == 1
            graph_service = GraphService(
                service.graph_store,
                service.sessions_store,
                service.settings_store,
                service.usage_store,
                service,
                AsyncMock(),
                AsyncMock(),
            )
            graph = get_graph(await service.graph_store.read())
            source = await graph_service.conversation_source(
                graph.nodes[0].id, embedded.id
            )
            assert source.missing_count == 0
            assert all(
                message.text != private_prose
                for excerpt in source.excerpts
                for message in excerpt
            )

            await external.activate(key, tmp_path, snapshot)
            coverage = await service.code_coverage(active.session_id)
            assert (coverage.total_messages, coverage.uncovered_count) == (3, 1)
            source = await graph_service.conversation_source(
                graph.nodes[0].id, embedded.id
            )
            assert any(
                message.text == private_prose
                for excerpt in source.excerpts
                for message in excerpt
            )

    asyncio.run(scenario())


def test_paused_external_conversation_with_no_snapshot_covers_no_embedded_prose(
    tmp_path,
):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            external = ExternalConversationService(service.sessions_store.database)
            key = ConversationKey(agent="claude", conversation_id="conv-1")
            await external.activate(key, tmp_path, NativeTranscript(path=None))
            await external.pause(key)

            embedded = await service.sessions_store.create("Embedded", kind="code")
            transcript = copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl")
            await record_conversation(
                service, embedded.id, "p1", "claude", "conv-1", transcript
            )
            coverage = await service.code_coverage(embedded.id)
            assert coverage.total_messages == 0
            assert await service.start(embedded.id) is None
            assert prompts == []

    asyncio.run(scenario())


def test_embedded_extraction_skips_prose_already_extracted_externally(tmp_path):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            database = service.sessions_store.database
            transcript = copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl")
            external = ExternalConversationService(database)
            active = await external.activate(
                ConversationKey(agent="claude", conversation_id="conv-1"),
                tmp_path,
                NativeTranscript(transcript),
            )
            await (await start_run(service, active.session_id))

            embedded = await service.sessions_store.create("Embedded", kind="code")
            await record_conversation(
                service, embedded.id, "p1", "claude", "conv-1", transcript
            )
            coverage = await service.code_coverage(embedded.id)
            assert (coverage.total_messages, coverage.covered_count) == (4, 4)
            assert await service.start(embedded.id) is None

            with transcript.open("a", encoding="utf-8") as file:
                file.write(
                    json.dumps(
                        {
                            "type": "assistant",
                            "uuid": "new-answer",
                            "message": {
                                "content": "Here is a new example after resuming."
                            },
                        }
                    )
                    + "\n"
                )
            await (await start_run(service, embedded.id))
            assert len(prompts) == 2
            assert "AGENT [new-answer]" in prompts[1]
            assert "AGENT [c-a1]" not in prompts[1]

    asyncio.run(scenario())


async def retain_transcript(
    service: ExtractionService, session_id: str, transcript: Path
) -> None:
    await service.conversations_store.save_messages(
        session_id, "conv-1", read_claude_transcript(transcript)
    )


async def session_messages(service: ExtractionService, session_id: str) -> list[str]:
    messages = await read_code_session_messages(
        session_id, service.conversations_store, service.external_conversations_store
    )
    return [message.id for message in messages]


def test_retained_prose_is_extracted_and_quoted_after_its_transcript_is_deleted(
    tmp_path,
):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            session = await service.sessions_store.create("app", kind="code")
            transcript = copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl")
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", transcript
            )
            await retain_transcript(service, session.id, transcript)
            transcript.unlink()

            coverage = await service.code_coverage(session.id)
            assert (coverage.total_messages, coverage.uncovered_count) == (4, 4)
            await (await start_run(service, session.id))
            assert "AGENT [c-a1] Calling a generator function" in prompts[0]
            coverage = await service.code_coverage(session.id)
            assert (coverage.covered_count, coverage.uncovered_count) == (4, 0)
            assert (await session_messages(service, session.id))[:2] == ["c-u1", "c-a1"]

            graph_service = GraphService(
                service.graph_store,
                service.sessions_store,
                service.settings_store,
                service.usage_store,
                service,
                AsyncMock(),
                AsyncMock(),
            )
            graph = get_graph(await service.graph_store.read())
            source = await graph_service.conversation_source(
                graph.nodes[0].id, session.id
            )
            assert source.missing_count == 0
            assert [message.matched for message in source.excerpts[0]] == [
                False,
                True,
                False,
            ]

    asyncio.run(scenario())


def test_prose_retained_both_ways_is_read_and_extracted_once(tmp_path):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            transcript = copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl")
            external = ExternalConversationService(service.sessions_store.database)
            key = ConversationKey(agent="claude", conversation_id="conv-1")
            active = await external.activate(
                key, tmp_path, NativeTranscript(transcript)
            )
            await record_conversation(
                service, active.session_id, "p1", "claude", "conv-1", transcript
            )
            await retain_transcript(service, active.session_id, transcript)
            embedded = await service.sessions_store.create("Embedded", kind="code")
            await record_conversation(
                service, embedded.id, "p1", "claude", "conv-1", transcript
            )
            await retain_transcript(service, embedded.id, transcript)
            transcript.unlink()

            ids = await session_messages(service, active.session_id)
            assert len(ids) == len(set(ids)) == 4
            assert await session_messages(service, embedded.id) == ids
            await (await start_run(service, active.session_id))
            coverage = await service.code_coverage(embedded.id)
            assert (coverage.total_messages, coverage.covered_count) == (4, 4)
            assert await service.start(embedded.id) is None
            assert len(prompts) == 1

    asyncio.run(scenario())


def test_a_paused_conversation_keeps_only_the_prose_retained_before_the_pause(
    tmp_path,
):
    async def scenario():
        async with pipeline(tmp_path, code_extractor([], [])) as service:
            external = ExternalConversationService(service.sessions_store.database)
            key = ConversationKey(agent="claude", conversation_id="conv-1")
            await external.activate(key, tmp_path, NativeTranscript(path=None))
            embedded = await service.sessions_store.create("Embedded", kind="code")
            transcript = copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl")
            await record_conversation(
                service, embedded.id, "p1", "claude", "conv-1", transcript
            )
            await retain_transcript(service, embedded.id, transcript)
            before = await session_messages(service, embedded.id)
            await external.pause(key)

            with transcript.open("a", encoding="utf-8") as file:
                message = {"content": "Written during the pause."}
                file.write(
                    json.dumps(
                        {"type": "assistant", "uuid": "paused", "message": message}
                    )
                    + "\n"
                )
            await retain_transcript(service, embedded.id, transcript)

            assert await session_messages(service, embedded.id) == before
            coverage = await service.code_coverage(embedded.id)
            assert coverage.total_messages == 4

    asyncio.run(scenario())


def test_submitted_transcripts_extract_once_with_ids_scoped_to_the_conversation(
    tmp_path,
):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            external = ExternalConversationService(service.sessions_store.database)
            snapshot = SubmittedTranscript(
                [
                    SubmittedMessage(
                        id="1", role="user", text="When does a generator run?"
                    ),
                    SubmittedMessage(
                        id="2", role="assistant", text="A generator runs lazily."
                    ),
                ]
            )
            first = await external.activate(
                ConversationKey(agent="generic", conversation_id="first"),
                tmp_path,
                snapshot,
            )
            second = await external.activate(
                ConversationKey(agent="generic", conversation_id="second"),
                tmp_path,
                snapshot,
            )
            assert first.session_id == second.session_id
            await (await start_run(service, first.session_id))
            first_id = external_message_id(first.key, "2")
            second_id = external_message_id(second.key, "2")
            assert first_id != second_id
            assert "first" not in first_id and "second" not in second_id
            assert f"AGENT [{first_id}]" in prompts[0]
            assert f"AGENT [{second_id}]" in prompts[0]
            assert await external.capture(first.key, snapshot) == first
            coverage = await service.code_coverage(first.session_id)
            assert (coverage.total_messages, coverage.covered_count) == (4, 4)
            assert await service.start(first.session_id) is None

    asyncio.run(scenario())


def test_the_tail_of_a_closed_pane_and_a_cleared_conversation_is_still_extracted(
    tmp_path,
):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            session = await service.sessions_store.create("app", kind="code")
            await record_conversation(
                service,
                session.id,
                "p1",
                "claude",
                "conv-1",
                copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl"),
            )
            await record_conversation(
                service,
                session.id,
                "p1",
                "codex",
                "conv-2",
                copy_fixture(tmp_path, "codex.jsonl", "codex.jsonl"),
            )
            await service.conversations_store.delete_other_panes(session.id, ["p2"])
            assert await service.conversations_store.get(session.id, "p1") is None

            await (await start_run(service, session.id))

            assert len(prompts) == 1
            assert "LEARNER [c-u1]" in prompts[0] and "LEARNER [msg_u1]" in prompts[0]
            assert "AGENT [msg_a1] Let me look" in prompts[0]
            assert "DEVELOPER_INSTRUCTIONS" not in prompts[0]
            assert (await service.code_coverage(session.id)).uncovered_count == 0

    asyncio.run(scenario())


def test_an_unreadable_transcript_is_reported_and_the_others_are_still_extracted(
    tmp_path,
):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            session = await service.sessions_store.create("app", kind="code")
            broken = tmp_path / "broken.jsonl"
            broken.write_text('{"type": "summary"}\nnot json\n')
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", broken
            )
            await record_conversation(
                service,
                session.id,
                "p2",
                "codex",
                "conv-2",
                copy_fixture(tmp_path, "codex.jsonl", "codex.jsonl"),
            )

            await (await start_run(service, session.id))

            assert len(prompts) == 1 and "LEARNER [msg_u1]" in prompts[0]
            coverage = await service.code_coverage(session.id)
            assert coverage.failure_reason is None
            assert (
                coverage.unreadable_reason
                == "A claude conversation could not be read: Line 2 is not JSON"
            )

    asyncio.run(scenario())


def test_code_coverage_reports_an_unreadable_transcript_without_any_run(tmp_path):
    async def scenario():
        async with pipeline(tmp_path, code_extractor([], [])) as service:
            session = await service.sessions_store.create("app", kind="code")
            broken = tmp_path / "broken.jsonl"
            broken.write_text('{"type": "summary"}\nnot json\n')
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", broken
            )
            await record_conversation(
                service,
                session.id,
                "p2",
                "codex",
                "conv-2",
                copy_fixture(tmp_path, "codex.jsonl", "codex.jsonl"),
            )
            await (await start_run(service, session.id))
            covered = await service.code_coverage(session.id)
            assert covered.uncovered_count == 0
            assert covered.unreadable_reason is not None
            assert "Line 2 is not JSON" in covered.unreadable_reason
            assert covered.failure_reason is None

            broken.write_text("")
            assert (await service.code_coverage(session.id)).unreadable_reason is None

    asyncio.run(scenario())


def test_trigger_extracts_a_code_session_at_the_chunk_budget(tmp_path):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            session = await service.sessions_store.create("app", kind="code")
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            transcript = tmp_path / "claude.jsonl"
            transcript.write_text("")
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", transcript
            )
            await service.trigger(session.id)
            assert not service.running()

            transcript.write_text(
                (CODE_FIXTURES / "claude.jsonl").read_text()
                + json.dumps(
                    {
                        "type": "assistant",
                        "uuid": "c-long",
                        "message": {
                            "role": "assistant",
                            "content": [{"type": "text", "text": "x" * 2000}],
                        },
                    }
                )
            )
            await service.trigger(session.id)
            assert service.running(session.id)
            await asyncio.gather(*service.tasks.values())
            assert len(prompts) == 2
            assert (await service.code_coverage(session.id)).uncovered_count == 0

    asyncio.run(scenario())


def long_agent_line(uuid: str) -> str:
    return (
        json.dumps(
            {
                "type": "assistant",
                "uuid": uuid,
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "x" * 2000}],
                },
            }
        )
        + "\n"
    )


def test_a_code_turn_that_arrives_during_a_run_is_checked_when_the_run_settles(
    tmp_path,
):
    async def scenario():
        prompts, system = [], []
        first_run_started, release = asyncio.Event(), asyncio.Event()
        answer = code_extractor(prompts, system)

        async def respond(messages, info):
            if script_role.get() == "extractor" and not first_run_started.is_set():
                first_run_started.set()
                await release.wait()
            return await answer(messages, info)

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("app", kind="code")
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            transcript = tmp_path / "claude.jsonl"
            transcript.write_text(long_agent_line("first"))
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", transcript
            )
            await service.trigger(session.id)
            await first_run_started.wait()

            transcript.write_text(long_agent_line("first") + long_agent_line("second"))
            await service.trigger(session.id)
            release.set()
            while service.running() or service.rechecks:
                await asyncio.sleep(0.01)

            assert len(prompts) == 2
            assert "AGENT [second]" in prompts[1]
            assert (await service.code_coverage(session.id)).uncovered_count == 0

    asyncio.run(scenario())


def test_a_code_turn_deferred_behind_a_failed_manual_preparation_is_rechecked(
    tmp_path,
):
    async def scenario():
        prompts, system = [], []
        async with pipeline(tmp_path, code_extractor(prompts, system)) as service:
            session = await service.sessions_store.create("app", kind="code")
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            transcript = tmp_path / "claude.jsonl"
            transcript.write_text(long_agent_line("first"))
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", transcript
            )
            checking, release = asyncio.Event(), asyncio.Event()
            original_ready = service.ready

            async def failing_ready(purpose):
                checking.set()
                await release.wait()
                service.ready = original_ready
                raise ResolutionError("No model configured", missing=["cheap"])

            service.ready = failing_ready
            manual = asyncio.create_task(service.start(session.id))
            await checking.wait()
            await service.trigger(session.id)
            release.set()
            with pytest.raises(ResolutionError):
                await manual
            while service.running() or service.rechecks:
                await asyncio.sleep(0.01)

            assert len(prompts) == 1
            assert (await service.code_coverage(session.id)).uncovered_count == 0

    asyncio.run(scenario())


def test_a_code_turn_deferred_behind_a_cancelled_preparation_is_forgotten(tmp_path):
    async def scenario():
        async with pipeline(tmp_path, code_extractor([], [])) as service:
            session = await service.sessions_store.create("app", kind="code")
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            transcript = tmp_path / "claude.jsonl"
            transcript.write_text(long_agent_line("first"))
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", transcript
            )
            checking = asyncio.Event()

            async def blocked_ready(purpose):
                checking.set()
                await asyncio.Event().wait()

            service.ready = blocked_ready
            manual = asyncio.create_task(service.start(session.id))
            await checking.wait()
            await service.trigger(session.id)
            assert session.id in service.skipped_triggers
            service.tasks[session.id].cancel()
            await manual

            assert session.id not in service.skipped_triggers

    asyncio.run(scenario())


def test_a_code_turn_deferred_behind_a_cancelled_run_is_forgotten(tmp_path):
    async def scenario():
        started = asyncio.Event()
        answer = code_extractor([], [])

        async def respond(messages, info):
            started.set()
            await asyncio.Event().wait()
            return await answer(messages, info)

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("app", kind="code")
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            transcript = tmp_path / "claude.jsonl"
            transcript.write_text(long_agent_line("first"))
            await record_conversation(
                service, session.id, "p1", "claude", "conv-1", transcript
            )
            run = await service.start(session.id)
            assert run is not None
            await started.wait()
            await service.trigger(session.id)
            assert session.id in service.skipped_triggers
            run.cancel()
            await asyncio.gather(run, return_exceptions=True)
            await asyncio.sleep(0)

            assert session.id not in service.skipped_triggers
            assert not service.rechecks

    asyncio.run(scenario())


def test_an_unexpected_background_preparation_failure_is_recorded_without_replacing_an_earlier_one(
    tmp_path,
):
    async def scenario():
        async with pipeline(tmp_path, code_extractor([], [])) as service:
            session = await service.sessions_store.create("Lesson")
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )

            async def unreadable(session_id, messages=None):
                raise RuntimeError("database is locked")

            service.coverage = unreadable
            await service.trigger(session.id)
            recorded = service.failure_reasons[session.id]
            assert "database is locked" not in recorded

            service.failure_reasons[session.id] = "Sign in again."
            await service.trigger(session.id)
            assert service.failure_reasons[session.id] == "Sign in again."

    asyncio.run(scenario())


def test_a_teaching_turn_that_arrives_during_a_run_starts_no_second_extraction(
    tmp_path,
):
    async def scenario():
        extractor_calls = 0
        first_run_started, release = asyncio.Event(), asyncio.Event()

        async def respond(messages, info):
            nonlocal extractor_calls
            if script_role.get() == "auditor":
                return tool_response("submit_review", {"links": []})
            extractor_calls += 1
            first_run_started.set()
            await release.wait()
            prompt = str(messages[0].parts[-1].content)
            return tool_response(
                "submit_findings",
                {
                    "propositions": [
                        {
                            "id": "p1",
                            "name": "Claim",
                            "statement": "A true claim.",
                            "messageId": prompt.split("TEACHER [")[1].split("]")[0],
                        }
                    ],
                    "chains": [],
                },
            )

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="x" * 2000)])]
            )
            await service.trigger(session.id)
            await first_run_started.wait()

            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="y" * 2000)])]
            )
            await service.trigger(session.id)
            release.set()
            while service.running():
                await asyncio.sleep(0.01)
            await asyncio.sleep(0.2)

            assert extractor_calls == 1
            assert not service.running()
            assert (await service.coverage(session.id)).uncovered_count == 1

    asyncio.run(scenario())


def test_code_coverage_is_hashed_off_the_event_loop(tmp_path, monkeypatch):
    import threading

    from verstehen.graph import extraction_service

    threads = []
    real = extraction_service.code_coverage_of

    def recording(*args):
        threads.append(threading.current_thread())
        return real(*args)

    monkeypatch.setattr(extraction_service, "code_coverage_of", recording)

    async def scenario():
        async with pipeline(tmp_path, code_extractor([], [])) as service:
            session = await service.sessions_store.create("app", kind="code")
            await record_conversation(
                service,
                session.id,
                "p1",
                "claude",
                "conv-1",
                copy_fixture(tmp_path, "claude.jsonl", "claude.jsonl"),
            )
            await service.code_coverage(session.id)

    asyncio.run(scenario())
    assert threads and all(t is not threading.main_thread() for t in threads)


def test_format_extraction_error_classifies_and_sanitizes_failures():
    assert (
        format_extraction_error(ResolutionError("No model configured", ["cheap"]))
        == "No model configured — set up your models first"
    )
    assert (
        format_extraction_error(AccountUnavailable("Sign in again."))
        == "Sign in again."
    )
    assert (
        format_extraction_error(
            GraphRefused("Policy denied", 403, "background_not_allowed")
        )
        == "Extraction requires background use. Enable it for the selected connection in Providers."
    )
    assert (
        format_extraction_error(RuntimeError("the extractor never submitted findings"))
        == "The extractor did not submit findings. Try running extraction again."
    )
    assert (
        format_extraction_error(RuntimeError("the auditor never submitted a review"))
        == "The auditor did not submit a review. Try running extraction again."
    )
    assert (
        format_extraction_error(RuntimeError("HTTP 429 rate limit Bearer sk-secret"))
        == "Extraction was rate-limited by the provider. Try again later."
    )
    assert (
        format_extraction_error(RuntimeError("401 unauthorized invalid_api_key sk-123"))
        == "Extraction authentication failed. Check your provider credentials in Settings."
    )
    assert (
        format_extraction_error(RuntimeError("ETIMEDOUT network fetch failed"))
        == "Extraction failed due to a network or provider timeout. Try again."
    )
    assert (
        format_extraction_error(RuntimeError("maximum context length exceeded"))
        == "Extraction exceeded the model's context limit. Try lowering the extraction chunk size."
    )
    assert (
        format_extraction_error(RuntimeError("model_not_found unknown model"))
        == "The selected extraction model is unavailable. Check your model settings."
    )
    for message, shown in {
        "Codex ran out of room in the model's context window.": "Extraction exceeded the model's context limit. Try lowering the extraction chunk size.",
        "You've hit your usage limit.": "Extraction was rate-limited by the provider. Try again later.",
        "Codex stopped unexpectedly.": "Codex stopped during extraction. Try running extraction again.",
        "Codex keeps stopping. Try again in 8 seconds.": "Codex stopped during extraction. Try running extraction again.",
    }.items():
        assert format_extraction_error(CodexError(message)) == shown
    generic = format_extraction_error(
        RuntimeError("boom Authorization: Bearer eyJsecret sk-proj-abc123")
    )
    assert generic == "Extraction failed. Try again."
    assert "eyJsecret" not in generic and "sk-proj" not in generic


def test_run_session_records_sanitized_partial_outer_and_capped_failures(tmp_path):
    async def scenario():
        mode = "findings"

        async def respond(messages, info):
            if mode == "findings":
                raise RuntimeError("the extractor never submitted findings")
            if mode == "review":
                if script_role.get() == "extractor":
                    prompt = str(messages[0].parts[-1].content)
                    mid = prompt.split("TEACHER [")[1].split("]")[0]
                    return tool_response(
                        "submit_findings",
                        {
                            "propositions": [
                                {
                                    "id": "p1",
                                    "name": "C",
                                    "statement": "S",
                                    "messageId": mid,
                                }
                            ],
                            "chains": [],
                        },
                    )
                raise RuntimeError("the auditor never submitted a review")
            if mode == "partial":
                if script_role.get() == "extractor":
                    prompt = str(messages[0].parts[-1].content)
                    if "FAIL" in prompt:
                        raise RuntimeError("429 quota exceeded Bearer secret_tok")
                    mid = prompt.split("TEACHER [")[1].split("]")[0]
                    return tool_response(
                        "submit_findings",
                        {
                            "propositions": [
                                {
                                    "id": "p1",
                                    "name": "C",
                                    "statement": "S",
                                    "messageId": mid,
                                }
                            ],
                            "chains": [],
                        },
                    )
                return tool_response("submit_review", {"links": []})
            if script_role.get() == "extractor":
                return tool_response(
                    "submit_findings", {"propositions": [], "chains": []}
                )
            return tool_response("submit_review", {"links": []})

        async with pipeline(tmp_path, respond) as service:
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            s1 = await service.sessions_store.create("One")
            await service.entries_store.append(
                s1.id, [AssistantEntry(parts=[TextPart(text="x" * 2100)])]
            )
            await service.run_session(s1.id, "foreground")
            assert (
                service.failure_reasons[s1.id]
                == "The extractor did not submit findings. Try running extraction again."
            )

            mode = "review"
            await service.run_session(s1.id, "foreground")
            assert (
                service.failure_reasons[s1.id]
                == "The auditor did not submit a review. Try running extraction again."
            )

            s2 = await service.sessions_store.create("Two")
            await service.entries_store.append(
                s2.id,
                [
                    AssistantEntry(parts=[TextPart(text=t + "x" * 2100)])
                    for t in ["GOOD", "FAIL"]
                ],
            )
            mode = "partial"
            stats = await service.run_session(s2.id, "foreground")
            assert stats.nodes == 1
            err = service.failure_reasons[s2.id]
            assert err.startswith("Partial extraction: 1 of 2 batches failed. ")
            assert "rate-limited" in err and "secret_tok" not in err

            mode = "ok"
            task = await service.start(s2.id)
            assert task is not None
            await task
            assert s2.id not in service.failure_reasons

            # Outer run_session failure records error, but deleted session skips recording.
            original_read = service.graph_store.read_coverage

            async def fail_read(session_id):
                raise RuntimeError("context length overflow")

            service.graph_store.read_coverage = fail_read
            with pytest.raises(RuntimeError):
                await service.run_session(s2.id, "foreground")
            assert "context limit" in service.failure_reasons[s2.id]

            service.failure_reasons.pop(s1.id, None)

            async def delete_and_fail_read(session_id):
                await service.sessions_store.delete(s1.id)
                raise RuntimeError("context length overflow")

            service.graph_store.read_coverage = delete_and_fail_read
            with pytest.raises(RuntimeError):
                await service.run_session(s1.id, "foreground")
            assert s1.id not in service.failure_reasons
            service.graph_store.read_coverage = original_read

            for i in range(MAX_FAILURE_REASONS + 5):
                service.record_failure(f"cap_{i}", f"err_{i}")
            assert len(service.failure_reasons) == MAX_FAILURE_REASONS
            assert "cap_0" not in service.failure_reasons
            assert f"cap_{MAX_FAILURE_REASONS + 4}" in service.failure_reasons

    asyncio.run(scenario())


def test_abort_during_start_readiness_cancels_cleanly_and_returns_none(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError("no model calls")

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="Teaching")])]
            )
            checking, release = asyncio.Event(), asyncio.Event()

            async def ready(purpose):
                checking.set()
                await release.wait()

            service.ready = ready
            starting = asyncio.create_task(service.start(session.id))
            await checking.wait()
            assert service.running(session.id)
            assert service.abort(session.id) is True
            release.set()
            assert await starting is None
            assert not service.running(session.id)
            assert not service.statuses()
            assert session.id not in service.failure_reasons

    asyncio.run(scenario())


def test_aborting_an_admitted_run_before_it_executes_clears_its_queued_status(
    tmp_path,
):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError("no model calls")

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            await service.entries_store.append(
                session.id, [AssistantEntry(parts=[TextPart(text="Teaching")])]
            )
            run = await start_run(service, session.id)
            assert service.abort(session.id) is True
            await asyncio.gather(run, return_exceptions=True)

            assert not service.running(session.id)
            assert not service.statuses()

    asyncio.run(scenario())


def test_coverage_arriving_during_readiness_prevents_launch(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError("no model calls")

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")
            entry = AssistantEntry(parts=[TextPart(text="Teaching")])
            await service.entries_store.append(session.id, [entry])
            slot = coverage_of([entry], [], session.id).slots[0]

            async def ready(purpose):
                async with service.graph_store.transaction() as ledger:
                    ledger.coverage.append(
                        CoverageEntry(
                            session_id=session.id,
                            fp=slot.fp,
                            tokens=slot.tokens,
                            folded_at="now",
                        )
                    )

            service.ready = ready
            assert await service.start(session.id) is None
            assert not service.running(session.id)
            assert not service.statuses()

    asyncio.run(scenario())


def test_a_fully_covered_session_starts_nothing_without_checking_readiness(tmp_path):
    async def scenario():
        async def respond(messages, info):
            raise AssertionError("no model calls")

        async with pipeline(tmp_path, respond) as service:
            session = await service.sessions_store.create("Lesson")

            async def ready(purpose):
                raise TimeoutError("provider timed out")

            service.ready = ready
            assert await service.start(session.id) is None
            assert not service.running(session.id)
            assert session.id not in service.failure_reasons

    asyncio.run(scenario())


def test_notes_import_refusals_and_placement_retention(tmp_path):
    async def scenario():
        mode = "ok"
        started, release = asyncio.Event(), asyncio.Event()

        async def respond(messages, info):
            if mode == "abort":
                started.set()
                await release.wait()
            if script_role.get() == "auditor":
                return tool_response("submit_review", {"links": []})
            if mode == "partial" and "FAIL" in str(messages[0].parts[-1].content):
                raise RuntimeError("failed chunk")
            return tool_response(
                "submit_findings",
                {
                    "propositions": [{"id": "p1", "name": "Idea", "statement": "True"}],
                    "chains": [],
                },
            )

        async with pipeline(tmp_path, respond) as service:
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            nested = "Course/Sub/notes.md"

            # 1. Refusals during readiness leave folders, placements, and sources empty.
            original_resolve = service.resolver_service.resolve

            async def unconfigured(role, session=None):
                raise ResolutionError("No model configured", missing=["cheap"])

            service.resolver_service.resolve = unconfigured
            with pytest.raises(ResolutionError):
                await service.import_notes(nested, "Body")

            async def unavailable(role, session=None):
                raise ResolutionError("The selected model is no longer offered.")

            service.resolver_service.resolve = unavailable
            with pytest.raises(ResolutionError):
                await service.import_notes(nested, "Body")

            async def background_denied(purpose):
                raise GraphRefused("Denied", 403, "background_not_allowed")

            original_ready = service.ready
            service.ready = background_denied
            with pytest.raises(GraphRefused):
                await service.import_notes(nested, "Body")

            checking, release_ready = asyncio.Event(), asyncio.Event()

            async def hanging_ready(purpose):
                checking.set()
                await release_ready.wait()

            service.ready = hanging_ready
            service.resolver_service.resolve = original_resolve
            pending = asyncio.create_task(service.import_notes(nested, "Body"))
            await checking.wait()
            src_id = next(iter(service.tasks))
            assert service.abort(src_id) is True
            release_ready.set()
            with pytest.raises(NotesImportError) as aborted_ready:
                await pending
            assert aborted_ready.value.outcome == "aborted"

            ledger = await service.graph_store.read()
            assert ledger.organization.folders == []
            assert ledger.organization.placements == {}
            assert ledger.sources == []

            # 2. Admitted import that fails partially retains its nested folder placement.
            service.ready = original_ready
            mode = "partial"
            with pytest.raises(NotesImportError) as partial_err:
                await service.import_notes(
                    "Partial/Sub/notes.md",
                    "GOOD" + "x" * 2100 + "\nFAIL" + "x" * 2100,
                )
            assert partial_err.value.outcome == "partial"
            ledger = await service.graph_store.read()
            folder = next(
                f for f in ledger.organization.folders if f.import_path == "Partial/Sub"
            )
            partial_id = next(
                s.id for s in ledger.sources if s.file_path == "Partial/Sub/notes.md"
            )
            assert ledger.organization.placements[partial_id].folder_id == folder.id

            # 3. Admitted import aborted mid-extraction retains its nested folder placement.
            mode = "abort"
            running = asyncio.create_task(
                service.import_notes("Aborted/Sub/notes.md", "Some text")
            )
            await started.wait()
            aborted_id = next(
                s.id
                for s in (await service.graph_store.read()).sources
                if s.file_path == "Aborted/Sub/notes.md"
            )
            assert service.abort(aborted_id) is True
            release.set()
            with pytest.raises(NotesImportError) as aborted_mid:
                await running
            assert aborted_mid.value.outcome == "aborted"
            ledger = await service.graph_store.read()
            abort_folder = next(
                f for f in ledger.organization.folders if f.import_path == "Aborted/Sub"
            )
            assert (
                ledger.organization.placements[aborted_id].folder_id == abort_folder.id
            )

            # 4. Legacy unplaced source stays at root on reimport without creating folders.
            mode = "ok"
            legacy_path = "Legacy/Old/notes.md"
            from hashlib import sha256

            legacy_id = "src_" + sha256(legacy_path.encode()).hexdigest()[:12]
            async with service.graph_store.transaction() as tx:
                tx.sources.append(
                    NotesSource(
                        id=legacy_id,
                        file_path=legacy_path,
                        imported_at="2026-10-30T00:00:00+00:00",
                    )
                )
            await service.import_notes(legacy_path, "Updated text")
            ledger = await service.graph_store.read()
            assert ledger.organization.placements[legacy_id] == SourcePlacement(
                folder_id=None
            )
            assert not any(
                (f.import_path or "").startswith("Legacy")
                for f in ledger.organization.folders
            )

    asyncio.run(scenario())


def test_cancelling_a_later_batch_keeps_failures_from_settled_batches(tmp_path):
    async def scenario():
        hanging = asyncio.Event()

        async def respond(messages, info):
            prompt = str(messages[0].parts[-1].content)
            if "FAIL" in prompt:
                raise RuntimeError("429 quota exceeded")
            hanging.set()
            await asyncio.Event().wait()
            raise AssertionError("unreachable")

        async with pipeline(tmp_path, respond) as service:
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            session = await service.sessions_store.create("One")
            await service.entries_store.append(
                session.id,
                [
                    AssistantEntry(parts=[TextPart(text=t + "x" * 2100)])
                    for t in ["FAIL", "HANG"]
                ],
            )
            task = asyncio.create_task(service.run_session(session.id, "foreground"))
            await hanging.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert "rate-limited" in service.failure_reasons[session.id]

    asyncio.run(scenario())


def test_extraction_prompt_reads_wait_for_edits_and_blank_overrides_fall_back(tmp_path):
    from verstehen.teaching.prompts import extraction_instructions

    async def scenario():
        async with pipeline(tmp_path, code_extractor([], [])) as service:
            key = "extraction/10-lessons.md"
            override = tmp_path / "prompts" / key
            override.parent.mkdir(parents=True)
            await service.settings_store.set("agent.prompts", {key: True})
            override.write_text(" \n ")

            def read():
                return extraction_instructions(
                    service.settings_store, tmp_path, key, service.prompt_edit_lock
                )

            assert await read() == source_text(key)
            async with service.prompt_edit_lock:
                pending = asyncio.create_task(read())
                await asyncio.sleep(0)
                assert not pending.done()
                override.write_text("NEW WHOLE PROMPT")
            assert await pending == "NEW WHOLE PROMPT"

    asyncio.run(scenario())


def test_an_extraction_run_keeps_one_prompt_snapshot_across_batches_and_later_runs_read_edits(
    tmp_path,
):
    seen: list[str] = []
    override = tmp_path / "prompts/extraction/20-notes.md"

    async def respond(messages, info):
        if script_role.get() == "auditor":
            return tool_response("submit_review", {"links": []})
        seen.append(str(messages[0].parts[0].content))
        override.write_text("SECOND WHOLE PROMPT")
        return tool_response("submit_findings", {"propositions": [], "chains": []})

    async def scenario():
        async with pipeline(tmp_path, respond) as service:
            override.parent.mkdir(parents=True)
            override.write_text("FIRST WHOLE PROMPT")
            await service.settings_store.set(
                "agent.prompts", {"extraction/20-notes.md": True}
            )
            await service.settings_store.write(
                Settings(graph=GraphSettings(extraction_chunk_tokens=500))
            )
            text = "a" * 2100 + "\n" + "b" * 2100
            await service.import_notes("notes.md", text)
            assert seen == ["FIRST WHOLE PROMPT", "FIRST WHOLE PROMPT"]
            await service.import_notes("notes.md", text)
            assert seen[2:] == ["SECOND WHOLE PROMPT", "SECOND WHOLE PROMPT"]

    asyncio.run(scenario())
