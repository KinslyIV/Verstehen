# ruff: noqa: TID251
import json
import os

from pss import snapshot
from PySide6 import __version__
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtWebEngineCore import qWebEngineChromiumVersion
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication


def main():
    app = QApplication([])
    print(f"PySide6 {__version__}, Chromium {qWebEngineChromiumVersion()}", flush=True)
    view = QWebEngineView()
    view.resize(800, 600)

    def sample():
        print(json.dumps(snapshot(os.getpid()), indent=2), flush=True)
        app.quit()

    view.loadFinished.connect(lambda ok: QTimer.singleShot(3000, sample))
    view.setUrl(QUrl("about:blank"))
    view.show()
    QTimer.singleShot(15000, app.quit)
    app.exec()


if __name__ == "__main__":
    main()
