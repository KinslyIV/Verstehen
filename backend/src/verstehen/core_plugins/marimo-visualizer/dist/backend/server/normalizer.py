"""Canonicalizes submitted source: parses, inspects and edits text, never runs it."""

import ast
import bisect
import io
import symtable
import tokenize

from .assembler import assemble
from .helpers import CHART_COLORS, HELPERS
from .notebook_ast import _lh_cell, find_apps, is_attribute, is_run_guard


def _lh_signature(cell, toks, starts, lines):
    i = bisect.bisect_left(starts, (cell.lineno, 0))
    while toks[i].string != "(":
        i += 1
    first, depth, last, kw = toks[i], 1, None, None
    ka = cell.args.kwarg
    if ka:
        # AST columns are bytes; tokenize columns are characters. Match the NAME's precise
        # location (an annotation/default may itself contain an identical **name expression).
        col = len(lines[ka.lineno - 1].encode("utf-8")[: ka.col_offset].decode("utf-8"))
        at = bisect.bisect_left(starts, (ka.lineno, col))
        prev = at - 1
        while prev >= 0 and toks[prev].type in (tokenize.NL, tokenize.COMMENT):
            prev -= 1
        if prev >= 0 and toks[prev].string == "**":
            kw = toks[prev]
    for j in range(i + 1, len(toks)):
        t = toks[j]
        if t.type in (
            tokenize.COMMENT,
            tokenize.NL,
            tokenize.NEWLINE,
            tokenize.INDENT,
            tokenize.DEDENT,
        ):
            continue
        if t.type == tokenize.OP:
            if t.string in ("(", "[", "{"):
                depth += 1
            if t.string in (")", "]", "}"):
                depth -= 1
                if not depth:
                    return first, last, kw
        last = t
    raise ValueError("Cannot locate cell signature")


