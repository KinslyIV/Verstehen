"""Attribute idle memory by measuring ever larger programs in fresh processes."""

import json
import shutil
import tempfile
import time
from pathlib import Path
from statistics import median

from bench import environment, processes
from bench.contention import cpu_pressure
from bench.launcher import (
    REPOSITORY,
    App,
    Variant,
    app_environment,
    free_port,
    load_variant,
)
from bench.run import (
    LIFESPAN_LINE,
    SUSPEND_TOLERANCE_SECONDS,
    read,
    suspended_seconds,
    write_json,
)
from bench.sampler import Sampler
from bench.seed import model_script

PYTHON = str(REPOSITORY / "backend" / ".venv" / "bin" / "python")
WAIT = "print('READY', flush=True); import time; time.sleep(600)"
QT_APP = (
    "import sys; from PySide6.QtCore import QTimer, QUrl; "
    "from PySide6.QtWidgets import QApplication, QWidget; app = QApplication(sys.argv); "
)
STEPS = {
    "python": [PYTHON, "-c", WAIT],
    "backend-import": [PYTHON, "-c", "import verstehen.app; " + WAIT],
    "backend-healthy": [str(REPOSITORY / "backend" / ".venv" / "bin" / "verstehen")],
    "pyside-import": [
        PYTHON,
        "-c",
        "import PySide6.QtWidgets, PySide6.QtWebEngineWidgets, PySide6.QtWebEngineCore; "
        + WAIT,
    ],
    "qt-window": [
        PYTHON,
        "-c",
        QT_APP + "w = QWidget(); w.resize(1280, 800); w.show(); "
        "QTimer.singleShot(0, lambda: print('READY', flush=True)); app.exec()",
    ],
    "webengine-blank": [
        PYTHON,
        "-c",
        QT_APP + "from PySide6.QtWebEngineWidgets import QWebEngineView; "
        "w = QWebEngineView(); w.resize(1280, 800); "
        "w.loadFinished.connect(lambda _: print('READY', flush=True)); "
        "w.load(QUrl('about:blank')); w.show(); app.exec()",
    ],
    "full-app": None,
}
READY = {"backend-healthy": '"port"'}
SAMPLES = 3


def measure(step: str, settle: float) -> dict:
    """Start one step, wait until it is ready and settled, and sample its tree."""
    workspace = Path(tempfile.mkdtemp(prefix="verstehen-ladder-"))
    data_dir = workspace / "data"
    data_dir.mkdir()
    script = workspace / "script.json"
    script.write_text(json.dumps(model_script(0)))
    qt = load_variant("qt")
    command = STEPS[step] or qt.command
    env = app_environment(qt, data_dir, script, free_port())
    if step != "full-app":
        env.pop("QTWEBENGINE_REMOTE_DEBUGGING")
    app = App(Variant(step, command, qt.env), env, workspace / "out.log")
    asleep = suspended_seconds()
    app.start()
    try:
        source = (
            data_dir / "logs" / "verstehen.log" if step == "full-app" else app.output
        )
        ready = LIFESPAN_LINE if step == "full-app" else READY.get(step, "READY")
        deadline = time.monotonic() + 90
        while ready not in read(source):
            if app.exit_code() is not None or time.monotonic() > deadline:
                raise RuntimeError(
                    f"{step} did not get ready:\n{read(app.output)[-2000:]}"
                )
            time.sleep(0.05)
        time.sleep(settle)
        sampler = Sampler(app, time.monotonic())
        for _ in range(SAMPLES):
            sampler.take()
            time.sleep(0.5)
        result = sampler.results()
    finally:
        app.stop()
        shutil.rmtree(workspace, ignore_errors=True)
    if suspended_seconds() - asleep > SUSPEND_TOLERANCE_SECONDS:
        raise RuntimeError("the machine was suspended during the measurement")
    return reduce_samples(result, app.pid)


def reduce_samples(result: dict, launched: int) -> dict:
    """Median over the samples of the main process, the tree without the launcher, and the gaps."""
    cmdlines = {int(p): v["cmd"].split() for p, v in result["processes"].items()}
    main = str(launched)
    if processes.is_wrapper(cmdlines.get(launched, [])):
        main = next(p for p, v in result["processes"].items() if v["class"] == "main")
    app = {p for p, v in result["processes"].items() if v["class"] != "launcher"}
    samples = result["samples"]
    return {
        "load": samples[-1]["machine"]["load"],
        "cpu_pressure": cpu_pressure(),
        "main_pss": median(s["procs"].get(main, [0])[0] for s in samples),
        "tree_pss": median(
            sum(m[0] for p, m in s["procs"].items() if p in app) for s in samples
        ),
        "tree_rss": median(
            sum(v for p, v in s["rss"].items() if p in app) for s in samples
        ),
        "processes": len(app),
        "unreadable": sorted(
            {
                Path(result["processes"][p]["cmd"].split()[0]).name
                for s in samples
                for p in s.get("unreadable", [])
                if p in app
            }
        ),
    }


def finished(path: Path, revision: str, settle: float) -> bool:
    """A saved step counts when the same revision and settle time produced it."""
    if not path.exists():
        return False
    saved = json.loads(path.read_text())
    if (saved.get("revision"), saved.get("settle")) != (revision, settle):
        raise SystemExit(
            f"{path} was recorded with another revision or settle time; use a new directory."
        )
    return True


def ladder(runs: int, settle: float, output: Path) -> bool:
    """Every step once per round, so drift spreads over all steps; finished ones are skipped."""
    output.mkdir(parents=True, exist_ok=True)
    revision = environment.git("rev-parse", "HEAD")
    slots = [
        (number, step, output / f"{step}-{number}.json")
        for number in range(runs)
        for step in STEPS
    ]
    pending = [slot for slot in slots if not finished(slot[2], revision, settle)]
    write_json(
        output / "ladder.json", {"steps": list(STEPS), "runs": runs, "settle": settle}
    )
    complete = True
    for number, step, path in pending:
        print(f"ladder {number + 1}/{runs}: {step}", flush=True)
        try:
            saved = {"revision": revision, "settle": settle}
            write_json(path, measure(step, settle) | saved)
        except RuntimeError as error:
            complete = False
            print(f"  failed: {str(error)[:600]}", flush=True)
    return complete
