# Demos from Code agents

Draft. Sections marked **decided** were chosen by the user on 2026-12-30. **Proposed** items need
approval, and no implementation starts before that. LearnHarness has no Code sessions and no plugin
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

1. The agent writes a file in the project and passes its path. Verstehen checks it and saves a copy.
   The learner can edit the file and press **Reload**.
2. The Demos tab holds HTML demos only for now. Marimo has its own tab through the plugin panel API.
3. Code session notebooks run in the project's venv. Lessons and practice keep the plugin's venv.
4. The offline guard is off for Code session notebooks. **Trust local Python execution** is still
   required, and the server stays on loopback behind its private URL.
5. A new demo opens the panel only if it is closed. Otherwise its tab gets a dot. Keyboard focus
   never moves.

## Proposed

1. **Which session:** an embedded agent's demo goes to its own Code session. An external agent's goes
   to the project that contains the file, using the existing project grouping, which may create a
   Code session. It works without activating Verstehen for the conversation.
2. **Failed check:** the agent gets the error. The last working copy stays on screen with the error
   above it, also when **Reload** fails.
3. **HTML check:** the same runner as lesson demos. It needs an open window; without one the tool
   says so and saves nothing.
4. **List:** newest first, one entry per file. Showing the same file again updates its entry. Remove
   deletes the entry and saved copy, never the project file. Deleting the session does the same.
5. **Storage:** demos stay on this device and never sync or reach extraction.
6. **Project server:** one per project, started on first use with `uv run --with marimo==<pinned>`,
   with the project on the import path. It never syncs or changes the project's venv. It stops after
   15 idle minutes, and with the plugin, trust, or the app.
7. **No venv or no `uv`:** use the plugin's venv, with its approved packages, and say so in the tab.
8. **Notebook check:** the layout rules become warnings in Code sessions, and the run limit rises from
   12 to 60 seconds because imports such as torch are slow.
9. **Missing package:** the error names it. The agent installs it in the project like any dependency.
10. **Plugin panel API:** a name, an icon, the session kinds, and a mount function. `code` becomes an
    agent target for plugin tools and instructions.

## Open

- Can an HTML demo use separate CSS, JS and image files, or must it be one file?

## Delivery

1. HTML demos: `show_demo`, storage and migration, Demos tab, Code prompt, both MCP servers.
2. Plugin panel API and Code agent tools, then Marimo: project servers, file-based notebooks, tab.

Both PRs need tests for their failure paths, verify flows with screenshots, feature-map entries,
plugin-authoring docs for the new API, and a check in the installed app with a real project.

## Evidence

On 2026-12-30, `uv run --with marimo==0.25.2` (uv 0.14.0) imported marimo, a project package and a
local module from a uv project and from a plain venv. Neither venv gained marimo.
