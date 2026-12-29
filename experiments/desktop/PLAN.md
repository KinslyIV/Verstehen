# Desktop experiment plan

Proposal for review · 29 December 2026 · inspected revision 2037ab29

Measure the current Arch app, test a separate backend while keeping Qt, and then compare desktop shells against the same backend. A shell can earn its place through smoother input, lower retained memory, better recovery, or simpler distribution. Keep the existing app available throughout. No production migration is assumed.

## First deliverable — an Arch benchmark we can repeat

Use a packaged desktop build on the laptop, a fresh temporary VERSTEHEN_DATA_DIR per run, synthetic records, checked-in demo fixtures and a deterministic offline model. Record revision, Python, engine, desktop, display backend, scale, GPU acceleration, package type, window size, power state, cache state and initial memory pressure. Verify the default renderer sandbox in the actual package. Headless checks establish correctness. Measure visible desktop behavior on the real compositor.

| Checkpoint | Exercise | Capture |
|---|---|---|
| Launch | Separate first launch from warm launches. Mark window shown, server healthy, first usable input and first rendered lesson. | Elapsed time at each milestone, CPU time, tree peak and idle PSS |
| Lesson | Replay identical text, images, tool events, cancellation and a side chat. | Input-to-paint delays, longest freezes, event delivery and first visible token after the fixture emits it |
| Files and graph | Open the same 24-page PDF, scroll, select, close, zoom and pan the graph. | Peak and settled memory, dropped frames, gesture behavior and visual errors |
| Code | Print 3,000 lines, switch among three sessions, return to a scrolled terminal. | Echo and switch latency, scroll position, selection, buffer and process survival |
| Demos | Open a checked-in demo, run its verifier, leave and return. Repeat with a failing fixture. | Extra renderer lifetime, errors and blocked requests, blank cards, state after return |
| Recovery | Close heavy views, sample immediately, after 10 and 60 seconds, and after the next confirmed periodic trim. Repeat ten cycles. | Memory remaining after each cycle, CPU spikes during cleanup, cost of reopening and trend after warm-up |
| Long run | Leave a realistic session open for a workday or overnight on the baseline and finalists. | Growth per hour, swap, idle CPU, wakeups and unexplained processes |

Keep a consistent time series across the whole run. The frontend schedules cleanup after five quiet seconds. Backend trimming runs on a five-minute timer independent of closing a view. Record when cleanup actually runs. Test forced collection only in a separate diagnostic run.

- Group the launch and descendants by a dedicated scope or tracked process ancestry. Count app-owned workers, renderers, GPU, helper and demo processes. Show terminal tools, provider CLIs and MCP servers as named subtotals and include them in a second all-in total. Record helpers that outlive the parent.
- Sum simultaneous PSS samples for shared-page accounting. Show private memory and SwapPss separately where supported. RSS helps diagnose a single process. Summing individual RSS values or per-process peaks inflates the total. Record GPU allocations separately when measurable.
- Alternate baseline and variant order. Start with five paired warm runs and separate cold launches. Show medians and ranges. Calculate p95 from many repeated interactions, never from five launches. Repeat noisy results. Record sample counts, instrumentation overhead and failures. Collect expensive heap snapshots separately.
- Capture idle CPU, CPU seconds per task, installed bytes including added dependencies, clean build time, hand-maintained code, new languages, test matrix, upgrade and security patch obligations. Note existing system dependencies separately.

## Isolating costs

1. Measure the stock app. In fresh processes compare Python alone, backend imports, healthy backend, Qt window alone, Qt with a blank WebEngine page, then the real app. Use these deltas for attribution only. Shared libraries and allocators make the deltas non-additive.
2. Before building a supervisor, run a backend-only replay and a trusted static copy of the page in an isolated system Chromium profile. Compare the same synthetic chat in each renderer when a secure test connection is available. These are diagnostic controls with limited feature coverage. Capture V8 and DOM snapshots after repeated switches. Identify renderer ownership before calling a second renderer a leak. Keep site isolation.
3. Follow the measured growth. Test one frontend retention fix if heap snapshots justify it. If backend PDF jobs leave memory or stall the loop, compare the current locked PyMuPDF path with one short-lived worker per job. Separate PDF.js display from backend extraction. Measure worker launch, input copying, concurrent peak, cleanup, cancellation, crash containment and identical output. If imports dominate, defer one and measure the first use penalty.
4. Run a split Qt prototype on the same revision, packaging and frontend. Keep HTTP, SSE, terminal WebSockets and desktop authentication. A tiny first trial can measure launch and a scripted chat without pickers or demos. Mark missing features and compare identical subsets. For a full trial keep the same Qt demo verifier.
   Test CPU contention with the same representative backend work while typing and scrolling. Measure Qt callback delays, backend event loop lag and renderer frame timing separately. A second interpreter can isolate Python execution while adding imports, memory and startup cost. It cannot by itself fix a renderer stall.
5. Compare shell candidates using the same split backend. Compare the winner again to the stock app. Avoid attributing a combined engine, packaging and process change to any one component.

## What must still work

The server owns sessions, files, terminals, jobs and model calls. The shell owns the window, profile, downloads, browser handoff and native prompts. Keep desktop mode and loopback authentication. The existing server-only mode changes feature availability and demo verification.

