"""Checks demo documents from stdin offscreen and prints the results as JSON."""

import asyncio
import json
import socket
import sys

from verstehen.desktop.demo_runner import DesktopDemoRunner, run_with_demo_runner
from verstehen.desktop.split.host import ShellHost
from verstehen.desktop.split.link import ShellLink

DEMOS = json.load(sys.stdin)


def through_the_channel(runner: DesktopDemoRunner):
    """The runner the split backend sees: the same checks, asked for over the channel."""
    shell, backend = socket.socketpair()
    ShellHost(runner, None, None, None).connect(shell)  # type: ignore[arg-type]
    return ShellLink(backend).demo_runner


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
