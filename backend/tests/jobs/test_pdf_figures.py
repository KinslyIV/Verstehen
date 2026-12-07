import asyncio
import io
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pymupdf
import pytest
from PIL import Image
from pydantic_ai import BinaryContent
from pydantic_ai.exceptions import ToolFailed
from pydantic_ai.messages import ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo

from backend.tests.jobs.test_jobs import stack
from backend.tests.jobs.test_workers import call, scripted
from verstehen.jobs.contracts import PdfPage, VisualInput
from verstehen.jobs.workers.pdf_figure import PdfFigureSource
from verstehen.jobs.workers.visual import (
    CROP_DESCRIPTION,
    IMAGE_INSTRUCTIONS,
    PDF_INSTRUCTIONS,
    run_visual_maker,
)
from verstehen.store.settings import FileAccessSettings, ToolSettings
from verstehen.teaching import pdf_figure
from verstehen.teaching.files.access import SourceAccess, regular_file
from verstehen.teaching.job_tools import FigurePdf, JobDispatcher, job_tools
from verstehen.teaching.pdf_figure import (
    MAX_PDF_FIGURE_BYTES,
    PdfCrop,
    check_pdf_page,
    crop_fraction,
    read_pdf_bytes,
)


def make_slide_pdf(path: Path, *, rotate: int = 0) -> Path:
    """Page 1: an 800×450 slide, left half red, right half blue. Page 2: blank."""
    with pymupdf.open() as document:
        page = document.new_page(width=800, height=450)
        page.draw_rect(pymupdf.Rect(0, 0, 400, 450), color=None, fill=(1, 0, 0))
        page.draw_rect(pymupdf.Rect(400, 0, 800, 450), color=None, fill=(0, 0, 1))
        page.set_rotation(rotate)
        document.new_page(width=200, height=200)
        document.save(path)
    return path


def access_for(tmp_path: Path) -> SourceAccess:
    return SourceAccess(FileAccessSettings(), tmp_path / "data", tmp_path)


def load_source(tmp_path: Path, page: int = 1, **options: Any) -> PdfFigureSource:
    path = make_slide_pdf(tmp_path / "slides.pdf", **options)
    return asyncio.run(PdfFigureSource.load(str(path), page, access_for(tmp_path)))


def annotation(width: int, height: int) -> str:
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">'
        f'<image href="learner-image" width="{width}" height="{height}"/>'
        '<circle cx="20" cy="20" r="10" fill="none" stroke="red"/></svg>'
    )


