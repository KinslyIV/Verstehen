# Decisions

Only what the code and the other docs don't already say. LearnHarness's code is the specification,
so this file mainly lists where Verstehen **deliberately differs** from it: an agent comparing the
two must not "fix" these. How each area works is in [architecture](architecture.md); what's left is
in the [roadmap](roadmap.md); the working rules are in [workflow](workflow.md).

**Keeping it slim.** A decision made while planning is added here. Once it is implemented and the
area doc describes it, it is removed, unless it is a difference from LearnHarness or a standing
constraint. A new decision replaces the one it contradicts. History lives in git.

## Waiting for your review

Orchestrator decisions made during implementation wait here, each with what was decided, the
alternative, and the consequence, until the user reviews them at the end of the milestone.

**Composer images (implementation and review fixes):**

- **Recently uploaded images survive another session's deletion for 24 hours**, tracked in memory
  (`UploadPins`); the startup prune removes them later if nothing references them. Alternative: a
  table of pins; consequence: after a restart, an unsent draft can still lose its image if a session
  sharing that image is deleted, and a deleted session's images may stay on disk for up to a day.
- **Sync rows of a deleted session stay stored and are hidden on read**, not deleted. Alternative:
  delete them; consequence: origin sequence numbers never repeat, at the cost of a few dead rows.
- **Images in a mid-turn steer follow the live run's model** (`running_accepts_images`), not the
  model picker. Alternative: the picker; consequence: a steer never sends images to a text-only run.
- **The new-session composer ignores attachment edits while the session starts.** Alternative:
  allow them; consequence: the first turn sends exactly what was shown on Send.
- **Animated PNG uploads are stored as a still PNG** (LearnHarness accepts them); the agent's file
  tools still refuse animated PNG. Alternative: refuse them; consequence: the learner can attach one.
- **Lock order is runtime lock, then prompt lock, then images lock** everywhere; a turn takes the
  images lock only around its final blob check and write. Alternative: one wide lock; consequence:
  a send and a sync can no longer deadlock.

**Composer polish and pasted image paths (`t3/panel-terminal-perf`):**

- **A pasted image path is read from anywhere on the laptop**, not only from attached roots;
  protected locations (`SourceAccess.denied`, such as `~/.ssh`) are refused, and the route lives
  under `/api/files`, so only the desktop or verify window can call it. Alternative: confine it to
  attached roots; consequence: a screenshot path from anywhere works, as a file picker would.
- **A path that cannot be read shows a notice and inserts no text**, while the readable ones in
  the same paste attach. Alternative: fall back to pasting the text; consequence: the learner
  sees why, and pastes the path as text again by retyping it if they meant text.
- **The `composer-images` flow allows HTTP 404 console errors**, for its missing-path check.
  Alternative: a separate flow; consequence: an unrelated 404 in that flow would go unnoticed.

**Session files & document viewer (Step 1, implementation):**

- **PDF.js is the legacy build** with its worker and assets served from the app's own origin (the `pdfjsAssets` Vite plugin), and `DESKTOP_CSP` is unchanged. Alternative: the modern build with a CDN or a relaxed CSP; consequence: it runs on QtWebEngine 140 fully offline, at the cost of larger legacy code and JS decoders instead of wasm.
- **Detaching a root closes the tabs inside it**, and a viewer-state save made before any attach stores an empty attachment list. Alternative: keep orphaned tabs until reload; consequence: the panel never shows a file the session can no longer read.
- **`SourceAccess` is built fresh for every tool call and worker** from the session's current attachments. Alternative: capture it once per turn; consequence: attaching mid-turn works at once, at the cost of one small read per call.
- **A single attached file is exposed alone**, never through its parent folder, in the viewer and for the agent. Alternative: expose the parent; consequence: attaching a file in `~/Downloads` never exposes the rest.
- **`attached_paths` on `POST /api/sessions` are refused** when the session files service is unavailable (server mode) and when any path is relative, missing, protected, or beyond 64. Alternative: ignore them; consequence: the learner never believes material is attached when it is not.
- **Quote size reuses the side chat limit** (4,000 characters); **Ask** and **Side chat** show **Shorten selection** beyond it. Alternative: truncate silently; consequence: the learner sees what is sent.
- **Citations open only files inside currently attached roots that still exist**; otherwise an inline notice explains why. Alternative: open any saved path; consequence: a saved reference can never read an unattached file.
- **Files verify flows use the fake pickers** (`VERSTEHEN_FAKE_FOLDER_PICKER` and `VERSTEHEN_FAKE_FILE_PICKER`, browser-only and verification modes). Flows select PDF text with a canvas-relative mouse drag and a real triple click. The agent reading an attached file under restricted File access is covered by backend tests (`test_session_source_access.py`), not a flow, because a fake-model script cannot name the temporary folder.

**Pi as a Code agent ([plan](plans/pi-agent.md)):**

- **Pi gets a generated per-pane extension** (`-e verstehen.ts`) for the MCP server and the end-of-turn post, since pi
  has no per-run MCP or hook flags. Alternative: write `~/.pi/agent/mcp.json`; consequence: the learner's pi config is
  never touched, and an installed extension that replaces pi's built-in MCP support would leave the pane without the
  knowledge tools (pi reports it as an extension error).
- **The knowledge tools use `exposure: "direct"`** (user decision): declared to the model like built-in tools.
  Alternative: pi's default `codemode`; consequence: four small schemas cost a little context on every request.
- **The pi reader reads every message in file order, abandoned `/tree` branches included** (user decision), like the
  Claude reader. Alternative: only the current branch; consequence: rejected explanations on an abandoned branch still
  reach the graph.
- **The extension posts with Node's `fetch`**, not `curl`; the token stays in the environment and the extension
  reads it at load. Alternative: `curl` with the `auth-header` file; consequence: no child process, and Node's `fetch`
  ignores proxy variables unless `NODE_USE_ENV_PROXY` is set (the loopback `NO_PROXY` covers that case).
- **`~/.pi` is a sensitive home path** for every agent's file tools (it holds `agent/auth.json`).
  Alternative: leave it readable; consequence: agents cannot read pi's skills or prompts either.

**Code sessions, step 2b (implementation):**

