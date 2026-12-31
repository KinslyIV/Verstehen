# Terminal (Code sessions)

Owns the **Code** session kind (`kind = "code"`): a project folder with tabbed terminals running a
shell or a coding agent's own TUI (Claude Code, Codex, pi). Agent panes are Code agents (injected prompt, knowledge tools, resumed conversations; see Code agents below); their conversations are extracted into the graph ([graph](graph.md)).
Verstehen-only, no LearnHarness counterpart ([decisions](../decisions.md#code-sessions)). Available on Linux and macOS.

## Code map

Backend, `backend/src/verstehen/`:

| File | What it holds |
|---|---|
| [`terminal/pty_process.py`](../../backend/src/verstehen/terminal/pty_process.py) | `TerminalBackend` contract, `PtyProcess`, scrollback, and subscription events |
| [`terminal/pty_unix.py`](../../backend/src/verstehen/terminal/pty_unix.py), [`pty_child.py`](../../backend/src/verstehen/terminal/pty_child.py) | Unix PTY I/O and process ownership, with a launcher for macOS |
| [`terminal/service.py`](../../backend/src/verstehen/terminal/service.py) | `TerminalService`: every live terminal by id and session; `build_terminal_env` |
| [`terminal/agents.py`](../../backend/src/verstehen/terminal/agents.py) | pane kinds (`shell`, `claude`, `codex`, `pi`), `available_agents`, `resolve_pane_argv`, `TerminalRefused` |
| [`terminal/code_agent.py`](../../backend/src/verstehen/terminal/code_agent.py), [`terminal/transcript_files.py`](../../backend/src/verstehen/terminal/transcript_files.py) | `CodeAgentLauncher` and `CodeAgentLaunch`: per-pane token, private launch directory, the Claude Code and Codex flags and pi's generated extension, the resume check; where each agent keeps its transcripts |
| [`terminal/fonts.py`](../../backend/src/verstehen/terminal/fonts.py) | monospace font listing and font-file resolution through fontconfig |
| [`terminal/folder_picker.py`](../../backend/src/verstehen/terminal/folder_picker.py), [`desktop/folder_picker.py`](../../backend/src/verstehen/desktop/folder_picker.py) | the `FolderPicker` protocol and a fixed-answer picker; the Qt dialog bridge |
| [`api/code.py`](../../backend/src/verstehen/api/code.py), [`api/terminal_ws.py`](../../backend/src/verstehen/api/terminal_ws.py) | Code and terminal routes; the WebSocket |
| [`api/mcp.py`](../../backend/src/verstehen/api/mcp.py), [`api/code_agent.py`](../../backend/src/verstehen/api/code_agent.py) | the agents' routes: `/api/code/mcp` (stateless streamable-HTTP MCP exposing the 8 read-only tools from [`teaching/chat/knowledge_tools.py`](../../backend/src/verstehen/teaching/chat/knowledge_tools.py), `syllabus_tools.py`, and `session_search.py`, with pane `session_id` context) and `POST /api/code/agent-turn` (the end-of-turn hook that also retains prose in `code_agent_messages`); both take the pane's bearer token instead of the window cookie |
| [`store/code_sessions.py`](../../backend/src/verstehen/store/code_sessions.py) | `CodeSessionsStore`, `CodeAgentConversationsStore` |
| [`teaching/chat/demo_tool.py`](../../backend/src/verstehen/teaching/chat/demo_tool.py), [`session/code_demos.py`](../../backend/src/verstehen/session/code_demos.py), [`store/code_demos.py`](../../backend/src/verstehen/store/code_demos.py), [`api/code_demos.py`](../../backend/src/verstehen/api/code_demos.py) | the `test_demo` and `show_demo` tools and their contract, `CodeDemoService` (resolve the session, build, test, check, save), `CodeDemosStore`, and the demo routes and browser link page (see Demos from Code agents) |

Frontend, `app/src/lib/code/`: `code-page.svelte` (tabs, split, one top bar), `terminal-pane.svelte`
(the pane view), `layout.ts` (tab and pane reducer), `live-terminals.svelte.ts` (session layouts
and the xterm cache), `live-xterm.svelte.ts` (xterm.js and its socket), `reconnect.ts`, `focus.ts`,
`theme.ts`, `terminal-settings.svelte.ts`, `ligatures.ts`, `demos.svelte.ts` (`CodeDemosController`) with `demos-panel.svelte`. Settings:
`lib/components/settings-terminal.svelte`. New-session screen:
`lib/components/new-session.svelte` (`?mode=code`).

## Storage

- Migration [`0013_code_sessions.sql`](../../backend/src/verstehen/store/migrations/0013_code_sessions.sql)
  widens `sessions.kind` to include `code` (the FK-safe rebuild from `0011`) and adds
  `code_sessions(session_id PK → sessions ON DELETE CASCADE, folder, layout JSON)`. Recent project
  folders are a query over `code_sessions` (newest session first, distinct).
- The session row and its `code_sessions` row are inserted in one transaction (optionally with a
  folder placement). The title is the folder name.
- **Only a stub syncs.** The session row (id, title, kind, timestamps) syncs, so the graph can name a
  Code source on other devices; the folder, layout, terminals, conversation records, entries, and usage never
  do ([store](store.md)).
- The typed `terminal` setting stays local. It stores `font_family`, `font_size` (8 to 32),
  `bold_weight` (500, 600, or 700, the default), `bright_bold` (true by default), `ligatures`,
  `gpu_rendering`, `scrollback_lines` (1,000 to 50,000, default 10,000), `screen_reader` (false by
  default), and `colors`. `colors` is `None`
  (Verstehen's theme) or a `TerminalColors` with `background`, `foreground`, `cursor`,
  `selection_background`, an optional `selection_foreground`, and a `palette` of
  exactly 16 entries (ANSI 0 to 15), each a strict `#rrggbb` stored lowercase.

## Processes

- **`PtyProcess`** owns pane dimensions, scrollback, and subscriber events. It uses
  `TerminalBackend` for input, output, resize, and exit. `UnixPty` opens a PTY with `os.openpty()`,
  sets its size with `TIOCSWINSZ`, and uses nonblocking file descriptor I/O.
- **Child launch and exit** depend on the OS. Linux runs `setsid --ctty` and watches a `pidfd`.
  macOS starts a fresh helper process that calls `login_tty` and replaces itself with the shell
  or agent. The Mac backend polls for exit every 50 ms independently of PTY output.
- **`terminate`** is idempotent: SIGHUP to the shell's process group and the PTY's foreground group
  (`tcgetpgrp`, never the app's own), then SIGKILL after a 0.5 s grace. Closing a terminal ends its
  foreground job too.
- **Scrollback** is raw output kept as lines, capped at the `scrollback_lines` setting and 2 MiB per
  10,000 lines (at least 2 MiB), in memory only. `TerminalService.set_scrollback_lines` applies the
  setting at startup and after each settings save, to open terminals too; xterm uses the same number. A
  subscriber gets the scrollback on attach, split by a **delivered offset** (the stream position up to
  which some attached client has been sent output): `scrollback` is what a client already got (a
  replay), `undelivered` what none did (sent as live output after `replay-end`), then live output.
- **Delivered means sent.** The WebSocket calls `mark_delivered` only after a send finished (the
  undelivered block after `replay-end`, each live chunk); a disconnect mid-send or a lag drop leaves
  those bytes undelivered, so the next attach sends them as live output.
- **A subscriber's pending output is byte-capped** (1 MiB). Past it, the subscription is dropped with
  `TerminalLagged`; the socket closes with code **4001** and the page reattaches from scrollback.
- **`TerminalService`** owns terminals by id: `open` (validates size, folder, pane kind; `shell` runs
  `$SHELL -l`, agents only when on `PATH`; `TERM=xterm-256color`, `COLORTERM=truecolor`, `VERSTEHEN_*`
  variables removed), `reconcile`, `get`, `list_session`, `find_pane`, `attach`, `write`, `resize`,
  `close`, `close_session`, `close_all` (app shutdown). Deleting a Code session calls `close_session`
  ([`SessionService`](../../backend/src/verstehen/session/sessions.py)); the project folder is never touched.
- **Terminals live as long as the app**, across session switches and page reloads; quitting ends them.
  After an app restart nothing runs, so every saved pane starts fresh.
- **Pane ids.** The page gives each pane an id; the terminal records it. `reconcile(session, folder,
  panes)` closes the session's terminals whose pane id is not in `panes` (orphans included), keeps
  a *running* terminal per pane (idempotent), opens the missing ones, and replaces an exited one only
  with `restart_exited`. A pane that cannot start (a missing agent) comes back with an error and no
  terminal. Reattach after a reload matches terminals by pane id.

## Code agents

- Every Claude Code, Codex, or pi pane started from **+** gets a `CodeAgentLaunch` from `CodeAgentLauncher` (shell panes
  are unchanged): the composed Code prompt, the MCP config, the end-of-turn hook, and a random per-pane
  token. Files (`prompt.md`, `mcp.json`, `settings.json` for Claude; `auth-header` for both) are `0600` in a
  `0700` directory under `$XDG_RUNTIME_DIR/verstehen/code`, or a private temp directory without it. They are removed
  when the terminal ends or in `close_all`, and the token stops working then. The token is in `VERSTEHEN_CODE_TOKEN`
  in that pane's environment only, never in `argv`. A failed start of any kind removes the launch files and never
  registers the token. Tokens are compared as bytes, so a non-ASCII bearer is a plain 401.
- The hooks' `curl` runs with `-q` and `--noproxy '*'`, and agent panes (not shells) get `127.0.0.1,localhost`
  appended to `NO_PROXY` and `no_proxy` (an existing value is kept), so neither `~/.curlrc` nor a proxy setting
  reaches the app's local address.
- Claude Code gets `--append-system-prompt-file`, `--mcp-config`, `--settings` (a `Stop` hook running `curl`),
  `--allowedTools 'mcp__verstehen__*'`, and `--session-id <new uuid>` or `--resume <id>`. Codex gets `-c` overrides
  (`developer_instructions`, `mcp_servers.verstehen.*` with `bearer_token_env_var` and
  `default_tools_approval_mode="approve"`, `notify`) and `resume <id>` after the subcommand. Pi has no per-run MCP
  or hook flags, so it gets `-e <launch dir>/verstehen.ts`, an extension written per pane that registers the `verstehen`
  MCP server (`exposure: "direct"`, the bearer read from `VERSTEHEN_CODE_TOKEN` when pi loads it) and posts
  `{session_id, session_file}` with `fetch` on `agent_settled`, plus `--append-system-prompt <launch dir>/prompt.md`
  and `--session-id <new uuid>` or `--session <recorded session file>`. A pi row without a session file counts as
  missing.
- The hook posts to `POST /api/code/agent-turn`; the token names the pane and the route records the conversation id
  and transcript path in `code_agent_conversations` (migration `0014`, never synced; Codex's rollout file is found from
  its `thread-id`, searched under `$CODEX_HOME` or `~/.codex`, also for the resume check; widened to `pi` by `0018`). The route records under
  the session's runtime lock and only while the pane's terminal runs and the pane is still in the saved layout
  (otherwise 401 for an ended terminal, 204 without writing), so a late hook cannot bring back a removed pane's
  row. Removing a pane from the layout deletes its resume row, deleting the session cascades.
- **History and extraction.** The same record also adds the conversation to `code_agent_conversation_history`
  (migration `0015`, never synced), which closing a pane, a missing transcript, or a new id from `/clear` or `/new`
  never changes. Outside the lock, the hook also reads the transcript file off the event loop and
  retains learner and agent prose in `code_agent_messages` (migration `0037`, never synced), skipping
  the insert atomically if the matching external conversation is paused. Unreadable transcripts still
  return 204. After recording, the route publishes `chats-changed` (so the Code page's coverage ring
  rereads) and calls `ExtractionService.trigger` (outside the lock). Extraction, coverage,
  `read_session`, and search merge `code_agent_messages` with `external_code_messages` and unpaused
  disk fallbacks ([graph](graph.md)).
- **Resume** happens only for a recorded conversation whose transcript file still exists; otherwise a new
  conversation starts, the row is dropped, and the reconcile or restore answer carries the pane's `notice`
  ("Previous conversation not found, started a new one"), shown above the terminal until dismissed. The app's own port
  reaches the launcher when the server starts listening (`VerstehenServer.startup`).
- **Environment.** Every pane drops `VERSTEHEN_*` and the per-session markers of a Claude Code that
  started the app (`CLAUDE_CODE_SESSION_MARKERS` in `service.py`); an inherited
  `CLAUDE_CODE_CHILD_SESSION` turns off an agent's transcript, so resume and extraction would break.
- **Seen with the real agents** ([spike](../spikes/code-agent-cli.md)): the first launch in a new folder
  shows the agent's own trust dialog, Codex may show its update prompt at each launch, and Codex warns
  that `-c` overrides run it without its shared background server (embedded mode); none blocks a
  pane.

### External tools and hooks

Use Settings → External Agents or `verstehen install <agent>` with `claude`, `codex`, `pi`
or `omp`. The same argument works with `status`, `update`, `repair` and `disable`. Enabling
adds user-level configuration. Changes to managed entries that conflict with an update
are reported in Settings and CLI status. Backend startup updates enabled integrations.
Restart the agent after installation. Review the Codex hooks with `/hooks`.

Type “Activate Verstehen for this conversation” or use `/verstehen` in Claude Code,
pi and Oh My Pi. Codex uses `$verstehen`. Add `status` to check activation or `off` to pause
it. A pause does not delete saved messages. Reactivating imports messages written during
the pause. Before activation the agent can already read sessions and the knowledge graph.
The saved transcript remains on the laptop. Extraction can send its prose to the configured
model and resulting knowledge can sync.

Register `verstehen mcp` as a local stdio server in a generic client. It exposes 12 tools:
[`test_demo` and `show_demo`](#demos-from-code-agents), the 8
read-only tools shared with embedded panes (`list_sessions_and_folders`, `list_graph_nodes`,
`read_graph_node`, `read_session` including Code prose, `grep_sessions` across `teach`, `practice`,
`chat`, and `code`, `read_folder_syllabus`, `get_current_session`, and `list_attached_files`), plus
`get_teaching_instructions` and `submit_conversation`. The latter takes an absolute project
directory, a globally unique stable conversation id and the entire available sequence of user and
assistant messages with stable ids. A generic client controls what it submits. Verstehen cannot
reconstruct omitted messages or verify that text a client labels as assistant prose is actually
prose.

Installed integrations run `verstehen mcp --native`. They see only the 8 read-only tools and
the two [demo tools](#demos-from-code-agents). The
stdio bridge sends `os.getcwd()` as raw bytes in `X-Verstehen-Cwd` on `mcp` requests so
`get_current_session` and `list_attached_files` work without arguments (embedded panes supply their
`session_id` via their bearer token); both set `current_mcp_context` per request and never create
sessions (`show_demo` may; `test_demo` never does). The separate hook path activates teaching in one conversation and reports subsequent turns.
An embedded pane already has its own integration. The global registration hides its tools
there and its hooks ignore the pane. No local client needs a window cookie or a fixed port.
The [stdio bridge](../../backend/src/verstehen/agent_client.py) discovers the backend on each
request and keeps its token out of MCP configuration and stdout.

The [hook handler](../../backend/src/verstehen/api/external_agents.py) uses the composed Code
instructions and the same prompt edit lock as the embedded launcher. Claude Code and Codex
receive fresh context on activation, on the first prompt after resume, and after prompt edits.
The pi and Oh My Pi extensions append the current instructions when preparing a request.
An agent can retain earlier instructions in conversation history after deactivation. Capture
itself is controlled by the local service. A first turn with no transcript yet records activation
and waits for the file before importing prose. Claude Code can write the transcript after
its Stop hook. A SessionEnd hook takes one more snapshot when Claude Code exits normally.

### External conversation service

[`ExternalConversationService`](../../backend/src/verstehen/session/external_conversations.py)
uses the local `Database`. Transport code supplies a `ConversationKey(agent, conversation_id)` and
calls `activate(key, cwd, snapshot)` with the complete conversation when the learner activates
Verstehen. Native agents supply `NativeTranscript(path)`, where `None` represents a new
conversation whose file is still pending. Generic clients supply
`SubmittedTranscript([SubmittedMessage(id, role, text), ...])` with stable message ids and the
`user` and `assistant` roles.

Call `status(key)` on resume to recover activation state. Use `capture(key, snapshot)` for a new
snapshot while active and `pause(key)` to stop capture. Reactivation imports the complete available
history, including the pause. Generic clients call `activate` for each submission. Repeated
snapshots keep one copy per message id. Generic submissions reject conversation ids already bound
to another project and message ids reused with different text or a different role. The returned
state contains the Code session id and marks generic imports as `submitted`. The caller can use
that session id with the existing extraction trigger after an import.

The first activation looks up the Git common directory to group a repository's worktrees and
subdirectories. Outside Git, it uses the canonical working folder. A project reuses a matching local
Code session, preferring the session that already owns the embedded conversation, or creates one
with an empty terminal layout. The project binding, conversation state and prose stay in the local
database.

### Plugin tools for Code agents

Plugins add tools and instructions to both Code MCP endpoints through `register_tools(["code"], …)`
(see [plugins](plugins.md#code-agent-tools-and-side-panel-tabs)). The calling session is resolved by
`CodeCallResolver` exactly as `show_demo` resolves it: an embedded pane's token names it and `cwd` is
ignored; an external agent's `cwd` argument, else the folder its `verstehen mcp` bridge sends in
`X-Verstehen-Cwd`, goes through `project_session`. Listing creates no session. A running pane keeps the
instructions it started with, and an MCP client may keep a tool list it already read.

The built-in Marimo Visualizer uses this path for `marimo_show_notebook` (see
[plugins](plugins.md#notebooks-in-code-sessions)); the Code agents' instructions carry its short
description only while the plugin is enabled.

### Demos from Code agents

- **`test_demo` and `show_demo`** are tools on both Code MCP servers (`/api/code/mcp` and
  `/api/code/external/mcp`), added by `knowledge_mcp_server(code_tools=demo_tools(...))` and never offered to
  the Chat agent. `show_demo`'s description is the runtime contract copied from the lesson demo builder
  (sandbox, no storage, auto height, labelled controls) plus the failed-check and edit rules; both, and the
  Code prompt, say to test first. Shared arguments: `title` (up to 120 characters), `html` (a whole document,
  up to 2 MiB), or `before` and `after` for one exact edit (`before` must occur exactly once), and `cwd` for
  external agents (default: the folder their bridge reports). A refusal (bad edit, too large, 50 demos in the
  session, no project, no draft) reaches the agent as its own text (`DemoRefused` becomes a `ToolFailed`, which
  `mcp_tool_function` turns into the MCP `ToolError`; any other exception message is masked by the MCP server).
- **Testing.** `test_demo` runs a draft in the check's sandboxed frame and answers with the verdict or the
  error lists, the value of the optional `probe` (cut at 4,000 characters) and a screenshot as an MCP image
  (`mcp_tool_function` passes text and images for a tool annotated `list[str | BinaryContent]`; such a result
  has no structured content). With no document argument it runs the newest copy again. It creates no Code
  session, saves nothing and publishes nothing. With no window it says the demo could not be tested.
- **Tested drafts** live in the service's memory, keyed by (embedded session or external project, title),
  at most 50, the longest untested dropped first. An edit starts from the tested draft, else the saved demo's
  newest copy. `show_demo` with the title alone shows the tested draft (refused without one, asking for the
  complete `html`, as after a restart) and still runs its own check; a saved `show_demo` drops the draft.
- **Timeouts.** A test can take a 30 s load, a 30 s probe and a screenshot, within the `TOOL_CALL_SECONDS`
  (300 s) that the stdio bridge waits.
- **Which session.** An embedded pane's token names its Code session (`current_mcp_context`, set by
  `StatelessMcpEndpoint`); `cwd` is ignored there. An external agent's `cwd`, or else the bridge's `X-Verstehen-Cwd`, goes through
  `ExternalConversationService.project_session`, the project grouping of the external activation flow, which
  may create the Code session. No activation of the conversation is needed.
- **Storage.** `code_demos` ([store](store.md)): per `(session, title)` the last copy that passed its check
  (`html`), a newer rejected or unchecked `draft` with its `draft_error`, and a private `link_token`. Saving
  runs under a lock per session and title. Demos never sync and never reach extraction or transcripts, and
  they cascade with the session.
- **One frame policy.** `DEMO_FRAME_POLICY` and `demo_frame_document()` in `jobs/workers/headless.py` define it
  once: the demo's document starts with `<!doctype html>` and a meta CSP (inline script and style, `https:`
  scripts, styles, fonts, images and `connect-src`, no `unsafe-eval`, no `http:`, no nested web frames or
  workers, `base-uri` and `form-action` none). The Demos tab, the browser link and the check all show that
  same document in a frame with `sandbox="allow-scripts"` (opaque origin: `localStorage` throws, no access to
  the app). The detail route returns it as `html`.
- **Check.** `CodeDemoService` runs the same `DemoRunner` as lesson demos (`job_runner.demo_runner_provider`):
  the open window on the desktop, Chromium elsewhere. For a Code demo the runner is called with
  `sandboxed=True`: it hosts the framed document in the same sandboxed iframe, so `new Function`, an `http:`
  resource or `localStorage` fail the check as they would fail on display, and errors and failed requests
  inside the frame are still reported ([jobs](jobs.md)). A pass replaces `html` and clears the draft. A failure
  keeps `html`, stores the draft and returns the errors to the agent. When no runner can run (no window, no
  browser) the demo is saved unchecked and the tab says it has not been checked yet. The service retries the
  waiting demos (`start_pending_checks`, a background loop that stops at the first demo no engine can run)
  when the backend starts, right after an unchecked save, when a window attaches to it (`Windows.on_attach`),
  when settings are saved and when the Chromium download finishes; never because the learner visits the
  session. A run interrupted by its window closing runs again in a remaining window (`Windows.demo_runner`). A failed deferred check never
  replaces the working copy.
- **Limit.** `CodeDemosStore.save` counts the session's demos inside its own transaction and raises
  `TooManyDemos` before inserting a 51st title, so concurrent calls cannot pass 50; updates are unaffected.
- **Routes** (cookie required, like every Code route): `GET /api/code/sessions/{id}/demos` (newest first),
  `GET …/demos/{demo_id}` (the checked copy as a framed document). A change publishes the
  `code-demos-changed` notification. An external agent's demo also publishes `chats-changed`.
- **Browser link** (`GET /demos/{token}`, outside `/api`, registered before the SPA): the token is
  `secrets.token_urlsafe(32)` (256 bits), looked up in the store and confirmed with `hmac.compare_digest`.
  An unknown token, a non-loopback `Host`, server mode, or a missing Code token is the same plain 404. The
  response is a complete page that finishes loading: an `<iframe sandbox="allow-scripts">`, the framed document
  as JSON, and a script that makes a blob document from it and loads the blob in the frame. A `blob:` frame has
  its own URL, so the demo (or a CDN script) cannot read the token from `location`, `document.baseURI`,
  `document.referrer` or performance entries (a `srcdoc` frame inherits the page URL and did leak it). The page
  has `Referrer-Policy: no-referrer`, `Cache-Control: no-store`, `nosniff`, `frame-ancestors 'none'` and a CSP
  of its own; the blob frame inherits it intersected with the demo's meta CSP, so the demo itself can reach
  `https:` only and never the app's origin. It sets no cookie and grants no other route.
- **Link status.** After load the page's script asks `GET /demos/{token}/status` every 10 s (same access
  rules; `{has_copy, revision}` read from the store without the HTML, `no-store`). Each request ends
  at once and restarts the idle timer, so an open page keeps an idle backend running without a held
  connection. The served copy has its own `revision` (a column of `code_demos`): it grows when a write changes the
  served copy's content and stays when the same content passes its check or a draft is rejected beside
  it, so the page reloads exactly when it shows a stale copy. A demo that never passed removes the frame,
  revokes its blob URL and says "This demo failed its check." (a link opened after that shows the same notice and keeps
  polling, so a fix appears); a 404 does the same with "This demo was
  deleted."; an unanswered poll changes nothing. The demo's frame can reach `https:` only, so it never sees this route. `HideDemoLinks` in
  `logs.py` replaces the token in `uvicorn.access` records and drops the status polls.
- **Frontend.** The Demos tab (`CodeDemosController`, `DemosPanel`) shows the selected demo's checked copy in
  `jobs/demo-frame.svelte`, the frame the lesson demo card also uses, with a chooser, a "failed check" banner
  and a "not checked yet" banner (the backend does the checking; the tab never asks for one). A demo that
  fails its check never moves the selection or opens the panel: the tab gets the dot, or, with Demos in front,
  the chooser button does until the chooser is opened; with the panel closed, the panel toggle and the header's
  Demos button do until Demos is opened. The failed entry reads "failed check" in red. Both signals are kept per
  session in memory, so they survive switching sessions. Detail requests
  are gated, so a response that finishes late never replaces a newer demo. An arrival (a checked demo that is new or changed after the first read) selects the
  demo; the lesson layout opens a closed panel on **Demos** or, when the panel is open elsewhere, dots the tab
  (cleared when Demos is in front). It never moves keyboard focus.
- **Lessons** have their own Demos tab, read from the lesson's entries ([jobs](jobs.md)); it shares the
  frame and chooser, and nothing else, with this one.
- **New demo notice.** `code-demos-changed` carries `demo` (`id`, `title`, `ShownDemo` in
  `session/events.py`) only when the demo passed its check (`CodeDemoService._announce`, also after a
  deferred check passes); a failed or unchecked save carries none. The bridge hands a notification with
  `demo` to `demoArrived` (`code/demos.svelte.ts`). It does nothing for a remote client or a session whose
  `CodeDemosController` exists (on screen); otherwise it sets that session's `DemoNotices.unseen` (the
  dot on its sidebar row, read with `hasUnseenDemo`, the same flag as the tab dot) and shows a message
  through `sidePanelNotices` ([frontend shell](frontend-shell.md#new-things-in-other-sessions)). Opening the
  session removes the message; deleting it removes both. Notifications are never replayed, and the
  refetch after a reconnect carries no `demo`, so nothing old shows as new.

## Routes and access

All under `/api/code`, `/api/terminal`, `/api/terminals`:

| Route | Does |
|---|---|
| `POST /api/code/sessions`, `GET …/{id}` | create (folder must be an existing directory; optional `folder_id`), read with folder, layout, and `terminals: [{pane_id, terminal_id, exited}]` (read-only) |
| `PUT /api/code/sessions/{id}/layout` | **reconcile**: under the session's runtime lock, save the layout (tabs, panes with ids and kinds, direction, ratio, active tab), then close terminals of removed panes and open missing ones (optional `cols`, `rows`, each 1 to 1000). A body over 64 KiB, more than 16 tabs, a tab without 1 or 2 panes, a duplicate or empty tab or pane id, an unknown active tab, or bad dimensions is 400 and saves nothing. Answers the layout and `panes: [{pane_id, terminal_id \| null, exited, error \| null, notice \| null}]`. A failed save opens and closes nothing. |
| `POST /api/code/sessions/{id}/restore` | **restore**: under the same lock, reconcile the *currently saved* layout with `restart_exited` (running terminals are kept, exited ones replaced); it never writes the layout. Answers like the reconcile, with `layout: null` and no panes for a session never saved. |
| `GET /api/code/recent-folders`, `POST /api/code/pick-folder` | recent folders; the native dialog (`null` on cancel, 503 without a picker) |
| `POST /api/code/mcp`, `POST /api/code/agent-turn` | agent routes: a running agent pane's bearer token (401 otherwise) instead of the cookie; other methods on the MCP route are 405 |
| `POST /api/code/external/mcp`, `POST /api/code/external/hook` | local stdio and native hook requests using the private backend client token |
| `GET /api/code/sessions/{id}/demos`, `GET …/demos/{demo_id}` | the session's demos newest first and one demo's checked copy as a framed document (cookie) |
| `GET /demos/{token}`, `GET /demos/{token}/status` | a demo's browser link and its status poll: no cookie, read-only, plain 404 for anything else (see Demos from Code agents) |
| `GET /api/terminal/agents` | `Shell` plus each installed agent |
| `GET /api/terminals/{id}/ws` | the WebSocket: optional `cols` and `rows` query parameters resize the PTY before taking the scrollback snapshot (both must be integers from 1 to 1000); binary frames carry output and input; JSON `{type: "resize", cols, rows}` in; `{type: "replay-start", cols, rows, undelivered}` (the size of the first output, and whether never-delivered output follows), the already-delivered scrollback as binary frames with `{type: "replay-size", cols, rows}` before each part written at a new size, `{type: "replay-end"}`, then never-delivered output in the same form, `{type: "replay-settled"}` (only when there was some), and live output and `{type: "exit", code}` out |
| `GET /api/terminal/fonts`, `GET /api/terminal/font-file?family=&style=` | installed monospace families; one font file |

- **Available only in desktop mode, or in verification mode** (`VERSTEHEN_VERIFY_TOKEN`, at least 64
  characters, never in server mode). Elsewhere every such path is 404. The `verstehen_token` cookie is
  required (403), except on the two agent routes, which take the pane's token, checked by `code_request_refusal` in [`api/access.py`](../../backend/src/verstehen/api/access.py)
  from `app.py`'s middleware; `code_token(settings)` picks the desktop or verification token. The
  desktop CSP allows `ws://127.0.0.1:*` and `'wasm-unsafe-eval'` in `script-src` for the terminal
  image addon's bundled WebAssembly Base64 and QOI decoders (without permitting JavaScript `eval`).
- **The WebSocket** also needs an `Origin` equal to the addressed origin (`websocket_refusal`), is
  refused before `accept` with an HTTP denial, and sends 1000 on exit and 4001 on lag.
- **Fonts.** macOS uses the default monospace font when Fontconfig is absent. One `fc-list` call per lookup
  lists monospace families and files for both the regular face and the requested style. `font-file` resolves the family with `fc-match`
  and serves only a `.ttf`, `.otf`, or `.ttc` that fontconfig itself lists as monospace. `style`
  (`regular`, `italic`, and `medium`, `semibold` or `bold`, each also with `-italic`) maps to `weight`/`slant` patterns; the match must
  report the requested family, and `fc-query` on the matched file and face index must show the file
  has the weight (`STYLE_RANGES`; bold at 180 or more) and slant asked for (a bold file is upright, an italic
  one not bold, bold-italic both; fc-match may report a synthesized slant), or the style answers **204** (as
  does a match that is the regular file, unless it is a variable font's instance of that weight: the page
  registers that one file again at the weight). `VERSTEHEN_FAKE_FOLDER_PICKER` gives browser-only
  runs a fixed picker.
- **The Qt folder picker** (`DesktopFolderPicker`) lives on the Qt main thread and opens
  `QFileDialog.getExistingDirectory` (the portal on Wayland). The backend asks for it over
  the [desktop processes'](frontend-shell.md#desktop-processes) socket; in the window a queued
  signal and an asyncio future carry the call; calls are serialized, and `abort_all` cancels waiters when the
  window closes. It is the same bridge as `DesktopDemoRunner` ([jobs](jobs.md)).

## Frontend

- **One top bar.** `code-page.svelte` hands its controls to the app's top bar (`setCodeControls` on
  the plan-panel context): folder badge (full path as tooltip), tabs, **+** (Shell, Claude Code, Codex, Pi
  from `/api/terminal/agents`), and split buttons. A Code session has no composer, model controls, or
  stats bar; on local desktop sessions, the top bar opens **Files** and **Notes**
  (explicit attachments plus inherited sidebar-folder roots, viewer-only with no Plan, Jobs, Side chat,
  Ask/quote actions, or Code agent prompt/MCP injection; hidden for remote clients and
  `code_session_not_local` stubs). The sidebar has **Code** in the header, the filter, and a folder menu
  entry; all hidden for remote clients.
- **Coverage.** Code snapshots omit coverage. The session controller keeps the last dedicated
  coverage response across snapshot updates, serializes reads and polls during extraction. Code events still schedule a refresh after 250 ms.
- **Tabs and one split.** `layout.ts` holds the reducer: a tab has one or two panes (right or down,
  draggable ratio 0.15 to 0.85), closing a pane collapses the split, closing the last tab leaves an
  **empty tab state** with only **+** ("No open terminals"). A saved empty layout restores empty; a
  session never saved starts with one shell tab. A pane shows a corner × only when split. **Exit code
  0 closes the pane exactly like its ×** (`closePaneById`: the terminal is deleted, a split
  collapses, the only pane closes its tab, the last tab leaves the empty state, the layout is saved),
  also when the exit frame arrives right after a replay. **Any other exit code** keeps the pane with
  "Exited (n)" and a ×, and stops and hides the xterm cursor. The live-terminals store handles exit
  frames even when the session or tab is hidden. Reconciliation also handles exit codes reported by
  the backend. On reload, restore keeps a terminal that exited 0 so reconciliation can close its
  pane, and starts fresh in a pane whose terminal exited with another code.
- **Live-terminals store** (`live-terminals.svelte.ts`) holds each session's layout, terminal ids,
  and error, shared by every page mount; the page derives from it and keeps no copy. An edit changes
  the layout at once and calls `syncLayout`: one reconcile request in flight per session, edits made
  meanwhile sent afterwards as the newest layout, the answer applied as terminal ids and exited marks
  (a pane removed meanwhile is ignored; the next request closes its terminal). A failure or a pane
  error shows a message with **Retry**, which sends the newest layout again. A request that fails
  while a newer edit is queued still lets the newest layout go out once; **Retry** shows only if
  that send fails too. A remount during a
  request just observes its result.
- **Live xterms** are keyed by backend terminal id and created when a pane first appears. The
  pane moves the existing xterm element into its host, fits it, and sends a PTY resize when the
  dimensions differ from the last resize sent on the socket. Unmounting detaches the element.
  The socket stays open and xterm keeps processing output while hidden. A removed pane, replaced
  terminal id, or forgotten session disposes the frontend xterm and socket. Backend terminal
  lifetimes are controlled by reconciliation and session deletion.
- **Eviction.** Mounting a Code page counts as viewing the session. The cache keeps at most the two
  most recently viewed sessions, evicting the oldest unmounted session's xterms when over the limit,
  and also disposes an unmounted session's xterms after 10 minutes hidden (`IDLE_XTERM_TIMEOUT_MS`);
  remounting before the timer fires cancels it. An evicted session retains its layout and backend
  PTYs. Its next visit attaches new xterms and replays scrollback.
- **Reload reattaches.** With no live state, the page calls the restore route: the server reconciles
  the saved layout (running panes reattach, missing or exited ones start fresh, orphans close) and
  the page starts from its answer; a session never saved gets one shell tab, sent with the reconcile.
  A failed restore shows **Retry**, which sends the restore again.
- **Replay.** The replay sits between `replay-start` and `replay-end`; `replay-gate.ts` drops xterm's
  input (query replies) until xterm's write callback after the replay fires, so old queries get no
  reply. The first connection waits for the saved settings, so the replay never meets a smaller line
  limit. The socket connects with the pane's fitted size so the PTY takes it before the scrollback
  snapshot. Scrollback is raw output laid out for the size the shell had, and a shell's redraw after
  a resize moves by rows of that size, so the backend records each size change and every part is
  replayed at its own size: `replay-start` gives the first and `replay-size` each later one, which
  xterm takes after parsing what came before. The pane refits after the replay's write
  callback (after `replay-settled` when never-delivered output followed). Output after
  `replay-end` (including never-delivered output) keeps replies on. **Connecting…** clears and
  `data-terminal-ready` is set once replay settles, even if the shell has yet to produce output.
- **Socket and reconnect** (`reconnect.ts`, `live-xterm.svelte.ts`): a close after the socket had
  opened retries three times at 0.5, 1, and 2 s (a connection that stayed up 5 s resets the count);
  a socket that never opened shows **Disconnected, Reconnect** at once; a 4001 lag close reattaches
  from scrollback, at most 3 times per pane life. An exited terminal never reconnects.
- **Keys.** While a terminal has focus (`focus.ts`: `[data-terminal-pane], .xterm`), the global
  shortcuts (Ctrl+J, Esc ladder, search, question keys) do not fire; xterm gets every key.
- **Theme.** `theme.ts` builds the xterm theme from the app's theme variables (plus light and dark
  ANSI palettes) and follows theme changes; when `colors` are set it uses them in both app themes
  (`palette[0..15]` to xterm's `black` through `brightWhite`, `cursorAccent` = background). The
  pane's own background (the padding around xterm) takes the terminal background. xterm uses the
  `fit`, `web-links`, and `image` addons. Inline image support (`@xterm/addon-image`, pinned to
  its matching beta alongside the other `@xterm` packages) is always on with no setting: SIXEL,
  iTerm2 IIP, and alpha Kitty direct (`t=d`) graphics render on an overlay canvas (standard `z >= 0`
  images show in both DOM and GPU modes; alpha Kitty `z < 0` behind-text placements require the
  default DOM renderer because GPU rendering keeps `allowTransparency` off for text sharpness and
  performance). Rendered image bitmaps are bounded at 128 MB per terminal (FIFO-evicted with
  placeholders). Upstream `@xterm/addon-image`'s alpha Kitty handler also retains source payload
  `Blob`s (up to 32 MiB per upload) in a separate map for both undisplayed (`a=t`) and placed
  (`a=T`/`a=p`) images: its 256-entry threshold evicts only undisplayed entries (down to 128), while
  placed entries keep their source payload until their rendered bitmap is evicted from the 128 MB
  cache, deleted, reset on reconnect (`\x18\x1bc` + `ImageAddon.reset()`), or disposed on
  close/eviction. The addon stays idle until an image sequence arrives and suppresses query replies
  during scrollback replay; `replay-gate.ts` queues replay resizes behind write callbacks and
  defers flush callbacks out of xterm's write loop so queued resizes and async image decoding stay
  ordered at the old width. Images replay on reload while their raw output fits
  inside the backend's scrollback byte cap; when trimming or an oversized line drops an image's
  opening escape sequence, `ScrollbackBuffer` discards the orphaned tail through its terminator and
  carries that discard state into any subscription attached mid-image (existing subscribers keep
  receiving verbatim bytes), keeping stream offsets exact.
- **Renderer.** xterm uses the DOM renderer by default. **GPU rendering** loads the `webgl` addon
  on attachment, releases its context on detachment, and falls back to DOM on context loss.
  Its glyphs drew as black boxes on Linux/Wayland (xterm.js #5986, mipmapped glyph atlas), fixed
  in `@xterm/addon-webgl` 0.20 betas. Every `@xterm` package is pinned to an exact beta until 0.20
  is stable. The pane's `data-terminal-renderer` says which one runs.
- **Settings → Terminal** (desktop only): a native select listing installed monospace fonts or the
  system default, a size field clamped 8 to 32, **Bold weight** (xterm's `fontWeightBold`), **Bright
  colors for bold text** (`drawBoldTextInBrightColors`; kitty does not do this), **Ligatures**,
  **GPU rendering**, **Stored lines**, and **Screen reader support**. **Colors** picks the Verstehen
  theme (`colors: null`), a scheme from `terminal-schemes.ts`, or the custom colors saved when the
  page opened, with a swatch strip. A scheme is saved as its full colors and recognized by all of
  them except the background, which **Background** replaces. Saves send only the `terminal` group.
  Theme, colors, font, bold style, stored lines, ligatures, and xterm's `screenReaderMode` update on every live xterm,
  including hidden ones. The Chat agent can propose font family, font size, bold style, ligatures, and colors
  ([teaching](teaching.md)).
- **Ligatures** (`ligatures.ts`): the official xterm ligatures addon needs Node, so the app fetches
  the font file once per family, parses it with `font-ligatures` (`loadBuffer`; `vite.config.ts` stubs
  its Node-only lookup), and registers xterm's character joiner with the found ranges (code points
  converted to UTF-16 offsets). The same buffer is registered as a `FontFace` under an alias, with
  the real italic file and the files of the chosen bold weight as variants (a 204 skips one; a family
  without the chosen weight uses its bold file). A font whose parsed
  tables have no `calt` lookup rules gets no alias and no joiner and renders unchanged.
  Turning the switch off removes the joiner. The DOM renderer sets a fractional `letter-spacing`
  on scaled displays, which makes Chromium drop ligatures, so ligatures on also sets
  `font-feature-settings: "calt", "liga"`. See the [spike](../spikes/terminal-ligatures.md).

## Tests

Backend `backend/tests/terminal/` (real shells: echo, resize, exit, `close_session`, `close_all`,
lag, delivered offset, reconcile, access refusals, WebSocket round trip, fonts), `backend/tests/store/test_code_sessions.py`,
`backend/tests/session/test_session_files_api.py`, `backend/tests/store/test_folder_files.py`,
`backend/tests/sync/test_sync.py`, `backend/tests/shell/folder_picker_probe.py` (offscreen Qt). The
fixture font `app/src/lib/code/fixtures/verstehen-ligature-test.ttf` was generated for this repo
(AGPL). Frontend lifecycle and image tests live in `live-xterm.svelte.test.ts`; the slow CSP check
lives in `backend/tests/terminal/test_terminal_api.py`. The `code-session`,
`code-session-files`, and `code-terminal-settings` flows cover switching sessions, inline images,
the Files panel, and terminal accessibility settings ([feature map](../feature-map.md#code-sessions)).
The `code-demos` flow covers `show_demo` through a fake agent, the Demos tab, a failed check and its fix, `new Function`/`http:`/`localStorage` refusals, a deferred check finished later, the link page (no token inside the frame), its reload on a changed copy and its "deleted" message, driven with the page's own clock ([feature map](../feature-map.md#code-sessions)); each of its four tests seeds its own session and fits the normal 30 s limit. Backend demo tests are in `backend/tests/terminal/test_code_demos.py` and, in real Chromium, `test_code_demo_link_browser.py`; the fake agent runs `demo <file>` as a `show_demo` call.

## Traps

- A terminal is killed by `close`, `close_session`, or `close_all`, never by a socket closing.
- Never open or close terminals from the page directly; edit the layout and call `syncLayout`.
- `TerminalRefused` carries its HTTP status; routes map it, they do not guess.
