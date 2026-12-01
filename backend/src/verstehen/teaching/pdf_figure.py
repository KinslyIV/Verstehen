import math
import os
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from verstehen.teaching.files.access import SourceAccess, regular_file
from verstehen.teaching.images import PreparedImage, normalize_image
from verstehen.teaching.pdf_lock import PDF_LOCK

FIGURE_LONG_SIDE = 1600
MAX_FIGURE_DPI = 300
MIN_CROP_SIDE = 16
MAX_PDF_FIGURE_BYTES = 64 * 1024 * 1024
SIZE_ERROR = "PDF exceeds 64 MiB; provide a smaller PDF"
CHANGED_ERROR = "the file changed while being read; try again"


class PdfCrop(BaseModel):
    """A region of a PDF page as fractions of the page, from its top-left corner."""

    x: float
    y: float
    width: float
    height: float


class PdfFigureImage(PreparedImage):
    """A page or crop of the learner's PDF; `path` is the PDF, and `crop` is absent for the whole page."""

    page: int
    crop: PdfCrop | None = None


def check_pdf_file(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise ValueError("it is not a regular file")
    if info.st_size == 0:
        raise ValueError("the file is empty")
    if info.st_size > MAX_PDF_FIGURE_BYTES:
        raise ValueError(SIZE_ERROR)


def read_pdf_bytes(path: Path) -> bytes:
    """Read the file once, at most the checked size plus one byte, and refuse a file that changes meanwhile."""
    check_pdf_file(path.stat())
    with regular_file(path) as stream:
        before = os.fstat(stream.fileno())
        check_pdf_file(before)
        data = stream.read(before.st_size)
        extra = stream.read(1)
        after = os.fstat(stream.fileno())
    if after.st_size > MAX_PDF_FIGURE_BYTES or (
        extra and len(data) == MAX_PDF_FIGURE_BYTES
    ):
        raise ValueError(SIZE_ERROR)
    if (
        extra
        or len(data) != before.st_size
        or after.st_size != before.st_size
        or after.st_mtime_ns != before.st_mtime_ns
    ):
        raise ValueError(CHANGED_ERROR)
    return data


def read_figure_pdf(path: str, access: SourceAccess) -> tuple[Path, bytes]:
    absolute = access.resolve(path)
    try:
        return absolute, read_pdf_bytes(absolute)
    except (OSError, ValueError) as error:
        reason = "no such file" if isinstance(error, FileNotFoundError) else str(error)
        raise ValueError(f"Cannot open PDF {absolute}: {reason}") from error


@contextmanager
def figure_page(data: bytes, path: Path, page: int) -> Iterator[Any]:
    """Open the snapshot under `PDF_LOCK` and yield the 1-based page, or raise if it cannot be used."""
    import pymupdf

    with PDF_LOCK:
        try:
            document = pymupdf.open(stream=data, filetype="pdf")
        except Exception as error:
            raise ValueError(f"Cannot open PDF {path}: {error}") from error
        with document:
            if document.needs_pass:
                raise ValueError(f"Cannot open PDF {path}: PDF is password protected")
            pages = document.page_count
            if page < 1 or page > pages:
                raise ValueError(
                    f"PDF {path} has {pages} page{'' if pages == 1 else 's'}; page {page} does not exist"
                )
            yield document[page - 1]


def check_pdf_page(path: str, page: int, access: SourceAccess) -> Path:
    """Dispatch-time gate: raise unless the PDF opens and the page exists."""
    absolute, data = read_figure_pdf(path, access)
    with figure_page(data, absolute, page):
        return absolute


def render_figure(
    data: bytes, path: Path, page: int, crop: PdfCrop | None
) -> PdfFigureImage:
    """Render the page or a region of it, with the long side near 1600 px and at most 300 dpi."""
    import pymupdf

    with figure_page(data, path, page) as sheet:
        bounds = sheet.rect
        region = bounds
        if crop:
            region = pymupdf.Rect(
                bounds.x0 + crop.x * bounds.width,
                bounds.y0 + crop.y * bounds.height,
                bounds.x0 + (crop.x + crop.width) * bounds.width,
                bounds.y0 + (crop.y + crop.height) * bounds.height,
            )
        scale = min(
            MAX_FIGURE_DPI / 72, FIGURE_LONG_SIDE / max(region.width, region.height)
        )
        pixmap = sheet.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=region)
        png = pixmap.tobytes("png")
    stored, extension, width, height = normalize_image(png)
    return PdfFigureImage(
        path=str(path),
        data=stored,
        extension=extension,
        width=width,
        height=height,
        page=page,
        crop=crop,
    )


def crop_fraction(
    x: float, y: float, width: float, height: float, page_width: int, page_height: int
) -> PdfCrop:
    """Clamp a box in page-image pixels to the page and turn it into page fractions."""
    if not all(math.isfinite(value) for value in (x, y, width, height)):
        raise ValueError("x, y, width and height must be numbers")

    def clamp(value: float, limit: int) -> float:
        return min(float(limit), max(0.0, value))

    left, right = clamp(x, page_width), clamp(x + width, page_width)
    top, bottom = clamp(y, page_height), clamp(y + height, page_height)
    if right - left < MIN_CROP_SIDE or bottom - top < MIN_CROP_SIDE:
        raise ValueError(
            f"the crop must cover at least {MIN_CROP_SIDE}×{MIN_CROP_SIDE} px of the {page_width}×{page_height} page"
        )
    fraction_x = round(left / page_width, 4)
    fraction_y = round(top / page_height, 4)
    return PdfCrop(
        x=fraction_x,
        y=fraction_y,
        width=round(min(round(right / page_width, 4), 1) - fraction_x, 4),
        height=round(min(round(bottom / page_height, 4), 1) - fraction_y, 4),
    )
