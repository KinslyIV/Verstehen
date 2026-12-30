# Desktop architecture experiments

One question per branch, measured by one harness. Nothing here ships: the app keeps its current
desktop until the user picks a result. Full rationale: [PLAN.md](PLAN.md).

## Branches

`t3/compare-cefpython-qtwebengine` is the integration branch. Every experiment branches from it and
is merged back with a merge commit after review, so `git log --first-parent` reads as the history
of the investigation. A rejected experiment keeps its branch; only its results file is merged.

| Branch | Question | Depends on |
|---|---|---|
| `exp/desktop-bench` | What do memory, startup and responsiveness cost today, and where do they go? | nothing |
| `exp/desktop-split-qt` | Does a separate backend process improve recovery and responsiveness, and at what memory cost? | nothing |
| `exp/desktop-cef` | Feasibility gate for CEF Python: [findings](cef/README.md) | merged |
| `exp/desktop-cef-shell` | What does the app cost and feel like in a CEF Python shell? | merged, laptop run pending |
| `exp/desktop-pdf-worker` | Does a short-lived PDF process stop PDF jobs freezing the window, and give memory back? | yes: worst freezes 1.5 s → 17 ms on the laptop. Merged into `dev` as PR #199 on 29 December, after all its checks passed |
| `exp/app-light-dom` | Does lighter lesson markup save memory or time? | Pixal: 15% fewer nodes, peak 10-42 MiB lower, no proven speed gain; laptop run pending |
| `exp/app-streaming` | Why does streaming in a long lesson stutter and grow memory? | done, shipped as PR #200 (`fix/smoother-lessons`): a scrollbar colour restyled every row and could stop the lesson following a reply. Laptop: long tasks 1021 → 406 ms, first text 837 → 473 ms. The memory peak is mostly uncollected garbage |
| `exp/session-window` | Does keeping only nearby messages in the page cut a long lesson's memory while scrolling stays smooth? | done, not shipped: 120 MB less with a long lesson open, but late frames in a fast scroll go from 0.4% to 31%, because a screen of rows takes ~50 ms to build. [Results](results/laptop/2026-12-29-session-window/README.md) |
| `exp/desktop-retention` | Does the page retain memory it should free? | baseline heap snapshots |

| `exp/load-previous` | Does opening a long lesson with its newest messages and a **Load previous messages** button save memory without rougher scrolling? | yes, proposed for `dev` from `exp/load-previous`: with 150 exchanges, fully loaded in 1.6-1.9 s instead of 9.4-9.7 s, ~140 MB less open and ~220 MB less after a reply. A far jump costs ~0.2 s. [Results](results/laptop/2026-12-30-load-previous/README.md) |

## Conclusions (30 December 2026): memory in normal use

RAM used = PSS + SwapPss + graphics memory. Graphics memory is ordinary RAM on the laptop, and `ps`
or a task manager does not show it. [Final comparison](results/laptop/2026-12-30-normal-use-final/README.md),
three pairs at 4K, medians: lesson 1169 → 1045 MB, with a side chat 1300 → 1180, with a PDF
1528 → 1198.

| Tried | Result | Decision |
|---|---|---|
| Paint the transcript's bottom fade instead of masking it | -60 to -125 MB graphics memory at 4K | Ship |
| Load MCP libraries on first use, split the page's code, lower mmap threshold | server -27 MB, page about -20 MB | Ship |
| Claude Code without the `anthropic` SDK | -51 MB after the first Claude answer (Pixal) | Ship |
| Free a left lesson (`abort()` without a reason kept its DOM), clean up after side answers | page -10 to -20 MB, and less growth late in a session | Ship |
| Color code with Shiki's JavaScript engine | opening peak -7 to -10 MB, and code gets its colors in the desktop app | Ship |
| Load only Mesa's EGL driver | -22 to -24 MB, but never with a screen on the NVIDIA port, which is the user's setup | Not shipped; code on `exp/window-memory` |
| `QQuickView` window instead of the widget | 4K: -28 MB PSS and -64 MB graphics; 1080p about -17 MB. Rewrites most of `shell.py` | Open: the user decides |
| mimalloc or jemalloc in Chromium's processes | +8 MB | No |
| Chromium GPU budget, tile, Skia and MSAA switches | noise, blank areas or stutter | No |
| Lesson prose as one HTML block; KaTeX HTML only | -1 to -3 MB; the second loses copying and screen readers | No |

Costs measured: first streamed text +13 to +28 ms, once per launch, and PDF opening +29 to +54 ms at
4K. Neither is worth preloading for. In the first long block the RAM peak at 1080p is 2 to 30 MB higher
than on `dev`.

Growth over 6 minutes is mostly features loading once. From the third checkpoint to the last, PSS
grows 3 to 6 MB (`dev`: 7 to 16). In one of three long runs the page kept a left lesson (~13 MB) until
the forced collection; not reproduced.

## Conclusions (29 December 2026)

Measured on the laptop with #199 and #200 included. Rounds that disagreed are in the linked results.

| Option | Decision | Why |
|---|---|---|
| Server in its own process | The user chose it; PR #202 (`feat/split-desktop`) | Clearer structure, the window survives a server crash, faster startup (0.5 s in the cleaner of two late rounds, 1.2 s in the earlier three). Memory and smoothness are about equal. Costs ~950 lines plus tests and a second process to manage |
| CEF Python instead of Qt | No | No clear gain over the split on Qt, and it needs X11 and a working sandbox first. [Three-way](results/laptop/2026-12-29-three-way-2/README.md) |
| Skip the NVIDIA EGL libraries | No | Closed + 60 s only 22-34 MB lower in 3 of 3 pairs; the bar was 50. [Repeat](results/laptop/2026-12-29-mesa-merged/README.md) |
| Mount only the rows near the view | No | Rougher fast scrolling; replaced by `exp/load-previous` |

