"""Adjusts wigglystuff widgets for narrow cards, themes and touch before notebooks load them."""

import re
import sys
from pathlib import Path

try:
    from wigglystuff import TangleLatex as _LHTangleLatex

    _tangle_esm = str(getattr(_LHTangleLatex, "_esm", ""))
    _tangle_old = """  function scheduleSave() {
    clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = null;
      model.save_changes();
    }, 50);
  }"""
    _tangle_new = """  function scheduleSave() {
    if (saveTimer) return;
    saveTimer = setTimeout(() => {
      saveTimer = null;
      model.save_changes();
    }, 35);
  }"""
    # Show "a - 6b" when b is negative, not "a + -6b". A squared number keeps its own sign.
    _tangle_sign = """          parameterTex(name),
        )"""
    _tangle_signed = (
        _tangle_sign
        + r"""
        .replace(/([\w)}\]]\s*)([+-])(\s*(?:\\[,;:!]\s*)*(?:\\textcolor\{[^{}]*\}\{\s*)?\\htmlData\{tangle-param=[\w-]+\}\{)-([^{}]*\})(?!\s*\}?\s*\^)/g,
          (_, before, sign, open, rest) => before + (sign === "+" ? "-" : "+") + open + rest)"""
    )
    for _old, _new in ((_tangle_old, _tangle_new), (_tangle_sign, _tangle_signed)):
        if _tangle_esm.count(_old) == 1:
            _tangle_esm = _tangle_esm.replace(_old, _new)
        else:
            sys.stderr.write("[lh-marimo] TangleLatex patch did not match\n")
    _LHTangleLatex._esm = _tangle_esm
except Exception:
    pass

try:
    from wigglystuff import HeatmapSelect as _LHHeatmap

    _hm_raw = getattr(_LHHeatmap, "_esm", "")
    _hm_esm = (
        _hm_raw.read_text(encoding="utf-8")
        if isinstance(_hm_raw, Path)
        else str(_hm_raw)
    )
    # Draw smaller cells when the card is narrow. Labels stay full size and pointer math stays unscaled.
    _hm_edits = (
        (
            "  function gridWidth() {",
            """  let fit = 1;
  const cellSize = name => model.get(name) * fit;
  function refit() {
    fit = 1;
    draw();
    const room = el.clientWidth;
    if (!room || totalWidth() <= room) return;
    fit = Math.max(0.2, (room - MARGIN.left - MARGIN.right) / gridWidth());
    draw();
  }

  function gridWidth() {""",
        ),
        (
            "  // === EVENT BINDING ===",
            """  window.addEventListener("resize", refit);
  const mounted = new ResizeObserver(() => { if (el.clientWidth) { mounted.disconnect(); refit(); } });
  mounted.observe(el);

  // === EVENT BINDING ===""",
        ),
        (
            '    window.removeEventListener("mouseup", handleUp);',
            """    window.removeEventListener("mouseup", handleUp);
    window.removeEventListener("resize", refit);
    mounted.disconnect();""",
        ),
    )
    if all(_hm_esm.count(old) == 1 for old, _ in _hm_edits):
        _hm_esm = re.sub(
            r'model\.get\("(cell_(?:width|height))"\)', r'cellSize("\1")', _hm_esm
        )
        for _hm_old, _hm_new in _hm_edits:
            _hm_esm = _hm_esm.replace(_hm_old, _hm_new, 1)
        _LHHeatmap._esm = _hm_esm
    else:
        sys.stderr.write("[lh-marimo] HeatmapSelect scaling patch did not match\n")
except Exception:
    pass

try:
    from wigglystuff import ThreeWidget as _LHThree

    _tw_raw = getattr(_LHThree, "_esm", "")
    _tw_esm = (
        _tw_raw.read_text(encoding="utf-8")
        if isinstance(_tw_raw, Path)
        else str(_tw_raw)
    )
    # Shrink the scene to a narrow card instead of cropping it.
    _tw_old = 'function vt(){let T=i.get("width"),'
    if _tw_esm.count(_tw_old) == 1:
        _LHThree._esm = _tw_esm.replace(
            _tw_old,
            'let lhWidth=0;new ResizeObserver(()=>{let w=t.clientWidth;if(!lhWidth)t.dispatchEvent(new CustomEvent("lh-scene",{bubbles:true,composed:true}));if(w&&w!==lhWidth){lhWidth=w;vt()}}).observe(t);t.addEventListener("lh-view-reset",()=>bt());function vt(){let T=Math.min(i.get("width"),t.clientWidth||1/0),',
            1,
        )
    else:
        sys.stderr.write("[lh-marimo] ThreeWidget scaling patch did not match\n")
