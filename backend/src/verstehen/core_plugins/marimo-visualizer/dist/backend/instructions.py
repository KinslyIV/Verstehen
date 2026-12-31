"""What the model is told: the standing prompt, widget help and failure hints."""

import re

from .contract import PluginSettings
from .recipes import WIDGET_RECIPES

TRUST_OFF_INSTRUCTIONS = (
    "Local Python execution is off. Use built-in demos or discuss stored source. "
    "Never enable execution or install packages on the learner’s behalf."
)

PREFER_OVER_DEMO = 'ALWAYS call `marimo_visualize` instead of the built-in `demo`, except for 60fps games. Use it when moving something teaches more than words: a parameter to sweep, a process to step, a distribution to sample, a system to simulate, "show me", or confusion about how something behaves. Skip it for definitions, algebra and slips a sentence fixes. One strong lesson per idea. Open it on the question\'s numbers. To reuse it later, call marimo_update_visualizer with new starting numbers; it appears here. Keep `visual` for one static labeled figure.'
ALONGSIDE_DEMO = "Prefer marimo_visualize when reactive Python beats demo."

TEACHER_RULES = r"""Write code as plain Python cells split by "# %%". Imports, wiring, theme and layout are automatic.
A lesson is an instrument to play with, not a page to read. Build it in this order, to fit one screen:
1. lh_title("One question?", r"\blue{y} = \pink{a}x + \teal{b}"): color only terms with a matching trace.
2. One hands-on control. Best: drag the thing itself or the numbers in its formula, eq = lh_formula(r"y = \tangle{a}x", a=(2, 0, 5, 0.1, "pink")), then eq.values["a"]. A formula the learner drags replaces the one in lh_title.
3. Two linked views of a real model, side by side: the thing itself (scene, field, map, 3D) and the curve that explains it, with the current state marked. If two inputs set the outcome, show the whole surface in 3D with the current point on it, beside its slice. Fixed axis ranges.
4. lh_metrics((label, value, unit, note), ...): 3-4 live readings.
5. One sentence with live numbers saying what just happened. Explain the rest in chat.
Never rely on color alone. Local data only.
Before your first lesson, call marimo_widget_help(["example"]) and ask for each CamelCase widget or lh_board you use.
coefficient: lh_formula; angle: CircularSlider; matrix: mo.ui.matrix; else mo.ui.slider
map, geometry: lh_board; point on a chart: ChartPuck; maze: GridDraw; graph: EdgeDraw
clusters, classifier: ScatterWidget; field, kernel: HeatmapSelect; curve: SplineDraw, BezierCurve
surface, landscape, cloud, spatial motion: Plotly 3D or ThreeWidget
algorithm over time: record every state, then one step slider drives both views. Small tree or table by hand: lh_steps beside a chart
images: lh_compare; sound: mo.audio; derivation: FormulaAnimation; prior: TangleDistribution
subgroups: mo.ui.altair_chart; many features: ParallelCoordinates; order: SortableList
Helpers: lh_plotly(fig), lh_line(name), lh_table(rows), lh_altair(chart), lh_palette()["blue"|"pink"|"teal"|"gold"|"purple"|"orange"|"lime"|"fg"|"outline"|"heatmap"]."""

ALIASES = {
    alias: recipe
    for recipe, names in {
        "board": "lhboard drag map",
        "authoring": "cells rules",
        "choose": "choosing pick which visual chart tools",
        "reference": "causal comparison baseline ghost pin snapshot pincurrent",
        "layout": "controldeck tabs accordion",
        "predict": "hint prediction predictobserveexplain poe assessment",
        "offline": "nativeequation",
        "chartpuck": "puck",
        "griddraw": "grid",
        "edgedraw": "graph",
        "scatterwidget": "scatter",
        "heatmapselect": "heatmap microscope fieldmicroscope",
        "playslider": "play",
        "tangledistribution": "distribution",
        "tanglechoice": "choice",
        "altair": "brush altairbrush altairchart",
        "matplotlib": "mpl",
        "formula": "equation latex lhtitle lhformula lhpalette lhline",
        "formulaanimation": "derivation",
        "example": "showcase lesson standard",
        "steps": "lhsteps trace stepper algorithm tree queue stack backprop search step",
        "circularslider": "angle dial circular circularrangeslider",
        "splinedraw": "spline curve bezier beziercurve",
        "threewidget": "three 3d webgl",
        "sortablelist": "sortable rank order",
        "parallelcoordinates": "parallel parcoords",
        "stat": "kpi callout",
        "metrics": "readout readouts lhmetrics",
        "state": "button",
        "perf": "form runbutton cache lazy",
        "table": "lhtable",
        "media": "audio imagecompare compare image",
        "comparator": "lhcompare opticalcompare",
        "equationbench": "rail equationrail livingequation",
        "manipulation": "manipulationtable",
        "transform": "transformbench",
        "scope": "listeningscore crosshair",
        "inputs": "rangeslider dataeditor slider number",
    }.items()
    for alias in names.split()
}

WIDGETS = re.compile(
    r"board|steps|formula|chartpuck|griddraw|edgedraw|scatterwidget|heatmapselect|playslider"
    r"|tangle.*|formulaanimation|circularslider|splinedraw|threewidget|sortablelist|parallelcoordinates"
)


CODE_INSTRUCTIONS = (
    "`marimo_show_notebook` shows an interactive marimo notebook beside the terminal. Write the "
    "notebook as a marimo .py file in the project, then pass its path and a short title. It runs "
    "in the project's environment and is checked first; fix the errors it names and call again "
    "with the same path to update it. Use it when an interactive view explains data or code "
    "better than text. It needs the learner to have turned on Trust local Python execution."
)


def teacher_instructions(settings: PluginSettings) -> str:
    routing = PREFER_OVER_DEMO if settings.prefer_over_demo else ALONGSIDE_DEMO
    return f"{routing}\n{TEACHER_RULES}"


def agent_instructions(settings: PluginSettings) -> str:
    if settings.trust_local_python:
        return teacher_instructions(settings)
    return TRUST_OFF_INSTRUCTIONS


def failure_help(error: str, code: str) -> str:
    """Recipes for what a failed lesson used, so fixing it does not need another help call."""
    wrong_call = re.search(r"TypeError|AttributeError|TraitError|KeyError", error)
    if not wrong_call or "Did you mean" in error:
        return ""
    used = [
        key
        for key in WIDGET_RECIPES
        if WIDGETS.fullmatch(key) and re.search(rf"\b(?:lh_)?{key}\s*[(.]", code, re.I)
    ]
    named = [key for key in used if re.search(rf"(?:lh_)?{key}", error, re.I)]
    picked = named or used
    return f"\n{WIDGET_RECIPES[picked[0]]}" if picked else ""


def widget_help(widgets: list[str] | None = None) -> str:
    keys = [
        re.sub(
            r"[-_ ]",
            "",
            re.sub(r"^@?(wigglystuff\.|mo\.(ui\.)?)", "", name.strip().lower()),
        )
        for name in widgets or []
    ]
    overview = not keys or "all" in keys
    requested = dict.fromkeys(
        ["example", "choose"] if overview else [ALIASES.get(key, key) for key in keys]
    )
    output: list[str] = []
    if overview or any(key not in WIDGET_RECIPES for key in requested):
        output.append(
            f"Available widgets: {', '.join(WIDGET_RECIPES)}. Request names for details."
        )
    output += [WIDGET_RECIPES[key] for key in requested if key in WIDGET_RECIPES]
    return "\n\n".join(output)
