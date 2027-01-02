import asyncio
import ctypes
import gc
import sys

from verstehen.store.database import Database


def trim_heap() -> None:
    """Return freed glibc heap pages on Linux; other allocators need no action here."""
    if sys.platform == "linux":
        try:
            trim = ctypes.CDLL("libc.so.6").malloc_trim
        except OSError, AttributeError:
            return
        trim.argtypes = [ctypes.c_size_t]
        trim.restype = ctypes.c_int
        trim(0)


def reclaim_pdf_memory() -> None:
    """Release Python cycles and freed glibc heap pages after PDF work."""
    gc.collect()
    trim_heap()


async def release_memory(database: Database) -> None:
    """Release Python, SQLite and native caches now."""
    await database.shrink_memory()
    gc.collect()
    trim_heap()


async def trim_memory(database: Database, interval: float = 300) -> None:
    """Release memory periodically until the app shuts down."""
    while True:
        await asyncio.sleep(interval)
        await release_memory(database)
