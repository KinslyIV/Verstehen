from pydantic import BaseModel

from verstehen.pdf.client import pdf_worker


class PdfPage(BaseModel):
    number: int
    kind: str
    markdown: str = ""


def convert_pdf(data: bytes, max_pages: int = 1000) -> list[PdfPage]:
    return [
        PdfPage(number=number, kind=kind, markdown=markdown)
        for number, kind, markdown in pdf_worker.call("markdown", data, max_pages)
    ]


def join_pages(pages: list[PdfPage]) -> str:
    return "\n\n".join(
        f"--- Page {p.number} ---\n\n{p.markdown}" for p in pages if p.kind == "text"
    )
