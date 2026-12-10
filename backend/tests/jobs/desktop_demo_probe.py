"""Checks demo documents from stdin offscreen and prints the results as JSON."""

import asyncio
import json
import sys

from verstehen.desktop.demo_runner import DesktopDemoRunner, run_with_demo_runner

DEMOS = json.load(sys.stdin)


async def check_all(runner: DesktopDemoRunner) -> dict[str, dict]:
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
