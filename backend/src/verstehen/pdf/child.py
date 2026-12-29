import ctypes
import os
import pickle
import signal
import socket
import sys
from collections.abc import Callable
from io import BufferedRWPair
from typing import Any

from verstehen.pdf import operations
from verstehen.pdf.figure import check_page, render_crop
from verstehen.pdf.markdown import convert_snapshot
from verstehen.pdf.open import open_pdf_bytes


def probe(data: bytes) -> None:
    with open_pdf_bytes(data):
        pass


def self_check() -> str:
    import pymupdf

    with pymupdf.open() as document:
        document.new_page(width=72, height=72)
        data = document.tobytes()
    with open_pdf_bytes(data) as document:
        if len(document) != 1:
            raise RuntimeError("PDF page count is not 1")
        document[0].get_pixmap()
    return "one-page PDF created, opened, and rendered"


OPERATIONS: dict[str, Callable[..., Any]] = {
    "probe": probe,
    "info": operations.pdf_info,
    "extract": operations.pdf_extract,
    "search": operations.pdf_search,
    "render": operations.pdf_render,
    "check_page": check_page,
    "figure": render_crop,
    "markdown": convert_snapshot,
    "self_check": self_check,
}


def portable_error(error: Exception) -> Exception:
    if type(error).__module__ == "builtins":
        return error
    # Native exception classes would import MuPDF in the app during unpickling.
    if isinstance(error, RuntimeError):
        return RuntimeError(str(error))
    return Exception(str(error))


def serve_one(stream: BufferedRWPair) -> None:
    operation, args, kwargs = pickle.load(stream)
    try:
        result = True, OPERATIONS[operation](*args, **kwargs)
    except Exception as error:
        result = False, portable_error(error)
    pickle.dump(result, stream, protocol=5)
    stream.flush()


def main(fd: str, parent_pid: str) -> None:
    if sys.platform == "linux":
        # Linux delivers this even while MuPDF is inside a native call.
        if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) != 0:
            raise OSError("Could not register PDF worker parent-death signal")
    if os.getppid() != int(parent_pid):
        return
    with (
        socket.socket(fileno=int(fd)) as connection,
        connection.makefile("rwb") as stream,
    ):
        try:
            while True:
                serve_one(stream)
        except EOFError, BrokenPipeError, ConnectionResetError:
            return


if __name__ == "__main__":
    main(*sys.argv[1:])