- **A history row without a transcript path is skipped**, not resolved from the folder. Alternative: recompute Claude's path; consequence: such a row (only possible if the hook gave no path) is never extracted.
- **Codex user messages without provenance count as the learner's** unless they start with `<environment_context>`; a message without an id gets `line-N`. Alternative: skip them; consequence: older rollouts still extract.
- **The session detail's `coverage` stays empty for Code sessions**; only `GET /api/sessions/{id}/coverage` reads transcripts. Alternative: compute it on every detail read; consequence: no transcript reads when opening a session.
- **The hook publishes `chats-changed`** so the ring refreshes. Alternative: `turn-settled`; consequence: plugins and sync are not woken by coding turns.
- **`Code · project` names Code sources** in graph titles, clusters, the index, and costs, but not the editable source label (it would be saved back as the title). Alternative: prefix everywhere; consequence: the chains table shows the plain project name.
- **Code session sidebar placements are not synced** with the stub. Alternative: sync folder placement; consequence: a Code session sits at the top level on other devices (where it is hidden anyway).
- **Code coverage rows sync like all graph data** (review round 1 asked to keep them local). Alternative: keep Code coverage on the laptop; consequence: other devices receive per-message hashes and token counts, no conversation content (user decision 9).
- **Only Code sessions remember a `trigger` skipped during a run** and recheck the threshold once when it settles. Alternative: the same for teaching; consequence: teaching keeps LearnHarness's behaviour (a skipped trigger waits for the next turn).
- **Unreadable transcripts show as the coverage's own `unreadable_reason`, computed on every coverage read of a Code session**, under Extract now even when everything readable is covered; Teaching's display is unchanged. Alternative: report only during a run; consequence: the warning stays visible until the file is readable or gone.
- **Migration 0015 keeps one history row per conversation** (earliest time as `recorded_at`, latest as `updated_at`, the latest row's agent, pane, and non-null path) and queues one stub upsert per existing Code session on paired devices. Alternative: startup code; consequence: no extra code path, and unpaired devices rebuild the log anyway.
- **A Code session without a local row shows *Open on the laptop*** on any client, from a distinct `409 code_session_not_local` on the Code detail, restore, and reconcile routes (an ordinary 404 is a missing session with the page's normal error). Alternative: a list flag; consequence: no new field, one request before the message shows.

**Code sessions, step 2a (implementation):**

- **Claude's conversation is recorded by its first `Stop` hook, not at launch.** Alternative: record the `--session-id` at launch; consequence: a pane closed before its first turn ends starts fresh without a false "not found" notice.
- **Launch directories get a random name, not the pane id** (pane ids come from the page). Alternative: name by pane id; consequence: no path characters from the page reach the file system.
- **`resolve_pane_argv` stays** as the shell argv and bare agent executable; `CodeAgentLaunch` builds on it. Alternative: delete it; consequence: one less rename, existing tests unchanged.
- **Codex's launch directory holds only `auth-header`**; its prompt is inline in `-c developer_instructions`. Alternative: a prompt file; consequence: the prompt text is visible in `ps` (it is not secret).
- **`/api/code/mcp` answers GET and DELETE with 405** (stateless MCP needs no server stream; the SDK's GET stream would hang shutdown). Alternative: allow the stream; consequence: both real agents work without it (checked with real Claude Code and Codex).
- **`agent-turn` reads the raw body and requires an absolute `.jsonl` `transcript_path` when one is given**, since 2b reads it. Alternative: trust any path; consequence: a malformed hook payload is 400.
- **A pane's notice comes back on reload while that terminal runs**; dismissing it is not saved. Alternative: persist the dismissal; consequence: no new state for a one-line notice.
- **Terminal environments drop the session markers of a Claude Code that started the app** (`CLAUDECODE`, `CLAUDE_CODE_CHILD_SESSION`, `CLAUDE_CODE_MESSAGING_TOKEN`, and the other per-session variables; config variables like `CLAUDE_CODE_MAX_OUTPUT_TOKENS` stay). Found in the real-agent check: an inherited child marker turned off the agent pane's transcript. Alternative: drop every `CLAUDE_*` variable; consequence: the user's own Claude Code configuration variables keep working.
- **Codex's update prompt and both agents' first-launch folder trust dialogs are left as the agents show them.** Alternative: `-c check_for_update_on_startup=false`; consequence: Codex asks about updates at each launch until updated or skipped for that version.

**Code sessions, step 1 (implementation):**

- **`websockets` is a plain dependency** (uvicorn's WebSocket transport). Alternative: `uvicorn[standard]`; consequence: one small package, no extras.
- **Font routes are restricted to desktop and verification mode**, like every Code route. Alternative: serve fonts in server mode; consequence: a server never lists or serves its host's fonts.
- **Native PTYs on Linux and macOS.** The terminal pane uses a common backend interface. Linux uses `setsid --ctty` and `pidfd`, and macOS uses a `login_tty` helper and periodic child-exit checks. A Windows port would need a ConPTY backend.
- **Verification uses `VERSTEHEN_VERIFY_TOKEN` and a cookie** (at least 64 characters, never in server mode). Alternative: open the routes in plain browser-only mode; consequence: `make dev` has no terminals, `make verify` sets the token.
- **One server-side reconcile replaces the client queue:** `PUT /api/code/sessions/{id}/layout` saves the layout, then, under the session's lock, closes terminals whose pane is gone and opens panes that have none (a failed save opens and closes nothing); a reload calls `POST .../restore`, which reconciles the saved layout server-side: running shells keep their PIDs and reattach by pane id, and only exited panes are replaced. The page sends only the newest layout, one request in flight per session, and applies the returned terminal ids. Alternative: the earlier client-side ordered queue of saves, opens, and closes by pane id; consequence: a remount, retry, or racing split cannot orphan a shell or bring back a closed pane, and the open, list, and close routes are gone. A closed pane leaves the layout at once; a failed request shows an error with Retry, and the stored layout (and its shell) stay until a request succeeds.
- **Reconcile is idempotent per pane, for running terminals only**; an exited terminal stays as it is while a page is open and is replaced when a page loads (`POST .../restore`, which reconciles the saved layout server-side with `restart_exited`). Alternative: always spawn; consequence: a repeated request never leaves a duplicate shell, and a shell the learner exited is not restarted by a tab switch.
- **A shell that exits with code 0 closes its pane like the pane's ×**, in any tab (restore keeps a cleanly exited terminal and reports `exit_code`, and the page closes the pane and saves the layout); any other exit code keeps the pane with "Exited (n)", a ×, and a stopped, hidden cursor. This replaces the step-1 rule that every exited pane stays until a reload. Alternative: keep every exited pane; consequence: `exit` behaves like in other terminals, a failed or crashed shell stays readable, and an agent TUI that exits 0 also closes its pane.
- **The Chat agent can propose terminal appearance (`terminal_appearance`) only where Code terminals exist** (desktop mode, or the verification token): elsewhere the proposal is refused when built. A proposal that holds a terminal item is also refused as a whole (Apply and Dismiss, 409, no outcome recorded) by a backend without terminals, and the card on a remote client disables its controls with "Apply on your laptop". Alternative: apply or dismiss per item; consequence: a phone can never consume a terminal proposal, but a mixed proposal's other items wait for the laptop too. A blank `font_family` is refused (a proposal cannot reset the font to the system default), and `colors` always replaces the whole scheme. Terminal settings themselves stay on the laptop, but the proposal's proposed values (and the current values of the fields it changes) are chat content, so they travel with the Chat session like any chat entry; a font-only proposal carries no palette.
- **A WebSocket replay carries the widest PTY width** (`replay-start` has `cols`, `rows`, and whether undelivered output follows) and xterm replays at that width, and keeps it until the undelivered block is parsed too (`replay-settled`), before refitting. Alternative: replay at the pane's size, or record every resize in the scrollback; consequence: output laid out for a wider PTY (zsh's `%` padding) no longer wraps, and no resize history is stored.
- **Code sessions assume one window per session:** no layout revisions or single-responder election. Alternative: revisions plus client acknowledgements; consequence: two browser tabs on one session (only possible in verification) can overwrite each other's layout.
- **Layout limits:** at most 16 tabs, 1 to 2 panes per tab, unique nonempty ids, an existing active tab or null, a request body of at most 64 KiB (all 400 otherwise); terminal size 1 to 1000 columns and rows, on reconcile, restore, and both WebSocket connection sizes and resize messages. Alternative: no caps; consequence: a runaway client cannot save an unbounded layout or open a huge PTY.
- **Output counts as delivered only after its WebSocket send finished**, so a dropped or lagging connection leaves its unsent bytes live for the next attach. Alternative: mark at attach; consequence: a few bytes may replay (and get a query reply suppressed) never lost.
- **Reconnect policy:** three retries at 0.5, 1, and 2 s, a never-opened socket shows Disconnected at once, and a lag close (4001) reattaches at most 3 times per pane life. Alternative: retry forever; consequence: a broken backend shows an error instead of a loop.
- **Closing the last tab leaves an empty tab state** with only **+**. Alternative: reopen a shell tab; consequence: the learner decides whether any terminal runs.
- **Font size is clamped to 8 to 32**, and the font picker is a native select. Alternative: free size and a searchable list; consequence: simple, but a long font list scrolls.
- **Ligatures use one font fetch registered as a `FontFace`** (alias) with the real bold, italic, and bold-italic files, only for a font whose GSUB has `calt` lookup rules; a font without them gets no alias and no joiner and renders unchanged. A style is served only when `fc-query` shows the file itself is bold or italic (fontconfig's synthetic config can report an upright file as oblique); a missing style answers 204. Alternative: a probe string (it disabled valid ligatures outside its sample), `fc-match`'s weight and slant, or synthesized bold and italic; consequence: correct glyphs, up to four requests per ligature font, and one font-ligatures internal (`_lookupTrees`) read to know whether rules exist.
- **Replayed scrollback is framed by `replay-start` and `replay-end` JSON messages**, and the page sends no input until xterm has parsed the replay; the pane shows **Connecting…** and `data-terminal-ready` stays unset until then. Output no client has ever received (for example a startup query before the first attach) is sent after `replay-end` as live output, so its reply reaches the child. Alternative: replay everything; consequence: a child waiting for a reply is never starved, and old queries still get none.
- **Settings → Terminal sends only the `terminal` group** in its PATCH. Alternative: the whole settings snapshot; consequence: a setting synced since the page loaded is not overwritten.
- **A generated ligature test font is in the repo** (`app/src/lib/code/fixtures/`, AGPL); its generator is not committed. Alternative: commit the generator or a third-party font; consequence: the font cannot be regenerated from the repo.

**Chat settings proposals (implementation):**

- **Plugin data is protected from file tools for every agent:** `<data dir>/plugins/*/data/` joins
  the protected locations, since MCP `servers.json` holds environment values. Alternative: protect
  only MCP Servers' file. Consequence: no agent can read any plugin's saved data.
- **Hidden MCP arguments can't be edited by a proposal:** a server with hidden values must keep each
  one after the same flag, in the same order, with no secret flag added, dropped, or moved.
  Alternative: let a proposal add or drop secret flags. Consequence: those edits are manual. A kept
  secret follows a proposed command or other argument changes, as a kept environment value does.
  Only the five listed flags are recognized (not `--api_key`, `-t`, headers, URLs, or `KEY=value`
  arguments).
- **`read_settings` includes the saved model catalog** (accounts, models, thinking levels; no
  secrets) so model-slot proposals name real models. Alternative: the agent asks or guesses.
- **MCP writes go through the running plugin's `save_server` / `test_connection`**, because the
  plugin caches `servers.json`. Command/args/env edits save with empty selections, as the plugin's
  settings page does. Alternative: keep selections that still exist after discovery.
- **MCP stale checks** use sha256s of the saved arguments and environment, the program path, and
  its canonical target (so a retargeted link is stale), stored in the proposal snapshot, never
  sent to the model. Alternative: shown values only, missing changed secrets.
- **Apply reserves the session, writes outside the session lock, then appends the marker**, because
  sync takes the prompt lock before the session lock. Turns, compaction, wakes, and deletion wait
  meanwhile; one apply runs at a time app-wide. Alternative: write under the session lock (deadlock).
- **Applying never starts a turn and doesn't count as a continuation trigger.** Alternative: let
  the agent react immediately. Consequence: the agent sees the outcome on your next message.
- **Card:** Apply/Dismiss stay enabled during a turn (the server refuses with an inline error);
  after a decision the checkboxes, buttons, and MCP warning go away; the outcome marker has no row
  of its own, only the card. Alternative: disable the buttons while a turn runs.
- **Known limit:** two offline devices can each apply the same card before syncing.

**PyMuPDF switch (implementation):**

- **PyMuPDF is pinned to `>=1.28.2,<2`.** Alternative: 2.x. Consequence: 2.x pulls in onnxruntime
  and numpy; the package grows 228 → 250 MB compressed (513 → 562 MB installed), not more.
- **A non-PDF or password-protected file is refused** ("File is not a PDF", "PDF is password
  protected") by the PDF tools and notes import. Alternative: let MuPDF open other formats it
  supports (XPS, EPUB). Consequence: only real PDFs are read, as with PDFium.
- **Notes-import lines are rebuilt from MuPDF's characters**: same-baseline, non-overlapping,
  horizontal fragments join (left to right by position; drawing order when any glyph is
  right-to-left), and a space goes where glyph boxes are more than a quarter em apart; Symbol-font
  bullets map to •/▪/●. Alternative: MuPDF's own lines. Consequence: lists, titles, tables, and
  RTL text match PDFium's output; round-4 fixes (mixed-direction lines) were not re-reviewed.

**PDF figures (implementation):**

- **The annotated picture is published atomically against abort, and a file is never deleted.**
  `finish` writes the picture and commits the done update under the runner's image lock, and `abort`
  takes the same lock before it changes the job. Alternative: delete the file when the job ends
  without a result. Consequence: an abort either lands first (nothing written) or finds the job done.
  Session deletion removes unreferenced images under the same lock. If the done commit fails after
  the write (a database error, or a deletion synced from another device that removed the job), the
  content-hash file stays, because other results or `show_image` may share it.

**Option letters (implementation):**

- **`option_order` is snake_case in the stored answer** (like every other answer field); only the
  model-facing JSON says `optionOrder`. Alternative: a camelCase field, which the strict answer
  model would reject.
- **Screen readers hear the letter** ("A. Zero") through a hidden, unselectable prefix; the visible
  mark stays decorative and unselectable, so copying options copies only labels. Alternative:
  `aria-labelledby` wiring; same result, more markup.
- **Side chat reads open questions like the dock** (`prepare_question_arguments`), so JSON-string
  arguments and `multiSelect: "true"` now show and letter correctly. Alternative: the old raw-dict
  reading, which dropped those questions.

**General Chat agent (implementation):**

- **Idempotent session creation (`client_request_id` + `session_create_requests` in `0011_chat_sessions.sql`):**
  `POST /api/sessions` accepts an optional `client_request_id`, recorded atomically in the same
  SQLite transaction as `sessions`, folder placement, and any initial `graph-context` marker
  (folder-missing 400s are never cached). `PrepareSessionCard` persists primary/fallback request IDs
  in `sessionStorage` per `(sessionId, tool_call_id)` until navigation completes. Alternative:
  client-only state or in-memory cache; consequence: retries after a dropped mobile response,
  reload, or backend restart never duplicate a Launch Card session or lose its graph context.
- **`Notification.kind` on `turn-settled`:** `turn-settled` notifications carry the session's `kind`
  so both the backend watcher (`app.py`) and frontend `PluginHost` skip plugin `turn-settled`
  observers for `chat` turns while keeping the notification for sidebar and stats subscribers.
  Alternative: re-querying the session kind on every notification.
- **Side-chat prompt overrides wired in `sidechat/helper.py`:** `compose_side_chat_instructions`
  now shares `SIDE_CHAT_FRAGMENTS` with `list_prompts`/`read_prompt` and resolves overrides via
  `fragment_text` under `prompt_edit_lock`, so inspection and runtime agree when a `side-chat/`
  override is enabled. Alternative: reporting `side-chat/` overrides as inactive in Chat inspection.

**Plugins (implementation):**

- **MCP toolsets use `pydantic_ai.mcp.MCPToolset`** over `fastmcp-slim[client]` (the `mcp` extra),
  because Pydantic AI 2.70 no longer has `MCPServerStdio`. Consequence: PyInstaller collects
  `fastmcp` and `mcp` explicitly, and in the packaged app a stdio server must be an external
  command, not a Python script (`sys.executable` is the `verstehen` binary). `make app` was not run.
- **Plugins load only in the desktop app, or with `VERSTEHEN_PLUGINS=1` in browser-only mode** (the
  verify flows set it). A plain local API (`make dev`) and server mode load none: its loopback
  access check has no token, and plugin code is trusted. Alternative: always on locally.
- **Paired remote devices run no plugins and hide Settings → Plugins.** Plugins live on the
  desktop's own server. Alternative: let a phone load the laptop's plugins; consequence: it would
  run plugin code on a device that has no plugin folder.
- **Disabling does not forcefully interrupt a synchronous plugin tool or synchronous `@ctx.expose`
  handler (decided: cooperative only, as in LearnHarness).** Both run in a worker thread; on disable
  the waiting caller is cancelled immediately (answering 409 for `@ctx.expose` calls) while the
  worker thread runs on and its late result is discarded. Alternative: block disable until the
  worker thread exits. Consequence: a long synchronous tool or exposed handler can still write
  plugin data after the plugin's cleanups ran.
- **Plugin warnings reuse `PluginInfo.warnings`** (an agent-turn refusal or failing factory), cleared
  by the next clean turn.

**Qt shell (implementation):**

- **The desktop server prefers port 28420 and falls back to a random free port.** The page origin
  keys `localStorage` (theme, graph camera, filters, transcript width, open folders), so a random
  port every launch would reset it; a launch that falls back loses that state once.
- **The QtWebEngine profile is persistent, stored under `<data dir>/webengine` and
  `webengine-cache`.** An off-the-record profile would lose every stored UI preference; keeping it
  under `VERSTEHEN_DATA_DIR` keeps tests isolated.
- **Desktop CSP `font-src` also allows `data:`.** Chromium refuses Vite's inlined `data:` fonts
  otherwise; the alternative is a missing font.
- **The frontend startup screen is removed; the shell owns the starting and failure pages.** The
  startup timing marks are dropped too (their only reader was the Rust shell's log). The failure
  text now says "server" instead of "sidecar".
- **The built SPA path comes from `VERSTEHEN_SPA_DIR`, defaulting to the repo's `app/build`.**
  Packaging sets the bundled path.
- **Python stays on 3.14 while the desktop app uses PySide6 (user, 2026-11-25).** Python 3.15's
  PEP 810 `lazy` imports, the standard library's included, break under shiboken6, which replaces
  `__import__` and leaves lazy names unresolved (`concurrent.futures.ThreadPoolExecutor`, so
  `asyncio.to_thread`, failed with "'lazy_import' object is not callable"). Heavy libraries are
  imported inside the functions that use them instead. Servers get a Python 3.14 venv. No pytest process imports PySide6; Qt tests run in subprocess probes.
- **The packaged desktop app refuses `verstehen --server`** with a pointer to Settings → Sync: it
  has no Playwright, and server mode runs from the server bundle. Source and dev modes are
  unchanged. The alternative was a server mode without demo checks.
- **Each desktop demo check runs in a shown `QWebEngineView` that never reaches the screen**
  (1280×720, Playwright's viewport), so `requestAnimationFrame`, timers, and `visibilityState`
  behave as in Playwright; a hidden page never fires rAF.
- **The mode is resolved once from `--server` and `VERSTEHEN_SERVER=1`;** `desktop` with either
  is refused, and the packaged app refuses server mode however it is selected.
- **A refused external link tells the page** (`verstehen:link-refused`), and Settings → Tools shows
  "Verstehen can't open <url>. Open it in your browser." for the Brave/Tavily "Get a key" links;
  `window.open` can't signal refusal in QtWebEngine. The two-URL allowlist is unchanged.
- **A remounted demo frame starts without the old error;** the measured height is kept, so the
  transcript does not shift.
- **`/api/health` adds `"desktop": true` in desktop mode only;** Settings → Tools hides Demo
  browser from it. The alternative, treating a 404 on the demo-browser routes as the signal, is
  brittle.
- **Desktop demo-check messages match Playwright except where Qt reports differently:** resource
  and caught fetch/XHR failures read `net::ERR_FAILED` (JavaScript can't see the real reason), a
  load timeout `Timeout 30000ms exceeded.`, a probe error has no stack, and an error-level console
  line starting with `Uncaught` counts as a page error. A fetch or XHR answered 400 or higher is
  reported like Chromium's own console line (`Failed to load resource: the server responded with a
  status of 404 ()`), in any frame. Aborted requests are not reported. The
  contract fixtures compare failed requests by URL and reason placeholder. Both runners
  block only schemes other than `http`, `https`, `data`, `blob`, `about`, as LH does (user decision
  2026-11-25: no localhost block).
- **Each desktop demo check gets its own off-the-record profile and page,** deleted after it;
  isolation over a small cost per check.
- **The self-check picks `qt-demo` when PySide6 is importable** (desktop bundle, dev), and
  `playwright`/`headless` otherwise (server bundle).
- **`tools/check_versions.py` is removed;** `backend/pyproject.toml` is the only version and the
  release workflow checks the tag against it.
- **The package smoke test proves the cookie from the app's access log** (the window's API calls
  return 200, `/api/health` without the cookie 403) instead of adding a token hook to the app;
  it ignores zombie `QtWebEngineProcess` children the build container's PID 1 never reaps, and
  sets `--no-sandbox --disable-gpu` only for itself.
- **The desktop package ships only the Qt it loads, in English and German.** `verstehen.spec`
  drops Qt libraries nothing links to, `qml/`, the QML debugger, and other languages' Qt and
  Chromium translations: 277 → 219 MB compressed, 696 → 527 MB installed. Chromium's own texts
  (such as the spell-check menu) fall back to English in other languages. The smoke test refuses
  a build where a shipped library links to a dropped one; a library loaded only by name at
  runtime would show up only when the app runs.
- **PKGBUILD `depends` is a superset** of the Qt/Chromium runtime libraries (`ldd` found only
  optional plugins missing); trimming waits for the laptop install.
- **The `desktop` extra is `PySide6-Essentials` + `PySide6-WebEngine`** (6.12 split WebEngine into
  its own wheel); `PySide6-Addons` is not needed.

**M11a sidebar folders:**

- **Folder Delete is one server-checked operation on the folder's tree.** The menu item is enabled
  when no session or notes source sits anywhere below the folder, and sends `delete-folder-tree`
  with only the folder's id. Inside the graph transaction the server recomputes the current
  subtree, and either removes all of it or answers 409 (`folder_not_empty`) and removes nothing,
  so a child moved out, or a source moved in, after the sidebar last read cannot be lost or
  orphaned on the same database. When a folder deletion syncs concurrently with a remote move into
  that folder, sync reconciliation clears dangling folder and parent links targeting deleted folders
  (tracked by folder-id tombstones) on the merged state while preserving links whose targets arrive
  on later sync pages, so moved sessions become unfiled rather than breaking the directory. The `delete-folder` action
  refuses any folder with a subfolder, and Chains keeps its own `DELETE /api/graph/sources` path.
  LH also removes a session-free folder with its subfolders.
- **Touch input gates sidebar drags both by primary pointer and per gesture.** `pointer: coarse`
  (`layout.coarse`) disables `draggable` on touch-primary devices, and `SourceDragRow` cancels
  touch-origin drag gestures (`pointerType === 'touch'` / `touchstart`), so a narrow desktop window
  and mouse drags on a hybrid touchscreen laptop still work while finger drags are blocked. The
  alternative, checking `tier !== 'desktop'` or primary pointer alone, would either block mouse
  drags or allow touch drags on hybrid devices.
- **The search shortcut opens the sidebar and answers to Cmd too.** Ctrl or Cmd+Shift+F opens a
  collapsed sidebar or the closed phone drawer, then focuses the field once it exists. The
  listener lives in the always-mounted lesson layout (`search-shortcut.svelte`), because the
  drawer's contents are unmounted while it is closed. It does nothing while a dialog (including
  native modal dialogs via `dialog:modal`, e.g., the external-link prompt), popover, or menu is
  open; only the drawer itself does not block it (LH: `lh:kbd-sessions-search`, same guards). The
  query is not remembered across reloads (LH does not either).
- **The graph funnel sits at the top left of the graph page, not in the app header.** LH portals it
  into the header after the sidebar toggle; here the header belongs to the lesson layout, so the
  button is the page's first control below it. The funnel and right-hand toolbar share one wrapping
  flex row, so a selected folder name never overlaps the toolbar on narrow screens. The alternative,
  a header slot filled by the graph page, would couple the layout to it.
- **Touch rows are 44 px; the checkbox itself is 20 px.** Each folder row is one label, so a tap
  anywhere on it toggles the folder; a literal 44 px checkbox would look out of place.
- **Session stats turns follow LH's three `appendTurnUsage` sites.** Lesson runs, each compaction
  summary, and each side answer are turns; titles, workers, and extraction are not. The plan said
  compaction and side answers were excluded, which is not what LH's code does (`compaction.ts:267`,
  `side-chat.ts:215`).
- **A lesson call's usage `request_id` is `<TurnRun.id>#<n>`.** No migration and no new column:
  the id stays unique and opaque to sync, and it is the form the LearnHarness import already writes
  (`<turn id>#<n>`). `UsageModel` takes the run id optionally, so worker calls keep random ids.
  Turns order by their last completed call's timestamp to match LH's settlement order without a new
  column; pre-change rows fall back to their call time, and a turn aborted after an earlier step
  falls back to its last completed step's time.
- **Usage rows saved before this change count as one-step turns each,** so an older session's turn
  list is longer than LH would show. A migration adding a turn id column would regroup them but
  pauses sync until both backends update.
- **The Claude Code window comes from the adapter's runtime-limit cache** (`claude_code_limits`,
  read only, no probe, scoped to the adapter's already-inspected binary path and version). It is
  per server process, not the session's latest Claude Code report as in LH, and is empty until a
  Claude Code turn has run; the stats row then shows the numerator only.
- **A call cancelled while streaming keeps its usage row but is not a step in the stats.** LH does
  not count an aborted message as a billed step (`teacher-agent.ts`: "a cancelled call is not a
  billed step"). The row is still saved, for accounting and sync, with `:aborted` appended to its
  request id (`<run id>#<n>:aborted`); `session_stats` skips such rows in turns, steps, totals, and
  the cache hit rate. The simplest reliable link: entries carry no run id or step number, so
  matching an aborted entry to its row would mean guessing by time and tokens. Calls with no
  tokens are kept as recorded, as LH keeps them, and imported LH steps are preserved.
- **`PUT /api/prompts/{path}/enabled` replies `{enabled}`, the switch as stored, not `{ok}`.**
  LH counts a prompt switch as saved only when the write's acknowledgement shows the new state; the
  per-prompt endpoint needed a state in its reply to do the same. The alternative was treating any
  2xx as the acknowledgement, which cannot tell a refused or unchanged switch.
- **A prompt delete is not guarded against a pending write.** LH declines a delete while a whole-
  section Settings write is saving ("Settings is still saving…") because its mirror needs the
  acknowledgements in order. Verstehen's prompt writes are separate per-prompt requests serialized
  by the server's prompt lock, the dialog is modal over the row switches, and Edit waits while a
  switch is saving, so there is no state to guard and no message was added.
- **A session placed in a folder cut off from the top level is not listed.** Only a corrupt
  organization can contain such a cycle (the backend refuses to write one); `buildSessionTree`
  follows LH and omits it instead of filing it at the top level.

**Desktop responsiveness:**

- **A missing sidebar row returns null.** Treat deletion as an ordinary row update. Returning
  404 would also let the sidebar remove the row but produces a browser error for an expected event.
- **The sidebar refreshes on stream reconnection.** One summary request recovers missed events.
  Waiting for future events could leave a deleted or renamed row stale.
- **Compute practice badges from the entries that decide them.** LearnHarness runs
  `activeProblemOf` over each full transcript. A SQL read returns only problem calls and results
  and dismissal markers, and `scan_problem` runs on those rows, so the badge is identical without a
  schema change. A stored badge projection would be cheaper still but a second source of truth.
- **Keep model catalog metadata in a local JSON file.** A SQLite table would require a schema
  change for data that each installation refreshes independently. An offline installation
  shows the last usable results until account state actually changes.
- **Refresh models through one request with lightweight reads while it runs.** An SSE event
  could replace the polling. This route supports progress as providers finish independently,
  including on first load, and Settings can force refresh. A refresh superseded by a newer
  one reports the newer one's outcome, because the backend skips the older one's writes. The
  backend still answers 204, so a refresh superseded by a different client reports success.
  Only two remote clients of one server can hit this (each desktop app has its own catalog);
  Setup may then show "Connect a provider" until the next refresh. Accepted as is.
- **Refresh accounts at launch and on named triggers; picker reads stay saved-only.** At `cb25c8e`
  LearnHarness exports only `GET /api/models`, which refreshes the subscription connection catalogs
  on every read over static bundled metadata. v0.7.0 (commit `1cfb7ea2d`) adds persisted pi.dev
  metadata with an explicit `POST /api/models` refresh; its `GET` still refreshes the connections.
  Verstehen refreshes every account at launch, when Settings → Models opens, when
  Setup opens and while it waits for a connection, and after a successful sign-in; opening the
  picker only rereads the saved catalog.
- **Return graph summary counts with the snapshot and serve titles separately.** Counting
  through the sidebar endpoint and rebuilding the snapshot after rename duplicate work.
  Graph cost reads also use only source metadata and usage, so they can tolerate broken
  folder organization.
- **Identify a graph position save by the exact revision it created.** Refetching after every
  drag reapplies work that the page already did. Other revisions still trigger a read, even
  when their notifications arrive during a position save.
- **Expose prompt editing in its own Settings section.** LearnHarness 0.7.0 groups the
  editor under Agent. Verstehen's separate section follows its Settings navigation.
  Saving text and enabling it remain separate operations so activation can be retried
  without rewriting the saved draft. The editor uses a textarea and Markdown preview.
- **Only regular prompt override files are composed and edited.** Symlinks were previously
  readable by the composer, while sync skipped them. Using the shipped default for such a path
  keeps runtime, the editor, and sync in agreement.

**LearnHarness import:**

- **Replacement requires an unpaired local data directory.** Dry runs still work. Replacing a
  synced dataset would leave remote copies and the outbox inconsistent. The alternative needs an
  explicit distributed replace operation with its own confirmation and recovery rules.
- **Learner-message images are dropped**, with one warning per session. The importer predates
  `UserEntry.images` and does not map them. Alternative: refuse the import. Consequence: such images are lost (the user's data has none).
- **Plan-block and probe-handoff details keep LH's camelCase keys.** Verstehen's consumers read them.
  Alternative: the plan's snake_case, which would break plan blocks.
- **Job delivery:** a steer/abort marker settles delivery; a real LH `pending` stays pending; a
  terminal job with no delivery and no marker gets none. Legacy `running` jobs with a saved result
  and no delivery or marker get pending result delivery, matching LH's `normalizeLegacyResult`.
  Alternative: pending for all jobs, which would replay old results.
- **Running jobs** without a result become `error` ("Interrupted by the LearnHarness import"); one
  still `running` with a saved result is classified as `error` or `done` by `is_failure` (matching
  LH's `normalizeLegacyResult`). Alternative: mark all with results `done` or leave `running`.
- **ChatGPT account:** exactly one ChatGPT account sets the session's model pick; none or several
  leave the default, with a warning. Historical usage always uses `chatgpt:learnharness-import`.
  Alternative: pick the first account, which could bill the wrong one.
- **Usage roles:** `prober`/`teacher` by `has_probe_done`, `sideQuestion` and `compaction` by
  message id, `extractor`/`auditor`, one row per job call. Request ids `<owner>#<n>`.
- **Refusals:** any wrong-shape record (including ledger lines, the plan `tree`, and times without
  a time zone) refuses the import; only unparsable JSONL lines are skipped. LH skips both.
- **Orphans:** jobs of skipped or missing chats are skipped; graph rows naming non-imported
  sessions are kept; unplaceable or shared-segment side threads are imported with a warning.

**Mobile & Sync C:**

- **Kit 3 navigation:** the settings section updates the URL with `goto(..., { replace: true, reset: false })`,
  the replacement for the removed `noScroll`/`keepFocus`.
- **known_hosts matching** uses AsyncSSH. A portless entry also matches a non-default port (as the real connect
  does). The preflight probe offers only the signature algorithms of the trusted keys for the host
  (the real connect's behavior) and matches the host name plus every resolved peer address, so a pinned RSA
  key does not look like a mismatch and an IP-keyed revoked entry applies. AsyncSSH does not match a
  bracketed `[ip]:port` revoked entry, so revoke IP-keyed hosts with a portless entry. Alternative: do the trust
  check inside the real connect with a callback (more code, one handshake fewer).
- **`python -m verstehen`** (`__main__.py`) runs the service and mint-token, because console-script shebangs
  break when the venv is renamed. The smoke check imports `verstehen.cli` and `verstehen.app`.
- **Linger** is attempted (non-fatal) in the environment check before the user-manager check; a failure is a
  warning on the systemd step. Alternative: fail the install.
- **Connection generation:** `SyncService.connection_generation` bumps on every configure and disconnect. An
  install or update captures URL, token and generation together under the lifecycle lock, sends the captured
  token only to the captured URL, and refuses to change pairing or SSH state if the generation moved
  (disconnect plus reconnect to the same URL included). Alternative: compare URLs only (misses the same-URL
  reconnect).
- **Update rollback** keeps `venv.prev` and `unit.prev` until the new service is healthy. On a failed start,
  failed health check, SSH failure after the swap or cancellation it restores both, runs daemon-reload,
  restarts and waits for health. If the SSH transport dropped, it retries (2 attempts, about 30 s each) over a
  new connection with the same known_hosts checks and the run's in-memory password. The restore is retryable:
  a `rollback.pending` marker is touched first, `unit.prev` is copied (not consumed), and the backups are
  removed only after the restarted service is healthy, so a retry that finds them already restored still
  reloads, restarts and health-checks. If rollback fails, the error says a manual restore may be needed.
  A later install or update refuses to swap if any recovery artifact remains, rather than discarding
  the only known-good backup or attempting an automatic recovery from a previous run.
  A remote `install.lock` serializes staging, swaps and rollback across desktops using the same SSH
  account. It survives an uncertain interruption or failed rollback so another install cannot race
  lingering remote work; clear it manually only after confirming setup has stopped and recovering.
  Alternative: restore the venv only (leaves a unit the old venv may not run).
- **Update health checks** verify the systemd invocation and schema before removing backups.
  An SSH disconnect triggers a fresh verification before rollback. Rollback refuses to restore
  the old wheel if the database has applied migrations absent from it. Recovery files stay in
  place until the restored process owns the listener and is healthy.
- **One snapshot per server operation:** `ServerProxy` and server OAuth take URL, token, generation and SSH
  details from `capture_connection()` (under the lifecycle lock, released before any request). The sign-in
  tunnel, its request and its watcher use that snapshot; a stale generation before the request or the SSH
  metadata write closes the tunnel and returns `oauth_cancelled`. The URL (SQLite) and token (credentials
  file) cannot share a transaction, so `configure` writes both under the lifecycle and sync locks and
  restores the previous token only if the URL did not commit (`SyncStore.configure_committed`, set from the
  shielded transaction outcome), also on cancellation. Server OAuth keeps the last 8 issued sign-in ids with
  their snapshot; polling an id from a replaced server returns a local `oauth_cancelled` (unknown id: 404)
  and is never forwarded.
- **Token checks:** only an explicit 401 or 403 means the server rejected a token and an update mints a new
  device. A timeout, connection error or 5xx is retried with backoff; if it persists the update fails and the
  existing pairing is left unchanged.
- **Reset on server change:** any configure to a different URL or disconnect resets server sync metadata,
  including `sync_prompt_state`, so the next scan re-emits the current prompt overrides to the new server.
  `sync_tombstones` are kept. Alternative: keep cursors per server (more state).
- **Older servers without `current_device_id`:** the status carries `device_identity_missing` and Settings shows
  "This server can't identify this laptop; update the server to enable self-revoke on disconnect". An update
  that verifies the existing token stores `current_device_id` when the server returns it. No name matching.
- **Removing a server ChatGPT account** cancels a pending sign-in only when that sign-in is a re-sign-in of
  the same account (this also applies to the local flow).

**Mobile & sync (Milestone A):**

- **Revoking a device** invalidates its unredeemed pairing codes and rejects all subsequent
  requests with 401, while already-open SSE streams stay open until they end or reconnect
  (alternative: track per-device stream cancellation handles across `/api/events`, lesson `/stream`,
  and side-chat `/stream`; consequence: a revoked device with an already-open stream can keep
  receiving notifications and streamed lesson or side-chat content until that stream closes or
  reconnects, and a separate refetch returning 401 does not close the open stream).

**Mobile & sync (Milestone D, PR 1):**

- **A native WebView guard enforces the Tailscale-only cleartext rule.** Android's
  `network_security_config.xml` cannot express `100.64.0.0/10` (only hostnames and exact IPs), so it
  allows cleartext and `GuardedWebViewClient` (about 30 lines of Java in `app/android`) blocks every
  `http://` request except `localhost` (the page), `100.64.0.0/10`, and `10.0.2.2` in debug builds
  only (`BuildConfig.DEBUG`). It only blocks: allowed requests go through Capacitor's own client, so
  POST bodies and SSE stream as before; `https` is untouched. `/pair` also refuses addresses outside
  that range, with a clear message (`10.0.2.2` only in the debug build's SPA, which `make
  android-debug` builds with `PUBLIC_VERSTEHEN_EXTRA_HOSTS=10.0.2.2`); the guard stays the real
  enforcement. Alternatives: a JS-only guard (leaves other WebView requests, such as http images,
  unguarded) or MagicDNS names under a `ts.net` rule (contradicts the `/pair` address decision).
  Consequence: a debug-only `10.0.2.2` and the range live in Java, checked by a JVM unit test, a
  Python config test, and a blocked-request check on the emulator.
  **Redirects (review round 1; the user accepted this 2026-11-23).** `shouldInterceptRequest` sees only the first
  URL of a request, so an allowed host could redirect to an off-range `http` address. The fix does
  not change the guard: in remote mode every API `fetch` (and the pairing `fetch`) uses
  `redirect: 'error'`, and `plugins.CapacitorHttp.enabled = false` in `capacitor.config.ts` makes it
  explicit that `fetch` is never patched. Residual risks, accepted for now: (1) Capacitor's native
  HTTP bridge is still registered in the app but unused by our code, and a future change that
  calls it would bypass the guard; (2) WebSocket is not used, and a future use would need its own
  check; (3) subresource redirects beyond our API requests (such as images) are not re-checked.
  Alternative: a native redirect check in the WebView client (more Java).

**Mobile & sync (Milestone D, PR 2):**

- **Accounts is fully read-only on the phone**, including the background-use switches, which are
  disabled. Only the laptop signs accounts in or out. Alternative: let the phone toggle background
  use; consequence: one more writer to the server's account settings.
- **No screen switch when a plan appears on the phone.** The plan stays reachable from the top bar.
  Alternative: open the Plan screen on a new plan, which would pull the learner out of the lesson.
- **Touch thresholds:** 8 px of movement turns a press into a pan, and a 500 ms press opens the
  node menu (the browser's own `contextmenu` after a touch is ignored so it cannot open twice).
  Alternative: other values; consequence: they live as two constants in `graph/canvas.ts`.
- **The notification stream lives in `NotificationBridge` in the root layout** (gated off `/pair`
  in remote mode), not the session list or lesson layout, so the phone drawer unmounting the
  sidebar and navigating to `/settings` keep the stream open. Alternative: keep it in the sidebar
  or lesson layout; consequence: missed notifications while the drawer is closed or on `/settings`.
- **Device type by screen size:** the device-name default is "Tablet" when
  `min(screen.width, screen.height) >= 600` CSS px, else "Phone". Alternative: a native device
  query; consequence: a large foldable's inner screen reads as a tablet.
- **Disconnect keeps the server address** (`dropToken`), revokes this device on the server when
  it answers within 5 s, and opens `/pair`. Alternative: forget the address too; consequence: re-pairing
  needs only a new code.
- **Android system bars** follow the theme through `SystemBars.setStyle`; a dark native window
  background and Capacitor's `backgroundColor` stop a white flash. On WebView below 140 the bars
  stay dark in light mode (the old WebView pads its own area). Alternative: edge-to-edge only.
- **Phone Settings uses push navigation:** choosing a section pushes it, back replaces it with the
  list. Alternative: a stack of history entries.
- **`mobile-reconnect` goes offline mid-stream:** it waits for the first chunk of the reply, takes
  the whole browser context offline, and checks that the open stream failed, that "Reconnecting…"
  shows while the server finishes the turn, and that going online shows the reply once from one
  input request. Alternative: refuse the stream request before it opens, which never delivers a
  chunk before the cut.
- **Android Back acts as Escape** (user decision, 2026-11-23). LearnHarness dismisses a question,
  discards a problem, or aborts a turn with Escape only. In the Android app, Back opens the same
  confirmation when a question is pending, a problem is active, or a turn is running; with none of
  these, Back goes back in history or leaves the app as before; with the drawer, a dialog, or a
  menu open (on any page, including the graph's context menu), Back closes it as Escape would. It
  shares `requestAbort` with the Escape handler. Alternative: a dismiss button on the
  card on coarse pointers (not built); other phones and the browser have no Back button.

## Constraints

- **The Claude Code login is for personal use only.** Verstehen is never distributed with it.
- **Compaction is always Verstehen's own**, never provider-native.
- **A change to what sync sends** (for example a new entry or marker type) needs a migration, even
  an empty one, so mismatched peers are refused at the handshake.

## Decided, not yet implemented

**Session files & document viewer, Step 2 (visual PDF snipping):**

- **Deferred:** visual drag-box PDF region snipping remains deferred.

**Code sessions, step 2 (the Code agent; [plan](plans/code-sessions.md)):**

- **A separate Code agent**, not the teacher: no quizzes while coding, Verstehen's teaching
  philosophy and the knowledge base injected at launch through per-launch flags (`claude
  --append-system-prompt / --mcp-config / --session-id`, `codex -c …`), no hooks or MCP servers the
  user installs by hand, and agent conversations resumable. Step 1 launches agents plainly.
- **Extraction rule:** coding sessions add knowledge as **seen/used**; **mastered** only when the
  learner explained it themselves.

**Mobile app and two-way sync ([plan](plans/mobile-and-sync.md)):**

- **Two-backend + thin mobile topology.** Laptop stays local-first (local SQLite, local files/PDFs,
  offline-capable) and syncs with an always-on Linux server backend; mobile is client-only talking
  to the server.
- **Android only (v1), built with Capacitor**. Signed `.apk`
  connecting directly to the server's Tailscale IP (`http://100.x.y.z:<port>`, no
  `tailscale serve`), with cleartext HTTP limited to `100.64.0.0/10` by a native WebView guard.
- **Per-device tokens + short one-time pairing code.** No QR scanner in v1; tokens are stored
  SHA-256 hashed on the server and individually revocable.
- **Server SSH install & ChatGPT OAuth from laptop UI only (v1).** SSH password is used once in
  memory and never stored; server ChatGPT OAuth runs through a temporary SSH tunnel on port 1455;
  Claude Code is installed and signed in separately on the server.
- **Sync semantics:** immediate delete propagation via `sync_tombstones` (no trash); fork on
  offline same-session conflict; defer incoming remote entries while a session's `SessionRuntime`
  has an active turn or compaction; sync prompt overrides (`prompts/`); leave raw laptop PDF paths
  laptop-only for v1; never sync `credentials.json`, Claude Code login, `file_access`, or
  `demo_browser`.

## Deliberate differences from LearnHarness

### Session and turns

- **Event-driven delivery.** No polling (`waitForIdle`, `POLL_MS`, `GRACE_MS`) and no TTL guards.
  LH's answer race is closed by design: a wake fires only from an idle runtime with no pending
  question, an answer is saved and claimed in one step, and if a wake and an answer collide the
  answer wins and carries the queued input.
- **No subscription staging.** Background consent is asked before automatic input is added. Automatic
  input is saved before dispatch; if the request fails, a Retry delivers it once. LH stages and
  retries as foreground instead.
- **Wakes** are triggered by events (settled turn, finished job, any session change, finished
  compaction, settings save, jobs poll). A pending delivery shares an owed probe handoff's wake
  when its background policy allows it. Signing in is not a trigger.
- **The compaction marker is appended** at the end of the log, with `last_summarized_entry_id`;
  readers of a session's tail skip it (Retry still stops at it). LH inserts it in place.
- **No "include reasoning" compaction switch.** Same-model ChatGPT replies with signed thinking,
  a non-failed/non-aborted stop, and positive output usage always count at least their saved
  output tokens.
- **A `continue` that isn't owed does nothing** and returns success. LH always runs a turn.
- **Titles** are written by the cheap model, as a foreground call started with the first message.
  The last title to arrive wins, even over a rename; a failure keeps the current title, no retry.
  LH only cuts the first message.
- **Legacy probe closings.** A trailing closing reply after the old `probe_done` acknowledgment
  can still owe a handoff. Earlier Verstehen releases saved that reply before starting the Teacher.
- **The desktop server refuses to start** without a valid token (LH starts and refuses every
  request), and the backend rotates its log (5 MiB, three backups).

### Teaching and questions

- **Plans have 5–15 nodes.** The planning prompt (`teacher/10-planning.md`) is changed to match
  `plan_init`'s bound; it is the one deliberate prompt change.
- **Invalid question arguments go back to the model at most 10 times per tool per turn**, then the
  turn fails with Retry. LH has no limit.
- **The question dock keeps the model menu** beside Submit; LH's dock has none.
- **Space on a focused button** outside the answer rows presses that button.
- **The plan diagram lives only in the right panel's Plan tab**, opening on each new plan. LH's
  marginalia, Plan chip, and popup are not ported.
- **Quiz confidence starts at 90%** (the fifth of LH's stops 0, 30, 50, 70, 90, 100); LH starts
  at 50% (`DEFAULT_CONFIDENCE_INDEX = 2`).

### Background jobs

- **Search engine setting:** Native, Tavily, or Brave, with fallbacks (Claude Code has no native
  search, so Native means Tavily, then Brave). LH has no native search, and its pinned engine never
  falls back. With native search the researcher prompt drops its `web_search` wording.
- **The Jobs tab** shows the open session's jobs only; LH's Background agents section is app-wide.
- **The invert switch** for figures and demos is saved in `artifact_views`; LH rewrites the marker.
- **Desktop demo checks run in the app's own QtWebEngine; server mode keeps Playwright.** Both
  return `DemoRunResult` through one `DemoRunner` protocol, and the desktop has no Playwright,
  Chromium lookup or download, or Demo browser setting. LH tests demos in a separate headless
  browser (`headless.ts`) for everyone.
- **The no-browser demo failure text** points to Settings → Tools instead of Chrome and
  `CHROME_PATH`. A wrong configured browser path falls back to PATH, then the downloaded browser.
- **Web pages are read with a Python parser** plus LH's Jina fallback, and PDF text comes from
  PyMuPDF, not Readability, Turndown, and pdfjs.
- **PDF figures render with PyMuPDF** (LH: pdfjs and a canvas), from one in-memory snapshot of the
  file reopened per operation. Crop fractions are rounded to 4 decimals after subtraction (LH keeps
  float noise), and LH's "loading image" and "rendering page N" job activity lines are not added.
  A file that is not a PDF, or is password protected, fails with "File is not a PDF" / "PDF is
  password protected" (one shared opener, `teaching/pdf_open.py`), not pdf.js's "Invalid PDF structure."
- **"Pages read" counts the pages actually returned.**

### Side chat

- **A right-panel tab**, not LH's floating, docked window; no thread list. Entry points are the
  segment button and selection **Ask**; no Cite.
- **Segments are computed on the server.**
- **A wake whose side-chat updates don't fit is refused for every provider** (LH: subscriptions only).
- **The size check reserves a fixed 16,384 tokens**; LH uses the smaller of that and the model's
  maximum output, which our catalog doesn't have.

### Knowledge graph

- **The graph has its own page**, `/graph`, from the sidebar; LH's home is the graph. Picks work on
  both the new-session screen and the graph page, with one selection.
- **The page settles the layout**, not the server after each merge.
- **The graph page refreshes from events**, not LH's 2-second polls. Coverage surfaces poll every
  2 seconds only while their last read says a run is active, as in LH.
- **Extract now** is the button text in both the popover and the session menu.
- **Deleting a session** waits up to ten seconds for its extraction to stop, then asks you to try
  again; without a `mode` it keeps the graph.
- **Nodes can also be deleted from the detail card**, besides right-click.
- **Smaller differences:** the chains table is an overlay under the app header, without LH's guide
  lines, drag preview, or find shortcut; card session links open the session, not the message
  (planned: message anchors); two texts that point to LH features we don't have are reworded.

### Practice sessions

- **Creation UI:** the sidebar has `+ Teaching` and `Practice`, `/session/new` adds a
  `Teach | Practice` toggle (preserving draft and picked nodes), and `/graph` offers both
  `Start teaching` and `Start practice` when nodes are picked. LH uses `/chat/new?kind=practice` and
  only `Start practicing` on `/graph`.
- **Context menu & Delete dialog:** practice session context menus omit `CoverageMenuBlock`, and
  `DeleteSessionDialog` hides the graph-traces option and sends `mode=preserve-graph`. LH leaves the
  delete dialog unchanged.
- **The `Teach | Practice` toggle sits above the composer** on `/session/new` (LH puts it in the
  stats bar under the composer); the mode lives in the URL (`?mode=practice`).
- **The practice dock's submit waits for the agent's reply** to the previous thinking (LH only
  blocks it during compaction); a window-level Enter with an empty draft focuses the field instead
  of doing nothing.
- **A dismissed problem pauses job wakes** like a dismissed question: LH's wake pipeline checks
  `endsInDismissal`, which misses the `problem-dismissed` marker, so a job result can wake the
  practitioner and pose a new problem before the dismissal's `conclude` pair is saved. Verstehen
  holds the delivered results until the learner's next input, which carries the pair and the results.

### General Chat agent

- **Third session kind (`kind = "chat"`, **Chat**):** Verstehen-only (no LearnHarness counterpart),
  sitting alongside **Teaching** (`teach`) and **Practice** (`practice`) (`0011_chat_sessions.sql`).
  Uses the **Main (`strong`)** slot by default, exposes its own prompt segments in **Settings →
  Prompts**, skips graph extraction, coverage, the Chains table, and plugin `turn-settled`
  observers, supports opt-in plugin agent hooks (`agents=["chat"]`) and `top-bar` actions
  (`sessions: ['chat']`), and provides 9 read-only inspection tools (prompts, MCP servers without environment values, non-secret
  settings/account/search-key status, sessions and folders, canonical graph nodes and chains,
  paginated base64-scrubbed transcripts, and bundled `guide.md`), learner-file tools,
  `research`/`pdf` jobs, and a 1-click `prepare_session` Launch Card that creates and starts a
  clean Teaching or Practice session only when clicked. It never writes a setting:
  `propose_settings_change` shows an allowlisted set of changes that only the learner's **Apply**
  writes ([plan](plans/chat-settings-proposals.md)).

### Code sessions

- **Fourth session kind (`kind = "code"`, **Code**):** Verstehen-only (no LearnHarness
  counterpart). A project folder with embedded terminals running a shell or a coding agent; Claude
  Code, Codex, and pi panes are Code agents (the appended `code/` prompt, a read-only knowledge-base MCP
  server, end-of-turn hooks, resumed conversations; [terminal](architecture/terminal.md)).
- **Code extraction has no mastery levels:** only ideas explained to or by the learner, with the
  Code extractor prompt (not editable in Settings → Prompts); Code is treated like Teaching in the
  graph, and the Code session row syncs as a stub (id, title, kind) while everything else stays on
  the laptop ([graph](architecture/graph.md)).
- **Session terminal (planned, not yet implemented; [plan](plans/session-terminal.md)):**
  Teaching, Practice, and Chat sessions get one plain shell in a desktop-only Terminal tab of the
  right panel, its folder picked once and remembered on the laptop, running until the app quits.
  LearnHarness has no terminals.

### Session files & document viewer

- **In-app document tree & viewer (Step 1, implemented, PR #64):** Verstehen-only
  (LearnHarness has only composer path chips/paperclip and agent file/PDF tools, with no attached
  file tree or in-app document viewer). Teaching, Practice, and Chat sessions gain a desktop-only
  `Files` tab in the right panel (widened to max 65%), live laptop-only attached folders and
  individual files stored in local SQLite (`session_files`, never synced) with persisted open tabs
  and reading position, session-scoped `SourceAccess` and path awareness, embedded PDF.js /
  Markdown / code / image viewers, **Ask** + **Side chat** selection actions, and structured
  `UserEntry.references` rendered as read-only citation cards (they do not open the file).
  Visual PDF snipping waits for Step 2.

### Providers and models

- **Accounts are first class:** any number of ChatGPT accounts at once; every pick names an account
  and a model. LH has one active ChatGPT account.
- **One composer model menu** with Main, Cheap, and Vision; only **Set as default** writes the strong
  slot. LH writes it when you pick on the new-session screen.
- **Background use is one switch per provider, Claude Code included.**
- **The user never enters a model's context limit.**
- **ChatGPT model lists are cached** per account for the process's lifetime; LH refreshes every turn.
- **ChatGPT model catalog accepts the public API's `data` list by model ID** as well as the
  visibility-filtered `models` list. LH accepts only the latter. In either format Verstehen
  keeps models only when its model metadata recognizes the ID.
- **Setup adds accounts in a nested Settings → Accounts dialog**, not its own connect step.
- **A Claude Code stream the CLI drops and retries is not rolled back** (LH `e3cfff6e`). The
  Python SDK drops `abandoned_blocks`, and streamed text has already reached the learner, so the
  turn can fail instead of finishing on the CLI's retry.
- **A Claude Code refusal keeps its category and explanation only from `message_delta`** (LH
  `68078340` also reads the assistant frame). The SDK parser drops `stop_details` there; the
  learner then gets the generic refusal text.

### Plugins

- **`@ctx.expose` and `ctx.backend.<name>(input)`** replace LH's `ctx.handle` and `ctx.call`: a
  backend function is exposed by decorator, and the frontend calls it through a Proxy over one
  host route, so plugin authors write no endpoints.
- **A toolset hook** (`register_toolset`, for MCP servers over Pydantic AI's `MCPToolset`) beside
  `register_tools`; LH has no MCP or toolset hook.
- **MCP Servers ships with the desktop app and starts disabled**, as LearnHarness core plugins do.
  It configures local stdio commands and explicit per-agent tool selections in Settings. The next
  turn reads saved changes. LearnHarness defines its per-agent plugin tools in code.
- **Core plugin data shares the existing per-ID data path.** LearnHarness has a separate core data
  directory. Verstehen loads code from the app bundle and reuses the current data path and enable
  choice so an earlier manual MCP Servers installation keeps its configuration.
- **A Python backend and a JS frontend.** LH's backend is JS; here it is a Python package in
  `dist/backend/` with optional pure-Python `vendor/`, and the host installs nothing.
- **Desktop only.** Server mode discovers no plugins, paired remote devices run none, and
  `plugins/` and `plugins-state.json` are not synced. LH has no server or phone mode.
- **Plugin tool factories are synchronous:** `register_tools(agents, factory)` calls the factory
  once per turn and takes the tools it returns without awaiting.
- **Not ported yet from LH's plugin API:** action keyboard shortcuts, the action context's `view`
  (a session snapshot), and the parts listed as deferred in the [roadmap](roadmap.md).
- **MCP servers in the packaged app** should be external commands: `sys.executable` is the
  `verstehen` binary there, so a Python-script server does not start.
- **Learner file tools cannot open any plugin's data folder** (`<data dir>/plugins/*/data/`),
  **the app database** (`verstehen.db` and its `-wal`, `-shm`, `-journal` files), **or
  `<data dir>/backups/`** (which holds database copies), for every agent. Plugins may keep secrets
  there (MCP Servers saves environment values in `servers.json`), and the database holds every
  session. LH's protected locations cover none of these.

### Frontend

- **Pele renders Mermaid fences.** LH uses Mermaid.js. Verstehen keeps the same fence syntax and
  uses Pele's layout and CSS theming. Layout and handling of some Mermaid syntax can differ.
  Pele delegates formula labels to KaTeX and embeds the measured MathML in the SVG.
- **`/session/new`** instead of LH's `/chat/new`.
- **Touch on `/graph`:** a tap opens the card, a press and hold the menu, any drag pans, and a pinch
  zooms; touch never drags a node. Mouse input is LH's.
- **The look is new** (sleek, T3 Code style); behavior is LH's.
- **Pasted image paths attach on the laptop:** a paste of only image paths (plain, quoted, or
  `file://`, one per line) attaches those files instead of inserting the text, in the composer
  and the side chat. LH, a web page, cannot read laptop paths and inserts the text.
- **The left sidebar opens and closes at once**, without LH's slide, so a PDF or terminal beside
  it resizes once, not on every animation frame.
- **Sidebar folders without delete-with-contents:** the sidebar folder menu's Delete works only
  when no session or notes source sits anywhere in the folder's subtree, as in Chains. LH
  (`0f6c47d0`, `7c65e370`) deletes the folder with its sessions after a scoped confirmation.
- **No compact sidebar setting:** LH's Appearance → compact session sidebar (`530cc9f0`) is not
  ported; the sidebar has one row density.
- **Touch layouts cannot drag, but can move sessions:** phones and tablets open, close, search, and
  use the folder menu, and move a session with **Move to folder**; folders move only by drag on
  desktop (LH's moves are HTML5 drags, desktop only).
- **Folder and session menu additions:** **Move to folder** on sessions and **New teaching here** /
  **New practice here** on folders (a `folder_id` on `POST /api/sessions`) have no LH counterpart.
- **Transcript width is per device:** the slider and its range are LH's, but the value lives in
  `localStorage`, not in the saved settings, so a phone and a laptop on one server can differ.
- **Turn minimap rail:** a fine-pointer tick rail at the lesson's left edge with previews and
  click-to-jump; LH has no turn navigation beyond its scroll-to-bottom button.
- **Demos zoom in place:** LH opens images and figures fullscreen but not demos; Verstehen zooms a
  demo in a dialog without remounting its iframe, so its state survives.
- **Off-screen transcript rows are `content-visibility` placeholders** so a long lesson opens
  fast, and once every row has content they are drawn two at a time in idle time so the scrollbar
  knows their real height; LH renders every row.
- **Opening a lesson renders its newest 12 rows' content first** and older rows' content 6 per
  painted frame, so the lesson's end shows in well under half the time; those 12 rows skip the
  placeholder so the lesson opens pinned to the bottom without a jump. LH renders every row at once.
- **Streamed text is revealed in whole words about 30 times a second**, faster as the backlog grows,
  and snaps when the stream ends or reduced motion is set; LH shows text as it arrives.
- **Demo iframes load near the viewport and unload far off-screen** (about two viewport heights),
  so a demo scrolled far away resets when it comes back; a zoomed demo is never unloaded. LH keeps
  every demo alive.
- **Settings opens as a modal overlay on desktop and tablet:** clicking Sidebar Settings, the
  Sync badge, or a plugin Settings trigger on desktop/tablet opens `SettingsDialog` (`settingsOverlay`)
  over the mounted lesson or graph so active views and unsent drafts survive (matching pinned
  LearnHarness `069a6a11`, which opens Settings as a centered dialog and redirects `/settings` to
  `/chat/new`). Verstehen differs by keeping `/settings` as a working route for phones (`< 768 px`)
  and direct URLs, with its Back link returning to the last in-app non-Settings/non-Pair route
  remembered in `sessionStorage` (`returnPath`).
- **Compact model menu and setup dialog:** `ModelMenu` uses a compact `28rem` width (`0.9fr`/`1.1fr`
  columns) on desktop/tablet and `SetupDialog` uses `32rem` instead of wide `42rem`/`46rem`
  containers.
- **Session title, phase badge, and coverage ring sit in the top bar:** desktop and tablet render
  `RenameSession`, `phase-chip`, and `CoverageRing` inside `(lesson)/+layout.svelte`
  (`session-header`); phone puts the single editable `RenameSession` inside `phone-heading` and a
  slim `phase-chip` + `CoverageRing` strip below it so the title never duplicates.
- **Contextual live working indicator and immediate tool-call flush:** `TurnService` flushes
  `message_update` immediately upon entering `is_call_tools_node`, and the thread shows a spinner,
  shimmer status label (`workingStatus`), and elapsed timer (`>= 2 s`) whenever a turn is working
  without visible streaming prose or reasoning (including empty streaming `AssistantEntry` shells
  and active built-in tools).
- **Assistant and learner message footers:** `TurnService.end_response` stamps `reply.created_at`
  to completion time; completed assistant messages render a compact footer (`message-footer`) with
  a markdown Copy button, timestamp, and right-aligned `SideEntryButton` (always visible on the
  latest reply or side-chat threads, muted hover/focus reveal on older desktop replies, always
  visible on touch), and `LearnerMessage` renders a hover/focus/touch timestamp + Copy footer.
