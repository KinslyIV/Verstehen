from pathlib import Path

from verstehen.jobs.workers.common import run_cpu
from verstehen.pdf.client import pdf_worker
from verstehen.teaching.files.access import SourceAccess
from verstehen.teaching.pdf_figure import (
    PdfFigureImage,
    crop_fraction,
    read_figure_pdf,
    render_figure,
)


class PdfFigureSource:
    """One page of the learner's PDF, rendered from a single in-memory snapshot of the file.
    The page image and every crop come from these bytes; the path is never reopened.
    """

    def __init__(
        self, path: Path, page: int, data: bytes, page_image: PdfFigureImage
    ) -> None:
        self.path = path
        self.page = page
        self.data = data
        self.page_image = page_image
        self.made = {page_image.sha256: page_image}

    @classmethod
    async def load(
        cls, path: str, page: int, access: SourceAccess
    ) -> "PdfFigureSource":
        absolute, data = await run_cpu(read_figure_pdf, path, access)
        page_image = await pdf_worker.run(render_figure, data, absolute, page, None)
        return cls(absolute, page, data, page_image)

    async def crop(
        self, x: float, y: float, width: float, height: float
    ) -> PdfFigureImage:
        region = crop_fraction(
            x, y, width, height, self.page_image.width, self.page_image.height
        )
        image = await pdf_worker.run(
            render_figure, self.data, self.path, self.page, region
        )
        self.made[image.sha256] = image
        return image

    def image_for(self, snapshot_id: str) -> PdfFigureImage | None:
        return self.made.get(snapshot_id)
