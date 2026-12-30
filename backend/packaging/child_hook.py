"""PyInstaller's PySide6 hook imports Qt in every process of the app. This one runs before it
and keeps Qt out of the server and PDF child processes, which draw nothing."""

import sys

from verstehen.desktop import SERVER_CHILD_FLAG
from verstehen.pdf import CHILD_FLAG

if sys.argv[1:2] in ([SERVER_CHILD_FLAG], [CHILD_FLAG]):
    sys.modules["PySide6"] = None  # type: ignore[assignment]