class Seen:
    """What the maker saw in each request: tool results and the image messages after them."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []

    def __call__(self, messages: list, info: AgentInfo) -> None:
        last = messages[-1]
        assert isinstance(last, ModelRequest)
        self.requests.append(
            {
                "tools": {info_tool.name for info_tool in info.function_tools},
                "system": next(
                    str(part.content)
                    for part in messages[0].parts
                    if part.part_kind == "system-prompt"
                ),
                "returns": [
                    part.content
                    for part in last.parts
                    if isinstance(part, ToolReturnPart)
                ],
                "looks": [
                    [item for item in part.content if isinstance(item, str)]
                    for part in last.parts
                    if isinstance(part, UserPromptPart)
                    and not isinstance(part.content, str)
                ],
                "images": sum(
                    isinstance(item, BinaryContent)
                    for part in last.parts
                    if isinstance(part, UserPromptPart)
                    and not isinstance(part.content, str)
                    for item in part.content
                ),
            }
        )


def pixel(image_bytes: bytes, x: int, y: int) -> tuple[int, ...]:
    with Image.open(io.BytesIO(image_bytes)) as image:
        return image.convert("RGB").getpixel((x, y))  # pyrefly: ignore


def test_page_image_long_side_is_1600_and_small_pages_stop_at_300_dpi(tmp_path: Path):
    source = load_source(tmp_path)
    assert (source.page_image.width, source.page_image.height) == (1600, 900)
    assert source.page_image.page == 1 and source.page_image.crop is None
    small = asyncio.run(
        PdfFigureSource.load(str(tmp_path / "slides.pdf"), 2, access_for(tmp_path))
    )
    assert (small.page_image.width, small.page_image.height) == (834, 834)


def test_crop_fractions_clamp_to_the_page_and_round_to_four_decimals():
    assert crop_fraction(-50, -10, 900, 2000, 1600, 900) == PdfCrop(
        x=0.0, y=0.0, width=0.5312, height=1.0
    )
    assert crop_fraction(100, 100, 333, 111, 1600, 900) == PdfCrop(
        x=0.0625, y=0.1111, width=0.2081, height=0.1233
    )
    with pytest.raises(ValueError, match="x, y, width and height must be numbers"):
        crop_fraction(float("nan"), 0, 100, 100, 1600, 900)
    with pytest.raises(
        ValueError, match="the crop must cover at least 16×16 px of the 1600×900 page"
    ):
        crop_fraction(1590, 10, 100, 100, 1600, 900)


def test_crop_page_shows_the_crop_and_annotates_it_with_page_and_fractions(
    tmp_path: Path,
):
    source = load_source(tmp_path)
    seen = Seen()
    crop = asyncio.run(source.crop(0, 0, 800, 900))
    assert (crop.width, crop.height) == (1423, 1600)
    assert crop.crop == PdfCrop(x=0.0, y=0.0, width=0.5, height=1.0)
    assert pixel(crop.data, 700, 800)[:3] == (255, 0, 0)
    model = scripted(
        [call("crop_page", x=0, y=0, width=800, height=900)],
        [call("write_svg", svg=annotation(1423, 1600))],
        [call("render_svg")],
        "The left half.",
        inspect=seen,
    )
    result = asyncio.run(
        run_visual_maker(
            VisualInput(
                brief="the red area", pdf=PdfPage(path=str(source.path), page=1)
            ),
            model,
            pdf=source,
        )
    )
    assert result.svg and result.notes == "The left half."
    assert result.image is not None
    assert result.image.path == str(source.path)
    assert result.image.page == 1
    assert result.image.crop == PdfCrop(x=0.0, y=0.0, width=0.5, height=1.0)
    stored = source.image_for(result.image.snapshot_id)
    assert stored is not None and stored.crop == result.image.crop
    assert seen.requests[0]["tools"] >= {
        "crop_page",
        "write_svg",
        "edit_svg",
        "render_svg",
    }
    assert seen.requests[0]["system"].endswith(
        IMAGE_INSTRUCTIONS + "\n\n" + PDF_INSTRUCTIONS
    )
    assert seen.requests[1]["returns"] == [
        'Cropped: 1423×1600 px — the crop follows in the next message. It is now the picture you annotate: place it with <image href="learner-image" … width="1423" height="1600"/>.'
    ]
    assert seen.requests[1]["looks"] == [
        [
            "Here is your crop (1423×1600 px) — check it holds the whole figure the brief names, with nothing cut off:"
        ]
    ]
    assert seen.requests[1]["images"] == 1


def test_a_pdf_page_is_shown_to_the_maker_with_the_page_brief(tmp_path: Path):
    source = load_source(tmp_path)
    prompts: list[str] = []

    def inspect(messages: list, info: AgentInfo) -> None:
        first = messages[0].parts[-1]
        prompts.append(
            "\n".join(str(item) for item in first.content if isinstance(item, str))
        )
        assert any(isinstance(item, BinaryContent) for item in first.content)

    asyncio.run(
        run_visual_maker(
            VisualInput(brief="the plot", pdf=PdfPage(path=str(source.path), page=1)),
            scripted("There is no plot.", inspect=inspect),
            pdf=source,
        )
    )
    assert prompts[0] == (
        "Brief for ONE annotated figure from the learner's PDF (from the teacher, verbatim — it is everything you know):\n"
        "the plot\n\n"
        "Page 1 of the learner's PDF follows: 1600×900 px. Find the figure the brief names, then crop_page to it — or, if it fills the page, place the whole page with "
        '<image href="learner-image" … width="1600" height="900"/>.\n'
        "Author the SVG, render it, look at it, iterate until correct, then finish with your notes."
    )


def test_the_whole_page_can_be_annotated_without_cropping(tmp_path: Path):
    source = load_source(tmp_path)
    result = asyncio.run(
        run_visual_maker(
            VisualInput(brief="x", pdf=PdfPage(path=str(source.path), page=1)),
            scripted(
                [call("write_svg", svg=annotation(1600, 900))],
                [call("render_svg")],
                "Whole slide.",
            ),
            pdf=source,
        )
    )
    assert result.image is not None
    assert (result.image.page, result.image.crop) == (1, None)
    assert result.image.snapshot_id == source.page_image.sha256


def test_figure_not_on_the_page_gives_no_svg_and_the_makers_notes(tmp_path: Path):
    source = load_source(tmp_path)
    result = asyncio.run(
        run_visual_maker(
            VisualInput(brief="the plot", pdf=PdfPage(path=str(source.path), page=1)),
            scripted("The page shows two coloured blocks, no plot."),
            pdf=source,
        )
    )
    assert result.svg == "" and result.image is None
    assert (
        result.notes
        == "FAILED: the maker never wrote an SVG. (The page shows two coloured blocks, no plot.)"
    )


def test_a_crop_that_is_too_small_errors_and_the_page_stays_the_picture(
    tmp_path: Path,
):
    source = load_source(tmp_path)
    seen = Seen()
    result = asyncio.run(
        run_visual_maker(
            VisualInput(brief="x", pdf=PdfPage(path=str(source.path), page=1)),
            scripted(
                [call("crop_page", x=10, y=10, width=5, height=500)],
                [call("write_svg", svg=annotation(1600, 900))],
                [call("render_svg")],
                "Page.",
                inspect=seen,
            ),
            pdf=source,
        )
    )
    assert seen.requests[1]["returns"] == [
        "ERROR: crop failed — the crop must cover at least 16×16 px of the 1600×900 page."
    ]
    assert seen.requests[1]["images"] == 0
    assert result.image is not None and result.image.crop is None


def test_cropping_again_discards_the_svg_and_a_new_one_is_needed(tmp_path: Path):
    source = load_source(tmp_path)
    seen = Seen()
    result = asyncio.run(
        run_visual_maker(
            VisualInput(brief="x", pdf=PdfPage(path=str(source.path), page=1)),
            scripted(
                [call("write_svg", svg=annotation(1600, 900))],
                [call("render_svg")],
                [call("crop_page", x=800, y=0, width=800, height=900)],
                "Done.",
                inspect=seen,
            ),
            pdf=source,
        )
    )
    assert seen.requests[3]["returns"][0].endswith(
        " Your earlier SVG was discarded; write_svg again."
    )
    assert result.svg == "" and "never wrote an SVG" in (result.notes or "")


def test_of_two_crops_in_one_reply_only_the_last_is_shown_and_annotated(
    tmp_path: Path,
):
    source = load_source(tmp_path)
    seen = Seen()
    result = asyncio.run(
        run_visual_maker(
            VisualInput(brief="x", pdf=PdfPage(path=str(source.path), page=1)),
            scripted(
                [
                    call("write_svg", svg=annotation(1600, 900)),
                    call("render_svg"),
                    call("crop_page", x=0, y=0, width=800, height=900),
                    call("crop_page", x=800, y=0, width=800, height=900),
                ],
                [call("write_svg", svg=annotation(1423, 1600))],
                [call("render_svg")],
                "Right half.",
                inspect=seen,
            ),
            pdf=source,
        )
    )
    write, render, first, second = seen.requests[1]["returns"]
    assert write.startswith("Saved (") and render.startswith("Rendered")
    assert first == (
        "Cropped: 1423×1600 px — superseded by a later successful crop in this reply. This preview is not shown; do not annotate it."
        " This crop discarded the SVG that preceded it."
    )
    assert second.startswith("Cropped: 1423×1600 px — the crop follows")
    assert not second.endswith("write_svg again.")
    assert seen.requests[1]["images"] == 1
    assert len(seen.requests[1]["looks"]) == 1
    assert result.image is not None
    assert result.image.crop == PdfCrop(x=0.5, y=0.0, width=0.5, height=1.0)
    stored = source.image_for(result.image.snapshot_id)
    assert stored is not None and pixel(stored.data, 700, 800)[:3] == (0, 0, 255)


def test_a_later_failed_crop_does_not_supersede_an_earlier_good_one(tmp_path: Path):
    source = load_source(tmp_path)
    seen = Seen()
    asyncio.run(
        run_visual_maker(
            VisualInput(brief="x", pdf=PdfPage(path=str(source.path), page=1)),
            scripted(
                [
                    call("crop_page", x=0, y=0, width=800, height=900),
                    call("crop_page", x=0, y=0, width=2, height=2),
                ],
                "Done.",
                inspect=seen,
            ),
            pdf=source,
        )
    )
    good, failed = seen.requests[1]["returns"]
    assert good.startswith("Cropped: 1423×1600 px — the crop follows")
    assert failed.startswith("ERROR: crop failed — the crop must cover at least 16×16")
    assert seen.requests[1]["images"] == 1


def test_a_plain_figure_and_a_photo_get_no_crop_tool_or_pdf_instructions(
    tmp_path: Path,
):
    seen = Seen()
    asyncio.run(run_visual_maker(VisualInput(brief="x"), scripted("no", inspect=seen)))
    assert "crop_page" not in seen.requests[0]["tools"]
    assert PDF_INSTRUCTIONS not in seen.requests[0]["system"]


def test_crop_page_tool_text_and_schema_match_learnharness(tmp_path: Path):
    source = load_source(tmp_path)
    captured: list[Any] = []

    def inspect(messages: list, info: AgentInfo) -> None:
        captured.extend(info.function_tools)

    asyncio.run(
        run_visual_maker(
            VisualInput(brief="x", pdf=PdfPage(path=str(source.path), page=1)),
            scripted("no", inspect=inspect),
            pdf=source,
        )
    )
    crop = next(tool for tool in captured if tool.name == "crop_page")
    assert crop.description == CROP_DESCRIPTION
    assert crop.parameters_json_schema == {
        "type": "object",
        "properties": {
            "x": {"type": "number", "description": "Left edge, in page-image pixels."},
            "y": {"type": "number", "description": "Top edge, in page-image pixels."},
            "width": {
                "type": "number",
                "description": "Box width, in page-image pixels.",
            },
            "height": {
                "type": "number",
                "description": "Box height, in page-image pixels.",
            },
        },
        "required": ["x", "y", "width", "height"],
    }


def test_crops_follow_a_rotated_page(tmp_path: Path):
    source = load_source(tmp_path, rotate=90)
    assert (source.page_image.width, source.page_image.height) == (900, 1600)
    top = asyncio.run(source.crop(0, 0, 900, 800))
    bottom = asyncio.run(source.crop(0, 800, 900, 800))
    assert pixel(top.data, 400, 400)[:3] == (255, 0, 0)
    assert pixel(bottom.data, 400, 400)[:3] == (0, 0, 255)


def test_the_page_and_every_crop_come_from_one_snapshot_of_the_file(tmp_path: Path):
    source = load_source(tmp_path)
    Path(source.path).write_bytes(b"not a pdf any more")
    crop = asyncio.run(source.crop(0, 0, 800, 900))
    assert crop.page == 1 and pixel(crop.data, 700, 800)[:3] == (255, 0, 0)


def test_job_start_rechecks_the_page_and_the_file(tmp_path: Path):
    path = make_slide_pdf(tmp_path / "slides.pdf")
    with pytest.raises(
        ValueError, match=r"PDF .*slides.pdf has 2 pages; page 3 does not exist"
    ):
        asyncio.run(PdfFigureSource.load(str(path), 3, access_for(tmp_path)))
    path.write_bytes(b"")
    with pytest.raises(
        ValueError, match="Cannot open PDF .*slides.pdf: the file is empty"
    ):
        asyncio.run(PdfFigureSource.load(str(path), 1, access_for(tmp_path)))


def test_a_file_that_grows_while_it_is_read_is_refused(tmp_path: Path, monkeypatch):
    path = make_slide_pdf(tmp_path / "slides.pdf")

    class GrowingStream:
        def __init__(self, stream: Any) -> None:
            self.stream = stream

        def fileno(self) -> int:
            return self.stream.fileno()

        def read(self, size: int) -> bytes:
            data = self.stream.read(size)
            if size > 1:
                with path.open("ab") as appended:
                    appended.write(b"x")
            return data

    @contextmanager
    def growing(opened: Path):
        with regular_file(opened) as stream:
            yield GrowingStream(stream)

    monkeypatch.setattr(pdf_figure, "regular_file", growing)
    with pytest.raises(
        ValueError, match="the file changed while being read; try again"
    ):
        read_pdf_bytes(path)


def stack_dir(tmp_path: Path) -> Path:
    path = tmp_path / "stack"
    path.mkdir()
    return path


class Dispatch:
    """The `visual` tool wired to a real jobs store, with the jobs it started."""

    def __init__(self, tool: Any, started: list[str], s: Any) -> None:
        self.tool, self.started, self.s = tool, started, s

    async def call(self, call_id: str = "v1", **arguments: Any) -> str:
        return await self.tool.function(
            SimpleNamespace(tool_call_id=call_id), **arguments
        )

    async def jobs(self) -> list:
        return await self.s.jobs.list(self.s.session_id)


async def dispatch_stack(s: Any) -> Dispatch:
    started: list[str] = []
    dispatcher = JobDispatcher(
        s.session_id, s.jobs, started.append, s.settings_store, s.data_dir
    )
    tool = next(
        tool for tool in job_tools(dispatcher, ToolSettings()) if tool.name == "visual"
    )
    return Dispatch(tool, started, s)


def pdf_argument(path: Path, page: int = 1) -> FigurePdf:
    return FigurePdf(path=str(path), page=page)


def test_dispatch_refusals_fail_the_call_and_create_no_job(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    pdf = make_slide_pdf(tmp_path / "slides.pdf")
    text = tmp_path / "notes.pdf"
    text.write_text("not a pdf")
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    big = tmp_path / "big.pdf"
    with big.open("wb") as stream:
        stream.truncate(MAX_PDF_FIGURE_BYTES + 1)
    (tmp_path / "folder.pdf").mkdir()
    picture = tmp_path / "picture.pdf"
    Image.new("RGB", (10, 10), "red").save(picture, format="PNG")

    async def scenario():
        async with stack(stack_dir(tmp_path), [], seed=False) as s:
            dispatch = await dispatch_stack(s)

            async def refused(message: str, **arguments: Any) -> None:
                with pytest.raises(ToolFailed, match=message):
                    await dispatch.call(brief="b", **arguments)

            await refused(
                "Pass either image or pdf, not both.",
                image=str(tmp_path / "x.png"),
                pdf=pdf_argument(pdf),
            )
            await refused(
                "Cannot open PDF .*picture.pdf: File is not a PDF",
                pdf=pdf_argument(picture),
            )
            await refused("protected location", pdf=pdf_argument(tmp_path / ".env"))
            await refused(
                "Cannot open PDF .*missing.pdf: no such file",
                pdf=pdf_argument(tmp_path / "missing.pdf"),
            )
            await refused("Cannot open PDF .*notes.pdf:", pdf=pdf_argument(text))
            await refused(
                "Cannot open PDF .*empty.pdf: the file is empty",
                pdf=pdf_argument(empty),
            )
            await refused(
                "Cannot open PDF .*big.pdf: PDF exceeds 64 MiB; provide a smaller PDF",
                pdf=pdf_argument(big),
            )
            await refused(
                "Cannot open PDF .*folder.pdf: it is not a regular file",
                pdf=pdf_argument(tmp_path / "folder.pdf"),
            )
            await refused(
                r"PDF .*slides.pdf has 2 pages; page 3 does not exist",
                pdf=pdf_argument(pdf, 3),
            )
            assert await dispatch.jobs() == [] and dispatch.started == []

    asyncio.run(scenario())


def test_a_good_pdf_dispatches_a_job_once_and_is_not_rechecked_on_replay(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    pdf = make_slide_pdf(tmp_path / "slides.pdf")

    async def scenario():
        async with stack(stack_dir(tmp_path), [], seed=False) as s:
            dispatch = await dispatch_stack(s)
            first = await dispatch.call(brief="b", pdf=pdf_argument(pdf, 2))
            [job] = await dispatch.jobs()
            assert job.input == {"brief": "b", "pdf": {"path": str(pdf), "page": 2}}
            pdf.unlink()
            assert await dispatch.call(brief="b", pdf=pdf_argument(pdf, 2)) == first
            assert len(await dispatch.jobs()) == 1

    asyncio.run(scenario())


def test_visual_tool_schema_has_the_optional_pdf_object_like_learnharness(
    tmp_path: Path,
):
    async def scenario():
        async with stack(tmp_path, [], seed=False) as s:
            dispatch = await dispatch_stack(s)
            schema = dispatch.tool.function_schema.json_schema
            assert schema["required"] == ["brief"]
            assert schema["properties"]["pdf"] == {
                "description": "A figure on one page of the learner's PDF (lecture slides, a textbook chapter) to annotate — the maker crops it from that page and draws on the crop. Never together with image.",
                "type": "object",
                "properties": {
                    "path": {
                        "description": "Path to the learner's PDF (relative or absolute), exactly as they gave it.",
                        "minLength": 1,
                        "type": "string",
                    },
                    "page": {
                        "description": "The 1-based page that holds the figure.",
                        "minimum": 1,
                        "type": "integer",
                    },
                },
                "required": ["path", "page"],
            }
            assert "Pass `pdf` ({ path, page }) to annotate a figure on one page" in (
                dispatch.tool.description
            )

    asyncio.run(scenario())


def test_check_pdf_page_opens_the_pdf_and_names_its_page_count(tmp_path: Path):
    pdf = make_slide_pdf(tmp_path / "slides.pdf")
    assert check_pdf_page(str(pdf), 2, access_for(tmp_path)) == pdf


def test_visual_treats_blank_image_as_no_image_alone_and_with_pdf(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    pdf = make_slide_pdf(tmp_path / "slides.pdf")

    async def scenario():
        async with stack(stack_dir(tmp_path), [], seed=False) as s:
            dispatch = await dispatch_stack(s)
            await dispatch.call(call_id="v1", brief="Draw it", image="")
            await dispatch.call(call_id="v2", brief="Draw it", image=" \t\n")
            await dispatch.call(
                call_id="v3",
                brief="Annotate",
                image="",
                pdf=pdf_argument(pdf, 2),
            )
            jobs = await dispatch.jobs()
            assert [job.input for job in jobs] == [
                {"brief": "Draw it"},
                {"brief": "Draw it"},
                {"brief": "Annotate", "pdf": {"path": str(pdf), "page": 2}},
            ]

    asyncio.run(scenario())


def test_pdf_tool_checks_regular_file_before_creating_job_trims_whitespace_and_skips_replay(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setenv("HOME", str(tmp_path))
    pdf = make_slide_pdf(tmp_path / "slides.pdf")
    folder = tmp_path / "folder.pdf"
    folder.mkdir()

    async def scenario():
        async with stack(stack_dir(tmp_path), [], seed=False) as s:
            started: list[str] = []
            dispatcher = JobDispatcher(
                s.session_id, s.jobs, started.append, s.settings_store, s.data_dir
            )
            pdf_tool = next(
                tool
                for tool in job_tools(dispatcher, ToolSettings())
                if tool.name == "pdf"
            )
            with pytest.raises(
                ToolFailed, match="Cannot open PDF .*gone.pdf: no such file"
            ):
                await pdf_tool.function(
                    SimpleNamespace(tool_call_id="p1"),
                    path=str(tmp_path / "gone.pdf"),
                    question="q",
                )
            with pytest.raises(
                ToolFailed,
                match="Cannot open PDF .*folder.pdf: it is not a regular file",
            ):
                await pdf_tool.function(
                    SimpleNamespace(tool_call_id="p2"),
                    path=str(folder),
                    question="q",
                )
            assert await s.jobs.list(s.session_id) == [] and started == []

            padded = f"  {pdf}  "
            ack = await pdf_tool.function(
                SimpleNamespace(tool_call_id="p3"), path=padded, question="q"
            )
            [job] = await s.jobs.list(s.session_id)
            assert job.input == {"path": padded, "question": "q"}
            pdf.unlink()
            assert (
                await pdf_tool.function(
                    SimpleNamespace(tool_call_id="p3"), path=padded, question="q"
                )
                == ack
            )
            assert len(await s.jobs.list(s.session_id)) == 1

    asyncio.run(scenario())
