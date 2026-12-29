# CEF Python desktop feasibility

## Split-backend shell trial

The CEF trial uses the same built SPA and split backend as the Qt experiment. The CEF venv
contains the pinned browser wheel and Pydantic for the split channel. The server runs in
`backend/.venv`. The two unsandboxed Qt variants launch that venv's Python directly so all
three trial commands start at the Python shell. The older `qt` and `split-qt` variant files
still include a resident `uv run` wrapper. Include equivalent wrappers on both sides when
measuring sandbox cost.

From the checkout root, set up the app and CEF venv once:

```sh
uv sync --project backend --locked
npm ci --prefix app
npm run build --prefix app
experiments/desktop/cef/setup.sh
```

On an x86-64 Arch laptop with a logged-in Wayland session, run
`experiments/desktop/cef/laptop-check.sh`. The wheel uses system X11, NSS, AT-SPI, CUPS,
Pango and graphics libraries. Pass a results directory as the first argument to override
the default under `experiments/desktop/results/laptop/`. The check tests native
Wayland with `DISPLAY` unset, probes namespace sandbox startup on `about:blank` with the pinned
private hook and setuid sandbox disabled, then captures the real trial window via CDP. The
shell uses XWayland in that session. The report includes Chromium's GPU feature status,
WebGL2 availability, device pixel ratio and the CSS viewport.

The shell requires a temporary `VERSTEHEN_DATA_DIR` and a fake-model script from the checkout
or the same temporary workspace as the data directory. It saves its profile under
`<data dir>/cef`. For a manual fixture launch:

```sh
VERSTEHEN_DATA_DIR="$(mktemp -d)" \
  VERSTEHEN_FAKE_MODEL_SCRIPT=app/verify/scripts/question-probe-answer.json \
  experiments/desktop/cef/.venv/bin/python experiments/desktop/cef/shell.py
```

CDP is off by default. Set `QTWEBENGINE_REMOTE_DEBUGGING` to a port to enable it on loopback.
The trial uses a 1280×800 native X11 window. CEF's X11 size and Qt's logical size can diverge
on a scaled display, so compare the recorded viewport and device pixel ratio before using
laptop results. File, folder and note pickers and demo verification return
`not available in the CEF trial`. Previously prepared demo cards render from their normal
iframe. The current benchmark calls the demo builder's verifier, so that phase needs a
shared prepared-card workload to compare the two shells. Keep demo build times out of this
comparison. Native downloads and the Qt startup and recovery overlays are absent from this
trial.

### Browser flags

All three trials use `--no-sandbox`, `--js-flags=--expose-gc`,
`--renderer-process-limit=1`, `--disable-back-forward-cache`,
`--disable-background-networking`, `--disable-component-update`,
`--disable-extensions` and `--disable-sync`. The explicit CEF-only switches are
`--ozone-platform=x11` and `--disk-cache-size=8388608`. Qt chooses the display backend
through Qt and caps the HTTP cache through its profile API. Both use the same CDP
environment variable and glibc arena and trim defaults in the variant files or Qt shell.
Qt disables its native PDF viewer, browser plugins and DNS prefetch via its page API.
CEF disables downloads in its settings and leaves the app's PDF.js viewer available.

Chromium 147 (CEF) and Chromium 140 (QtWebEngine) add their own switches and use different
process layouts. The Pixal results include the observed per-process command lines. On
Xvfb CEF disabled GPU compositing and started a network-service utility process. Qt
enabled its in-process network and tracing services. These engine defaults affect PSS.
See the [Pixal trial results](../results/pixal/2026-12-29-cef-shell/) for smoke evidence,
rough PSS and the observed child flag differences.

## Feasibility gate

**The replacement gate fails at this pin.** A standalone X11 window and a
sandboxed renderer worked on Pixal. Enabling the sandbox needed a private Python hook and
Pixal's existing setuid helper. The bindings lack the opaque demo scheme and isolated demo
storage, and the wheel embeds Chromium 147 while Linux stable is 159. The real app rendered
a scripted lesson, graph and PDF in CEF. Xvfb blocked xterm WebGL2 and xterm used its DOM renderer.

