import json
from collections.abc import Awaitable, Callable
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.tools import ToolReturn

from verstehen.store.graph import GraphLedger
from verstehen.store.syllabi import (
    FolderSyllabus,
    ProposedSyllabusBlock,
    TeachingStyle,
    block_structure,
    syllabus_structure_fingerprint,
    validate_blocks_dag,
)
from verstehen.teaching.chat.knowledge_tools import folder_paths
from verstehen.teaching.tool_schema import TeachingToolSchema

READ_FOLDER_SYLLABUS_TOOL = "read_folder_syllabus"
PROPOSE_SYLLABUS_TOOL = "propose_syllabus"

READ_FOLDER_SYLLABUS_DESCRIPTION = (
    "Read a sidebar folder's syllabus (blocks, objectives, prerequisites, status, "
    "linked sessions/concepts, and coverage). Omit folder_id to list all folders "
    "and whether each has a syllabus."
)
PROPOSE_SYLLABUS_DESCRIPTION = (
    "Propose creating or updating a folder's syllabus. Validates the prerequisite DAG "
    "and shows the learner a preview card with Apply / Dismiss. Writes nothing now; "
    "Apply preserves existing status, linked sessions, and linked concepts for matching block IDs."
)


class SyllabusProposal(BaseModel):
    folder_id: str
    folder_name: str
    title: str
    description: str | None = None
    exam_date: str | None = None
    teaching_style: TeachingStyle = "first_principles"
    blocks: list[ProposedSyllabusBlock] = Field(default_factory=list)
    added_ids: list[str] = Field(default_factory=list)
    updated_ids: list[str] = Field(default_factory=list)
    removed_ids: list[str] = Field(default_factory=list)
    unchanged_ids: list[str] = Field(default_factory=list)
    is_update: bool = False
    base_fingerprint: str | None = None


def build_syllabus_proposal(
    *,
    folder_id: str,
    folder_name: str,
    existing: FolderSyllabus | None,
    title: str,
    description: str | None,
    exam_date: str | None,
    teaching_style: TeachingStyle | None = None,
    blocks: list[ProposedSyllabusBlock],
) -> SyllabusProposal:
    """Validate proposed blocks as a DAG and classify additions, updates, and removals."""
    clean_title = title.strip()
    if not clean_title:
        raise ValueError("title must be a non-empty string.")
    validate_blocks_dag(blocks)
    resolved_style: TeachingStyle = (
        teaching_style
        if teaching_style is not None
        else existing.teaching_style
        if existing is not None
        else "first_principles"
    )
    # Validate exam_date and teaching_style via FolderSyllabus without mutating existing data.
    FolderSyllabus(
        title=clean_title,
        description=description,
        exam_date=exam_date,
        teaching_style=resolved_style,
        blocks=[],
    )
    existing_by_id = {b.id: b for b in existing.blocks} if existing else {}
    proposed_ids = {b.id for b in blocks}
    added_ids: list[str] = []
    updated_ids: list[str] = []
    unchanged_ids: list[str] = []
    for block in blocks:
        prev = existing_by_id.get(block.id)
        if prev is None:
            added_ids.append(block.id)
        elif block_structure(prev) != block_structure(block):
            updated_ids.append(block.id)
        else:
            unchanged_ids.append(block.id)
    removed_ids = (
        [b.id for b in existing.blocks if b.id not in proposed_ids] if existing else []
    )
    return SyllabusProposal(
        folder_id=folder_id,
        folder_name=folder_name,
        title=clean_title,
        description=description.strip()
        if description and description.strip()
        else None,
        exam_date=exam_date.strip() if exam_date and exam_date.strip() else None,
        teaching_style=resolved_style,
        blocks=blocks,
        added_ids=added_ids,
        updated_ids=updated_ids,
        removed_ids=removed_ids,
        unchanged_ids=unchanged_ids,
        is_update=existing is not None,
        base_fingerprint=syllabus_structure_fingerprint(existing),
    )


async def _no_syllabus(_folder_id: str) -> FolderSyllabus | None:
    return None


async def _no_syllabus_ids() -> list[str]:
    return []


