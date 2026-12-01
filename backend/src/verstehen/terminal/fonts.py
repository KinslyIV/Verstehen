import subprocess
from pathlib import Path

ALLOWED_FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc"})
FONT_MEDIA_TYPES: dict[str, str] = {
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".ttc": "font/collection",
}


def _run_fontconfig(argv: list[str]) -> str | None:
    try:
        result = subprocess.run(
            argv, capture_output=True, text=True, check=False, timeout=10
        )
    except OSError, subprocess.SubprocessError:
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def list_monospace_fonts() -> list[str]:
    """List sorted unique monospace font families reported by fontconfig."""
    output = _run_fontconfig(["fc-list", ":spacing=mono", "family"])
    if not output:
        return []
    families = {
        part.strip()
        for line in output.splitlines()
        for part in line.split(",")
        if part.strip()
    }
    return sorted(families)


def _monospace_font_files() -> set[Path]:
    output = _run_fontconfig(["fc-list", ":spacing=mono", "file"])
    if not output:
        return set()
    files: set[Path] = set()
    for line in output.splitlines():
        raw = line.strip().rstrip(":").strip()
        if not raw:
            continue
        try:
            files.add(Path(raw).resolve())
        except OSError:
            continue
    return files


FONT_STYLE_PATTERNS: dict[str, str] = {
    "regular": "",
    "bold": ":weight=bold",
    "italic": ":slant=italic",
    "bold-italic": ":weight=bold:slant=italic",
}


def _match_font_file(pattern: str) -> Path | None:
    matched = _run_fontconfig(["fc-match", "-f", "%{file}", pattern])
    if not matched or not matched.strip():
        return None
    try:
        candidate = Path(matched.strip()).resolve()
    except OSError:
        return None
    if candidate.suffix.lower() not in ALLOWED_FONT_SUFFIXES:
        return None
    if candidate not in _monospace_font_files() or not candidate.is_file():
        return None
    return candidate


def resolve_font_file(family: str, style: str = "regular") -> Path | None:
    """Resolve a monospace family and style to its allowed font file; None if the style is absent."""
    cleaned = family.strip()
    if not cleaned or cleaned not in set(list_monospace_fonts()):
        return None
    suffix = FONT_STYLE_PATTERNS.get(style)
    if suffix is None:
        return None
    regular = _match_font_file(cleaned)
    if style == "regular" or regular is None:
        return regular
    styled = _match_font_file(cleaned + suffix)
    return None if styled == regular else styled