| Gate | Result | Evidence |
| --- | --- | --- |
| Python 3.14 and Linux x86-64 wheel | Pass | CPython 3.14.10 imported and ran `147.0.dev1324`, bundling CEF `147.0.10+gd58e84d` and Chromium `147.0.7727.118`. Wheel 174,829,026 bytes. Installed package 563,233,040 apparent bytes, approximately 537 MiB. [Version header](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/version/cef_version_linux.h#L38-L49) |
| Sandbox using the normal Python API | Fail | Omitted, `False`-equivalent string `"false"` and `None` all left a renderer switch. Both bare `--no-sandbox` and `--no-sandbox=false` disabled the sandbox. [Default](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L644-L653) · [Switch serialization](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/command_line.pyx#L17-L31) |
| Sandbox using the private Python hook and an existing setuid helper | Pass | With `--enable-sandbox`, renderer argv omitted `--no-sandbox`, `/proc` reported `Seccomp: 2` and `NoNewPrivs: 1`, and `chrome://sandbox` reported SUID, PID and network namespaces, and Seccomp filtering. |
| Sandbox via user namespaces on Pixal | Fail | `unshare -Ur true` failed writing `uid_map`. With the private hook and `--disable-setuid-sandbox`, CEF aborted with `No usable sandbox!`. Arch remains untested. |
| Standalone X11 window | Pass | `CreateBrowserSync(window_title=…)` returned XID `0x200003` and loaded `about:blank` under Xvfb from Python without a GUI toolkit wrapper. The CEF Views example is commented out. [Python window creation](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L758-L806) · [Linux window info](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/window_info.pyx#L86-L104) |
| Native Wayland window | Fail in source, runtime unknown | `ozone-platform=wayland` is accepted as a switch. This binding's native window path constructs `CefWindowX11` even with no parent. Laptop command below. [Native window delegate](https://github.com/chromiumembedded/cef/blob/d58e84d17dd3f646c906ac633156cd0ec46638e9/libcef/browser/native/browser_platform_delegate_native_linux.cc#L44-L90) |
| Real app | Pass for lesson, KaTeX, PDF.js and graph. Fail for WebGL2 on Xvfb | Separately launched desktop backend, HttpOnly Strict token cookie acknowledged before navigation, one scripted turn, painted graph canvas, selectable PDF text and KaTeX. The browser logged `WebGL2 blocklisted` and xterm printed through its DOM renderer. |
| Memory | Pass for an unsandboxed blank control, unknown for sandboxed totals | One paired blank sample was about 335 MiB CEF and 324 MiB Qt. Procfs denied PSS for sandboxed children of both engines on both workloads. |
| Maintenance | Fail for current Chromium stable tracking | Two November 2026 releases with Chromium 147. Linux Chrome stable on 29 December 2026 was 159.0.8154.112. |

## Run the probes

From the repository root, create a separate environment and download the Linux asset from
the [v147.0.dev1324 release](https://github.com/cztomczak/cefpython/releases/tag/v147.0.dev1324).

```sh
cef=experiments/desktop/cef
uv venv --python 3.14 "$cef/.venv"
wheel=cefpython3-147.0.dev1324-cp310.cp311.cp312.cp313.cp314-cp310.cp311.cp312.cp313.cp314-manylinux_2_34_x86_64.whl
curl -fL "https://github.com/cztomczak/cefpython/releases/download/v147.0.dev1324/$wheel" -o "$cef/.venv/$wheel"
printf '%s  %s\n' 29a583c423c565d871cde4a00a47cc6939ff3ada0a6e2640322ea6dd8a39ce83 "$cef/.venv/$wheel" | sha256sum -c
uv pip install --python "$cef/.venv/bin/python" "$cef/.venv/$wheel"
"$cef/.venv/bin/python" -c 'from cefpython3 import cefpython; print(cefpython.GetVersion())'
du -sb "$cef/.venv/lib/python3.14/site-packages/cefpython3"
xvfb-run -a -s '-screen 0 1280x800x24' "$cef/.venv/bin/python" "$cef/probe.py"
xvfb-run -a "$cef/.venv/bin/python" "$cef/probe.py" --no-sandbox-value false
xvfb-run -a "$cef/.venv/bin/python" "$cef/probe.py" --no-sandbox-value none
```

The wheel digest matched GitHub's asset metadata. Source was checked out at
`9a2bfd919f1aa47d3b8a2f816cdd9a342d7e11dc`, the release tag. The blank probe loads
`about:blank` and Chromium's built-in `chrome://sandbox` only.

### Sandbox

`Initialize` copies caller switches into `g_commandLineSwitches`, then calls `setdefault`.
The serializer appends a valueless switch for a falsy value. Chromium's zygote uses switch
presence. `command_line_args_disabled` applies to incoming command-line arguments and
does not remove the switches appended by the binding callback. [Binding initialization](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L445-L472) · [Binding app callback](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/app.pyx#L7-L11) · [Chromium zygote](https://github.com/chromium/chromium/blob/147.0.7727.118/content/browser/zygote_host/zygote_host_impl_linux.cc#L86-L139)

`g_commandLineSwitches` is a Python-visible module global. The probe temporarily replaces
it with a dict subclass whose `setdefault("no-sandbox", …)` restores the plain dict
without the switch, before CEF initializes. This worked on the released wheel with the
existing Pixal helper at `/snap/chromium/current/usr/lib/chromium-browser/chrome-sandbox`
(mode `4555`, owner root). A maintained binding fix starts with removing the single
`setdefault("no-sandbox", "")` line and updating its explanatory comment. That source
change requires rebuilding the binding wheel. The Python experiment did not require a
rebuild or a change to the system. [Module global](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L296-L304) · [Linux settings and initialization](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L646-L701)

```sh
unshare -Ur true
xvfb-run -a "$cef/.venv/bin/python" "$cef/probe.py" --enable-sandbox --namespace-only
CHROME_DEVEL_SANDBOX=/snap/chromium/current/usr/lib/chromium-browser/chrome-sandbox \
  xvfb-run -a "$cef/.venv/bin/python" "$cef/probe.py" --enable-sandbox
```

| Probe | Renderer argv | Renderer status | `chrome://sandbox` |
| --- | --- | --- | --- |
| Default or explicit `None` | `--no-sandbox` | Seccomp 0, NoNewPrivs 1, same user and PID namespace as browser | Layer 1 None, no PID or network namespaces, Seccomp-BPF No |
| Explicit `"false"` | `--no-sandbox=false` | Seccomp 0, NoNewPrivs 1, same user and PID namespace as browser | Same results |
| Python hook, namespace only | Startup abort | No renderer | N/A |
| Python hook, existing helper | No `no-sandbox` switch | Seccomp 2, NoNewPrivs 1, nested `NSpid` such as `366123  11`. Renderer user namespace symlink denied. | Layer 1 SUID, PID and network namespaces Yes, Seccomp-BPF Yes, adequately sandboxed |

Pixal is Ubuntu 24.04.5 with `kernel.apparmor_restrict_unprivileged_userns=1`.
`unshare --user true` can succeed here while setting up the mapped namespace fails.
Chromium 147 prefers a usable unprivileged user namespace and falls back to the helper.
A helper is therefore unnecessary on a host where the namespace sandbox actually starts.
The Arch laptop needs that runtime check. [Chromium selection logic](https://github.com/chromium/chromium/blob/147.0.7727.118/content/browser/zygote_host/zygote_host_impl_linux.cc#L107-L139)

### Windowing on the laptop

After installing the wheel, run from a Wayland session. The first command tests native
Wayland with `DISPLAY` unset. The second runs the XWayland control and verifies the
namespace sandbox without a setuid helper.

```sh
experiments/desktop/cef/wayland.sh
experiments/desktop/cef/.venv/bin/python experiments/desktop/cef/probe.py --enable-sandbox --namespace-only
```

The native CEF path is X11 at the pin. A native Wayland result would need an operational
top-level Views path or another window path. After the namespace check, verify fractional
and mixed-monitor scale, IME composition, xterm WebGL2, and repeat the app workload and
memory sampling on the laptop. The app smoke script accepts the same fake-model fixture
and same build on either engine.

## Binding coverage

Pass in this table means the binding exposes the needed operation. Runtime confirmation
is called out where available. Verstehen behavior comes from
[the shell](../../../backend/src/verstehen/desktop/shell.py),
[demo runner](../../../backend/src/verstehen/desktop/demo_runner.py), and
[folder picker](../../../backend/src/verstehen/desktop/folder_picker.py).

| Need | Result | Pinned binding evidence |
| --- | --- | --- |
| HttpOnly Strict cookie before first load | Pass with a caveat | `SetHttpOnly` and `SetSameSite` exist. `SetCookie` posts asynchronously with a null completion callback. A binding-only bootstrap would need to observe it through `VisitUrlCookies` before navigating, or expose completion. The app probe used an acknowledged CDP `Network.setCookie` and confirmed the flags with `Network.getCookies`. [cookie.pyx](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cookie.pyx#L242-L258) · [SameSite enum](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/extern/cef/cef_cookie.pxd#L21-L27) |
| Main-frame navigation veto | Pass | `OnBeforeBrowse` can return true and provides a frame with `IsMain()`. [request handler](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/handlers/request_handler.pyx#L62-L94) · [frame](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/frame.pyx#L230-L232) |
| Popup handling | Pass | `OnBeforePopup` exposes the target and can veto. Redirecting allowed URLs or handing off belongs to the shell. [lifespan handler](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/handlers/lifespan_handler.pyx#L62-L90) |
| Download path and cancel | Partial | C++ calls `Continue(suggested_name, true)` to request Chromium's own save dialog and logs completion/cancellation. Python only gets the global `downloads_enabled` setting. An app-selected path and cancellation policy need bindings. [download handler](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/client_handler/download_handler.cpp#L9-L44) |
| Native file/folder dialogs | Fail | No `RunFileDialog` wrapper or Python dialog callback for the app's pickers in `src/`. Built-in dialogs initiated by Chromium do not expose this call to the app. [Browser wrapper](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/browser.pyx#L301-L774) |
| JavaScript result for close | Pass with a caveat | `ExecuteJavascript` returns void. `JavascriptBindings.SetFunction` gives an async JS→Python result channel, demonstrated by the sandbox report. A close handshake around `window.saveNotesForClose()` and its completion/error states remains to be tested. [execute](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/browser.pyx#L409-L411) · [bindings](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/javascript_bindings.pyx#L29-L35) |
| Clipboard write | Unknown in app | Browser setting controls JavaScript clipboard access. Test the app's `navigator.clipboard.writeText` under its normal origin, permissions and user activation. [clipboard and DOM paste settings](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/settings.pyx#L191-L204) |
| Opaque `verstehen-demo:` scheme | Fail | No `AddCustomScheme` or `RegisterSchemeHandlerFactory` wrapper in `src/`. The resource handler wrapper does not register a scheme. [resource handler](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/handlers/request_handler.pyx#L139-L180) |
| Request blocking per browser | Partial | `OnBeforeResourceLoad` can return true to cancel. It continues when Chromium supplies no browser or frame, leaving no binding-level veto for such requests. [Python handler](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/handlers/request_handler.pyx#L99-L135) · [CEF return mapping](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/client_handler/resource_request_handler.cpp#L21-L31) |
| Isolated in-memory demo context alongside the app profile | Fail | Even `unique_request_context_per_browser` passes the global context as the storage-sharing parent. No per-browser request context settings or cache path in `CreateBrowserSync`. A separate process could have an in-memory global cache and still needs the scheme and blocking behavior. [CreateBrowserSync contexts](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L828-L853) |
| Hidden/offscreen rendering | Pass in source | `SetAsOffscreen`, `windowless_rendering_enabled`, `GetViewRect` and `OnPaint` expose a rendering path for a browser without a visible window. [window info](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/window_info.pyx#L170-L180) · [render callbacks](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/browser.pyx#L259-L270) |
| Console capture | Pass | Per-browser `OnConsoleMessage` yields level, message, source and line. [display handler](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/handlers/display_handler.pyx#L109-L135) |
| Optional CDP port, off by default | Pass with explicit configuration | Stock binding default `0` chooses a random port. The probe maps absent `QTWEBENGINE_REMOTE_DEBUGGING` to `-1` to disable it. With port 29480 set, `ss -ltnp` showed `127.0.0.1:29480` and `curl http://127.0.0.1:29480/json/version` returned Chrome/147 and protocol 1.3. [Default](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L528-L529) · [Port mapping](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L598-L608) |
| `js-flags=--expose-gc` | Pass | Raw switch appeared in renderer argv. The binding also maps `javascript_flags`. [settings.pyx](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/settings.pyx#L78-L81) |
| Persistent profile | Pass in source | `cache_path` and `root_cache_path` map to CEF. Real production profile migration was outside this gate. [settings.pyx](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/settings.pyx#L49-L57) |
| Window icon, title and close | Partial | The binding sets initial Linux title using X11 and exposes title notifications, `DoClose`, `OnBeforeClose` and the XID. No Linux icon setter or complete async application close flow was found. [title](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L892-L901) · [close](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/handlers/lifespan_handler.pyx#L108-L125) · [XID](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/browser.pyx#L492-L499) |
| IME | Unknown | The native window is CEF's own. The Python wrapper exposes key events but no `ImeSetComposition` or `ImeCommitText` for offscreen use. Native IME needs compositor testing. [Browser input](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/browser.pyx) |
| High DPI | Unknown for native mixed monitors | OSR `GetScreenInfo` accepts `device_scale_factor`. Native monitor transitions and fractional scaling need a laptop run. [render handler](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/handlers/render_handler.pyx#L118-L150) |
| Default-browser handoff | Pass in source | Python's `webbrowser.open` can be called for URLs the shell rejects in its navigation/popup handlers. Verify the actual desktop default on the laptop. |

## App and rough PSS

Run the sandboxed CEF app smoke after building `app/build`. The app uses the stock
desktop-mode `DesktopServer` in a separate Python process and the checked-in
`question-probe-answer.json`. The smoke waits for CEF's internal sandbox report and
Seccomp evidence, sets the cookie before navigation, then sends one lesson prompt.
Graph, file and terminal checks use disposable data. The stock Qt control rendered those same views and also
fell back to xterm's DOM renderer. The CEF app smoke exited normally. The stock Qt
control reached the external timeout during shutdown after rendering. CEF emitted
unclassified V8 stack traces during the graph-to-Code transition and completed the
remaining assertions. The sandboxed CEF blank probe exited with status 0 after SIGTERM,
and `ss -ltnp` found no listening TCP socket with debugging disabled.

```sh
uv sync --project backend --locked
npm ci --prefix app
npm run build --prefix app
CHROME_DEVEL_SANDBOX=/snap/chromium/current/usr/lib/chromium-browser/chrome-sandbox \
  xvfb-run -a -s '-screen 0 1280x800x24' "$cef/app.sh" cef
xvfb-run -a -s '-screen 0 1280x800x24' "$cef/app.sh" qt
```

The backend-only control returned SPA 200, unauthenticated sessions 403, authenticated
health 200 and the scripted question in the stream. `backend_check.py` reproduces this
with `VERSTEHEN_DATA_DIR` set to a fresh directory, `VERSTEHEN_SPA_DIR=app/build` and
`VERSTEHEN_FAKE_MODEL_SCRIPT=app/verify/scripts/question-probe-answer.json`.

Pixal, CPython 3.14.10, Xvfb software display. The blank windows were 800×600 on a 1280×800
display. The sampler reads `smaps_rollup` concurrently across one snapshot of each
browser process tree, three seconds after blank load or after the question became visible.
The independent CEF backend is outside the browser tree. A missing child value makes
the total unavailable.

| Workload | CEF 147 | PySide6 6.12 / QtWebEngine Chromium 140 |
| --- | ---: | ---: |
| `about:blank`, explicitly unsandboxed diagnostic | 343,034 KiB (335.0 MiB) | 331,785 KiB (324.0 MiB) |
| `about:blank`, sandboxed with existing helper | Unavailable | Unavailable |
| Real app with scripted lesson, sandboxed | Unavailable | Unavailable |

An earlier stock CEF blank run on the default Xvfb screen measured 237,205 KiB
(231.6 MiB). Host load and Xvfb settings varied. Treat the pair as a diagnostic only.
Raw process samples, sandbox output and screenshots are in
[the Pixal results folder](../results/pixal/2026-12-29-cef/).
The Qt blank control used the following commands. Pixal required XCB runtime libraries
from Ubuntu packages (`libxkbcommon-x11-0`, `libxcb-cursor0`, `libxcb-icccm4`,
`libxcb-util1`, `libxcb-image0`, `libxcb-keysyms1`, `libxcb-render-util0`,
`libxcb-shape0`, and `libxcb-xkb1`). The packages were extracted with `dpkg-deb -x`
into the experiment directory and loaded through `LD_LIBRARY_PATH`.

```sh
xvfb-run -a -s '-screen 0 1280x800x24' backend/.venv/bin/python "$cef/qt_blank.py"
QTWEBENGINE_DISABLE_SANDBOX=1 QTWEBENGINE_CHROMIUM_FLAGS=--js-flags=--expose-gc \
  xvfb-run -a -s '-screen 0 1280x800x24' backend/.venv/bin/python "$cef/qt_blank.py"
```

## Release and maintenance

The [releases API](https://api.github.com/repos/cztomczak/cefpython/releases?per_page=5)
lists v66.1 on 16 February 2021, v147.0.dev1264 on 3 November 2026 and v147.0.dev1324
on 24 November 2026. These are two previews 21 days apart after a gap of nearly six
years. Both ship Chromium 147. Google's [Linux stable version API](https://versionhistory.googleapis.com/v1/chrome/platforms/linux/channels/stable/versions/all/releases?filter=endtime%3Dnone&order_by=version%20desc&page_size=5)
returned 159.0.8154.112. There is no observed cadence of Chromium security updates
for these wheels.

Czarek Tomczak is listed as core developer and published the wheels. The releases
credit Ted (`linesight`) for the CEF 147 revival, new CMake/CI build and follow-up
fixes. The [tag comparison](https://api.github.com/repos/cztomczak/cefpython/compare/v147.0.dev1264...v147.0.dev1324)
lists 31 commits attributed to `cztomczak` and 29 to `linesight`. The release says
GitHub Actions built the wheels from `9a2bfd9`. The [Linux workflow](https://github.com/cztomczak/cefpython/blob/9a2bfd9/.github/workflows/ci-linux.yml#L25-L124)
downloads the matching prebuilt CEF distribution and builds the Python bindings.

Release targets are Linux x86-64 (`manylinux_2_34`), Windows x86-64 (10+), and
Apple Silicon arm64 (macOS 12+). There are no matched Linux ARM, Windows ARM or
Intel macOS assets. The release marks macOS GUI coverage as needing community
testing. CEF Python and CEF are BSD-3-Clause. Chromium's bundled third-party
notices also apply. [Release assets](https://github.com/cztomczak/cefpython/releases/tag/v147.0.dev1324) · [Authors](https://github.com/cztomczak/cefpython/blob/9a2bfd9/Authors) · [License](https://github.com/cztomczak/cefpython/blob/9a2bfd9/License)
