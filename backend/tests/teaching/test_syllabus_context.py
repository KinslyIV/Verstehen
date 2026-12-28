import asyncio
import json
from pathlib import Path

from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from backend.tests.session.test_turns import (
    completed,
    session_service_for,
    turn_service_context,
)
from verstehen.session.results import Refused
from verstehen.session.syllabi import (
    MARK_SYLLABUS_BLOCK_DONE_TOOL,
    SyllabusBlockPatch,
    SyllabusLaunchInput,
    SyllabusLaunchResult,
    SyllabusService,
    linked_syllabus_block,
)
from verstehen.session.turns import TurnInput, TurnState
from verstehen.store.entries import MarkerEntry, UserEntry
from verstehen.store.graph import GraphChain, GraphNode, ProvenancePoint, SourceFolder
from verstehen.store.session_evidence import SessionEvidenceStore
from verstehen.store.syllabi import (
    BlockCoverage,
    CoverageReport,
    FolderSyllabus,
    ObjectiveCoverage,
    SyllabiStore,
    SyllabusBlock,
)
from verstehen.teaching.session_evidence.tools import (
    SESSION_TOOL_NAMES,
    SessionEvidenceService,
)


def test_tutors_use_direct_syllabus_evidence_and_keep_original_objective(
    tmp_path: Path,
):
    async def scenario() -> None:
        seen: list[tuple[set[str], str, str]] = []

        async def stream(messages, info: AgentInfo):
            tools = {tool.name for tool in info.function_tools}
            prompts = "\n".join(
                part.content
                for msg in messages
                if isinstance(msg, ModelRequest)
                for part in msg.parts
                if isinstance(part, UserPromptPart) and isinstance(part.content, str)
            )
            seen.append((tools, str(info.instructions), prompts))
            if "probe_done" in tools:
                yield {
                    0: DeltaToolCall(
                        name="probe_done",
                        json_args=json.dumps(
                            {
                                "assessment": {
                                    "strands": [
                                        {
                                            "strand": "Projection",
                                            "assessment": "Needs verification.",
                                        }
                                    ]
                                }
                            }
                        ),
                    )
                }
            else:
                yield "Let's continue."

        async with turn_service_context(
            tmp_path, FunctionModel(stream_function=stream)
        ) as (turns, _):
            folder_id = "optics"
            store = SyllabiStore(turns.entries_store.database)
            sessions = session_service_for(turns)
            sessions.data_dir = tmp_path
            sessions.syllabi_store = store
            syllabi = SyllabusService(
                store,
                turns.graph_store,
                turns.sessions_store,
                sessions,
                turns.resolver_service,
                turns.provider_policy,
                turns.usage_store,
                turns.notifications,
                turns.extraction_service,
            )
            turns.syllabus_service = syllabi
            turns.session_evidence_service = SessionEvidenceService(
                SessionEvidenceStore(turns.entries_store.database)
            )
            settings = await turns.settings_store.read()
            settings.agent.session_tools = False
            settings.agent.graph_tools = False
            await turns.settings_store.write(settings)
            earlier = await turns.sessions_store.create(
                "Projection practice", kind="practice"
            )
            chat = await turns.sessions_store.create("Private discussion", kind="chat")
            unrelated = await turns.sessions_store.create(
                "Unrelated attempt", kind="practice"
            )
            async with turns.graph_store.transaction() as ledger:
                ledger.organization.folders.append(
                    SourceFolder(
                        id=folder_id,
                        name="Optics",
                        parent_id=None,
                        created_at="2026-01-01T00:00:00+00:00",
                    )
                )
                ledger.nodes.extend(
                    [
                        GraphNode(
                            id="distortion",
                            name="Distortion",
                            statement="Magnification varies.",
                        ),
                        GraphNode(
                            id="projection",
                            name="Projection",
                            statement="Maps a point onto the image plane.",
                            provenance=[ProvenancePoint(session_id=earlier.id)],
                        ),
                        GraphNode(
                            id="camera", name="Camera", statement="Forms an image."
                        ),
                    ]
                )
                ledger.chains.extend(
                    [
                        GraphChain(
                            id="in_scope",
                            premises=["projection"],
                            conclusion="distortion",
                        ),
                        GraphChain(
                            id="out_of_scope",
                            premises=["camera"],
                            conclusion="projection",
                        ),
                    ]
                )

            objective = "Explain radial distortion"
            assert await store.save(
                folder_id,
                FolderSyllabus(
                    title="Optics course",
                    blocks=[
                        SyllabusBlock(
                            id="camera",
                            title="Camera basics",
                            concept_ids=["camera"],
                            session_ids=[unrelated.id],
                        ),
                        SyllabusBlock(
                            id="projection",
                            title="Image projection",
                            depends_on=["camera"],
                            concept_ids=["distortion"],
                            session_ids=[earlier.id, chat.id],
                        ),
                        SyllabusBlock(
                            id="distortion",
                            title="Lens distortions",
                            objectives=[objective, "Explain chromatic aberration"],
                            depends_on=["projection"],
                            concept_ids=["distortion"],
                        ),
                    ],
                    coverage=CoverageReport(
                        checked_at="2026-01-01T00:00:00+00:00",
                        fingerprint="legacy",
                        blocks=[
                            BlockCoverage(
                                block_id="projection",
                                status="partial",
                                reason="A projection concept was saved.",
                                objectives=[
                                    ObjectiveCoverage(
                                        objective="Explain projection",
                                        status="partial",
                                        reason="The image plane was discussed.",
                                    )
                                ],
                            )
                        ],
                    ),
                ),
            )

            teaching = await syllabi.launch_block_session(
                folder_id, "distortion", SyllabusLaunchInput(objective=objective)
            )
            practice = await syllabi.launch_block_session(
                folder_id,
                "distortion",
                SyllabusLaunchInput(kind="practice", objective=objective),
            )
            assert isinstance(teaching, SyllabusLaunchResult)
            assert isinstance(practice, SyllabusLaunchResult)
            assert "Explain chromatic aberration" not in teaching.opening_prompt
            await syllabi.update_block(
                folder_id,
                "distortion",
                SyllabusBlockPatch(objectives=["Compare lenses"]),
            )

            for launched in (teaching, practice):
                entries = await turns.entries_store.list(launched.session_id)
                link = linked_syllabus_block(entries)
                assert link is not None and link.objective == objective
                refused = await syllabi.mark_block_done(
                    folder_id, "distortion", session_id=launched.session_id
                )
                assert isinstance(refused, Refused) and refused.status == 409
                result = await turns.start(
                    launched.session_id,
                    TurnInput(type="text", text=launched.opening_prompt),
                )
                assert isinstance(result, TurnState) and result.run is not None
                await completed(result.run)
                handoff = turns.runtimes.get(launched.session_id).run
                if handoff is not None:
                    await completed(handoff)

            assert len(seen) == 3
            assert "probe_done" in seen[0][0]
            assert "plan_init" in seen[1][0]
            assert "problem" in seen[2][0]
            for tools, instructions, messages in seen:
                assert f"Selected objective: {objective}" in instructions
                assert "Background objectives:\n- Compare lenses" in instructions
                assert "Direct prerequisite: Image projection" in instructions
                assert "Coverage (outdated): partial" in instructions
                assert "The image plane was discussed." in instructions
                assert f"[{earlier.id}]: Projection practice" in instructions
                assert chat.id not in instructions
                assert unrelated.id not in instructions
                assert "Camera basics" not in instructions
                assert MARK_SYLLABUS_BLOCK_DONE_TOOL not in tools
                assert MARK_SYLLABUS_BLOCK_DONE_TOOL not in instructions
                assert not tools.intersection(SESSION_TOOL_NAMES)
                assert not any(name in instructions for name in SESSION_TOOL_NAMES)
                assert (instructions + messages).count("[distortion] Distortion:") == 1
                assert "[distortion] Distortion: Magnification varies." in messages
                assert "Lens distortions, manual link" in messages
                assert "Image projection, linked session" in messages
                assert messages.index("[distortion]") < messages.index("[projection]")
                assert "Projection → Distortion" in messages
                assert "[camera]" not in messages

            settings.agent.session_tools = True
            await turns.settings_store.write(settings)
            saved = await turns.entries_store.list(practice.session_id)
            opening = next(entry for entry in saved if isinstance(entry, UserEntry))
            await turns.entries_store.append(
                practice.session_id,
                [
                    MarkerEntry(
                        marker_type="compaction",
                        content="Earlier work was summarized.",
                        details={"first_kept_entry_id": opening.entry_id},
                    )
                ],
            )
            follow_up = await turns.start(
                practice.session_id,
                TurnInput(type="text", text="Continue with the example."),
            )
            assert isinstance(follow_up, TurnState) and follow_up.run is not None
            await completed(follow_up.run)
            tools, instructions, messages = seen[-1]
            assert set(SESSION_TOOL_NAMES) <= tools
            assert "inspect relevant attempts" in instructions
            assert f"Selected objective: {objective}" in instructions
            assert "Projection → Distortion" not in instructions
            assert "[distortion] Distortion:" not in instructions
            assert messages.count("[distortion] Distortion: Magnification varies.") == 1
            assert messages.count("Projection → Distortion") == 1
            updated = await store.get(folder_id)
            assert updated is not None and updated.blocks[2].status == "in_progress"

    asyncio.run(scenario())
