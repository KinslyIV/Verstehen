"""Checks demo documents from stdin offscreen and prints the results as JSON."""

import asyncio
import json
import socket
import sys

from verstehen.desktop.demo_runner import DesktopDemoRunner, run_with_demo_runner

DEMOS = json.load(sys.stdin)


def through_the_channel(runner: DesktopDemoRunner):
    """The runner the backend sees: the same checks, asked for over the channel."""
    # Imported after Qt, as in the window: Shiboken's import hook breaks a half-loaded pydantic.
    from verstehen.desktop.native_host import NativeHost
    from verstehen.local.channel import Channel
    from verstehen.local.messages import FROM_BACKEND, TO_BACKEND, Request
    from verstehen.local.window_link import WindowLink, Windows

    host = NativeHost(runner, None, None, None, None)  # type: ignore[arg-type]
    window, server = socket.socketpair()

    def received(message) -> None:
        if isinstance(message, Request):
            host.submit(message, channel.send)

    channel = Channel(window, FROM_BACKEND, received, lambda: None)

    def answered(message) -> None:
        link.received(message)

    backend = Channel(server, TO_BACKEND, answered, lambda: None)
    link = WindowLink("window", backend.send)
    windows = Windows()
    windows.attach(link)
    channel.start()
    backend.start()
    return windows.demo_runner


def run(runner: DesktopDemoRunner, demo: dict):
    return runner(
        demo["html"],
        demo["probe"],
        demo.get("sandboxed", False),
        demo.get("screenshot", False),
    )


async def check_all(runner: DesktopDemoRunner) -> dict[str, dict]:
    if "--channel" in sys.argv:
        runner = through_the_channel(runner)  # type: ignore[assignment]
    if "--concurrent" in sys.argv:
        results = await asyncio.gather(*(run(runner, demo) for demo in DEMOS))
        return {
            demo["name"]: result.model_dump()
            for demo, result in zip(DEMOS, results, strict=True)
        }
    results = {}
    for demo in DEMOS:
        result = await run(runner, demo)
        results[demo["name"]] = result.model_dump()
    return results


print(json.dumps(run_with_demo_runner(check_all)))
