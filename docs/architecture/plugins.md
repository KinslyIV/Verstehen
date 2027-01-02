# Plugins

Owns built-in plugins and plugins installed under `<data dir>/plugins/<id>/`: discovery, the enable choice, a
plugin's Python backend and JS frontend, the bridge between the two, what a plugin adds to the
prober, teacher, and practitioner, and Settings → Plugins. Plugins are trusted local code with no
sandbox. Desktop only: plugins load only in the desktop app (`Settings.plugins`: the desktop shell, or
`VERSTEHEN_PLUGINS=1` in browser-only mode, which the verify flows set); server mode never loads them
and paired remote devices run none.

LearnHarness spec: LH's plugin API v1 (`docs/plugin-authoring.md` at `069a6a11`; no Part A doc).
Differences are in [decisions](../decisions.md#plugins). Writing a plugin:
[plugin authoring](../plugin-authoring.md).

## Code map

Backend, `backend/src/verstehen/` (`plugins` sits beside `jobs | sidechat | graph` and never imports `session`):

| File | What it holds |
|---|---|
| `plugins/core.py` | Core plugin IDs and their package paths in the app |
| `plugins/manifest.py` | `PluginManifest` and `validate_package`: LH's manifest rules, checked without running plugin code; the reason an invalid package gives |
| `plugins/loader.py` | `load_backend` (import `dist/<backend>/` as `verstehen_plugins.<id>`), `add_vendor`, `forget_backend` |
| `plugins/context.py` | `PluginContext`: what `activate(ctx)` receives (`expose`, `emit`, `on`, `cleanup`, `register_instructions`, `register_tools`, `register_toolset`) and the registrations it records |
| `plugins/code_tools.py` | `admit_code_plugin` (the per-plugin admission for Code agents) and `offered_tool` (a plugin tool as an MCP tool with the host's `cwd` argument) |
| `plugins/service.py` | `PluginService`: discovery, enable and disable, activation, `call`, `file`, `turn_settled`, `session_deleted`, `toolset_for` one agent's turn, and `code_tools` / `code_instructions` for Code agents |
| `store/plugins.py` | `PluginsStore`: `<data dir>/plugins-state.json` (atomic write; a corrupt file is refused and never overwritten) |
| `api/plugins.py` | the `/api/plugins` routes |
| `session/code_calls.py` | `CodeCallResolver`: the calling Code session of a tool call (the pane's, else the folder's through `project_session`), shared by `show_demo` and plugin tools |
| `teaching/chat/dynamic_mcp.py` | `offering_mcp_server`: the Code MCP server whose tool list asks the plugins on every request |
| `session/turns.py` | `build_agent` asks `PluginService.toolset_for` and adds the result to the prober, teacher, or practitioner |

Frontend, `app/src/lib/plugins/` (plus the lesson layout, graph page, and Settings):

| File | What it holds |
|---|---|
| `host.svelte.ts` | `PluginHost`: reads `/api/plugins`, activates each active plugin once per window, disposes it when disabled, runs actions, delivers notifications |
| `plugins.svelte.ts` | the window's one `plugins` host; runs only in sidecar mode |
| `runtime.svelte.ts` | `PluginRuntime`: one plugin's views, actions, placements, settings, listeners, cleanups, and abort signal |
| `context.ts`, `types.ts` | `createContext`: the plugin's `ctx` (`backend` proxy, `register*`, `app`, `ui`, `cleanup`); the public types |
| `load-module.ts` | the one dynamic `import()` of a plugin's `main.js` |
| `panels.ts`, `panel-tabs.svelte.ts`, `plugin-panel.svelte` | a panel's tab value (`plugin:<plugin id>:<panel id>`), the tabs the plugins offer a session kind, and the mount point of a panel's tab |
| `plugin-view.svelte`, `plugin-actions.svelte`, `plugin-settings-page.svelte`, `plugin-icon.svelte` | a view's mount point, placed actions per surface, a plugin's settings page, and the one place trusted SVG is rendered |
| `ui/widgets.svelte.ts`, `ui/plugin-*.svelte` | `pluginUi`: `mountButton`, `mountBadge`, `mountSelect`, `mountMarkdown`, `mountSettingsRows`, `openDialog`, `openMenu`, `highlightCode` |
| `lib/components/settings-plugins.svelte` | Settings → Plugins |
| `routes/(lesson)/plugin/[id]/[view]/+page.svelte` | a plugin view's route; the layout draws its top bar |

## Code agent tools and side-panel tabs

- **Tools.** `PluginService.code_tools` offers each active plugin's `code` tools to the Code MCP server
  (`offering_mcp_server`, built into `knowledge_mcp_server(offer_tools=...)`), which asks on every
  `tools/list` and `tools/call`, so enabling and disabling take effect without a restart. Admission is
  per plugin (`admit_code_plugin`): a failing factory, a name clash with `CODE_TOOL_NAMES` (the core Code
  tools, `plugins/reserved.py`), the server's own names or another plugin's tool (in id order), a tool
  that takes run context, declares `cwd`, needs approval or has an args validator or `prepare`, or whose MCP
  definition cannot be built (`offered_tool` builds it at admission, so `tools/list` cannot fail later)
  refuses the whole plugin for Code with a warning kept apart
  from the lesson agents' warnings (`code_warnings`). Each tool gets the optional `cwd` argument and
  runs inside `PluginContext.operate`, so disabling cancels it; a call to a plugin that is disabled or
  gone is a `ToolError` saying so.
- **Calling session.** `PluginContext.code_call()` reads a `ContextVar` set around the tool (its `CodeToolCall.running`
  ends with the call, so a task the tool started cannot use it), filled by
  `resolve_plugin_code_call` in `app.py` from `current_mcp_context` and `CodeCallResolver`, the same
  resolution as `show_demo` (`CodeDemoService` uses it too).
- **Instructions.** `code_instructions()` is appended to the Code prompt at launch (`code_instructions` in `app.py`),
  so embedded panes and external agents get it like the core Code instructions.
- **`session-deleted`.** `SessionService.release` publishes a `session-deleted` notification, which
  `watch_settled_turns` hands to `PluginService.session_deleted` beside `turn-settled`. Sessions removed by
  sync are not announced; `existing_sessions` (`SessionsStore.existing_ids`) answers which still exist.
- **`keep_alive`.** `PluginContext.keep_alive()` calls `app.state.touch_activity`, the idle timer's
  `Activity.touch` (`local/lifetime.py`).
- **Panels.** `PluginRuntime.registerPanel` records a panel; `pluginPanelTabs(kind)` gives the lesson layout its
  tabs, which it treats as core tabs (`PluginPanel` mounts one with `mountSurface`). `announceItem` goes to
  `sidePanelNotices.arrived` with the tab value, so a plugin's items and core demos share one path
  ([frontend shell](frontend-shell.md#new-things-in-other-sessions)). `retire()` removes the panels and
  forgets their notices; unregistering one panel forgets just its tab's.

## Marimo Visualizer

The built-in `marimo-visualizer` starts disabled. Its Python entry point registers instructions
and five tools for teacher and practice only. These run in the current turn. The HTML demo job
remains independent. With **Trust local Python execution** off, saved source can still be read.
Turning it on covers all current and future notebooks. Validation and display execute Python
with the user's permissions. The venv isolates packages, and the offline guard is best effort.
Neither provides an OS sandbox.

- `backend/tools.py` handles create, update, read, widget help and approved package installs.
  `service.py` owns settings and frontend requests. `store.py` keeps settings, the notebook index
  and versioned Python files under the plugin's own data directory. Tools scope access to
  the turn's session. Revision checks reject stale writes. Validation failures retain a draft
  for a targeted correction.
- `backend/runtime.py` manages a separate Python environment with uv or Python and pip.
  Activation locks the plugin data before reading settings. Server, installer and validator
  processes inherit that lock. An unverified shutdown keeps it until Verstehen exits and
  the remaining children close it. Re-enabling after a forced stop can require an app restart.
  The first trusted run needs dependencies. `backend/server/` serves Marimo on `127.0.0.2`
  with a fresh private URL. Normalization and validation use a separate secret.
  `npm ci --prefix app` prepares the offline math assets from pinned packages at build time.
- `main.js` registers settings and tool renderers for create and update.
  `assets/ui-card.js` reads the saved tool metadata and chooses the message's revision,
  falling forward to the latest after five newer revisions. `assets/ui-frame.js` uses
  the current runtime URL to mount the notebook. The URL is never the saved reference.
  On a session switch, `session-leaving` lets the plugin keep a running frame offscreen
  for the configured retention time on browsers supporting `moveBefore`.
  `ToolCallCard` uses the ordinary expandable view after disable or a renderer failure.

### Notebooks in lessons

The same plugin lists the lesson's notebooks in a **Marimo** tab of Teaching sessions (`assets/ui-lesson.js`),
built only on the public API: an `onDemand` panel (`setPanelAvailable` once a card has a saved notebook),
`ctx.app.lessonItems` (`placement`/`canMove` by panel and session, `watchSaved`), `panelHosted`/
`onPanelHostChange`, `onBeforeRemoval`, `showConversation`, `openPanel` and the tool renderer's `sessionId`,
`toolCallId` and `arrived`. The tab lists every notebook the lesson saved (`watchSaved` reads the saved
results of the plugin's own tools, also those above **Load previous messages**); a `LessonItem` per notebook
outlives its card, which attaches to and detaches from it, and without a card it only runs in the tab.
An item owns its parked frame (`owner`), and every frame it lets go of ends its kernel. A notebook has one running frame: in its card
(`mountNotebook`) or in the tab, moved with the parking lot (`keep("move")`, then the new instance resumes
the parked frame) so state survives where `moveBefore` exists and a move reloads where it does not, never a
second copy. A card starts a notebook by itself only when it arrived while the lesson was watched; others
wait for **Load notebook**. A loaded notebook scrolled far away is parked (one at a time, 60 s), then
stopped; the lesson server ends that page's kernel at once (`POST lh-api/end-session/<id>`, authenticated,
only once the page's connection is gone) instead of after `sessionTtlSeconds`. The tab fills the panel
(`fillHeight` sizes it from the panel's scroll area). Code sessions' Marimo tab is unchanged.

### Notebooks in Code sessions

The same plugin offers Code agents one tool, `marimo_show_notebook(path, title)`, and the **Marimo**
tab of `code` sessions. It uses only the public API above (`register_tools(["code"])`, `code_call`,
`registerPanel`, `announceItem`, `keep_alive`, `window_open`, `session-deleted`, `existing_sessions`);
core knows nothing about notebooks. Lessons and practice keep their venv, offline guard, layout errors,
12 s limit, tools and prompts.

- **Tool** (`code_notebooks.py`, `CodeNotebookService.show`). It refuses while **Trust local Python
  execution** is off (the message says Settings → Plugins → Marimo Visualizer). The path must resolve
  inside the session's project folder (symlinks followed), be a UTF-8 `.py` file of at most 200 KB.
  The source is checked by the project server (syntax, marimo lint, layout rules as warnings, a real
  run of at most 60 s); on success a copy is saved for the session (`code_store.py`: `code-notebooks.json`
  and `code-notebooks/<id>-v<revision>.py`, one record and one copy per project file) and published
  on the server. The order is stage the copy, publish it, then list it and delete the older copy, so a
  failed publish changes nothing. A failed check changes nothing and the error names the stage,
  the line and, for `ModuleNotFoundError`, the package to install in the project. A session keeps at
  most 50 notebooks; updating one is always allowed. Copies are deleted with the session
  (`session-deleted`, and at activation for sessions deleted while the plugin was off). One lock per
  file serializes its checks and Reloads; one lock per session serializes saving, serving and deleting,
  and a deleted session saves nothing after its check. A failed Reload writes its error to the
  notebook's current record (never an older copy of it), and nothing at all if it is gone.
- **Project servers** (`project_servers.py`, `ProjectServers`). One `server/main.py project …` process per
  project folder, started on first use. With a working `<project>/.venv` and `uv`, the command is
  `uv run --no-project --python <project>/.venv/bin/python --with marimo==<pinned> -- python -I …`: uv
  layers marimo on top of the venv in a cached overlay and never syncs, locks or creates anything in
  the project (a real test hashes a uv project and a plain `.venv` before and after). Without a venv
  or without uv, the server runs in the plugin's own venv (`Runtime.ensure_environment`) with its
  approved packages, and the tab and the tool result say so. The project folder is the working directory
  and is put on the import path; the offline guard is never imported, so live notebooks may use the
  network and start processes; children get the plugin's filtered
  environment (no credentials, no `VERSTEHEN_*`). `server/project_app.py` serves each published copy
  at `/n/<token>/` (one 256-bit token per notebook and server run, constant-time lookup, an unknown token
  a bodiless 404, no cookie, `no-referrer`, `no-store`); its private API sits under `/r/<capability>/lh-api`
  with the secret header. The validators run in the project folder without a warm standby. Publishing
  the revision that is already served changes nothing. A newer revision (or an unpublish) retires the
  old app: its open websockets end with close code 1012 and its marimo sessions are closed, so a page
  reconnects to what replaces it, and a retired page no longer counts as open. The host's httpx logs
  every request URL at INFO, so `runtime.py` puts a filter on the `httpx2` logger that replaces
  `/r/<hex>` and `/n/<hex>` with `<hidden>`; it covers the lesson server's private routes too.
- **Lifetime.** `ProjectServers.supervise` polls each server's `/lh-api/status` every 10 s: open notebook
  connections (an idle websocket counts) and seconds since the last one closed. While a page is open
  or a check or open is in flight it calls `ctx.keep_alive()`, so a server nobody looks at does not
  hold the backend; at 15 idle minutes it stops the server, unless a check or an
  open is in flight (`ProjectServers.use` counts them, and the server counts a running check as
  activity). Turning trust off
  (`MarimoService.update_settings`), disabling the plugin and stopping the backend stop every project
  server by a `Q` on its stdin, then its process group; a force stop marks the runtime's descendants
  uncertain, like a lesson server. After every stop or unexpected exit (`ProjectServers.watch`) the host
  kills the server's process group and every validator group, which the server lists as files in
  `project-servers/<key>/<run>/validator-groups/` because each validator has a group of its own. Adopting staged packages in the plugin's own environment stops
  the servers that run in it before the old environment is removed (`Runtime.before_environment_removed`). The link is served only on `127.0.0.2` behind the fresh token, so it
  grants no app route, cookie or pane token.
- **Tab** (`assets/ui-code.js`). Lists the session's notebooks (newest first), shows the selected one in a
  frame, **Reload** (the plugin rereads and checks the project file; on failure the last good copy
  stays and the error shows) and **Open in browser** (it asks the plugin for the notebook's link, which
  starts the server again if needed, and hands it to `window.open`; if the desktop shell
  refuses it, the tab says so). When the server exits while a notebook is shown, the frame goes
  away and the tab offers **Start again**; it never restarts by itself. There is no Remove action. A notebook an agent shows or updates announces
  `New notebook: <title>` (`code-notebook-new` → `announceItem`). With trust off the tab shows the
  consent card of the lesson cards and **Open Settings**.

The `marimo` verify flow checks consent, reload and disabling with the fake teacher. To exercise
a real notebook with the same scripted teacher, run
`VERSTEHEN_VERIFY_MARIMO=1 make verify FLOW=marimo`. This opts into downloading packages and
executing the checked-in Python example in the flow's temporary data directory.

The notebook record retains LearnHarness's optional `forkOf` provenance when read or updated.
LearnHarness transfer copies revision files and records without changing plugin settings or trust.

## How it works

- **Local frames.** A plugin view can embed an HTTP server on `127.0.0.2`. This separate
  loopback address keeps the desktop cookie off frame requests. See [plugin authoring](../plugin-authoring.md#embedding-a-local-web-app).
- **Layout.** A plugin's `dist/` folder holds what runs: `manifest.json`, `backend/` (a Python package,
  optional `vendor/`), `main.js`, `styles.css`, `assets/`. Core code ships under `core_plugins/<id>/`
  inside the app. Community code lives under the data directory. `plugins/<id>/data/` is the plugin's
  own folder and survives updates and disabling. A symlink anywhere in a package is refused: `dist/`,
  `backend/` and everything under it, `main`, `styles` and the `assets` root.
- **Discovery** (`PluginService.discover`, at startup and on **Refresh**): validate each manifest
  without importing anything; a package that cannot run is listed `invalid` with the reason. New
  plugins start disabled. Core IDs are reserved even when the bundled files are missing. A plugin whose code is imported or running is not rescanned: changed
  code needs an app restart, and Refresh marks a running plugin whose package changed or was
  removed (a hash of `dist/` taken at activation, ignoring `__pycache__`) with `Restart required`.
  The queued work of a plugin (`InstalledPlugin.queued`) owns its registry entry: Refresh neither
  replaces nor deletes it, and a queued task acts only if its plugin is still the registered one.
- **Enable state** is `plugins-state.json` (`enabled: {id: bool}`, literal booleans only; a file
  that is unreadable, not UTF-8, or invalid is reported on the Plugins page and never rewritten).
  Enabling saves the choice and returns at once with status `activating` (`plugins-changed` is
  published then and again when the activation settles); the switch stays usable, so disabling
  cancels a pending activation. Disabling runs the cleanups (newest first) and keeps `data/`. Starts and stops of one plugin are
  serialized by a per-plugin lock and converge on the latest saved choice: an activation that finds
  the plugin disabled meanwhile closes its own context instead of publishing it. A failing `activate` or cleanup
  marks only that plugin `failed` with the error.
- **Backend activation:** a plugin being started is `activating`. On first admission (`plugin.revision is None`),
  `snapshot_package` re-validates `dist/` (checking compatibility, entries, and symlinks without running plugin code),
  then hashes the package and collects public files (`main`, `styles`, `assets/**`) in the same walk.
  Public bytes are read once and included in that hash. Special files such as named pipes are refused. `load_backend`
  imports the package once per process and immediately pins `module`, `revision`, and `files` together (so even if
  `activate` fails, Refresh detects on-disk edits with `Restart required` and re-enabling never mixes a v1 module
  with v2 frontend bytes). `vendor/` goes on `sys.path` while the plugin runs, then `activate(ctx)` runs: the import
  and a synchronous `activate` run in a host-tracked worker task (`InstalledPlugin.worker`, awaited before any re-enable
  or shutdown `forget_backend`, and running any late-returned or late-registered `ctx.cleanup` if cancelled while `activate`
  was running; `ctx.emit` hops back to the loop and re-checks `closed`), an `async` one on the loop (it must not block); a
  returned function is a cleanup, and a late `ctx.cleanup(fn)` after the context closed runs `fn` immediately as a tracked
  late cleanup (awaited before re-enabling or shutdown) instead of throwing. MCP toolsets are started right after `activate`,
  so one that cannot start fails the plugin.
- **The bridge.** `@ctx.expose` functions are called by `POST /api/plugins/{id}/call/{name}`: JSON
  in (the function's one parameter), JSON out; an error is a 500 `{error}`, a non-JSON result a
  422, a stopped plugin a 409. Synchronous `@ctx.expose` handlers run in a worker thread (`asyncio.to_thread`) inside
  the context's operation boundary, so they do not stall the event loop and disabling returns 409 immediately. The frontend's `ctx.backend.<name>(input)` is a Proxy over that
  route. `ctx.emit(topic, data)` becomes a `plugin-message` notification on `/api/events`;
  the frontend's `onNotification(topic, fn)` hears only its own plugin's. `NotificationBridge`
  mounts in the root layout (`routes/+layout.svelte`, gated off `/pair` in remote mode) so one
  persistent stream serves lessons, graph, plugin views, and `/settings`. `onResync` fires only
  when that stream reconnects after a drop. `ctx.on("turn-settled", fn)` observers run after a teaching or practice turn
  is saved (skipped when `event.kind == "chat"` on both backend and frontend), fenced inside `context.operate` (with sync observers in a worker thread) so disabling cancels
  an observer in flight and skips remaining observers; the frontend's `onAppEvent("turn-settled", fn)` follows the same notification (sync and async listener errors on `onNotification`, `onResync`, and `onAppEvent` are caught and logged).
- **Agent hooks** (`PluginService.toolset_for(agent, session_id)`, called by `build_agent` once per
  turn for the agent that turn runs, `None` when no plugin registered anything for it). Targets:
  `prober`, `teacher`, `practice` (the practitioner), and `chat` (the general chat agent). Tool factories receive
  `PluginTurnContext(session_id, agent)` and return tools; toolsets are added as they are. Each
  plugin is one `PluginToolset` (a `WrapperToolset`) and all plugins one `PluginToolsets` (a
  `CombinedToolset`, `plugins/toolsets.py`), the only toolset the agent gets from plugins, in id
  order. `for_run` and `for_run_step` reach every plugin's toolsets, and the turn lists and calls
  the ones they resolve. **Instructions** are not part of the prompt text: `PluginToolsets.get_instructions`
  returns each admitted plugin's `register_instructions` text, and Pydantic AI sends them with the
  agent's own (the Claude Code transport sends them in its system prompt like any other). Each text
  gets the `---` section separator in front, as the composed prompt sections have.
- **Admission.** As in LearnHarness, a plugin is admitted whole or not at all. At the turn's first
  tool listing (`PluginToolsets.admit`, shared by every copy of the toolset through a `PluginTurn`)
  each plugin in id order is listed once; one whose factory raised, whose listing raised, or that has
  a tool name from `plugins/reserved.py`, including `invalidate_assessment` (every built-in tool name for every role, setting and
  provider; a test builds the real tools and fails if one is missing) or an earlier admitted
  plugin's, adds no tools and no instructions to that turn and gets `Added nothing to a <agent> turn:
  …` in `PluginInfo.warnings`; a clean later turn clears it. Admission and name ownership do not
  change during the turn: a later listing that fails offers no tools but keeps the plugin admitted.
- **Fencing.** Each listing and call is an operation of the plugin's `PluginContext`. Disabling
  cancels the operations in flight and waits for them before running cleanups, so an MCP process is
  gone when disable returns. A listing or call that begins after the plugin stopped, or whose
  result arrives after, is dropped: no tools are offered and the call is a failed tool result
  (`Plugin <id> is no longer running`). Exposed bridge calls are operations of the context the call
  captured, so disabling cancels them first and a call that finishes after the plugin stopped is a 409.
  `PluginToolset.for_run` and `for_run_step` also run inside the boundary: a failure drops the
  plugin from the rest of the turn with a warning. A run enters only the leaf toolsets `for_run` made
  new (recursively unwrapping `CombinedToolset` and `WrapperToolset`), not the plugin's own (the context
  owns those, so an MCP process is never double-entered and stops with disable); run-owned toolsets are
  also closed on mid-turn disable and any `__aexit__` error is contained at the plugin boundary.
  Synchronous tools and synchronous `@ctx.expose` handlers run in a worker thread and are not forcefully
  interrupted by disable: the late result is discarded (409 for bridge calls), and the plugin should keep
  them quick (LearnHarness is cooperative only too).
  Teardown is shielded: cancelling `close` again does not cut the cleanups short, callback-raised
  `CancelledError`s are recorded as cleanup failures without aborting remaining cleanups, and a cleanup's
  error stays on the plugin until its next activation.
- **Tool boundary.** A plugin tool that raises is logged on the plugin and returned to the model as a
  failed tool result (`Tool <name> failed: …`, also shown as a plugin warning); the turn goes on.
  `ModelRetry`, `ToolFailed`, deferral and cancellation pass through.
- **Frontend activation.** `PluginHost.sync()` (serialized) reads `/api/plugins` and reconciles
  without waiting for any activation: a new active plugin with `main` gets a runtime at once and an
  activation queued behind its earlier activation or cleanup (one queue per plugin, so a slow plugin
  holds up only itself). The activation adds the `styles` link, imports `/api/plugins/{id}/files/{main}`
  and calls its `activate(ctx)`. A plugin that throws, or whose module has no callable `activate`,
  fails alone (`runtime.failure`, shown in Settings). Disabling aborts `ctx.signal` and drops the
  registrations immediately, then runs cleanups newest first on that queue. Everything on `ctx`
  is bound to the activation: `ctx.backend` calls carry the activation's signal and reject if the
  activation ended meanwhile (also when the reply arrives late), registrations, `ctx.app` navigation,
  and `onResync` from an ended activation throw, a late `ctx.cleanup(fn)` runs `fn` right away and is
  awaited before re-enabling, and `ctx.ui` widgets are also disposed
  when the activation ends. A widget listens to its own signal and the activation's and detaches both
  however it ends (dismissed, disposed, or either signal aborted).
- **Tool calls in the thread.** A tool call whose name is not a built-in tool (`built-in-tools.ts`,
  the same list as `plugins/reserved.py`) renders as a collapsed card that expands to its input and
  result or error, also after the plugin is removed. Built-in tools keep their own rules.
- **Surfaces.** A **view** renders in the host's viewport at `/plugin/{id}/{view}`; the host draws
  the top bar. An **action** is registered, then **placed**: `sidebar` (under Knowledge graph),
  `graph` (the graph strip), or `top-bar` for chosen session kinds (`teaching`, `practice`, `chat`) or for
  the plugin's own views. A failing action shows a dismissible banner. **Settings** is a per-plugin
  page under Settings → Plugins (`?section=plugins&plugin=<id>`): `{ rows }` (returning a
  `{ update, dispose }` handle that updates rows in place) or `{ mount }` (returning an unregister
  function). Each mount of a view, dialog, or custom settings page gets its own child container;
  the host logs a cleanup that throws or rejects, also one returned after the surface was closed.
- **Served files.** `GET /api/plugins/{id}/files/{path}` serves only the manifest's `main` and
  `styles` and anything under `assets/`, of an active plugin, each segment a plain name, from the
  bytes snapshotted when the plugin was first admitted in this process. Every request still re-checks
  the plugin folder, `dist/`, and each segment on disk for symlinks and that the resolved file stays
  inside `dist/`. The manifest refuses a `backend` folder named `assets`, `manifest.json`, or the
  `main` or `styles` entry.
- **Startup and shutdown.** Discovery is synchronous and quick; persisted activations then run as
  host-owned tasks, so a slow or hanging `activate` never delays the API (the plugin shows
  `activating`, and `plugins-changed` is published when it settles). Disabling or shutting down
  cancels an activation in progress and closes its context, entered toolsets included. A plugins
  folder that cannot be read (say a regular file) is reported as `PluginList.error` on the Plugins
  page and the app starts. On shutdown the session runtimes stop first, so no running turn can call
  a plugin's tool after its cleanup. **Refresh** takes each plugin's lock before replacing or
  keeping its package and reads the enable choice inside it, so a concurrent disable always wins.

## Data and events

| What | Where |
|---|---|
| Enable choices | `<data dir>/plugins-state.json` (not synced) |
| Core plugin code | `core_plugins/<id>/dist/` inside the app |
| Community code and all plugin data | `<data dir>/plugins/<id>/dist/`, `…/data/` (not synced) |
| Routes | `GET /api/plugins`, `POST /api/plugins/refresh`, `PUT /api/plugins/{id}/enabled`, `POST /api/plugins/{id}/call/{name}`, `GET /api/plugins/{id}/files/{path}` |
| Notifications | `plugins-changed` (list or status changed: refetch `/api/plugins`), `plugin-message` (`plugin_id`, `topic`, `data`) |

Plugin tool calls are saved in the transcript like built-in ones; an old session reads the same
after its plugin is removed.

## Collaborators

`session/turns.py` is the only caller of `toolset_for`; `app.py` builds `PluginService` before
`TurnService` and passes it `publish` callbacks for `plugins-changed` and `plugin-message`, as
`jobs` gets `wake_session`.

## Traps

- **Changed plugin code needs a restart** (the backend module and served public file bytes are
  pinned on first activation, and Python backends import directly from `dist/<backend>/` in-process
  so lazy Python imports read from `dist/` on disk; `main.js` is imported once per window and cached
  by the browser until reload, and Refresh warns `Restart required` when `dist/` changes on disk).
- **Shared Python process and `vendor/`.** `backend/vendor/` appends to the shared process `sys.path`
  and `sys.modules` across plugins while the plugin runs; if two plugins need conflicting versions of
  a dependency, vendor it under a plugin-private package name.
- **MCP servers in the packaged app.** `sys.executable` there is the `verstehen` binary, so an MCP
  toolset should run an external command (`npx`, `uvx`, a binary), not a Python script.
- **Pydantic AI 2.70:** MCP is `pydantic_ai.mcp.MCPToolset` over `fastmcp-slim`; `MCPServerStdio` no
  longer exists. PyInstaller does not see `mcp`/`fastmcp` imports, so `verstehen.spec` collects
  them while excluding `mcp.cli` (whose `cli.py` calls `sys.exit(1)` without optional `typer`).
- **`practice` means the practitioner;** a session's `kind` is `teach|practice|chat` in the API,
  `teaching|practice|chat` in plugin placements (`chat` supports agent hooks and `top-bar` actions,
  while `turn-settled` observers remain teaching/practice-only). All 11 built-in Chat tools are listed in
  `plugins/reserved.py` and `built-in-tools.ts`.
- **`{@html}`** is used once, in `plugin-icon.svelte`, for trusted SVG from the plugin.

## MCP Servers plugin

It is the one plugin core knows: the Chat agent's `read_mcp_servers` and MCP settings proposals
read and write it only through `plugins/mcp_servers.py`, which calls the running plugin's exposed
functions and validates with its settings models. `read_mcp_servers` is offered only when the plugin
is running at turn setup and refuses if it stops mid-turn; MCP proposal items are refused without
the running plugin.

The [MCP Servers plugin](../../backend/src/verstehen/core_plugins/mcp-servers/README.md) is built
into the desktop app. An earlier manual installation keeps its enable choice and server settings.
Its settings page lets the learner switch servers via a chip strip, paste either a shell command
or a README `mcpServers`/`servers`/command JSON snippet (with a live parsed preview and auto-filled
server name and environment variables), manage environment variables as key/value rows, and inspect
real server errors plus collapsible captured stderr on failed `test_connection` calls. Discovered
tools are assigned in a 4-column agent matrix (**Prober**, **Teacher**, **Practice**, **Chat**)
with per-column select-all/indeterminate headers applying across the current tool catalog (matching
the `n/total` counts, not only filtered rows), 2-line clamped expandable descriptions, a
zero-tools warning banner, and saved launch settings and selections in `mcp-servers/data/servers.json`.
Tool discovery lists metadata without invoking tools.

On each agent run, the plugin resolves the saved configuration into run-owned toolsets and
starts only the servers with tools selected for that agent. A server that fails to start or list
tools contributes none that turn. The child processes close with the run or on plugin disable.
Names are scoped by server so two servers can offer the same tool name. Saves replace the settings
atomically and affect subsequent runs.

## Drawing Pad plugin

The [Drawing Pad plugin](../../backend/src/verstehen/core_plugins/drawing-pad/README.md) is a
built-in desktop core plugin (starting disabled). When enabled, its Python backend runs an
in-process Starlette/uvicorn server on `0.0.0.0` (ephemeral port by default, configurable in
Settings → Plugins → Drawing Pad) serving a self-hosted offline Excalidraw bundle built from
`app/drawing-pad/` into `core_plugins/drawing-pad/dist/pad/` (kept outside `dist/assets/` so the
host does not snapshot it into memory).

A top-bar action on Teaching, Practice, and Chat sessions opens a QR dialog with a persisted secret
token (`token.json` with `0o600` permissions, rotatable via **New link**), live connected-pad count
(`pad-clients-changed`), and LAN IP selector (remembering the last chosen host in `localStorage`).
The static pad shell loads on `/` while all `/api/*` routes remain strictly token-protected; the
tablet stores the token in origin-scoped `localStorage` (`verstehen-pad-token`) so reloads and
bookmarks keep working across restarts without leaking the token to other ports on the same host.
On link rotation, the server emits `event: expired` on SSE and the tablet offers an in-app
**Reconnect** dialog that preserves the current canvas and send target. Reconnecting to the
same server refreshes saved drawings and saves the active preferences with the new token.
A new IP or port opens the new address. The tablet keeps its SSE stream open only while the tab is visible
(preventing background tabs from exhausting browser HTTP/1.1 connection slots), applies end-to-end
timeouts to `/api/send` and storage requests, and auto-saves unsent drafts (with embedded image
files) locally. When the tablet POSTs an exported PNG to `/api/send`, the backend emits
`drawing-received` (and exposes `list_pending` so desktop `onResync` drains any waiting drawing
after a brief stream drop), the desktop frontend fetches the PNG and calls
`ctx.app.attachSessionImages`, and acknowledges the result back to the waiting tablet request.

The pad's **Send to** menu travels as `X-Drawing-Pad-Target`. The lesson layout registers the one
image attacher and routes by target: `lesson` goes to the open Question Dock or Practice Dock, else
the composer; `side-chat` opens the Side chat tab and attaches there
(`SessionController.attachToSideChat`); `notes` saves the PNG beside the active note and inserts it
(`SessionNotesController.insertImages`) at the editor's cursor, or at the note's end when the cursor
was never placed or no editor is mounted.

Figures also go the other way. The plugin registers a sender (`ctx.app.registerDrawingPadSender`)
with `drawingPad` (`lib/plugins/drawing-pad-link.svelte.ts`), and while one is registered, figures,
Mermaid diagrams, and zoomed message images show `send-to-pad-button.svelte`. `push_to_pad` sends the
item to every pad connected to the token-protected SSE stream `GET /api/events` and returns how many
there are; nothing is queued, so with no pad open the button says to open one. Rotating the link ends
the open streams. `app/drawing-pad/figures.js` places the item beside existing elements: images
locked, Mermaid as editable shapes, or as a locked picture for math or types Excalidraw cannot convert.

`drawingPad` is separate from `PluginHost` because the host's Markdown widget renders Mermaid blocks;
importing the host from a block would be a cycle.

The pad also persists preferences, Excalidraw's built-in Library, and named saved canvases on the
desktop under the plugin's `data/` directory (`storage.py`: `prefs.json`, `library.json`, and
`drawings/<id>.json`) via token-protected routes (`GET /api/state`, `PUT /api/prefs`,
`PUT /api/library`, and `/api/drawings`). The webpage restores saved settings, library items, and
any unsent local draft on load, debounces preference updates, offers a **Saved** slide-over drawer
(**Save**, **Save as**, **Open**, **Template** as a detached copy, and **Delete**), and includes an
immersive **Fullscreen** mode that hides the top bar (and requests browser fullscreen when
supported) while keeping a bottom-center floating pill with connection status, **Saved**, **Clear**,
**Send to**, **Send**, and **Exit fullscreen**.

## Tests

`backend/tests/plugins/` (`test_discovery.py`, `test_lifecycle.py`, `test_bridge.py`,
`test_agent_hooks.py`, `test_mcp_servers.py`, `test_drawing_pad.py`, `test_marimo_*.py`,
`test_local_frames.py`) with fixture plugins in
`backend/tests/fixtures/plugins/`; `app/src/lib/plugins/**/*.test.ts`; flows in `app/verify/plugins/`
(`plugins-tool`, `marimo`, `drawing-pad`, `drawing-pad-targets`). Set
`VERSTEHEN_MARIMO_PYTHON` to an external interpreter with the plugin dependencies (including
Marimo 0.25.2) when running `make check-backend AREA=plugins SLOW=1` for the real server cases.
The desktop packaging smoke check enables only the plugin in a temporary profile, with notebook
execution still off, and waits for its first settings response.
