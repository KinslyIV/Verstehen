import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal
from weakref import WeakValueDictionary

from verstehen.config import DEMO_LINK_PATH
from verstehen.jobs.workers.headless import (
    DemoRunResult,
    demo_frame_document,
    failure_sections,
    failure_summary,
)
from verstehen.session.events import Notification, Notifications, ShownDemo
from verstehen.store.code_demos import CodeDemo, CodeDemosStore, TooManyDemos
from verstehen.teaching.chat.demo_tool import DemoRefused

logger = logging.getLogger(__name__)

MAX_DEMO_BYTES = 2 * 1024 * 1024
MAX_TITLE_LENGTH = 120
MAX_DEMOS_PER_SESSION = 50

DemoState = Literal["checked", "unchecked", "rejected"]
# Runs a demo document in a sandboxed frame in a window's engine; raises when none can.
DemoCheck = Callable[[str], Awaitable[DemoRunResult | None]]


def demo_state(demo: CodeDemo) -> DemoState:
    if demo.draft is None:
        return "checked"
    return "unchecked" if demo.draft_error is None else "rejected"


def too_many_demos() -> str:
    return (
        f"This session already has {MAX_DEMOS_PER_SESSION} demos; "
        "update one of them instead of adding another."
    )


def edited(source: str, before: str, after: str) -> str:
    """`source` with the one place that reads `before` replaced by `after`."""
    count = source.count(before)
    if count == 0:
        raise DemoRefused(
            "`before` is not in the demo. It must match the latest copy exactly, "
            "whitespace included; send the complete `html` instead if unsure."
        )
    if count > 1:
        raise DemoRefused(
            f"`before` matches {count} places. Add surrounding text so it matches exactly once."
        )
    return source.replace(before, after, 1)


