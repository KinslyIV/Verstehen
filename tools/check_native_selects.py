import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGINS = ROOT / "backend/src/verstehen/core_plugins"
EXCLUDED = (
    PLUGINS / "drawing-pad/dist/pad/assets",
    PLUGINS / "marimo-visualizer/dist/backend/math/mathjax",
)
SELECT = re.compile(
    r"""<select(?=[\s>/])|\bcreateElement\s*\(\s*['"`]select['"`]|\belement\s*\(\s*[^,]+,\s*['"`]select['"`]""",
    re.IGNORECASE,
)


def main() -> int:
    failed = False
    for path in sorted(PLUGINS.rglob("*")):
        if path.suffix not in {
            ".js",
            ".mjs",
            ".cjs",
            ".jsx",
            ".ts",
            ".tsx",
            ".html",
            ".svelte",
            ".py",
        }:
            continue
        if (
            {"excalidraw-assets", "tests", "__tests__", "node_modules"}.intersection(
                path.parts
            )
            or any(path.is_relative_to(directory) for directory in EXCLUDED)
            or re.search(r"(?:[._](?:test|spec)[._]|^test_)", path.name)
        ):
            continue
        source = path.read_text(encoding="utf-8")
        for match in SELECT.finditer(source):
            line = source.count("\n", 0, match.start()) + 1
            print(
                f"{path.relative_to(ROOT)}:{line}: "
                "Use ctx.ui.mountSelect in plugins or #lib/components/ui/select/ in Svelte."
            )
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
