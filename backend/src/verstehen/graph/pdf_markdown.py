import functools
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

from pydantic import BaseModel

from verstehen.teaching.pdf_lock import PDF_LOCK

BULLET = re.compile(r"^\s*[\u2022\u25CF\u25AA\u2013\u2014\uF0B7-]\s+")
SYMBOL_FONT = re.compile(r"symbol|wingdings", re.IGNORECASE)
SYMBOL_BULLETS = str.maketrans(
    {"\uf0b7": "\u2022", "\uf0a7": "\u25aa", "\uf06c": "\u25cf"}
)
COMPAT = re.compile(r"[\uFB00-\uFB06\uFB50-\uFDFF\uFE70-\uFEFF]+")


class PdfPage(BaseModel):
    number: int
    kind: str
    markdown: str = ""


@dataclass
class Line:
    text: str
    size: float
    x: float
    y: float
    rotated: bool


@dataclass
class Fragment:
    """A MuPDF span, line, or same-baseline lines joined; `baseline` is from the page bottom."""

    text: str
    left: float
    right: float
    size: float
    baseline: float
    rotated: bool

    @property
    def rtl(self) -> bool:
        return any(unicodedata.bidirectional(char) in ("R", "AL") for char in self.text)


def distance(a: Fragment, b: Fragment) -> float:
    """Horizontal space between two boxes in either direction; negative when they overlap."""
    return max(a.left, b.left) - min(a.right, b.right)


def join(first: Fragment, second: Fragment) -> Fragment:
    """MuPDF omits some spaces (around symbol fonts, between drawn boxes): add one on a visible gap."""
    apart = (
        not first.rotated
        and first.text[-1:].strip()
        and second.text[:1].strip()
        and distance(first, second) > second.size * 0.25
    )
    return Fragment(
        first.text + (" " if apart else "") + second.text,
        min(first.left, second.left),
        max(first.right, second.right),
        max(first.size, second.size),
        first.baseline,
        first.rotated,
    )


def clean(text: str) -> str:
    text = COMPAT.sub(lambda m: unicodedata.normalize("NFKC", m[0]), text)
    return re.sub(r"[\uE000-\uF8FF\x00-\x08\x0B\x0C\x0E-\x1F\x7F]", "", text)


def scan_page(page) -> list[Line]:
    merged: list[Fragment] = []
    for fragment in page_fragments(page):
        if merged and same_line(merged[-1], fragment):
            merged[-1] = join(*reading_order(merged[-1], fragment))
        else:
            merged.append(fragment)
    lines = []
    for fragment in merged:
        value = " ".join(clean(fragment.text).split())
        if value:
            lines.append(
                Line(
                    value,
                    fragment.size,
                    fragment.left,
                    fragment.baseline,
                    fragment.rotated,
                )
            )
    return lines


def page_fragments(page) -> list[Fragment]:
    """One fragment per MuPDF line, measured by its visible spans only."""
    import pymupdf

    flags = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
    text_page = page.get_textpage(flags=flags)
    first_words = None
    fragments = []
    for block in text_page.extractDICT()["blocks"]:
        for index, line in enumerate(block.get("lines", [])):
            dx, dy = line["dir"]
            rotated = abs(math.atan2(dy, dx)) > 0.01
            spans = [
                Fragment(
                    bullet_text(span),
                    span["bbox"][0],
                    span["bbox"][2],
                    span["size"],
                    page.rect.height - span["origin"][1],
                    rotated,
                )
                for span in line["spans"]
            ]
            visible = [span for span in spans if span.text.strip()]
            if visible:
                text = functools.reduce(join, spans).text
                left = min(span.left for span in visible)
                if text[0].isspace() and BULLET.match(text):
                    if first_words is None:
                        first_words = {
                            (block_id, line_id): x
                            for x, _, _, _, _, block_id, line_id, word in text_page.extractWORDS()
                            if word == 0
                        }
                    left = first_words.get((block["number"], index), left)
                fragments.append(
                    Fragment(
                        text,
                        left,
                        max(span.right for span in visible),
                        max(span.size for span in visible),
                        visible[0].baseline,
                        rotated,
                    )
                )
    return fragments


