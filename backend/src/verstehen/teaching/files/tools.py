import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated

from pydantic import Field
from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.tools import ToolReturn

from verstehen.store.session_files import SessionFilesStore
from verstehen.store.sessions import Session
from verstehen.store.settings import SettingsStore
from verstehen.teaching.files.access import SourceAccess, session_source_access
from verstehen.teaching.files.read import read_source
from verstehen.teaching.files.search import find_sources, grep_sources, list_sources
from verstehen.teaching.tool_schema import TeachingToolSchema

READ_DESCRIPTION = "Read the contents of a file. Supports text files and images (jpg, png, gif, webp, bmp). Images are sent as attachments. For text files, output is truncated to 2000 lines or 50.0KB (whichever is hit first). Use offset/limit for large files. When you need the full file, continue with offset until complete. File access settings and protected-location denials apply; use ls without a path to discover allowed folders when restricted."
LS_DESCRIPTION = "List directory contents, or list the allowed folder paths when restriction is enabled and no path is supplied. Inspect a listed folder by supplying its path. Returns entries sorted alphabetically, with '/' suffix for directories. Includes dotfiles. Output is truncated to 500 entries or 50.0KB (whichever is hit first)."
FIND_DESCRIPTION = "Search for files by glob pattern. Returns paths relative to an explicit search directory, or absolute paths when searching the allowed folders by default. Use ls without a path to discover allowed roots. Ignores node_modules, .git, and Library directories, and skips known sensitive locations (including agent transcripts, credential stores and browser profiles), plus .env/.env.* files. Output is truncated to 1000 total results or 50.0KB (whichever is hit first)."
GREP_DESCRIPTION = "Search file contents for a pattern. Returns matching lines with file paths and line numbers; default searches of allowed folders use absolute paths. Use ls without a path to discover allowed roots. Ignores node_modules, .git, and Library directories, and skips known sensitive locations (e.g. ~/.ssh, ~/.aws, ~/.claude, browser profiles and LearnHarness credential stores), plus .env/.env.* files. Output is truncated to 100 matches or 50.0KB (whichever is hit first). Long lines are truncated to 500 chars."
LIST_ATTACHED_FILES_DESCRIPTION = "List the local folders and files attached to this session, directly or through its sidebar folder and that folder's parents. Returns JSON with each path, its kind (folder or file) and whether it is attached to the session or a folder. Attachments can change during a session, so call this before reading or searching attached material."
LIST_ANY_ATTACHED_FILES_DESCRIPTION = f"{LIST_ATTACHED_FILES_DESCRIPTION} Pass session_id to list another session's attachments; this lists paths only and grants no extra file access."