def _lh_expand(code, notices):
    try:
        tree = ast.parse(code)
        symbols = symtable.symtable(code, "<visualizer>", "exec")
    except (SyntaxError, ValueError):
        return code
    cells = [n for n in tree.body if _lh_cell(n)]
    apps = find_apps(tree)
    if not apps and any(
        s.get_name() == "app" and (s.is_assigned() or s.is_imported())
        for s in symbols.get_symbols()
    ):
        return code  # Unknown factory/conditional/dynamic binding; never overwrite the user's app.
    if not cells and not apps or len(apps) > 1:
        return code
    lines = code.split("\n")
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line) + 1)

    def pos(pair):
        return offsets[pair[0] - 1] + pair[1]

    def line_start(node):
        return offsets[
            min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
            - 1
        ]

    anchor = line_start(cells[0] if not apps else apps[0])
    imports = [
        n
        for n in tree.body
        if isinstance(n, ast.Import)
        and line_start(n) < anchor
        and any(a.name == "marimo" and a.asname in (None, "marimo") for a in n.names)
    ]
    # An existing aliased constructor already has its own import. Prepend marimo only
    # for a new header, or for bare marimo.App with no preceding import.
    implicit = not apps or is_attribute(apps[0].value.func, "marimo", "App")
    head = "import marimo\n\n" if implicit and not imports else ""
    if not apps:
        head += '__generated_with = "0.25.2"\napp = marimo.App(width="full")\n\n\n'
    edits = []
    if head:
        notices.append("added_header")
        edits.append((anchor, head))
    if "lh_" in code and cells:
        tables = {(t.get_lineno(), t.get_name()): t for t in symbols.get_children()}
        defined, used = set(), set()
        toks = starts = None
        for cell in cells:
            st = tables.get((cell.lineno, cell.name))
            if st is None:
                raise ValueError(
                    "Cannot normalize a cell with unsupported type-parameter scope"
                )
            entries = {s.get_name(): s for s in st.get_symbols()}
            nested, stack = set(), [st]
            while stack:
                tab = stack.pop()
                for s in tab.get_symbols():
                    name = s.get_name()
                    if name in HELPERS and s.is_referenced() and s.is_global():
                        if s.is_declared_global():
                            raise ValueError(
                                "An explicit global helper reference cannot be normalized"
                            )
                        nested.add(name)
                stack.extend(tab.get_children())
            missing = []
            for name in HELPERS:
                s = entries.get(name)
                if s and s.is_parameter():
                    used.add(name)
                elif s and s.is_local():
                    defined.add(name)
                elif name in nested:
                    used.add(name)
                    missing.append(name)
            if not missing:
                continue
            if toks is None:
                toks = list(tokenize.generate_tokens(io.StringIO(code).readline))
                starts = [t.start for t in toks]
            first, last, kw = _lh_signature(cell, toks, starts, lines)
            addition = ", ".join(missing)
            a = cell.args
            star = (bool(a.defaults) or bool(a.posonlyargs) or bool(a.kwarg)) and not (
                a.vararg or a.kwonlyargs
            )
            if a.kwarg and kw is None:
                raise ValueError("Cannot locate variadic keyword parameter")
            if kw:
                edits.append((pos(kw.start), ("*, " if star else "") + addition + ", "))
            else:
                at = pos((last or first).end)
                prefix = "" if not last else (" " if last.string == "," else ", ")
                edits.append((at, prefix + ("*, " if star else "") + addition))
        defined.update(
            s.get_name()
            for s in symbols.get_symbols()
            if s.is_assigned() or s.is_imported()
        )
        if (used - defined) & {"lh_title", "lh_formula"}:
            used.add("lh_tint")
        themed = bool(
            (used - defined)
            & {"lh_palette", "lh_tint", "lh_line", "lh_plotly", "lh_mpl", "lh_altair"}
        )
        if themed:
            used.add("lh_dark")
        inject = [n for n in HELPERS if n in used - defined]
        if inject:
            args = "lh_dark" if themed and "lh_dark" in defined else ""
            defs = [HELPERS[n] for n in inject]
            if themed:
                # Do not overwrite a notebook symbol; even a nested author function can reference it.
                from unicodedata import normalize

                taken = {
                    normalize("NFKC", t.string)
                    for t in (
                        toks or tokenize.generate_tokens(io.StringIO(code).readline)
                    )
                    if t.type == tokenize.NAME
                }
                key, i = "lh_chart_colors", 0
                while key in taken:
                    i += 1
                    key = "lh_chart_colors" + str(i)
                defs = [s.replace("_lh_colors", key) for s in [*defs, CHART_COLORS]]
                inject.append(key)
            exported = "(" + inject[0] + ",)" if len(inject) == 1 else ", ".join(inject)
            block = "\n\n\n@app.cell\ndef _(" + args + "):\n" + "\n\n".join(defs)
            block += "\n\n    return " + exported + "\n"
            at = (
                anchor
                if not apps
                else offsets[apps[0].end_lineno - 1]
                + len(lines[apps[0].end_lineno - 1])
            )
            edits.append((at, block))
    if not any(
        is_run_guard(s)
        or (
            isinstance(s, ast.Expr)
            and isinstance(s.value, ast.Call)
            and is_attribute(s.value.func, "app", "run")
        )
        for s in tree.body
    ):
        edits.append((len(code), '\n\nif __name__ == "__main__":\n    app.run()\n'))
        notices.append("added_run_guard")
    chunks, old = [], 0
    for at, text in sorted(edits, key=lambda e: e[0]):
        chunks.extend((code[old:at], text))
        old = at
    return "".join(chunks) + code[old:]


def normalize_source(raw):
    if len(raw.encode("utf-8")) > 200000:
        raise ValueError("Notebook exceeds 200000 bytes")
    code = raw.removeprefix("\ufeff").replace("\r\n", "\n")
    fence, notices = chr(96) * 3, []
    trimmed = code.strip()
    if trimmed.startswith(fence):
        parts = trimmed.split("\n")
        if (
            len(parts) < 2
            or parts[0].rstrip(" \t").lower()
            not in (fence, fence + "py", fence + "python")
            or parts[-1] != fence
            or any(p.lstrip().startswith(fence) for p in parts[1:-1])
        ):
            return code, notices
        code = "\n".join(parts[1:-1])
        notices.append("stripped_fence")
    code = assemble(code, notices)
    code = _lh_expand(code, notices)
    if len(code.encode("utf-8")) > 200000:
        raise ValueError("Normalized notebook exceeds 200000 bytes")
    return code, notices
