from collections.abc import Awaitable, Callable
from pathlib import Path

from pydantic_ai.exceptions import ToolFailed

from verstehen.plugins.context import CodeCall
from verstehen.session.events import Notification, Notifications
from verstehen.store.code_sessions import CodeSession


class CodeCallRefused(ToolFailed):
    """A Code agent's call cannot be placed in a Code session; the message says what the agent should change."""


def project_folder(cwd: str | None) -> Path:
    if cwd is None or not Path(cwd).is_absolute() or not Path(cwd).is_dir():
        raise CodeCallRefused(
            "Pass `cwd`: the absolute path of the project directory you are working in."
        )
    return Path(cwd)


class CodeCallResolver:
    """Finds the Code session a tool call belongs to, for `show_demo` and plugin tools alike.
    A pane's own session wins; an external agent's `cwd` goes through the project grouping.
    """

    def __init__(
        self,
        project_session: Callable[[Path], Awaitable[str]],
        read_code_session: Callable[[str], Awaitable[CodeSession | None]],
        notifications: Notifications,
    ) -> None:
        self.project_session = project_session
        self.read_code_session = read_code_session
        self.notifications = notifications

    async def resolve(self, pane_session_id: str | None, cwd: str | None) -> CodeCall:
        session_id = pane_session_id
        if session_id is None:
            session_id = await self.project_session(project_folder(cwd))
            self.notifications.publish(
                Notification(type="chats-changed", session_id=session_id)
            )
        session = await self.read_code_session(session_id)
        if session is None:
            raise CodeCallRefused("This Code session no longer exists.")
        return CodeCall(session_id, session.folder)
