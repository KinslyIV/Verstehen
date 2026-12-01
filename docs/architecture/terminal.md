# Terminal (Code sessions)

Owns the **Code** session kind (`kind = "code"`): a project folder with tabbed terminals running a
shell or a coding agent's own TUI (Claude Code, Codex). Step 1 only hosts terminals; the Code agent
(injected prompt, knowledge tools, resumed conversations, extraction) is step 2 ([plan](../plans/code-sessions.md)).
Verstehen-only, no LearnHarness counterpart ([decisions](../decisions.md#code-sessions)). Linux only
(`setsid`, `pidfd`).

## Code map

Backend, `backend/src/verstehen/`:

| File | What it holds |
|---|---|
| [`terminal/pty_process.py`](../../backend/src/verstehen/terminal/pty_process.py) | `PtyProcess`, `ScrollbackBuffer`, `TerminalSubscription` and its events |
| [`terminal/service.py`](../../backend/src/verstehen/terminal/service.py) | `TerminalService`: every live terminal by id and session; `build_terminal_env` |
| [`terminal/agents.py`](../../backend/src/verstehen/terminal/agents.py) | pane kinds (`shell`, `claude`, `codex`), `available_agents`, `resolve_pane_argv`, `TerminalRefused` |
| [`terminal/fonts.py`](../../backend/src/verstehen/terminal/fonts.py) | monospace font listing and font-file resolution through fontconfig |
| [`terminal/folder_picker.py`](../../backend/src/verstehen/terminal/folder_picker.py), [`desktop/folder_picker.py`](../../backend/src/verstehen/desktop/folder_picker.py) | the `FolderPicker` protocol and a fixed-answer picker; the Qt dialog bridge |
| [`api/code.py`](../../backend/src/verstehen/api/code.py), [`api/terminal_ws.py`](../../backend/src/verstehen/api/terminal_ws.py) | Code and terminal routes; the WebSocket |
| [`store/code_sessions.py`](../../backend/src/verstehen/store/code_sessions.py) | `CodeSessionsStore` |

Frontend, `app/src/lib/code/`: `code-page.svelte` (tabs, split, one top bar), `terminal-pane.svelte`
(xterm.js and its socket), `layout.ts` (tab and pane reducer), `live-terminals.svelte.ts` (the
live-terminals store), `reconnect.ts`, `focus.ts`, `theme.ts`, `terminal-settings.svelte.ts`,
`ligatures.ts`. Settings: `lib/components/settings-terminal.svelte`. New-session screen:
`lib/components/new-session.svelte` (`?mode=code`).

## Storage

- Migration [`0013_code_sessions.sql`](../../backend/src/verstehen/store/migrations/0013_code_sessions.sql)
  widens `sessions.kind` to include `code` (the FK-safe rebuild from `0011`) and adds
  `code_sessions(session_id PK → sessions ON DELETE CASCADE, folder, layout JSON)`. Recent project
  folders are a query over `code_sessions` (newest session first, distinct).
- The session row and its `code_sessions` row are inserted in one transaction (optionally with a
  folder placement). The title is the folder name.
- **Never synced.** Outgoing changes, snapshots, and tombstones skip code sessions, `append_sync_log`
  returns nothing for them, and an incoming `code` row is rejected ([store](store.md)).
- Terminal appearance (`font_family`, `font_size` 8 to 32, `ligatures`) is the typed `terminal`
  setting; it stays local too.

## Processes

- **`PtyProcess`** opens a PTY with `os.openpty()` and starts the child with `subprocess.Popen` through
  `setsid --ctty`, so no Python runs between fork and exec. Size is set with `TIOCSWINSZ`. Output is
  read with `loop.add_reader` on the master fd; writes queue and drain with `add_writer`.
- **Exit is reaped with a `pidfd`**, independent of output, so a quiet or output-blocked child still
  ends the terminal and notifies subscribers (`TerminalExit`).
- **`terminate`** is idempotent: SIGHUP to the shell's process group and the PTY's foreground group
  (`tcgetpgrp`, never the app's own), then SIGKILL after a 0.5 s grace. Closing a terminal ends its
  foreground job too.
- **Scrollback** is raw output kept as lines, capped at 10,000 lines and 2 MiB, in memory only. A
  subscriber gets the scrollback snapshot on attach, then live output.
- **A subscriber's pending output is byte-capped** (1 MiB). Past it, the subscription is dropped with
  `TerminalLagged`; the socket closes with code **4001** and the page reattaches from scrollback.
- **`TerminalService`** owns terminals by id: `open` (validates size, folder, pane kind; `shell` runs
  `$SHELL -l`, agents only when on `PATH`; `TERM=xterm-256color`, `COLORTERM=truecolor`, `VERSTEHEN_*`
  variables removed), `get`, `list_session`, `find_pane`, `attach`, `write`, `resize`, `close`,
  `close_session`, `close_all` (app shutdown). Deleting a Code session calls `close_session`
  ([`SessionService`](../../backend/src/verstehen/session/sessions.py)); the project folder is never touched.
- **Terminals live as long as the app**, across session switches and page reloads; quitting ends them.
  After an app restart nothing runs, so every saved pane starts fresh.
- **Pane ids.** The page gives each pane an id; the terminal records it. Opening a terminal for a
  pane that already has a *running* terminal returns that one (idempotent); an exited one is closed
  and replaced. Reattach after a reload matches terminals by pane id.

## Routes and access

All under `/api/code`, `/api/terminal`, `/api/terminals`:

| Route | Does |
|---|---|
| `POST /api/code/sessions`, `GET …/{id}`, `PUT …/{id}/layout` | create (folder must be an existing directory; optional `folder_id`), read with folder and layout, save the layout |
| `GET /api/code/recent-folders`, `POST /api/code/pick-folder` | recent folders; the native dialog (`null` on cancel, 503 without a picker) |
| `GET /api/terminal/agents` | `Shell` plus each installed agent |
| `POST /api/code/sessions/{id}/terminals`, `GET …/terminals`, `DELETE /api/terminals/{id}`, `DELETE /api/code/sessions/{id}/panes/{pane_id}/terminal` | open (under the session's runtime lock), list running terminals with pane ids, close by id, close by pane id (succeeds when nothing runs) |
| `GET /api/terminals/{id}/ws` | the WebSocket: binary frames carry output and input; JSON `{type: "resize", cols, rows}` in; `{type: "replay-start"}`, the scrollback as one binary frame, `{type: "replay-end"}`, then live output and `{type: "exit", code}` out |
| `GET /api/terminal/fonts`, `GET /api/terminal/font-file?family=&style=` | installed monospace families; one font file |

- **Available only in desktop mode, or in verification mode** (`VERSTEHEN_VERIFY_TOKEN`, at least 64
  characters, never in server mode). Elsewhere every such path is 404. The `verstehen_token` cookie is
  required (403), checked by `code_request_refusal` in [`api/access.py`](../../backend/src/verstehen/api/access.py)
  from `app.py`'s middleware; `code_token(settings)` picks the desktop or verification token. The
  desktop CSP allows `ws://127.0.0.1:*`.
- **The WebSocket** also needs an `Origin` equal to the addressed origin (`websocket_refusal`), is
  refused before `accept` with an HTTP denial, and sends 1000 on exit and 4001 on lag.
- **Fonts.** `fc-list :spacing=mono` lists families. `font-file` resolves the family with `fc-match`
  and serves only a `.ttf`, `.otf`, or `.ttc` that fontconfig itself lists as monospace. `style`
  (`regular`, `bold`, `italic`, `bold-italic`) maps to `weight`/`slant` patterns; the match must
  report the requested family and a bold weight or italic slant, or the style answers **204** (as
  does a match that is the regular file). `VERSTEHEN_FAKE_FOLDER_PICKER` gives browser-only
  runs a fixed picker.
- **The Qt folder picker** (`DesktopFolderPicker`) lives on the Qt main thread and opens
  `QFileDialog.getExistingDirectory` (the portal on Wayland). The server thread awaits it through a
  queued signal and an asyncio future; calls are serialized, and `abort_all` cancels waiters when the
  window closes. It is the same bridge as `DesktopDemoRunner` ([jobs](jobs.md)).

## Frontend

- **One top bar.** `code-page.svelte` hands its controls to the app's top bar (`setCodeControls` on
  the plan-panel context): folder badge (full path as tooltip), tabs, **+** (Shell, Claude Code, Codex
  from `/api/terminal/agents`), and split buttons. A Code session has no composer, model controls,
  stats bar, or right panel. The sidebar has **Code** in the header, the filter, and a folder menu
  entry; all hidden for remote clients.
- **Tabs and one split.** `layout.ts` holds the reducer: a tab has one or two panes (right or down,
  draggable ratio 0.15 to 0.85), closing a pane collapses the split, closing the last tab leaves an
  **empty tab state** with only **+** ("No open terminals"). A saved empty layout restores empty; a
  session never saved starts with one shell tab. A pane shows a corner × only when split; an exited
  pane shows "Exited" and a ×.
- **Live-terminals store** (`live-terminals.svelte.ts`) keeps each session's layout and terminal ids
  across page navigation. One **ordered queue per session** runs layout saves, terminal opens, and
  terminal closes one at a time; queued saves merge into one. Invariant: *the saved layout is always
  a superset of the live terminals.* An open saves the layout first (a failed save rejects and opens
  nothing; the pane offers Retry), a close deletes the pane's terminal by pane id and keeps the pane (error and
  Retry) until the backend confirms, then removes it and saves the reduced layout, and a pane removed
  while its open waits opens nothing.
- **Reload reattaches.** On load the page restores the saved layout, lists the session's running
  terminals, attaches panes whose pane id matches, starts fresh terminals for the rest, and closes
  running terminals outside the layout (orphans).
- **Replay.** The scrollback replay sits between `replay-start` and `replay-end`; `replay-gate.ts`
  drops xterm's input (query replies) until xterm's write callback after the replay fires, so old
  queries get no reply. Live output keeps replies on.
- **Socket and reconnect** (`reconnect.ts`, `terminal-pane.svelte`): a close after the socket had
  opened retries three times at 0.5, 1, and 2 s (a connection that stayed up 5 s resets the count);
  a socket that never opened shows **Disconnected, Reconnect** at once; a 4001 lag close reattaches
  from scrollback, at most 3 times per pane life. An exited terminal never reconnects.
- **Keys.** While a terminal has focus (`focus.ts`: `[data-terminal-pane], .xterm`), the global
  shortcuts (Ctrl+J, Esc ladder, search, question keys) do not fire; xterm gets every key.
- **Theme.** `theme.ts` builds the xterm theme from the app's theme variables (plus light and dark
  ANSI palettes) and follows theme changes. xterm uses `fit`, `web-links`, and `webgl` addons.
- **Settings → Terminal** (desktop only): a native select listing installed monospace fonts or the
  system default, a size field clamped 8 to 32, and **Ligatures** (off by default); saves send only
  the `terminal` group. Open terminals
  update at once through `terminal-settings.svelte.ts`.
- **Ligatures** (`ligatures.ts`): the official xterm ligatures addon needs Node, so the page fetches
  the font file once per family, parses it with `font-ligatures` (`loadBuffer`; `vite.config.ts` stubs
  its Node-only lookup), and registers xterm's character joiner with the found ranges (code points
  converted to UTF-16 offsets). The same buffer is registered as a `FontFace` under an alias, with
  the real bold, italic, and bold-italic files as variants (a 204 skips one). A font with no
  ligature rules gets the alias too (the joiner finds no ranges).
  Turning the switch off removes the joiner. See the [spike](../spikes/terminal-ligatures.md).

## Tests

Backend `backend/tests/terminal/` (real shells: echo, resize, exit, `close_session`, `close_all`,
lag, access refusals, WebSocket round trip, fonts), `backend/tests/store/test_code_sessions.py`,
`backend/tests/sync/test_sync.py`, `backend/tests/shell/folder_picker_probe.py` (offscreen Qt). The
fixture font `app/src/lib/code/fixtures/verstehen-ligature-test.ttf` is generated for this repo
(AGPL); its generator is not committed. Flows: `code-session`, `code-shortcuts`,
`code-terminal-settings` ([feature map](../feature-map.md#code-sessions)).

## Traps

- A terminal is killed by `close`, `close_session`, or `close_all`, never by a socket closing.
- The page must never open a terminal for an unsaved pane; go through `openPaneTerminal`.
- `TerminalRefused` carries its HTTP status; routes map it, they do not guess.
