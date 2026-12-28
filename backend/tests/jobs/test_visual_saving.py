import asyncio
import threading
from pathlib import Path
from typing import Any

import pytest
from PIL import Image
from pydantic import JsonValue

from backend.tests.jobs.test_jobs import markers, stack, teacher
from backend.tests.jobs.test_pdf_figures import annotation, make_slide_pdf
from verstehen.jobs import runner
from verstehen.jobs.contracts import VisualResult
from verstehen.store.jobs import JobRecord
from verstehen.teaching.pdf_figure import PdfCrop


def maker(**reply: Any) -> dict:
    return {"role": "visualMaker", **reply}


def tool(name: str, **arguments: Any) -> dict:
    return maker(tool_calls=[{"name": name, "arguments": arguments}])


def photo_replies() -> list[dict]:
    return [
        tool("write_svg", svg=annotation(10, 10)),
        tool("render_svg"),
        maker(text="Circled."),
        teacher(text="Done."),
    ]


def pdf_replies() -> list[dict]:
    return [
        tool("crop_page", x=0, y=0, width=800, height=900),
        tool("crop_page", x=800, y=0, width=800, height=900),
        tool("write_svg", svg=annotation(1423, 1600)),
        tool("render_svg"),
        maker(text="Right half."),
        teacher(text="Done."),
    ]


def images_in(data_dir: Path) -> list[Path]:
    return (
        sorted((data_dir / "images").glob("*"))
        if (data_dir / "images").exists()
        else []
    )


def make_photo(path: Path) -> Path:
    Image.new("RGB", (10, 10), "red").save(path)
    return path


async def run_visual(
    s: Any, call_id: str, input: dict[str, JsonValue]
) -> tuple[JobRecord, VisualResult]:
    job = await s.jobs.create(s.session_id, "visual", call_id, input)
    s.runner.start(job.id)
    await s.idle()
    saved = await s.jobs.get(job.id)
    assert saved is not None and saved.result is not None
    return saved, VisualResult.model_validate(saved.result)


