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

**Live integration ([plan](plans/live-integration.md)).**

- Distinct handoffs wait for the in-flight consultation or typed answer and keep their originating
  step. Running them concurrently would contend for the same Side Chat thread.
- An on-demand screenshot uses the selected Side Chat model's catalog capability to choose
  direct image input or the Vision slot. A runtime profile check would allow the provider to
  pick the route but can disagree with the capability Verstehen shows for the selected model.
- Side Chat workers and Vision receive the redacted open assessments and apply a deterministic
  check for explicit disclosures before presenting output. Side Chat job inputs go through the
  same check before a job becomes visible, and progress during an open assessment uses generic
  worker activity. Prompt instructions alone would allow an artifact, progress update, or Vision
  response to bypass the tutoring boundary.
- Keep one active Live call per desktop backend. Concurrent voice calls would contend for the
  microphone and Codex voice session.

**Demo testing ([plan](plans/demo-testing.md)).** Choices made where the plan was silent:

- After a restart, `test_demo` with no document, or with `before` and `after`, starts from the saved
  demo's newest copy, which may be older than the lost draft. Only `show_demo` with the title alone is
  refused. Alternative: refuse `test_demo` too; as it is, an agent may test an older copy than it thinks.
- A sandboxed probe gets 30 s in Playwright too (it had no limit); lesson probes keep none there.
- A sandboxed probe is wrapped as one expression after dropping trailing semicolons, so several
  statements are a syntax error in both Qt and Playwright.
- The demo's height is measured once, at 1280x720, and the screenshot is taken 0.5 s after resizing.
  A layout sized in `vh` is photographed at the new height.
- The builder's final verification asks for no screenshot: its model never sees that run.

