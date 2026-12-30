"""Spike: the window's cost as a QWebEngineView against a QML WebEngineView in a QQuickView.
`show widgets|quick` opens one window on a static page; `bench --out FILE` alternates the two
on the headless compositor and records PSS+SwapPss of every process, in MB."""

import argparse
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

VARIANTS = ("widgets", "quick")
QML = """
import QtQuick
import QtWebEngine

WebEngineView {
    property string script
    backgroundColor: "#09090b"
    onLoadingChanged: info => {
        if (info.status === WebEngineView.LoadSucceededStatus) runJavaScript(script)
    }
}
"""
# Scrolls the whole page down and back, so both variants have drawn the same tiles.
SCROLL = """
let y = 0, step = 240;
const tick = () => {
  y += step; scrollTo(0, y);
  if (y >= document.body.scrollHeight - innerHeight) step = -step;
  if (y > 0) requestAnimationFrame(tick); else console.log('scrolled');
};
requestAnimationFrame(tick);
"""


def page_html() -> str:
    block = (
        "<h2>Step {n}: the secant slope</h2><p>"
        + "The average rate of change approaches the derivative as h goes to zero. " * 8
        + "</p><pre><code>def secant(f, x, h):\n    return (f(x + h) - f(x)) / h</code></pre>"
        "<div class=card>Which value does 2x + h approach?</div>"
    )
    body = "".join(block.replace("{n}", str(n)) for n in range(1, 41))
    style = (
        "body{margin:0 auto;max-width:720px;padding:24px;background:#09090b;color:#e4e4e7;"
        "font:15px/1.6 sans-serif}pre{background:#18181b;padding:12px;border-radius:8px}"
        ".card{border:1px solid #3f3f46;border-radius:12px;padding:16px}"
    )
    return f"<!doctype html><meta charset=utf-8><style>{style}</style>{body}"


def show(variant: str, page: Path, profile_dir: Path) -> int:
    from PySide6.QtCore import QUrl
    from PySide6.QtWidgets import QApplication

    from verstehen.desktop.shell import configure_heap_limits, expose_page_gc

    configure_heap_limits()
    expose_page_gc()
    if variant == "quick":
        from PySide6.QtWebEngineQuick import QtWebEngineQuick

        QtWebEngineQuick.initialize()
    app = QApplication(sys.argv[:1])
    url = QUrl.fromLocalFile(str(page))
    if variant == "widgets":
        from PySide6.QtGui import QColor
        from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
        from PySide6.QtWebEngineWidgets import QWebEngineView

        profile = QWebEngineProfile("spike", app)
        profile.setPersistentStoragePath(str(profile_dir))
        profile.setCachePath(str(profile_dir / "cache"))
        web = QWebEnginePage(profile, app)
        web.setBackgroundColor(QColor("#09090b"))
        web.loadFinished.connect(lambda _: web.runJavaScript(SCROLL))
        view = QWebEngineView()
        view.setPage(web)
        view.resize(1280, 800)
        view.show()
        web.load(url)
    else:
        from PySide6.QtGui import QColor
        from PySide6.QtQml import QQmlComponent, QQmlEngine
        from PySide6.QtQuick import QQuickView

        view = QQuickView()
        view.setColor(QColor("#09090b"))
        view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
        engine: QQmlEngine = view.engine()
        component = QQmlComponent(engine)
        component.setData(QML.encode(), QUrl())
        item = component.createWithInitialProperties({"script": SCROLL})
        if item is None:
            raise SystemExit(component.errorString())
        view.setContent(QUrl(), component, item)
        view.resize(1280, 800)
        view.show()
        item.setProperty("url", url)
    return app.exec()


def smaps_by_name(pid: int) -> dict[str, float]:
    """The largest mappings of a process, PSS+SwapPss in MB summed by name."""
    totals: dict[str, int] = {}
    name = "?"
    for line in Path(f"/proc/{pid}/smaps").read_text().splitlines():
        head = line.split()
        if "-" in head[0] and not head[0].endswith(":"):
            name = head[5].rsplit("/", 1)[-1] if len(head) > 5 else "[anonymous]"
        elif head[0] in ("Pss:", "SwapPss:"):
            totals[name] = totals.get(name, 0) + int(head[1])
    largest = sorted(totals.items(), key=lambda item: -item[1])[:12]
    return {name: round(kib / 1024, 1) for name, kib in largest}


