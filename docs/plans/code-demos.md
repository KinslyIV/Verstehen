# Demos from Code agents

Approved by the user on 2026-12-30. LearnHarness has no Code sessions and no plugin
side panel, so all of this is Verstehen-only.

## Overview

Agents in Code sessions, embedded or external, can show interactive demos beside the terminal.

- **Core:** a `show_demo` tool for HTML demos and a **Demos** tab in the right panel.
- **Plugin API:** plugins can add a right-panel tab and offer tools to Code agents.
- **Marimo Visualizer:** uses both for its own **Marimo** tab and notebook tool. Core never learns
  what a notebook is.
- **Unchanged:** demos and notebooks in lessons and practice.

```
agent -> show_demo (core)          -> check -> saved copy -> Demos tab
agent -> marimo tool (from plugin) -> check -> saved copy -> Marimo tab
```

## Decided

1. Notebooks: the agent writes a file in the project and passes its path. Verstehen checks it and
   saves a copy. The learner can edit the file and press **Reload**.
2. The Demos tab holds HTML demos only for now. Marimo has its own tab through the plugin panel API.
3. Code session notebooks run in the project's venv. Lessons and practice keep the plugin's venv.
4. The offline guard is off for Code session notebooks. **Trust local Python execution** is still
   required, and the server stays on loopback behind its private URL.
