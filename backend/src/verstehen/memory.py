import asyncio
import ctypes
import gc
import sys

from verstehen.store.database import Database
from verstehen.teaching.pdf_lock import PDF_LOCK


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


def shrink_pdf_cache() -> None:
    """Evict MuPDF's global cache when PyMuPDF is already loaded, without importing it."""
    pymupdf = sys.modules.get("pymupdf")
    if pymupdf is None:
        return
    with PDF_LOCK:
        pymupdf.TOOLS.store_shrink(100)


def reclaim_pdf_memory() -> None:
    """Release MuPDF's cache, Python cycles, and freed glibc heap pages after PDF work."""
    shrink_pdf_cache()
    gc.collect()
    trim_heap()


async def trim_memory(database: Database, interval: float = 300) -> None:
    """Periodically release Python, SQLite and native caches until the app shuts down."""
    while True:
        await asyncio.sleep(interval)
        await database.shrink_memory()
        await asyncio.to_thread(shrink_pdf_cache)
        gc.collect()
        trim_heap()
