import asyncio
import base64

from PySide6.QtCore import QBuffer, QIODevice, QObject, Qt, Signal, Slot
from PySide6.QtWebEngineWidgets import QWebEngineView

from verstehen.desktop.folder_picker import call_in_loop, resolve

READ_VIEW = r"""
(() => {
    const root = document.querySelector('[data-inspect-lesson]');
    if (!root || document.querySelector('dialog[open]')) return null;
    const shown = (element) => {
        const box = element.getBoundingClientRect();
        return box.width && box.height && box.bottom > 0 && box.right > 0 &&
            box.top < innerHeight && box.left < innerWidth &&
            getComputedStyle(element).visibility === 'visible' &&
            !element.closest('[inert]');
    };
    const selection = document.getSelection();
    const selected = selection?.anchorNode?.parentElement;
    const selectedEnd = selection?.focusNode?.parentElement;
    const visible = [...root.querySelectorAll('.markdown, [data-page] .textLayer')]
        .filter(shown).slice(-12)
        .map((element) => element.innerText.slice(0, 1200)).join('\n').slice(-6500);
    const quote = selected && selectedEnd && root.contains(selected) && root.contains(selectedEnd)
        && shown(selected) && shown(selectedEnd) ? selection.toString().slice(0, 2000) : '';
    const pdf = root.querySelector('[data-testid="pdf-page-input"]');
    return JSON.stringify({
        view: root.dataset.inspectLesson,
        page: pdf && shown(pdf) ? pdf.value : undefined,
        selected: quote,
        visible
    });
})()
"""


class DesktopLessonView(QObject):
    """Read or capture only the requesting window's visible lesson, on the Qt thread."""

    requested = Signal(str, bool, object)

    def __init__(self, view: QWebEngineView):
        super().__init__(view)
        self.view = view
        self.requested.connect(self.inspect, Qt.ConnectionType.QueuedConnection)

    async def __call__(self, session_id: str, screenshot: bool) -> str | None:
        outcome: asyncio.Future[str | None] = asyncio.get_running_loop().create_future()
        self.requested.emit(session_id, screenshot, outcome)
        return await outcome

    def showing(self, session_id: str) -> bool:
        return (
            self.view.isVisible()
            and self.view.window().isActiveWindow()
            and self.view.url().path() == f"/session/{session_id}"
        )

    @Slot(str, bool, object)
    def inspect(
        self, session_id: str, screenshot: bool, outcome: asyncio.Future[str | None]
    ) -> None:
        if outcome.done() or not self.showing(session_id):
            call_in_loop(outcome, resolve, outcome, None)
            return

        def finish(data: object) -> None:
            result = None
            if (
                isinstance(data, str)
                and self.showing(session_id)
                and not outcome.done()
            ):
                result = self.capture() if screenshot else data
            call_in_loop(outcome, resolve, outcome, result)

        self.view.page().runJavaScript(READ_VIEW, finish)

    def capture(self) -> str | None:
        pixmap = self.view.grab()
        if max(pixmap.width(), pixmap.height()) > 1600:
            pixmap = pixmap.scaled(
                1600,
                1600,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        if pixmap.save(buffer, "PNG"):
            return base64.b64encode(buffer.data().data()).decode("ascii")
        return None
