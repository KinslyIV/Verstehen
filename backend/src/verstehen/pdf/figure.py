from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Any

from verstehen.pdf.open import open_pdf_bytes

FIGURE_LONG_SIDE = 1600
MAX_FIGURE_DPI = 300


@contextmanager
def figure_page(data: bytes, path: Path, page: int) -> Iterator[Any]:
    """Open the snapshot and yield the 1-based page."""
    with ExitStack() as stack:
        try:
            document = stack.enter_context(open_pdf_bytes(data))
        except Exception as error:
            raise ValueError(f"Cannot open PDF {path}: {error}") from error
        pages = document.page_count
        if page < 1 or page > pages:
            raise ValueError(
                f"PDF {path} has {pages} page{'' if pages == 1 else 's'}; page {page} does not exist"
            )
        yield document[page - 1]


def check_page(data: bytes, path: Path, page: int) -> None:
    with figure_page(data, path, page):
        pass


def render_crop(
    data: bytes, path: Path, page: int, crop: tuple[float, float, float, float] | None
) -> bytes:
    import pymupdf

    with figure_page(data, path, page) as sheet:
        bounds = sheet.rect
        region = bounds
        if crop is not None:
            x, y, width, height = crop
            region = pymupdf.Rect(
                bounds.x0 + x * bounds.width,
                bounds.y0 + y * bounds.height,
                bounds.x0 + (x + width) * bounds.width,
                bounds.y0 + (y + height) * bounds.height,
            )
        scale = min(
            MAX_FIGURE_DPI / 72, FIGURE_LONG_SIDE / max(region.width, region.height)
        )
        pixmap = sheet.get_pixmap(matrix=pymupdf.Matrix(scale, scale), clip=region)
        return pixmap.tobytes("png")