**Keep running in the background** ([how it works](architecture/frontend-shell.md#keep-running-the-tray-and-quitting);
LearnHarness has no desktop app). Choices made where the brief was silent:

- The switch sits in **Settings → Appearance** and is never synced. Alternative: its own System
  section. Consequence: no new section for one row.
- **Quit now** overrides unfinished work but never an unsaved note: a window that cannot save stays
  and the quit is given up. Alternative: force everything. Consequence: a second step after a
  conflict. If a window never answers within 60 s, a forced quit stops the backend anyway (leaving that unresponsive window process to be closed by the user).
- A waiting quit can be called off (**Don't quit**), and opening a window calls it off.
  Alternative: final once chosen. Consequence: reopening the app never gets closed under the learner.
- The desktop action passes `--notify`, so a refusal shows as a notification. Alternative: silent.
- A Quit click on a menu drawn before work began only redraws the menu. Alternative: refuse with a
  notification. Consequence: the learner picks from the busy choices.
- The menu is rebuilt when the bar asks and when a quit changes, not on each change of work.
  Alternative: poll. Consequence: a bar that caches the menu may show stale lines until reopened.
- Memory is released 60 s after the last window: idle Codex and Antigravity processes, SQLite and
  the heap. HTTP clients (closing three returned nothing), lazy MCP apps and lesson runtimes are
  kept. Alternative: at once, or release everything. Consequence: a reopen within a minute stays
  warm; a later first Codex or Antigravity message starts the process again.
- The opened window gets the last window's environment. Alternative: the backend's own.
  Consequence: an agent-started backend with no window yet uses the agent's environment.

**Demos tab in lessons ([plan](plans/code-demos.md#demos-tab-in-lessons-as-built)).** Approved difference
from LearnHarness (it has no side panel tab for demos; the cards stay as in LearnHarness). Implementer's
choices, waiting for review:

- The tab sits after Notes and appears when the first demo exists, shifting nothing before it.
  Alternative: always listed, empty. Consequence: no empty tab, but the tab row changes once.
- A demo that arrives dots the tab, and, with the panel closed, the header's Demos button and the panel
  toggle (the same dots plugin tabs get); the sidebar row gets none (a `onRow` flag on the unseen state).
  Alternative: tab dot only. Consequence: a closed panel on a narrow window still shows something.
- Each demo marker is its own entry, so a demo the teacher built again with the same title lists twice,
  as the transcript shows two cards. Alternative: collapse by title. Consequence: duplicate titles in the
  chooser.
- The invert switch is the card's saved setting, shared by both copies. Alternative: independent. The
  frames, playback state and scroll stay independent.
- The demo on show stays while the tab is in front and when the learner chose it. A demo that arrives while
  the learner is elsewhere is only added to the list and dots the tab; one docked in the tab stays docked,
  and with nothing docked the newest is on show on return.
- A Demos choice left from another session is reset when a lesson's first demo arrives, so the panel
  never switches to it unasked. This touches only lessons.
- The tab's controls row has zoom like the card; zoom opens the tab's own dialog in place.
- Remote clients get the tab and its dot, because lesson demos work there.

**One live copy of lesson demos and notebooks ([plan](plans/code-demos.md#one-live-copy-of-a-lesson-demo-or-notebook-as-built)).**
Approved difference from LearnHarness (see its entry below). Implementer's choices, waiting for review:

- Opening the Marimo tab, in a lesson or a Code session, starts nothing: the notebook shows **Load notebook**
  unless it was running or the learner chose it (asked for by the user). A notebook whose own scripts failed to
  load reloads once by itself. A server busy for up to 20 s is kept instead of restarted.
- The tab docks the demo it shows when it opens (Conversation setting): opening the Demos or Marimo tab
  moves the newest, or the chosen, item from its card into the tab, because a second copy is not allowed.
  Alternative: open empty until the learner presses Move to panel. Consequence: today's tab behavior stays.
- `scrolling` is left at the browser default on a live demo frame, never changed on a moved frame, and
  the frame is sized by CSS; `demo-resize` heights are ignored while a demo is docked.
  Alternative: switch `scrolling` with the place. Consequence: a reload on every move.
- A hidden docked HTML demo is parked 45 s, one at a time; a notebook scrolled far away is parked 60 s,
  one at a time; a docked notebook in a hidden tab keeps `sessionTtlSeconds`. These numbers are mine.
- A browser without `moveBefore` reloads a moved frame (single copy kept). Test browser: Chromium 159;
  the app's PySide6-WebEngine 6.12 is Chromium 140 per `docs/spikes/pdfjs-viewer.md` (`moveBefore` needs
  133), but `moveBefore` was not run in the installed app.
- The Marimo tab sizes itself from the panel's scroll area in script (`fillHeight`), so it fills the
  panel whether or not the panel container has a fixed height.
- When a notebook's revision changes while it is docked, the new card starts in the conversation.
- A move that cannot keep the frame (a notebook that never finished) rebuilds it in the new place.
- Move to panel and the Side panel setting apply only where the session's kind has the tab and not on the
  phone (`lessonItems.canMove(panelId, sessionId)`): a Practice session's notebooks stay in the conversation
  and wait for Load notebook. Move back from a tab shown in the main pane first brings the conversation back.
- Every frame a card lets go of for good ends its kernel (a reset, a reload, a revision change, a rewind),
  also one waiting in the parking lot: the lot holds one entry per frame and the item that owns it drops it.
- The Marimo tab lists every notebook the lesson saved, also those above **Load previous messages**, read
  from the saved results of the plugin's own tools (`lessonItems.watchSaved`); opening one runs it in the
  tab without a card, and Move back or closing the tab just ends it. A card that mounts later takes over.
- Move back from a tab starts a notebook that was running or opening at its card, also without `moveBefore`.
- The lesson server's `end-session` endpoint waits up to 3 s for the page's connection to be gone before
  closing; a page still connected keeps its session (the normal reconnect wait ends it later).

**Marimo notebooks in Code sessions ([plan](plans/code-demos.md#marimo-notebooks-as-built)).**

- A generic `ctx.window_open()` was added to the plugin API so the tool adds the browser link only
  when no window is open. Alternative: always include the link. Consequence: core still knows nothing
  about notebooks; a plugin can ask whether a window exists.
- The project server runs `uv run --no-project --python <project>/.venv/bin/python --with
  marimo==<pinned>`, not uv's project mode, so the project, its lock file and `pyproject.toml` are never
  read or written. A `.venv` is looked for only in the project folder itself, not a workspace root.
  Alternative: `uv run --project`. Consequence: a project whose venv lives elsewhere uses the plugin's
  own venv, and the tab says so.
- Each notebook has its own 256-bit token in the link, new for every server run; there are no stable
  links. A page open in an outside browser keeps its revision until refreshed. Alternative: stable
  links with auto-reload. Consequence: after a server restart the agent calls the tool again.
- The project server is the lesson server's code with a `project` entry (`project_app.py`) and
  `private_api.py` split out of `app.py`; it has no bridge, theme or widget patches.
- At most 50 notebooks per session, and only the newest copy of each file is kept.
- A server may take up to 120 s to start, so the tool can take about 180 s. `includeCode` and
  `sessionTtlSeconds` are read when a server starts only.
- The server's working directory is the project folder; whether a notebook's own relative paths work
  is marimo's behavior and was not verified. uv's own configuration is not disabled (mirrors work).
- `keep_alive` is held only while a page is open or a check or open is in flight, so an unused
  server ends with an idle backend (1 minute), not 15 minutes later. Alternative: hold it for the
  server's 15 idle minutes. Consequence: a notebook link returned with no window open must be opened
  within about a minute unless Verstehen is kept running. Force-stopping a server marks the runtime's descendants uncertain: its data stays locked
  until the next start.
- The tab reuses the lesson consent card and **Open Settings** for **Trust local Python execution**.
- With no usable venv or no uv, the plugin's own venv is bootstrapped (`Runtime.ensure_environment`)
  without starting the lesson server.
- `app/vite.config.ts` lets Vite serve `backend/src` (`server.fs.allow`) so Vitest can import plugin
  assets.
- **Accepted limit: notebooks of one project share the files they generate.** Two notebooks of the
  same project (and the user's own shell) can read and overwrite each other's files, because they run as
  the same user in the same folder. Alternative: a private working directory per notebook, which would
  break notebooks that read the project's own files. Consequence: none beyond what any script in the
  project can already do; the links are loopback-only and unguessable.
- **A notebook's server may be stopped under an open tab.** Adopting staged packages in the plugin's
  own environment stops the servers that run in it (they would lose the environment they run from),
  and the tab then offers **Start again**; it never restarts a server by itself. Alternative: keep the
  old environment until the servers stop. Consequence: an open notebook of such a project closes once.
- **A newer revision closes the old page's connection (code 1012) and its sessions** instead of keeping
  it half working; the page reconnects to the new revision. Whether the page then reloads cleanly is
  marimo's behavior and was not checked in a browser. The same revision published again changes nothing.
- **"Open in browser" asks for the link each time** (and starts the server if needed) instead of
  keeping the link from the frame, and the tab says when the desktop shell refused. A plain browser that blocks the pop-up cannot be detected.
- **Accepted limit: a full disk.** If the plugin's disk fills between serving a reloaded notebook and
  saving its index, the page shows the new version while the tab still lists the old one.
- **Desktop link policy:** one more exact shape is opened in the system browser,
  `http://127.0.0.2:<port>/n/<64 hex>/`; core does not know what serves it
  ([plugin authoring](plugin-authoring.md#embedding-a-local-web-app)).

**Compact mode ([plan](plans/compact-mode.md)).** <a id="compact-mode-plan"></a>

- The top-left corner belongs to the top edge: the top row of the window reveals the bars, and the
  left edge starts below it, so a pointer flung into the corner never opens both. Alternative: the
  corner opens the sidebar, or both. Consequence: reaching the sidebar needs the pointer a few
  pixels lower on the left edge.
- The top edge ignores a pointer over the floating sidebar, so the sidebar's own top never opens the
  bars under it. Alternative: let it. Consequence: the bars are reachable at the top edge only
  where the sidebar is not (right of 16 rem).
- One shared `HidingEdge` class serves both edges and one `EdgeWatch` component serves each edge
  region (edge coordinates, the frame strip), and the old `TopBar` singleton and `autoHide` are
  gone. The `localStorage` key keeps its old name `verstehen-top-bar-auto-hide` so a device that
  hid the top bar starts in compact mode. Alternative: a new key with the old one read as a
  fallback. Consequence: the key's name no longer says what it holds.
- The sidebar hides and shows with a slide of 150 ms like the bars (not instant, unlike the pinned
  sidebar); a revealed floating sidebar has a shadow and sits at `z-40`, under dialogs and menus.
  Alternative: instant. Consequence: none for terminals, the slide moves no layout.
- Any open dialog, menu or popover holds the revealed sidebar, not only ones the sidebar opened, so
  Settings (opened from the sidebar's footer) holds it while it is open; it hides about 250 ms after
  the dialog closes. Alternative: track which control launched each overlay. Consequence: a dialog
  opened by something else while the sidebar is revealed keeps it revealed until it closes.
- A drag in the sidebar holds it from `dragstart` until `dragend`; as a native drag sends no
  pointer events, the next pointer move also ends the hold if the end event was lost (a dropped row
  re-rendered away).
- A click outside the sidebar ends a `Ctrl+B` opening unless a dialog or menu is open, and
  `Escape` hides the sidebar while nothing else is open, before the page acts on it (it does not also
  ask to abort a turn). A terminal and an open menu keep their `Escape`, and a sidebar field's `Escape` only leaves the
  field. Closing it moves focus out of it so focus does not keep it open.
  In compact mode the sidebar's trigger no longer moves keyboard focus to the first trigger.
  Both triggers (bar and sidebar) show in compact mode, whatever the saved sidebar state.
- While a question is open, `Tab` from the page goes to its answers first, as in LearnHarness and
  outside compact mode, so a hidden sidebar is then reached with `Ctrl+B`.
- `Ctrl+B` is ignored while a rich-text editor (`contenteditable`) has focus, in compact mode or
  not. In a terminal it already never reached the window (the pane stops its keydown events), so
  the new guard there only makes that explicit. Inputs and text areas still toggle the sidebar.
- The pin button's label is now "Pin sidebar and top bar" (test id `top-bar-pin` kept).

**Custom endpoints ([plan](plans/custom-endpoints.md)).**

- **The edit form can remove a saved key at the same address.** Alternative: require
  removing and re-adding the account to go keyless. Consequence: switching to keyless
  keeps existing picks and corrections if discovery or its typed-ID fallback succeeds.
- **Model ordering ignores advertised image support.** Alternative: order reported image
  support first, as LearnHarness does. Consequence: every model uses the same ordering
  and remains selectable for Vision.
- **Custom Chat Completions sends no OpenAI organization or project headers and shares no HTTP cookies.**
  Alternative: inherit the SDK's OpenAI environment defaults and browser-style cookie behavior.
  Consequence: endpoint requests use that endpoint's address and configured bearer only.

- **Use a persisted reasoning identity that changes with the address.** Alternative: use the
  stable account id for reasoning as well as model picks. Consequence: saved picks survive an
  address change, and saved thinking stays with the previous destination.
- **Cap the retained compaction tail at half the usable context budget.** Alternative: keep
  LearnHarness’s fixed 20,000-token tail. Consequence: small models can cut history early,
  while unknown contexts and budgets of 40,000 or more keep the previous tail.
- **Disable HTTP environment settings for custom endpoints.** Alternative: inherit the
  system proxy and certificate environment. Consequence: custom endpoints use direct HTTP
  connections and cannot be reached through a system HTTP proxy.

- **A model list without any context size is completed from the Codex-format list**
  (`/models?client_version=1`), which CLIProxyAPI answers with sizes. Alternative: LearnHarness's
  single request, leaving every proxy model at 8,192. Consequence: servers that report no sizes get
  one extra request on save, and its failure is ignored.
- **A thinking switch that matches reported support clears the thinking correction.**
  Alternative: always pin the switch's value. Consequence: after a later discovery, a model
  follows its new reported support unless the learner has corrected it to the opposite value.

**Terminal images.**

- Keep `allowTransparency` off on Code terminals (standard `z >= 0` SIXEL, IIP, and Kitty images
  render in both DOM and GPU modes; alpha Kitty `z < 0` behind-text placements require DOM mode).
  Alternative: enable `allowTransparency: true`. Consequence: enabling it disables WebGL's opaque
  canvas fast path and subpixel glyph rasterization for all text.
- Leave upstream `@xterm/addon-image`'s Kitty source payload cache unpatched (it keeps source
  `Blob`s up to 32 MiB each separately from the 128 MB rendered bitmap cap for both undisplayed and
  placed images: its 256-entry threshold evicts only undisplayed entries down to 128, while placed
  payloads stay until their rendered bitmap is evicted, deleted, reset on reconnect via `\x18\x1bc`
  + `ImageAddon.reset()`, or disposed on close/eviction). Alternative: monkey-patch private addon
  internals or shrink `kittySizeLimit` below 4K uncompressed frames. Consequence: heavy Kitty
  uploads within one live connection are not strictly bounded by the 128 MB rendered cap when
  entries have placements.
- Leave upstream `@xterm/addon-image`'s async SIXEL WASM initialization (`DecoderAsync` inside
  private `SixelHandler`) unpatched because the addon exposes no public readiness API. Alternative:
  monkey-patch private `_handlers`/`_dec` fields. Consequence: a cold-start SIXEL replay before
  WASM finishes initializing on a cached-settings pane can drop the first SIXEL image.

**Agent session context and tools ([plan](plans/agent-session-tools.md)).**

- **Redact `local_only` Code tool results in `_log_upsert` and `EntriesStore`.** When Chat calls
  `read_session` on a Code session or `grep_sessions` returns any Code hit, the result carries
  `metadata={"local_only": True}` and leaves the laptop as a placeholder in incremental sync,
  initial snapshots, and synced conflict forks while local `entries` keep the full text.
  Alternative: redact inside `_snapshot_rows`, which would overwrite local conflict forks with the
  placeholder. Consequence: Chat's own prose replies or compaction summaries that quote Code text
  still sync.
- **Keep embedded Code prose in `code_agent_messages` (`0037_code_agent_messages.sql`).** Separate
  from `external_code_messages` so embedded turns stay independent of external activation state
  while sharing the same pause check inside the insert transaction and cascading on delete.
  Alternative: merge into `external_code_messages`. Consequence: existing embedded conversations
  backfill on their next finished turn; deleting a transcript before then still loses its text.
- **Forward `X-Verstehen-Cwd` as raw bytes on `mcp` requests only.** Supports non-ASCII paths and
  lets `get_current_session()` and `list_attached_files()` work without arguments in external CLI
  agents. Alternative: require an explicit `cwd` parameter on every call.
- **Broad `grep_sessions` blanks paused conversations and counts unreadable Code conversations in
  `coverage.skipped`.** Healthy conversations in the same session still return hits, and `item_index`
  stays aligned with `read_session` offsets. Alternative: pass `embedded_fallback=False`, which
  would omit unpaused embedded conversations or misalign offsets.
- **Update `shared/30-learner-files.md` and `practice/00-base.md` to mention `list_attached_files`.**
  Keeps Teaching, Practice, and Chat aware of attached session/folder files after prompt injection
  was removed (updates `approved-prompt-hashes.json` and `teacher-composition.sha256`).

**Terminal look.**

- Stored lines stop at 50,000: the page needs about 12 bytes per character cell, so 50,000 full
  lines at 200 columns take about 120 MB per terminal. Alternative: a higher cap or none.
  Consequence: longer output needs a file or a pager.
- The background is a color the learner picks, not "match the app": in the light app theme a dark
  scheme's text would be unreadable on white. Alternative: follow the app theme. Consequence: it
  does not change with the app theme.
- Chat cannot propose the stored lines, like GPU rendering. Alternative: add it to the proposal.
  Consequence: the learner changes it in Settings.

**Top bar and PDF Copy ([plan](plans/top-bar-and-pdf-copy.md)).** Its hide setting became
[compact mode](#compact-mode-plan), which also hides the sidebar.

- The slim bar and compact mode apply only to the desktop tier with a fine pointer, so touch laptops
  keep the 48 px bar (its buttons are touch-sized) and cannot enable hiding (it needs hover).
  Alternative: slim and hide on every desktop-tier window. Consequence: a touch-first desktop
  window never gets the setting.
- The pin button shows only in compact mode, and turns it off; Settings turns it on. It is also hidden when the main bar is narrower than 24 rem (a wide right panel over a
  Code session), where it overlapped the Code controls. The Settings switch always works.
  Alternative: always show it. Consequence: a very narrow main area cannot be unpinned from the bar.
- A revealed main bar floats below the notices (Reconnecting, plugin failure), never over them
  (its slide is clipped to its own height, below the notices), and nothing in the layout moves on
  reveal or hide. The right panel has no notices, so its bar
  shows at the very top. Alternative: cover the notice, or push it down, which resizes the content.
- The top edge (and, in compact mode, the left edge) is found from pointer coordinates (within 3 px of the window's top, over a bar's
  width) instead of an element, so no click or drag meant for a terminal, a PDF or the panel
  separator is swallowed. It never reveals while a button is held. A frame under the pointer
  (an inline demo, a plugin view) gets the moves instead of the page, so the frame last entered is
  remembered wherever it starts, and while its top is at the window's top a 3 px host-owned strip
  over it reveals the bar (it covers the frame's top 3 px meanwhile). The strip is recomputed when a
  pane scrolls or the frame or its parent resizes, so a frame scrolled up under a still pointer
  gets it too. No script is injected into frames. An inline demo needs this: its `<dialog>` is
  static in the transcript and only modal when zoomed.
- The content area and each right-panel tab are their own stacking contexts below the bar, so a
  full-width overlay such as the graph's Chains view (`z-40`) cannot cover it. Dialogs and menus
  that portal to the page stay above; the plugin context menu is mounted under `document.body`, and
  the text-selection toolbar now is too (bits-ui `Portal`), so neither is trapped under the bar.
  Alternative: no stacking context and a bar above `z-40` but below `z-50`.
- The text-selection toolbar hides when its selection's pane becomes hidden or inert (Side chat
  taking a phone screen with Ctrl+J, a tool moved into the main pane), and a selection made in
  such a pane offers nothing.
- A failed session rename in the bar floats its reason under the field in a portaled popover, so
  neither the 36 px clip box nor a narrow bar can cut it off; the sidebar still shows it inline.
  Ending the edit clears it. Bar buttons are 28 px (`size-7`, plugin
  actions and the session tools too) so their 3 px focus rings fit the 36 px bar.
- Keyboard focus holds the bar open only for focus a keyboard or a text field gave; the focus a
  mouse click leaves on a button does not. An open menu, a field being edited and an alert in the
  bar also hold it. Alternative: any focus holds. Consequence: after clicking a bar button the bar
  hides once the pointer leaves instead of staying until focus moves.
- Turning compact mode on hides the bars and the sidebar at once.
  Focus that a mouse click or a script gives a control in a bar neither reveals nor holds it.
- Copy hands the clipboard a promise of the PNG inside the click (`ClipboardItem` with a promise),
  so no early write is needed. If the area changes while it renders, the write is refused and
  nothing is copied. Alternative: render first, then write. Consequence: browsers that need the
  gesture to be fresh would refuse a slow crop.
- Copy shows **Copied** for 2 s on the button; the rectangle stays. A crop that cannot render shows
  the Ask message, a write the browser refuses (`NotAllowedError`) says the browser or system did
  not allow copying, and any other failure shows "The picture could not be copied. Try again."

**Local agents ([plan](plans/external-agents.md)).** Native integrations use a narrower MCP
tool list so an inactive native chat cannot submit itself through the generic import tool.
For generic clients a reused conversation id with a different project or conflicting message
fails the import instead of silently merging histories. A new native conversation can activate
before its transcript exists. Capture starts once the file is available, so a client that never
persists a transcript cannot supply historical prose. Codex uses its native `$verstehen` skill
syntax and requires the learner to trust the hooks. Other clients use `/verstehen`.

- The idle timeout is 1 minute (`VERSTEHEN_IDLE_MINUTES`, read at backend start); staying longer
  is the visible **Keep running in the background** switch. Alternative: 15 minutes, silently.
  Consequence: demo and notebook links nobody has open die after about a minute with it off.
  Closing the last window ends embedded terminals, including pending launches. Other work continues. Window-only actions such as
  demo checks need the desktop open.
- Reconnect to a shared backend and prefer the existing local port to preserve browser storage.
  A new build keeps the old backend while another window or unfinished work still needs it.
  The first attaching window supplies its environment for later provider and terminal launches.
- Open the matched source message with one neighboring message on each side. This keeps
  unrelated conversation text out of the graph dialog. Generic clients must use unique
  conversation ids. Their prose and identifiers remain local, with opaque references in the graph.

**Demos from Code agents ([plan](plans/code-demos.md), step 1).** Choices made where the plan was
silent, each with the alternative:

- The link page is complete and finishes loading. Its own script polls `GET /demos/{token}/status`
  every 10 seconds, which keeps an idle backend alive without a held connection; the demo's own
  frame has `connect-src https:` only and cannot reach it. A held request needed shutdown handling and
  a connection per open page, and one never-ending response kept the tab's spinner running.
- The served copy has a `revision` column (in migration 0039) that the page compares on
  every poll. Comparing `updated_at` or the state missed a copy that passed and was followed by a failing
  draft between two polls, and reloaded when the same content passed its check.
- The desktop page's CSP carries a `media-src` equal to the demo policy's (plus `'self'`), because a
  demo's frame inherits the page's policy; a test fails if the page policy is stricter than the demo
  policy.
- The link route is `GET /demos/{token}`, outside `/api`. Everything it refuses (unknown token,
  non-loopback `Host`, server mode, no Code token) is the same plain 404.
- Limits: 2 MiB per demo, 120 characters per title and 50 demos per session. The 51st is refused
  until a title is reused.
- Any error from the check engine, including no runner at all, saves the demo as unchecked. The
  backend retries the waiting demos when it starts, when a window attaches, when settings are saved
  and when the Chromium download finishes (not when the learner opens the session).
- The check runs the demo in the same sandboxed frame and policy as the tab and link. Lesson demos
  keep their top-level check (roadmap gap).
- **External agents may name any project.** An external agent's `cwd` can create or reach any
  project's Code session: one local-backend token serves them, and they can already read every
  session. The consequence is that a misbehaving external agent can put a demo (or a Code session) in a
  project it was not started in. No per-project authorization is added.
- A rejected draft is stored beside the last working copy, so `before` and `after` edit the newest text.
- The link is only returned for an unchecked demo.
- On a phone the Demos tab only gets the dot and never opens by itself.

**New demo notice ([plan](plans/code-demos.md)).** Choices made where the request was silent, each
with the alternative:

- **The notification names the demo.** `code-demos-changed` carries an optional `demo` (`id`, `title`),
  set only when the demo passed its check, so a failed demo cannot reach a message by construction.
  Alternative: refetch the list on every notification and guess which demo is new. Consequence: a
  window that was closed or disconnected at the time never hears of it, which is the wanted "no replay".
- **On screen means a live Demos controller.** A session counts as on screen while its
  `CodeDemosController` exists. In the moment between opening a session and its record loading, an
  arrival still shows a message, which the controller removes when it starts.
- **One message per session.** The latest wins whatever its tab and replaces its predecessor (and
  restarts its 8 seconds), as the plan says; the dots stay per tab. Alternative: one per session and
  tab. At most three show, newest first.
- **One flag for row and tab.** The row dot is `DemoNotices.unseen`, the tab's own flag. That flag is
  also set when a demo fails while the panel is hidden, so a session the learner left in that state
  keeps a dot on its row, though a failure that happened off screen shows nothing. Alternative: a
  second flag for arrivals only, which would let row and tab disagree.
- **Placement.** The message is fixed at the top right, 3.5 rem below the top of the window (below the
  36 px and 48 px bars, also when they float in), under dialogs and level with the floating sidebar.
  Alternative: bottom corners, which sit over the composer and the question dock, or an in-layout notice,
  which resizes terminals. A modal dialog makes it inert while open, and its 8 seconds keep counting.
- **The row dot is a small primary-coloured dot** (no ring) named "New demo", before the spinner or the
  amber waiting mark, so both can show together.
- **An unanswered Open is dropped** when navigation ends on another session than the one it named.
- **Phone tier.** A desktop client narrowed to the phone tier shows the message too, and Open uses the
  phone's full-screen Demos tab. Only remote clients get nothing.
- No browser flow was run for this change (the user asked for none); `code-demos-new-demo-notice` is
  written but unverified.

**Cross-device jobs.** SSH setup authorizes mapping management on the existing laptop pairing
instead of replacing its token. A laptop connected with a pairing code can still sync and list
mappings. The phone lists mappings under its existing Connection section. Temporary uploads use
the same 25 MiB limit as learner images. A larger source must already be readable on the backend
or be made available through a mapping.
Before replying to a result synced from the server, a focused laptop waits 0.3 s and pulls again,
so two open devices don't both answer. Alternative: locks between devices. On a very slow
connection a double reply and a lesson copy remain possible. A device keeps a job only while a
lesson links to it, instead of marking deleted jobs and reviving them. A path that exists on the
device wins over a mapping. The same path on both devices then means each device's own file.

**PDF area selection ([plan](plans/pdf-area-selection.md)):**

- **Text selection is off while Select area is on** (wheel scrolling still works). Alternative:
  draw with a modifier key. A touch drag over a page draws instead of scrolling.
- **Ask and Side chat attach the picture first.** A refused picture adds no citation or source line,
  keeps the rectangle and shows why. Alternative: add the citation anyway.
- **Side chat always goes to the current step's thread,** like text selection, even while an older
  thread is open.
- **Code sessions and syllabus pages show Select area wherever the browser can copy a picture,**
  with only **Copy** (plus **Send to Drawing Pad** while it runs).
- **A rectangle with a side under 8 px on screen counts as a click** and clears.
- **Esc in the PDF search box still closes search;** elsewhere in the viewer it clears the
  rectangle, then leaves the mode, then closes search.
- **The action bar hides while any text is selected,** so it never shows beside the text-selection
  bar.

**Coverage refresh after a done block** ([plan](plans/syllabus-continuity.md)):

- **Every successful `mark_syllabus_block_done` refreshes,** also on a block already done; a
  learner's change refreshes only when the status turns to Done. Alternative: the tool refreshes
  only on that transition too. Re-marking can cost one more extraction and check.
- **Saving the whole syllabus or applying a Chat proposal never refreshes,** only the block
  status change and the tool. Alternative: compare statuses on every write.
- **A turn aborted by a rewind starts no refresh,** so discarded teaching is not extracted. The
  block stays done and the next launch that needs it checks it.
- **Only the finished block is reassessed.** New concepts are course evidence, so other blocks
  can then show *Outdated*. Alternative: reassess every outdated block, at more model usage.
- **Saved coverage shows *Outdated* once after this update,** because the numbered prompt is part
  of each block's fingerprint. Alternative: leave the prompt out of the fingerprint.
- **A launch check and a done refresh can assess the finished block at the same time** when the
  next block is started at once. Alternative: share the running check; it costs one extra call.
- **The log names a failed model call's error type only,** because provider messages can repeat
  the prompt. Alternative: log a cleaned message, which says more about the cause.

**Manual Android builds.** Signed APK artifacts expire after one day instead of using the repository
default. This limits how long anyone signed in to GitHub can download a development build from the
public repository. A missed download requires a fresh run.

**[Assessment corrections](plans/adaptive-teaching-policy.md).** The tool identifies the question by
its exact text, with an occurrence number when text repeats. This avoids exposing internal entry ids
in every prompt. The model must repeat the wording faithfully. The saved correction uses the answer
entry id so repeated provider call ids cannot redirect it. The in-process loop removes the grade before
the next model request. Antigravity cannot edit a running conversation, so a successful correction
ends the reply and the next turn starts fresh. This can cost more context than continuing with a
stale grade.

**Practice v2 Core ([plan](plans/practice-v2-core.md)):**

- **Dock action buttons, `voided` replacement, live ledger, progress strip, and `practice_summary`
  recap card** extend LearnHarness's Practice flow with zero SQLite migrations. The static `PRACTICE_V2_ADDENDUM` sits inside Practice instructions right after
  `compose_instructions(...)` (before attached files, folder instructions, and syllabus block).
- **Live practice ledger injected in messages (`next`, `wrap_up`, and post-compaction), not system
  instructions.** Alternative: append the dynamic ledger to `turn_instructions(...)` on every turn.
  Consequence: keeping `instructions` byte-for-byte static preserves Codex and Antigravity
  single-thread reuse and prompt prefix caching, while delivering the authoritative full-session
  ledger at problem selection, wrap-up, and compaction boundaries.
- **`conclude(outcome="voided")` is the single exception to the pause law**, allowing an immediate
  same-turn replacement `problem` call without waiting for `[NEXT PROBLEM]`. Station Practice
  ignores `voided` alongside `dismissed`.
- **Dock actions:** visible **Hint** (draft-preserving: keeps text draft while sending attached
  images/quotes once), **Ask** (requires non-empty text, clears on send), and a `⋯` menu (**Show
  solution**, **Easier**, **Flag bad question**, all clickable with empty or non-empty text).
- **Wrap-up follow-ups** (**Practice again**, **Start remedial Teach**, **Debrief in Chat**)
  inherit the parent Practice session's `folder_id` (now exposed on `SessionSnapshot` /
  `SessionDetail`) and `syllabus_block` link (appending created sessions into `block.session_ids`
  when present), falling back to the top level if the folder was deleted.

**Workspace UX ([walkthrough](plans/workspace-ux.md))**

- The user delegated the interaction design. The new session screen groups the mode and input
  and waits for a session before offering tools. Removing the empty Activity placeholder makes
  room for the working tools. The desktop panel starts at 34% when there is no saved width.
- Each Files or Notes row has one menu, also available on right-click. This costs a click for a
  mouse user copying a path or creating a folder, and leaves room to identify the target first.
  Below 560 px, opening a document gives it the whole panel width. Browse brings the tree back
  without changing the saved wide layout. PDF zoom, fit and inversion share a popover.
- One shared density with larger buttons, a quieter sidebar and less saturated status colours
  keeps both themes consistent without another setting. Choosing a wrong answer still has a
  visible label and icon. The learning loop, model permissions and stored session data are unchanged.

**Folder Syllabus ([plan](plans/folder-syllabus.md)):**

- **Built into Verstehen and attached to sidebar folders** (`folder_syllabi` table, migration
  `0030_folder_syllabi.sql`, synced across paired devices). LearnHarness has no built-in syllabus
  feature (community plugins Roadmap and ExamHarness use separate views). Consequence: paired
  servers must update before sync resumes; syllabi share each folder's existing files, instructions,
  and graph filter.
- **Proposal cards detect staleness by structural fingerprint**: `propose_syllabus` hashes the
  folder's current syllabus structure and returns a `stale` outcome if it changed before Apply,
  instead of silently overwriting newer blocks.
- **No exam mode, marking engine, exam generator, or mastery/recency/retention math.** Teaching and
  Practice sessions launched from a block receive the block brief and only `mark_syllabus_block_done`
  (no note-appending tool); unlinking a session revokes its brief and completion permission.
- **Optional `teaching_style` (`first_principles` default, or `problem_first`)** on `FolderSyllabus`
  switches linked Teaching sessions' Prober and Teacher prompts to top-down exam-prep fragments
  (`prober/problem-first/10-probe-doctrine.md`, `teacher/problem-first/05-method.md`,
  `teacher/problem-first/10-planning.md`, `teacher/problem-first/20-teaching.md`) without changing
  Practice, unlinked sessions, or default first-principles composition. LearnHarness has no
  per-syllabus teaching style toggle.

**[Syllabus continuity](plans/syllabus-continuity.md)**

- Use existing evidence and the 64-concept limit. Include the current block and direct
  prerequisites, coverage reasons and references to prior sessions. The tutor interprets
  evidence without assigning new learner ratings.
- Assess missing or outdated coverage when starting a new block or using **Learn this**.
  Use the Cheap slot (`syllabusCoverage`). Limit automatic checks to the block and its direct
  prerequisites. Compare assessment
  inputs per block so unrelated graph edits leave results valid. Manual checks cover
  the course. Failure warns and allows study to continue.
- **User decision (2026-12-28):** coverage also refreshes after a block is done, once the
  remaining concepts of its lessons are extracted.
- **Learn this** preserves the original objective across edits and cannot complete a
  whole block. Only whole-block Teaching and Practice retain that tool.
- **Implementation choice for review.** Use the existing `not_started` status to identify
  a new block. Checking every new session would also spend model usage on repeat visits.
  Resetting the status makes a block eligible again if coverage is missing or outdated.
- **Provider consent.** Automatic checks respect background-use permission. Treating every
  launch as explicit permission would bypass the Cheap provider switch. Learners can still
  request a manual check when automatic use is off.
- **Shared course evidence.** Include concepts from the course folder even when no block
  links them. Restricting checks to explicit links would miss relevant earlier work. A new
  concept in the same course can therefore invalidate multiple assessments.

**Permanent rewind ([plan](plans/revert-chat-answers.md)):**

- **A rewind syncs as one change that lists the deleted ids** (entity `rewind`, table
  `session_rewinds`). Alternative: one delete per entry, side thread and job. Those could be split
  over two pages or batches and leave a half-deleted lesson on the other device. Consequence:
  migration 0029, so a paired server must be updated before sync resumes; the row is also the
  receipt that makes a repeated confirmation safe. It keeps ids only, never the deleted content.
- **Offline work that a rewind would delete on the other device moves to
  `<Title> (Conflict copy)`**, with the history as it was there; the original is rewound.
  Alternative: the newer entries win and cancel the rewind. Consequence: nothing unseen is lost,
  but the copy holds the reverted text again and must be deleted by hand. Concurrent replacements
  of the same main message use the existing Laptop copy. Side replacements use a Conflict copy.
- **After a lesson rewind the session waits for the learner**: finished jobs, an owed handoff and
  automatic `continue` start no turn until the learner sends something. Alternative: resume at
  once. A job result may arrive one turn later. Only explicitly requested extraction calls a model.
- **A running reply ends before the chosen extraction**, so its text is extracted too. Consequence:
  if the extraction then fails, nothing is deleted, but that reply stays stopped and the new list
  must be confirmed. The dialog cannot be cancelled while it extracts.
- **Allow five minutes for extraction during rewind.** Waiting indefinitely could leave the
  confirmation dialog blocked. On timeout, keep the conversation and any completed batches,
  cancel only the extraction launched by this request and offer another attempt.
- **Push the laptop's last observed server sequence with each batch.** Accepting writes
  against unseen changes could leave devices with different histories. Affected sessions
  wait for another pull. Pull also acknowledges writes whose push response was lost.
- **Keep work changed after confirmation.** A lost reply can let the learner edit a draft before
  the rewind reaches the screen. Replacing it then would discard work the learner never agreed
  to lose. In that case the restored input comes first and the changed draft follows. Sending
  stays disabled if the combined draft exceeds the image limit.
- **`continue` has no Revert of its own.** It is sent automatically and saves nothing, so reverting
  the answer before it covers it.
- **A discarded practice problem now leaves a "Problem discarded" line**, the place its Revert
  lives. LH shows nothing there.

**LearnHarness v0.9.0 polish ([plan](plans/lh-090-polish.md)):**

- **Ask and Side chat quote the selection as Markdown** (headings, emphasis, lists, quotes, links,
  formulas, code fences, and whole tables and diagrams). LH quotes plain projected text there, with
  formulas, tables and diagrams as source, and gives rebuilt Markdown only to plugin selection
  actions. Consequence: quotes keep their structure; Markdown file previews quote the same way.
- **Selection Markdown keeps link destinations and leaves literal prose unescaped.** Alternative:
  LH's label-only links and escaped prose (`a\*b`). Consequence: the tutor sees where a link
  pointed, and plain prose quotes read exactly as before.
- **`Ctrl+C` on rendered Markdown copies reconstructed Markdown** (`text/plain`: plain code without
  fences when the selection stays inside one `<pre>`, cell Markdown inside one table cell, and full
  reconstructed Markdown otherwise), across every `.markdown` surface (main transcript, side chat,
  Markdown file previews, question/practice cards, plugin Markdown, and the Notes AI preview). LH
  does not intercept browser `copy`. Consequence: copying prose, math, tables, or diagrams pastes
  clean Markdown instead of rendered text or broken KaTeX HTML.

**Codex app-server ([plan](plans/codex-app-server.md)):**

- **Include tool-result text in thread-matching fingerprints** alongside call ID and binary
  success/non-success. Alternative: compare call ID and success only. Consequence: when a turn
  continues past a posed question (`"question posed"` later replayed as `"interrupted"`), Codex
  reseeds instead of reusing stale context; ordinary turns still reuse their thread.
- **Delete the old `trim_chatgpt_images_to_budget` aliases in `chatgpt/client.py`** and import the
  shared 30 MiB trimmer directly from `providers/images.py`. Alternative: keep compatibility
  aliases. Consequence: one shared pattern everywhere (`AGENTS.md`).
- **Accept one leftover idle ephemeral thread if Stop lands mid-`thread/start`.** Alternative:
  track and asynchronously reap late `thread/start` responses. Consequence: simpler cancel path; the
  ephemeral thread holds negligible memory and exits when the Codex process stops.
- **Detect signed-in state by checking `<data dir>/codex/auth.json` existence** (never reading it)
  and launch Codex with `cli_auth_credentials_store="file"`. Alternative: start `codex app-server`
  and call `account/read` on discovery. Consequence: Codex never spawns for a signed-out user; a
  server-revoked login surfaces on the failed turn rather than automatically flipping the account to
  `needs_sign_in` until sign-out or re-sign-in.
- **Before the first model listing, a signed-in Codex account shows `untested` with no warning**,
  then `ready`; a newer-than-tested binary stays `untested` with its warning. Alternative: probe
  `codex` at startup. Consequence: matches Antigravity and keeps app startup fast.
- **Listing models stops Codex again when nothing uses it** (user's choice, 2026-12-27).
  Alternative: never start Codex for the app-launch refresh. Consequence: the model list stays current
  without an idle process of about 130 MB; the first Codex message starts Codex again.
- **Sign-out deletes `<data dir>/codex/auth.json` even if `codex` cannot run or refuses logout.**
  Alternative: fail sign-out when `account/logout` errors. Consequence: a broken CLI never traps a
  saved login in Verstehen.
- **Pending device-code sign-ins bind to the Codex process that started them and expire after 15
  minutes.** Alternative: restart sign-in silently on process exit. Consequence: a crash fails the
  pending sign-in with "Start again" instead of stranding a stale code.
- **A Codex version change always retires the running process for new work** (letting active threads
  drain). Alternative: restart only if the model list changed. Consequence: upgrades take effect
  cleanly even when the model names match.
- **Stats bar shows the "Manage ChatGPT usage" link for Codex sessions too.** Alternative: omit the
  link on Codex. Consequence: convenient link to the underlying ChatGPT plan without adding
  plan-limits UI.

**Inline Notes AI ([plan](plans/notes-ai-edit.md)):**

- **Add finished note edits to the session totals explicitly.** The totals only count roles listed
  as turns, so `noteEdit` needed its own step to be counted. Alternative: leave it out of the totals.
  Consequence: the popover's run counts include note edits that its Turns list does not show;
  stopped edits are left out, like stopped turns.
- **Grow a selection that crosses blocks to whole blocks**, or to the whole table when it crosses
  cells. Alternative: replace exactly the selected characters. Consequence: Accept can rewrite
  slightly more than was highlighted, but never leaves broken lists or tables.
- **Fit the reply to where it lands:** list items join a list of the same type, and a reply inside a
  table cell becomes one line. Alternative: insert the Markdown as it is. Consequence: a multi-block
  reply loses its line breaks inside a cell.
- **Refuse Accept when the note changed after the edit was opened.** Alternative: map the range
  through the changes. Consequence: the learner asks again, and typed text is never overwritten.
- **A stopped reply can be accepted; a failed or length-cut one restores the previous result.**
  Alternative: treat all three alike. Consequence: only a deliberate stop leaves partial text to use.
- **One AI popover at a time, at the bottom of the panel.** Opening AI again replaces it, and opening
  Symbol closes it. Alternative: anchor it beside the selection. Consequence: it fits narrow panels,
  but an unaccepted result is lost.
- **Limits:** 4,000 characters of instruction, 50,000 selected, 12,000 of context on each side, and
  20 refinements. Alternative: only the model's context limit. Consequence: in a long note the model
  does not see distant sections.

**Desktop Notes ([plan](plans/markdown-notes.md))**

- Remember up to 12 tabs per session, matching Files. Use local SQLite so they survive a
  restart. Paired devices need matching schema versions even though the tabs stay local.
- Limit the visual editor to UTF-8 `.md` and `.markdown` files up to 2 MiB to keep editing
  responsive. Selecting an existing file in New opens it without truncating it.
- Put pasted images in a sibling `<note>.assets` directory so Markdown links stay portable.
  Move that directory with the note when moving files outside the app.
- Use the path relative to home (or the filesystem root elsewhere) as the extraction source.
  This distinguishes same-named notes in different folders and includes the folder names in
  the graph and extraction prompt. A filename alone would combine unrelated notes.
- The math symbol picker inserts after a selected text range or formula instead of replacing
  it, so nothing typed is lost; Ctrl+Z still undoes the insertion. In a code or math block it
  inserts the raw command, and its Ctrl+Shift+M replaces CodeMirror's lint panel shortcut there.
- Keep the personal **My notes** folder at `<data dir>/notes` unless the learner picks another,
  stored only on this computer (`notes_dir`, never synced). **Move existing notes** moves the entire
  folder, including unrelated files, to preserve relative links. Confirmation shows both paths
  and warns that the original folder will be removed and references to it may break. Open note
  paths change before originals are removed. **Use existing folder** moves nothing. Folders
  holding home or app data are refused. Personal notes grant no additional tutor or viewer access.

**Frontend ([plan](plans/simplification.md#5-frontend))**

- Let responsive CSS size the question card. LearnHarness at `069a6a11` measures copies of the
  question and options at multiple widths to find the shortest layout. The same question can
  wrap or switch columns at a different width in Verstehen. Long code lines in short questions
  scroll inside their block. Resizing keeps a visible paragraph or option in view, but the
  exact character may move. Answer order, scoring and stored answers stay the same.
- Keep the measured height limit for question and practice docks. A fixed viewport fraction
  can hide the editor in a short window when the draft, notices or model controls grow.
  On narrow cards the model label shortens so the submit button fits.

**Graph and teaching ([plan](plans/simplification.md))**

- For PDF notes, use PyMuPDF text spans and first-word positions for indented lists. The old
  per-character reader recovered some spaces around symbols that spans omit. In a comparison
  of 867 pages, four had spacing differences. LearnHarness uses pdfjs and its own layout rules.

**Files and workers ([plan](plans/simplification.md))**

- Use resolved paths and a final no-follow file open. This removes the per-directory descriptor
  chain. It assumes another local process does not deliberately swap a parent directory for a
  symlink between the check and open. Protected locations and ordinary symlink checks remain.
- Read the font inventory once per request. A process-wide cache would hide newly installed
  fonts until restart.

**Sessions and providers ([plan](plans/simplification.md)):**

- Keep the 24-hour upload pin. File age alone can discard an older image that someone has just
  attached again to an unsent draft. Uploading the same bytes renews the pin.
- Continue shutting down services if one close fails. The previous sequence could leave later
  services running. The application still reports the failure after cleanup.
- Keep shared account fetches and catalog generations. A lock alone would either serialize
  independent refreshes or let an old response restore a removed account.
- Preserve the Claude quota distinctions. A generic API failure would hide whether a request
  exhausted a subscription window or reported paid credit use.
- Recheck input after compaction. Another writer can change the transcript during preparation,
  so computing retry omissions only once could apply a retry to the wrong response.
  Reuse prepared input only while the database is unchanged. Check live steering every time.
- Keep explicit FastAPI dependencies. A factory accepting state attribute names would need a
  separate type declaration for every service and introduce a string lookup for each dependency.
- Keep the Chat status adapters. They project account and catalog data to the smaller set of
  fields used by the tutor. Passing whole services would move the conversion into teaching code.

**Sync simplification ([plan](plans/simplification.md)):**

- Use normal metadata sync for the original lesson after a conflict instead of restoring an old
  snapshot. A laptop rename or model change can now reach both copies; neither timeline is lost.
- Keep the install lock, deployment checks and migration guard rather than treating any healthy
  HTTP response as the new service. An interrupted update can still require manual recovery, but
  another install cannot overwrite the only backup. A standalone `uv` update is best effort.
- Keep rollback on failed prompt saves and distinguish unreadable folders from deletions. Writing
  files only after advancing the sync cursor could lose a remote edit on disk failure. Shared
  atomic writes and a single snapshot path remove duplication without that risk.
- Keep device revocation tied to outstanding pairing codes. Dropping issuer tracking would let
  a code from a revoked device pair another device for up to five minutes.
- Keep pending Code session cleanup on cancellation. Dropping it could leave terminals running
  after a remote deletion. Pulls now commit the cursor and deferred queue together without callbacks.

**Lesson quotes ([plan](plans/lesson-quotes.md)):**

- **A quote reads `[Quoted from an earlier tutor message]` then the passage in quotation marks**,
  like a file quote. Alternative: the passage without marks. Consequence: the model sees one
  format for both kinds; changing it is a one-line edit in `format_references`.
- **The two reference kinds are told apart by required fields only**, and neither forbids extra
  keys. Alternative: `extra="forbid"` on both or a `kind` field. Consequence: saved data stays
  valid with no migration; an entry carrying both a file's and a lesson's fields would parse as a
  file reference.
- **The lesson toolbar shows for any tutor text, with **Side chat** disabled ("No side chat for
  this message") when the message has no segment.** Before, such a selection showed no toolbar.
  Alternative: hide the toolbar. Consequence: **Ask** works on every tutor message.
- **Dock quotes are forgotten when their question or problem is no longer open** (answered,
  dismissed, or gone after a refresh) and, for a problem, when its thinking is accepted.
  Alternative: keep them until the problem ends. Consequence: a refused or failed submit keeps them,
  a second thinking message starts empty.
- **In the model's answer JSON the quotes are one string, `quotes`, after the other fields**, and
  dismissed answers send none. Alternative: an array of quote strings. Consequence: one string is
  easiest for the model to read and keeps older output byte-identical.
- **Question, problem, Why explanation, and explain reference-answer text are quotable, not answer
  options or the learner's own answer.** Alternative: the whole card. Consequence: options stay
  plain click targets, tutor explanations can be quoted into Ask / Side chat, and the learner's own
  answer is never quoted as the tutor's.
- **A selection spilling past tutor text is clipped to it**, as in LH; one ending in another tutor
  message still offers nothing. Alternative: require both ends inside. Consequence: triple-clicking
  a question works.
- **Two identical quotes count as one only when both entry and text match**; a file quote and a
  tutor quote never match.

- **Code terminal idle eviction timeout set to 10 minutes (`IDLE_XTERM_TIMEOUT_MS`):** unmounted
  Code sessions' frontend xterms and sockets are disposed after 10 minutes hidden (while keeping
  their layout and backend PTYs, so returning replays scrollback losslessly). Alternative: a shorter
  (e.g. 2–5 min) or longer (e.g. 30 min) timeout, or a user setting. Consequence: hidden terminals
  stop holding xterm scrollback buffers after 10 minutes away, at the cost of a brief scrollback
  replay when returning after a longer break; trivial to adjust in one constant.

- **Demo profiles remain isolated, with no HTTP cache:** sharing one profile would require routing
  each document and attributing intercepted failures to the right concurrent check. Separate
  profiles preserve that isolation and release their resources when each check ends.

**Station Practice ([plan](plans/station-practice.md)):**

- **The opening message is sent automatically.** The plugin's default waits for the learner to
  type. Consequence: clicking Practice spends a model turn. Follows our Chat launch card.
- **Resume uses only the saved link.** The plugin also guesses from overlapping ideas.
  Consequence: practice started elsewhere counts toward solved but is not offered by Resume.
- **A station without ideas is always upcoming**, even when it was taught but not yet extracted.
- **The lesson list shows titles only.** The plugin shows counts per plan, which would read every
  lesson's transcript each time the page opens.
- **`n of m stations practiced` counts completed stations** (every idea solved at least once).
  Alternative: count stations with any attempt. Consequence: a half-practiced station is not yet
  counted.
- **Station order is a stable topological sort** (the first station in plan order whose
  prerequisites are already listed comes next). Alternative: plan order only.
- **A Station Practice session keeps the title `Practice: {station}`**: `TurnService.write_ahead` skips the automatic title call when the session holds a station link. Alternative: let the first message rename it. Consequence: no model call for the title, and a descriptive name that links back to the lesson.
- **Only 64 ideas fit a session's context**, so Practice sends the least-solved ideas first (stable); repeated launches on a large station reach every idea.
- **Practice launch has its own small controller** (`PracticeLaunch`) instead of sharing code with
  `new-session.svelte` and `prepare-session-card.svelte`. Alternative: extract the shared
  steps and rewrite both. Consequence: a third copy of the model/setup/create/navigate steps.

**Antigravity in Chat ([plan](plans/antigravity-chat.md)):**

- **ACP is spoken with the SDK's low-level `Connection` and a raw handler**, not its typed agent
  client. Alternative: the typed client. Consequence: `agy`'s `_meta` and call details reach us
  unchanged, at the cost of reading plain dicts.
- **One Pydantic AI run hosts our tools for each ACP turn.** Its `FunctionModel` captures the
  instructions and tools, then forwards waiting MCP calls as batches. Alternative: a run per
  call. Consequence: `for_run` toolsets keep their state and retries across calls; the owning
  task enters, cancels and cleans up the run. A turn-only capability limits every tool execution,
  including plugin toolsets, to 170 seconds. Alternative: let `agy` time out at 180 seconds.
  Consequence: execution is cancelled and a tool failure returns before the MCP timeout, so later
  calls can run without waiting for the timed-out tool.
- **Antigravity session agents are built without `ContextUpdates`.** `AgyTurn` takes steers,
  job results, and side updates itself at `agy`'s step boundaries. Alternative: reuse the
  capability. Consequence: the same delivery points, in one more place.
- **The session scope is `Account.session_kinds`**, with restricted accounts allowed only in Main.
  Alternative: a per-model flag. Consequence: the account's models share Teaching, Practice,
  and Chat support; Cheap and Vision still require another account.
- **The MCP base URL is set in `VerstehenServer.startup`**, once the port and bound host are
  known (loopback callback for loopback or wildcard binds). Alternative: a fixed loopback URL.
  Consequence: callbacks also work when the server binds a specific network interface.
- **The function model only hosts our tools.** `agy` still runs its own loop and chooses every
  call; it is never used as a raw model behind Pydantic AI's loop (the Antigravity terms).
  Alternative: calling tool functions directly. Consequence: normal tool admission and retry
  handling remain in Pydantic AI without taking over `agy`'s decisions.
- **Tests are isolated from the host `agy`** by an autouse `no_real_agy` fixture; the fake `agy`
  is a wrapper script per test. Alternative: trusting `PATH`. Consequence: no test can start the
  real one.
- **No Install button for Antigravity**, since its install page is unknown. Alternative: a guessed
  link. Consequence: Settings shows "not installed" with only text.
- **New-session model selection derives an effective pick for the current mode.** Mode buttons
  also clear an incompatible pick. Alternative: an effect after rendering. Consequence: display,
  image admission and session creation always use a compatible pick, with no effect writing state.
- **An idle `agy` process is closed after 15 minutes.** Alternative: 5 minutes, or keep it for
  the app's life. Consequence: about 250 MB stays allocated for up to 15 idle minutes per chat,
  avoiding cold flattened history restores across short reading or thinking pauses.

**Antigravity lessons ([plan](plans/antigravity-lessons.md)):**

- **Hosted deferrals use run metadata**, and `NarrationGuard` reads a shared ACP reply view from it.
  Alternative: rebuild or replace the role capabilities for Antigravity. Consequence: existing
  validation and per-run retries stay shared; the normal loop keeps its original stop behavior.
- **Seen history fingerprints individual returns and omits interrupted stand-ins.** Alternative:
  track entire request messages as before. Consequence: answering a dangling question sends only
  the labelled answer, even beside ordinary tool results, while prefix mismatches still reseed.
- **Remove the ending marker after settlement as well as before prompts.** Alternative: leave it
  until the next prompt. Consequence: idle private workspaces have no stale stop marker; the hook
  remains armed until the current prompt has finished.

- **The `PreInvocation` hook also counts model invocations**, and calls in one invocation share a
  reply however late `agy` announces them. Alternative: refuse every call after a posed question.
  Consequence: late siblings count; if the hook fails, calls made before any text still run, and
  that text or thought cancels the prompt.

- **Offline tests also block host Claude discovery.** An inherited Antigravity refusal test used
  normal account discovery, and the Chat flow's Accounts page also inspects Claude. Both started
  installed Claude for `--version` during initial verification; neither made an inference request.
  The unit test now uses fake mode, an autouse fixture limits default Claude discovery to each
  test's temporary directory outside `live` tests, and fake-Antigravity UI flows put a version-only
  fake Claude first on PATH. Alternative: isolate only the unit test. Consequence: these checks
  cannot start host Claude; binary tests retain their real discovery against fixture paths.

**Folder files ([plan](plans/folder-files.md)):**

- **Inheritance covers the folder and every ancestor**, nearest first, after the session's own
  attachments, de-duplicated by path. Alternative: only the folder a session sits in. Consequence:
  materials on a parent folder reach sessions in all its subfolders.
- **Instruction lines carry only paths, no folder names.** Alternative: label inherited lines with
  their folder. Consequence: renaming a folder never invalidates a session's prompt cache.
- **The window event is `verstehen:folder-files-changed`**, like the app's other window events.
  Alternative: the bare name in the plan. Consequence: none beyond the name.
- **Folder-file cleanup lives in `write_ledger`.** Alternative: clean up in the delete actions
  only. Consequence: every local ledger write that drops a folder cleans its row. Additive
  LearnHarness transfer keeps existing folders and their local attachments intact.
- **The panel's `inherited` groups are not de-duplicated across folders**; the effective roots
  are. Alternative: show a path only under its nearest folder. Consequence: a path attached to a
  folder and its parent appears in both groups.
- **Inherited folders start collapsed in the Files panel.** Alternative: open them like a fresh
  session attachment. Consequence: one click to expand.
- **Detaching a folder root does not rewrite the saved tabs of the sessions below it**; reads prune
  them. Alternative: prune and save every affected session's viewer state. Consequence: if the
  same root is reattached before the session is opened, its old tab comes back, readable again.
- **Opening a citation re-reads the session's roots first.** Alternative: keep roots current while
  the panel is closed. Consequence: one small request per citation click.

**Chat graph writing ([plan](plans/chat-graph-writing.md)):**

- **Whole extractor prompts are editable; the auditor stays fixed.** Alternative: expose fragments or the auditor too. Consequence: the learner controls each complete extractor instruction while reconciliation remains fixed.
- **Blank extraction overrides use the shipped default.** Alternative: send empty instructions. Consequence: an accidentally empty file retains extraction guidance.

- **Duplicate checks run before graph preview.** Alternative: ask the auditor on Apply. Consequence: the learner sees the exact matched idea; Apply makes no model calls, and changed targets become stale.
- **A running extraction refuses the whole graph Apply before any outcome.** Alternative: queue or partially apply. Consequence: the card stays open for a deliberate retry; Dismiss is still available.
- **Chat is a graph provenance source.** Alternative: attribute its changes to a synthetic notes source. Consequence: folders, labels, costs and deletion use the originating Chat session; coverage and extraction remain off.
- **Exact repeats of an edited identity's old statement are updated in link rows too.** Alternative: edit only the first row. Consequence: the old statement cannot reappear as an alias; provenance and other wordings remain.
- **Chain additions snapshot the chain ledger as well as their endpoints.** Alternative: compare endpoints only. Consequence: changed reasoning makes a proposal stale before a new redundancy could surprise the learner.
- **The graph proposal tool is assembled in the graph feature layer and injected by TurnService.** Alternative: put graph service dependencies in teaching/chat. Consequence: the existing import direction stays intact.
- **A merge drops any chain whose conclusion would become one of its own premises.** Alternative: remove only that premise. Consequence: no reasoning is invented that the original never claimed; the preview lists the removed chain.
- **A new idea's duplicate check is not repeated on Apply.** Alternative: make it stale whenever the graph changed. Consequence: an idea extracted in between can be added twice, to be merged later.
- **Two devices deciding one card, or editing one idea, before syncing keep both sets of changes.** Alternative: settle decisions on one device, or a sync winner per idea. Consequence: the devices can show different wordings or outcomes ([known gap](roadmap.md#known-gaps)).
- **Delayed peer half-nodes remain a reported sync limitation.** Alternative: invent logical-node tombstones or merge redirections in this feature. Consequence: old peer assertions can recreate removed ids until a separate protocol decision is implemented.

**Folder instructions and practice history ([plan](plans/folder-instructions-and-practice-history.md))**

- **Instructions live on the synced folder payload** (`graph_source_folders`), not in a new table.
  Alternative: a separate synced table. Consequence: an edit replaces the folder row like a rename,
  so two devices editing one folder offline can end with a duplicate folder, the same risk renames
  already have. Migration 0024 is empty and only gates older peers.
- **At most 10,000 characters per folder; saving blank text clears them.** Alternative: no limit.
  Consequence: a long chain still adds bounded text to every turn.
- **The prompt block names no folders.** Levels are labelled outermost to nearest, and the block
  says the instructions sit within the tutor's rules and never change how tools work.
  Alternative: include folder names. Consequence: renaming a folder does not change any prompt.
- **Side-context and compaction budgets count attached files and folder instructions.** Before,
  they counted only the base instructions. Consequence: a session with long folder instructions
  compacts slightly earlier.
- **A Station Practice launch uses the folder the lesson is in when the plan loaded.** If that folder
  is deleted in between, the launch fails with the usual error and Retry; it is not silently
  placed at the top level.
- **History counts concluded attempts only.** Dismissed problems and problems never concluded are
  left out; "independent" is outcome `solved`, "with hints" is `solvedWithHints`; last practice is
  the time of the `conclude` result. A station's problem count counts a problem once even when it
  targets several of its ideas.
- **The plan sends every attempt once, with its targets**; the page groups them per idea. The
  history shows no session titles. A row links to `/session/{id}?problem={assistant entry id}`,
  which scrolls to and rings that problem.
- **The Instructions… menu item is on every client, remote included**, because the text syncs
  (unlike **Files…**, which is laptop-only).

**Plugin side-panel tabs and Code tools ([plan](plans/code-demos.md), step 2).** <a id="plugin-panels"></a>

- A plugin tab's value is `plugin:<plugin id>:<panel id>`. Alternative: a number or the bare panel
  id. Consequence: no clash with a core tab or another plugin, but the value is long.
- A tool gets its session from `await ctx.code_call()` (only inside a Code tool, so the tool must be
  `async`), not from an argument. Alternative: a `session` argument on every tool, or `turn.session_id`.
  Consequence: a pane tool reads the same as an external one and the session is resolved only when
  asked; `turn.session_id` is `None` for the `code` agent.
- The host adds an optional `cwd` argument to every Code plugin tool (a tool declaring `cwd` is
  refused), the same argument `show_demo` has. Alternative: plugins declare it themselves.
  Consequence: every plugin tool schema shows it, also where it is ignored (embedded panes).
- A name clash refuses the whole plugin for Code agents, against `CODE_TOOL_NAMES` plus the server's own
  names; the warning is kept apart from the lesson agents' warnings. Alternative: refuse only the tool.
  Consequence: same rule as the other agents; one clash removes all of that plugin's Code tools.
- `register_toolset(["code"], …)` is refused with a message. Alternative: support toolsets.
  Consequence: a plugin that wraps an MCP server cannot reach Code agents yet.
- `session-deleted` is a new notification published when a session is released (deleted, or a Code
  session deleted by sync). Sessions that sync deletes otherwise are not announced; a plugin asks
  `ctx.existing_sessions(ids)` when it activates. Alternative: announce every sync deletion.
  Consequence: a plugin must reconcile at activation, which also covers deletions while disabled.
- `ctx.keep_alive()` is `Activity.touch` through `app.state.touch_activity`; the plugin calls it for
  each request its own outside-browser server gets. Alternative: reuse the HTML demo link mechanism.
  Consequence: the plugin owns its server and must call it, but core knows nothing about its pages.
- The on-screen set is a counted registry that the layout and the demos controller both join, so an
  arrival in a session whose layout is mounted but whose demos controller is not yet created counts
  as on screen. Alternative: only the controller. Consequence: a rare race now shows no message.
- A plugin tab's dot reads "New in <panel name>". Alternative: a generic "New". Consequence: none.
- A running pane keeps the instructions it was launched with, and an MCP client may cache the tool
  list; the stateless Code MCP server cannot send a list-changed message. Calls to a removed tool
  fail with a clear message. Alternative: restart panes on enable and disable. Consequence: a new
  plugin's tools may need a new agent run to be seen.
- A Code plugin tool with `requires_approval`, an `args_validator` or a `prepare` function is refused
  (whole plugin, with a warning), because Code agents run none of them. Alternative: run them.
  Consequence: such a tool must be written without them for Code.
- An arrival in the session on screen waits for its tab until the layout knows the tabs (then it opens
  or is dropped), and at most 10 seconds when they never become known. Alternative: wait without limit.
  Consequence: an item whose tab never appears is lost after 10 s.
- `code_call()` ends with the tool call (`CodeToolCall.running`), so a background task a tool started
  gets the outside-a-tool error. Consequence: such a task must keep the session id itself.
- In-flight cancellation on disable is tested at the service level, not through an HTTP client
  that disconnects.

**Desktop start-up and starting outline** (LearnHarness has no desktop window). Choices made where
the brief was silent ([as built](architecture/frontend-shell.md#desktop-processes)):

- The window is a plain widget with the web view as a child, and `QT_WIDGETS_RHI=1`, so it can be
  painted before the web engine starts without being recreated. Alternative: create the web view
  first, as before. Consequence: the outline shows about 0.2 s sooner; the window structure differs.
- The shimmer runs 15 times a second. Alternative: no shimmer. Consequence: where Qt renders in
  software (no GPU) it can cost up to about 0.4 s of start; not measured on a GPU.
- The outline always shows the expanded sidebar from 1280 px and the New session page. Alternative:
  save the sidebar's state with the theme. Consequence: with compact mode or a closed sidebar, the
  sidebar's shapes vanish when the app appears.
- The theme is saved when the app appears and when the window closes. Consequence: after a theme
  change followed by a killed window, one start shows the old theme.
- The outline waits for an element marked `data-app-frame`, at most 3 s after the load. Alternative:
  remove it when the load finishes, as before. Consequence: a page without the mark waits 3 s.
- The backend starts before Qt. Consequence: if the window cannot open at all (no display), a
  backend is left to idle out.
- The collector is off only while `verstehen.app` loads, without `gc.freeze()`, which would pin the
  import garbage for good in a process that never forks.

## Constraints

- **The Claude Code login is for personal use only.** Verstehen is never distributed with it.
- **Compaction is always Verstehen's own**, never provider-native.
- **A change to what sync sends** (for example a new entry or marker type) needs a migration, even
  an empty one, so mismatched peers are refused at the handshake.

## Deliberate differences from LearnHarness

### Session and turns

- **Permanent learner rewind.** The learner can revert a message, answer, dismissal, practice work,
  Next or side question after a confirmation ([session](architecture/session.md#rewind)). The
  reverted input replaces an unsent draft in its field, after the confirmation names it. Extracting
  the deleted teaching first is opt-in. Committed
  graph knowledge, external effects and actual usage stay. LearnHarness has no general learner
  rewind.
- **Event-driven delivery.** No polling (`waitForIdle`, `POLL_MS`, `GRACE_MS`) and no TTL guards.
  LH's answer race is closed by design: a wake fires only from an idle runtime with no pending
  question, an answer is saved and claimed in one step, and if a wake and an answer collide the
  answer wins and carries the queued input.
- **No subscription staging.** Background consent is asked before automatic input is added. Automatic
  input is saved before dispatch; if the request fails, a Retry delivers it once. LH stages and
  retries as foreground instead.
- **Job wakes** require a visible, focused lesson and use activation and existing change events.
  Probe handoff recovery retains its existing triggers. The answer turn and other active turns may
  accept job input even when their client loses focus.
- **Session deletion while jobs run.** Deleting a session is allowed while background jobs are
  running: it unlinks that conversation's jobs and stops physical work once no link remains.
  LearnHarness refuses session deletion with 409 while any job is running.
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
- **Desktop Markdown notes.** A session's Notes tab edits local Markdown files with Milkdown Crepe;
  a note grants no tutor access and is never an attachment, and only **Extract** sends its saved
  text to LH's notes import (`importNotes`, `create_folders=False`). Extracted notes land in the
  active Folder View folder or the session's folder (or unfiled at top level), never mirroring disk
  paths into sidebar folders.
- **Notes stay readable in Obsidian.** The editor writes wikilinks, embeds, callouts and tags without
  escapes, image links the way Obsidian decodes them, and no `<br />` for an empty line
  (only an empty list item or a gap between numbered lists keeps it, or the list would change). LH's
  CodeMirror note saves the typed source. Alternative: keep Crepe's `<br />`. Consequence: extra empty
  lines vanish when the note is reopened. Opening a note that has the old markup rewrites it; the
  alternative was to wait for the next edit, leaving old notes broken in Obsidian until then.
- **Sidebar folder Delete confirmation.** Like LH `069a6a11`, deleting a sidebar folder deletes its
  subfolders and sessions (`preserve-graph` or `delete-nodes`) and moves imported notes up to the
  parent. Unlike LH (which deletes immediately whenever no sessions are inside), Verstehen also
  confirms when a sessionless folder holds subfolders, imported notes, a syllabus, folder
  instructions, or attached files, so those are never lost to a single misclick.
- **Inline Notes AI.** LH has nothing like it. A one-shot, tool-less model call rewrites or inserts
  note text after the learner accepts a preview. It is not part of the lesson, Side Chat or the
  graph, and is saved only as `noteEdit` usage.
- **The desktop server refuses to start** without a valid token (LH starts and refuses every
  request), and the backend rotates its log (5 MiB, three backups).
- **Attached files are discovered via `list_attached_files`, never injected into system prompts:**
  Teaching, Practice, Chat, embedded Code panes, and external agents call `list_attached_files` to
  read direct and inherited sidebar-folder paths live (Chat and Code/external MCP also accept an
  optional `session_id`). Removing `## Attached session files` and `[Attached session files updated]`
  deltas keeps system prompts static and prompt caches warm when files change. LH has no attached
  session-files tree or MCP tool.
- **Session stats show per-turn cache hit rate** alongside steps and plan cost in the Turns
  popover whenever the session has positive cache reads or a turn wrote cache; LH reports only a
  session-wide rate.
- **Persisted composer drafts.** Unsent composer text, quotes, and uploaded images are saved per
  session and for `/session/new` in device-local `localStorage` (`verstehen-composer-drafts`,
  capped at 100 entries) across lesson switches and app restarts, and cleared on send or session
  delete. Unsent question answers and practice thinking are saved with them until the question or
  problem closes, and so are unsent side questions. Pressing Send forgets
  the saved draft at once, so sent work never looks unsent; only a failed send brings it back. LearnHarness keeps all of these in memory only.

### Teaching and questions

- **Plans have 5–15 nodes.** The planning prompt (`teacher/10-planning.md`) is changed to match
  `plan_init`'s bound.
- **[Adaptive teaching](plans/adaptive-teaching-policy.md).** LearnHarness asks for one step per
  plan node, caveat-free foundations and a prediction and check cycle. Both Verstehen teaching modes
  accept demonstrated reasoning across multiple moves. Check consequential gaps, keep conditions on
  laws, demonstrate unfamiliar procedures and fade support. Explain transitions and define notation.
  Interpret silence and uncertainty in context. Keep checks collapsed and predictions open. Assess
  minor gaps on the current relevant node and change the map only for structural gaps. LearnHarness
  routes off-map checks to `ask_user_question`, which we reserve for ungraded decisions.
- **Withdraw invalid assessments.** LearnHarness commits to its answer before the learner responds.
  We retain that commitment and add a separate justified withdrawal for any answered graded question
  in this lesson, including an earlier probe. Preserve the learner's response and original key.
  Exclude the invalid verdict from subsequent assessments, including saved session evidence.
  Equivalent valid answers deserve credit without withdrawing a sound key.
- **Practice hints.** LearnHarness can keep giving minimal nudges indefinitely after a wrong claim.
  Increase assistance when the same obstacle persists, demonstrate only the blocked operation if
  needed, and return the next decision to the learner. Request a fresh retest for assisted solves.
  The learner controls when to reveal the whole solution.
- **Quizzing offers `Both` (`choice`, `free`, or `both`, defaulting to `choice`).** LearnHarness
  arms only one quizzing tool at a time (multiple choice or free recall). Choosing **Both** in
  Settings → Lesson → Quizzing arms both `probe` + `recall` for the Prober and `quiz` + `explain`
  for the Teacher so the model picks the format per question. Selection guidance lives in
  `shared/20-question-tools.md` (editable in Settings → Prompts, with matching wording updates in
  `teacher/10-planning.md` and `prober/10-probe-doctrine.md`). Empty sync-guard migration
  `0031_quizzing_both.sql` requires paired servers to update before syncing.
- **Invalid question arguments go back to the model at most 10 times per tool per turn**, then the
  turn fails with Retry. LH has no limit.
- **The question dock keeps the model menu** beside Submit; LH's dock has none.
- **Question and practice docks have a Collapse button**, and on Android **Back** folds an open
  dock into its bottom bar first (keeping the draft intact) and opens the Dismiss/Discard
  confirmation on a second press when already folded (or before a teach check is revealed). LH has
  no phone app and folds only by scrolling up; desktop `Esc` still opens the confirmation directly.
- **Space on a focused button** outside the answer rows presses that button.
- **The plan diagram lives only in the right panel's Plan tab**, opening on each new plan. LH's
  marginalia, Plan chip, and popup are not ported.
- **Quiz confidence starts at 90%** (the fifth of LH's stops 0, 30, 50, 70, 90, 100); LH starts
  at 50% (`DEFAULT_CONFIDENCE_INDEX = 2`).

### Saved session evidence

- **`query_sessions` and Teaching/Practice `grep_sessions` read only Teaching and Practice
  sessions.** Chat and Code sessions are left out without counting as skipped, matching LH. Chat and
  Code/external MCP additionally expose a broad `grep_sessions` (no `query_sessions`) across `teach`,
  `practice`, `chat`, and stored `code` prose while skipping paused external conversations and
  counting unreadable Code transcripts in `coverage.skipped`.
- **`grep_sessions` patterns use Python `regex` syntax**, not JavaScript's; the pattern field's
  description says so. Each search has the 5-second deadline as its regex timeout.
- **Queries and searches run in a worker thread**, stopped by a progress handler at the 5-second
  deadline or when the turn is cancelled. LH runs them in a child process with a 128 MiB SQLite
  heap limit and kills it at the deadline. Python exposes no per-connection heap limit, so Verstehen
  spills temporary sort storage to disk (`PRAGMA temp_store = FILE`), caps the sort/cache budget to
  16 MiB, and caps each individual value at 32 MiB (`SQLITE_LIMIT_LENGTH`).
- **Side messages have no part anchor:** `anchor_part_id` and `anchor_block_index` are always
  NULL. Side threads anchor only to an entry (`anchor_message_id`).

### Background jobs

- **Shared execution, independent delivery.** Laptop and server sync one logical job and its
  current attempt. Conflict copies share execution and usage through independent session links.
  Cancellation and rewind affect the relevant link. Saved lesson markers determine whether a
  result still needs delivery. LearnHarness has no cross-device execution or focus gate.

- **Explicit remote recovery and previews.** Restart needs an unreachable owner and 60 seconds
  without progress. The destination checks model access, consent and sources before changing the
  attempt. A replacement applies to all links still waiting. Preview reuses the result card and
  leaves delivery to the lesson. LearnHarness has no peer restart or independent result preview.

- **Demos tab in lessons.** A teaching session lists its built HTML demos in the right panel's Demos
  tab, shown once there is one; the cards stay in the conversation as in LearnHarness. LearnHarness has
  no side panel tab for demos.

- **One live copy of a lesson demo or notebook, a Marimo tab, and Load notebook.** A lesson's HTML demo
  or Marimo notebook has one live frame, in its card or in the side panel (**Move to panel**, **Move
  back**, and the device setting **Show lesson demos in** Conversation or Side panel). Teaching sessions
  have a **Marimo** tab for the lesson's notebooks. A notebook card starts only on **Load notebook**
  (except one that arrived while the learner watched), a far-away loaded notebook is stopped after 60 s
  and its kernel ended at once, and an HTML demo card mounts its frame only after staying within one
  viewport height for 150 ms (it was two heights, at once). LearnHarness's demos and notebooks run in
  the card, start on scroll and keep their frame until the card goes.

- **Worker errors appear at dispatch.** Unlike a failure card shown at delivery, the expandable
  error belongs to the attempt that failed. This avoids attributing an old error to a retry.
  LearnHarness's tutor delivery timing stays intact, including the wait for an open question.

- **Search engine setting:** Native, Tavily, or Brave, with fallbacks (Claude Code has no native
  search, so Native means Tavily, then Brave). LH has no native search, and its pinned engine never
  falls back. With native search the researcher prompt drops its `web_search` wording.
- **The Jobs tab** keeps running, finished, failed and cancelled attempts for the open session.
  LearnHarness's Background agents section is app-wide. Only running jobs have an End button.
- **The invert switch** for figures and demos is saved in `artifact_views`; LH rewrites the marker.
- **Desktop demo checks run in the app's own QtWebEngine; server mode keeps Playwright.** Both
  return `DemoRunResult` through one `DemoRunner` protocol, and the desktop has no Playwright,
  Chromium lookup or download, or Demo browser setting. LH tests demos in a separate headless
  browser (`headless.ts`) for everyone.
- **The demo builder sees a screenshot** from `run_demo` when its model accepts images, and is told
  to look at it before finishing. LH's worker gets text only.
- **The no-browser demo failure text** points to Settings → Tools instead of Chrome and
  `CHROME_PATH`. A wrong configured browser path falls back to PATH, then the downloaded browser.
- **Web pages are read with a Python parser** plus LH's Jina fallback, and PDF text comes from
  PyMuPDF, not Readability, Turndown, and pdfjs.
- **PDF figures render with PyMuPDF** (LH: pdfjs and a canvas), from one in-memory snapshot of the
  file reopened per operation. Crop fractions are rounded to 4 decimals after subtraction (LH keeps
  float noise), and LH's "loading image" and "rendering page N" job activity lines are not added.
  A file that is not a PDF, or is password protected, fails with "File is not a PDF" / "PDF is
  password protected" (one shared opener, `pdf/open.py`), not pdf.js's "Invalid PDF structure."
- **"Pages read" counts the pages actually returned.**

### Side chat

- **Live voice on desktop.** LearnHarness at the pinned revision has typed side chat.
  Verstehen has one Codex V3 voice call across teaching steps, with caption-based idle hangup
  and per-step transcripts. Completed speech is stored as text. The teacher receives shared
  messages on its next eligible turn. Consecutive Live exchanges share markers and an aggregate
  context budget. Long deliveries keep the start and end and point to the full transcript in Side
  Chat. Undelivered Live exchanges remain pending when the request lacks enough space.

- **Side Chat tools.** Both typed requests and Live consultations can use lesson-scoped history,
  desktop view inspection and existing workers. Recall can include private threads. Sharing
  controls what reaches Main. Results belong to the side question, with tested interactive
  demos also available in Demos. Main receives concise activity descriptions alongside shared
  conversation. The helper can neither control the view nor submit or grade learner answers.

- **Answer depth follows the question.** LearnHarness defaults to one or two sentences. Use a short
  definition for notation and allow comparisons, diagrams and worked examples when necessary.
  The learner still owns the reasoning on an open question or problem.

- **Base and Style are editable in Settings → Prompts → Side Chat.** LearnHarness's per-segment
  editor leaves them out. Verstehen uses its existing file overrides and activation switches.

- **A right-panel tab**, not LH's floating, docked window; no thread list. Entry points are the
  segment button and the selection toolbar's **Side chat** (its **Ask** quotes into your message,
  LH's Cite).
- **Quotes of tutor text are read-only cards, not links**, and carry no comment: LH's Cite
  has a per-quote comment, clickable cards that jump to the quoted message, and snipping. A question
  answer holds one list of quotes (at most 5), shown in the answer card, where LH attaches
  citations to the notes themselves. Quoting while a question or problem is open puts the quotes in
  that dock's field, as in LH.
- **Send to main can be turned off per thread.** LH always delivers side exchanges to the tutor;
  Verstehen does so by default. Off: nothing new from that thread is delivered, and
  `query_sessions` and `grep_sessions` leave the thread out. Turned on later, the next main model
  request carries everything not yet delivered, without waking an idle tutor. Already-delivered
  exchanges stay in the transcript when it is turned off. The helper is not told, so toggling keeps
  its prompt cache.
- **Segments are computed on the server.**
- **A wake whose side-chat updates don't fit is refused for every provider** (LH: subscriptions only).
- **The size check reserves a fixed 16,384 tokens**; LH uses the smaller of that and the model's
  maximum output, which our catalog doesn't have.
- **Frozen `<lesson>` in helper instructions with append-only deltas and working:** Verstehen puts
  the initial `<lesson>` snapshot in the helper's system instructions (refreshed after compaction),
  appends only new lesson entries in `<lesson-update>` on follow-ups, and keeps each exchange's
  `Learner's current working` attached to that exchange rather than mutating earlier turns or
  re-embedding `<lesson>` in `message[0]`. This preserves prompt-cache prefix reuse across side-chat
  follow-ups; LH rewrites `<lesson>` inside the first user message on every ask.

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

### Station Practice

- **A Verstehen-only page** (LH has none; it follows the community plugin
  [station-practice](https://github.com/yummy2212cookie/learnharness/tree/feat/station-practice/plugins/station-practice),
  AGPL-3.0, behavior reimplemented). A station is a node of a Teaching session's current plan;
  ideas, counts, and status are derived on read. The only saved value is `station` in the details
  of the Practice session's `graph-context` marker. The plugin guesses Resume from overlapping
  ideas and waits for the learner to type; Verstehen resumes only through the saved link and sends
  the opening message at once. No AI sorting, moving, pinning, hiding, or grading.
- **Launch order ties go to the idea practised longest ago** (never practised first, then station
  order) after least solved first. Earlier outcomes are never added to the model's context.
- **Practice history** on the page (counts per mode, independent vs with hints, every attempt
  linking to its problem) is derived on read from existing practice entries, with no model calls
  and no learner profile.
- **A launched Practice session is placed in its lesson's folder**, so it inherits that folder's
  files and instructions.

### Folder instructions

- **Verstehen-only** (LearnHarness has no folders). A sidebar folder's optional Markdown
  instructions sync with the folder, apply to every Teaching (prober included), Practice and Chat
  session in it or below it from the next turn, and the nearer folder takes precedence. Code
  sessions never read them.

### General Chat agent

- **Third session kind (`kind = "chat"`, **Chat**):** Verstehen-only (no LearnHarness counterpart),
  sitting alongside **Teaching** (`teach`) and **Practice** (`practice`) (`0011_chat_sessions.sql`).
  Uses the **Main (`strong`)** slot by default, exposes its own prompt segments in **Settings →
  Prompts**, skips graph extraction, coverage, and plugin `turn-settled`
  observers, supports opt-in plugin agent hooks (`agents=["chat"]`) and `top-bar` actions
  (`sessions: ['chat']`), and provides 11 read-only inspection tools (prompts, MCP servers without environment values, non-secret
  settings/account/search-key status, sessions and folders, canonical graph nodes and chains,
  paginated base64-scrubbed transcripts including Code prose, broad `grep_sessions` across all
  session kinds, `read_folder_syllabus`, and bundled `guide.md`), learner-file tools (including
  `list_attached_files`),
  `research`/`pdf` jobs, and a 1-click `prepare_session` Launch Card that creates and starts a
  clean Teaching or Practice session only when clicked. It never writes a setting:
  `propose_settings_change` shows an allowlisted set of changes that only the learner's **Apply**
  writes.

### Code sessions

- **[Local external agents](plans/external-agents.md), approved.** Claude Code, Codex, pi and
  Oh My Pi share the on-demand desktop backend. Keep embedded terminals. Shut down after
  1 idle minute (configurable) once work finishes and the desktop closes, unless kept running. Manage installation
  and repair through Settings and CLI, automatically updating enabled integrations while
  preserving personal configuration and reporting conflicts.
- Enabled clients always have read-only knowledge tools. Activate by command or natural language,
  acknowledge the full import, persist activation on resume and add current Code instructions
  alongside existing ones, refreshing changes on the next turn. Off pauses capture. Reactivating
  backfills even the paused interval. Generic clients may explicitly submit prose for extraction,
  identified as agent-submitted. No direct graph edits.
- Group by common Git repository across worktrees or by working folder outside Git. Reuse or
  create a local Code session. Keep learner and agent prose locally independent of original
  transcripts, omitting reasoning and tool activity. Show coverage and link concepts to source
  conversations without a separate browser.
- The graph's concept card opens Code conversation excerpts in the trusted desktop window.
  Look up the stored session and message IDs in the same prose history used for extraction.
  Show a neighboring message on each side when available. Missing or ambiguous IDs stay unavailable.

- **Fourth session kind (`kind = "code"`, **Code**):** Verstehen-only (no LearnHarness
  counterpart). A project folder with embedded terminals running a shell or a coding agent; Claude
  Code, Codex, and pi panes are Code agents (the appended `code/` prompt, 8 read-only MCP tools
  shared with external native integrations, end-of-turn hooks that retain prose locally in
  `code_agent_messages`, resumed conversations; [terminal](architecture/terminal.md)).
- **Demos from Code agents ([plan](plans/code-demos.md)):** Verstehen-only. Code agents show HTML
  demos with `show_demo` in a **Demos** tab, after testing them with `test_demo`. They stay on the
  device and are never synced, extracted or put in transcripts
  ([terminal](architecture/terminal.md#demos-from-code-agents)).
- **Code extraction has no mastery levels:** only ideas explained to or by the learner, with the
  Code extractor prompt; Code is treated like Teaching in the
  graph, and the Code session row syncs as a stub (id, title, kind) while everything else stays on
  the laptop ([graph](architecture/graph.md)).
- **Session terminal (planned, not yet implemented; [plan](plans/session-terminal.md)):**
  Teaching, Practice, and Chat sessions get one plain shell in a desktop-only Terminal tab of the
  right panel, its folder picked once and remembered on the laptop, running until the app quits.
  LearnHarness has no terminals.

### Session files & document viewer

- **In-app document tree & viewer (Step 1, implemented, PR #64; extended to Code sessions & Copy path):**
  Verstehen-only (LearnHarness has only composer path chips/paperclip and agent file/PDF tools, with
  no attached file tree or in-app document viewer). Teaching, Practice, Chat, and local desktop Code
  sessions gain a desktop-only `Files` tab in the right panel (up to 80% on desktop), live
  laptop-only attached folders and individual files stored in local SQLite (`session_files`, never
  synced) with persisted open tabs and reading position, embedded PDF.js / Markdown / code / image
  viewers, and **Copy path** on every attached, inherited, subfolder, and file row (plus the folder
  Files dialog). Teaching, Practice, and Chat sessions also expose session-scoped `SourceAccess` and
  path awareness, **Ask** + **Side chat** selection actions, and structured `UserEntry.references`
  rendered as read-only citation cards (they do not open the file); Code sessions keep `Files`
  viewer-only (explicit attachments plus inherited sidebar-folder roots, no Side chat, Ask/quote
  buttons, or Code agent prompt/MCP wiring, and hidden on remote clients and `code_session_not_local`
  stubs). A PDF area can be copied or sent to the Drawing Pad there.
- **PDF area selection.** **Select area** in the PDF toolbar draws a rectangle whose picture, cut
  from the PDF itself, goes to **Ask** (with a page citation), **Side chat**, **Copy** (the
  clipboard, as a PNG), or **Send to Drawing Pad**. LearnHarness has no in-app PDF viewer. Its
  snipping of tutor messages (Cite) is not built.
- **Manual Refresh files:** re-read roots, refresh the expanded tree, and reload the active viewer
  with saved reading positions; image/PDF URLs bypass browser caches. Automatic root refreshes stay
  lightweight. Disk changes appear on demand, without a filesystem watcher.
- **Folder attachments are read live from the folder chain:** a session reads the attachments of
  its folder and every ancestor when it needs them. Alternative: copy them into the session when
  it is created. Consequence: moving a session into or out of a folder changes its files at once.
- **Inherited roots cannot be detached from a session:** Alternative: a per-session hide.
  Consequence: remove them from the folder instead; the session's own attachments detach as before.
- **Mapped folders.** Settings → Sync grants global read to matching roots on laptop and server
  using a laptop credential authorized at server setup. Learning tools trust relative paths within
  those roots. Only portable session and inherited attachment references sync. The Files viewer and
  temporary sources stay local. LearnHarness has no cross-device file mappings.
- **Orphan rows from sync-deleted folders are ignored, not cleaned.** Alternative: sweep them.
  Consequence: a few unused rows can stay; deleting a folder locally removes its row at once.

### Providers and models

- **Desktop custom endpoints** ([plan](plans/custom-endpoints.md)). LearnHarness has one
  endpoint with a separate credential binding. Verstehen supports several accounts and keeps
  address and key in one atomic private record. The desktop checklist controls which models
  appear in menus while saved picks can still use any listed model. New lists over ten
  models initially enable only typed IDs. Every enabled model is vision-selectable,
  requests omit an output cap, and corrections cover runtime context and thinking support.
  Context falls back to 8,192 when unreported. Compaction, side chat, and note edits reserve
  at most half of a small context. The server has no custom endpoint accounts or keys.


- **Accounts are first class:** any number of ChatGPT accounts at once; every pick names an account
  and a model. LH has one active ChatGPT account.
- **One composer model menu** with Main, Cheap, and Vision, each labelled with its scope, plus
  device-local starred **Favorites** (`verstehen-favorite-models` in `localStorage`) pinned first.
  In the composer Main changes only the session or draft (with no "Use for new sessions" button in
  the popover); **Settings → Models** writes Main (and every thinking level) on pick. LH writes it
  when you pick on the new-session screen and has no model favorites.
- **Background use is one switch per provider, Claude Code included.**
- **The user never enters a model's context limit.**
- **ChatGPT model lists are cached** per account for the process's lifetime; LH refreshes every turn.
- **ChatGPT model catalog accepts the public API's `data` list by model ID** as well as the
  visibility-filtered `models` list. LH accepts only the latter. In both formats Verstehen
  excludes known incompatible families but does not require a match in `genai-prices`.
- **Setup adds accounts in a nested Settings → Accounts dialog**, not its own connect step.
- **A Claude Code stream the CLI drops and retries is not rolled back** (LH `e3cfff6e`). The
  Python SDK drops `abandoned_blocks`, and streamed text has already reached the learner, so the
  turn can fail instead of finishing on the CLI's retry.
- **A Claude Code refusal keeps its category and explanation only from `message_delta`** (LH
  `68078340` also reads the assistant frame). The SDK parser drops `stop_details` there; the
  learner then gets the generic refusal text.

- **ChatGPT sticky prompt-cache routing:** ChatGPT session turns and side-chat answers send HTTP
  header `session_id` and `openai_prompt_cache_key` set to the session ID (`prompt_cache_retention`
  is rejected by the ChatGPT plan endpoint). LH relies on the underlying client's defaults.
- **Google Antigravity** serves Main, Cheap, and Vision (`session_kinds = None`) through unmodified
  `agy acp` over ACP; LH has no Antigravity account. Session turns run `agy`'s own loop and call
  our tools over MCP, while Cheap and Vision roles run through `AntigravityModel` by registering
  ephemeral MCP tools and holding `tools/call` open across Pydantic AI's tool loop. A private hook
  stops session turns at questions and problems; answers continue the same process, and the teacher
  handoff restarts with history.
- **Codex (`codex app-server`)** runs alongside ChatGPT across Main, Cheap, and Vision
  (`session_kinds = None`) on one shared multiplexed `codex app-server` process with a private
  `<data dir>/codex/` (`CODEX_HOME`, protected from learner file tools) and `chatgptDeviceCode`
  sign-in on desktop and `--server`; LH has no Codex app-server provider. `CodexModel` runs inside
  Pydantic AI's normal loop by holding `item/tool/call` open, using `experimentalApi`,
  `experimentalRawEvents`, and a patched `model_catalog_json` (`tool_mode="direct"`,
  `use_responses_lite=false`, `872_000` window to prevent Codex auto-compaction while preserving
  unpatched limits for Verstehen). Native web search works for Research jobs; streamed lesson drops
  after partial text fail with Retry (like Claude Code) while background roles retry invisibly.
  Plan-limits UI and fast `priority` tier are excluded from v1.

### Plugins

- **Marimo Visualizer** ships built in and disabled. It ports
  [the community plugin at 13ee50c](https://github.com/yualk/learnharness-marimo/tree/13ee50c54b4d15ba67556015702cf3b73a2d3bda)
  to a Python backend. Teacher and practice call the same five tools directly. A separate
  local Python permission gates execution. The frontend uses Verstehen's generic tool renderer
  and a single `ctx.backend.request({op, input})` bridge because the original operation names
  contain hyphens. Null inputs to optional tool arguments mean omitted. The plugin needs no
  Node.js runtime. Python processes inherit a POSIX ownership lock in place of LearnHarness's
  claim files. uv can repair an existing venv after a Python upgrade. The launcher targets
  Linux and macOS, with no Windows-specific startup code.
- **Desktop plugin frames use `127.0.0.2`**, a separate loopback address from the desktop
  cookie host. LearnHarness Marimo uses `127.0.0.1` and needs its bind address, host checks
  and generated URLs adapted for Verstehen. Cookies are shared across ports on one host.
- **Desktop renderer isolation.** `--site-per-process` keeps Marimo work off the app renderer.
  Chromium can exceed the soft `--renderer-process-limit=1` for a separate site while reusing
  one renderer across the ports on `127.0.0.2`. `--disable-features=IsolateSandboxedIframes`
  keeps HTML `srcdoc` demos in the app renderer to avoid additional processes. Their iframe
  sandbox still enforces an opaque origin, but they share the app's process and crash risk.
- **`@ctx.expose` and `ctx.backend.<name>(input)`** replace LH's `ctx.handle` and `ctx.call`: a
  backend function is exposed by decorator, and the frontend calls it through a Proxy over one
  host route, so plugin authors write no endpoints.
- **A toolset hook** (`register_toolset`, for MCP servers over Pydantic AI's `MCPToolset`) beside
  `register_tools`; LH has no MCP or toolset hook.
- **MCP Servers ships with the desktop app and starts disabled**, as LearnHarness core plugins do.
  It configures local stdio commands and explicit per-agent tool selections in Settings. The next
  turn reads saved changes. LearnHarness defines its per-agent plugin tools in code.
- **Drawing Pad ships as a built-in desktop core plugin (Verstehen-only, starts disabled):** serves
  an offline Excalidraw canvas on `0.0.0.0` behind a per-run rotatable token so a tablet/phone can
  scan a QR code and attach PNG drawings to the open Question Dock, Practice Dock, or composer, to
  Side chat, or to the open note via `ctx.app.attachSessionImages`. Figures, Mermaid diagrams, and
  message images can be sent back to the pad's canvas. LearnHarness's `f2cb91b0` drawing pad is an in-app canvas, not a
  companion LAN server or plugin.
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

- **The desktop top bar is 36 px and can hide.** LearnHarness has a 48 px bar that always shows.
  Auto-hide is off by default and device-local (`localStorage`, turned on by the
  Appearance switch, off by it or the pin button); while on, both bars (main area and right panel) slide over the content when
  the pointer reaches the top edge and never resize it.
- **Archive** removes a session from the regular sidebar list and hides its local pin.
  LearnHarness has no equivalent sidebar archive. Stored on the `sessions` row (`archived`,
  migration `0032_session_archived.sql`) so archive and restore sync across devices via the
  existing last-writer-wins session row, while pinned shortcuts stay device-local. Search includes
  archived matches. Restore brings back the folder placement and any local pin. Archive never
  cancels a turn, closes a terminal, dismisses a question, or removes session, syllabus or graph
  data.
- **Shift+Tab** cycles thinking levels in the lesson composer and in question and practice
  editors. LearnHarness handles it from any focus. Restricting the shortcut lets people
  move backwards through sidebar and panel controls without changing the model setting.
- **Pinned session shortcuts** are device-local. LearnHarness orders by activity and search score.
  A pin keeps the original row, folder context and activity order intact. A move or a synced pin
  would change shared organisation or require a new protocol. Search hides shortcuts, type
  filters apply to them, and unpinning or deleting a session locally removes its shortcut.

- **Pele renders Mermaid fences.** LH uses Mermaid.js. Verstehen keeps the same fence syntax and
  uses Pele's layout and CSS theming. Layout and handling of some Mermaid syntax can differ.
  Pele delegates formula labels to KaTeX and embeds the measured MathML in the SVG.
- **`/session/new`** instead of LH's `/chat/new`.
- **Touch on `/graph`:** a tap opens the card, a press and hold the menu, any drag pans, and a pinch
  zooms; touch never drags a node. Mouse input is LH's.
- **The look is new** (sleek, T3 Code style); behavior is LH's.
- **Sidebar new sessions open Chat** ([usability refresh](plans/usability-refresh.md)): the main
  **New session** click opens the Chat form and its arrow menu offers every kind; folder menus
  use a **New session here** submenu. Creating a session outside the selected type filter
  clears the filter, so the new session is never hidden.
- **Pasted image paths attach on the laptop:** a paste of only image paths (plain, quoted, or
  `file://`, one per line) attaches those files instead of inserting the text, in the composer
  and the side chat. LH, a web page, cannot read laptop paths and inserts the text.
- **The question and practice docks have an Attach image button:** besides paste (LH `39c16180`
  is paste-only there), a paperclip in each dock footer opens the image picker; with a text-only
  model it shows *Current model does not accept images*, as in the composer. No dock drag-and-drop.
- **Learner inputs format Markdown as you type:** the composer, the side chat, the question dock
  (thinking while reading, the free-text answer, choice thinking), and the practice dock's **Your
  thinking** use a headless Milkdown editor (`markdown-input.svelte`) instead of LH's plain
  textareas. Enter still sends or submits; Shift+Enter starts a new paragraph; Enter continues a
  list or code block (an empty item ends the list); Ctrl/⌘+Enter always sends; ```` ``` ```` +
  Enter opens a code block and ```` ``` ```` + Enter on its last line closes it; Tab moves focus
  except in lists and code. What is sent is the Markdown source, with typed text kept as typed
  (no escaping); a new line is a blank-line paragraph break, so a lone `\n` is never sent.
- **Sent learner text renders as Markdown:** learner messages, side questions, free-text answers,
  answer and reading thinking, and practice thinking use the shared sanitized pipeline
  (`learner-markdown.svelte`); LH shows them as plain text. Copy still copies the raw Markdown,
  and a free-text answer no longer sits inside “ ” quotes.
- **Animated PNG attachments are stored as a still image** (the first frame); LH keeps the
  animation.
- **Session stats from before the stats change count each model call as one turn**, and the
  Claude Code context window comes from the running app's last Claude Code turn, not the
  session's latest report as in LH.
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
  fast. Once every row has content, unmeasured off-screen rows are drawn nearest the viewport
  first in idle batches that hold the reading position and pause during scrolling, including
  smooth navigation. LH renders every row.
- **Opening a lesson renders its newest 12 rows' content first** and older rows' content a few
  milliseconds' worth per painted frame, pausing while the learner scrolls, so the lesson's end
  shows in well under half the time; those 12 rows skip the placeholder so the lesson opens pinned
  to the bottom without a jump. LH renders every row at once.
- **Streamed text is revealed in whole words about 30 times a second**, faster as the backlog grows,
  and snaps when the stream ends or reduced motion is set; LH shows text as it arrives.
- **A long lesson opens on its newest messages** (experiment): about the newest 40 transcript
  rows, from the learner's message that started that exchange, with **Load previous messages**
  above adding about 40 more; an undecided proposal, pending question or linked problem older than
  that is included. Added rows are placeholders until filled: what will be seen at once, the rest
  over the next frames, and a jump to such a row scrolls instantly. Until loaded and filled, older
  messages are out of find-in-page, text selection and the accessibility tree. LH renders every row.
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
- **Compact model menu and setup dialog:** `ModelMenu` is one searchable `24rem` list grouped by
  account, with thinking levels as buttons, and `SetupDialog` uses `32rem` instead of wide
  `42rem`/`46rem` containers.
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
- **Move right-panel tools to the main pane:** on desktop and tablet, any right-panel tab (Files,
  Notes, Side chat, Plan, Jobs) can move into the main pane while the Lesson/Syllabus/Code view
  stays mounted underneath and the right panel pairs a companion tab beside it (swapping if another
  tool was already in main). LearnHarness has no Files/Notes editor and uses a floating draggable
  window for Side chat instead.

### Editable extraction prompts

- Lessons, Notes and Code sessions expose whole extraction prompts in Settings → Prompts, unlike LearnHarness's fixed extractor instructions. Defaults remain byte-identical; the auditor remains fixed.

### Chat graph proposals

- Chat is Verstehen-only. `propose_graph_changes` shows learner-approved additions, edits, deletion and merges; nothing is written until selected Apply. Additions use the fixed auditor before preview, graph writes have Chat-session provenance and no coverage/checkpoints, and Code agents remain read-only.

### LearnHarness transfer

- **Verstehen is the principal copy; import never replaces a session.** Matching uses ordered
  message ids because conversion can change content. Export alone permits a named, explicit
  per-session overwrite; default choices remain extend, copy or skip. LearnHarness has no
  corresponding Verstehen transfer interface. See [the approved plan](plans/learnharness-transfer.md).
- **Notes are opt-in** (the user's decision, 2026-12-28). Session notes do not move unless **Notes**
  is ticked, in either direction. An overwritten chat keeps its LearnHarness note either way.
- **Notes and notebooks stay on this device while paired.** The orchestrator confirmed they keep
  their ordinary local-only semantics. Session, graph, prompt and image transfers use sync-logged
  transactions; failures roll back the log before any peer can receive it.

### LearnHarness transfer review queue

- **Unreadable or foreign-host SingletonLock refuses export.** Alternative: assume no live local
  process. Consequence: the user must close LearnHarness and resolve the stale lock before export;
  this avoids overwriting a potentially active folder on a shared filesystem.
- **Transfer refuses symlinked paths.** Alternative: follow their targets. Consequence: choose a
  real data folder and regular note/notebook files; destination boundaries stay explicit.
- **Native Antigravity resume references are accepted as input but not exported.** Alternative:
  carry local process references into another app. Consequence: imported history is replayed rather
  than resuming an unrelated native process; LearnHarness itself treats these references as local.

- **The separate Knowledge graph and folders checkbox starts checked.** It unions the whole graph,
  including knowledge from skipped or absent sessions; disabling it still transfers the selected
  sessions' folder ancestry. Provenance to absent sources stays intact. For skipped sessions already
  present, only references and coverage for messages that destination lacks are left out. Alternative:
  implicitly filter graph knowledge by selected sessions. Consequence: the checkbox explains the
  independent scope and avoids losing knowledge from deleted, Chat or Code sessions.
- **Extraction usage deduplicates by bucket counts.** LearnHarness stages cannot encode arbitrary
  Verstehen call ids. Compare source, role, time, model and token counts while retaining each bucket's
  multiplicity. Alternative: presence-only deduplication. Consequence: two real identical calls stay
  two calls, while re-importing the same log adds none.
- **Shared Verstehen jobs get independent LearnHarness records on export.** LearnHarness stores
  one owner per job; Verstehen can link one execution to several sessions. Derive a stable job id
  per owning session, and match the original tool call on re-import to reuse the local link.
  Alternative: export a single record owned by only one session. Consequence: every exported
  session can render its jobs without duplicating local executions on the return trip.
- **New imported sessions use Verstehen's configured model defaults.** Provider/model attribution
  stays in message and usage history; existing destination model choices are never changed.
  Alternative: guess a local account from LearnHarness provider coordinates. Consequence: import
  never binds portable history to an unrelated local subscription or reads credentials to do so.

### LearnHarness transfer review corrections

- **Native ids and copy lineage decide matching.** A session that cannot be exported is still a
  destination. Existing ids and inherited hashes compare in either direction; new messages keep
  native ids. Alternative: match against lossy exported snapshots or repeatedly hash whole copies.
  Consequence: return transfers extend existing histories without duplicate sessions.
- **Retired ids require an explicit copy selection.** Deleted sessions and reverted children get
  fresh deterministic ids, unchecked with a reason; this includes child ids and folder ids that
  peers reject. Alternative: reuse ids and rely on local inserts. Consequence: a selected restore
  survives sync instead of being silently dropped by tombstones.
- **Overwrite names the only session replaced.** A source-id collision with an unchosen session
  produces a derived output id for the chosen target. The target's note is the comparison base;
  conflicting LearnHarness text stays. Alternative: write under the source id regardless.
  Consequence: unchosen sessions, jobs and notes remain intact.
- **Portable prompt switches are nested JSON.** LearnHarness uses `agent.prompts` as a nested
  object; Verstehen uses a literal SQLite key. Export preserves other settings and version, and
  offers only the shipped intersection. Alternative: a flat JSON key. Consequence: LearnHarness's
  own settings and prompt-resolution code activate the selected overrides.
- **Preparation runs off the event loop.** Typed snapshots cache conversions, pin the SQLite read,
  and fingerprint files, note roots and directory listings. Locks and final history/job checks
  still guard the write. Alternative: several-hundred-line synchronous preparation on the API loop.
  Consequence: previewing a library lets other requests continue without weakening stale checks.
- **Rollback reports partial restoration.** Track actual mutations, attempt every restoration, and
  report all failed paths plus the backup. Alternative: record attempted writes and stop on the
  first restore failure. Consequence: an untouched file is never spuriously restored, and recovery
  evidence remains available when one destination is unwritable.
- **One source writes each destination.** Same id wins, then up to date, longest common prefix and
  listing order. Identical sources share an up-to-date session: they never write its chat or jobs,
  but add their notebooks and note under the normal rules, after the writer's. Alternative: let
  both write. Consequence: a fork never merges into or replaces the original's tail; a note or
  notebook that conflicts stays behind with a warning, and the row still counts as unchanged.
- **A notebook keeps its owning session.** A newer revision updates an existing record without
  moving it to the incoming session. Alternative: take the incoming session. Consequence: a shared
  notebook coming back does not leave the Verstehen session that made it.
- **An export repairs what older exports wrote wrongly.** Verstehen keeps tool arguments as the
  provider's JSON text, editor blank lines as `<br />`, and job attempts; LearnHarness reads only
  argument objects and shows the breaks as text. Every export writes its shape, and also rewrites
  chats and jobs already in the folder, selected or not, that still have our argument text or job
  fields (backed up and named in the preview). Breaks go only from text the learner typed, never
  from code. Consequence: chats LearnHarness wrote itself are never rewritten by the repair.
- **Notes compare as the Notes editor repairs them.** Blank-line `<br />`, image links and line
  endings do not make two notes differ; code is compared literally. Alternative: compare raw text.
  Consequence: opening an imported note does not make the next import add another copy.
- **Exported jobs are found again by tool call.** An ordinary export reuses the job id LearnHarness
  already has for that chat and tool call, even when the execution became shared or stopped being
  shared. Alternative: derive the id afresh. Consequence: a chat never holds two job files for one
  call, which a later import would refuse.
- **A written session takes folder and checkpoint only from its own source.** An unselected session
  whose id is the destination's lends neither; with no folder the destination keeps its own.
  Alternative: match records by id alone. Consequence: an unticked original never files or
  checkpoints the chat its fork extends.
- **Unreadable chats and taken job ids are reserved.** A session matching an unreadable chat is
  unavailable; a new one whose job id is taken becomes a copy. Alternative: treat the id as free or
  skip the job. Consequence: the user fixes or removes that chat in LearnHarness to transfer.
- **The root is not a Verstehen placement.** An overwrite keeps the replaced folder unless the
  Verstehen session is in a folder. Alternative: move it to the root. Consequence: LearnHarness
  filing is never lost to an unfiled session.
