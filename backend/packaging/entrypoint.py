import os
import sys
from pathlib import Path

from verstehen.local import BACKEND_FLAG
from verstehen.pdf import CHILD_FLAG

SERVER_REFUSED = (
    "The desktop app has no server mode. Server mode runs from the server bundle "
    "that Settings → Sync installs on the server."
)


def use_bundled_files() -> None:
    """Point at the files in the bundle; on macOS also add where agent CLIs are installed."""
    os.environ.setdefault("VERSTEHEN_SPA_DIR", str(Path(sys._MEIPASS) / "spa"))
    os.environ.setdefault("VERSTEHEN_ICONS_DIR", str(Path(sys._MEIPASS) / "icons"))
    if sys.platform == "darwin":
        paths = os.get_exec_path() + [
            str(Path.home() / ".local/bin"),
            "/opt/homebrew/bin",
            "/usr/local/bin",
        ]
        os.environ["PATH"] = os.pathsep.join(dict.fromkeys(paths))


def run() -> None:
    if sys.argv[1:2] == [CHILD_FLAG]:
        from verstehen.pdf.child import main as run_pdf_child

        run_pdf_child(*sys.argv[2:])
        return
    if sys.argv[1:2] == [BACKEND_FLAG]:
        if getattr(sys, "frozen", False):
            use_bundled_files()
        from verstehen.local.server import main as run_backend

        sys.exit(run_backend())

    from verstehen.arguments import parse_arguments
    from verstehen.terminal.pty_child import PTY_CHILD_FLAG, exec_on_pty

    if sys.argv[1:2] == [PTY_CHILD_FLAG]:
        exec_on_pty(sys.argv[2:])
        return
    arguments = parse_arguments()
    if arguments.server:
        sys.exit(SERVER_REFUSED)
    if len(sys.argv) == 1:
        arguments.command = "desktop"
    use_bundled_files()
    from verstehen.cli import main

    main(arguments)


if __name__ == "__main__":
    run()
