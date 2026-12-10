# Status

> One page: where the project is, the next step, and open questions. History lives in git and the
> PRs. Last update: 2026-12-10 (Antigravity in Chat; Code session Files panel and Copy path; folder files; graph labels split between whole characters; adaptive
> question layout and reading position ported).

## Where we are

- **`main` is `v0.3.7`.** Everything in the [roadmap's Done list](roadmap.md#done) is released:
  the teaching loop, practice, the knowledge graph, the Chat and Code agents, plugins, session
  files, the Android app and two-way sync, and the Arch, Android, and macOS builds.
- **`dev` is ahead of `main`** with Code terminal keepalive (PR #86) plus the 2-session live
  cache cap and 10-minute idle eviction timer, the LH catch-up for
  teaching (PR #87), prompts, worker caps and side chat (PR #89), and providers, graph and file
  safety (PR #92), idle memory cleanup (PR #88), the context-update order fix (PR #91), folder
  files (PR #95), and the graph label and adaptive question layout ports (LH `8ff4e990`;
  `a1442fe5`, `f9d51783`, `22c51bdc`, `09d2caa3`).
- **Antigravity in Chat** ([plan](plans/antigravity-chat.md)): a Google Antigravity (`agy`) model
  can be picked for Chat sessions only; `agy` runs the loop and calls our tools over MCP. Built and
  verified offline, including MCP discovery during `session/new`, persistent plugin tool runs,
  bounded Stop/startup, 170-second tool deadlines, compaction reseeding and steering during tool
  execution. Tool-only replies retain final usage and stop reason; account refresh saves the
  post-handshake state, and the model menu omits an empty footer. Full Chat behavior
  with the real `agy` still needs the hand check in the plan; this repair runs no real models.
  Its decisions wait in [decisions](decisions.md#waiting-for-your-review).
- **Folder files** ([plan](plans/folder-files.md), PR #95): a sidebar folder's **Files…** attaches
  folders and files that every Teaching, Practice, and Chat session in it and its subfolders can
  read, live. Its orchestrator decisions wait for your review in
  [decisions](decisions.md#waiting-for-your-review).
- **Code session Files panel & Copy path:** local desktop Code sessions now get a viewer-only
  **Files** right-panel tab (explicit attachments plus inherited sidebar-folder roots, with no Side
  chat, Ask/quote buttons, or Code agent prompt/MCP injection), and all sessions and folder-files
  dialogs have a **Copy path** button on every attached or browsed file and folder.
- **All implementation decisions up to PR #92 were reviewed and kept** on 2026-12-07.
- **Idle cache cleanup:** navigation and hidden windows release global Markdown caches after five
  quiet seconds, before desktop GC; finished turns retain settled caches for reading.
- **PDF viewer memory:** attached PDFs load by URL with safe byte ranges and
  bounded backend streaming. Pages render near the viewport at at most 2× pixel density;
  unloading releases canvases and PDF.js page caches, and closing destroys the document worker.
- **Desktop startup:** a native Qt starting overlay avoids a temporary HTML renderer; Chromium
  disables the Back-Forward Cache and requests one renderer. Offscreen shell checks cover startup,
  failures, DevTools, downloads, and link blocking; live laptop memory remains a hand check.

- **Desktop/backend memory:** the desktop HTTP cache is capped at 8 MiB, unused browser services
  are disabled, and demo checks keep isolated profiles without HTTP caches. Linux Chromium children
  inherit bounded glibc heap defaults; backend Python/SQLite/native cleanup runs every five minutes.
  Live desktop memory savings remain to be measured.

## Next

1. Release `dev` → `main` with green CI (`ci` and `android-debug`), then tag the next version.
2. The [backlog](roadmap.md#backlog): the plan diagram label port and the flaky `graph-canvas` and
   `job-demo` flows.
3. M11b and the [session terminal](plans/session-terminal.md); see the [roadmap](roadmap.md#next).
4. Hand checks on the laptop, listed in [known gaps](roadmap.md#known-gaps): Qt shell memory and
   input, Code sessions, session files, live MCP servers, and a fresh `make verify-live`.

## Open questions

None.
