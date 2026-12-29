from pathlib import Path
from typing import Any

from verstehen.pdf.client import pdf_worker
from verstehen.pdf.operations import (
    DEFAULT_RENDER_FIT_LONG_SIDE as DEFAULT_RENDER_FIT_LONG_SIDE,
)
from verstehen.pdf.operations import (
    MAX_RENDER_FIT_LONG_SIDE as MAX_RENDER_FIT_LONG_SIDE,
)
from verstehen.pdf.operations import compile_query
from verstehen.teaching.files.access import regular_file


def read_pdf(path: Path) -> bytes:
    with regular_file(path) as stream:
        return stream.read()


def probe_pdf(path: Path) -> None:
    with regular_file(path) as stream:
        if not stream.read(1):
            raise ValueError("file is empty")
    pdf_worker.call("probe", read_pdf(path))


def pdf_info(path: Path) -> dict[str, Any]:
    return {"path": str(path), **pdf_worker.call("info", read_pdf(path))}


def pdf_extract(path: Path, spec: str) -> tuple[str, list[int]]:
    return pdf_worker.call("extract", read_pdf(path), spec)


def pdf_search(
    path: Path, query: str, context_lines: int = 3, literal: bool = False
) -> list[dict[str, Any]]:
    pattern = compile_query(query, literal)
    return pdf_worker.call("search", read_pdf(path), pattern, context_lines)


def pdf_render(
    path: Path,
    spec: str,
    dpi: int = 150,
    *,
    fit_long_side: int = DEFAULT_RENDER_FIT_LONG_SIDE,
) -> list[tuple[int, bytes]]:
    return pdf_worker.call(
        "render", read_pdf(path), spec, dpi, fit_long_side=fit_long_side
    )