Use the current picker and DemoRunner interfaces. For the split, trial a private parent-child channel with request IDs, validated messages, cancellation and timeouts. Review the Wails prototype for prior work. Its Unix socket and Linux parent-death handling require portable equivalents. A browser-wide native bridge is unnecessary for this trial. Keep privileged calls inaccessible to demos, plugins and arbitrary pages.

Test startup failure, port conflict, quit during startup, cancelling a native dialog, backend loss during a turn, shell crash, shutdown during verification and relaunch. Check for stray children, duplicate work, lost drafts and store damage. Prefer explicit recovery before automatic restarts. A backend crash can lose in-memory work. Avoid replaying actions with side effects.

Require an isolated browser profile, protected login bootstrap, correct sign-in browser, denied navigation outside the allowlist, blocked demo requests, plugin origin isolation, download cancellation and verified sandbox behavior. Exercise Unicode paths, multiple files, clipboard, drag/drop, mixed display scaling, IME and gestures. Test each claimed platform on that platform. Portable dialogs alone do not port Unix PTYs or Linux packaging.

For recovery, kill the renderer, backend and launcher separately in a disposable run. Keep the desktop origin stable during backend recovery. A changed port can hide localStorage drafts. Verify one owner per test directory, authenticated reconnection and no secret in arguments, logs or descendant environments. Prefer a private inherited pipe for bootstrap. Do not terminate an unrelated process using a preferred port. Record any interrupted turn or terminal. A surviving window alone is insufficient.

## Candidate order and tradeoffs

Effort estimates are relative to one controlled experiment. Shipping includes upgrades, tests, packaging and cross-platform behavior.

| Trial | Benefit to test | Work and lasting costs |
|---|---|---|
| Current Qt plus one targeted fix | Lower retained memory without a port | Small to medium. Cache eviction can slow reopen or discard state. |
| System Chromium app window | Cheap reference for a different Chromium build | Small as a control. Large to reproduce profile, close, download, navigation and demo policies. |
| Temporary PDF worker | Release native allocations on exit and isolate crashes | Medium. Data copies, launch latency, peak memory and cancellation. |
| Qt with independent Python server | Crash isolation, independent restarts, Python callback responsiveness | Medium prototype, high production effort. Second interpreter, process ownership, authentication and recovery tests. |
| Standalone CEF Python 147 | Keep Python and Chromium while measuring the cost of dropping Qt | Small feasibility check, high integration effort. Linux defaults to X11 and disables the Chromium sandbox. Verify the actual sandbox, Wayland behavior and patch path before using untrusted content. |
| Existing Wails experiment | Test WebKit and compiled shell with an existing split | Medium to refresh. Recheck blank demos, missing Plan labels, image prefill, message speed and default browser. Go and native WebKit code require maintenance. |
| Electron | Chromium with cross-platform native APIs and TypeScript | Medium prototype, high migration. Adds Node, packaging, privileged IPC review and Chromium updates. |
| GTK/PyGObject, pywebview GTK, Tauri | Compare wrapper overhead if WebKit looks promising | Share the Linux WebKit question. GTK needs a portability plan. Tauri adds Rust. Windows and macOS system webviews need separate coverage. |
| Direct CEF or PyQt | Direct CEF offers control if Python bindings block a proven win. PyQt keeps the same underlying Qt engine. | C++ build and update burden for direct CEF. PyQt gives little evidence about removing Qt. |

Use the host framework's own portable dialogs and link APIs first. For a bare shell test native file dialog bindings, default-browser handoff and reveal-in-folder on each OS. Keep Linux portals a platform detail. Verify the actual default browser, parent window, permissions, filters and cancellation. Keep HTTP for files and commands, SSE for streamed answers and WebSockets for terminals. Benchmark RPC only if traces show dispatch or subscription overhead matters.

## Choosing what to keep

Suggested discussion points, not acceptance rules. Keep raw results for every trial. Compare to run-to-run variation and report tradeoffs even below these targets.

- A PDF worker that releases around 100 MiB after heavy jobs or measurably improves tail latency deserves a full test.
- For a split, weigh an illustrative 80 MiB idle overhead budget against recovery and responsiveness. Test recovery independently of memory savings.
- A shell saving roughly 20% of all app-owned PSS at the same workload or fixing a blocking compatibility issue deserves a full port estimate. Compare retained memory, peak and swap separately. Security and data integrity must hold before shipping.
- For each row report baseline, variant, absolute and percentage change, distribution, feature gaps, implementation effort, recurring work, rollback and recommendation. Keep a single shipping path after the decision.

## Evidence and limits

Earlier laptop runs used different versions, workloads and memory counters. One long session had 793 MB of V8 mappings inside a 1,160 MB renderer. Another showed two renderers. A separate workload ended at 618 MiB tree PSS versus 489 MiB at startup. These are leads, not proof of leaks or Qt overhead.

Historical Qt plan c939a41a records the move from a Tauri sidecar to one process. Wails evaluation 82a0a6e5 on experiment/wails-v3 records prior failures and a private shell channel. Reuse those findings without comparing historical numbers to a new package. LearnHarness uses a server-owned learning model with a browser client. No learning behavior change is proposed.

[CEF Python 147 release source](https://github.com/cztomczak/cefpython/blob/9a2bfd9/src/cefpython.pyx#L638-L654) · [T3 Code architecture](https://github.com/pingdotgg/t3code/blob/main/docs/internals/01_architecture.md)
