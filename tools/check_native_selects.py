import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCAN_ROOTS = (
    Path("backend/src/verstehen/core_plugins"),
    Path("app/src"),
)
EXCLUDED_DIRS = (
    Path("backend/src/verstehen/core_plugins/drawing-pad/dist/pad/assets"),
    Path(
        "backend/src/verstehen/core_plugins/marimo-visualizer/dist/backend/math/mathjax"
    ),
)
EXTENSIONS = {
    ".js",
    ".mjs",
    ".cjs",
    ".jsx",
    ".ts",
    ".tsx",
    ".html",
    ".svelte",
    ".py",
}
SELECT = re.compile(
    r"""<(?:select|SELECT)(?=[\s>/])|\bcreateElement\s*\(\s*['"`](?i:select)['"`]|\belement\s*\(\s*[^,]+,\s*['"`](?i:select)['"`]"""
)
MESSAGE = "Use ctx.ui.mountSelect in plugins or #lib/components/ui/select/ in Svelte."


def check(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    excluded = tuple(root / directory for directory in EXCLUDED_DIRS)
    for rel_dir in SCAN_ROOTS:
        scan_dir = root / rel_dir
        if not scan_dir.exists():
            continue
        for path in sorted(scan_dir.rglob("*")):
            if path.suffix not in EXTENSIONS:
                continue
            if (
                {
                    "excalidraw-assets",
                    "tests",
                    "__tests__",
                    "node_modules",
                }.intersection(path.parts)
                or any(path.is_relative_to(directory) for directory in excluded)
                or re.search(r"(?:[._](?:test|spec)[._]|^test_)", path.name)
            ):
                continue
            source = path.read_text(encoding="utf-8")
            for match in SELECT.finditer(source):
                line = source.count("\n", 0, match.start()) + 1
                errors.append(f"{path.relative_to(root)}:{line}: {MESSAGE}")
    return errors


def main() -> int:
    errors = check(ROOT)
    for error in errors:
        print(error)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
