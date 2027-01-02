"""Serves marimo's and the math renderers' files, with CDN URLs pointed at local copies."""

import os
import secrets
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from starlette.staticfiles import StaticFiles

# marimo and wigglystuff hardcode these CDN URLs; serve the plugin's own copies instead.
_MATHJAX_CDN = b"https://cdn.jsdelivr.net/npm/mathjax-full@3.2.2/es5/tex-mml-svg.min.js"
_KATEX_CDN = "https://cdn.jsdelivr.net/npm/katex@${KATEX_VERSION}/dist/"


def _localize_widgets(math_root):
    import wigglystuff

    def patch(name, old, new):
        cls = getattr(wigglystuff, name, None)
        raw = getattr(cls, "_esm", "")
        source = raw.read_text(encoding="utf-8") if isinstance(raw, Path) else str(raw)
        if old in source:
            cls._esm = source.replace(old, new)
        else:
            sys.stderr.write(f"[lh-marimo] offline asset patch did not match {name}\n")

    for name in ("TangleLatex", "FormulaAnimation", "FormulaDAG"):
        patch(name, _KATEX_CDN, "${location.origin}" + math_root + "/katex/")
    # The widget's bundled CSS also imports a decorative web font.
    patch(
        "ParallelCoordinates",
        '@import"https://fonts.googleapis.com/css?family=Lato:400,700,400italic&display=swap"',
        "",
    )


def localized_scripts(static_dir, output, math_root):
    """Patched copies of marimo's scripts, by their path under `static_dir`."""
    try:
        _localize_widgets(math_root)
    except Exception as err:
        sys.stderr.write(f"[lh-marimo] offline widget assets unavailable: {err}\n")
    # Real files keep StaticFiles' ETag and range handling. Never edit the package.
    scripts = {}
    output.mkdir(exist_ok=True)
    for path in (static_dir / "assets").glob("index-*.js"):
        body = path.read_bytes()
        # BRIDGE_HTML configures the SVG-only renderer before marimo loads this URL.
        local_url = (math_root + "/mathjax/tex-mml-svg.js").encode()
        localized = body.replace(_MATHJAX_CDN, local_url)
        if localized != body:
            local = output / path.name
            local.write_bytes(localized)
            scripts["assets/" + path.name] = str(local)
    if not scripts:
        sys.stderr.write("[lh-marimo] offline MathJax patch did not match marimo\n")
    return scripts


class SharedStatic(StaticFiles):
    def __init__(self, directory, *, immutable, replaced=None, **kwargs):
        super().__init__(directory=directory, **kwargs)
        self.immutable = immutable
        self.replaced = replaced or {}

    def lookup_path(self, path):
        local = self.replaced.get(path.replace(os.sep, "/"))
        return (local, os.stat(local)) if local else super().lookup_path(path)

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        public = self.immutable and response.status_code in (200, 206, 304)
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if public else "no-store"
        )
        return response


@dataclass(frozen=True)
class PageAssets:
    """Where a notebook page finds marimo's and the math files; the tag is new on every run."""

    asset_root: str
    math_root: str
    marimo_files: Callable[[bool], SharedStatic]
    math_files: Callable[[bool], SharedStatic]


def page_assets(math_dir, scratch):
    """The files a notebook page loads; `scratch` is where the patched scripts are written."""
    import marimo

    tag = f"{marimo.__version__}-{secrets.token_hex(6)}"
    asset_root, math_root = f"/lh-assets/marimo-{tag}", f"/lh-assets/math-{tag}"
    static_dir = Path(marimo.__file__).parent / "_static"
    replaced = localized_scripts(static_dir, scratch, math_root)

    def marimo_files(immutable):
        return SharedStatic(static_dir, immutable=immutable, replaced=replaced)

    def math_files(immutable):
        return SharedStatic(math_dir, immutable=immutable, check_dir=False)

    return PageAssets(asset_root, math_root, marimo_files, math_files)