except Exception:
    pass

try:
    from wigglystuff import ChartPuck as _LHChartPuck

    _puck_make = _LHChartPuck.from_callback.__func__

    def _lh_puck(cls, draw_fn, *args, **kwargs):
        """Draw on the card in its own theme instead of on a white sheet."""
        import marimo as mo

        dark = (mo.query_params().get("theme") or mo.app_meta().theme) == "dark"
        ink, axis, line, pink = (
            ("#F1F5F9", "#B4BAC4", "#94A3B8", "#F472B6")
            if dark
            else ("#18181B", "#52525B", "#626A73", "#BE185D")
        )
        kwargs.setdefault("puck_color", pink)

        def draw(ax, puck):
            ax.figure.set_facecolor("none")
            ax.set_facecolor("none")
            ax.tick_params(colors=axis)
            for spine in ax.spines.values():
                spine.set_color(line)
            draw_fn(ax, puck)
            for text in (ax.title, ax.xaxis.label, ax.yaxis.label, *ax.texts):
                if text.get_color() in ("black", "k"):
                    text.set_color(ink)

        return _puck_make(cls, draw, *args, **kwargs)

    _LHChartPuck.from_callback = classmethod(_lh_puck)
    # Draw sharply on dense screens, and shrink to a narrow card instead of being cropped.
    import wigglystuff.chart_puck as _puck_module

    _pk_raw = _LHChartPuck._esm
    _pk_esm = (
        _pk_raw.read_text(encoding="utf-8")
        if isinstance(_pk_raw, Path)
        else str(_pk_raw)
    )
    _pk_edits = (
        (
            'canvas.width = model.get("width");',
            'const W = model.get("width"), H = model.get("height");canvas.width = W * 2;',
        ),
        (
            'canvas.height = model.get("height");',
            'canvas.height = H * 2;canvas.style.width = W + "px";canvas.style.height = "auto";canvas.style.maxWidth = container.style.maxWidth = "100%";',
        ),
        (
            'const ctx = canvas.getContext("2d");',
            'const ctx = canvas.getContext("2d");ctx.scale(2, 2);',
        ),
        ("ctx.drawImage(chartImage, 0, 0);", "ctx.drawImage(chartImage, 0, 0, W, H);"),
        (
            "x: event.clientX - rect.left,",
            "x: (event.clientX - rect.left) * W / rect.width,",
        ),
        (
            "y: event.clientY - rect.top,",
            "y: (event.clientY - rect.top) * W / rect.width,",
        ),
    )
    _pk_touch = re.compile(r"coords = \{\s*x: event\.touches\[0\]\.clientX[^}]*\};")
    if (
        all(_pk_esm.count(old) == 1 for old, _ in _pk_edits)
        and len(_pk_touch.findall(_pk_esm)) == 2
    ):
        for _pk_old, _pk_new in _pk_edits:
            _pk_esm = _pk_esm.replace(_pk_old, _pk_new)
        _LHChartPuck._esm = _pk_touch.sub(
            "coords = getCanvasCoords(event.touches[0]);", _pk_esm
        )

        def _sharp_png(fig):
            import base64
            import io

            buf = io.BytesIO()
            fig.savefig(
                buf, format="png", dpi=fig.dpi * 2, pil_kwargs={"compress_level": 1}
            )
            return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()

        _puck_module.fig_to_base64 = _sharp_png
    else:
        sys.stderr.write("[lh-marimo] ChartPuck scaling patch did not match\n")
except Exception as _puck_err:
    sys.stderr.write(f"[lh-marimo] ChartPuck theme patch skipped: {_puck_err}\n")
try:
    from wigglystuff import SplineDraw as _LHSplineDraw

    _sd_raw = getattr(_LHSplineDraw, "_esm", "")
    _sd_esm = (
        _sd_raw.read_text(encoding="utf-8")
        if isinstance(_sd_raw, Path)
        else str(_sd_raw)
    )
    _sd_patched = _sd_esm.replace(
        ',z.style("fill",E)', ',z&&z.style("fill",E)', 1
    ).replace(
        ',z.attr("r",Number(b.value)*_()),x&&x.length>0&&H(),O()}let z=w.append("circle")',
        ';if(!z)return;z.attr("r",Number(b.value)*_()),x&&x.length>0&&H(),O()}var z=w.append("circle")',
        1,
    )
    if _sd_patched != _sd_esm:
        _LHSplineDraw._esm = _sd_patched