5. A new demo opens the panel only if it is closed. Otherwise its tab gets a dot. Keyboard focus
   never moves. A demo that fails its check never opens the panel: while it is closed, the control
   that opens it (and the header's Demos button) gets the dot until the learner opens Demos.

## New demo notice

Approved by the user on 2026-12-31. When a demo of a Code session that is **not on screen** passes
its check (new, updated, or an unchecked demo that passes once a window opens), the app shows a small
message, "New demo: <title>", with **Open** and a dismiss button, and the session's row in the
sidebar gets a dot until the learner has seen its Demos tab (the same flag as the tab's dot).

- **Open** goes to the session with the right panel open on Demos and that demo selected, from a
  closed panel, another tab, or Demos in the main pane.
- The session on screen behaves as before and shows no message. A demo that failed its check shows
  no message and no dot. A reconnect or page load never replays old demos.
- The message never takes keyboard focus, is announced politely, leaves after about 8 seconds
  (paused while hovered or focused; the dot stays), never covers the composer, the question dock or
  the terminal input, shows the latest per session (at most three), and fits compact mode and the
  phone and tablet tiers. Remote clients get neither message nor dot.
- The message and its state take a session, a label and a panel tab, with nothing demo-specific
  inside, so the Marimo tab can show "New notebook" the same way.

## Behavior

1. **HTML goes through the tool,** as one self-contained document, not a project file. The agent fixes
   it with one before/after edit instead of sending it all again. This also settles that CSS and JS
   are inline.
2. **Which session:** an embedded agent's demo goes to its own Code session. An external agent names
   its project directory, resolved with the existing project grouping, which may create a Code
   session. It works without activating Verstehen for the conversation.
3. **Failed check:** the agent gets the error and nothing replaces the last working copy.
4. **No window open:** the demo is saved as unchecked and the tool returns a private local URL for
   the browser. A small wrapper page holds the demo in a sandboxed frame, so it cannot act as the
   app, and asks a small status route every 10 seconds. Every request restarts the idle timer, so the
   backend stays up while the page is open and for a minute after (longer if kept running). A new served copy (each has
   its own revision) reloads the page; a deleted demo or one that never passed removes the frame and
   says so. The check runs when a window
   next opens. The URL is stable: it works again once an agent call or the app starts the backend,
   if the backend gets its usual port back.
   **List:** newest first; an updated demo keeps its entry. No remove action. Deleting the session
   deletes its demos.
5. **Storage:** demos stay on this device and never sync or reach extraction.
6. **Project server:** one per project, started on first use with `uv run --with marimo==<pinned>`,
   with the project on the import path. It never syncs or changes the project's venv. An open notebook
   keeps it and the backend running. It stops 15 minutes after the last one closes, and with the
   plugin, trust, or the backend (which, not kept running, idles out a minute after its last use).
7. **No venv or no `uv`:** use the plugin's venv, with its approved packages, and say so in the tab.
8. **Notebook check:** the layout rules become warnings in Code sessions, and the run limit rises from
   12 to 60 seconds because imports such as torch are slow.
9. **Missing package:** the error names it. The agent installs it in the project like any dependency.
10. **Plugin panel API:** a name, an icon, the session kinds, and a mount function. `code` becomes an
    agent target for plugin tools and instructions. Those tools join both Code MCP endpoints
    (embedded panes and external agents) and follow the plugin being enabled or disabled.

## Browser link access

- The link is the credential: a random token of at least 256 bits per demo, in the URL path, stored
  with the demo and compared in constant time. An unknown token is a plain 404.
- It opens that one demo, read-only. It never sets or returns the window cookie, the backend client
  token or a pane token, and it grants no other route. The app's own routes keep their cookie.
- The existing loopback host check applies. The route exists only where Code sessions do.
- The demo runs in a frame with `sandbox="allow-scripts"` and no `allow-same-origin`. The wrapper
  sends `Referrer-Policy: no-referrer`, so a CDN never sees the link, and `Cache-Control: no-store`.
- The token stays out of the logs. Deleting the session ends the link.

## Marimo notebooks, as built

Step 2's second half refines the plan above where a live server differs from a saved demo.

- **Tool and tab.** `marimo_show_notebook(path, title)` and a **Marimo** tab with the list, the running
  notebook, **Reload** and **Open in browser**. Calling the tool again with the same project file, or
  pressing **Reload**, updates that entry (one copy per file); a failed check, publish or reload keeps the
  last good copy and shows the error; publishing the revision already served changes nothing, and a
  newer revision ends the old page's connection so it reconnects to the new one. There is no Remove action; deleting the session deletes the copies,
  also when it happened while the plugin was off. A session keeps at most 50 notebooks.
- **Browser link.** `http://127.0.0.2:<port>/n/<token>/`: a 256-bit token per notebook and per server run,
  opening only that notebook, with no cookie, no app route and no pane token, `Referrer-Policy:
  no-referrer`, `no-store`, never in the logs. Unlike a demo's link it is **not stable**: a new
  server run has new tokens, so the agent calls the tool again (or the tab's Reload or **Open in
  browser** starts it). The tool result includes the link only when no window is open
  (`ctx.window_open()`). A page already open in an outside browser keeps its revision until it is refreshed.
- **Server life.** An open notebook, in the app or outside it (an idle websocket counts), keeps the
  server and, through `ctx.keep_alive()`, the backend running; the server stops 15 minutes after the
  last one closes (sooner if the backend, not kept running, idles out first), and at once when trust is turned off, the plugin is disabled or the backend stops.
- **Project environment.** `uv run --no-project --python <project>/.venv/bin/python --with marimo==<pinned>`
  from the project folder: nothing in the project's venv, lock file or `pyproject.toml` changes. A project
  with no working `.venv` (or no `uv`) uses the plugin's own venv and the tab says so.
- **Check.** The same stages as lessons, but layout rules are warnings, the run limit is 60 s and the
  offline guard is off. **Trust local Python execution** is still required.

## Demos tab in lessons, as built

- **Data.** Nothing new is stored or fetched: the tab reads the session's entries (`lessonDemosOf` in
  `jobs/lesson-demos.svelte.ts`). Every delivered demo marker whose page is not empty is listed, so
  demos from before a compaction, from an import, and a demo the teacher built again (a separate
  card, so a separate entry) list as the conversation shows them. A failed or running job has no
  such marker and is not listed. Newest first; no remove action.
- **Where.** Teaching sessions only, once there is one demo, after Notes. No Practice, Chat or Station
  Practice. Remote clients get it too, because lesson demos work there. The Code Demos tab, plugin
  tabs and their notices are unchanged.
- **The tab.** The chooser and the frame are the Code Demos tab's (`demo-chooser.svelte`,
  `demo-frame.svelte` in `fill` mode); the controls (invert, zoom, download) are the card's
  (`demo-controls.svelte`). Send to teacher is `SessionController.sendDemoError`, the same call the
  card makes. Invert is the card's saved setting for that demo, so both copies show it; nothing else
  is shared: each has its own frame and playback state.
