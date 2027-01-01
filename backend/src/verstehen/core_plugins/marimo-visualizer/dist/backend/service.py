"""Settings, trust and library maintenance for one activation, and the frontend's calls."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

from .contract import (
    KEPT_REVISIONS,
    PluginSettings,
    package_list,
    positive,
    session_id,
    visualizer_id,
)
from .instructions import CODE_INSTRUCTIONS, agent_instructions
from .runtime import Runtime
from .store import Store

TRUST_OFF = (
    "Local Python is off. Enable trusted local execution in Marimo Visualizer settings."
)
NOT_APPROVED = "Package not approved. Review it and add its name in settings first."
NOT_STOPPED = (
    "Turn off local Python and wait for shutdown before notebook maintenance. "
    "After an unclean stop, restart the computer."
)
MAINTENANCE_FAILED = (
    "Preferences saved, but runtime maintenance failed. Check the pending batch in "
    "settings and retry Discard staged packages before restarting."
)

if TYPE_CHECKING:
    from .code_notebooks import CodeNotebookService
    from .project_servers import ProjectServers

Emit = Callable[[str, Any], None]


def fields(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected an object")
    return value


class MarimoService:
    """Owns the settings and the trust they grant: nothing runs Python without going through it."""

    def __init__(self, store: Store, runtime: Runtime, emit: Emit):
        self.store = store
        self.runtime = runtime
        self.emit = emit
        self.settings: PluginSettings = store.load_settings()
        self.revoked = asyncio.Event()
        self.maintenance = asyncio.Lock()
        self.suspend_verified = not self.settings.trust_local_python
        self.projects: "ProjectServers | None" = None
        self.code: "CodeNotebookService | None" = None

    def values(self) -> dict[str, Any]:
        return self.settings.model_dump(mode="json", by_alias=True)

    def instructions(self) -> str:
        return agent_instructions(self.settings)

    def code_instructions(self) -> str:
        return CODE_INSTRUCTIONS

    def require_trust(self) -> None:
        if not self.settings.trust_local_python:
            raise ValueError(TRUST_OFF)

    async def trusted[Result](
        self, operation: Callable[[], Awaitable[Result]]
    ) -> Result:
        """Run `operation` only while local Python is trusted; revoking trust cancels it."""
        self.require_trust()
        revoked = self.revoked

        async def run() -> Result:
            if revoked.is_set():
                raise ValueError(TRUST_OFF)
            return await operation()

        running = asyncio.create_task(run())
        watching = asyncio.create_task(revoked.wait())
        try:
            await asyncio.wait({running, watching}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            running.cancel()
            watching.cancel()
            await asyncio.gather(running, watching, return_exceptions=True)
        if revoked.is_set():
            raise ValueError(TRUST_OFF)
        return running.result()

    def approved(self, packages: list[str]) -> list[str]:
        if not self.settings.permits(packages):
            raise ValueError(NOT_APPROVED)
        return packages

    async def install(self, packages: list[str]) -> dict[str, Any]:
        return await self.trusted(
            lambda: self.runtime.install_packages(
                self.approved(packages), self.values()
            )
        )

    async def request(self, data: object) -> Any:
        """The one function the frontend calls, as `request({op, input})`."""
        call = fields(data)
        operation, value = call.get("op"), call.get("input")
        match operation:
            case "get-state":
                return {
                    "settings": self.values(),
                    "runtime": self.runtime.status,
                    "visualizers": [
                        record.model_dump(by_alias=True)
                        for record in self.store.list_visualizers()
                    ],
                }
            case "get-source":
                return self.source(fields(value))
            case "delete-visualizer":
                return self.delete(fields(value))
            case "prune-revisions":
                self.require_stopped()
                return self.store.prune_revisions(KEPT_REVISIONS)
            case "ensure-ready":
                self.require_trust()
                return await self.runtime.ensure_ready(self.values())
            case "restart":
                return await self.restart()
            case "update-settings":
                return await self.update_settings(fields(value).get("patch"))
            case "install-packages":
                return await self.install(package_list(fields(value).get("packages")))
            case "discard-staged-packages":
                return await self.runtime.discard_staged_packages()
            case "end-session":
                await self.runtime.end_session(session_id(fields(value).get("session")))
            case "code-state":
                return await self.code_service.state(fields(value))
            case "code-open":
                return await self.code_service.open(fields(value))
            case "code-reload":
                return await self.code_service.reload(fields(value))
            case _:
                raise ValueError(f"Unknown operation: {operation}")

    @property
    def code_service(self) -> "CodeNotebookService":
        if self.code is None:
            raise ValueError("Code notebooks are not available")
        return self.code

    def source(self, args: dict[str, Any]) -> dict[str, Any]:
        """The head record with its code, or one revision's code when one is named."""
        key = visualizer_id(args.get("id"))
        revision = args.get("expectedRevision")
        if revision is not None:
            return self.store.read_revision(key, positive(revision, "expectedRevision"))
        record = self.store.get_visualizer(key)
        return record.model_dump(by_alias=True) | {
            "code": self.store.read_code(record.file)
        }

    def require_stopped(self) -> None:
        if (
            self.settings.trust_local_python
            or not self.suspend_verified
            or not self.runtime.safe_to_release
        ):
            raise ValueError(NOT_STOPPED)

    def delete(self, args: dict[str, Any]) -> dict[str, Any]:
        self.require_stopped()
        key = visualizer_id(args.get("id"))
        revision = positive(args.get("expectedRevision"), "expectedRevision")
        errors = self.store.delete_visualizer(key, revision)
        self.emit("visualizer-deleted", {"id": key})
        return {"id": key, "errors": errors}

    async def restart(self) -> dict[str, Any]:
        self.require_trust()
        # Waits for a settings change in progress, without holding up later ones.
        async with self.maintenance:
            self.require_trust()
            self.approved(self.runtime.status.get("pendingPackages") or [])
        return await self.runtime.restart(self.values())

    async def update_settings(self, patch: object) -> dict[str, Any]:
        """Save the patch; revoking trust stops all Python before anyone is told."""
        async with self.maintenance:
            before = self.settings
            self.settings = self.store.save_settings(patch)
            trust = self.settings.trust_local_python
            if trust != before.trust_local_python:
                self.suspend_verified = False
                if not trust:
                    self.revoked.set()
                    self.revoked = asyncio.Event()
            try:
                if not trust and self.projects is not None:
                    await self.projects.stop_all()
                if not trust and not self.suspend_verified:
                    await self.runtime.suspend()
                    self.suspend_verified = True
                try:
                    await self.runtime.update_settings(self.values())
                except Exception as error:
                    raise RuntimeError(MAINTENANCE_FAILED) from error
            finally:
                self.emit("settings-changed", self.values())
            return self.values()
