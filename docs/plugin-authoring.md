# Writing a Verstehen plugin

A short guide for plugin authors. How the host works is in [architecture/plugins](architecture/plugins.md);
the working example is [`backend/tests/fixtures/plugins/hello`](../backend/tests/fixtures/plugins/hello/dist).
Plugins are trusted local code with no sandbox: a backend runs inside Verstehen with access to
your files and network. The API is modeled on LearnHarness's plugin API v1.

## Embedding a local web app

Bind the plugin server to `127.0.0.2` on a free port and use its HTTP URL as the iframe's
`src` in your view. The desktop allows frames on this loopback address. Verstehen uses
`127.0.0.1` for its own window and cookie. Changing only the port would share that cookie.
Authenticate your server separately, for example with an unpredictable per-run URL, and
stop it on plugin cleanup. The frame policy applies to the whole window and does not
check which plugin owns the server.

**Opening a private page in the system browser.** The desktop window opens links outside the app
only when they match a fixed list (`desktop/links.py`). One shape on that list is for private
plugin pages: exactly `http://127.0.0.2:<port>/n/<64 lowercase hex>/`, no credentials, query, fragment
or other path. Serve the page you want opened at that path (the 64 hex characters are your
unguessable token), then call `window.open(url, "_blank", "noopener,noreferrer")`. Any other link is
refused: `window.open` still returns a window, so listen for the `verstehen:link-refused` window
event (its `detail` is the URL) and tell the learner. A plain browser may return `null` instead.

## Package

Install a plugin by putting its built folder at `<data dir>/plugins/<id>/dist/` (the Plugins
page shows the folder), then **Refresh** and enable it. Plugin code changes need an app restart.

```
plugins/<id>/
  dist/
    manifest.json
    backend/__init__.py      optional; may have vendor/ with pure-Python packages
    main.js                  optional ES module
    styles.css               optional; needs main.js
    assets/                  files the frontend may load
  data/                      yours; kept when the plugin is updated or disabled
```

`manifest.json`: `apiVersion` (1), `id` (lowercase-hyphen, the folder name), `name`, `version` and
`minAppVersion` (`x.y.z`); optional `description`, `author`, `backend` (the folder name),
`main`, `styles`. At least one of `backend` and `main`. Anything else invalid is listed with the
reason and never runs.

## Backend

```python
def activate(ctx):  # sync or async; may return a cleanup function
    @ctx.expose
    def greet(name): ...  # the frontend calls ctx.backend.greet("Ada")

    ctx.register_instructions(["teacher"], "Prompt text.")
    ctx.register_tools(
        ["teacher"], lambda turn: [my_tool]
    )  # turn.session_id, turn.agent
    ctx.register_toolset(["prober"], toolset)  # e.g. a Pydantic AI MCPToolset
    ctx.on("turn-settled", lambda session_id: ...)
    ctx.on("session-deleted", lambda session_id: ...)  # a deleted session (see below)
    ctx.emit("changed", {"n": 1})  # frontend onNotification("changed", ...)
    ctx.cleanup(lambda: ...)
```

- `ctx.id`, `ctx.directory` (`dist/`), `ctx.data_directory` (`data/`, created for you).
- Exposed functions take at most one JSON value and return JSON; they may be sync or `async` (sync
  handlers run in a worker thread so they do not block the app). A call still running when the
  plugin is disabled is cancelled (or its late worker-thread result is discarded), and its reply is a 409.
- A synchronous `activate` runs in a worker thread, so it may block; `ctx.register_*`, `ctx.on`,
  `ctx.cleanup` and `ctx.emit` are safe from it. An `async def activate` runs on the app's event
  loop and must not block (use `await`, `asyncio.to_thread` or a sync `activate`). If `activate` is
  still finishing after the plugin is disabled, a late `ctx.cleanup(fn)` or returned cleanup runs
  immediately instead of throwing, and re-enabling waits for it.
