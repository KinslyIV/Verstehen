import json
import os
import subprocess
import sys
from pathlib import Path


def run_qt(code: str, tmp_path: Path) -> dict:
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.splitlines()[-1])


SHIMMER = """
import json
import sys
from PySide6.QtWidgets import QApplication, QWidget
from verstehen.desktop import outline

app = QApplication(sys.argv[:1])
window = QWidget()
window.resize(1280, 800)
starting = outline.StartingOutline(window, outline.DARK)
starting.resize(1280, 800)
result = {"name": starting.accessibleName(), "hidden": starting.shimmer.isActive()}
window.show()
result["shown"] = starting.shimmer.isActive()
result["frames_a_second"] = 1000 / starting.shimmer.interval()
starting.hide()
result["hidden_again"] = starting.shimmer.isActive()
outline.reduced_motion = lambda: True
starting.show()
result["reduced_motion"] = starting.shimmer.isActive()
print(json.dumps(result))
"""

THEMES = """
import json
import sys
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication
from verstehen.desktop.outline import DARK, LIGHT, save_theme, saved_theme

app = QApplication(sys.argv[:1])
data = Path(sys.argv[1])

def name() -> str:
    return "light" if saved_theme(data) is LIGHT else "dark"

result = {"first_run": name()}
save_theme(data, "light")
result["light"] = name()
save_theme(data, None)
save_theme(data, "purple")
result["after_junk"] = name()
save_theme(data, "system")
system = app.styleHints().colorScheme()
result["system_follows"] = name() == ("light" if system == Qt.ColorScheme.Light else "dark")
print(json.dumps(result))
"""


def test_the_outline_shimmers_only_while_shown_and_motion_is_welcome(tmp_path: Path):
    result = run_qt(SHIMMER, tmp_path)
    assert result.pop("frames_a_second") <= 30
    assert result == {
        "name": "Starting Verstehen…",
        "hidden": False,
        "shown": True,
        "hidden_again": False,
        "reduced_motion": False,
    }


def test_the_outline_takes_the_theme_the_app_last_used(tmp_path: Path):
    assert run_qt(THEMES, tmp_path) == {
        "first_run": "dark",
        "light": "light",
        "after_junk": "light",
        "system_follows": True,
    }
