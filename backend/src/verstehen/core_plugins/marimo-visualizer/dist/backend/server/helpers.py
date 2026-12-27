"""Source of the `lh_*` helpers that normalization copies into a notebook's helper cell."""

from pathlib import Path


def _script(name: str) -> str:
    return Path(__file__).with_name(name).read_text(encoding="utf-8")


HELPERS = {
    "lh_dark": r'''    def lh_dark():
        import marimo as _mo
        return (_mo.query_params().get("theme") or _mo.app_meta().theme) == "dark"''',
    "lh_palette": r"""    def lh_palette():
        return _lh_colors(lh_dark())""",
    "lh_title": r'''    def lh_title(question, latex=""):
        """The lesson's question, then its formula with \\blue{...}, \\pink{...}, \\teal{...}, \\gold{...} matching the charts."""
        import marimo as mo
        parts = [mo.md("### " + question)]
        if latex:
            parts.append(mo.md("$$" + lh_tint(latex) + "$$"))
        return mo.vstack(parts, gap=0.3)''',
    "lh_formula": r'''    def lh_formula(latex, _plain=(), **drag):
        """A formula whose \\tangle{name} numbers drag. Each name=(value, low, high, step[, color]). Numbers in _plain match nothing in the charts, so they stay neutral."""
        import marimo as mo
        from decimal import Decimal
        from wigglystuff import TangleLatex
        p = _lh_colors(lh_dark())
        specs = {}
        for name, (value, low, high, step, *hue) in drag.items():
            digits = max(0, -Decimal(str(step)).normalize().as_tuple().exponent)
            specs[name] = dict(value=value, min_value=low, max_value=high, step=step, digits=digits, pixels_per_step=3, color=p.get(hue[0], hue[0]) if hue and name not in _plain else p["fg"])
        return mo.ui.anywidget(TangleLatex(latex=lh_tint(latex), parameters=specs, theme="dark" if lh_dark() else "light"))''',
    "lh_tint": r"""    def lh_tint(latex):
        p = _lh_colors(lh_dark())
        latex = latex.strip().strip("$").replace(chr(8) + "lue{", chr(92) + "blue{").replace(chr(9) + "eal{", chr(92) + "teal{")
        for name in ("blue", "pink", "teal", "gold", "purple", "orange", "lime"):
            latex = latex.replace(chr(92) + name + "{", chr(92) + "textcolor{" + p[name] + "}{")
        return latex""",
    "lh_line": r"""    def lh_line(label, reference=False, *, color=None, engine="plotly"):
        p = _lh_colors(lh_dark())
        color = p.get(color, color) if color else p["reference" if reference else "active"]
        if engine == "mpl":
            return dict(label=label, color=color, linestyle="--" if reference else "-")
        if engine == "altair":
            return dict(description=label, color=color, strokeDash=[6, 4] if reference else [1, 0])
        if engine == "plotly":
            return dict(name=label, line=dict(color=color, dash="dash" if reference else "solid"))
        raise ValueError("engine must be plotly, mpl or altair")""",
    "lh_plotly": r"""    def lh_plotly(fig, height=360, selectable=False):
        import marimo as mo
        import plotly.io as pio
        layout = fig.layout
        def fill(obj, **defaults):
            obj.update({k:v for k,v in defaults.items() if getattr(obj,k) is None})
        if layout.template == pio.templates["plotly"]:
            dark = lh_dark()
            p = _lh_colors(dark)
            layout.template = "plotly_dark" if dark else "plotly_white"
            fill(layout, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", colorway=p["series"])
            if layout.legend.orientation == "h" and (layout.legend.y or 0) < 0:
                # A legend placed under the plot falls outside the bottom margin, so move it to the top.
                layout.legend.update(x=0, xanchor="left", y=1.02, yanchor="bottom")
            if not any(getattr(layout.legend,k) is not None for k in ("orientation","x","y","xanchor","yanchor")):
                fill(layout.legend, orientation="h", x=0, xanchor="left", y=1.02, yanchor="bottom")
            if layout.title.text:
                fill(layout.title, x=0, xanchor="left", y=0.98, yanchor="top", yref="container")
            fill(layout.font, family="system-ui, sans-serif", size=13, color=p["fg"])
            fill(layout.transition, duration=0)
            fill(layout.hoverlabel, bgcolor=p["deck"], bordercolor=p["outline"])
            fill(layout.hoverlabel.font, color=p["fg"])
            fill(layout, autosize=True, height=height)
            if layout.meta is None or isinstance(layout.meta, dict):
                meta = dict(layout.meta or {})
                meta.setdefault("lhAutoHeight", True)
                meta.setdefault("lhBaseHeight", layout.height or height)
                layout.meta = meta
            has_legend = layout.showlegend is not False and (len(fig.data) > 1 or any(getattr(t, "showlegend", None) is True for t in fig.data))
            if layout.margin.t is not None and layout.title.text and has_legend and layout.margin.t < 70:
                layout.margin.t = 72
            solid = any("scene" in t for t in fig.data)
            fill(layout.margin, l=0 if solid else 56, r=0 if solid else 18, t=72 if layout.title.text else (38 if layout.annotations or layout.showlegend is not False else 12), b=0 if solid else 48)
            for t in fig.data:
                if t.type in ("heatmap", "surface", "contour") and t.colorscale is None and t.coloraxis is None:
                    t.colorscale = p["heatmap"]
                if t.type == "surface" and t.z is not None:
                    # Mesh lines and soft light make the shape readable without turning it.
                    fill(t.lighting, ambient=0.62, diffuse=0.75, specular=0.18, roughness=0.6, fresnel=0.1)
                    for name, size in zip("xy", np.shape(t.z)[::-1]):
                        side, values = getattr(t.contours, name), getattr(t, name)
                        low, high = (0, size - 1) if values is None else (float(np.nanmin(values)), float(np.nanmax(values)))
                        if side.show is None and high > low:
                            side.update(show=True, start=low, end=high, size=(high - low) / 14, color="#16323F" if lh_dark() else "#475569", width=1, highlight=False)
                if t.type == "bar" and t.orientation == "h" and t.textposition == "outside" and t.x is not None and isinstance(t.text, (tuple, list)):
                    # A long label past the end of a long bar would leave the chart. Continue it on the next line.
                    from textwrap import wrap
                    low, high = layout.xaxis.range or (0, max([float(v or 0) for v in t.x], default=0) * 1.15)
                    share = [(float(v or 0) - low) / ((high - low) or 1) for v in t.x]
                    if min(share, default=0) >= 0:
                        t.text = [text if "<" in str(text) else "<br>".join(wrap(str(text), max(10, int((1 - s) * 390 / 7)), break_long_words=False)) for s, text in zip(share, t.text)]
                if t.type == "scatter" and t.fill == "toself" and t.mode is None:
                    # Plotly puts dots on the corners of a short outline.
                    t.mode = "lines"
            heights = [v for t in fig.data if t.type == "surface" and t.z is not None for v in (float(np.nanmin(t.z)), float(np.nanmax(t.z)))]
            for t in fig.data if solid else ():
                if t.name is None and t.hovertemplate is None:
                    fill(t, hoverinfo="x+y+z")
                if t.type == "scatter3d" and heights and t.z is not None and "lines" in (t.mode or "lines") and t.customdata is None and t.hovertemplate is None:
                    # A curve drawn on a surface sinks into it. Lift it a hair, and report its true height.
                    t.update(customdata=[None if v is None else float(v) for v in t.z], z=[None if v is None else v + 0.015 * (max(heights) - min(heights)) for v in t.z],
                             hovertemplate="x: %{x:.3g}<br>y: %{y:.3g}<br>z: %{customdata:.3g}<extra>" + (t.name or "") + "</extra>")
            for scene in fig.select_scenes() if solid else ():
                if scene.camera.eye.x is None:
                    # Off the diagonal, so a curve along x, y or a diagonal is never seen end on.
                    scene.camera.eye = dict(x=0.85, y=-1.86, z=1.0)
                if scene.camera.center.z is None:
                    scene.camera.center = dict(x=0, y=0, z=-0.3 if any(t.type == "surface" for t in fig.data) else -0.14)
                if scene.aspectmode is None and scene.aspectratio.x is None:
                    scene.aspectmode = "manual"
                    scene.aspectratio = dict(x=1.1, y=1.1, z=0.85) if any(t.type == "surface" for t in fig.data) else dict(x=0.88, y=0.88, z=0.88)
                for axis in (scene.xaxis, scene.yaxis, scene.zaxis):
                    # WebGL ignores the alpha in p["grid"], so these lines need a solid color.
                    fill(axis, backgroundcolor=p["deck"], gridcolor="#3B3F47" if lh_dark() else "#D4D4D8", zerolinecolor=p["outline"], showbackground=True, nticks=5)
                    fill(axis.tickfont, size=11)
                    fill(axis.title.font, size=13)
            axes = (*fig.select_xaxes(), *fig.select_yaxes())
            fixed_both = any(getattr(ax, "range", None) is not None for ax in fig.select_xaxes()) and any(getattr(ax, "range", None) is not None for ax in fig.select_yaxes())
            if fixed_both:
                fill(layout.margin, autoexpand=False)
            equal_aspect = any(getattr(ax, "scaleanchor", None) is not None for ax in axes)
            if equal_aspect and isinstance(layout.meta, dict) and layout.meta.get("lhAutoHeight") is not False:
                layout.meta["lhSquare"] = True
            if fixed_both and layout.margin.l and layout.margin.l < 66 and any(ax.title.text and (ax.ticksuffix or "%" in (ax.tickformat or "")) for ax in fig.select_yaxes()):
                layout.margin.l = 66  # "100%" is wider than a plain number and would touch the axis title.
            for axis in axes:
                fill(axis, automargin=not fixed_both, fixedrange=not selectable, gridcolor=p["grid"], zerolinecolor=p["grid"])
                if equal_aspect:
                    fill(axis, constrain="domain")
            if equal_aspect:
                for axis in fig.select_xaxes():
                    fill(axis, constraintoward="left")
        if selectable:
            layout.dragmode = "select"
        else:
            fill(layout, dragmode=False)
        return mo.ui.plotly(fig, config=dict(displayModeBar=False, responsive=True, scrollZoom=False,
                                doubleClick="reset+autosize" if selectable else False))""",
    "lh_mpl": r"""    def lh_mpl(figsize=(5.5, 3.6)):
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        fig = Figure(figsize=figsize, dpi=135, layout="constrained")
        FigureCanvasAgg(fig)
        ax = fig.subplots()
        p = _lh_colors(lh_dark())
        fig.patch.set_alpha(0)
        ax.patch.set_alpha(0)
        ax.set_prop_cycle(color=p["series"])
        ax.tick_params(colors=p["axis"], labelsize=10)
        for label in (ax.xaxis.label, ax.yaxis.label, ax.title):
            label.set_color(p["fg"])
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("bottom", "left"):
            ax.spines[side].set_color(p["outline"])
        return fig, ax""",
    "lh_altair": r"""    def lh_altair(chart):
        from altair import Undefined
        p = _lh_colors(lh_dark())
        defaults = dict(background="transparent", font="system-ui, sans-serif",
            axis=dict(labelColor=p["axis"], titleColor=p["fg"], labelFontSize=13,
                      tickColor=p["outline"], domainColor=p["outline"], gridColor=p["grid"]),
            legend=dict(orient="bottom", labelColor=p["axis"], titleColor=p["fg"], labelFontSize=13),
            title=dict(color=p["fg"]), view=dict(stroke=None), mark=dict(color=p["active"]),
            range=dict(category=p["series"]))
        for k,v in (chart.config.to_dict() if chart.config is not Undefined else {}).items():
            defaults[k] = {**defaults[k], **v} if isinstance(defaults.get(k),dict) and isinstance(v,dict) else v
        return chart.configure(**defaults)""",
    "lh_metrics": r"""    def lh_metrics(*items):
        from html import escape
        import marimo as mo
        if len(items) == 1 and (not isinstance(items[0], tuple) or not items[0] or isinstance(items[0][0], tuple)):
            items = items[0]
        rows = []
        for item in items:
            label, value, *details = (escape(str(field)) for field in item)
            unit = f' <span style="font-size:0.85rem;font-weight:400;opacity:0.72">{details[0]}</span>' if details else ""
            note = f'<span style="display:block;font-size:0.78rem;font-weight:400;opacity:0.70;white-space:nowrap;overflow:hidden;text-overflow:ellipsis" title="{details[1]}">{details[1]}</span>' if len(details) > 1 else ""
            rows.append(
                '<div style="min-width:0;overflow-wrap:anywhere">'
                f'<dt style="font-size:0.78rem;opacity:0.72;font-weight:500">{label}</dt>'
                '<dd style="margin:0;font-size:1.25rem;font-weight:600;font-variant-numeric:tabular-nums">'
                f'{value}{unit}{note}</dd></div>')
        # Four readings sit in one row or two by two, three in one row or stacked: never a lone leftover.
        column = {4: "clamp(25% - 1rem, (36rem - 100%) * 999, 50% - 0.7rem)", 3: "clamp(33% - 1rem, (24rem - 100%) * 999, 100%)"}.get(len(rows), "min(100%, 9.5rem)")
        return mo.Html(
            f'<dl style="display:grid;grid-template-columns:repeat(auto-fit,minmax({column}, 1fr));'
            'gap:0.75rem 1.25rem;margin:0;padding-top:0.75rem;'
            'border-top:1px solid color-mix(in srgb, currentColor 16%, transparent)">'
            + "".join(rows) + "</dl>")""",
    "lh_table": r"""    def lh_table(data, **options):
        import marimo as mo
        defaults = dict(show_data_types=False, show_download=False, show_search=False,
                        show_column_summaries=False, selection=None)
        if "pagination" not in options:
            try:
                if isinstance(data, dict):
                    rows = next((len(v) for v in data.values() if not isinstance(v, (str, bytes))), 0)
                else:
                    rows = len(data)
                if rows <= 12:
                    defaults["pagination"] = False
            except TypeError:
                pass
        return mo.ui.table(data, **(defaults | options))""",
    "lh_pane": r"""    def lh_pane(el, side="left", *, width=None):
        import marimo as mo
        if side not in ("left", "right"):
            raise ValueError("side must be 'left' or 'right'")
        limit = f"width:{width};max-width:100%;" if width else ""
        return mo.Html(f'<div data-lh-pane="{side}" style="min-width:0;max-width:100%;{limit}">{mo.as_html(el).text}</div>')""",
    "lh_compare": r"""    def lh_compare(before, after, *, before_label="Original", after_label="After", value=50.0):
        import base64, io, anywidget, marimo as mo, numpy as np, traitlets
        from PIL import Image
        def _uri(arr):
            buf = io.BytesIO()
            Image.fromarray(np.asarray(arr, dtype=np.uint8)).save(buf, format="PNG", compress_level=1)
            return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        b_arr = np.asarray(before, dtype=np.uint8)
        h, w = int(b_arr.shape[0]), int(b_arr.shape[1])
        class _LHCompare(anywidget.AnyWidget):
            before_src = traitlets.Unicode("").tag(sync=True)
            after_src = traitlets.Unicode("").tag(sync=True)
            before_label = traitlets.Unicode("Original").tag(sync=True)
            after_label = traitlets.Unicode("After").tag(sync=True)
            aspect = traitlets.Unicode("3 / 2").tag(sync=True)
            position = traitlets.Float(50.0).tag(sync=True)
            def set_after(self, img, label=None):
                self.after_src = _uri(img)
                if label is not None:
                    self.after_label = str(label)
            _esm = (
                'export function render({ model, el }) {'
                'const box = document.createElement("div"); box.className = "lh-smooth-compare";'
                'box.style.cssText = "position:relative;width:100%;max-height:min(62vh,540px);aspect-ratio:" + (model.get("aspect") || "3 / 2") + ";margin-inline:auto;overflow:hidden;border-radius:6px;user-select:none;touch-action:none;background:#0f172a;";'
                'const afterImg = document.createElement("img"), beforeImg = document.createElement("img");'
                'for (const img of [afterImg, beforeImg]) { img.draggable = false; img.style.cssText = "position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block;pointer-events:none;"; }'
                'const line = document.createElement("div"); line.style.cssText = "position:absolute;top:0;bottom:0;width:2px;background:rgba(255,255,255,0.88);pointer-events:none;transform:translateX(-1px);";'
                'const knob = document.createElement("div"); knob.textContent = "‹ ›"; knob.style.cssText = "position:absolute;top:50%;transform:translate(-50%,-50%);padding:3px 7px;border-radius:999px;background:rgba(15,23,42,0.82);color:#f8fafc;border:1px solid rgba(255,255,255,0.5);font:600 12px/1 system-ui,sans-serif;pointer-events:none;";'
                'const tagCss = "position:absolute;bottom:8px;padding:2px 7px;border-radius:4px;background:rgba(15,23,42,0.72);color:#f1f5f9;font:500 11px/1.3 system-ui,sans-serif;pointer-events:none;";'
                'const lTag = document.createElement("span"), rTag = document.createElement("span");'
                'lTag.style.cssText = tagCss + "left:8px;"; rTag.style.cssText = tagCss + "right:8px;";'
                'const slider = document.createElement("input"); slider.type = "range"; slider.min = "0"; slider.max = "100"; slider.step = "0.5";'
                'slider.setAttribute("aria-label", "Before and after comparison position");'
                'slider.style.cssText = "position:absolute;inset:0;width:100%;height:100%;margin:0;opacity:0;cursor:ew-resize;";'
                'let pos = Number(model.get("position") ?? 50);'
                'const applyPos = v => { pos = Math.max(0, Math.min(100, Number(v))); beforeImg.style.clipPath = "inset(0 " + (100 - pos) + "% 0 0)"; line.style.left = pos + "%"; knob.style.left = pos + "%"; slider.value = String(pos); };'
                'slider.addEventListener("input", () => applyPos(slider.value));'
                'slider.addEventListener("change", () => { model.set("position", pos); model.save_changes(); });'
                'box.append(afterImg, beforeImg, line, knob, lTag, rTag, slider); el.replaceChildren(box);'
                'beforeImg.src = model.get("before_src") || ""; afterImg.src = model.get("after_src") || "";'
                'lTag.textContent = model.get("before_label") || "Original"; rTag.textContent = model.get("after_label") || "After"; applyPos(pos);'
                'let seq = 0;'
                'const onAfter = () => { const next = model.get("after_src"); if (!next) return; const id = ++seq; const p = new Image(); p.src = next; (p.decode ? p.decode() : Promise.resolve()).catch(() => {}).then(() => { if (id === seq) afterImg.src = next; }); };'
                'const onLabel = () => { rTag.textContent = model.get("after_label") || "After"; };'
                'model.on("change:after_src", onAfter); model.on("change:after_label", onLabel);'
                'return () => { model.off("change:after_src", onAfter); model.off("change:after_label", onLabel); }; }'
            )
        return mo.ui.anywidget(_LHCompare(before_src=_uri(b_arr), after_src=_uri(after), before_label=str(before_label), after_label=str(after_label), aspect=f"{w} / {h}", position=float(value)))""",
    "lh_board": r'''    def lh_board(points=None, boxes=None, *, xlim=(0, 10), ylim=(0, 10), snap=None, label="Drag board"):
        import base64, io, anywidget, marimo as mo, numpy as np, traitlets
        from PIL import Image
        class _LHBoard(anywidget.AnyWidget):
            points = traitlets.Dict().tag(sync=True)
            boxes = traitlets.List().tag(sync=True)
            view = traitlets.Dict().tag(sync=True)
            layers = traitlets.Dict().tag(sync=True)
            def draw(self, lines=(), heat=None, colors=None):
                """Redraw paths and the background in place; the board itself is never rebuilt."""
                src = ""
                if heat is not None:
                    z = np.asarray(heat, float)
                    # A yes/no region is a quiet tint; a field uses the full range.
                    stops = colors or [[0, "#0b0f16"], [1, "#1f4a5c"]] if colors or len(np.unique(z)) < 3 else [[0, "#0b0f16"], [0.02, "#213350"], [0.6, "#107d88"], [1, "#75e2bc"]]
                    low, high = float(np.nanmin(z)), float(np.nanmax(z))
                    t = np.nan_to_num((z - low) / max(high - low, 1e-12))
                    rgb = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for _, c in stops], float)
                    img = np.stack([np.interp(t, [s for s, _ in stops], rgb[:, k]) for k in range(3)], -1)
                    buf = io.BytesIO()
                    Image.fromarray(img[::-1].astype(np.uint8)).save(buf, format="PNG")
                    src = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
                self.layers = dict(heat=src, lines=[dict(
                    x=np.asarray(l["x"], float).round(3).tolist(), y=np.asarray(l["y"], float).round(3).tolist(),
                    color=l.get("color", "#f472b6"), width=float(l.get("width", 3)),
                    dash=bool(l.get("dash")), dots=bool(l.get("dots"))) for l in lines])
            _esm = '''
    + "'''"
    + ""
    + _script("board.js")
    + r"""
'''
        xs, ys, half = [float(a) for a in xlim], [float(a) for a in ylim], (snap or 0) / 2
        view = dict(xlim=xs, ylim=ys, snap=snap, label=label, reach=[xs[0] + half, xs[1] - half, ys[0] + half, ys[1] - half])
        return mo.ui.anywidget(_LHBoard(points={str(k): [float(a) for a in p] for k, p in (points or {}).items()},
            boxes=[[float(a) for a in b] for b in boxes or []], view=view, layers={}))""",
    "lh_steps": r'''    def lh_steps(graph=None, *, levels=(), pos=None, axes=None):
        """Record steps with add(...), then show the result. Omitted state carries over; everything is copied."""
        import json, anywidget, marimo as mo, numpy as np, traitlets
        def names(value):
            if isinstance(value, str) and value not in known and value and all(c in known for c in value):
                return list(value)  # "SAG" means S, A, G
            return [] if value is None or value == "" else [str(value)] if isinstance(value, (str, int)) else sorted(map(str, value)) if isinstance(value, (set, frozenset)) else [str(v) for v in value]
        def plain(value):
            if isinstance(value, np.generic):
                value = value.item()
            if isinstance(value, float) and not np.isfinite(value):
                return "NaN" if value != value else "∞" if value > 0 else "−∞"
            return value if isinstance(value, (int, float)) and not isinstance(value, bool) else str(value)
        if graph:
            links = [(str(a), str(b), str(plain(cost)) if isinstance(cost, (str, int, float, np.number)) else None) for a, out in graph.items()
                for b, cost in (out.items() if isinstance(out, dict) else ((b, None) for b in out))]
            ids = list(dict.fromkeys([str(a) for a in graph] + [n for a, b, _ in links for n in (a, b)]))
            missing = [n for n in ids if pos and n not in {str(p) for p in pos}]
            if missing:
                raise ValueError(f"lh_steps: pos has no place for {', '.join(missing)}")
        known = ids if graph else []
        def layout(self, text):
            kids = {n: [b for a, b, _ in links if a == n] for n in ids}
            into = [b for _, b, _ in links]
            tops = [n for n in ids if n not in into] or ids[:1]
            # A plain chain reads left to right.
            tree = len(tops) == 1 and len(set(into)) == len(into) == len(ids) - 1 and any(len(k) > 1 for k in kids.values())
            tagged = tree and any(f["tag"] for f in self.frames)
            depth, line = {}, [(n, 0) for n in tops]
            for n, d in line:
                if n not in depth:
                    depth[n] = d
                    line += [(k, d + 1) for k in kids[n]]
            for n in ids:
                depth.setdefault(n, 0)
            size = {n: max(34, 9 * max(map(len, text[n])) + 16, *(7 * len(f["tag"].get(n, "")) + 16 for f in self.frames if tagged)) for n in ids}
            spot = {}
            if pos:
                xs, ys = zip(*pos.values())
                spot = {str(n): (40 + 460 * (x - min(xs)) / max(max(xs) - min(xs), 1e-9), 24 + 260 * (max(ys) - y) / max(max(ys) - min(ys), 1e-9)) for n, (x, y) in pos.items()}
            elif tree:
                edge = [0]
                def place(n):
                    if kids[n]:
                        at = [place(k) for k in kids[n]]
                        x = (at[0] + at[-1]) / 2
                    else:
                        x = edge[0] + size[n] / 2 + 10
                        edge[0] += size[n] + 20
                    spot[n] = (x, 24 + 84 * depth[n])
                    return x
                place(tops[0])
            else:
                rows = {}
                for n in ids:
                    rows.setdefault(depth[n], []).append(n)
                most = max(map(len, rows.values()))
                for d, row in rows.items():
                    for i, n in enumerate(row):
                        spot[n] = (44 + 118 * d, 24 + 88 * (i + (most - len(row)) / 2))
            return dict(nodes=[dict(id=n, text=n, x=spot[n][0], y=spot[n][1], w=size[n], tag=tagged and any(n in f["tag"] for f in self.frames)) for n in ids], edges=links, tree=tree, tagged=tagged)
        class _LHSteps(anywidget.AnyWidget):
            trace = traitlets.Dict().tag(sync=True)
            _esm = r'''
    + "'''"
    + ""
    + _script("steps.js")
    + r"""
'''
        class _LHTrace:
            def __init__(self):
                self.frames = []
            def add(self, say, *, on=None, done=None, cut=None, hide=None, path=None, tag=None, label=None, vars=None, lists=None, grids=None, mark=None, ask=None):
                old = self.frames[-1] if self.frames else dict(done=[], cut=[], hide=[], tag={}, label={}, vars={}, lists={}, grids={})
                new = dict(say=str(say), ask=ask and str(ask), on=names(on), path=names(path),
                    done=old["done"] if done is None else names(done), cut=old["cut"] if cut is None else names(cut), hide=old["hide"] if hide is None else names(hide),
                    tag={**old["tag"], **{str(k): str(plain(v)) for k, v in (tag or {}).items()}},
                    label={**old["label"], **{str(k): str(plain(v)) for k, v in (label or {}).items()}},
                    vars={**old["vars"], **{str(k): plain(v) for k, v in (vars or {}).items()}},
                    lists={**old["lists"], **{str(k): [plain(x) for x in v] for k, v in (lists or {}).items()}},
                    grids={**old["grids"], **{str(k): [[plain(x) for x in r] for r in np.atleast_2d(np.asarray(v, dtype=object))] for k, v in (grids or {}).items()}},
                    mark={str(k): [[None if a is None else int(a) for a in m] if isinstance(m, (tuple, list)) else int(m) for m in (v if isinstance(v, (list, set)) else [v])] for k, v in (mark or {}).items()})
                lost = [n for n in [*new["on"], *new["path"], *new["done"], *new["cut"], *new["hide"], *new["tag"], *new["label"]] if n not in known] if graph else []
                lost += [n for n in new["mark"] if n not in new["lists"] and n not in new["grids"]]
                if lost:
                    raise ValueError(f"lh_steps: '{lost[0]}' is not in this drawing. Known: {', '.join([*known, *new['lists'], *new['grids']][:20])}")
                if len(self.frames) >= 300:
                    raise ValueError("lh_steps: more than 300 steps. Use a smaller example or record only the important steps.")
                self.frames.append(new)
                return self
            def _display_(self):
                # A control can leave the algorithm nothing to do; show that instead of an error.
                if not self.frames:
                    self.add("No steps to show for this setting.")
                drawing = layout(self, {n: {f["label"].get(n, n) for f in self.frames} for n in known}) if graph else None
                return mo.ui.anywidget(_LHSteps(trace=dict(graph=drawing, levels=[str(v) for v in levels], axes={str(k): [str(a) for a in v] for k, v in (axes or {}).items()}, frames=self.frames)))
        return _LHTrace()""",
    "lh_scatter_xy": r"""    def lh_scatter_xy(w):
        import numpy as np
        if not w.data:
            return np.empty((0, 2), float)
        return np.asarray([[p["x"], p["y"]] for p in w.data], dtype=float)""",
    "lh_graph_from": r"""    def lh_graph_from(w):
        import networkx as nx
        graph = nx.DiGraph() if getattr(w, "directed", True) else nx.Graph()
        graph.add_nodes_from(w.names)
        graph.add_edges_from((e["source"], e["target"]) for e in w.links)
        return graph""",
}

