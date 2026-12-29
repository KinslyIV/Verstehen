"""`python -m verstehen.desktop.split`: the window with its server in a child process."""

import logging

from verstehen.config import resolve_data_dir
from verstehen.desktop.shell import run_desktop
from verstehen.desktop.split.shell import SplitShell


def log_to_file() -> None:
    """The shell's own log, beside the server's; two processes must not rotate one file."""
    directory = resolve_data_dir(create=False) / "logs"
    try:
        directory.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(
            filename=directory / "desktop.log",
            level=logging.INFO,
            format="%(asctime)s %(levelname)s %(name)s %(message)s",
        )
    except OSError:
        logging.getLogger(__name__).warning("Cannot write %s", directory)


log_to_file()
raise SystemExit(run_desktop(SplitShell))