- `ctx.register_instructions(agents, text)` also accepts a synchronous function with no
  arguments returning the current text. It runs once at the start of each matching turn.
- Agent names: `prober`, `teacher`, `practice` (the practitioner), `chat` (the chat agent), `code` (the Claude
  Code, Codex and pi agents, see [Code agents](#code-agents)). Hooks only add; a tool whose name
  clashes with any built-in tool or another plugin's tool is refused, and your plugin adds no tools
  and no instructions to that turn (Settings → Plugins shows the warning). A plugin that is disabled
  mid-turn stops at once: its async tool calls in flight are cancelled. A synchronous tool or sync
  `@ctx.expose` function runs in a worker thread and is not forcefully interrupted by disable (as in
  LearnHarness): keep it quick, or make it `async`. A tool that raises gives the model an error
  message; the turn goes on.
- Dependencies and imports: Python backends import directly from `dist/<backend>/` in-process (module-cached;
  changing files on disk while running requires a restart, and lazy Python imports read from `dist/` on disk).
  You can use the standard library, what Verstehen bundles, and pure-Python code in `backend/vendor/`
  (which appends to the shared process `sys.path`/`sys.modules` across plugins — vendor under a
  plugin-private package name if you need isolation from another plugin's dependency version).
  Nothing is installed for you. An MCP toolset in the packaged app should run an external command, not a Python script.

## Code agents

`ctx.register_tools(["code"], create)` and `ctx.register_instructions(["code"], text)` reach the
agents of Code sessions: panes started by Verstehen and external agents, through the one shared
implementation behind both Code MCP endpoints. Lesson tools never reach Code agents and Code tools
never reach the Chat agent. `ctx.register_toolset` refuses `code`.

```python
def activate(ctx):
    async def open_notebook(title: str) -> str:
        """Show a notebook beside the terminal."""
        call = await ctx.code_call()  # call.session_id, call.folder
        ctx.emit("notebook", {"sessionId": call.session_id, "title": title})
        return f"Notebook {title} is open"

    ctx.register_tools(
        ["code"], lambda turn: [open_notebook]
    )  # turn.session_id is None
    ctx.register_instructions(["code"], "Show notebooks with open_notebook.")
    ctx.on("session-deleted", lambda session_id: ...)
```

- **Which session.** `await ctx.code_call()` works only inside such a tool (a call outside one raises).
  It resolves the session as `show_demo` does: an embedded pane is its own session; an external agent
  passes the `cwd` argument that the host adds to every code tool (the project folder, any
  folder inside it), and when it leaves `cwd` out, the folder its `verstehen mcp` bridge reports is
  used. `cwd` is ignored for embedded panes. A tool that declares its own `cwd` parameter is refused.
  Listing tools never creates a session; a call to a tool does, like `show_demo`. Tools that need the
  session must be `async def`. `code_call()` works only while the call runs: a task the tool started
  and that asks later gets the same error as a call from outside a tool.
- **Same rules as other agents.** A tool Code cannot run as written is refused too: one with
  `requires_approval`, an `args_validator` or a `prepare` function, or whose description or schema
  cannot be turned into an MCP tool. A name that clashes with a core Code tool or with another plugin's
  tool refuses the whole plugin for Code agents, with a warning in Settings → Plugins. Enabling and
  disabling change the tool list at once without restarting anything: a call to a disabled plugin's
  tool fails with a message that says so, and a call in flight is cancelled. An MCP client may keep
  the list it read earlier, so a running agent can still try a removed tool and gets that message.
- **Instructions** join the Code prompt when an agent starts (and for external agents as their own
  Code instructions). A pane that is already running keeps what it was started with.
- **`ctx.on("session-deleted", fn)`** receives a session id when a Code or other session is deleted.
  A session deleted while your plugin was disabled (or removed by sync) is not announced: ask
  `await ctx.existing_sessions(ids)`, which returns the ids that still exist, when you activate.
- **`ctx.window_open()`** says whether a Verstehen window is attached right now. A plugin that serves
  pages to an outside browser offers its link only when none is.
- **`ctx.keep_alive()`** counts as activity for the app's idle shutdown. Call it for each request your
  own local server receives for a page open in an outside browser; without it the app may stop while
  that page is in use. It does nothing once the plugin is disabled.

## Frontend

`main.js` exports `activate(ctx)` (sync or async; may return a cleanup). It runs once per window;
`ctx.signal` aborts when the plugin is disabled.

```js
export function activate(ctx) {
  ctx.registerView({ id: 'main', name: 'Title', mount(container, signal) { /* ... */ } });
  ctx.registerAction({ id: 'open', name: 'Open', icon: '<svg…/>', run: (context) => ctx.app.openView('main') });
  ctx.placeAction({ id: 'in-sidebar', actionId: 'open', location: 'sidebar' }); // 'graph' | 'top-bar'
  const settings = ctx.registerSettings({ rows: [...] }); // returns { update({ rows }), dispose() }; or { mount(container, signal) } -> () => void
}
```

- `ctx.registerToolRenderer({ toolName, mount })` replaces the ordinary expandable card for
  a plugin tool. The return value unregisters it. The host passes `mount(container, tool)`
  the call's `input`, optional `result` (`text`, `isError`, `details`), `stopped` and an
  `AbortSignal` named `signal`. Return an optional cleanup. The signal aborts on unmount or
  replacement. The host mounts again only when the values change, not on every session
  refresh. Missing or failed renderers fall back to the ordinary card. Persist small
  JSON values in the Python tool's `ToolReturn(metadata=...)` for `result.details` on replay.
  Keep live server addresses, secrets and temporary state out of the result.
  Register `ctx.onAppEvent('session-leaving', fn)` to move live content before the session
  DOM is detached during app navigation. The handler receives the outgoing session ID.

```js
ctx.registerToolRenderer({
  toolName: 'lookup',
  mount(container, { result, stopped }) {
    container.textContent = result?.text ?? (stopped ? 'Stopped' : 'Looking up…');
  }
});
```

- `ctx.registerPanel({ id, name, icon, sessions, mount })` adds a tab to the right panel of the listed
  sessions (`'teaching' | 'practice' | 'chat' | 'code'`; `code` only on local desktop Code sessions). The
  return value unregisters it. It behaves like a core tab: it can move to the main pane, shows
  its label in a narrow panel, is a screen of the phone's tabs, and is remembered. `mount(container,
  { sessionId, itemId, signal, onSelectItem })` mounts once per session and tab, with the item to show when the
  learner asked for one; `onSelectItem(fn)` tells you when they ask for another while the tab stays
  open, and returns its unsubscribe. A selection made before you register is held (the latest one) and
  delivered when you do; the `itemId` you mounted with is never delivered again; a registration after
  the mount ended is ignored. Return an optional cleanup. The signal aborts when the tab closes,
  moves, the session changes or the plugin is disabled, and the tab disappears with the plugin. A mount
  that throws shows its error inside the tab only.
  The container has the panel's height: `height: 100%` fills it, and taller content scrolls.
- A panel can be `onDemand: true`: its tab is absent from a session until the plugin calls
  `ctx.setPanelAvailable(panelId, sessionId, true)` (and again with `false` to take it away). Use it for a
  tab that only has something to show once the session has produced it.
- `ctx.announceItem({ panelId, sessionId, itemId, label, opens? })` says item `itemId` arrived in the panel's
  tab of session `sessionId`, with the same rules as a new demo: in the session on screen the panel
  opens (only when closed) on the tab with `itemId` handed to the panel, otherwise the tab gets a dot;
  focus never moves. If the session is on screen but its tabs are not known yet (a Code session still
  loading), the item waits up to 10 seconds for the tab, then is dropped. In a session that is not on screen, the side-panel message `label` appears with
  **Open** (which lands on the item) and the sidebar row gets a dot. A backend usually sends the item
  through `ctx.emit` and the frontend announces it from `ctx.onNotification`. With `opens: false` a closed
  panel stays closed and the tab only gets the dot.
- A tool renderer's `mount(container, tool)` also gets `tool.sessionId`, `tool.toolCallId` (one card per call,
  the same across remounts) and `tool.arrived` (the result came in while the session was on screen, not from
  the saved lesson).
- Plugins that show live content in the conversation and in a tab (an iframe that must not restart) use
  `ctx.app`: `lessonItems` (`placement(panelId, sessionId)` is `'conversation'` or `'panel'`, the learner's device
  setting, always `'conversation'` where `canMove(panelId, sessionId)` is false: on the phone, or in a session
  whose kind does not have the panel; `onChange(fn)`; `watchSaved(toolNames, fn)` calls `fn(sessionId, calls)`
  now and on every change with the open lesson's saved calls to those tools that have a result, oldest first,
  also those above the messages the thread shows),
  `showConversation()` (brings the conversation back from a tab shown in the main pane),
  `panelHosted(panelId)` and `onPanelHostChange(panelId, fn)` (whether the panel's tab can be on screen:
  the side panel is open, or the tab was moved to the main pane), `openPanel(panelId, sessionId, itemId?)`,
  and `onBeforeRemoval(element, fn)`, which runs just before the app removes the element or an ancestor
  while it is still on the page: move a live iframe out (`moveBefore`) then, and it keeps running.

```js
ctx.registerPanel({
  id: 'book', name: 'Notebook', icon: '<svg…/>', sessions: ['code'],
  mount(container, { itemId, onSelectItem }) {
    const title = document.createElement('h2');
    const show = (id) => (title.textContent = id ?? 'No notebook yet');
    show(itemId);
    container.append(title);
    return onSelectItem(show);
  },
});
ctx.onNotification('notebook', ({ sessionId, title }) =>
  ctx.announceItem({ panelId: 'book', sessionId, itemId: title, label: `New notebook: ${title}` }));
```

The full example is [`code-notebook`](../backend/tests/fixtures/plugins/code-notebook/dist).

- Placements: `sidebar`, `graph`, and `top-bar` with `sessions: ['teaching', 'practice', 'chat']` or
  `views: ['<view id>']`. An action's `run` gets where it was clicked (`context.sessionId` for a
  session). `ctx.refreshActions()` re-reads `disabled`.
- `ctx.backend.<name>(input)`; `ctx.onNotification(topic, fn)` and `ctx.onResync(fn)` (delivered
  across the whole window, including `/settings`; `onResync` fires when the event stream
  reconnects); `ctx.onAppEvent('turn-settled', fn)`; `ctx.app` (`pathname`, `openSession`,
  `openHome`, `openView`, `openSettings`, `attachSessionImages(files, { target })` with `target` `'lesson'` (default),
  `'side-chat'`, or `'notes'`, resolving to where they went or a `reason`, and
  `registerDrawingPadSender`); `ctx.cleanup(fn)`.
- `ctx.ui` widgets match the app's look: `mountButton`, `mountBadge`, `mountMarkdown`,
  `mountSettingsRows`, `openDialog` (`content` may be an `HTMLElement` or a sync/async
  `(container, signal)` mount returning an optional sync/async cleanup), `openMenu` (each returns
  `{ update(props), dispose() }`). Pass `{ signal }`; aborting it disposes the widget.
  `highlightCode(text, language)` resolves to colored runs `{ text, light, dark }`.
- `ctx.ui.mountSelect(container, props, { signal })` mounts the app's single-choice picker.
  Pass a string `value`, `options` with `{ value, label, disabled? }`, an accessible label, and
  `onValueChange(value)`. Use the handle's `update({ value })` to commit a choice, and use
  `variant: 'ghost'` for toolbar pickers.
- Files load from `/api/plugins/<id>/files/...`: `main`, `styles`, and `assets/` (served from the
  bytes snapshotted when the plugin was first activated).
