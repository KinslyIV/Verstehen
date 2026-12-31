# Agent session context, attached-files tool, MCP search, and unified Code prose storage

Give embedded and external coding agents context about their Verstehen session, attached docs,
folder syllabus, and past sessions (including Code sessions), move attached files out of system
prompts into a read-only tool across all agents, and store embedded Code prose locally like
external conversations.

## Approved scope

1. **`list_attached_files` tool everywhere (no prompt injection):**
   - Teaching and Practice: zero-argument `list_attached_files()` returning the current session's
     direct and inherited sidebar-folder attachments (with portable mapped paths on remote servers).
   - Chat and Code/external MCP: optional `session_id` to inspect another session's attachments;
     omitting `session_id` uses the current session.
   - Remove `## Attached session files`, `AttachedFilesState`, `sync_attached_files`, and
     `[Attached session files updated]` deltas from `turns.py`, `runtime.py`, `rewind.py`,
     `projection.py`, and `antigravity_turn.py` so attaching/detaching files never mutates a
     system prompt or prompt cache.
   - Add `list_attached_files` to `plugins/reserved.py`, `built-in-tools.ts`, and
     `working-status.ts`, and note it in `shared/30-learner-files.md` and `chat/10-tools.md`.
2. **`get_current_session(cwd?)` (Code & external MCP only):**
   - `agent_client.py` forwards `verstehen mcp`'s working directory in `X-Verstehen-Cwd`.
   - Embedded panes identify themselves via their bearer token.
   - Read-only lookup (never creates a Code session) returning `session_id`, `title`,
     `project_folder`, sidebar `folder_id` / `folder_path`, `folder_instructions`, `has_syllabus`,
     and `attached_files`, or `linked: false` when no matching Code session exists.
3. **Expanded read-only MCP & Chat tools:**
   - Expose `read_folder_syllabus` on Code/external MCP (shared with Chat).
   - Add broad `grep_sessions` (searching `teach`, `practice`, `chat`, and stored `code` prose,
     skipping paused external conversations, optional `kind` and `session_id` filters) on both
     Chat and Code/external MCP. Teaching and Practice tutors keep LearnHarness's `teach` +
     `practice`-only `grep_sessions` and `query_sessions`.
   - Extend `read_session` so `kind="code"` returns paginated prose instead of empty.
   - Update `code/10-tools.md` and `chat/10-tools.md`.
4. **Unified local prose storage for embedded Code panes:**
   - Local-only migration `0037_code_agent_messages.sql` (never synced, cascades on session/history
     delete) storing learner and agent prose on embedded `POST /api/code/agent-turn` hooks while
     respecting external pause state.
   - Merge `code_agent_messages` and `external_code_messages` (with unpaused disk fallback) for
     extraction, coverage, graph source excerpts, `read_session`, and broad `grep_sessions`.

## Verification

- Targeted pytest and Vitest checks during each slice; scoped `make check` across touched areas
  (`SLOW=1`) and affected Playwright flows (`session-files-attach-view`, `folder-files-attach`,
  `graph-code-source`, `external-agents-settings`) with screenshot inspection before PR.
- Review by GPT-6.3 Astra medium (ChatGPT - Personal) until clean (up to 4 rounds).
