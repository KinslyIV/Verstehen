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
   backend stays up while the page is open and for 15 minutes after. A new served copy (each has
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
   plugin, trust, or the backend.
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

## Delivery

1. HTML demos: `show_demo`, storage and migration, Demos tab, Code prompt, both MCP servers.
2. Plugin panel API and Code agent tools, then Marimo: project servers, file-based notebooks, tab.
3. Demos tab in lessons (approved 2026-12-31): Teaching sessions list their HTML demos in the Demos
   tab, shown once the lesson has one. The demos stay in the conversation as in LearnHarness. Chat and
   Practice do not make demos.

Both PRs need tests for their failure paths, verify flows with screenshots, feature-map entries,
plugin-authoring docs for the new API, and a check in the installed app with a real project.

## Evidence

On 2026-12-30, `uv run --with marimo==0.25.2` (uv 0.14.0) imported marimo, a project package and a
local module from a uv project and from a plain venv. Neither venv gained marimo.