def bench(out: Path, pairs: int) -> None:
    from bench.processes import ProcessTree, read_memory
    from memory_bench import GATE, gpu_kib, group_of, pressure

    runs: dict[str, list[dict]] = {variant: [] for variant in VARIANTS}
    for index in range(pairs):
        for variant in VARIANTS if index % 2 == 0 else VARIANTS[::-1]:
            subprocess.run([str(GATE)], check=True, stdout=subprocess.DEVNULL)
            with tempfile.TemporaryDirectory(prefix="vspike-") as folder:
                page = Path(folder) / "page.html"
                page.write_text(page_html())
                before = pressure()
                log = Path(folder) / "stderr.log"
                with log.open("wb") as stderr:
                    process = subprocess.Popen(
                        [sys.executable, __file__, "show", variant, str(page), folder],
                        stderr=stderr,
                    )
                    tree = ProcessTree(process.pid)
                    try:
                        time.sleep(12)
                        pids = [process.pid, *tree.read()]
                        memory = {}
                        for pid in pids:
                            if found := read_memory(pid):
                                group = group_of(pid, process.pid)
                                used = (found.pss + found.swap) / 1024
                                memory[group] = round(memory.get(group, 0) + used, 1)
                        run = {
                            "memory": memory,
                            "total": round(sum(memory.values()), 1),
                            "gpu": round(sum(map(gpu_kib, pids)) / 1024, 1),
                            "window_mappings": smaps_by_name(process.pid),
                            "windows": window_sizes(),
                            "before": before,
                            "after": pressure(),
                        }
                        screenshot(out.with_name(f"{out.name}-{variant}.png"))
                    finally:
                        process.terminate()
                        process.wait(timeout=10)
                run["stderr"] = log.read_text(errors="replace")[-1500:]
                runs[variant].append(run)
                print(variant, run["total"], run["gpu"], run["memory"], flush=True)
    out.with_suffix(".json").write_text(json.dumps(runs, indent=1) + "\n")
    lines = ["PSS+SwapPss, MB. Raw pairs as widgets -> quick; median difference."]
    for key in ("total", "gpu", "window", "renderer", "zygote"):
        values = [
            [run.get(key, run["memory"].get(key, 0)) for run in runs[variant]]
            for variant in VARIANTS
        ]
        deltas = [after - before for before, after in zip(*values)]
        shown = " | ".join(f"{a:6.1f} {b:6.1f}" for a, b in zip(*values))
        lines.append(f"{key:9} | {shown} | {statistics.median(deltas):+6.1f}")
    lines.append(f"window: {runs['widgets'][0]['windows']}")
    out.with_suffix(".txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def window_sizes() -> list:
    """The size and scale the compositor gave the window, to show what was measured."""
    root = Path(os.environ["WAYLAND_DISPLAY"]).parent
    env = os.environ | {"XDG_RUNTIME_DIR": str(root)}
    found = []
    for what, keys in (
        ("clients", ("size",)),
        ("monitors", ("width", "height", "scale")),
    ):
        output = subprocess.run(
            ["hyprctl", "-i", "0", what, "-j"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        ).stdout
        found += [{key: item[key] for key in keys} for item in json.loads(output)]
    return found


def screenshot(path: Path) -> None:
    subprocess.run(["grim", "-s", "0.5", str(path)], check=False, timeout=10)


def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("show")
    one.add_argument("variant", choices=VARIANTS)
    one.add_argument("page", type=Path)
    one.add_argument("profile", type=Path)
    many = commands.add_parser("bench")
    many.add_argument("--out", type=Path, required=True)
    many.add_argument("--pairs", type=int, default=3)
    args = parser.parse_args()
    if args.command == "show":
        sys.exit(show(args.variant, args.page, args.profile))
    bench(args.out, args.pairs)


if __name__ == "__main__":
    main()
