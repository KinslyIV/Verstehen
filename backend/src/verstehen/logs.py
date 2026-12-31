import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from verstehen.config import DEMO_LINK_PATH

DEMO_LINK = re.compile(rf"({re.escape(DEMO_LINK_PATH)}/)[^/\s?#\"]+")


DEMO_STATUS = re.compile(rf"^{re.escape(DEMO_LINK_PATH)}/[^/\s?#\"]+/status(\?|$)")


class HideDemoLinks(logging.Filter):
    """Keeps the private token of a demo's browser link out of the access log, and drops the
    link page's status polls, which come every few seconds while the page is open.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            if any(
                isinstance(arg, str) and DEMO_STATUS.match(arg) for arg in record.args
            ):
                return False
            record.args = tuple(
                DEMO_LINK.sub(r"\1…", arg) if isinstance(arg, str) else arg
                for arg in record.args
            )
        return True


HIDE_DEMO_LINKS = HideDemoLinks()


def configure_logging(data_dir: Path, file_name: str = "verstehen.log") -> None:
    """Send this process's logs to a rotating file; no other process may rotate the same one."""
    directory = data_dir / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        directory / file_name,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").addFilter(HIDE_DEMO_LINKS)
