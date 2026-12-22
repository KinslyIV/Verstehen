import asyncio
from unittest.mock import Mock

import pytest

from verstehen import memory
from verstehen.app import create_app
from verstehen.config import Settings
from verstehen.store.database import open_database


def test_periodic_trim_releases_sqlite_python_and_native_memory(tmp_path, monkeypatch):
    collected = Mock()
    trimmed = Mock()
    shrunk_pdf = Mock()
    monkeypatch.setattr(memory.gc, "collect", collected)
    monkeypatch.setattr(memory, "trim_heap", trimmed)
    monkeypatch.setattr(memory, "shrink_pdf_cache", shrunk_pdf)

    async def run():
        async with open_database(tmp_path / "test.db") as database:
            async with database.transaction() as connection:
                await connection.execute("CREATE TABLE example (value TEXT)")
                await connection.execute("INSERT INTO example VALUES ('kept')")
            calls = []
            async with database.read() as connection:
                await connection.set_trace_callback(calls.append)
            task = asyncio.create_task(memory.trim_memory(database, interval=0.001))
            try:
                async with asyncio.timeout(5):
                    while not trimmed.called:
                        await asyncio.sleep(0.001)
            finally:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            assert "PRAGMA shrink_memory" in calls
            assert shrunk_pdf.called
            assert collected.called
            async with database.read() as connection:
                async with connection.execute("SELECT value FROM example") as cursor:
                    assert await cursor.fetchall() == [("kept",)]

    asyncio.run(run())


def test_pdf_cache_shrink_only_runs_when_pymupdf_is_already_loaded(monkeypatch):
    monkeypatch.delitem(memory.sys.modules, "pymupdf", raising=False)
    memory.shrink_pdf_cache()
    assert "pymupdf" not in memory.sys.modules

    shrink = Mock()
    fake_pymupdf = Mock(TOOLS=Mock(store_shrink=shrink))
    monkeypatch.setitem(memory.sys.modules, "pymupdf", fake_pymupdf)
    memory.shrink_pdf_cache()
    shrink.assert_called_once_with(100)


def test_reclaim_pdf_memory_shrinks_cache_collects_and_trims(monkeypatch):
    events: list[str] = []
    monkeypatch.setattr(memory, "shrink_pdf_cache", lambda: events.append("pdf"))
    monkeypatch.setattr(memory.gc, "collect", lambda: events.append("gc"))
    monkeypatch.setattr(memory, "trim_heap", lambda: events.append("trim"))
    memory.reclaim_pdf_memory()
    assert events == ["pdf", "gc", "trim"]


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_native_trim_is_optional_and_linux_only(monkeypatch, platform):
    monkeypatch.setattr(memory.sys, "platform", platform)
    trim = Mock()
    loader = Mock(return_value=Mock(malloc_trim=trim))
    monkeypatch.setattr(memory.ctypes, "CDLL", loader)
    memory.trim_heap()
    assert trim.call_args_list == ([((0,), {})] if platform == "linux" else [])
    for error in (OSError, AttributeError):
        loader.side_effect = error
        memory.trim_heap()


def test_application_cancels_memory_task_before_database_closes(tmp_path, monkeypatch):
    from verstehen import app as app_module

    started = asyncio.Event()
    stopped = []

    async def trim(database):
        started.set()
        try:
            await asyncio.Future()
        finally:
            await database.check_health()
            stopped.append(True)

    monkeypatch.setattr(app_module, "trim_memory", trim)
    app = create_app(Settings(tmp_path))

    async def run():
        async with app.router.lifespan_context(app):
            await asyncio.wait_for(started.wait(), 5)
        assert stopped == [True]

    asyncio.run(run())
