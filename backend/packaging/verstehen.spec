import re
import sys
import tomllib
from pathlib import Path, PurePosixPath
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules, copy_metadata

root = Path(SPECPATH).parent
spa = root.parent / "app" / "build"
icons = root.parent / "packaging" / "icons"
binaries = []
datas = collect_data_files(
    "verstehen", includes=["store/migrations/*.sql", "teaching/prompts/**/*.md", "terminal/integrations/assets/*"]
)
datas += collect_data_files(
    "verstehen", include_py_files=True, includes=["core_plugins/**/*"],
    excludes=["**/__pycache__/**"],
)
datas += [(str(spa), "spa"), (str(icons), "icons")]
if sys.platform == "darwin":
    datas += [(str(root / "dist" / "server-bundle"), "server-bundle")]
datas += copy_metadata("verstehen", recursive=True)
hiddenimports = collect_submodules("uvicorn") + ["pydantic_ai.mcp"]
if sys.platform == "linux":
    hiddenimports += collect_submodules("dbus_fast")


def kept_submodule(name: str) -> bool:
    """Skip optional CLI submodules that exit on import without extra dependencies."""
    return name != "mcp.cli" and not name.startswith("mcp.cli.")


UNUSED_DATA = {"mcp": ["cli", "cli/*"], "pymupdf": ["mupdf-devel", "mupdf-devel/*"]}

for package in (
    "asyncssh",
    "cryptography",
    "claude_agent_sdk",
    "fastmcp",
    "mcp",
    "pymupdf",
    "resvg_py",
    "segno",
    "websockets",
):
    data, binary, hidden = collect_all(
        package,
        filter_submodules=kept_submodule,
        exclude_datas=UNUSED_DATA.get(package),
    )
    datas += [entry for entry in data if not entry[0].endswith("_bundled/claude")]
    binaries += [entry for entry in binary if not entry[0].endswith("_bundled/claude")]
    hiddenimports += hidden

UNUSED_QT_LIBRARY = re.compile(
    r"libQt6(3D|Charts|Concurrent|DataVisualization|Graphs|Labs|Location|Multimedia|OpenGLWidgets"
    r"|PositioningQuick|Qml(Core|DesignSupport|LocalStorage|Network|XmlListModel)|Quick3D(?!Utils)"
    r"|QuickControls2|QuickDialogs2|QuickEffects|QuickLayouts|QuickParticles|QuickShapes"
    r"|QuickTemplates2|QuickTest|QuickTimeline|QuickVectorImage|RemoteObjects|Scxml|Sensors"
    r"|ShaderTools|SpatialAudio|Sql|StateMachine|Test|TextToSpeech|VirtualKeyboardSettings"
    r"|WaylandCompositor|WebChannelQuick|WebEngineQuick|WebSockets|WebView)\w*\.so"
)
KEPT_LANGUAGES = {"en", "de"}


def shipped(destination: str) -> bool:
    """Drop Qt parts nothing in the app loads: unused libraries, QML, its debugger, other languages."""
    path = PurePosixPath(destination)
    qt = path.parts[2:] if path.parts[:2] == ("PySide6", "Qt") else ()
    if qt[:1] == ("qml",) or qt[:2] == ("plugins", "qmltooling"):
        return False
    in_qt_lib = qt[:1] == ("lib",) or len(path.parts) == 1
    if in_qt_lib and UNUSED_QT_LIBRARY.match(path.name):
        return False
    if qt[:1] == ("translations",) and path.suffix in (".qm", ".pak"):
        locale = path.stem.rsplit("_", 1)[-1] if path.suffix == ".qm" else path.stem
        return locale.split("-")[0] in KEPT_LANGUAGES
    return True


a = Analysis([str(root / "packaging/entrypoint.py")], pathex=[str(root / "src")],
             binaries=binaries, datas=datas, hiddenimports=hiddenimports,
             excludes=["playwright", "mcp.cli"],
             runtime_hooks=[str(root / "packaging/child_hook.py")])
if sys.platform == "linux":
    a.binaries = [entry for entry in a.binaries if shipped(entry[0])]
    a.datas = [entry for entry in a.datas if shipped(entry[0])]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="verstehen",
          console=sys.platform != "darwin")
coll = COLLECT(exe, a.binaries, a.datas, name="verstehen")
if sys.platform == "darwin":
    version = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    app = BUNDLE(coll, name="Verstehen.app", icon=str(icons / "256x256.png"),
                 bundle_identifier="local.verstehen.app", version=version,
                 info_plist={"LSMinimumSystemVersion": "14.0"})
