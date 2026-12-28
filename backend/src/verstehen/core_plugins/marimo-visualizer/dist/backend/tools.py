"""The teacher's and practice tutor's marimo tools, each scoped to the chat of its turn."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from weakref import WeakValueDictionary

from pydantic_ai import Tool
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.tools import ToolReturn

from .contract import (
    INSTALL_PACKAGE,
    MAX_SUMMARY_LENGTH,
    MAX_TITLE_LENGTH,
    READ,
    UPDATE,
    VISUALIZE,
    WIDGET_HELP,
    package_key,
    package_list,
    positive,
    visualizer_id,
)
from .edits import apply_exact_edit, line_window, without_helpers
from .instructions import failure_help, widget_help
from .runtime import MAX_CODE_BYTES, MAX_PACKAGES_PER_CALL
from .service import MarimoService
from .store import Draft, VisualizerRecord

MAX_DRAFTS = 16
MAX_DRAFT_BYTES = 512 * 1024
SIZE_ERROR = f"Expected 1–{MAX_CODE_BYTES} bytes of Python code"


def object_schema(
    properties: dict[str, Any], required: tuple[str, ...] = ()
) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    return schema | {"required": list(required)} if required else schema


TITLE = {"type": "string", "minLength": 1, "maxLength": MAX_TITLE_LENGTH}
SUMMARY = {"type": "string", "minLength": 1, "maxLength": MAX_SUMMARY_LENGTH}
CODE = {
    "type": "string",
    "description": 'Plain Python cells split by "# %%", or a complete marimo notebook.',
}
PACKAGES = {
    "type": "array",
    "items": {"type": "string"},
    "maxItems": MAX_PACKAGES_PER_CALL,
    "minItems": 1,
}
ID = {"type": "string"}
REVISION = {"type": "integer", "minimum": 1}
EDIT = object_schema(
    {"before": {"type": "string", "minLength": 1}, "after": {"type": "string"}},
    ("before", "after"),
)


@dataclass
class FailedDraft:
    """A source that failed validation, kept so the model can send a small fix."""

    title: str
    summary: str
    packages: list[str] | None
    code: str
    base: tuple[str, int] | None
    size: int


class Drafts:
    """The last failed source of each chat, least recently used first and bounded."""

    def __init__(self) -> None:
        self.by_chat: dict[str, FailedDraft] = {}

    def use(self, chat: str) -> FailedDraft:
        draft = self.by_chat.pop(chat, None)
        if draft is None:
            raise ValueError(
                "There is no failed draft in this chat. Create or read a visualizer first."
            )
        self.by_chat[chat] = draft
        return draft

    def forget(self, chat: str) -> None:
        self.by_chat.pop(chat, None)

    def keep(self, chat: str, draft: FailedDraft) -> None:
        self.by_chat[chat] = draft
        while (
            len(self.by_chat) > MAX_DRAFTS
            or sum(item.size for item in self.by_chat.values()) > MAX_DRAFT_BYTES
        ):
            self.forget(next(iter(self.by_chat)))


def required_text(value: object, field: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"{field} must contain 1–{limit} characters")
    return value.strip()


def refusing(
    function: Callable[[dict[str, Any]], Awaitable[ToolReturn[str]]],
) -> Callable[..., Awaitable[ToolReturn[str]]]:
    """A bad request or a runtime refusal is a failed result to act on, not a plugin fault."""

    async def execute(**args: Any) -> ToolReturn[str]:
        given = {name: value for name, value in args.items() if value is not None}
        try:
            return await function(given)
        except (ValueError, RuntimeError) as error:
            raise ToolFailed(str(error)) from error

    return execute


def compact_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


class VisualizerTools:
    """Builds each turn's tools over the activation's service and its failed drafts."""

    def __init__(self, service: MarimoService):
        self.service = service
        self.drafts = Drafts()
        self.saves = WeakValueDictionary[str, asyncio.Lock]()

    def owned(self, key: object, chat: str) -> VisualizerRecord:
        wanted = visualizer_id(key)
        for record in self.service.store.list_visualizers():
            if record.id == wanted and record.session_id == chat:
                return record
        raise ValueError("Visualizer not found in this chat")

    async def save(
        self, args: dict[str, Any], chat: str, update: bool
    ) -> ToolReturn[str]:
        """A chat has one failed draft, so only one call can repair or replace it at a time."""
        async with self.saves.setdefault(chat, asyncio.Lock()):
            return await self.save_revision(args, chat, update)

    async def save_revision(
        self, args: dict[str, Any], chat: str, update: bool
    ) -> ToolReturn[str]:
        """Normalize, install and validate the source, then commit it as a new revision."""
        service, store = self.service, self.service.store
        failed = None
        if update and args.get("visualizerId") == "draft":
            failed = self.drafts.use(chat)
            args = self.resume(failed, args)
        previous = None
        if update and (failed is None or failed.base):
            previous = self.owned(args.get("visualizerId"), chat)
            expected = positive(args.get("expectedRevision"), "expectedRevision")
            if previous.revision != expected:
                raise ValueError("Stale revision. Read the latest revision and retry.")
        title = required_text(
            args.get("title", previous and previous.title), "title", MAX_TITLE_LENGTH
        )
        summary = required_text(
            args.get("summary", previous and previous.summary),
            "summary",
            MAX_SUMMARY_LENGTH,
        )
        if "edit" in args and (previous is None or "code" in args):
            raise ValueError("Use either edit or code, not both")
        raw = args.get("code")
        if previous and "edit" in args:
            source = store.read_revision(previous.id, previous.revision)["code"]
            raw = apply_exact_edit(str(source), args["edit"])
        if not isinstance(raw, str) or not raw.strip():
            raise ValueError(SIZE_ERROR)
        if len(raw.encode()) > MAX_CODE_BYTES:
            raise ValueError(SIZE_ERROR)
        if "packages" in args and not isinstance(args["packages"], list):
            raise ValueError("Expected a package list")
        packages = service.approved(
            package_list(args.get("packages", previous.packages if previous else []))
        )
        code = await service.trusted(
            lambda: service.runtime.normalize(raw, service.values())
        )
        if not code.strip() or len(code.encode()) > MAX_CODE_BYTES:
            raise ValueError(SIZE_ERROR)
        if packages:
            await self.activate_packages(packages)
        validation = await service.trusted(
            lambda: service.runtime.validate(code, service.values())
        )
        self.drafts.forget(chat)
        if not validation["ok"]:
            base = (previous.id, previous.revision) if previous else None
            texts = [chat, title, summary, previous.id if previous else "", *packages]
            self.drafts.keep(
                chat,
                FailedDraft(
                    title,
                    summary,
                    packages if "packages" in args else None,
                    raw,
                    base,
                    len(raw.encode()) + sum(len(text.encode()) for text in texts),
                ),
            )
            return self.rejected(validation, raw)
        draft = Draft(title=title, summary=summary, code=code, packages=packages)
        if previous:
            record = store.update_visualizer(previous.id, draft, previous.revision)
        else:
            record = store.create_visualizer(draft, chat)
        topic = "visualizer-updated" if previous else "visualizer-created"
        service.emit(topic, record.model_dump(by_alias=True))
        return self.saved(record, validation, chat, update)

    def resume(self, failed: FailedDraft, args: dict[str, Any]) -> dict[str, Any]:
        """The arguments of a fix to the failed draft, filled in from what it was."""
        if "edit" in args and "code" in args:
            raise ValueError("Use either edit or code, not both")
        key, revision = failed.base or (None, None)
        code = (
            apply_exact_edit(failed.code, args["edit"])
            if "edit" in args
            else args.get("code")
        )
        resumed = {
            "title": args.get("title", failed.title),
            "summary": args.get("summary", failed.summary),
            "packages": args.get("packages", failed.packages),
            "code": code,
            "visualizerId": key,
            "expectedRevision": revision,
        }
        return {name: value for name, value in resumed.items() if value is not None}

    async def activate_packages(self, packages: list[str]) -> None:
        status = await self.service.install(packages)
        active = {package_key(name) for name in status["installedPackages"]}
        if any(package_key(name) not in active for name in packages):
            raise ValueError(
                "Package not active. Check staged packages, restart explicitly in "
                "settings, then retry."
            )

    def rejected(self, validation: dict[str, Any], source: str) -> ToolReturn[str]:
        stage, error = validation.get("stage"), validation.get("error")
        hint = failure_help(error or "", source)
        return ToolReturn(
            f"Validation failed ({stage}): {error}\n"
            f'Fix it with {UPDATE}: visualizerId "draft" and one edit {{before, after}}. '
            f"The draft is kept, so don't resend the lesson.{hint}",
            metadata={"stage": stage, "error": error},
        )

    def saved(
        self,
        record: VisualizerRecord,
        validation: dict[str, Any],
        chat: str,
        update: bool,
    ) -> ToolReturn[str]:
        warnings = validation.get("warnings") or []
        sliders = validation.get("sliders")
        moved = (
            f", {sliders} slider{'' if sliders == 1 else 's'} moved end to end"
            if sliders
            else ""
        )
        message = (
            f"{'Updated' if update else 'Created'} “{record.title}” "
            f"(ID {record.id}, revision {record.revision})."
            f"\nVerified: it runs, layout rules pass{moved}."
        )
        if not update:
            message += (
                "\nIt is on screen now. Name one control to move, ask what will change, "
                "then let the learner try it."
            )
        if warnings:
            listed = "\n- ".join(warnings)
            message += f"\nQuality checks (consider fixing via {UPDATE}):\n- {listed}"
        details = {
            "visualizerId": record.id,
            "revision": record.revision,
            "title": record.title,
            "summary": record.summary,
            "file": record.file,
            "routeSlug": record.route_slug,
            "packages": record.packages,
            "sessionId": chat,
            "validationMs": validation.get("durationMs"),
            "warnings": warnings,
        }
        return ToolReturn(message, metadata=details)

    async def read(self, args: dict[str, Any], chat: str) -> ToolReturn[str]:
        store = self.service.store
        current = self.owned(args.get("visualizerId"), chat)
        if "revision" in args:
            revision = positive(args["revision"], "revision")
            record = dict(store.read_revision(current.id, revision))
        else:
            record = current.model_dump(by_alias=True)
            record["code"] = store.read_code(current.file)
        code = str(record.pop("code"))
        start, count = args.get("startLine"), args.get("lineCount")
        if start is None and count is None:
            return ToolReturn(
                f"{compact_json(record)}\n{without_helpers(code)}", metadata=record
            )
        selection, window = line_window(code, start, count)
        details = record | dict(window)
        return ToolReturn(f"{compact_json(details)}\n{selection}", metadata=details)

    async def help(self, args: dict[str, Any]) -> ToolReturn[str]:
        widgets = args.get("widgets")
        if widgets is not None and (
            not isinstance(widgets, list)
            or not all(isinstance(name, str) for name in widgets)
        ):
            raise ValueError("Expected a list of widget names")
        return ToolReturn(widget_help(widgets), metadata={})

    async def install(self, args: dict[str, Any]) -> ToolReturn[str]:
        packages = package_list(args.get("packages"))
        if not packages:
            raise ValueError("Expected a package list")
        status = await self.service.install(packages)
        installed = status["installedPackages"]
        pending = status.get("pendingPackages") or []
        staged = "; staged changes require a restart in settings" if pending else ""
        return ToolReturn(
            f"Active packages: {', '.join(installed)}{staged}",
            metadata={"installedPackages": installed, "pendingPackages": pending},
        )

    def create(self, turn: Any) -> list[Tool[None]]:
        chat = turn.session_id
        demo = ", in place of `demo`" if self.service.settings.prefer_over_demo else ""

        def tool(
            function: Callable[[dict[str, Any]], Awaitable[ToolReturn[str]]],
            name: str,
            description: str,
            schema: dict[str, Any],
        ) -> Tool[None]:
            return Tool.from_schema(refusing(function), name, description, schema)

        return [
            tool(
                lambda args: self.save(args, chat, update=False),
                VISUALIZE,
                f"Show an interactive lesson in this chat{demo}. Use it when the concept is "
                "DYNAMIC: something to sweep, step, sample or simulate. Not async: it is "
                "tested and on screen when the call returns.",
                object_schema(
                    {
                        "title": TITLE,
                        "summary": SUMMARY,
                        "code": CODE,
                        "packages": PACKAGES,
                    },
                    ("title", "summary", "code"),
                ),
            ),
            tool(
                lambda args: self.save(args, chat, update=True),
                UPDATE,
                "Change a saved lesson with one unique literal {before,after} edit, or code. "
                'Give expectedRevision, except when visualizerId is "draft" (the last failed '
                "attempt).",
                object_schema(
                    {
                        "visualizerId": ID,
                        "expectedRevision": REVISION,
                        "edit": EDIT,
                        "code": CODE,
                        "title": TITLE,
                        "summary": SUMMARY,
                        "packages": PACKAGES,
                    },
                    ("visualizerId",),
                ),
            ),
            tool(
                lambda args: self.read(args, chat),
                READ,
                "Read source in this chat, optionally by revision or line window.",
                object_schema(
                    {
                        "visualizerId": ID,
                        "revision": REVISION,
                        "startLine": REVISION,
                        "lineCount": REVISION | {"maximum": 200},
                    },
                    ("visualizerId",),
                ),
            ),
            tool(
                self.help,
                WIDGET_HELP,
                "Verified usage for named widgets, helpers, plotting and layout. "
                "Omit names for an index.",
                object_schema(
                    {"widgets": {"type": "array", "items": {"type": "string"}}}
                ),
            ),
            tool(
                self.install,
                INSTALL_PACKAGE,
                "Stage approved Python distributions. A settings restart may be required.",
                object_schema({"packages": PACKAGES}, ("packages",)),
            ),
        ]