Not answered: typing delay of the split during overlapping study actions. No
[study session](results/laptop/2026-12-29-study/README.md) pass completed.

The user's own launcher sets `VK_DRIVER_FILES` (AMD only) and `VERSTEHEN_DEVTOOLS=1`; the checked runs
set neither. It touches no EGL, X11/Wayland or Chromium setting, so comparisons should hold, but
absolute memory and startup in the installed app may differ slightly.

Dragging over small PDF text works; the reported failure came from the test. With real X11 input 20 of
20 lines select at 56% zoom (twice); with CDP mouse events 5 of 20. Don't use CDP drags to test text
selection. Native Wayland input was not tested.

The user chose the separate PDF process on 2026-12-29: it ships as its own PR to `dev` once measured
and reviewed, whatever happens with the other experiments.

Not tested for now, by the user's decision: Wails, Electron, system Chromium. PyGObject, pywebview
(GTK) and Tauri use the same WebKitGTK engine as Wails on Linux, so they wait with it.

## The contract every variant meets

The harness must drive each variant the same way, so a variant is only a launch command plus
environment, declared in `experiments/desktop/variants/<name>.toml`:

```toml
command = ["uv", "run", "--project", "backend", "--no-sync", "python", "-m", "verstehen.desktop"]
[env]
```

- It honors `VERSTEHEN_DATA_DIR`, `VERSTEHEN_FAKE_MODEL_SCRIPT` and `VERSTEHEN_SPA_DIR` like the app.
- It serves the Chrome DevTools Protocol on `127.0.0.1:$QTWEBENGINE_REMOTE_DEBUGGING` (Qt does this
  itself; other shells read the same variable). Debugging is off when the variable is unset.
- Every process it starts is a descendant of the launched command, and all of them exit after SIGTERM.
- It loads the same `app/build` and the same backend revision.

## CEF runs without its sandbox for now

By the user's decision the CEF trial first runs with Chromium's sandbox off, and the sandbox is
decided only if CEF is worth adopting. Until then:

- CEF opens only checked-in fixtures and scripted replies, never real lessons or generated demos.
- Compare `cef` with `qt-nosandbox` and `split-qt-nosandbox` (Qt with
  `QTWEBENGINE_DISABLE_SANDBOX=1`). The unsandboxed controls launch Python directly, as CEF does.
  Use the same launch wrapper for the two Qt modes when measuring sandbox cost.
- The [CEF shell trial](cef/README.md#split-backend-shell-trial) includes a Wayland-session
  laptop check and describes the workloads shared by both engines.
- Adopting CEF requires a working sandbox first.

## What matters, in order

1. Memory: idle, during a real lesson, and after closing heavy views.
2. Responsiveness: typing, scrolling, streaming, opening a lesson, startup.
3. Saved data stays safe, and every feature the learner uses still works.
4. Maintenance: code size, dependencies, updates, other platforms.

Unsent text surviving a crash, rare restart races and similar edge cases do not decide anything. They
get no extra work unless they come for free.

## Coverage: isolated, realistic, real

- **Isolated phases** say what one feature costs.
- **The study session** overlaps features as a learner does: a PDF open and scrolled while the
  teacher streams, notes typed and a side chat answered while a PDF job runs, tabs switched, then
  everything closed. It uses the app's real PDF, notes and job code with scripted replies, so every
  variant gets identical work.
- **Live runs**, requested by the user: a few turns with Claude Code `haiku` (lesson, side chat, PDF
  job, demo) on a test data folder. They measure provider processes and find gaps in the scripted
  scenarios; they never rank variants, because replies differ. `--keep` leaves the scratch folder,
  app log and failed-step screenshots behind.
- **Observed real use**: a passive recorder on the user's own app that reads only `/proc` numbers. It
  covers Codex, Antigravity, MCP servers and their real documents.

## Rules

- **Never** use `~/.local/share/verstehen`; each run gets a fresh temporary data directory.
- Pixal shows that a change works: one pair is enough, and only measurements, verify flows and
  `make check` take its shared lock. The three pairs that decide run on the laptop. A step that keeps
  failing is dropped and reported after a third try.
- The laptop has 12 CPU threads: tests, verify flows and builds go there in blocks between
  measurements, never during one.
- Checks, by the user's decision: run the tests, and only the verify flows for what changed. Never the
  full verify suite in this investigation.
- Scripted model for every comparison. Real models only in the live runs below; never read or copy
  credentials.
- Compare memory by PSS summed over one simultaneous sample of the process tree. Never sum RSS.
- Keep raw results as JSON in `experiments/desktop/results/<machine>/<date>-<label>/`.
- Numbers from Pixal (headless, software rendering) check that the harness works. Decisions use
  numbers from the Arch laptop on its real compositor.
- Report failures and missing features next to the numbers.

## Who does what

Sonnet 5.6 and GPT-6.2 Sol implement, and a fresh Sol delegate reviews each branch. Gemini Neon advises
on every performance or memory experiment, by the user's decision: the plan before it is built, a
performance review of the result, and an audit of the final comparison. It works read-only, with the
measurements attached. Its suggestions become experiments and are kept only if the harness shows the
gain.
