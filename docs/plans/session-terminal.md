# Session terminal: a shell in Teaching, Practice, and Chat sessions

> Status: planned with the user and approved on 2026-12-02. Built on its own branch off `dev` after
> Code agent 2b (merged in PR #62) and its follow-up PR merge. Terminals: [terminal](../architecture/terminal.md).

## Overview

Teaching, Practice, and Chat sessions get a **Terminal** tab in the right panel (beside Plan, Jobs,
Activity, Side chat), desktop only. One plain shell per session, no Code agent, no extraction.

```
Right panel ── Terminal tab (desktop only) ── reuses lib/code's xterm pane
     │
     ▼
/api/sessions/{id}/terminal (open | reattach | change folder)
     │                                  └── session_terminals(session_id, folder), laptop only:
     ▼                                       migration 0016, never synced, cascade on delete
TerminalService (PTY, reattach, close_session on session delete)
```

- **What you notice:** first open asks for a working folder (native folder dialog) and the session
  remembers it; the shell keeps running across tab and session switches and reattaches with its
  output; it ends when the app quits or the session is deleted; **Change folder…** picks a new
  folder and restarts the shell there; Settings → Terminal appearance applies. Remote clients have
  no Terminal tab.
- **Rewritten:** the terminal routes' Code-only check (`kind != "code"` → 404) becomes "Code layout
  panes, or the session's one drawer shell".
- **Non-obvious effects:** migration `0016` (never synced, so sync is unchanged); every running
  shell is a process until quit; LearnHarness has no terminals (a recorded difference).

## User decisions (2026-12-02)

1. **A plain shell only** (no Code agents, no extraction) in Teaching, Practice, and Chat sessions.
2. **Folder: picked once and remembered** per session on the laptop, never synced.
3. **Lifetime: keeps running** while the app runs, reattaching like Code panes.
4. **Shape: one shell, on the right, as a new Terminal tab** in the existing right panel.

## Tasks (to detail when the branch starts)

1. Migration `0016_session_terminals.sql`, store, sync skip; tests (`store sync`).
2. Routes (open, reattach, change folder), desktop and verification only; `TerminalService` pane
   for a session's drawer shell; tests (`terminal`).
3. Right panel Terminal tab reusing the Code pane component; verify flow
   `session-terminal.flow.ts` (pick a fake folder, type, switch sessions, come back to the same
   output); feature-map entry.
4. Docs: `terminal.md`, `frontend-shell.md`, `decisions.md` (difference from LH), `status.md`.
