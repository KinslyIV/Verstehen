# Status

> One page: where the project is, the next step, and open questions. History lives in git and the
> PRs. Last update: 2026-12-07 (folder files).

## Where we are

- **`main` is `v0.3.7`.** Everything in the [roadmap's Done list](roadmap.md#done) is released:
  the teaching loop, practice, the knowledge graph, the Chat and Code agents, plugins, session
  files, the Android app and two-way sync, and the Arch, Android, and macOS builds.
- **`dev` is ahead of `main`** with Code terminal keepalive (PR #86) plus the 2-session live
  cache cap and 10-minute idle eviction timer, the LH catch-up for
  teaching (PR #87), prompts, worker caps and side chat (PR #89), and providers, graph and file
  safety (PR #92), idle memory cleanup (PR #88), and the context-update order fix (PR #91).
- **Folder files** ([plan](plans/folder-files.md), branch `feat/folder-files`, PR into `dev`): a
  sidebar folder's **Files…** attaches folders and files that every Teaching, Practice, and Chat
  session in it and its subfolders can read, live. Its orchestrator decisions wait for your review
  in [decisions](decisions.md#waiting-for-your-review).
- **All implementation decisions up to PR #92 were reviewed and kept** on 2026-12-07.

## Next

1. Release `dev` → `main` with green CI (`ci` and `android-debug`), then tag the next version.
2. The [backlog](roadmap.md#backlog): the graph label and plan diagram label ports, the adaptive
   question layout (needs a plan), and the flaky `graph-canvas` and `job-demo` flows.
3. M11b and the [session terminal](plans/session-terminal.md); see the [roadmap](roadmap.md#next).
4. Hand checks on the laptop, listed in [known gaps](roadmap.md#known-gaps): Qt shell memory and
   input, Code sessions, session files, live MCP servers, and a fresh `make verify-live`.

## Open questions

None.
