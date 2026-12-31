"""`python -I -X utf8 main.py PORT INCLUDE_CODE TTL MATH_DIR CAPABILITY`, cwd = data dir.
CAPABILITY `-` reads LH_MARIMO_CAPABILITY; LH_MARIMO_SECRET is required. On stdin,
`Q` stops cleanly (exit 73) and EOF stops with exit 1, so keep it open.
`main.py project ...` serves one project's notebooks instead (see `project_app.py`)."""

import importlib.util
import sys
from pathlib import Path

PACKAGE = "lh_marimo_server"


def load_package() -> None:
    """Import this folder under its own name, so notebooks cannot see its modules."""
    root = Path(__file__).resolve().parent
    spec = importlib.util.spec_from_file_location(
        PACKAGE, root / "__init__.py", submodule_search_locations=[str(root)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE] = module
    spec.loader.exec_module(module)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    load_package()
    if sys.argv[1:2] == ["project"]:
        importlib.import_module(f"{PACKAGE}.project_app").main(sys.argv[2:])
    else:
        # The offline guard goes in first, so it covers marimo and everything it imports.
        importlib.import_module(f"{PACKAGE}.offline")
        importlib.import_module(f"{PACKAGE}.app").main(sys.argv[1:])
