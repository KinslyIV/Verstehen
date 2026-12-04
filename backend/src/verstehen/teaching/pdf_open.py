from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from verstehen.teaching.pdf_lock import PDF_LOCK


@contextmanager
def open_pdf_bytes(data: bytes) -> Iterator[Any]:
    """Open PDF bytes under `PDF_LOCK`, refusing a file that is not a PDF or needs a password."""
    import pymupdf

    with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as document:
        if not document.is_pdf:
            raise ValueError("File is not a PDF")
        if document.needs_pass:
            raise ValueError("PDF is password protected")
        yield document
