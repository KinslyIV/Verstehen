"""The starting screen: the app's outline drawn in Qt, in the theme the page last used."""

import logging
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QGuiApplication,
    QHideEvent,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QRegion,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import QWidget

THEME_FILE = "window-theme"
# The page's theme choices, as it stores them in localStorage.
THEME_MODES = ("dark", "light", "system")
SHIMMER_FRAME_MS = 66
SHIMMER_SECONDS = 1.8
SHIMMER_WIDTH = 240
# The app's layout (`tiers.svelte.ts`, the lesson layout): keep the two alike.
SIDEBAR_FROM_WIDTH = 1280
SIDEBAR_WIDTH = 256
TOP_BAR_HEIGHT = 36
DRAWER_TOP_BAR_HEIGHT = 48
COLUMN_WIDTH = 768
logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Theme:
    """The colors of `layout.css` that the outline uses."""

    background: str
    sidebar: str
    card: str
    border: str
    input: str
    shape: str
    shimmer: str


DARK = Theme(
    "#191a1e", "#141519", "#212328", "#32343b", "#424650", "#292b32", "#383b45"
)
LIGHT = Theme(
    "#ffffff", "#f6f7f9", "#ffffff", "#e2e5eb", "#ccd1da", "#e8ebf0", "#f7f8fa"
)


def saved_theme(data_dir: Path) -> Theme:
    """The theme of the app's last run; the app's default, dark, if none was saved."""
    try:
        mode = (data_dir / THEME_FILE).read_text(encoding="utf-8").strip()
    except OSError, ValueError:
        mode = "dark"
    if mode == "system":
        scheme = QGuiApplication.styleHints().colorScheme()
        mode = "light" if scheme == Qt.ColorScheme.Light else "dark"
    return LIGHT if mode == "light" else DARK


def save_theme(data_dir: Path, mode: object) -> None:
    """Keep the page's theme choice for the next start; anything else is ignored."""
    if mode not in THEME_MODES:
        return
    try:
        (data_dir / THEME_FILE).write_text(str(mode), encoding="utf-8")
    except OSError as error:
        logger.warning("Cannot save the window's theme: %s", error)


def reduced_motion() -> bool:
    # The hints' wrapper dies with the style hints' one, so that one needs a name.
    style_hints = QGuiApplication.styleHints()
    motion = style_hints.accessibility().motionPreference()
    return motion == Qt.MotionPreference.ReducedMotion


@dataclass(frozen=True)
class Shape:
    x: float
    y: float
    width: float
    height: float
    radius: float = 5


def sidebar_shapes(height: int) -> list[Shape]:
    """The sidebar's title, actions, session rows and the links at its foot."""
    shapes = [
        Shape(18, 18, 66, 12),
        Shape(220, 17, 14, 14, 4),
        Shape(19, 54, 14, 14, 4),
        Shape(42, 56, 78, 10),
        Shape(19, 91, 14, 14, 4),
        Shape(42, 93, 100, 10),
        Shape(18, 140, 52, 10),
        Shape(192, 138, 14, 14, 4),
        Shape(222, 138, 14, 14, 4),
    ]
    for row, width in enumerate((132, 94, 116, 160, 114, 149)):
        y = 172 + 33 * row
        if y + 14 < height - 129:
            shapes += [Shape(22, y, 14, 14, 4), Shape(44, y + 2, width, 10)]
    for offset, width in ((93, 108), (59, 97), (25, 50)):
        y = height - offset
        shapes += [Shape(19, y - 7, 14, 14, 4), Shape(42, y - 5, width, 10)]
    return shapes


def composer_box(left: float, width: float, height: int) -> Shape:
    """The message box of the New session page, which centres its content vertically."""
    bar = TOP_BAR_HEIGHT if width >= SIDEBAR_FROM_WIDTH else DRAWER_TOP_BAR_HEIGHT
    sidebar = SIDEBAR_WIDTH if width >= SIDEBAR_FROM_WIDTH else 0
    column = min(width - sidebar, COLUMN_WIDTH)
    x = left + (width - sidebar - column) / 2 + 24
    top = max(bar + 24, bar + (height - bar) / 2 - 150)
    return Shape(x, top + 181, column - 48, 120, 16)


