# Code sessions, step 1: project folder and terminals (`kind = "code"`)

> Status: **approved by the user (2026-12-01).** Ready for implementation on Pixal in a branch off
> `dev`. This feature has no LearnHarness counterpart.

## Overview

A fourth session kind, **Code** (`kind = "code"`), for practical work: you pick a project folder and
work in terminals inside Verstehen, running your shell (nvim, tmux, tests, git) or a coding agent's
own TUI (Claude Code, Codex). Step 1 builds the terminals only. **Step 2** (a later plan) turns this
into the Code agent: Verstehen's teaching philosophy and your knowledge base injected at launch,
resumed agent conversations, and extraction of what you learned into the graph.

```
Svelte: Code page ── tabs, one split each (xterm.js) ──WebSocket──▶ FastAPI: TerminalService
   │                                                                 └─ openpty + subprocess: $SHELL / claude / codex
   │                                                                    (cwd = project folder)
   └─ "Choose folder…" ──▶ POST /api/code/pick-folder ──Qt signal──▶ QFileDialog (Qt main thread)
SQLite: sessions.kind += 'code'; code_sessions(session_id, folder, layout)
Settings → Terminal: font, size, ligatures (backend lists fonts and serves the chosen font file)
```

- **What the user notices:**
  - **New → Code** in the sidebar header, `/session/new`, and a folder's context menu (**New code
    session here**). The new-session screen shows **Choose folder…** (the native folder dialog) and
    **recent project folders**. The session is titled with the folder name.
  - The Code session page is a terminal area with **tabs**. **+** offers **Shell**, **Claude Code**,
    and **Codex**; an agent appears only when it is installed (found on `PATH`). Each tab can
    **split once**, right or down, with a draggable divider; tmux inside a pane does the rest.
  - Terminals keep running while you open lessons or other sessions and end when the app quits.
    Reopening a Code session after a restart restores its tabs and splits, each pane started fresh
    with what it ran (shell or agent).
  - **Settings → Terminal:** font (installed monospace fonts), size, and **Ligatures** (off by
    default). Changes apply to open terminals at once.
  - The sidebar filter gains **Code**; a Code session's header shows the folder path and a terminal
    icon, with no model picker, stats bar, compaction, Plan/Jobs tabs, or side chat.
- **What changes:**
  - **Storage:** migration `0013_code_sessions.sql` widens `sessions.kind` to
    `('teach', 'practice', 'chat', 'code')` (the FK-safe rebuild from `0011`) and adds
    `code_sessions(session_id PK → sessions ON DELETE CASCADE, folder TEXT, layout TEXT JSON)`.
    Recent folders are a query over `code_sessions`.
  - **Sync:** Code sessions and their `code_sessions` rows are never pushed, pulled, or tombstoned.
  - **Backend:** a new `verstehen.terminal` package (`TerminalService`, PTY processes, agent
    detection, fonts), a WebSocket route, the Code session routes, and a Qt folder-dialog bridge in
    `verstehen.desktop`.
  - **Frontend:** the Code page, tabs and split, xterm.js, the new-session entry, Settings →
    Terminal, sidebar badge and filter.
- **Not in step 1:** the Code agent (injected prompt, knowledge MCP tools, `--session-id`), resuming
  agent conversations, extraction into the graph, the Markdown viewer, the file tree, notebooks.

## User decisions

- **Purpose and direction:** a separate **Code** agent (like Chat), not the teacher: no quizzes while
  coding; it carries Verstehen's teaching philosophy, reads the knowledge base, and its transcript is
  extracted afterwards (step 2).
- **Agents run as their own TUI in an embedded terminal**, launched by Verstehen with per-launch
  flags in step 2 (`claude --append-system-prompt / --mcp-config / --session-id`, `codex -c …`). No
  hooks or MCP servers the user installs by hand; nothing is active outside sessions started here.
- **Extraction rule (step 2):** coding sessions add knowledge as **seen/used**; **mastered** only
  when the learner explained it themselves.
