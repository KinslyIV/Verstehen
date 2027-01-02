"""Notebooks that Code agents write in a project: the tool, and what the Marimo tab asks for."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic_ai.exceptions import ToolFailed

from .code_store import CodeNotebook, CodeNotebooks, TooManyNotebooks
from .contract import MAX_TITLE_LENGTH, SHOW_NOTEBOOK
from .project_servers import ProjectServer, ProjectServers
from .runtime import MAX_CODE_BYTES
from .service import MarimoService

CHECK_STAGES = ("syntax", "marimo", "layout", "runtime")
TRUST_OFF_FOR_CODE = (
    "Trust local Python execution is off, so no notebook runs. The learner turns it on in "
    "Settings → Plugins → Marimo Visualizer. Call this tool again once it is on."
)
MISSING_PACKAGE = re.compile(r"No module named '([A-Za-z0-9_.-]+)'")


class Rejected(Exception):
    """The notebook failed its check; the text says what the agent should fix."""


@dataclass(frozen=True)
class Shown:
    """A notebook that passed its check and is being served."""

    record: CodeNotebook
    created: bool
    url: str
    warnings: list[str]
    note: str
    environment: str


def read_project_notebook(folder: Path, path: str) -> tuple[str, str]:
    """The project-relative path and source of a `.py` file that really lies inside the project."""
    root = folder.resolve()
    given = Path(path)
    resolved = (given if given.is_absolute() else root / given).resolve()
    try:
        relative = resolved.relative_to(root)
    except ValueError:
        raise ValueError(
            f"{path} is not inside the project folder {root}. "
            "Write the notebook inside the project and pass its path."
        ) from None
    if resolved.suffix != ".py" or not resolved.is_file():
        raise ValueError(f"{relative} is not a Python file in the project.")
    if resolved.stat().st_size > MAX_CODE_BYTES:
        raise ValueError(f"{relative} is larger than {MAX_CODE_BYTES} bytes.")
    try:
        return relative.as_posix(), resolved.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise ValueError(f"{relative} is not UTF-8 text.") from None


def missing_package_help(error: str, environment: str) -> str:
    found = MISSING_PACKAGE.search(error)
    if not found:
        return ""
    package = found[1].split(".")[0]
    if environment == "project":
        return (
            f"\n`{package}` is not installed in the project's environment. Install it there "
            f"like any dependency (for example `uv add {package}`), then call again."
        )
    return (
        f"\n`{package}` is not available: the project has no usable .venv, so notebooks run "
        "in Marimo Visualizer's own environment, which has only its approved packages. "
        "Create the project's .venv with its dependencies, then call again."
    )


class CodeNotebookService:
    """The checks, copies and servers behind the notebook tool and the Marimo tab of Code sessions."""

    def __init__(
        self,
        ctx: Any,
        service: MarimoService,
        notebooks: CodeNotebooks,
        servers: ProjectServers,
    ) -> None:
        self.ctx = ctx
        self.service = service
        self.notebooks = notebooks
        self.servers = servers
        self.file_locks: dict[tuple[str, str], asyncio.Lock] = {}
        self.session_locks: dict[str, asyncio.Lock] = {}
        self.deleted: set[str] = set()

    def tools(self, turn: Any) -> list[Callable[..., Awaitable[str]]]:
        return [self.show_notebook_tool()]

    def show_notebook_tool(self) -> Callable[..., Awaitable[str]]:
        async def marimo_show_notebook(path: str, title: str) -> str:
            """Show a marimo notebook file from this project beside the terminal, after checking
            that it runs. Pass the file's path inside the project and a short title. Call it
            again with the same path to update the notebook; the result names the errors to fix.
            """
            try:
                return await self.show(path, title)
            except (ValueError, RuntimeError, Rejected) as error:
                raise ToolFailed(str(error)) from error

        return marimo_show_notebook

    async def show(self, path: str, title: str) -> str:
        title = title.strip()
        if not title or len(title) > MAX_TITLE_LENGTH:
            raise ValueError(f"title must contain 1–{MAX_TITLE_LENGTH} characters")
        if not self.service.settings.trust_local_python:
            raise ValueError(TRUST_OFF_FOR_CODE)
        call = await self.ctx.code_call()
        folder = Path(call.folder)
        relative, code = read_project_notebook(folder, path)
        shown = await self.check_and_publish(
            call.session_id, folder, relative, title, code
        )
        self.announce(shown, from_agent=True)
        return self.describe(shown)

    def file_lock(self, session_id: str, relative: str) -> asyncio.Lock:
        """One check of a notebook file at a time."""
        return self.file_locks.setdefault((session_id, relative), asyncio.Lock())

    def session_lock(self, session_id: str) -> asyncio.Lock:
        """Saving, serving and deleting a session's notebooks never overlap."""
        return self.session_locks.setdefault(session_id, asyncio.Lock())

    async def check_and_publish(
        self, session_id: str, folder: Path, relative: str, title: str, code: str
    ) -> Shown:
        async with self.file_lock(session_id, relative):
            return await self.check_and_save(session_id, folder, relative, title, code)

    async def check_and_save(
        self, session_id: str, folder: Path, relative: str, title: str, code: str
    ) -> Shown:
        """Check the source, then serve it and keep it as the file's newest copy. A failed check
        or publish changes nothing: the last good copy stays. Hold the file's lock.
        """

        async def work() -> Shown:
            async with self.servers.use(folder) as server:
                result = await server.validate(code, Path(relative).name)
                if not result.get("ok"):
                    raise self.rejection(session_id, relative, title, server, result)
                warnings = [str(item) for item in result.get("warnings") or []]
                async with self.session_lock(session_id):
                    if session_id in self.deleted:
                        raise ValueError("This session was deleted.")
                    record, previous = self.notebooks.stage(
                        session_id, str(folder), relative, title, code, warnings
                    )
                    try:
                        url = await server.publish(
                            record.id, self.notebooks.copy_path(record)
                        )
                    except BaseException:
                        self.notebooks.discard(record)
                        raise
                    self.notebooks.commit(record, previous)
                launch = server.launch
                return Shown(
                    record,
                    previous is None,
                    url,
                    warnings,
                    launch.note,
                    launch.environment,
                )

        try:
            return await self.service.trusted(work)
        except TooManyNotebooks as error:
            raise ValueError(str(error)) from None

    def rejection(
        self,
        session_id: str,
        relative: str,
        title: str,
        server: ProjectServer,
        result: dict[str, Any],
    ) -> Exception:
        stage, error = str(result.get("stage")), str(result.get("error"))
        if stage not in CHECK_STAGES:
            return RuntimeError(f"The notebook server could not check it: {error}")
        previous = self.notebooks.find(session_id, relative)
        kept = (
            f"The last working copy (revision {previous.revision}) is still the one shown."
            if previous
            else "Nothing is shown yet."
        )
        hint = missing_package_help(error, server.launch.environment)
        return Rejected(
            f'"{title}" did not pass its check ({stage}): {error}{hint}\n{kept} '
            f"Fix {relative} and call {SHOW_NOTEBOOK} again with the same path."
        )

    def announce(self, shown: Shown, *, from_agent: bool) -> None:
        """Refresh the tab; what an agent showed, new or updated, is also an arrival."""
        record = shown.record
        self.service.emit("code-notebooks-changed", {"sessionId": record.session_id})
        if from_agent:
            self.service.emit(
                "code-notebook-new",
                {
                    "sessionId": record.session_id,
                    "id": record.id,
                    "title": record.title,
                },
            )

    def describe(self, shown: Shown) -> str:
        record = shown.record
        verb = "Saved" if shown.created else "Updated"
        lines = [
            f'{verb} notebook "{record.title}" ({record.path}, revision {record.revision}); '
            "it ran without errors. The Marimo tab of this session shows it."
        ]
        if shown.environment == "plugin":
            lines.append(shown.note)
        if shown.warnings:
            lines.append("Notes (consider fixing):\n- " + "\n- ".join(shown.warnings))
        if not self.ctx.window_open():
            lines.append(
                f"No Verstehen window is open. This private link shows it in a browser: {shown.url} "
                "Open it soon: with no page or window open, Verstehen stops the server after "
                "about a minute of inactivity, unless it is kept running in the background."
            )
        return "\n".join(lines)

    async def state(self, args: dict[str, Any]) -> dict[str, Any]:
        """What the tab shows: the session's notebooks, whether they may run, and where."""
        session_id = str(args.get("sessionId"))
        records = self.notebooks.list_for(session_id)
        server = self.servers.running(Path(records[0].folder)) if records else None
        return {
            "trusted": self.service.settings.trust_local_python,
            "notebooks": [item.model_dump(by_alias=True) for item in records],
            "serving": server is not None,
            "instance": server.instance if server else None,
            "environment": server.launch.environment if server else None,
            "note": server.launch.note if server else None,
        }

    def record(self, args: dict[str, Any]) -> CodeNotebook:
        record = self.notebooks.get(str(args.get("sessionId")), str(args.get("id")))
        if record is None:
            raise ValueError("This notebook no longer exists.")
        return record

    async def open(self, args: dict[str, Any]) -> dict[str, Any]:
        """Serve the saved copy, starting the project's server if it is not running."""
        record = self.record(args)

        async def work() -> dict[str, Any]:
            async with self.servers.use(Path(record.folder)) as server:
                async with self.session_lock(record.session_id):
                    current = self.record(args)
                    url = await server.publish(
                        current.id, self.notebooks.copy_path(current)
                    )
                return {
                    "url": url,
                    "instance": server.instance,
                    "environment": server.launch.environment,
                    "note": server.launch.note,
                }

        return await self.service.trusted(work)

    async def reload(self, args: dict[str, Any]) -> dict[str, Any]:
        """Reread the project file and check it. On failure the last good copy stays shown."""
        record = self.record(args)
        folder = Path(record.folder)
        async with self.file_lock(record.session_id, record.path):
            try:
                relative, code = read_project_notebook(folder, record.path)
                shown = await self.check_and_save(
                    record.session_id, folder, relative, record.title, code
                )
            except (Rejected, ValueError) as error:
                failed = self.notebooks.fail(record.session_id, record.id, str(error))
            else:
                self.announce(shown, from_agent=False)
                return {
                    "ok": True,
                    "url": shown.url,
                    "notebook": shown.record.model_dump(by_alias=True),
                }
        self.service.emit("code-notebooks-changed", {"sessionId": record.session_id})
        if failed is None:
            raise ValueError("This notebook no longer exists.")
        return {
            "ok": False,
            "error": failed.error,
            "notebook": failed.model_dump(by_alias=True),
        }

    async def delete_session(self, session_id: str) -> None:
        """Remove a deleted session's notebooks and end their links, after work in flight."""
        self.deleted.add(session_id)
        async with self.session_lock(session_id):
            for record in self.notebooks.delete_session(session_id):
                server = self.servers.running(Path(record.folder))
                if server is not None:
                    try:
                        await server.unpublish(record.id)
                    except Exception:
                        pass  # The server may be stopping; its links die with it.

    async def forget_deleted_sessions(self) -> None:
        """Drop the notebooks of sessions deleted while the plugin was off."""
        known = self.notebooks.session_ids()
        if known:
            alive = await self.ctx.existing_sessions(known)
            for session_id in known - alive:
                await self.delete_session(session_id)
        self.notebooks.sweep_orphans()
