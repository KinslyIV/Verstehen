# Status

> One page: where the project is, the next step, and open questions. History lives in git and the
> PRs. Last update: 2026-12-04 (`t3/stream-reveal`: chat memory, streaming, and scrolling into `dev`; PR #68 `t3/panel-terminal-perf`: instant sidebar, working Copy, composer polish, pasted image paths; Code agent 2b follow-up PR #63 merged; Session files & document viewer Step 1 PR #64 into `dev`; `t3/xterm-gpu-fix` for WebGL black boxes; pi Code agent on `t3/pi-agent`).

## Where we are

- **LH catch-up, providers, graph & file/PDF safety** (`lh-catchup-providers-graph-files`,
  [plan](plans/lh-catchup-providers-graph-files.md)). Claude Code refusals keep their details,
  newer CLI version strings are accepted, and empty thinking rows are hidden. Extract now checks
  readiness first and shows extraction errors instead of a stuck Running state. File tools, PDF
  and visual jobs, and ChatGPT image payloads are bounded. Two Claude Code differences from LH are
  recorded in [decisions](decisions.md#providers-and-models).
- **Context-update order** (`fix/context-update-order`): a finished visual or other job result
  now shows above the reply that asks about it while the turn streams, not only after a reload.
- **LH catch-up, prompts, worker caps & side chat** (`lh-catchup-prompts-caps-sidechat`,
  [plan](plans/lh-catchup-prompts-caps-sidechat.md)). The probe doctrine, question, confidence,
  and teaching prompts match LH `e672f28e` (the 5–15 node plan bound kept). Background workers
  and extraction have no turn cap. Side-chat answers pair with their own question call. Claude
  Code offers Fable. Lesson turns no longer stop at 50 model requests (LH has no cap). LH's parked-process fixes do not apply to our stateless bridge.
- **Idle memory cleanup triggers** (`fix/idle-cleanup-triggers`): `scheduleCleanup` now also runs
  when the window goes hidden (`visibilitychange`) and when Code terminal panes or evicted sessions
  are disposed.
- **LH catch-up, Teaching, Practice & Side-chat (PR #87, merged).** A clean probe assessment ends the
  Prober turn and starts the Teacher. Session and job reads and pending deliveries recover an
  owed handoff. Practice can display learner images, side-chat context labels learner notes,
  and empty output-limit replies offer Retry.
- **Code terminal keepalive** (`t3/code-terminal-keepalive`, [plan](plans/code-terminal-keepalive.md)):
  terminals keep their output and connections across tab and session switches. The cache holds
  five recently viewed sessions. Settings → Terminal includes **Screen reader support**, off by
  default. A pane sends its fitted size on connect so the PTY takes it before replay.

- **ChatGPT refused-login fix** (`fix/chatgpt-refused-login`): a revoked refresh token now shows "sign in again" instead of "could not be reached" (the token endpoint's 4xx is caught on the account's client).
- **macOS (v0.3.6)** builds a tested Apple Silicon disk image on GitHub Actions and attaches it on tagged releases. Code sessions use the native Unix PTY backend on macOS and Linux. The Mac app is ad hoc signed.

`M1–M9` are merged into `main` (`v0.1.0`): the teaching loop, real providers, question tools,
compaction, background jobs, side chat, and the knowledge graph, plus CI, faster checks, and
tag-driven Arch releases. See the [roadmap](roadmap.md).

Merged into `dev` and queued for `0.2.0` on `main`:

- **Core follow-ups & LearnHarness import:** ChatGPT model-list cache, docs redesign (PR #4),
  slim verification (PR #5), ChatGPT reasoning resend (PR #3; all six orchestrator decisions from
  PR #3 and PR #5 reviewed and kept on 2026-11-21), background worker and extraction
  simplifications (PR #7, PR #10), explain skill (PR #8), and LearnHarness data import
  (`verstehen import-learnharness`, PR #9; one real ChatGPT turn on the imported
  "Learning SIFT" session still has to confirm converted reasoning acceptance).
- **Mobile & sync Milestones A–D** (PR #12–#17; [mobile-and-sync](plans/mobile-and-sync.md),
  [mobile-sync-c](plans/mobile-sync-c.md), [mobile-sync-d](plans/mobile-sync-d.md)): server mode,
  per-device auth and short-code pairing, two-way laptop ↔ server sync, Settings → Sync with SSH
  install/update/rollback and server ChatGPT sign-in (with bounded stop + `SO_REUSEADDR` port
  handover; two Milestone C UI races remain deferred: delayed poll from a replaced sign-in on the
  same pairing, and stale password prompt after reopening Settings and reconnecting during an
  update), Capacitor Android app, remote mode, `/pair`, phone and tablet layouts, `/graph` touch,
  phone Settings, and stream recovery.
- **M10 practice sessions** (PR #14; [plan](plans/m10.md)): practitioner agent, practice dock and
  cards, LearnHarness practice import, solution-safe side chat, and sidebar/graph practice entry
  points (migration `0010`; sync pauses until both backends match schema; LearnHarness replacement
  requires an unpaired local data directory).
- **Desktop responsiveness** (PR #18; [plan](plans/desktop-responsiveness.md)): early shell paint,
  saved model catalogs and stable pickers with Thinking slider, lighter sidebar and graph reads,
  and the prompt editor.
- **M11a** (PR #19; [plan](plans/m11-folders-search-stats.md)): sidebar folders, title search,
  graph folder filter, stats bar, 90% quiz confidence, and prompt editor follow-ups. The
  specification is now LH `069a6a11`; the remaining changes since `cb25c8e` are in the
  [LH catch-up list](roadmap.md#lh-catch-up).
- **Python 3.15 + PEP 810 lazy imports** (PR #20, since reverted to 3.14 for PySide6): backend
  upgraded to Python 3.15
  (`uv >= 0.13.9`), nine heavy SDK/worker imports (`anthropic`, `claude_agent_sdk`, `openai`,
  `asyncssh`, `playwright`, `pypdfium2`, `PIL`, `regex`, `resvg_py`) deferred with module-scope
  `lazy` imports (guarded by `backend/tests/shell/test_startup_imports.py`), plus verify fixture
  and probe-handoff race fixes.
- **UX polish** (branch `ux-polish-folders-width-zoom-minimap`, not yet merged;
  [plan](plans/ux-polish.md)): sidebar folder drag-and-drop fixed on the desktop app, **Move to
  folder** and **New teaching/practice here**, Settings → Appearance → Transcript width, zoom
  popups for demos, figures, and images, the turn minimap rail, and an always-visible
  scroll-to-bottom button. Steps 0–4 are committed; the docs sync is Step 5.
- **Qt shell** (branch `qt-shell`, not yet merged; [plan](plans/qt-shell.md)): PySide6 +
  QtWebEngine replaces Tauri. One process runs the Qt window on the main thread and FastAPI, which
  also serves the app, on a thread; the token is an HttpOnly cookie. Demo checks run in the app's
  own Chromium (`DesktopDemoRunner`; server mode keeps Playwright), the WebKitGTK workarounds are
  gone, off-screen transcript rows are `content-visibility` placeholders, and far demo frames
  unload. Packaging is one PyInstaller onedir app, with no Rust in the build. Heavy libraries are
  imported inside the functions that use them; Python is back on 3.14, since PySide6 breaks
  Python 3.15's PEP 810 `lazy` imports, the standard library's included.
  The package ships only the Qt it loads, in English and German (219 MB, 527 MB installed).
- **Plugins** (PR #30; [plan](plans/plugins.md)): community plugins from
  `<data dir>/plugins/<id>/`, each with an optional Python backend and JS frontend: discovery and
  enable state, backend activation and cleanup, the `@ctx.expose` bridge and events, prompt, tool,
  and MCP-toolset hooks for the prober, teacher, and practitioner, and views, actions, settings
  pages, and `ctx.ui` widgets, with Settings → Plugins. Desktop only. Steps 1–6 and review rounds 1
  (lifecycle locks, tool boundary and reserved names, thread card for plugin tool calls, frontend
  lifetimes), 2 (non-blocking startup, whole-plugin admission with instructions through the toolset,
  disable fencing, strict state file, no symlinks, activation-bound bridge calls), 3 (root-mounted
  notification bridge, snapshotted public files and revision warnings, async dialog content, updatable
  settings rows), 4 (worker ownership on cancelled sync import/activate, atomic package admission,
  leaf toolset ownership, worker-thread sync `@ctx.expose`, fenced `turn-settled` observers, and
  complete settings-row validation), 5 (late `ctx.cleanup`, shared run-toolset closing,
  `turn-settled` observer cancellation guard, slider bounds and throwing validator handling, and
  documented in-process Python / `vendor/` limits), and 6 (toolset resolver cancellation boundary,
  late backend cleanup failure capture during teardown, and frontend retiring-runtime drain across
  module load) are committed; see [plugin authoring](plugin-authoring.md).
- **Faster lesson opening** (PR #33): a lesson renders its
  newest 12 rows' content first and older rows' content in batches; first paint of the
  imported "Learning SIFT" session fell from ~790 ms to ~325 ms on Pixal.
- **General Chat agent** (branch `t3/general-chat-agent`, PR #34 into `dev`;
  [plan](plans/chat-agent.md)): third session kind (`kind = "chat"`, **Chat**), migration
  `0011_chat_sessions.sql` (widening `sessions.kind` and adding atomic `session_create_requests`),
  `teaching/chat/` with 8 read-only inspection tools (prompts including `side-chat/` override
  wiring, non-secret settings/account/search-key status, sessions/folders, canonical graph
  nodes/chains, paginated base64-scrubbed transcripts, and bundled `guide.md`) plus
  `prepare_session` streaming a 1-click `PrepareSessionCard` with idempotent launch retries,
  learner-file tools and `research`/`pdf` jobs, 4-way sidebar filter, `/session/new?mode=chat`,
  **Settings → Prompts** `Chat` section, graph/plugin exclusions, and `chat-session.flow.ts`.
- **Test organization & verification:** 10-area test separation (`AREA=`) across backend pytest,
  frontend Vitest, and 75 scripted Playwright flows. Live Claude verification (`make verify-live`)
  was quota-blocked on 2026-11-21 and again on 2026-11-26 until Nov 29, and still needs a fresh run.
- **Chat & Settings UX polish** (PR #38): desktop/tablet `SettingsDialog` modal
  overlay (`settingsOverlay` + `returnPath` for `/settings`), compact `28rem` `ModelMenu` / `32rem`
  `SetupDialog`, top-bar `session-header` (`RenameSession`, `phase-chip`, `CoverageRing`) and single
  `phone-heading` title, contextual `workingStatus` indicator with immediate `is_call_tools_node`
  `message_update` flush and elapsed timer, and assistant/learner message footers with Copy,
  `end_response` finish timestamps, and folded `SideEntryButton`.
- **Chat settings proposals** (branch `t3/chat-settings-proposals`, not yet merged;
  [plan](plans/chat-settings-proposals.md)): the Chat agent proposes settings, model, prompt, and
  MCP Servers changes on a card; only the learner's Apply writes them. Secret MCP arguments are
  hidden from it, learner file tools can't open the app database, and the empty migration `0012`
  makes sync refuse older peers.

- **Code sessions, step 1** (merged in PR #56; [plan](plans/code-sessions.md),
  [terminal](architecture/terminal.md)): fourth session kind (`kind = "code"`, **Code**), migration
  `0013_code_sessions.sql`, `verstehen.terminal` (PTY processes, `TerminalService`), the terminal
  WebSocket with server-side layout reconcile, native folder dialog, tabs with one split, reattach
  after reload, Settings → Terminal with ligatures, never synced. On the laptop, WebGL drew some
  glyphs as black boxes, so the DOM renderer is the default with a **GPU rendering** switch
  (PR #57). PR #66 pins the `@xterm` betas that fix it (xterm.js #5986, checked
  on the laptop); making GPU rendering the default waits on a few days of use. PR #58 fixes `exit` reconnecting in a loop and ligatures missing on scaled displays.
  Branch `t3/panel-terminal-perf` (PR #68) drops the left sidebar's 200 ms slide: with a PDF or terminal open
  beside it, every animation frame re-rendered the PDF or resized the PTY. It also makes Copy work in the
  desktop window (QtWebEngine clipboard write), gives both composers a faint border, padding, and a
  paperclip, spaces side chat messages, and attaches images from a pasted laptop path.
  Branch `t3/terminal-appearance` adds terminal colors (Settings → Terminal and a Chat `terminal_appearance` proposal), closes a pane when its shell exits 0, and fixes zsh's stray `%` row after a split or reload. The laptop hand checks are still open.
- **Code sessions, step 2: the Code agent** (2a merged in PR #61, 2b in PR #62, full-review fixes
  in PR #63; [terminal](architecture/terminal.md), [graph](architecture/graph.md)):
  every Claude Code or Codex pane is a Code agent with the Code prompt, a read-only knowledge-base
  MCP server, end-of-turn hooks, and resumed conversations, and its conversations are extracted
  into the graph.
- **Session files & document viewer (Step 1)** (PR #64, merged into `dev`; 2026-12-02): attach local folders and individual files to Teaching, Practice,
  and Chat sessions, browse and read PDFs (PDF.js), Markdown, plain text/code, and images in a
  desktop-only `Files` right-panel tab with persisted open tabs and reading positions, select text
  or click **Ask p. N** to quote into the composer (`UserEntry.references`, citation cards)
  or Side chat, and grant session-scoped read access to the tutor.
- **Composer images, citation polish, smoother streaming & split terminal picker** (branch `t3/composer-images`,
  in review; [plan](plans/composer-images.md)): paste, drop, or attach up to 5 images to messages, steers, and
  Side chat (uploaded at once, normalized, synced, migration `0017`); sent citations are read-only cards;
  assistant text streams smoothly (live `send_to_user`, 25 ms SSE flush, Markdown/Shiki caches, 60 fps reveal);
  Code session split buttons open the agent/shell picker. Visual PDF snipping remains deferred.
- **Pi as a Code agent** (branch `t3/pi-agent`; [plan](plans/pi-agent.md)): **Pi** joins Claude Code
  and Codex in the **+** and split pickers when `pi` is on PATH, as a full Code agent (prompt, the
  knowledge tools through a generated per-pane extension, end-of-turn record, resume by session file,
  extraction of every branch; migration `0018`), checked with a real pi turn.

Agents merge the latest `origin/dev` into their task branch before running pre-PR checks and
opening a PR. The user merges the PR. See [workflow](workflow.md#4-report-and-merge).

Merged in PR #40, the
[MCP Servers core plugin](../backend/src/verstehen/core_plugins/mcp-servers/README.md) ships with
the desktop app, starts disabled, and adds local stdio connections with per-agent tool selection.
Settings changes apply on the next turn. The `mcp-select-all` branch adds **Select all** and
**Clear all** for the selected agent. Its CI follow-up installs the EGL runtime for Qt imports.
See the [plan](plans/mcp-servers.md).
PR #43 (`fix/ci-shield-python-314`) set `UV_PYTHON_PREFERENCE: only-managed` in CI and returns
failures from the shielded ChatGPT model fetch task instead of raising out of it. PR #44
(`fix/desktop-early-sigterm`) fixed `quit_on_signals` and `DesktopServer` so early `SIGTERM`
exits cleanly. The `fix/plugin-timing-flakes` branch replaces the four wall-clock plugin test
assertions with explicit file gates. The `fix/check-reveal-fast-turn` branch fixes `questionArrival`
so `wasQuestion` only applies to sibling questions in the same assistant message. The
`t3/replace-mermaid-with-pele` branch renders Mermaid Markdown diagrams with Pele, caches SVGs by
source, and updates their colors through the app theme. KaTeX renders formulas in diagram labels.
See the [plan](plans/pele-renderer.md).
The `option-letters` branch letters single-select options A–Z in the question dock, answered cards,
side chat, and the model's answer result (LH `c3ff55ff`, `7fa9e1fc`); see the
[plan](plans/letters-pdf-figures.md), which also covers the PyMuPDF switch and PDF figure annotation.
The `pymupdf` branch replaces pypdfium2 with PyMuPDF for every PDF read, render, and notes import
(one PDF library, pinned below 2.0); see the [plan](plans/letters-pdf-figures.md).
The `pdf-figures` branch (on `pymupdf`; [plan](plans/letters-pdf-figures.md), task C) lets the
`visual` tool annotate a figure cropped from a learner's PDF page (`crop_page`, last crop wins) and
saves annotated pictures only when a job succeeds.

## Next

- The ChatGPT model catalog accepts the public API's `data` response. The parser fix
  passed offline regression tests and a signed-in Chat turn on Arch.
- After PR #70 merged, `main` CI failed because `sidebar-folders` could read the directory
  before a folder was saved. The flow now waits for the saved name to appear in the sidebar.

0c. Review and merge the **chat smoothness** PR (`t3/stream-reveal` → `dev`): the page frees memory
   when idle (about 1 GB less at rest), streamed text reveals word by word, parsed messages are
   cached, the scrollbar learns real row heights in idle time, a wheel notch scrolls 120 px like
   Chromium, a lesson opens pinned without a jump, and loading images hold their size.
   On a 4K monitor at 30 Hz, Qt's extra compositing step makes selection lag show; 60 Hz is fine.
0. Review and merge the `qt-shell` PR into `dev`. Then, on the laptop with `make app` installed:
   Task 8 (PSS for a demo-free lesson and the 2-demo session; five session switches plus a heap
   snapshot with `VERSTEHEN_DEVTOOLS=1`) and the hand checks: trackpad pinch on the graph,
   folder and file drag-and-drop, and Wayland window flashing and window icon.
0b. Review and merge the `fix/pyinstaller-mcp-cli` PR into `dev`; `make app` builds cleanly
   and `--self-check` verifies `MCPToolset` imports (live external MCP servers in the installed
   desktop app still need a hand check).
0a. Review the UX polish branch, run full `make check` and `make verify`, and open its PR into
   `dev`; check the sidebar folder drag-and-drop in the installed app by hand.
1. Merge `release/0.2.0` into `dev`.
2. Open and merge `dev` → `main` with green GitHub CI (`ci` and `android-debug`), then tag
   `v0.2.0` on `main` to publish the Arch package and signed Android `.apk`.
3. Review the pending [implementation decisions](decisions.md#waiting-for-your-review).
4. Continue M11 (remaining [LH catch-up list](roadmap.md#lh-catch-up), activity dock, themes,
   later providers) and open [known gaps](roadmap.md#known-gaps).
5. Review and merge the **General Chat agent** PR (`t3/general-chat-agent` → `dev`; delete
   [plan](plans/chat-agent.md) on merge).
6. Finish the Code sessions hand checks on the laptop: nvim and tmux keys, the Claude Code and
   Codex TUIs, the folder dialog on Wayland, ligatures with a real font, and that quitting leaves no
   shell or agent process. Hand-check the Code agent in the installed app, including a real coding
   conversation reaching the graph. Then build the [session terminal](plans/session-terminal.md).
7. Hand-check **Session files & document viewer (Step 1)** (merged in PR #64) on the laptop:
   Wayland file and folder dialogs, a large textbook PDF, dark invert, text selection, and **Ask**.

## Open questions

Review the pending [implementation decisions](decisions.md#waiting-for-your-review) from
LearnHarness import, Mobile & Sync A/C/D, Desktop responsiveness, M11a, and Plugins.