- **Step 1 launches agents plainly:** `claude` or `codex` in the folder, nothing injected.
- **Agent menu:** Shell (`$SHELL`), Claude Code, and Codex, each agent only when found on `PATH`.
- **Transport:** a **WebSocket** on FastAPI, not `QWebChannel` (testable in `make verify`, one path
  from the page to the backend). It requires the session cookie, rejects any `Origin` other than the
  app's own. Code and terminal routes exist only in desktop mode and in explicit verification mode
  (`VERSTEHEN_VERIFY_TOKEN`, cookie required, same check); plain browser-only and server mode get 404.
- **PTY:** `os.openpty()` and `subprocess` through `setsid --ctty` (changed from `ptyprocess`
  after review round 1: no Python code runs in the forked child), read with `asyncio`'s `add_reader` on its file descriptor. Frontend:
  `@xterm/xterm` with the `fit`, `web-links`, and `webgl` addons.
- **A Code session is a session row** (`kind = "code"`), **laptop-only, never synced**.
- **Terminal lifetime:** as long as the app runs; switching sessions keeps them running; quitting
  ends them.
- **Layout:** tabs, each with at most one split (two panes, right or down).
- **Folder choice:** the native folder dialog (`QFileDialog`, through the demo-runner-style
  Qt-thread bridge) plus a recent-folders list. Desktop only.
- **After a restart:** restore tabs, splits, and what each pane ran, started fresh. Resuming agent
  conversations is step 2.
- **Settings → Terminal:** font (installed monospace fonts listed through fontconfig), size, and a
  **Ligatures** switch, off by default. The official `@xterm/addon-ligatures` needs Node.js, so the
  backend locates and serves the chosen font file and the page parses it with `font-ligatures` and
  joins characters through xterm's character joiner. A spike (Task 1) checks this first; if it
  fails, the orchestrator stops and brings the result to the user.
- **Defaults:**
  1. While a terminal has focus, every key goes to it (Ctrl+J and Esc included); Verstehen's
     shortcuts work again once focus leaves the terminal.
  2. 10,000 lines of scrollback per terminal, in memory only.
  3. Terminal colours follow the app's light/dark theme.
  4. Deleting a Code session ends its terminals and removes the session; it never touches the
     project folder.
  5. Desktop only; the phone and server never see Code sessions.
  6. The sidebar filter gets **Code** (`Teaching | Practice | Chat | Code | All`).
  7. A Code session uses no Verstehen model: no model picker, stats bar, compaction, or side chat.

## Tasks (commit order)

### 0. Plan and decisions (orchestrator)
- `docs/plans/code-sessions.md`, `docs/decisions.md` (the decisions above until implemented; the
  no-LearnHarness-counterpart difference permanently), `docs/status.md`.

### 1. Spike: ligatures without Node
- In `docs/spikes/`, a throwaway page (not shipped) with `@xterm/xterm`, the `webgl` addon, and
  `font-ligatures` loaded in plain Chromium: fetch a ligature font file (e.g. Fira Code or
  JetBrains Mono) from a static path, parse it with `font-ligatures`' buffer loader, and register a
  character joiner that joins the ranges it finds. Check `=>`, `!=`, `->`, `===` render joined with
  the WebGL renderer, and note the parse time and bundle size.
- Write the result to `docs/spikes/terminal-ligatures.md`: works / does not, what the joiner needs,
  and any renderer limit. **If it does not work with the WebGL renderer, stop and report to the user
  before Task 8.**

### 2. Storage and sync: `kind = "code"` and `code_sessions`
- `store/migrations/0013_code_sessions.sql`: widen `sessions.kind` (copy `0011`'s rebuild, keep the
  `delete_session_usage` trigger and `session_create_requests`), create `code_sessions`.
- `store/`: a `CodeSessionsStore` (`create`, `get`, `save_layout`, `recent_folders(limit)`);
  `SessionKind` gains `"code"`; `store/sync.py` payload literal gains `"code"` and every outgoing
  change, snapshot, and tombstone query skips `kind = 'code'` sessions; incoming `code` rows are
  rejected.
