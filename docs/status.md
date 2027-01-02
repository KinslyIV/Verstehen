# Status

MCP Servers settings now accept a shell command or pasted README JSON config, manage environment
variables as key/value rows, surface captured stderr on connection failures and timeouts, and assign
tools in a 4-column Prober/Teacher/Practice/Chat matrix with expandable descriptions and a
zero-tools warning. See [MCP Servers plugin](architecture/plugins.md#mcp-servers-plugin).

Switching lessons now keeps the open transcript, heading, and Plan visible until the destination
loads. App settings and built-in plugin pickers share a styled, keyboard-accessible Select.

Long lessons opened at the bottom stay pinned while older messages fill and settle, even if the
composer grows. Idle height measurement starts nearest the viewport and pauses during scrolling,
including smooth jumps from the minimap or **Scroll to bottom**. See
[off-screen rows](architecture/frontend-shell.md#how-it-works).

Desktop lessons can keep a **Codex Live** call across teaching steps and panel changes.
Completed speech is saved in each step's Side Chat, where Live consultations and typed requests
can also use history, research, PDF, figure and demo tools. Sharing changes during connection
setup carry into the call. Cancelled captions are discarded, and Live consultations wait for
active typed answers. Turning off sharing during consultation setup keeps the new thread private.
Local and synced rewinds invalidate the call. Workers and Vision receive redacted open assessments,
and the Jobs panel keeps progress neutral during an open assessment. Real subscription access, microphone and interruption timing, and desktop
capture still need a device check. See
[Live voice](architecture/sidechat.md#live-voice).

PDF jobs, figure rendering, and notes conversion run PyMuPDF in a shared child process that
exits after five idle seconds. See [jobs](architecture/jobs.md).

LearnHarness transfer: desktop Settings now previews import/export against LearnHarness 0.9.3,
with additive matching, stable copies, explicit export-only Overwrite, backups and stale-preview
checks. Review corrections now preserve copy lineage, avoid retired ids, scope overwrite to its
chosen target, validate notebook indices, and resolve nested LearnHarness prompt switches. Typed
preparation runs off the event loop. Exports are written in the shape LearnHarness reads, and repair what older exports left unreadable. Session notes move only when **Notes** is ticked. Notes and
notebooks stay local while paired records and images use normal sync.
See [storage](architecture/store.md#learnharness-import-and-export).

> One page: where the project is, the next step, and open questions. History lives in git and the
> PRs. Last update: 2027-01-01 (keep running in the background, desktop start-up and starting outline, agent session context, attached-files tool, MCP search, and embedded
> Code prose storage, top bar, PDF Copy, local external agents, the desktop's server in its own
> process, syllabus coverage refresh after a done block, saved answer drafts, Codex idle stop, Marimo
> Visualizer).

Reading is smoother on `t3/smooth-reading`: the PDF keeps its place across tab switches and resizes,
imported lessons can be continued with Claude Code, hovering no longer restyles whole lesson
messages, and PDF scrolling and divider dragging cost much less main-thread time. Still to check
on the laptop (QtWebEngine). Long lessons can still stall briefly while a heavy message is first
mounted or laid out.

## Where we are

- **Keep running in the background** is built on `t3/run-in-background`, stacked on
  `t3/faster-startup`: a Settings switch (off), a tray icon while on, quitting from the tray,
  Settings or the launcher, a 1-minute idle stop instead of 15, and idle provider processes released
  after the last window ([how it works](architecture/frontend-shell.md#keep-running-the-tray-and-quitting)).
  Tested against a private D-Bus with a stand-in bar; on Pixal the tray adds about 6 MB and no
  wakeups. The backend's own ~14 wakeups/s (uvicorn's tick, the database thread) are older and now
  last as long as it is kept. Verified from source on Hyprland + Noctalia (9/9 checks:
  StatusNotifierItem and `com.canonical.dbusmenu` registration, kept alive past idle timeout after
  window close at ~113.6 MiB backend PSS, tray `Activate` opens and raises without duplicates,
  `verstehen quit`, switch-off removal in 0.046 s and idle exit, `desktop-file-validate` clean, and
  0-byte stderr logs). Verify flow `keep-running` passed. Not checked: the installed Arch package.
- **Desktop start-up** is built on `t3/faster-startup`: the backend starts before Qt is imported,
  the window paints an outline of the app before the web engine starts, and the outline stays until
  the app has drawn ([how it works](architecture/frontend-shell.md#desktop-processes)). On the GPU
  laptop (Hyprland/Wayland, from source), cold start improved across 5 alternating runs (window
  visible `0.705 s → 0.383 s`, navigation start `2.284 s → 1.689 s`, usable `3.004 s → 2.479 s`)
  and warm start across 3 alternating runs (window visible `0.724 s → 0.416 s`, usable
  `1.543 s → 1.421 s`). Shimmer ON vs OFF was indistinguishable on the GPU (`2.479 s` vs
  `2.494 s` cold), so the shimmer stays. `QT_WIDGETS_RHI=1` produced 1 `openwindow` per launch across
  all 26 launches (0 window recreations, 0 compositor or Qt/Wayland/RHI warnings), exact dark/light
  theme colors, 0–1 px layout alignment, and no black flash. (Earlier on Pixal under Xvfb software
  rendering, first paint dropped from `0.75 s` to `0.54 s`.) Not checked: the installed Arch package
  and macOS.
- **Desktop Marimo frames** share a separate renderer on `t3/marimo-separate-renderer-process`
  (stacked on `t3/faster-startup`). The offline Linux Qt probe passed, including `moveBefore` state
  and renderer exit after removal. Verified from source on the AMD GPU laptop (Hyprland/Wayland):
  app + `srcdoc` demo stayed in 1 renderer (~139 MiB), 2 Plotly notebooks shared 1 separate
  renderer (2 total), `moveBefore` docking/undocking preserved slider state and resize, main app
  held 58.6 fps during 30 live Plotly updates + scrolling (idle 60.0 fps), and main renderer stayed
  ~138 MiB while warmed notebooks reached ~471 MiB (the Marimo renderer did not exit within 10 s of
  leaving the lesson, though the first renderer had exited on a later check). Not checked: the
  installed Arch package and macOS.
- **One live copy of lesson demos and notebooks** ([plan](plans/code-demos.md#one-live-copy-of-a-lesson-demo-or-notebook-as-built))
  is built on `t3/one-live-demo`: each demo or notebook has one live frame in its card or the side panel
  (**Move to panel**, **Move back**, **Show**), the device setting **Show lesson demos in**, a **Marimo**
  tab for lesson notebooks, **Load notebook** on notebook cards, and the lesson server ends a let-go
  notebook's kernel at once. Review fixes: items move only where the session has the tab, one parked
  owner per frame, reset/reload end the old kernel, Move back from the main pane brings the conversation
  back, the Marimo tab lists notebooks above Load previous messages, and an arrival never undocks. Unit, layout and plugin tests pass (browser tests for the docking, the
  plugin and the layout; real-marimo server tests need `VERSTEHEN_MARIMO_PYTHON`). The verify flows are
  extended but not run (browser flows were not asked for), so no screenshots exist, and the installed
  app (its QtWebEngine's `moveBefore`) is not checked.
- **Demos tab in lessons** ([plan](plans/code-demos.md#demos-tab-in-lessons-as-built), step 3) is built:
  a teaching session lists its built HTML demos in a **Demos** tab beside the conversation's cards,
  with the card's controls and Send to teacher. A new demo only dots the tab. Unit and layout tests
  pass; the verify flow `job-demo tab` (and its additions to `job-demo`) is written but not run,
  because browser flows were not asked for, so no screenshots exist. Not yet checked in the installed
  app.
- **New demo notice** is built on top of Demos from Code agents: a demo that passes its check in a
  Code session that is not on screen shows "New demo: <title>" with **Open** (lands on that demo,
  also from a closed panel) and puts a dot on the session's sidebar row until its Demos tab is seen.
  See [terminal](architecture/terminal.md#demos-from-code-agents) and
  [frontend shell](architecture/frontend-shell.md#new-things-in-other-sessions). Its verify flow
  `code-demos-new-demo-notice` is written but has not been run, and no screenshots exist yet.
- **[Demos from Code agents](plans/code-demos.md), step 1 (HTML demos)** is built: Claude Code,
  Codex and pi panes, and external agents, call `show_demo` and the demo appears in the Code
  session's **Demos** tab after a check inside the same sandboxed frame it is shown in, with a
  private browser link when no window can run it (the check then runs when a window attaches).
  Agents [test a demo first](plans/demo-testing.md) with `test_demo`, which answers with the errors,
  a probe's result and a screenshot, and the lesson demo builder sees a screenshot too.
  See [terminal](architecture/terminal.md#demos-from-code-agents). The first half of step 2 is built:
  the plugin side-panel tab API and plugin tools for Code agents (see
  [plugins](architecture/plugins.md#code-agent-tools-and-side-panel-tabs) and
  [plugin authoring](plugin-authoring.md#code-agents)); its flow `code-panel` is written but has not
  been run. The second half is built: Marimo notebooks in Code sessions (a `marimo_show_notebook` tool and a
  **Marimo** tab, see [plugins](architecture/plugins.md#notebooks-in-code-sessions)); its flow
  `marimo-code` is written but have not been run. Not yet checked with a
  real Claude Code, Codex or pi, an installed app, or on the laptop's desktop window.
- **[Custom endpoints](plans/custom-endpoints.md)** are available in desktop Settings → Accounts.
  Add multiple OpenAI-compatible servers and use a searchable checklist to choose which models
  appear in Main, Cheap, and Vision. Selections update immediately, and saves and catalog
  refreshes continue after leaving Accounts. Open a row to correct context or thinking support.
  Hiding a listed model keeps existing picks usable. Address edits keep picks and rotate the
  reasoning identity. See [providers](architecture/providers.md#custom-endpoints).
- Code terminals render inline images (SIXEL, iTerm2 IIP, and alpha Kitty direct graphics) via
  `@xterm/addon-image` with no new setting; `DESKTOP_CSP` adds `'wasm-unsafe-eval'` for its
  WebAssembly Base64 and QOI decoders ([terminal](architecture/terminal.md)).
- **[Agent session context and tools](plans/agent-session-tools.md)** are built: `list_attached_files`
  replaces prompt-injected attached files and mid-session deltas across Teaching, Practice, Chat,
  embedded Code panes, and external agents so system prompts stay static when attachments change;
  Code and external MCP now expose 8 read-only tools (`get_current_session` via pane token or
  `X-Verstehen-Cwd`, `list_attached_files`, `read_folder_syllabus`, broad `grep_sessions`, and Code
  `read_session` alongside the graph/session tools); Chat gets broad `grep_sessions` and Code
  `read_session` with local-only tool-result sync redaction; and embedded Code panes retain prose
  locally in `code_agent_messages` (migration `0037_code_agent_messages.sql`). See
  [terminal](architecture/terminal.md#external-tools-and-hooks), [session](architecture/session.md),
  [store](architecture/store.md), and [decisions](decisions.md#waiting-for-your-review).
- Code terminals can look like the learner's own: Settings → Terminal has ready-made color schemes
  (Kitty default and others), a background color, the bold weight, bright colors for bold text on
  or off, and the number of stored lines ([terminal](architecture/terminal.md)).
- Claude Code lessons no longer load the `anthropic` SDK
  ([providers](architecture/providers.md)): `ClaudeCodeModel` is a plain Pydantic AI `Model`.
- A lesson that was left is freed (a bare `abort()` kept its DOM), memory is collected after a side
  answer and a panel change, and code blocks are colored in the desktop app.
  Measurements are on the branch `t3/compare-cefpython-qtwebengine`, `experiments/desktop/`. On
  the laptop at 4K, with graphics memory counted, a lesson with a side chat uses about 1180 MB
  instead of 1300, and with a PDF open 1198 instead of 1528.
- **[Local external agents](plans/external-agents.md)** are built: desktop Settings and the CLI
  manage local integrations for Claude Code, Codex, pi and Oh My Pi (with automatic updates,
  conflict reporting, and repair), generic MCP clients connect via `verstehen mcp`, the desktop
  and external agents share an on-demand local backend with configurable idle shutdown, and the
  desktop graph opens a Code concept's source message with neighboring prose from retained or
  embedded history. See [external tools and hooks](architecture/terminal.md#external-tools-and-hooks),
  [graph](architecture/graph.md), and [decisions](decisions.md#waiting-for-your-review). Live
  external agent clients (Claude Code, Codex `/hooks` trust, pi, Oh My Pi), real desktop
  idle/reconnect behavior, and macOS remain laptop hand checks.
- A long lesson opens on its newest messages with **Load previous messages** above
  ([frontend shell](architecture/frontend-shell.md)). On the laptop, a 150-exchange lesson is fully
  loaded in under 2 s instead of over 9 s, with about 140 MB less memory. A jump to the oldest
  message takes about 0.24 s, and a fast swipe right after it can show blanks for up to 0.8 s.
- The desktop runs its server in a child process: a server that dies leaves the window open with
  **Reload**, and the window and server log to `desktop.log` and `verstehen.log`
  ([desktop processes](architecture/frontend-shell.md#desktop-processes)). Not yet checked by hand
  on the laptop, and not built or run on macOS.
- Long lessons are smoother: following a reply no longer stops by itself when a message holds wide
  code or math, an older long reply keeps its height, and the memory cleanup waits for a pause in
  the learner's input ([frontend shell](architecture/frontend-shell.md)).
- Desktop: a dead or hung page no longer blocks closing or quitting, a dead page offers
  **Reload**, and two instances started together both start
  ([frontend shell](architecture/frontend-shell.md)). Not yet checked by hand on the laptop.
- `/verstehen` in Oh My Pi no longer answers "Verstehen is unavailable": the transcript reader
  accepts the title line Oh My Pi writes before the session header
  ([graph](architecture/graph.md)). Not yet checked by hand inside Oh My Pi.
- **0.4.2** adds Live voice, lesson demos, compact mode, custom endpoints and background operation.
- **0.4.1** is released. Reopening a Code session [replays its terminal](architecture/terminal.md)
  at the sizes the output was written for, so a narrow pane no longer loses output or cuts the
  prompt. In a short window the mouse wheel scrolls the question card again.
- Google Antigravity no longer shows **Needs sign-in** on a machine without a keyring, such as
  the sync server: `agy`'s [login file](architecture/providers.md) is linked into its private folder.
- Closing a lesson after sending a message now frees it: the message box's undo history kept the
  whole closed lesson in memory.
- Codex no longer stays running after the app-launch model refresh: listing models
  [stops it again](architecture/providers.md) unless a conversation or sign-in still uses it.
- [Marimo Visualizer](architecture/plugins.md#marimo-visualizer) adds optional inline Python
  notebooks to lessons and practice through the new plugin tool renderer API. The built-in
  plugin and local Python execution each start off. macOS support is unverified and
  depends on whether the host can bind the separate loopback address `127.0.0.2`.
- Desktop plugin views can embed local web apps on `127.0.0.2` without receiving the desktop
  cookie. See [plugin authoring](plugin-authoring.md#embedding-a-local-web-app).
- **[PDF area selection](plans/pdf-area-selection.md)** is built: **Select area** on a PDF page sends
  the picture to Ask, Side chat, or the Drawing Pad, or copies it. Its choices wait for review in
  [decisions](decisions.md#waiting-for-your-review). Pen and touch drawing are not yet checked by
  hand.
- **[The slimmer top bar, compact mode and PDF Copy](plans/top-bar-and-pdf-copy.md)** are built: the
  desktop bar is 36 px (the Files, PDF and Notes toolbars under it 33 px), **Compact mode**
  ([plan](plans/compact-mode.md), off by default; Settings → Appearance,
  [compact mode](architecture/frontend-shell.md#compact-mode-and-the-top-bar)) hides the sidebar
  and the bars until the pointer reaches the left or top edge, and **Copy** in the
  PDF area bar puts the picture on the clipboard, which also makes **Select area** available in
  Code sessions and syllabus pages. Not yet checked by hand: pasting a copied area into another
  program from the installed app (QtWebEngine), the pin's look in a very narrow Code bar, and
  compact mode in the installed app (QtWebEngine, the Arch laptop). Its choices wait for review in
  [decisions](decisions.md#compact-mode-plan).
- On phones, quiz feedback stacks below the answer, and short question and practice docks
  scroll to show the submit arrow while typing. Practice recap actions leave room for the
  scroll button. Graph selection controls wrap, and the Chains view gives labels more space.
  On tablets, the sidebar opens regardless of the desktop preference. Rotation tests cover
  both the lesson and Side chat drafts.

- Phone right-panel screens (Side chat, Plan, Jobs) now isolate and hide the mounted lesson
  underneath and stack above its floating `z-20` dock/composer (with bottom safe-area padding), so
  the lesson composer and question dock no longer cover Side chat on phones. Question and practice
  dock footers now use the compact arrow submit button (`ArrowUp`) so the attach, model, and submit
  controls stay on one row on phones.

- Chat now declares the fields of all twelve settings changes to Antigravity, including
  `folder_id` and `instructions`. The user still reviews and applies each proposal.

- [Syllabus lessons](architecture/session.md#syllabus-launches) use prior work and direct
  prerequisites. **Learn this** keeps its original target. Automatic coverage checks run
  for new blocks, targeted launches and, after extracting the lesson, for a block that becomes
  done; failures allow study to continue and are logged. Objectives are matched by number, so
  a model that shortens their text no longer fails the check.

- **0.4.0** includes a [sync fix](architecture/sync.md) that stops a pending sign-in from
  polling the previous server after a switch. Drawing Pad keeps the current send target across
  link rotation. The macOS build retries detach when the disk image is still busy.

- **[Android APK](architecture/tooling.md)** builds a signed APK from a selected branch on demand
  without creating a tag or publishing a release. GitHub enables manual runs once the workflow
  reaches `main`.

- **[Phase 1](plans/adaptive-teaching-policy.md)** aligns both teaching modes around demonstrated
  understanding, adapts Side Chat depth and Practice hints, and lets the Prober and Teacher withdraw
  invalid assessments anywhere in the current lesson. The card preserves the original key alongside
  the correction. Saved evidence excludes the old verdict. No migration. The next step is to evaluate
  these teaching decisions over multiple turns before expanding Practice.

- **Adaptive Teacher prompts & check craft:** Updated Verstehen's shipped `teacher/10-planning.md`,
  `teacher/20-teaching.md`, `teacher/28-predictions.md`, and `teacher/30-question-principles.md`
  (`28-predictions.md` and `30-question-principles.md` shared with Problem-first mode) so
  strict-instruction models like `gpt-6.3-astra` stay at the learner's demonstrated level (dropping
  down only for the exact blocking prerequisite without over-drilling basics, then returning),
  combine worked-example → faded-completion → independent application with clear tables, symbol
  definitions, and 2–3 line topic-shift orientation (*roter Faden*), use predictions contingently
  rather than as a mandatory every-turn ritual, answer pure clarification questions without forcing
  a quiz, avoid "1 + 1" / spoon-fed checks in both `quiz` and `explain`, read blank `thinking` in
  context, and grade strictly and constructively without sycophancy. Zero migrations or UI changes;
  `Settings → Prompts` overrides stay intact. See [teaching](architecture/teaching.md) and
  [decisions](decisions.md).

- **Practice v2 Core:** Practice sessions now support compact dock actions (**Hint** draft-preserving,
  **Ask**, and `⋯` → **Show solution**, **Easier**, **Flag bad question**), `conclude(outcome="voided")`
  with immediate same-turn replacement, a compaction-proof live ledger (`ledger.py` / `ledger.ts`)
  with a top progress strip and **Wrap up**, and the `practice_summary` recap card with one-click
  **Practice again**, **Start remedial Teach**, and **Debrief in Chat** follow-ups preserving
  `folder_id` and `syllabus_block` links. The static `PRACTICE_V2_ADDENDUM` sits in instructions. The dynamic ledger is
  injected on `next`, `wrap_up`, and post-compaction messages to preserve thread reuse and caching.
  See [teaching](architecture/teaching.md) and [decisions](decisions.md).

- **Persisted composer drafts:** unsent composer text, quotes, and uploaded images are saved per
  session and for `/session/new` in device-local `localStorage` (`verstehen-composer-drafts`,
  capped at 100 entries) across lesson switches, navigation, and app restarts, and cleared on send
  or session delete. Unsent question answers, practice thinking and side questions are now
  saved the same way. See [session](architecture/session.md) and
  [decisions](decisions.md).

- **Antigravity for Cheap and Vision (v0.3.12):** Google Antigravity (`agy`) now serves Main,
  Cheap, and Vision (`session_kinds = None`) and can complete model setup alone. `AntigravityModel`
  supports function tools, image tool returns, and structured output tools by registering ephemeral
  MCP tools on `/api/antigravity/mcp` and holding `tools/call` open across Pydantic AI's tool loop.
  See [providers](architecture/providers.md) and [decisions](decisions.md).

- **Drawing Pad resilient connection, persisted token, and full fullscreen controls:** the built-in
  `drawing-pad` plugin now persists its token in `token.json` (`0o600`) across restarts, stores it
  in origin-scoped `localStorage` on the tablet for frictionless reloads/bookmarks without
  cross-port cookie leakage (with in-place **Reconnect** preserving the canvas on link rotation and
  navigating cleanly on IP/port changes), pauses tablet SSE when backgrounded so old tabs never
  exhaust browser HTTP/1.1 connection slots, adds aligned end-to-end upload/request timeouts and
  desktop `onResync` pending-drawing drain, updates the QR dialog's connected-pad count live,
  auto-saves unsent drafts with embedded images locally, and exposes **Saved**, **Clear**, and
  **Send to** alongside **Send** and **Exit fullscreen** in fullscreen mode. See
  [plugins](architecture/plugins.md).

- **Drawing Pad fullscreen, persistent settings, Excalidraw library, and saved drawings:** the
  built-in `drawing-pad` web app now stores last drawing preferences, Excalidraw's built-in Library
  items, and named saved drawings/templates in the plugin's desktop data directory (`prefs.json`,
  `library.json`, `drawings/<id>.json`), adds a **Saved** drawer (**Save**, **Save as**, **Open**,
  **Template**, **Delete**), and adds an immersive **Fullscreen** mode (hiding the top bar and
  requesting browser fullscreen when supported, with a floating **Send** / **Exit fullscreen**
  pill). See [plugins](architecture/plugins.md).

- **Adaptive quizzing (`Both` mode):** **Settings → Lesson → Quizzing** now offers **Both**
  (`quizzing: "both"`, alongside **Multiple choice** and **Free recall**, keeping **Multiple
  choice** as the default), arming both `probe` + `recall` for the Prober and `quiz` + `explain`
  for the Teacher so the model picks the format per question using editable guidance in
  `shared/20-question-tools.md`. Chat's `propose_settings_change` accepts `"both"`, and empty
  sync-guard migration `0031_quizzing_both.sql` requires paired servers to update before sync
  resumes. See [teaching](architecture/teaching.md) and [decisions](decisions.md).

- **Notes work in Obsidian:** saved notes keep wikilinks, embeds, callouts and tags intact, use
  image links Obsidian can follow, and contain no `<br />` lines except
  where an empty list item or two numbered lists need one. Older notes are repaired when
  opened, and callouts show as coloured boxes. See [decisions](decisions.md).

- **Sidebar folder Delete & Notes extraction placement:** sidebar folder **Delete** now ports
  LearnHarness `069a6a11`'s `DELETE /api/graph/sources/folders/{id}` with a confirmation dialog for
  non-empty folders (moving imported notes up to the parent instead of blocking deletion), and
  extracting a note from a session's Notes tab places the source into that session's folder (or
  unfiled at top level) instead of creating disk-path folders in the sidebar.

- **Move right-panel tools to main pane & model picker favorites:** on desktop and tablet, any
  right-panel tab (Files, Notes, Side chat, Plan, Jobs) can move into the main pane via the right
  panel header's **Move to main** button while the right panel switches to a companion tab (swapping
  when another tool is already in main), letting you pair **Files + Notes** or **Files + Side chat**
  side-by-side while the Lesson/Syllabus/Code view stays mounted underneath (and inert so hidden
  lesson shortcuts stay suspended). In the model picker, each model can be starred into a
  device-local **Favorites** group at the top (`verstehen-favorite-models`), and the **Use for new
  sessions** button is removed from the popover (**Settings → Models** still sets defaults). See
  [frontend shell](architecture/frontend-shell.md), [providers](architecture/providers.md), and
  [decisions](decisions.md).

- **[Workspace UX](plans/workspace-ux.md)** brings session setup into one place, adds device-local
  pins and a synced searchable archive (`sessions.archived`, migration `0032`), clearable filters, panel shortcuts, and one menu per file or folder.
  Files and Notes share document tabs and let the reader or editor use the full width in narrow
  panels. PDF display settings live under the zoom percentage. Both themes, lesson controls and
  Settings use the revised sizing and contrast. Failed job stop requests can be retried.
  No migration. See [frontend shell](architecture/frontend-shell.md) and [decisions](decisions.md).

- **[Folder Syllabus](plans/folder-syllabus.md):** any sidebar folder can open its Folder
  View (`/folder/{id}/syllabus` via the folder's Syllabus button or context menu, while clicking
  the folder name unfolds sessions as before) with a synced **Syllabus** (interactive Mermaid DAG with `PanZoom` + `ZoomControls` and List view, block status
  `not_started` / `in_progress` / `done` / `skipped`, priority, target date, exam date countdown,
  Markdown notes, linked sessions, auto-derived + manual Knowledge Graph concepts, on-demand AI
  **Check coverage** on the Cheap slot with 1-click **Learn this** launches, Chat
  `read_folder_syllabus` + `propose_syllabus` preview/Apply/Dismiss cards, and
  `mark_syllabus_block_done` inside block-linked Teaching/Practice sessions, plus a 1-click
  **Problem-first** exam-prep `teaching_style` toggle that swaps Prober/Teacher prompts to top-down
  problem-first fragments for linked Teaching sessions) plus desktop
  right-panel **Files** and **Notes** tabs scoped directly to that folder. Migration
  `0030_folder_syllabi.sql` means a paired server must be updated before sync resumes. Verify flow:
  `folder-syllabus`.

- **[Usability refresh](plans/usability-refresh.md)** includes the compact sidebar (split **New session**, multi-type
  filter in search, one-line rows, subtle scrollbars), the searchable model menu grouped by
  account with immediate Settings saves, Notes preview blocks, a shared Notes/Files folder tree
  with inline **New note** and **New folder**, and the personal **My notes** folder with
  **Settings → Notes** (Open, Move, Use existing), and the visual choices for controls,
  questions and the dock (soft corners, labelled grading, neutral confidence, an
  **Explanation** panel, a thin dock divider, red Stop). First-review fixes: **Use existing
  folder** keeps open note tabs and drafts, inline **New note** / **New folder** are confined to
  the session's folders and My notes, and the default notes folder is canonical. Next: review and
  the pre-PR checks.

- **Collapsible question and practice docks:** expanded question and practice cards now have a
  header **Collapse** button that folds them into their bottom bar while preserving selections and
  drafts (staying folded across scrolling until reopened), and Android **Back** folds an open card
  before offering Dismiss/Discard on a second press. See
  [frontend shell](architecture/frontend-shell.md) and [decisions](decisions.md).

- **Markdown learner inputs:** the composer, side chat, question dock, and practice dock format
  Markdown as you type (`components/markdown-input.svelte`, headless Milkdown), and sent learner
  messages, answers, and thinking render as Markdown (`markdown/learner-markdown.svelte`). Its
  differences from LearnHarness are in [decisions](decisions.md#frontend); verify flow
  `markdown-composer`.

- **[Revert a learner action](plans/revert-chat-answers.md):** hovering, focusing or tapping a
  message, answer, dismissal, practice work, Next, queued message or side question shows **Revert**.
  After a confirmation that lists the losses, the session returns to just before it, permanently, and
  the input comes back as a draft, replacing an unsent one the confirmation named. It can
  extract the teaching about to be deleted into the graph first (off by default). Migration
  `0029_session_rewinds.sql` means a paired server must be updated before sync resumes. See [session](architecture/session.md#rewind); its choices wait in
  [decisions](decisions.md#waiting-for-your-review).

- **Side chat Send to main:** each side thread has a **Send to main** switch, on by default as in
  LearnHarness. Off keeps the thread from the tutor; turning it on later delivers what is missing
  with the next message. Migration `0028_side_thread_share.sql` means a paired server must be
  updated before sync resumes. See [sidechat](architecture/sidechat.md).

- **Markdown `Ctrl+C` copy:** selecting rendered Markdown across the side chat, main transcript,
  Markdown file previews, question/practice cards, plugin Markdown, and Notes AI preview and
  pressing `Ctrl+C` copies reconstructed Markdown (`text/plain`), with plain code inside one code
  block and cell Markdown inside one table cell. See [sidechat](architecture/sidechat.md) and
  [decisions](decisions.md#waiting-for-your-review).

- **[Drawing Pad core plugin](plans/drawing-pad-plugin.md):** a built-in desktop core plugin
  (`drawing-pad`, starting disabled in **Settings → Plugins**) that runs a token-protected LAN
  server hosting an offline Excalidraw canvas. Clicking **Drawing pad** in any Teaching, Practice,
  or Chat session top bar shows a QR code for your tablet/phone; tapping **Send** on the tablet
  attaches the exported PNG to the active Question Dock, Practice Dock, or composer via
  `ctx.app.attachSessionImages`. The pad can also send to **Side chat** or the open **Note**, and
  **Send to Drawing Pad** on figures, Mermaid diagrams, and zoomed message images puts them on the
  pad's canvas. See [plugins](architecture/plugins.md).

- **[Saved session evidence tools (PR 3 of 3)](plans/session-evidence-tools.md):** Prober,
  Teacher, and Practitioner get read-only `query_sessions` (single SQLite `SELECT`/`WITH` over
  projected `sessions`, `events`, and `side_messages` for Teaching and Practice sessions) and
  `grep_sessions` (regex/literal search with snippets and exact coordinates), toggleable via
  **Settings → Tools → Session tools** (synced, on by default; empty sync-guard migration
  `0027_session_tools.sql`). Its decisions wait in [decisions](decisions.md#saved-session-evidence).

- **[Images in question answers & practice (PR 2 of 3)](plans/dock-clipboard-images.md):**
  the Question Dock (free-text answers and choice-question thinking) and Practice Dock (**Your
  thinking**) accept pasted and attached images (with an Attach image button in the dock footer,
  recorded in [decisions](decisions.md#frontend)), allow image-only free-text and practice
  submissions, display submitted images on answered and thinking cards, replay them to vision
  models, and transfer them over sync (empty sync-guard migration `0026_dock_images.sql`).

- **[LearnHarness v0.9.0 / v0.9.1 polish (PR 1 of 3)](plans/lh-090-polish.md):** Claude Code
  lessons pin `--permission-mode default`; compaction cuts skip failed and aborted assistant
  replies; block copy buttons copy ready-to-paste Markdown (`$$…$$` display math, fenced Mermaid,
  inline-formatted GFM tables); **Ask** and **Side chat** selections reconstruct Markdown; live
  Plan nodes link to their teaching passages with scroll and highlight; and expanded Plan,
  Mermaid (with pan/zoom), images, and figures fill the window edge-to-edge. Its decisions wait
  in [decisions](decisions.md#waiting-for-your-review).

- **[Inline Notes AI](plans/notes-ai-edit.md):** the Notes tab can rewrite selected text or write
  at the cursor (selection toolbar, **AI** button, Ctrl+Shift+K). The reply streams into a preview
  with Stop, Refine, Raw, Discard and Accept; Accept is one undoable change. It uses Cheap by
  default, Main on request, and the redacted lesson only with **Include lesson**. Checked with the
  fake model only. Its decisions wait in [decisions](decisions.md#waiting-for-your-review).

- **[Codex app-server provider](plans/codex-app-server.md):** Codex (`codex app-server`, min
  `0.177.3`) is added alongside ChatGPT, Claude Code, and Antigravity and serves Main, Cheap, and
  Vision (`session_kinds = None`) on one shared multiplexed process with a private
  `<data dir>/codex/` (`CODEX_HOME`, protected from learner file tools), `chatgptDeviceCode`
  sign-in on desktop and `--server`, and native web search for Research. An empty migration (0025)
  guards the synced `background.codex` setting. Verified offline with fake Codex, an offline
  contract test against real `codex-cli 0.177.3` + mock API, and Playwright flows; real device-code
  sign-in and a >10-minute live held question remain laptop hand checks. Its orchestrator decisions
  wait in [decisions](decisions.md#waiting-for-your-review).

- **Prompt caching optimizations & per-turn cache hit stats:** ChatGPT session turns and Side Chat
  answers now send sticky `session_id` routing headers and `openai_prompt_cache_key`; Side Chat
  freezes the initial `<lesson>` in helper `instructions` and appends `<lesson-update>` deltas and
  per-exchange working notes; attached files are queried on demand via `list_attached_files` without
  mutating the system prompt; Antigravity idle eviction is raised from 5 to 15 minutes; and
  the Session stats Turns popover shows per-turn cache hit percentages. See
  [providers](architecture/providers.md), [sidechat](architecture/sidechat.md), and
  [session](architecture/session.md).

- **[Folder instructions and practice history](plans/folder-instructions-and-practice-history.md)**:
  a sidebar folder's **Instructions…** holds synced Markdown that Teaching, Practice and Chat
  sessions in it and below follow from their next turn (nearer folder wins; Code excluded); Chat
  can also read saved folder instructions via `list_sessions_and_folders` and propose setting,
  updating, or clearing them via `propose_settings_change` (`folder_instructions`).
  Station Practice launches go to the lesson's folder and break ties by oldest practice, and the
  page shows problems, last practice, per-idea counts and an attempt history that opens each
  problem. An empty migration (0024) makes older peers refuse the sync handshake. Its decisions
  wait in [decisions](decisions.md#waiting-for-your-review).

- **[Markdown notes](plans/markdown-notes.md):** desktop sessions have a Notes tab that edits
  local Markdown files with Milkdown Crepe (including live Mermaid diagram previews and `/mermaid`),
  with autosave, conflict handling, pasted images, **New note here** on folders in Files, and an
  explicit **Extract** into the knowledge graph. **Symbol** (Ctrl+Shift+M) searches math symbols
  by name, command or ML term (including custom symbols added via Chat's `propose_settings_change`)
  and inserts them as inline math. The desktop right panel now runs
  full-height with its tabs in the top bar (up to 80% wide). See [session](architecture/session.md).

- **ChatGPT failures** say when the account's usage limit is reached, and the log records the
  provider error behind "could not be reached".

- **Newer ChatGPT model versions** such as `gpt-6.3-astra` get thinking levels and request
  settings from their family's newest version Pydantic AI knows. See [providers](architecture/providers.md).

- **[Simplification, wave 5](plans/simplification.md)** replaces hidden question measurements
  with a responsive grid, shares launch checks, proposal actions, settings controls and graph
  dialogs, and simplifies file refresh. Short cards keep the default width. See the
  [layout tradeoff](decisions.md#waiting-for-your-review).

- **[Simplification, wave 4](plans/simplification.md)** shares question and practice validation,
  batches extraction work, and avoids rebuilding the graph for position saves. PDF notes use
  PyMuPDF text spans. See the [PDF tradeoff](decisions.md#waiting-for-your-review).

- **[Simplification, wave 3](plans/simplification.md)** covers learner file access, Side Chat
  queries, usage logging, worker progress, plugin activation and terminal fonts. The database
  schema and learner workflows stay the same.

- **[Simplification, wave 2](plans/simplification.md)** covers turn preparation, provider
  transports, app shutdown and shared proposal routes. Turn startup shares agent configuration across roles
  and reuses unchanged lesson history during preparation. See the [review queue](decisions.md#waiting-for-your-review)
  and the [known gap](roadmap.md#known-gaps) when a model changes during preparation.

- **[Simplification, wave 1](plans/simplification.md):** sync uses one table map for validation, snapshots
  and conflict copies. Server setup shares one recovery path across install failures. A busy lesson's missing image no longer blocks other lessons from syncing.
  See [sync](architecture/sync.md) and the [review queue](decisions.md#waiting-for-your-review).

- **Background job failures** expand on their original chat rows as soon as the jobs feed reports
  them. Answering a question no longer repeats those errors beside a retry. The Jobs tab
  keeps the session's finished, failed and cancelled jobs available after reopening.

- **ChatGPT discovery:** Settings → Models → Refresh model lists now includes new models before
  bundled pricing data knows their IDs. Known incompatible families stay out of the picker.

- **Lesson quotes** ([plan](plans/lesson-quotes.md)): selecting tutor text, questions and problems included, offers **Ask** (quote it
  into your message, the open question's notes, or the open problem's thinking) and **Side chat** on
  one toolbar shared with file text. Quotes are saved as `LessonReference`s, shown as chips and then
  cards, and read by the model, side chat, and compaction. An empty migration (0022) makes older
  peers refuse the sync handshake until updated. Its decisions wait in
  [decisions](decisions.md#waiting-for-your-review).
- **Editable Side Chat prompts:** Settings → Prompts → Side Chat exposes Base and Style through
  the existing prompt override editor.
- **Station Practice** ([plan](plans/station-practice.md)): the sidebar's **Station Practice** opens
  `/stations`, a checklist of each lesson plan's stations with the ideas each taught and how often
  each was solved in practice, and starts a Practice session on a station's ideas. Derived on read;
  the link to the station is saved in the Practice session's graph-context marker. Its decisions
  wait in [decisions](decisions.md#waiting-for-your-review).

- **Chat graph proposals:** Chat (including Antigravity) can preview additions, edits, merges and deletion for the learner to apply selectively. Changes and outcomes commit together; extraction blocks Apply with a retryable 409. Code agents remain read-only. Delayed peer links can recreate removed logical node ids under the existing sync protocol; see graph architecture and the review decisions.

- **Editable extraction prompts:** Settings → Prompts → Extraction exposes whole Lessons, Notes and desktop Code sessions prompts, with synced overrides. Auditor instructions stay fixed.

- **`main` is `v0.3.7`.** Everything in the [roadmap's Done list](roadmap.md#done) is released:
  the teaching loop, practice, the knowledge graph, the Chat and Code agents, plugins, session
  files, the Android app and two-way sync, and the Arch, Android, and macOS builds.
- **`dev` is ahead of `main`** with Code terminal keepalive (PR #86) plus the 2-session live
  cache cap and 10-minute idle eviction timer, the LH catch-up for
  teaching (PR #87), prompts, worker caps and side chat (PR #89), and providers, graph and file
  safety (PR #92), idle memory cleanup (PR #88), the context-update order fix (PR #91), folder
  files (PR #95), and the graph label and adaptive question layout ports (LH `8ff4e990`;
  `a1442fe5`, `f9d51783`, `22c51bdc`, `09d2caa3`).
- **Antigravity lessons** ([plan](plans/antigravity-lessons.md)): Google Antigravity (`agy`)
  runs Teaching, Practice, and Chat sessions and can be the default Main model. Cheap and Vision
  still require another account. Questions stop its loop and answers continue the live process;
  the probe handoff restarts it with the teacher's tools. Verified offline, and a real lesson and
  Practice session worked. Its decisions wait in
  [decisions](decisions.md#waiting-for-your-review).
- **Folder files** ([plan](plans/folder-files.md), PR #95): a sidebar folder's **Files…** attaches
  folders and files that every Teaching, Practice, and Chat session in it and its subfolders can
  read, live. Its orchestrator decisions wait for your review in
  [decisions](decisions.md#waiting-for-your-review).
- **Code session Files panel & Copy path:** local desktop Code sessions now get a viewer-only
  **Files** right-panel tab (explicit attachments plus inherited sidebar-folder roots, with no Side
  chat, Ask/quote buttons, or Code agent prompt/MCP injection), and all sessions and folder-files
  dialogs have a **Copy path** button on every attached or browsed file and folder.
- **Files manual refresh:** the toolbar’s **Refresh files** updates roots, expanded folders, and
  the active document from disk while keeping tabs and reading positions.
- **All implementation decisions up to PR #92 were reviewed and kept** on 2026-12-07.
- **Idle cache cleanup:** every cleanup releases the Markdown trees after five quiet seconds,
  before desktop GC; hidden windows also release the highlight, parse and Mermaid caches.
- **PDF viewer memory:** attached PDFs load by URL with safe byte ranges and
  bounded backend streaming. Pages render within a two-page buffer (unloaded beyond three) at at
  most 2× pixel density; unloading releases canvases and PDF.js page caches, and closing destroys
  the document worker.
- **Desktop startup:** a native Qt starting outline avoids a temporary HTML renderer; Chromium
  disables the Back-Forward Cache and requests one renderer. With `VERSTEHEN_DEVTOOLS=1`, DevTools
  attach lazily on F12 and detach/dispose on close so no idle DevTools renderer stays alive.
  Offscreen shell checks cover startup, failures, DevTools, downloads, and link blocking; live
  laptop memory remains a hand check.

- **Desktop/backend memory & turn latency:** the desktop HTTP cache is capped at 8 MiB, unused
  browser services are disabled, and demo checks keep isolated profiles without HTTP caches. Linux
  desktop and Chromium children use bounded glibc heap defaults (`MALLOC_ARENA_MAX=4`, applied via
  `mallopt` before `QApplication` as well as in the environment, with `MALLOC_TRIM_THRESHOLD_` and
  `MALLOC_MMAP_THRESHOLD_`); backend Python/SQLite/MuPDF/native cleanup
  runs every five minutes and right after `pdf`/`visual` jobs finish. The `mcp-servers` core plugin
  keeps stdio MCP server connections and discovered tool schemas warm across turns with a 15-minute
  idle timeout (reaping idle subprocesses and restarting on command/arg/env changes or plugin
  shutdown).

- **Cross-device jobs.** Laptop and server share the current execution and keep each lesson's
  delivery and cancellation independent. A result already synced behind a question travels in the
  answer turn even when its execution owner is offline. Idle wakes require a focused lesson.
  Jobs shows the execution owner and wait reason, previews results, and offers explicit restart
  after the owner becomes unreachable and progress stalls. Settings → Sync manages mapped folders.
  The phone lists mappings in Settings → Connection.

## Next

1. Release `dev` → `main` with green CI (`ci` and `android-debug`), then tag the next version.
2. The [backlog](roadmap.md#backlog): the plan diagram label port and the flaky `graph-canvas` and
   `job-demo` flows.
3. M11b and the [session terminal](plans/session-terminal.md); see the [roadmap](roadmap.md#next).
4. Hand checks on the laptop, listed in [known gaps](roadmap.md#known-gaps): Qt shell memory and
   input, Code sessions, session files, live MCP servers, and a fresh `make verify-live`.

## Open questions

None.
