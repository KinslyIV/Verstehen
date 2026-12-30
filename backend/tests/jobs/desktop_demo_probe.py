"""Checks demo documents from stdin offscreen and prints the results as JSON."""

import asyncio
import json
import socket
import sys

from verstehen.desktop.demo_runner import DesktopDemoRunner, run_with_demo_runner

DEMOS = json.load(sys.stdin)


def through_the_channel(runner: DesktopDemoRunner):
    """The runner the server process sees: the same checks, asked for over the channel."""
    # Imported after Qt, as in the window: Shiboken's import hook breaks a half-loaded pydantic.
    from verstehen.desktop.channel import Channel
    from verstehen.desktop.messages import TO_WINDOW, Request
    from verstehen.desktop.native_host import NativeHost
    from verstehen.desktop.window_link import WindowLink

    host = NativeHost(runner, None, None, None)  # type: ignore[arg-type]
    window, server = socket.socketpair()

    def received(message) -> None:
        if isinstance(message, Request):
            host.submit(message, channel.send)

    channel = Channel(window, TO_WINDOW, received, lambda: None)
    return WindowLink(server).demo_runner


async def check_all(runner: DesktopDemoRunner) -> dict[str, dict]:
    if "--channel" in sys.argv:
        runner = through_the_channel(runner)  # type: ignore[assignment]
    if "--concurrent" in sys.argv:
        results = await asyncio.gather(
            *(runner(demo["html"], demo["probe"]) for demo in DEMOS)
        )
        return {
            demo["name"]: result.model_dump()
            for demo, result in zip(DEMOS, results, strict=True)
        }
    results = {}
    for demo in DEMOS:
        result = await runner(demo["html"], demo["probe"])
        results[demo["name"]] = result.model_dump()
    return results


print(json.dumps(run_with_demo_runner(check_all)))