- Existing `kind != "teach"` exclusions (extraction, coverage, chains, delete dialog) already cover
  `code`; check each and the session list/search queries.
- Tests (`backend/tests/store/`, `backend/tests/sync/`): migration keeps existing rows; layout round
  trip; recent folders newest first, deduplicated; a Code session never appears in a push, snapshot,
  or tombstone; deleting a session deletes its `code_sessions` row.
- Scoped check: `make check AREA='store sync'`.

### 3. `TerminalService` and PTY processes
- New `backend/src/verstehen/terminal/` (new test area `terminal` in `tools/test_areas.py`;
  import-linter: beside `jobs | sidechat | graph | plugins`):
  - `pty_process.py`: `PtyProcess` opens a PTY pair and starts `setsid --ctty argv` with `subprocess.Popen`
    (cwd, env, size set by `TIOCSWINSZ`);
    output read through `loop.add_reader` and handed to subscribers; `write`, `resize`
    (`setwinsize`), `terminate` (SIGHUP, then SIGKILL after a short grace); 10,000 lines of
    scrollback kept as raw output with a byte cap for a reattaching page.
  - `service.py`: `TerminalService` owns every terminal by id and session id: `open(session_id,
    pane_kind)` (`shell` → `$SHELL -l`, `claude`, `codex`; `TERM=xterm-256color`,
    `COLORTERM=truecolor`), `attach`, `close`, `close_session`, `close_all` on app shutdown.
    Unknown or missing agents are refused.
  - `agents.py`: `available_agents()` via `shutil.which` for `claude` and `codex`.
- No new dependency (`ptyprocess` dropped after review round 1).
- Tests (`backend/tests/terminal/`): `echo` in a real shell comes back; resize reaches the child
  (`stty size`); exit closes the terminal and notifies subscribers; `close_session` ends only that
  session's terminals; `close_all` leaves no child process; a missing agent is refused; reattach
  replays scrollback.
- Scoped check: `make check AREA='terminal'`.

### 4. Routes: Code sessions, WebSocket, agents, fonts
- `api/code.py`: create a Code session (`folder` must be an existing directory; title = folder
  name), get one with folder, layout, and running terminals, `PUT .../layout` (the reconcile: saves
  the layout, closes removed panes' terminals, opens missing ones), `POST .../restore` (reconciles the
  saved layout on open), recent folders, available agents. There are no standalone open/close
  routes. `api/terminal_ws.py`: `GET /api/terminals/{id}/ws`, the **WebSocket pattern**
  (cookie check, `Origin` must equal the app origin, refused outside desktop and verification mode); binary frames for
  output and input, a JSON frame for resize and exit.
- Deleting a session (`SessionService`) calls `TerminalService.close_session` for Code sessions.
- Fonts: `GET /api/terminal/fonts` (monospace families from `fc-list :spacing=mono family`),
  `GET /api/terminal/font-file?family=` (path from `fc-match -f '%{file}'`, served only when the
  file is a font that fontconfig reports; nothing else on disk is reachable).
- All Code and terminal routes return 404 in server and plain browser-only mode; verification mode
  (`VERSTEHEN_VERIFY_TOKEN`) requires the same cookie, and `make verify` sets it.
- A subscriber's pending output is byte-capped; a lagging WebSocket closes with code 4001 and the
  page reattaches from the scrollback. Closing a terminal also kills the PTY's foreground job.
- Tests (`backend/tests/terminal/`, `backend/tests/shell/`): missing cookie, foreign `Origin`, and
  server mode are refused; a WebSocket round trip echoes input; folder must exist; deleting a Code
  session ends its terminals; the font-file route refuses a non-font path.
- Scoped check: `make check AREA='terminal shell session'`.