CHART_COLORS = r"""    def _lh_colors(dark):
        row = ("#141414 #222428 #F1F5F9 #B4BAC4 #94A3B8 #60A5FA #F472B6 #2DD4BF #C084FC #FBBF24 #FB923C #A3E635" if dark else
               "#FCFCFA #F1F2F3 #18181B #52525B #626A73 #1D4ED8 #BE185D #0F766E #7E22CE #854D0E #C2410C #3F6212")
        stage, deck, fg, axis, outline, blue, amber, green, purple, coral, orange, lime = row.split()
        mb, ma, mg = ("#93C5FD", "#F9A8D4", "#5EEAD4") if dark else (blue, amber, green)
        grid = "rgba(255,255,255,0.08)" if dark else "rgba(15,23,42,0.08)"
        heat = [[0,"#151822"],[0.32,"#1e3a5f"],[0.68,"#2dd4bf"],[1,"#fbbf24"]] if dark else "Cividis"
        return dict(stage=stage, deck=deck, fg=fg, axis=axis, outline=outline, grid=grid, heatmap=heat,
                    active=blue, reference=amber, series=[blue,amber,green,coral,purple,orange,lime], scalar="cividis",
                    blue=blue, pink=amber, teal=green, gold=coral, purple=purple, orange=orange, lime=lime, amber=amber, green=green, coral=coral,
                    text_blue=blue, text_amber=amber, text_green=green,
                    math_blue=mb, math_amber=ma, math_green=mg)"""