def bullet_text(span: dict) -> str:
    text = span["text"]
    if SYMBOL_FONT.search(span["font"]):
        text = text.replace("\u00b7", "\u2022")
    return text.translate(SYMBOL_BULLETS)


def reading_order(a: Fragment, b: Fragment) -> tuple[Fragment, Fragment]:
    """Left-to-right text reads by position (a marker drawn late still leads); RTL keeps drawing order."""
    if a.rtl or b.rtl:
        return a, b
    first, second = sorted((a, b), key=lambda f: f.left)
    return first, second


def same_line(a: Fragment, b: Fragment) -> bool:
    size = max(a.size, b.size)
    return (
        not a.rotated
        and not b.rotated
        and abs(a.baseline - b.baseline) <= size * 0.25
        and distance(a, b) >= -size * 0.25
    )


def lines_to_markdown(lines: list[Line]) -> str:
    top = max(round(line.size, 1) for line in lines)
    smaller = [line for line in lines if round(line.size, 1) < top and not line.rotated]
    weights: Counter[int] = Counter()
    for line in smaller or [line for line in lines if not line.rotated]:
        weights[round(line.size)] += len(line.text)
    body = weights.most_common(1)[0][0] if weights else 0
    ordered = sorted(
        (line for line in lines if not line.rotated), key=lambda line: -line.y
    )
    if len(ordered) > 1:
        first, second = ordered[:2]
        i = lines.index(first)
        if (
            i > 0
            and first.size >= body + 1.95
            and first.y - second.y >= first.size * 0.8
        ):
            j = i + 1
            while (
                j < len(lines)
                and abs(lines[j].size - first.size) < 0.5
                and lines[j - 1].y - lines[j].y < first.size * 1.8
            ):
                j += 1
            lines = [*lines[i:j], *lines[:i], *lines[j:]]
    blocks = []
    list_xs = []
    last_item_y = None
    for line in lines:
        bullet = BULLET.match(line.text)
        mostly_letters = (
            sum(c.isalpha() for c in line.text) >= len(re.sub(r"\s", "", line.text)) / 2
        )
        level = (
            0
            if line.rotated
            or bullet
            or round(line.size, 1) < body + 1.95
            or not mostly_letters
            else 1
            if line.size >= body * 1.6
            else 2
            if line.size >= body * 1.3
            else 3
        )

        def plain(s: str) -> str:
            return "\\" + s if s.startswith("#") else s

        if level and len(line.text) <= 150:
            blocks.append(("#" * level + " " + line.text, False))
        elif bullet:
            indent = line.size * 0.3
            if last_item_y is not None and line.y > last_item_y + indent:
                list_xs = []
            while list_xs and line.x < list_xs[-1] - indent:
                list_xs.pop()
            if not list_xs or line.x > list_xs[-1] + indent:
                list_xs.append(line.x)
            blocks.append(
                (
                    "  " * (len(list_xs) - 1) + "- " + plain(BULLET.sub("", line.text)),
                    True,
                )
            )
            last_item_y = line.y
        else:
            blocks.append((plain(line.text), False))
    return "".join(
        value + ("\n" if item and i + 1 < len(blocks) and blocks[i + 1][1] else "\n\n")
        for i, (value, item) in enumerate(blocks)
    ).rstrip()


def convert_pdf(data: bytes, max_pages: int = 1000) -> list[PdfPage]:
    import pymupdf

    with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as document:
        if not document.is_pdf:
            raise ValueError("This file is not a PDF.")
        if document.needs_pass:
            raise ValueError("This PDF is password protected.")
        if len(document) > max_pages:
            raise ValueError("Too long. Max 1,000 pages.")
        pages = []
        for i, page in enumerate(document):
            lines = scan_page(page)
            if lines:
                pages.append(
                    PdfPage(
                        number=i + 1, kind="text", markdown=lines_to_markdown(lines)
                    )
                )
            else:
                kind = "image-only" if page.get_image_info() else "empty"
                pages.append(PdfPage(number=i + 1, kind=kind))
        return pages


def join_pages(pages: list[PdfPage]) -> str:
    return "\n\n".join(
        f"--- Page {p.number} ---\n\n{p.markdown}" for p in pages if p.kind == "text"
    )