def syllabus_chat_tools(
    *,
    read_ledger: Callable[[], Awaitable[GraphLedger]],
    read_syllabus: Callable[[str], Awaitable[FolderSyllabus | None]] = _no_syllabus,
    list_syllabus_folder_ids: Callable[[], Awaitable[list[str]]] = _no_syllabus_ids,
) -> tuple[Tool[None], ...]:
    """Build Chat's syllabus inspection and proposal tools; neither writes."""

    async def read_folder_syllabus(
        folder_id: Annotated[
            str | None,
            Field(
                description="Sidebar folder ID to inspect. Omit to list all folders and which ones have a syllabus."
            ),
        ] = None,
    ) -> str:
        ledger = await read_ledger()
        paths = folder_paths(ledger.organization)
        if folder_id is None or not folder_id.strip():
            with_syllabus = set(await list_syllabus_folder_ids())
            return json.dumps(
                {
                    "folders": [
                        {
                            "id": folder.id,
                            "name": folder.name,
                            "path": paths.get(folder.id, folder.name),
                            "has_syllabus": folder.id in with_syllabus,
                        }
                        for folder in ledger.organization.folders
                    ]
                },
                ensure_ascii=False,
                indent=2,
            )
        clean_id = folder_id.strip()
        if clean_id not in paths:
            raise ToolFailed(
                f"Unknown folder_id: {clean_id!r}. Call read_folder_syllabus without folder_id to list valid folders."
            )
        syllabus = await read_syllabus(clean_id)
        return json.dumps(
            {
                "folder_id": clean_id,
                "folder_name": paths[clean_id],
                "syllabus": syllabus.model_dump(mode="json") if syllabus else None,
            },
            ensure_ascii=False,
            indent=2,
        )

    async def propose_syllabus(
        folder_id: Annotated[
            str,
            Field(
                min_length=1,
                description="Target sidebar folder ID (from list_sessions_and_folders or read_folder_syllabus).",
            ),
        ],
        title: Annotated[
            str,
            Field(
                min_length=1,
                description="Syllabus title, usually the course or folder name.",
            ),
        ],
        blocks: Annotated[
            list[ProposedSyllabusBlock],
            Field(
                min_length=1,
                description="Ordered syllabus blocks forming an acyclic prerequisite DAG.",
            ),
        ],
        description: Annotated[
            str | None,
            Field(description="Optional short summary of the syllabus."),
        ] = None,
        exam_date: Annotated[
            str | None,
            Field(description="Optional exam or deadline date in YYYY-MM-DD format."),
        ] = None,
        teaching_style: Annotated[
            TeachingStyle | None,
            Field(
                description=(
                    "Optional teaching style: 'first_principles' (default bottom-up understanding) "
                    "or 'problem_first' (exam prep: start from exam problems/formulas, detour only on blockers). "
                    "Omit on updates to keep the current style."
                )
            ),
        ] = None,
    ) -> ToolReturn[str]:
        clean_id = folder_id.strip()
        ledger = await read_ledger()
        paths = folder_paths(ledger.organization)
        if clean_id not in paths:
            raise ToolFailed(
                f"Unknown folder_id: {clean_id!r}. Call read_folder_syllabus without folder_id to list valid folders."
            )
        existing = await read_syllabus(clean_id)
        try:
            proposal = build_syllabus_proposal(
                folder_id=clean_id,
                folder_name=paths[clean_id],
                existing=existing,
                title=title,
                description=description,
                exam_date=exam_date,
                teaching_style=teaching_style,
                blocks=blocks,
            )
        except (ValueError, ValidationError) as error:
            raise ToolFailed(f"No syllabus proposal was created: {error}") from error
        ack = (
            "Syllabus proposal card shown to the learner. Nothing has changed yet: "
            "it is saved only if the learner clicks Apply, preserving status and links "
            "for matching block IDs."
        )
        return ToolReturn(ack, metadata=proposal.model_dump(mode="json"))

    return (
        Tool(
            read_folder_syllabus,
            name=READ_FOLDER_SYLLABUS_TOOL,
            description=READ_FOLDER_SYLLABUS_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
        Tool(
            propose_syllabus,
            name=PROPOSE_SYLLABUS_TOOL,
            description=PROPOSE_SYLLABUS_DESCRIPTION,
            schema_generator=TeachingToolSchema,
        ),
    )
