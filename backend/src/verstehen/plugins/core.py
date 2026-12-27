from pathlib import Path

CORE_PLUGINS_DIRECTORY = Path(__file__).resolve().parents[1] / "core_plugins"
CORE_PLUGINS = {
    "drawing-pad": CORE_PLUGINS_DIRECTORY / "drawing-pad",
    "marimo-visualizer": CORE_PLUGINS_DIRECTORY / "marimo-visualizer",
    "mcp-servers": CORE_PLUGINS_DIRECTORY / "mcp-servers",
}