class CodeDemoService:
    """Saves the demos Code agents show, checks them, and hands the learner's tab and the
    browser link what passed. Demos stay on this device and are deleted with their session.
    """

    def __init__(
        self,
        store: CodeDemosStore,
        notifications: Notifications,
        check: DemoCheck,
        link_base: Callable[[], str | None],
        project_session: Callable[[Path], Awaitable[str]],
    ) -> None:
        self.store = store
        self.notifications = notifications
        self.check = check
        self.link_base = link_base
        self.project_session = project_session
        self._locks: WeakValueDictionary[tuple[str, str], asyncio.Lock] = (
            WeakValueDictionary()
        )
        self._closed = False
        self._rechecking: asyncio.Task[None] | None = None
        self._recheck_again = False

    async def close(self) -> None:
        """Stop rechecking waiting demos."""
        self._closed = True
        if self._rechecking is not None:
            self._rechecking.cancel()
            await asyncio.gather(self._rechecking, return_exceptions=True)

    def link(self, demo: CodeDemo) -> str | None:
        base = self.link_base()
        return None if base is None else f"{base}{DEMO_LINK_PATH}/{demo.link_token}"

    async def show_for_agent(
        self,
        pane_session_id: str | None,
        cwd: str | None,
        title: str,
        html: str | None,
        before: str | None,
        after: str | None,
    ) -> str:
        """An embedded pane's demo goes to its own session; an external agent's, to its project's."""
        session_id = pane_session_id
        if session_id is None:
            if cwd is None or not Path(cwd).is_absolute() or not Path(cwd).is_dir():
                raise DemoRefused(
                    "Pass `cwd`: the absolute path of the project directory you are working in."
                )
            session_id = await self.project_session(Path(cwd))
            self.notifications.publish(
                Notification(type="chats-changed", session_id=session_id)
            )
        return await self.show(session_id, title, html, before, after)

    async def show(
        self,
        session_id: str,
        title: str,
        html: str | None,
        before: str | None,
        after: str | None,
    ) -> str:
        """Save and check the agent's demo; the answer tells the agent what happened."""
        title = title.strip()
        if not title or len(title) > MAX_TITLE_LENGTH:
            raise DemoRefused(f"`title` must be 1 to {MAX_TITLE_LENGTH} characters.")
        async with self._lock(session_id, title):
            demo = await self.store.by_title(session_id, title)
            document = await self._document(session_id, demo, html, before, after)
            checked = await self._run_check(document)
            previous = demo.html if demo else None
            if checked is None:
                saved = await self._save(
                    session_id, title, html=previous, draft=document, draft_error=None
                )
            elif checked.ok:
                saved = await self._save(
                    session_id, title, html=document, draft=None, draft_error=None
                )
            else:
                saved = await self._save(
                    session_id,
                    title,
                    html=previous,
                    draft=document,
                    draft_error=failure_summary(checked),
                )
        self._announce(saved, passed=checked is not None and checked.ok)
        if checked is None:
            self.start_pending_checks()
            return self._unchecked_answer(saved)
        if not checked.ok:
            return self._rejected_answer(saved, checked)
        return (
            f'Showing "{title}" in the learner\'s Demos tab. It passed its check; '
            "to change it, call show_demo again with the same title."
        )

    async def list(self, session_id: str) -> list[CodeDemo]:
        return await self.store.list(session_id)

    def start_pending_checks(self) -> None:
        """Check every unchecked demo in the background; call it when a check may now be possible."""
        if self._closed:
            return
        self._recheck_again = True
        if self._rechecking is None or self._rechecking.done():
            self._rechecking = asyncio.get_running_loop().create_task(self._recheck())

    async def _recheck(self) -> None:
        """Sweep again only when asked again meanwhile, so a failing engine never makes a busy loop."""
        while self._recheck_again and not self._closed:
            self._recheck_again = False
            try:
                await self.check_all_pending()
            except Exception:
                logger.exception("Checking the waiting demos failed")

    async def check_all_pending(self) -> None:
        """Check each unchecked demo, stopping at the first that no engine can run yet."""
        for demo in await self.store.unchecked():
            if not await self._check_pending(demo.session_id, demo.id):
                return

    async def _check_pending(self, session_id: str, demo_id: str) -> bool:
        """Run the check an unchecked demo waits for; False when no engine could."""
        demo = await self.store.get(session_id, demo_id)
        if demo is None:
            return True
        async with self._lock(session_id, demo.title):
            demo = await self.store.get(session_id, demo_id)
            if demo is None or demo_state(demo) != "unchecked":
                return True
            assert demo.draft is not None
            checked = await self._run_check(demo.draft)
            if checked is None:
                return False
            settled = await self.store.settle(
                demo.id,
                html=demo.draft if checked.ok else demo.html,
                draft=None if checked.ok else demo.draft,
                draft_error=None if checked.ok else failure_summary(checked),
            )
        if settled is not None:
            self._announce(settled, passed=checked.ok)
        return True

    def _announce(self, demo: CodeDemo, *, passed: bool) -> None:
        """Only a demo that passed names itself, so a failed one never reaches a message."""
        self.notifications.publish(
            Notification(
                type="code-demos-changed",
                session_id=demo.session_id,
                demo=ShownDemo(id=demo.id, title=demo.title) if passed else None,
            )
        )

    async def _document(
        self,
        session_id: str,
        demo: CodeDemo | None,
        html: str | None,
        before: str | None,
        after: str | None,
    ) -> str:
        if html is not None and (before is not None or after is not None):
            raise DemoRefused("Send either `html` or `before` and `after`, not both.")
        if html is None:
            if before is None or after is None:
                raise DemoRefused(
                    "Send the complete `html`, or `before` and `after` to edit the demo."
                )
            if demo is None:
                raise DemoRefused(
                    "There is no demo with this title yet. Send the complete `html` first."
                )
            html = edited(demo.source, before, after)
        elif not html.strip():
            raise DemoRefused("`html` is empty.")
        if len(html.encode()) > MAX_DEMO_BYTES:
            raise DemoRefused(
                f"The demo is over {MAX_DEMO_BYTES // (1024 * 1024)} MiB; make it smaller."
            )
        if demo is None and await self.store.count(session_id) >= MAX_DEMOS_PER_SESSION:
            raise DemoRefused(too_many_demos())
        return html

    async def _save(
        self,
        session_id: str,
        title: str,
        *,
        html: str | None,
        draft: str | None,
        draft_error: str | None,
    ) -> CodeDemo:
        try:
            saved = await self.store.save(
                session_id,
                title,
                html=html,
                draft=draft,
                draft_error=draft_error,
                limit=MAX_DEMOS_PER_SESSION,
            )
        except TooManyDemos:
            raise DemoRefused(too_many_demos()) from None
        if saved is None:
            raise DemoRefused("This Code session no longer exists.")
        return saved

    async def _run_check(self, html: str) -> DemoRunResult | None:
        """The check's result, or None when no window can run it."""
        try:
            return await self.check(demo_frame_document(html))
        except Exception as error:
            logger.info("A demo could not be checked: %s", error)
            return None

    def _lock(self, session_id: str, title: str) -> asyncio.Lock:
        lock = self._locks.get((session_id, title))
        if lock is None:
            lock = self._locks[(session_id, title)] = asyncio.Lock()
        return lock

    def _unchecked_answer(self, demo: CodeDemo) -> str:
        link = self.link(demo)
        opening = (
            f"Open {link} in a browser to see it. "
            if link
            else "The learner can open it from the Demos tab once it is checked. "
        )
        return (
            f'Saved "{demo.title}" without a check: no Verstehen window is open to run it. '
            f"{opening}It is checked when a window opens; "
            "until then it has not been run, so say so rather than claiming it works."
        )

    def _rejected_answer(self, demo: CodeDemo, checked: DemoRunResult) -> str:
        kept = (
            "The last working copy is still the one shown."
            if demo.html is not None
            else "Nothing is shown yet."
        )
        return "\n".join(
            [
                f'The demo "{demo.title}" did not pass its check. {kept}',
                *failure_sections(checked),
                "Your draft is kept: call show_demo again with the same title and `before` and "
                "`after` (one exact edit of the draft), or send the complete `html`.",
            ]
        )
