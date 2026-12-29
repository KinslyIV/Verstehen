# CEF shell trial on Pixal

The software-rendered Xvfb display was 1920×1080 at 24-bit depth, with a 1280×800
app viewport. All three variants used the same locally rebuilt SPA and fake-model fixture
`app/verify/scripts/question-probe-answer.json`, with fresh temporary profiles and CDP
enabled. CEF was 147.0.dev1324 (Chromium 147.0.7727.118) and QtWebEngine was 6.12
(Chromium 140). Both engines ran without Chromium sandboxing.

The PSS comparison is rough. Each result sums one concurrent procfs sample of the
launched process tree, including the split backend where applicable. Idle was sampled
three seconds after the new-lesson composer appeared, and lesson three seconds after
the scripted question appeared. Each variant launched three times, rotating the order.
The [raw samples](rough/) include command lines and sample durations.

| Variant | Idle PSS across launches (MiB) | Lesson PSS across launches (MiB) | Median idle / lesson (MiB) |
| --- | --- | --- | --- |
| CEF | 555.7, 556.0, 555.9 | 605.5, 610.0, 606.1 | 555.9 / 606.1 |
| Qt without sandbox | 589.2, 582.5, 582.1 | 642.4, 637.6, 637.3 | 582.5 / 637.6 |
| Split Qt without sandbox | 572.7, 581.1, 583.0 | 623.1, 633.9, 634.7 | 581.1 / 633.9 |

All nine launches recorded a 1280×800 CSS viewport and a device scale factor of 1.

## Observed Chromium child switches

Both shells request the shared [browser flags](../../../cef/README.md#browser-flags).
The following differences came from the child command lines. Qt imported the
renderer limit and background-service flags in its browser process without echoing
them in the sampled child command lines.

- CEF-only child switches in these samples were `--change-stack-guard-on-fork`,
  `--disable-background-networking`, `--disable-component-update`,
  `--disable-extensions`, `--disable-gpu-compositing`, `--disable-sync`,
  `--disk-cache-size`, `--enable-crash-reporter`, `--gpu-preferences`,
  `--locales-dir-path`, `--log-file`, `--log-items`, `--log-severity`,
  `--metrics-shmem-handle`, `--ozone-platform`, `--pseudonymization-salt-handle`,
  `--remote-debugging-port`, `--renderer-process-limit`, `--resources-dir-path`,
  `--service-sandbox-type`, `--trace-process-track-uuid`, `--user-data-dir` and
  `--utility-sub-type`.
- Qt-only child switches were `--application-name`, `--disable-blink-features`,
  `--disable-speech-api`, `--enable-features`, `--touch-events`,
  `--webengine-locales-path`, `--webengine-resources-path` and `--webengine-schemes`.
  Qt enabled `NetworkServiceInProcess2,TracingServiceInProcess` and disabled Blink
  features `EyeDropperAPI,WebOTP,DocumentPictureInPictureAPI`.
- CEF's `--disable-features` list was `AutofillActorMode,GlicActorUi,LensOverlay`.
  Qt's was `BackgroundFetch,EyeDropper,InstalledApp,WebOTP,WebPayments,WebUSB,kSanitizeOriginalUrlDuringNavigation`.
  The locale was `en-US` in CEF and `en-POSIX` in Qt. CEF's child types included
  GPU and utility in addition to zygote and renderer. One CEF role also showed empty
  `--shared-files`. Timing and identity values differed for `--field-trial-handle`,
  `--launch-time-ticks`, `--renderer-client-id`, and `--time-ticks-at-unix-epoch`.


## Smoke evidence

| Check | Evidence |
| --- | --- |
| Typed and sent a lesson and received the scripted question | [Lesson](lesson.png) |
| KaTeX in the lesson transcript | [Math](math.png) |
| PDF.js canvas and selectable text | [PDF](pdf.png) |
| xterm command input and output in the DOM renderer | [Terminal](xterm.png) |
| Painted knowledge graph | [Graph](graph.png) |
| Prepared demo card, iframe and slider | [Demo](demo.png) |
| Clipboard copy and native paste | [Clipboard](clipboard.txt) |
| Wheel scrolling in the transcript | [Scroll](scroll.png) |
| Native X11 resize from 1280×800 to 1024×700 | [Resize](resize.png) |
| Cookie flags, SIGTERM notes close and unavailable pickers | [Smoke log](smoke.log) |
| Native close, including the notes timeout and CDP-off startup | [Native close log](native-close.log) |
| SIGKILL with an open terminal, including descendants | [Kill log](kill.log), [process sample](cef-before-kill.json) |

CEF logged a WebGL2 blocklist diagnostic under Xvfb. The actual Wayland session,
GPU acceleration, WebGL2, and scale factor remain laptop checks. The CEF trial has
no demo verifier, so build-and-verify demo timings are unavailable. A checked-in
demo card rendered and interacted normally.

The experiments ran under the shared machine's build/test lock. Reproduce the main
smoke run and the rough comparison from the repository root after setup. Add `--kill`
to the smoke command to check SIGKILL with an open terminal.

```sh
out=experiments/desktop/results/pixal/2026-12-29-cef-shell
flock -w 900 /tmp/verstehen-heavy.lock timeout -k 10 110 \
  xvfb-run -a -s '-screen 0 1920x1080x24' backend/.venv/bin/python \
  experiments/desktop/cef/trial_smoke.py "$out"
QT_QPA_PLATFORM=xcb flock -w 900 /tmp/verstehen-heavy.lock timeout -k 10 210 \
  xvfb-run -a -s '-screen 0 1920x1080x24' backend/.venv/bin/python \
  experiments/desktop/cef/trial_check.py rough "$out/rough"
```

On Pixal the Qt runs used a local `LD_LIBRARY_PATH` with the extracted Ubuntu XCB runtime
libraries described in the feasibility notes. The three benchmark commands launch Python
directly. The baseline sandboxed Qt declarations use `uv run`, which would add a process
and skew a direct comparison. The Qt and CEF Chromium builds also use different bundled
services and GPU paths, and the laptop's actual CSS viewport and scale need comparison.
