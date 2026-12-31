"""Ends one notebook page's kernel as soon as the page is gone, instead of after the reconnect wait."""

import asyncio
import re

from marimo._session.model import ConnectionState

SESSION_ID = re.compile(r"[\w-]{1,100}")
PAGE_GONE_SECONDS = 3


class Sessions:
    """The session managers marimo made, one per notebook file, collected as they are built."""

    def __init__(self):
        self.managers = []

    def keep(self, app):
        self.managers.append(app.state.session_manager)
        return app

    async def end(self, session_id):
        """Close the session once its page has disconnected; a page still connected keeps it."""
        for _ in range(PAGE_GONE_SECONDS * 20):
            found = [
                (manager, session)
                for manager in self.managers
                if (session := manager.get_session(session_id))
            ]
            if not found:
                return False
            manager, session = found[0]
            if session.connection_state() != ConnectionState.OPEN:
                return manager.close_session(session_id)
            await asyncio.sleep(0.05)
        return False
