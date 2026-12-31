import math
import subprocess
from dataclasses import dataclass
from pathlib import Path

ALLOWED_FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc"})
FONT_MEDIA_TYPES: dict[str, str] = {
    ".ttf": "font/ttf",
    ".otf": "font/otf",
    ".ttc": "font/collection",
}
FONT_STYLE_PATTERNS: dict[str, str] = {
    "regular": "",
    "bold": ":weight=bold",
    "italic": ":slant=italic",
    "bold-italic": ":weight=bold:slant=italic",
    "medium": ":weight=medium",
    "medium-italic": ":weight=medium:slant=italic",
    "semibold": ":weight=semibold",
    "semibold-italic": ":weight=semibold:slant=italic",
}
BOLD_WEIGHT = 180


@dataclass(frozen=True)
class StyleRange:
    """The fontconfig weights (`minimum` up to, not including, `below`) and slant of a style."""

    minimum: float
    below: float
    italic: bool


STYLE_RANGES = {
    "bold": StyleRange(BOLD_WEIGHT, math.inf, italic=False),
    "italic": StyleRange(0, BOLD_WEIGHT, italic=True),
    "bold-italic": StyleRange(BOLD_WEIGHT, math.inf, italic=True),
    "medium": StyleRange(90, 140, italic=False),
    "medium-italic": StyleRange(90, 140, italic=True),
    "semibold": StyleRange(140, 190, italic=False),
    "semibold-italic": StyleRange(140, 190, italic=True),
}
LIST_FORMAT = "%{file}|%{family}\n"
MATCH_FORMAT = "%{family}|%{index}|%{file}"
QUERY_FORMAT = "%{weight}|%{slant}\n"


@dataclass(frozen=True)
class MonospaceFonts:
    """The monospace families and files fontconfig lists; empty without fontconfig."""

    families: frozenset[str]
    files: frozenset[Path]


@dataclass(frozen=True)
class FontLookup:
    """A known family's file for one style; file is None when the family lacks that style."""

    file: Path | None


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


def _split_families(names: str) -> set[str]:
    return {name.strip() for name in names.split(",") if name.strip()}


def _monospace_fonts() -> MonospaceFonts:
    output = _run_fontconfig(["fc-list", "-f", LIST_FORMAT, ":spacing=mono"]) or ""
    families: set[str] = set()
    files: set[Path] = set()
    for line in output.splitlines():
        file, _, names = line.rpartition("|")
        families |= _split_families(names)
        if file.strip():
            try:
                files.add(Path(file.strip()).resolve())
            except OSError:
                continue
    return MonospaceFonts(frozenset(families), frozenset(files))


def list_monospace_fonts() -> list[str]:
    """List sorted unique monospace font families reported by fontconfig."""
    return sorted(_monospace_fonts().families)


def _file_has_style(file: Path, index: str, style: str) -> bool:
    """Whether the face inside the file itself has the style, not just matched as such."""
    output = _run_fontconfig(["fc-query", "-i", index, "-f", QUERY_FORMAT, str(file)])
    first = output.splitlines()[0].split("|") if output and output.strip() else []
    if len(first) != 2:
        return False
    try:
        weight, slant = float(first[0]), float(first[1])
    except ValueError:
        return False
    wanted = STYLE_RANGES[style]
    return wanted.minimum <= weight < wanted.below and (slant > 0) == wanted.italic


def _is_named_instance(index: str) -> bool:
    """Whether a fontconfig index names an instance of a variable font, kept in its high bits."""
    return index.isdecimal() and int(index) >> 16 > 0


def _match_font_file(
    fonts: MonospaceFonts, family: str, style: str, regular: Path | None = None
) -> Path | None:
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
    if family not in _split_families(families):
        return None
    if candidate.suffix.lower() not in ALLOWED_FONT_SUFFIXES:
        return None
    if candidate not in fonts.files or not candidate.is_file():
        return None
    if candidate == regular and not _is_named_instance(index):
        return None
    if style != "regular" and not _file_has_style(candidate, index, style):
        return None
    return candidate


def resolve_font_file(family: str, style: str = "regular") -> FontLookup | None:
    """Resolve a monospace family and style to its allowed font file; None for an unknown family or style."""
    cleaned = family.strip()
    if style not in FONT_STYLE_PATTERNS:
        return None
    fonts = _monospace_fonts()
    if not cleaned or cleaned not in fonts.families:
        return None
    regular = _match_font_file(fonts, cleaned, "regular")
    if style == "regular":
        return FontLookup(regular) if regular else None
    styled = _match_font_file(fonts, cleaned, style, regular)
    if styled is not None:
        return FontLookup(styled)
    return FontLookup(None) if regular else None
