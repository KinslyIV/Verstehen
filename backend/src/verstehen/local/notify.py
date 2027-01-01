"""A desktop notification, for what was asked from outside a terminal or a window."""

import asyncio
import logging
import os

logger = logging.getLogger(__name__)
NOTIFY_SECONDS = 5.0


async def send_notification(body: str) -> None:
    """Show `body` under the app's name; without a session bus it is only logged."""
    logger.warning("%s", body)
    if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
        return
    try:
        from dbus_fast import BusType, Message
        from dbus_fast.aio import MessageBus

        async with asyncio.timeout(NOTIFY_SECONDS):
            bus = await MessageBus(bus_type=BusType.SESSION).connect()
            try:
                await bus.call(
                    Message(
                        destination="org.freedesktop.Notifications",
                        path="/org/freedesktop/Notifications",
                        interface="org.freedesktop.Notifications",
                        member="Notify",
                        signature="susssasa{sv}i",
                        body=[
                            "Verstehen",
                            0,
                            "verstehen",
                            "Verstehen",
                            body,
                            [],
                            {},
                            -1,
                        ],
                    )
                )
            finally:
                bus.disconnect()
    except Exception:
        logger.warning("Could not show a notification", exc_info=True)
