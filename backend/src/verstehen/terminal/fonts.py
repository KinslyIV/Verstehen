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
BOLD_WEIGHT = 180
STYLE_FLAGS = {
    "bold": (True, False),
    "italic": (False, True),
    "bold-italic": (True, True),
}
MATCH_FORMAT = "%{family}|%{index}|%{file}"
QUERY_FORMAT = "%{weight}|%{slant}\n"


def _file_has_style(file: Path, index: str, style: str) -> bool:
    """Whether the face inside the file is itself bold or italic, not just matched as such."""
    output = _run_fontconfig(["fc-query", "-i", index, "-f", QUERY_FORMAT, str(file)])
    first = output.splitlines()[0].split("|") if output and output.strip() else []
    if len(first) != 2:
        return False
    try:
        weight, slant = float(first[0]), float(first[1])
    except ValueError:
        return False
    return (weight >= BOLD_WEIGHT, slant > 0) == STYLE_FLAGS[style]


def _match_font_file(family: str, style: str) -> Path | None:
    """The file fontconfig picks for the style, only when its family fits and the file has the style."""
    output = _run_fontconfig(
        ["fc-match", "-f", MATCH_FORMAT, family + FONT_STYLE_PATTERNS[style]]
    )
    parts = output.strip().split("|", 2) if output else []
    if len(parts) != 3 or not parts[2]:
        return None
    families, index, file = parts
    try:
        candidate = Path(file).resolve()
    except OSError:
        return None
    if family not in {name.strip() for name in families.split(",")}:
        return None
    if candidate.suffix.lower() not in ALLOWED_FONT_SUFFIXES:
        return None
    if candidate not in _monospace_font_files() or not candidate.is_file():
        return None
    if style != "regular" and not _file_has_style(candidate, index, style):
        return None
    return candidate


def resolve_font_file(family: str, style: str = "regular") -> Path | None:
    """Resolve a monospace family and style to its allowed font file; None if the style is absent."""
    cleaned = family.strip()
    if not cleaned or cleaned not in set(list_monospace_fonts()):
        return None
    if style not in FONT_STYLE_PATTERNS:
        return None
    styled = _match_font_file(cleaned, style)
    if style == "regular" or styled is None:
        return styled
    return None if styled == _match_font_file(cleaned, "regular") else styled
