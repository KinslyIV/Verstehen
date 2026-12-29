from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any


@contextmanager
def open_pdf_bytes(data: bytes) -> Iterator[Any]:
    """Open a snapshot, refusing files that are not PDFs or need a password."""
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as document:
        if not document.is_pdf:
            raise ValueError("File is not a PDF")
        if document.needs_pass:
            raise ValueError("PDF is password protected")
        yield document