def message_shapes(box: Shape) -> list[Shape]:
    """The heading and mode switch above the message box, and what is in the box."""
    top = box.y - 181
    right = box.x + box.width
    return [
        Shape(box.x, top + 4, 141, 20, 6),
        Shape(box.x, top + 51, min(383, box.width), 40, 12),
        Shape(box.x, top + 114, min(528, box.width), 11),
        Shape(right - 139, top + 150, 128, 11),
        Shape(box.x + 19, box.y + 23, 181, 11),
        Shape(box.x + 27, box.y + 79, 16, 16, 4),
        Shape(box.x + 68, box.y + 82, 104, 11),
        Shape(right - 50, box.y + 72, 30, 30, 8),
    ]


class StartingOutline(QWidget):
    """Covers the web view with grey shapes where the app's parts will be, shimmering gently."""

    def __init__(self, parent: QWidget, theme: Theme) -> None:
        super().__init__(parent)
        self.theme = theme
        self.setAccessibleName("Starting Verstehen…")
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self._shapes = QPainterPath()
        self._shape_region = QRegion()
        self._box: Shape | None = None
        self._shown_at = time.monotonic()
        self._band = QRect()
        self.shimmer = QTimer(self)
        self.shimmer.setInterval(SHIMMER_FRAME_MS)
        self.shimmer.timeout.connect(self._move_shimmer)

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not reduced_motion():
            self.shimmer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.shimmer.stop()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        width, height = self.width(), self.height()
        wide = width >= SIDEBAR_FROM_WIDTH
        self._box = composer_box(SIDEBAR_WIDTH if wide else 0, width, height)
        shapes = message_shapes(self._box)
        if wide:
            shapes += sidebar_shapes(height)
        else:
            shapes.append(Shape(14, 14, 20, 20))
        self._shapes = QPainterPath()
        self._shape_region = QRegion()
        for shape in shapes:
            rect = QRectF(shape.x, shape.y, shape.width, shape.height)
            self._shapes.addRoundedRect(rect, shape.radius, shape.radius)
            self._shape_region += rect.toAlignedRect()

    def _move_shimmer(self) -> None:
        """Repaint only the shapes the band has just left or reached."""
        elapsed = (time.monotonic() - self._shown_at) / SHIMMER_SECONDS
        left = int(elapsed % 1 * (self.width() + SHIMMER_WIDTH)) - SHIMMER_WIDTH
        band = QRect(left, 0, SHIMMER_WIDTH, self.height())
        changed = self._shape_region.intersected(QRegion(band.united(self._band)))
        self._band = band
        if not changed.isEmpty():
            self.update(changed)

    def paintEvent(self, event: QPaintEvent) -> None:
        theme = self.theme
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.fillRect(self.rect(), QColor(theme.background))
        wide = self.width() >= SIDEBAR_FROM_WIDTH
        bar = TOP_BAR_HEIGHT if wide else DRAWER_TOP_BAR_HEIGHT
        border = QColor(theme.border)
        if wide:
            painter.fillRect(0, 0, SIDEBAR_WIDTH, self.height(), QColor(theme.sidebar))
            painter.fillRect(SIDEBAR_WIDTH - 1, 0, 1, self.height(), border)
            painter.fillRect(10, 122, SIDEBAR_WIDTH - 20, 1, border)
            painter.fillRect(0, self.height() - 117, SIDEBAR_WIDTH - 1, 1, border)
        left = SIDEBAR_WIDTH if wide else 0
        painter.fillRect(left, bar - 1, self.width() - left, 1, border)
        if box := self._box:
            painter.setPen(QColor(theme.input))
            painter.setBrush(QColor(theme.card))
            outline = QRectF(box.x + 0.5, box.y + 0.5, box.width - 1, box.height - 1)
            painter.drawRoundedRect(outline, box.radius, box.radius)
            painter.setPen(Qt.PenStyle.NoPen)
        painter.fillPath(self._shapes, QColor(theme.shape))
        if self.shimmer.isActive() and not self._band.isEmpty():
            gradient = QLinearGradient(self._band.left(), 0, self._band.right(), 0)
            clear = QColor(theme.shimmer)
            clear.setAlpha(0)
            gradient.setColorAt(0, clear)
            gradient.setColorAt(0.5, QColor(theme.shimmer))
            gradient.setColorAt(1, clear)
            painter.fillPath(self._shapes, gradient)
        painter.end()
