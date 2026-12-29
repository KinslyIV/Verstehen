"""How late Qt timer callbacks fire while the server's interpreter is busy, one desktop per run.

`python -m experiments.desktop.scripts.split_qt.responsiveness OUT.json` runs both, twice each."""

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from backend.tests.shell.split_support import REPOSITORY
from experiments.desktop.scripts.split_qt.burn import with_burn_route

VARIANTS = ("qt", "split-qt")
KINDS = ("idle", "loop", "c-call")
TICK_MILLISECONDS = 10
BURNS_PER_KIND = 5
SPACING_MILLISECONDS = 2500
SETTLE_MILLISECONDS = 8000
BACKEND = Path(__file__).with_name("burning_backend.py")


def build_shell(variant: str, app: QApplication):
    if variant == "qt":
        from verstehen.desktop import server
        from verstehen.desktop.shell import DesktopShell

        server.uvicorn_config = with_burn_route(server.uvicorn_config)
        return DesktopShell(app)
    from verstehen.desktop.split.shell import SplitShell

    return SplitShell(app, (sys.executable, str(BACKEND)))


def measure(variant: str) -> list[dict]:
    """Tick every 10 ms while the page asks the server to burn CPU, then line the two up."""
    from verstehen.desktop.demo_runner import register_demo_scheme

    register_demo_scheme()
    app = QApplication(sys.argv)
    shell = build_shell(variant, app)
    ticks: list[tuple[float, float]] = []
    armed = [0.0]
    timer = QTimer()
    timer.setTimerType(Qt.TimerType.PreciseTimer)
    timer.setSingleShot(True)
    results: list[dict] = []

    def arm() -> None:
        armed[0] = time.monotonic()
        timer.start(TICK_MILLISECONDS)

    def tick() -> None:
        late = (time.monotonic() - armed[0]) * 1000 - TICK_MILLISECONDS
        ticks.append((armed[0], max(0.0, late)))
        arm()

    timer.timeout.connect(tick)

    def begin() -> None:
        shell.page.runJavaScript("window.burns = []; 0")
        arm()
        jobs = [kind for _ in range(BURNS_PER_KIND) for kind in KINDS]
        for number, kind in enumerate(jobs, start=1):
            script = (
                f"fetch('/api/probe/burn/{kind}', {{method: 'POST'}}).then(r => r.json())"
                f".then(a => window.burns.push({{kind: '{kind}', ...a}})); 0"
            )
            QTimer.singleShot(
                number * SPACING_MILLISECONDS,
                lambda script=script: shell.page.runJavaScript(script),
            )
        QTimer.singleShot((len(jobs) + 2) * SPACING_MILLISECONDS, collect)

    def collect() -> None:
        timer.stop()
        shell.page.runJavaScript("JSON.stringify(window.burns)", finish)

    def finish(encoded: str) -> None:
        for burn in json.loads(encoded):
            late = [
                value
                for moment, value in ticks
                if burn["start"] - TICK_MILLISECONDS / 1000 <= moment <= burn["end"]
            ]
            results.append(
                {
                    "kind": burn["kind"],
                    "seconds": burn["end"] - burn["start"],
                    "late_ms": [round(value, 2) for value in late],
                }
            )
        shell.view.close()

    shell.page.loadFinished.connect(
        lambda _: QTimer.singleShot(SETTLE_MILLISECONDS, begin)
    )
    shell.show()
    shell.start_server()
    app.exec()
    shell.close()
    shell.dispose()
    return results


def summarize(runs: dict[str, list[dict]]) -> dict[str, dict]:
    summary: dict[str, dict] = {}
    for variant, burns in runs.items():
        for kind in KINDS:
            mine = [burn for burn in burns if burn["kind"] == kind]
            late = sorted(value for burn in mine for value in burn["late_ms"])
            summary[f"{variant} {kind}"] = {
                "burns": len(mine),
                "burn_seconds": round(statistics.median(b["seconds"] for b in mine), 2),
                "callbacks_per_burn": statistics.median(
                    len(b["late_ms"]) for b in mine
                ),
                "callbacks_if_never_late": round(
                    statistics.median(b["seconds"] for b in mine)
                    * 1000
                    / TICK_MILLISECONDS
                ),
                "late_ms_median": round(statistics.median(late), 2),
                "late_ms_p95": round(late[int(len(late) * 0.95)], 2),
                "late_ms_max": round(late[-1], 2),
            }
    return summary


def main(output: Path) -> None:
    runs: dict[str, list[dict]] = {variant: [] for variant in VARIANTS}
    with tempfile.TemporaryDirectory(prefix="split-qt-timer-") as scratch:
        script = Path(scratch) / "script.json"
        script.write_text("[]")
        for number, variant in enumerate([*VARIANTS, *VARIANTS[::-1]]):
            done = subprocess.run(
                [sys.executable, "-m", __spec__.name, "--child", variant],
                cwd=REPOSITORY,
                env={
                    **os.environ,
                    "VERSTEHEN_DATA_DIR": f"{scratch}/data-{number}",
                    "VERSTEHEN_FAKE_MODEL_SCRIPT": str(script),
                    "VERSTEHEN_SPA_DIR": str(REPOSITORY / "app" / "build"),
                    "QT_QPA_PLATFORM": "offscreen",
                    "QTWEBENGINE_CHROMIUM_FLAGS": "--disable-gpu --no-sandbox",
                },
                capture_output=True,
                text=True,
                timeout=300,
                check=True,
            )
            runs[variant] += json.loads(done.stdout.splitlines()[-1])
    result = {
        "tick_ms": TICK_MILLISECONDS,
        "cpus": os.cpu_count(),
        "load_average_at_end": os.getloadavg(),
        "summary": summarize(runs),
        "runs": runs,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result) + "\n")
    print(json.dumps(result["summary"], indent=1))


if sys.argv[1] == "--child":
    print(json.dumps(measure(sys.argv[2])))
else:
    main(Path(sys.argv[1]))