### 5. Native folder dialog
- `desktop/folder_picker.py`: `DesktopFolderPicker`, a `QObject` on the Qt main thread opening
  `QFileDialog.getExistingDirectory` (portal on Wayland), called from the server thread with a
  queued signal and an `asyncio` future (copy `DesktopDemoRunner`'s bridge). Cancel returns `None`.
  `app.py` injects it in desktop mode; a fake picker in verify and tests.
- `POST /api/code/pick-folder` returns the chosen path or `null`.
- Tests: the route with a fake picker; an offscreen Qt smoke marked `slow`.
- Scoped check: `make check AREA='shell'`.

### 6. Frontend: Code sessions, tabs, split
- `app/src/lib/code/`: `code-page.svelte` (folder badge, tabs, **+** menu from available agents,
  split right or down, draggable divider, close pane/tab), `terminal-pane.svelte` (xterm.js with
  `fit`, `web-links`, `webgl`; WebSocket attach; resize on size change), `layout.ts` (tabs and
  panes, sent with the reconcile `PUT` after each change and restored on open through the restore
  `POST`, which starts fresh terminals for exited panes).
- **One bar:** the page passes its controls to the app's top bar (`setCodeControls` on the plan
  panel context), right of the session title: folder name (full path as tooltip), tabs (scroll
  horizontally; a tab shows its pane kinds, e.g. "Shell" or "Shell + Codex"), **+**, split buttons.
  There is no tab row and no per-pane header: a split pane shows a small × in its top-right corner
  on hover or focus; an unsplit pane has none; an exited pane shows a subtle "Exited" line and a ×.
- Focus: while a terminal has focus, Verstehen's global shortcuts (Ctrl+J, Esc ladder, search,
  question keys) do not fire; xterm gets every key.
- `/session/new?mode=code`: **Choose folder…** and recent folders; New → Code in the sidebar
  header and **New code session here** in the folder menu; sidebar filter **Code**; the header
  badge (terminal icon and folder path); no composer, model controls, stats, or right panel tabs.
- Theme: xterm colours from the app's theme variables, updated on theme change.
- Tests (vitest): layout reducer (split once only, close collapses, restore); shortcut suppression
  while a terminal is focused.
- Verify flows: `code-session` (create with the fake picker, open a shell, type `echo hi`, see
  `hi`, split, add a tab, reload, layout restored: running shells reattached with the same PID, an exited pane replaced), `code-shortcuts` (Ctrl+J in a
  focused terminal does not open side chat). Feature-map entries.
- Scoped check: `make check AREA='terminal session'`, `make verify FLOW='code-session code-shortcuts'`.

### 7. Settings → Terminal: font and size
- Settings: `terminal: {font_family, font_size, ligatures}` in typed settings (laptop-only, not
  synced); `settings-terminal.svelte` with a font picker from `/api/terminal/fonts`, a size field,
  and the Ligatures switch (wired in Task 8). Open terminals update at once.
- Tests: settings round trip; verify flow `code-terminal-settings` (font size change reaches an open
  terminal).
- Scoped check: `make check AREA='terminal'`, `make verify FLOW='code-terminal-settings'`.

### 8. Ligatures
- Per the Task 1 spike: when the switch is on, fetch the chosen font file, parse it with
  `font-ligatures`, and register xterm's character joiner; off removes the joiner. Fonts without
  ligatures change nothing.
- Tests: the joiner ranges for a bundled test font; verify flow screenshot with ligatures on.
- Scoped check: `make check AREA='terminal'`, `make verify FLOW='code-terminal-settings'`.

### 9. Docs sync, review rounds, full verification, PR into `dev`
- New `docs/architecture/terminal.md` (area doc), `docs/architecture.md` (area map, layers),
  `architecture/{store,sync,frontend-shell,api-and-events}.md`, `docs/patterns.md` (WebSocket route
  and Qt-thread picker if it is a second bridge), `docs/feature-map.md`, `docs/decisions.md` (remove
  implemented decisions; keep the LearnHarness difference), `docs/roadmap.md`, `docs/status.md`.
- Review rounds per [workflow](../workflow.md); full `make check` and `make verify`; `make app`;
  hand check on the laptop: nvim and tmux keys, Claude Code and Codex TUIs, the folder dialog on
  Wayland, ligatures, and that quitting leaves no shell or agent process. Push and open a PR into
  `dev`.