def test_a_successful_photo_annotation_saves_exactly_the_annotated_picture(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    photo = make_photo(tmp_path / "photo.png")

    async def scenario():
        async with stack(tmp_path, photo_replies()) as s:
            saved, result = await run_visual(
                s, "v", {"brief": "b", "image": str(photo)}
            )
            assert saved.status == "done" and result.image is not None
            assert result.image.path == str(photo) and result.image.page is None
            [stored] = images_in(tmp_path)
            assert stored.stem == result.image.snapshot_id

    asyncio.run(scenario())


def test_a_failed_photo_job_leaves_no_image_file(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    photo = make_photo(tmp_path / "photo.png")

    async def scenario():
        replies = [maker(text="I cannot find it."), teacher(text="Noted.")]
        async with stack(tmp_path, replies) as s:
            saved, result = await run_visual(
                s, "v", {"brief": "b", "image": str(photo)}
            )
            assert saved.status == "error" and result.svg == ""
            assert images_in(tmp_path) == []

    asyncio.run(scenario())


def test_an_aborted_photo_job_leaves_no_image_file(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    photo = make_photo(tmp_path / "photo.png")

    async def scenario():
        replies = [maker(text="Late.", delay_ms=2000), teacher(text="Aborted.")]
        async with stack(tmp_path, replies) as s:
            job = await s.jobs.create(
                s.session_id, "visual", "v", {"brief": "b", "image": str(photo)}
            )
            s.runner.start(job.id)
            await asyncio.sleep(0.2)
            assert await s.runner.abort(job.id) == "aborted"
            await s.idle()
            assert [m.marker_type for m in markers(await s.entries())] == [
                "subagent-abort"
            ]
            assert images_in(tmp_path) == []

    asyncio.run(scenario())


def test_a_pdf_job_stores_only_the_final_crop_and_records_page_and_crop(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    pdf = make_slide_pdf(tmp_path / "slides.pdf")

    async def scenario():
        async with stack(tmp_path, pdf_replies()) as s:
            saved, result = await run_visual(
                s, "v", {"brief": "b", "pdf": {"path": str(pdf), "page": 1}}
            )
            assert saved.status == "done" and result.image is not None
            assert result.image.path == str(pdf) and result.image.page == 1
            assert result.image.crop == PdfCrop(x=0.5, y=0.0, width=0.5, height=1.0)
            [stored] = images_in(tmp_path)
            assert stored.stem == result.image.snapshot_id

    asyncio.run(scenario())


def test_a_pdf_job_without_a_figure_fails_with_the_makers_notes_and_saves_nothing(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    pdf = make_slide_pdf(tmp_path / "slides.pdf")

    async def scenario():
        replies = [
            tool("crop_page", x=0, y=0, width=800, height=900),
            maker(text="The plot is not on this page."),
            teacher(text="Noted."),
        ]
        async with stack(tmp_path, replies) as s:
            saved, result = await run_visual(
                s, "v", {"brief": "b", "pdf": {"path": str(pdf), "page": 1}}
            )
            assert saved.status == "error"
            assert (result.notes or "").startswith("FAILED: the maker never wrote")
            assert "The plot is not on this page." in (result.notes or "")
            assert images_in(tmp_path) == []

    asyncio.run(scenario())


def test_a_pdf_job_whose_page_vanished_fails_at_job_start_without_calling_the_maker(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    pdf = make_slide_pdf(tmp_path / "slides.pdf")

    async def scenario():
        async with stack(tmp_path, [teacher(text="Noted.")]) as s:
            saved, result = await run_visual(
                s, "v", {"brief": "b", "pdf": {"path": str(pdf), "page": 9}}
            )
            assert saved.status == "error"
            assert "has 2 pages; page 9 does not exist" in (result.notes or "")
            assert images_in(tmp_path) == []

    asyncio.run(scenario())


@pytest.mark.parametrize("kind", ["photo", "pdf"])
def test_a_job_that_is_no_longer_running_saves_nothing_even_if_the_maker_finished(
    tmp_path: Path, monkeypatch, kind: str
):
    monkeypatch.setenv("HOME", str(tmp_path))
    source = (
        make_photo(tmp_path / "photo.png")
        if kind == "photo"
        else make_slide_pdf(tmp_path / "slides.pdf")
    )
    input: dict[str, JsonValue] = (
        {"brief": "b", "image": str(source)}
        if kind == "photo"
        else {"brief": "b", "pdf": {"path": str(source), "page": 1}}
    )

    async def scenario():
        replies = photo_replies() if kind == "photo" else pdf_replies()
        async with stack(tmp_path, replies) as s:
            job = await s.jobs.create(s.session_id, "visual", "v", input)

            finish = s.runner.finish

            async def supersede(*arguments: Any) -> None:
                assert job.owner_device_id
                current = await s.jobs.get(job.id)
                assert current
                assert await s.jobs.advance_attempt(
                    current, job.owner_device_id, "replacement"
                )
                await finish(*arguments)

            monkeypatch.setattr(s.runner, "finish", supersede)
            s.runner.start(job.id)
            await s.idle()
            assert images_in(tmp_path) == []

    asyncio.run(scenario())


def visual_input(tmp_path: Path, kind: str) -> dict[str, JsonValue]:
    if kind == "photo":
        return {"brief": "b", "image": str(make_photo(tmp_path / "photo.png"))}
    pdf = make_slide_pdf(tmp_path / "slides.pdf")
    return {"brief": "b", "pdf": {"path": str(pdf), "page": 1}}


def replies_for(kind: str) -> list[dict]:
    return photo_replies() if kind == "photo" else pdf_replies()


@pytest.mark.parametrize("kind", ["photo", "pdf"])
def test_an_abort_during_the_image_write_waits_and_then_finds_the_job_done(
    tmp_path: Path, monkeypatch, kind: str
):
    monkeypatch.setenv("HOME", str(tmp_path))
    input = visual_input(tmp_path, kind)
    writing, release = threading.Event(), threading.Event()
    real_save = runner.save_attachment

    def paused_save(*arguments: Any) -> Any:
        writing.set()
        release.wait(timeout=10)
        return real_save(*arguments)

    monkeypatch.setattr(runner, "save_attachment", paused_save)

    async def scenario():
        async with stack(tmp_path, replies_for(kind)) as s:
            job = await s.jobs.create(s.session_id, "visual", "v", input)
            s.runner.start(job.id)
            while not writing.is_set():
                await asyncio.sleep(0.01)
            aborting = asyncio.ensure_future(s.runner.abort(job.id))
            await asyncio.sleep(0.1)
            assert not aborting.done()
            release.set()
            assert await aborting == "not_running"
            while s.runner.is_live(job.id):
                await asyncio.sleep(0.01)
            await s.idle()
            saved = await s.jobs.get(job.id)
            assert saved is not None and saved.status == "done"
            result = VisualResult.model_validate(saved.result)
            assert result.image is not None
            [stored] = images_in(tmp_path)
            assert stored.stem == result.image.snapshot_id

    asyncio.run(scenario())


@pytest.mark.parametrize("kind", ["photo", "pdf"])
def test_an_abort_before_the_result_is_published_writes_no_image(
    tmp_path: Path, monkeypatch, kind: str
):
    monkeypatch.setenv("HOME", str(tmp_path))
    input = visual_input(tmp_path, kind)
    saves: list[int] = []
    real_save = runner.save_attachment

    def counting_save(*arguments: Any) -> Any:
        saves.append(1)
        return real_save(*arguments)

    monkeypatch.setattr(runner, "save_attachment", counting_save)

    async def scenario():
        async with stack(tmp_path, replies_for(kind)) as s:
            finishing, go = asyncio.Event(), asyncio.Event()
            real_finish = s.runner.finish

            async def held_finish(*arguments: Any) -> None:
                finishing.set()
                await go.wait()
                await real_finish(*arguments)

            monkeypatch.setattr(s.runner, "finish", held_finish)
            job = await s.jobs.create(s.session_id, "visual", "v", input)
            s.runner.start(job.id)
            await finishing.wait()
            assert await s.runner.abort(job.id) == "aborted"
            go.set()
            while s.runner.is_live(job.id):
                await asyncio.sleep(0.01)
            await s.idle()
            aborted = await s.jobs.get(job.id)
            assert aborted is not None and aborted.status == "error"
            assert aborted.result is None
            assert saves == [] and images_in(tmp_path) == []

    asyncio.run(scenario())


def test_an_aborted_job_never_deletes_a_picture_with_the_same_bytes_already_saved(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    input = visual_input(tmp_path, "photo")

    async def scenario():
        replies = photo_replies()[:3] * 2 + [teacher(text="Done.")] * 3
        async with stack(tmp_path, replies) as s:
            saved, result = await run_visual(s, "a", input)
            assert saved.status == "done" and result.image is not None
            [stored] = images_in(tmp_path)
            finishing, go = asyncio.Event(), asyncio.Event()
            real_finish = s.runner.finish

            async def held_finish(*arguments: Any) -> None:
                finishing.set()
                await go.wait()
                await real_finish(*arguments)

            monkeypatch.setattr(s.runner, "finish", held_finish)
            second = await s.jobs.create(s.session_id, "visual", "b", input)
            s.runner.start(second.id)
            await finishing.wait()
            assert await s.runner.abort(second.id) == "aborted"
            go.set()
            while s.runner.is_live(second.id):
                await asyncio.sleep(0.01)
            await s.idle()
            assert images_in(tmp_path) == [stored]

    asyncio.run(scenario())


def test_a_cancel_during_the_done_commit_keeps_the_picture_the_saved_result_references(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    photo = make_photo(tmp_path / "photo.png")

    async def scenario():
        async with stack(tmp_path, photo_replies()) as s:
            committing, release = asyncio.Event(), asyncio.Event()
            real_update = s.jobs.update

            async def slow_update(job_id: str, patch: Any, **options: Any) -> bool:
                if patch.status == "done":
                    committing.set()
                    await release.wait()
                return await real_update(job_id, patch, **options)

            monkeypatch.setattr(s.jobs, "update", slow_update)
            job = await s.jobs.create(
                s.session_id, "visual", "v", {"brief": "b", "image": str(photo)}
            )
            s.runner.start(job.id)
            await committing.wait()
            s.runner.live[job.id].cancel()
            await asyncio.sleep(0.1)
            assert s.runner.is_live(job.id)
            release.set()
            while s.runner.is_live(job.id):
                await asyncio.sleep(0.01)
            saved = await s.jobs.get(job.id)
            assert saved is not None and saved.status == "done"
            result = VisualResult.model_validate(saved.result)
            assert result.image is not None
            [stored] = images_in(tmp_path)
            assert stored.stem == result.image.snapshot_id

    asyncio.run(scenario())
