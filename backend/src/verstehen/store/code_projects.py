import asyncio
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from aiosqlite import Connection

from verstehen.store.code_sessions import CodeSessionsStore
from verstehen.store.external_conversations import ConversationKey
from verstehen.store.sessions import SessionsStore


@dataclass(frozen=True)
class CodeProject:
    kind: Literal["git", "folder"]
    path: Path
    folder: Path


@dataclass(frozen=True)
class ProjectCandidates:
    folders: list[tuple[str, str]]
    matching_session: str | None


def resolve_code_project(cwd: Path) -> CodeProject:
    folder = cwd.expanduser().resolve()
    if not folder.is_dir():
        raise ValueError(f"Working folder does not exist: {cwd}")
    try:
        result = subprocess.run(
            [
                "git",
                "-C",
                str(folder),
                "rev-parse",
                "--path-format=absolute",
                "--git-common-dir",
                "--show-toplevel",
            ],
            capture_output=True,
            env={
                key: value
                for key, value in os.environ.items()
                if not key.startswith("GIT_")
            },
            timeout=5,
            check=True,
        )
    except OSError, subprocess.SubprocessError:
        return CodeProject("folder", folder, folder)

    git_dir, root = os.fsdecode(result.stdout).removesuffix("\n").split("\n", 1)
    common_dir = Path(git_dir).resolve()
    project_folder = (
        common_dir.parent if common_dir.name == ".git" else Path(root).resolve()
    )
    return CodeProject("git", common_dir, project_folder)


async def project_candidates(
    project: CodeProject,
    key: ConversationKey,
    code_sessions_store: CodeSessionsStore,
) -> ProjectCandidates | None:
    async with code_sessions_store.database.read() as connection:
        if await code_sessions_store.project_id(
            connection, project.kind, str(project.path)
        ):
            return None
        folders = await code_sessions_store.local_folders(
            connection, key.agent, key.conversation_id
        )
    match = await asyncio.to_thread(find_matching_session, project, folders)
    return ProjectCandidates(folders, match)


async def find_project_session(
    project: CodeProject, code_sessions_store: CodeSessionsStore
) -> str | None:
    """The session the project is bound to, or would join when first bound. Writes nothing."""
    async with code_sessions_store.database.read() as connection:
        if session_id := await code_sessions_store.project_session(
            connection, project.kind, str(project.path)
        ):
            return session_id
        folders = await code_sessions_store.local_folders(connection, "", "")
    return await asyncio.to_thread(find_matching_session, project, folders)


async def bind_code_project(
    connection: Connection,
    project: CodeProject,
    key: ConversationKey,
    candidates: ProjectCandidates | None,
    sessions_store: SessionsStore,
    code_sessions_store: CodeSessionsStore,
) -> int | None:
    path = str(project.path)
    if project_id := await code_sessions_store.project_id(
        connection, project.kind, path
    ):
        return project_id

    if (
        candidates is None
        or candidates.folders
        != await code_sessions_store.local_folders(
            connection, key.agent, key.conversation_id
        )
    ):
        return None
    session_id = candidates.matching_session
    if session_id is None:
        session = sessions_store.new_session(
            project.folder.name or str(project.folder), kind="code"
        )
        await sessions_store.insert(connection, session)
        await code_sessions_store.create(connection, session.id, str(project.folder))
        session_id = session.id

    return await code_sessions_store.bind_project(
        connection, project.kind, path, session_id
    )


def find_matching_session(
    project: CodeProject, folders: list[tuple[str, str]]
) -> str | None:
    for session_id, folder in folders:
        try:
            candidate = resolve_code_project(Path(folder))
        except OSError, RuntimeError, ValueError:
            continue
        if (candidate.kind, candidate.path) == (project.kind, project.path):
            return session_id
    return None