- **Memory.** A demo has one live frame, in its card or in the tab (see "One live copy" below); the tab
  holds no HTML of its own, and a frame nobody shows is parked 45 s and dropped.
- **Arrival.** No message shows. A demo that arrives while the learner watches the lesson dots the Demos
  tab (and the panel toggle or header button while the panel is closed) until the tab is in front; with
  the Side panel setting it also opens a closed panel on the tab. The sidebar row gets no dot. A lesson
  opened later makes no dots.
- **Selection.** The newest demo is on show until the learner chooses; the demo on show stays while
  the tab is in front; a demo that arrives while the learner is elsewhere is the one on show on return.

## One live copy of a lesson demo or notebook, as built

- **Rule.** A lesson's HTML demo or Marimo notebook has exactly one live frame, in its card or in the
  side panel. Moving it keeps its state through `moveBefore`; where that is missing it reloads, never two.
  Phone: no **Move to panel**; the demos stay in the conversation, and the phone's Demos or Marimo tab
  borrows the frame while it is open.
- **Setting.** Device setting **Show lesson demos in** (Settings → Appearance, tablet and desktop):
  **Conversation** (default) or **Side panel**, kept like compact mode. Conversation: the card's
  **Move to panel** docks it (at most one per tab; choosing another returns the previous; closing the panel
  returns it; another tab keeps it, parked 45 s). Side panel: every demo is a compact row (**Show**,
  **Move back**) and a new one opens a closed panel on its tab; **Move back** keeps that item in the
  conversation for this visit; an old lesson opens nothing. Placement is not saved across reloads.
- **Marimo tab.** Teaching sessions get a **Marimo** tab once a lesson notebook is saved: chooser (newest
  first), the running notebook, **Move back to conversation**. Built only on the public plugin API. It lists
  every saved notebook (`lessonItems.watchSaved`), also those above **Load previous messages**; one without
  a card on screen opens in the tab, and Move back or closing the tab ends it. A session whose kind has no
  tab (Practice) keeps notebooks in the conversation (`canMove`).
- **Load notebook.** A notebook card starts only on click, except one that arrived while the lesson was
  watched, or one opened by Move to panel, Show or the tab. A never-loaded card is compact. A loaded
  notebook scrolled far away is parked (one, 60 s) and then stopped ("Stopped to save memory. Changes you
  made in it are reset." with **Load notebook**); a docked one in a hidden tab keeps `sessionTtlSeconds`;
  one with keyboard focus, zoomed or docked is never released. HTML demos stay automatic but mount only
  after staying within one viewport height for 150 ms (it was two heights, at once).
- **Kernel.** marimo keeps a closed page's session for `session_ttl` (RUN mode, checked in marimo 0.25.2's
  `session_handler._on_disconnect`). When the plugin lets a notebook go for good it calls the lesson
  server's `end-session` endpoint, which closes only that page's session once its connection is gone.

## Delivery

1. HTML demos: `show_demo`, storage and migration, Demos tab, Code prompt, both MCP servers.
2. Plugin panel API and Code agent tools (built), then Marimo: project servers, file-based notebooks, tab
   (built; see above).
3. Demos tab in lessons (approved 2026-12-31; built, see below): Teaching sessions list their HTML
   demos in the Demos tab, shown once the lesson has one. The demos stay in the conversation as in
   LearnHarness. Chat and Practice do not make demos.

Both PRs need tests for their failure paths, verify flows with screenshots, feature-map entries,
plugin-authoring docs for the new API, and a check in the installed app with a real project.

## Evidence

On 2026-12-30, `uv run --with marimo==0.25.2` (uv 0.14.0) imported marimo, a project package and a
local module from a uv project and from a plain venv. Neither venv gained marimo.