except Exception:
    pass

try:
    from wigglystuff import (
        CircularRangeSlider as _LHCircularRangeSlider,
    )
    from wigglystuff import (
        CircularSlider as _LHCircularSlider,
    )

    for _cs_cls in (_LHCircularSlider, _LHCircularRangeSlider):
        _cs_raw = getattr(_cs_cls, "_esm", "")
        _cs_esm = (
            _cs_raw.read_text(encoding="utf-8")
            if isinstance(_cs_raw, Path)
            else str(_cs_raw)
        )
        _cs_old = """  function setSingleFromFraction(fraction) {
    const start = model.get("start");
    const stop = model.get("stop");
    const step = model.get("step");
    const raw = fractionToValue(fraction);
    model.set("value", snap(raw, start, stop, step));
    model.save_changes();
  }

  function setRangeFromFraction(which, fraction) {
    const start = model.get("start");
    const stop = model.get("stop");
    const step = model.get("step");
    const raw = fractionToValue(fraction);
    const snapped = snap(raw, start, stop, step);
    const current = model.get("value");
    let lo = current[0];
    let hi = current[1];
    if (which === "low") lo = snapped;
    else hi = snapped;
    model.set("value", [lo, hi]);
    model.save_changes();
  }"""
        _cs_new = """  let saveTimer = null;
  let pendingSave = false;
  let lastSave = 0;
  function scheduleSave(immediate = false) {
    if (immediate) {
      if (saveTimer) { clearTimeout(saveTimer); saveTimer = null; }
      pendingSave = false;
      lastSave = performance.now();
      model.save_changes();
      return;
    }
    const now = performance.now();
    const wait = 55 - (now - lastSave);
    if (wait <= 0) {
      if (saveTimer) { clearTimeout(saveTimer); saveTimer = null; }
      pendingSave = false;
      lastSave = now;
      model.save_changes();
    } else {
      pendingSave = true;
      if (!saveTimer) {
        saveTimer = setTimeout(() => {
          saveTimer = null;
          if (!pendingSave) return;
          pendingSave = false;
          lastSave = performance.now();
          model.save_changes();
        }, wait);
      }
    }
  }

  function setSingleFromFraction(fraction, immediate = false) {
    const start = model.get("start");
    const stop = model.get("stop");
    const step = model.get("step");
    const next = snap(fractionToValue(fraction), start, stop, step);
    if (next === model.get("value")) return;
    model.set("value", next);
    scheduleSave(immediate);
  }

  function setRangeFromFraction(which, fraction, immediate = false) {
    const start = model.get("start");
    const stop = model.get("stop");
    const step = model.get("step");
    const snapped = snap(fractionToValue(fraction), start, stop, step);
    const current = model.get("value");
    let lo = current[0];
    let hi = current[1];
    if (which === "low") lo = snapped;
    else hi = snapped;
    if (lo === current[0] && hi === current[1]) return;
    model.set("value", [lo, hi]);
    scheduleSave(immediate);
  }"""
        if _cs_old in _cs_esm:
            _cs_patched = (
                _cs_esm.replace(_cs_old, _cs_new, 1)
                .replace(
                    "setSingleFromFraction(fraction);",
                    "setSingleFromFraction(fraction, true);",
                    1,
                )
                .replace(
                    '      model.set("value", [newLow, newHigh]);\n      model.save_changes();',
                    '      model.set("value", [newLow, newHigh]);\n      scheduleSave(false);',
                    1,
                )
                .replace(
                    "  function endDrag() {\n    dragging = null;\n    translateState = null;\n  }",
                    "  function endDrag() {\n    if (pendingSave) scheduleSave(true);\n    dragging = null;\n    translateState = null;\n  }",
                    1,
                )
                .replace(
                    '  return () => {\n    window.removeEventListener("mousemove", moveDrag);',
                    '  return () => {\n    if (saveTimer) clearTimeout(saveTimer);\n    window.removeEventListener("mousemove", moveDrag);',
                    1,
                )
            )
            _cs_cls._esm = _cs_patched
except Exception:
    pass