def file_tools(
    settings_store: SettingsStore,
    data_dir: Path,
    *,
    accepts_images: bool,
    session_files_store: SessionFilesStore | None = None,
    session_id: str | None = None,
    allow_other_sessions: bool = False,
    read_session_by_id: Callable[[str], Awaitable[Session | None]] | None = None,
) -> tuple[Tool[None], ...]:
    current_session_id = session_id

    async def attached_files(target: str | None) -> str:
        items = (
            await session_files_store.attached_items(target, include_portable=True)
            if session_files_store and target
            else []
        )
        files = [item.model_dump(mode="json", exclude_none=True) for item in items]
        return json.dumps({"session_id": target, "files": files})

    async def list_attached_files() -> str:
        return await attached_files(current_session_id)

    async def list_any_attached_files(
        session_id: Annotated[
            str | None,
            Field(description="Session to inspect. Default: the current session."),
        ] = None,
    ) -> str:
        target = (session_id or "").strip()
        if not target:
            return await attached_files(current_session_id)
        assert read_session_by_id is not None
        if await read_session_by_id(target) is None:
            raise ToolFailed(
                f"Unknown session_id: {target!r}. Use list_sessions_and_folders to find "
                "session ids, or omit session_id for the current session."
            )
        return await attached_files(target)

    async def run[Result](
        tool: str, operation: Callable[[SourceAccess], Result]
    ) -> Result:
        try:
            access = await session_source_access(
                settings_store, session_files_store, session_id, data_dir
            )

            def execute() -> Result:
                return operation(access)

            return await asyncio.wait_for(asyncio.to_thread(execute), timeout=30)
        except TimeoutError as error:
            raise ToolFailed(
                f'Tool "{tool}" timed out after 30s — the result was discarded'
            ) from error
        except (OSError, ValueError) as error:
            raise ToolFailed(str(error)) from error

    async def read(
        path: Annotated[
            str,
            Field(
                min_length=1,
                description="Path to the file to read (relative or absolute)",
            ),
        ],
        offset: Annotated[
            int,
            Field(
                ge=1,
                strict=True,
                description="Line number to start reading from (1-indexed)",
            ),
        ] = 1,
        limit: Annotated[
            int, Field(ge=1, strict=True, description="Maximum number of lines to read")
        ] = 0,
    ) -> ToolReturn[str]:
        return await run(
            "read",
            lambda access: read_source(
                access.resolve(path), offset, limit or None, data_dir, accepts_images
            ),
        )

    async def ls(
        path: Annotated[
            str,
            Field(
                description="Directory to list. Default: home when unrestricted, the allowed folder paths when restricted. Explicit relative paths are home-relative."
            ),
        ] = "",
        limit: Annotated[
            int | None,
            Field(
                ge=1,
                strict=True,
                description="Maximum number of entries to return (default: 500)",
            ),
        ] = None,
    ) -> ToolReturn[str]:
        text = await run("ls", lambda access: list_sources(access, path, limit or 500))
        return ToolReturn(text, metadata=text)

    async def find(
        pattern: Annotated[
            str,
            Field(
                min_length=1,
                description="Glob pattern, e.g. '*.ts', '**/*.json', or 'src/**/*.spec.ts'; matched relative to each search root",
            ),
        ],
        path: Annotated[
            str,
            Field(
                description="Directory to search. Default: home when unrestricted, all allowed folders when restricted. Explicit relative paths are home-relative."
            ),
        ] = "",
        limit: Annotated[
            int | None,
            Field(
                ge=1,
                strict=True,
                description="Maximum total results across all roots (default: 1000)",
            ),
        ] = None,
    ) -> ToolReturn[str]:
        text = await run(
            "find", lambda access: find_sources(access, path, pattern, limit or 1000)
        )
        return ToolReturn(text, metadata=text)

    async def grep(
        pattern: Annotated[
            str,
            Field(min_length=1, description="Search pattern (regex or literal string)"),
        ],
        path: Annotated[
            str,
            Field(
                description="Directory or file to search. Default: home when unrestricted, all allowed folders when restricted. Explicit relative paths are home-relative."
            ),
        ] = "",
        glob: Annotated[
            str,
            Field(
                description="Filter files by glob pattern, e.g. '*.ts' or '**/*.spec.ts'"
            ),
        ] = "",
        ignore_case: Annotated[
            bool,
            Field(
                strict=True,
                alias="ignoreCase",
                description="Case-insensitive search (default: false)",
            ),
        ] = False,
        literal: Annotated[
            bool,
            Field(
                strict=True,
                description="Treat pattern as literal string instead of regex (default: false)",
            ),
        ] = False,
        context: Annotated[
            int,
            Field(
                ge=0,
                strict=True,
                description="Number of lines to show before and after each match (default: 0)",
            ),
        ] = 0,
        limit: Annotated[
            int,
            Field(
                ge=1,
                strict=True,
                description="Maximum number of matches to return (default: 100)",
            ),
        ] = 100,
    ) -> ToolReturn[str]:
        text = await run(
            "grep",
            lambda access: grep_sources(
                access, path, pattern, glob, ignore_case, literal, context, limit
            ),
        )
        return ToolReturn(text, metadata=text)

    list_attached = Tool(
        list_any_attached_files if allow_other_sessions else list_attached_files,
        name="list_attached_files",
        description=LIST_ANY_ATTACHED_FILES_DESCRIPTION
        if allow_other_sessions
        else LIST_ATTACHED_FILES_DESCRIPTION,
        schema_generator=TeachingToolSchema,
    )

    return (
        Tool(read, description=READ_DESCRIPTION, schema_generator=TeachingToolSchema),
        Tool(ls, description=LS_DESCRIPTION, schema_generator=TeachingToolSchema),
        Tool(find, description=FIND_DESCRIPTION, schema_generator=TeachingToolSchema),
        Tool(grep, description=GREP_DESCRIPTION, schema_generator=TeachingToolSchema),
        list_attached,
    )
