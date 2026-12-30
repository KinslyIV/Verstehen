"""Harness only: stream the scripted model's text in small chunks, as a real model does.
The builds' fake model sends any reply in three pieces. Applied to every build alike."""

import asyncio
import functools
import importlib.abc
import importlib.util
import os
import sys

TARGET = "pydantic_ai.models.function"
CHUNK = int(os.environ.get("NORMAL_USE_CHUNK", "16"))
DELAY = int(os.environ.get("NORMAL_USE_DELAY_MS", "25")) / 1000


def rechunked(stream_function):
    @functools.wraps(stream_function)
    async def stream(messages, info):
        async for item in stream_function(messages, info):
            if not isinstance(item, str):
                yield item
                continue
            for start in range(0, len(item), CHUNK):
                await asyncio.sleep(DELAY)
                yield item[start : start + CHUNK]

    return stream


def patch(module):
    original = module.FunctionModel.__init__

    def init(self, *args, **kwargs):
        if kwargs.get("stream_function"):
            kwargs["stream_function"] = rechunked(kwargs["stream_function"])
        original(self, *args, **kwargs)

    module.FunctionModel.__init__ = init


class Finder(importlib.abc.MetaPathFinder):
    """Patches the module when the app first imports it, so no process imports it early."""

    def find_spec(self, name, path, target=None):
        if name != TARGET:
            return None
        sys.meta_path.remove(self)
        spec = importlib.util.find_spec(name)
        execute = spec.loader.exec_module

        def exec_module(module):
            execute(module)
            patch(module)

        spec.loader.exec_module = exec_module
        return spec


sys.meta_path.insert(0, Finder())
