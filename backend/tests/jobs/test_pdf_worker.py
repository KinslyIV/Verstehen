import asyncio
import os
import select
import signal
import subprocess
import sys
import time
from threading import Event

import pymupdf
import pytest

from verstehen.jobs.workers.pdf_ops import pdf_extract, pdf_info, pdf_render, pdf_search
from verstehen.pdf import client, operations
from verstehen.pdf.client import PdfWorker
from verstehen.pdf.figure import render_crop
from verstehen.teaching.images import normalize_image
from verstehen.teaching.pdf_figure import PdfCrop, render_figure


@pytest.fixture
def worker():
    instance = PdfWorker()
    try:
        yield instance
    finally:
        instance.close()


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / "example.pdf"
    with pymupdf.open() as document:
        page = document.new_page(width=400, height=300)
        page.insert_text((50, 30), "Example heading")
        page.insert_text((50, 80), "A searchable line")
        page.draw_rect(pymupdf.Rect(100, 100, 180, 190), color=(0, 0, 1))
        document.save(path)
    return path


def test_reader_returns_the_same_text_matches_and_png_as_in_process(pdf):
    data = pdf.read_bytes()
    assert pdf_info(pdf) == {"path": str(pdf), **operations.pdf_info(data)}
    assert pdf_extract(pdf, "all") == operations.pdf_extract(data, "all")
    assert pdf_search(pdf, "SEARCHABLE", 1, True) == operations.pdf_search(
        data, operations.compile_query("SEARCHABLE", True), 1
    )
    assert pdf_render(pdf, "1") == operations.pdf_render(data, "1")


def test_figure_crop_matches_in_process_and_uses_the_captured_bytes(pdf):
    data = pdf.read_bytes()
    crop = PdfCrop(x=0.2, y=0.25, width=0.5, height=0.6)
    expected = render_crop(data, pdf, 1, (crop.x, crop.y, crop.width, crop.height))
    pdf.write_bytes(b"the file was replaced")
    image = render_figure(data, pdf, 1, crop)
    assert (image.data, image.extension, image.width, image.height) == normalize_image(
        expected
    )


def test_document_errors_keep_their_types_and_messages(worker, pdf):
    with pytest.raises(RuntimeError, match="Failed to open stream"):
        worker.call("probe", b"broken")
    with pymupdf.open() as document:
        document.new_page()
        data = document.tobytes(
            encryption=getattr(pymupdf, "PDF_ENCRYPT_AES_256"), user_pw="secret"
        )
    with pytest.raises(ValueError, match="^PDF is password protected$"):
        worker.call("probe", data)
    with pytest.raises(ValueError, match=r"has 1 page; page 2 does not exist$"):
        worker.call("check_page", pdf.read_bytes(), pdf, 2)


def stopped_child(worker, data):
    worker.call("probe", data)
    process = worker.child.process
    os.kill(process.pid, signal.SIGSTOP)
    return process


def watch_request(monkeypatch):
    transmitting = Event()
    dump = client.pickle.dump

    def observe(*args, **kwargs):
        transmitting.set()
        return dump(*args, **kwargs)

    monkeypatch.setattr(client.pickle, "dump", observe)
    return transmitting


def test_worker_crash_fails_the_current_call_and_the_next_call_works(
    worker, pdf, monkeypatch
):
    async def run():
        data = pdf.read_bytes()
        process = stopped_child(worker, data)
        transmitting = watch_request(monkeypatch)
        task = asyncio.create_task(worker.run(worker.call, "probe", data))
        assert await asyncio.to_thread(transmitting.wait, 5)
        process.kill()
        with pytest.raises(
            ChildProcessError, match="PDF worker exited during the operation"
        ):
            await task
        await worker.run(worker.call, "probe", data)
        assert worker.child.process.pid != process.pid

    asyncio.run(run())


def test_cancelling_a_pdf_call_reaps_its_child_and_the_next_call_works(
    worker, pdf, monkeypatch
):
    async def run():
        data = pdf.read_bytes()
        process = stopped_child(worker, data)
        transmitting = watch_request(monkeypatch)
        task = asyncio.create_task(worker.run(worker.call, "probe", data))
        assert await asyncio.to_thread(transmitting.wait, 5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 5)
        assert process.returncode == -signal.SIGKILL
        await worker.run(worker.call, "probe", data)

    asyncio.run(run())


def test_timed_out_call_reaps_its_child_and_the_next_call_works(
    worker, pdf, monkeypatch
):
    async def run():
        data = pdf.read_bytes()
        process = stopped_child(worker, data)
        transmitting = watch_request(monkeypatch)
        task = asyncio.create_task(worker.run(worker.call, "probe", data))
        assert await asyncio.to_thread(transmitting.wait, 5)
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(task, 0.05)
        assert process.returncode == -signal.SIGKILL
        await worker.run(worker.call, "probe", data)

    asyncio.run(run())


def test_interrupting_a_stuck_pdf_call_lets_the_app_close(worker, pdf, monkeypatch):
    async def run():
        data = pdf.read_bytes()
        process = stopped_child(worker, data)
        transmitting = watch_request(monkeypatch)
        task = asyncio.create_task(worker.run(worker.call, "probe", data))
        assert await asyncio.to_thread(transmitting.wait, 5)
        worker.interrupt()
        with pytest.raises(ChildProcessError):
            await asyncio.wait_for(task, 5)
        assert process.returncode == -signal.SIGKILL

    asyncio.run(run())


def test_child_is_reused_and_reaped_after_idle(pdf):
    worker = PdfWorker(idle_seconds=0.2)
    try:
        data = pdf.read_bytes()
        worker.call("probe", data)
        assert worker.child is not None
        process = worker.child.process
        worker.call("probe", data)
        assert worker.child is not None
        assert worker.child.process is process
        deadline = time.monotonic() + 5
        while process.returncode is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert process.returncode is not None
        worker.call("probe", data)
        assert worker.child is not None
        assert worker.child.process is not process
    finally:
        worker.close()


@pytest.mark.skipif(sys.platform != "linux", reason="Linux parent-death signal")
def test_worker_exits_when_its_parent_is_killed(pdf):
    code = """
import signal
import sys
from verstehen.pdf.client import pdf_worker

with open(sys.argv[1], "rb") as file:
    pdf_worker.call("probe", file.read())
print(pdf_worker.child.process.pid, flush=True)
signal.pause()
"""
    with subprocess.Popen(
        [sys.executable, "-c", code, str(pdf)], stdout=subprocess.PIPE
    ) as parent:
        try:
            assert parent.stdout is not None
            assert select.select([parent.stdout], [], [], 5)[0]
            pid = int(parent.stdout.readline())
            with os.fdopen(os.pidfd_open(pid), "rb") as child_fd:
                # A stopped child cannot read EOF on its socket.
                os.kill(pid, signal.SIGSTOP)
                parent.kill()
                parent.wait(timeout=5)
                assert select.select([child_fd], [], [], 5)[0]
        finally:
            parent.kill()
