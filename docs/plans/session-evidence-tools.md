# Plan: Saved Session Evidence Tools (`query_sessions` + `grep_sessions`, PR 3 of 3)

Approved 2026-12-17 on branch `feat/session-evidence-tools` (off `origin/dev`).
Spec commits: LearnHarness `532e7d2a` ("Let main learning agents query saved session evidence") and `49deacd5` ("Search saved sessions with grep_sessions").
User decision (Option A): expose saved **Teaching (`teach`) and Practice (`practice`)** sessions only, matching LearnHarness's exact schema and prompt wording (exclude `chat` and `code` sessions).

## Tasks

### 1. Read-only Session Evidence Projection, SQL Runner, and Grep Engine
- **Files:**
  - New module under `backend/src/verstehen/teaching/session_evidence/` (or `backend/src/verstehen/teaching/session_query.py` + `session_grep.py` — keep it simple and follow `AGENTS.md` package/import-linter boundaries: `api -> session -> features -> agents -> store`).
- **Behavior (matching LH `532e7d2a` & `49deacd5`):**
  - Read saved `teach` and `practice` sessions, their transcript entries, and their side-chat exchanges from Verstehen's SQLite store (compaction does NOT remove original saved evidence).
  - Project them into an isolated in-memory SQLite database with the three exact LearnHarness tables:
    - `sessions(session_id, title, kind, created_at, updated_at)`
    - `events(session_id, message_index, part_index, message_id, at_ms, kind, text, context, tool, call_id, node_id, question_type, pose_message_index, pose_part_index, options_json, choices_json, other_text, thinking, reading_thinking, correct, dont_know, dismissed, confidence, reveal_text, outcome, rung, miss_class)` — kinds: `learner_text`, `tutor_text`, `question`, `answer`, `problem`, `work`, `outcome`.
    - `side_messages(session_id, thread_id, message_index, message_id, at_ms, role, text, anchor_message_id, anchor_part_id, anchor_block_index)`
  - **`query_sessions(sql)`**:
    - Validate and run exactly ONE read-only SQLite `SELECT` statement (optionally with `WITH`), enforced via SQLite authorizer / read-only mode so no writes, PRAGMAs, ATTACH, or access to real DB tables is possible.
    - Enforce row limit, output byte limit (~32 KiB), and execution timeout (via `set_progress_handler`), returning `{ columns, rows, coverage, truncated }`.
  - **`grep_sessions(pattern, literal=False, ignoreCase=False, session_id=None, limit=20, context=0)`**:
    - Search the same projected evidence (`events.text`, `context`, `other_text`, `thinking`, `reading_thinking`, `reveal_text`, decoded labels in `options_json`/`choices_json`, and `side_messages.text`), at most first match per field per row, in deterministic order, with ≤500-char snippets, optional adjacent context rows (0–2), exact coordinates (`table`, `session_id`, `message_index`, `part_index`/`thread_id`, `field`, `offset`/`entry_index`), `coverage`, `truncated`, and 32 KiB total output cap + timeout/cancel handling.

### 2. Tool Registration, Prompts, Settings, Sync Migration, and Frontend
- **Files:**
  - `backend/src/verstehen/teaching/prompts/shared/18-saved-session-evidence.md` (and prompt segment registry / composition — included ONLY when `session_tools` is enabled, matching LH `532e7d2a` / `49deacd5`). Also check LH's small updates to `17-learning-evidence.md`, `prober/10-probe-doctrine.md`, `teacher/10-planning.md`, `practice/00-base.md`, `practice/10-doctrine.md`.
  - `backend/src/verstehen/store/settings.py` (add `session_tools: bool = True` under `agent` / tools settings, matching `graph_tools` pattern) + empty sync-guard migration (`0026_session_tools.sql` + `migrations.lock`, renumbered if PR 2 merges first).
  - `backend/src/verstehen/session/turns.py` (or tool assembly): register `query_sessions` and `grep_sessions` on **Prober, Teacher, and Practitioner** when `session_tools` is enabled (not on Chat or Code), and reserve both tool names in built-in tool names so plugins cannot clash with them.
  - `app/src/lib/teaching/built-in-tools.ts` (add `query_sessions` and `grep_sessions` to built-in tool names and working-status labels if applicable).
  - `app/src/lib/components/settings-tools.svelte` (add **Session tools** switch under Settings → Tools, on by default, synced).
  - `app/src/lib/api/schema.d.ts` (regenerated via `uv run --project backend python tools/api_types.py`).
- **Tests & Verify:**
  - Backend pytest tests (`teaching`, `session`, `store`, `sync`, `plugins`) covering projection of teach/practice sessions (excluding chat/code), `query_sessions` SQL safety (read-only enforcement, multi-statement refusal, timeout, truncation), `grep_sessions` regex/literal/case/context/caps, tool gating by `session_tools` setting, prompt inclusion/exclusion, plugin name reservation, and settings sync.
  - Frontend Vitest tests for `settings-tools.svelte` and `built-in-tools.ts`.
  - Extend `app/verify/shell/settings.flow.ts` (or a teaching flow) to verify the **Session tools** toggle in Settings → Tools and inspect the screenshot.

## Verification
- Scoped `make check AREA='teaching session store sync plugins shell'` during implementation.
- Scoped `make verify FLOW='settings'` (and any touched teaching flow) with screenshot inspection.
- Review by **Claude Opus 5.5 (high)** (`claudeAgent`).
- Update `docs/status.md`, `docs/roadmap.md`, `docs/feature-map.md`, and relevant `docs/architecture/` docs before opening PR 3 into `dev`.
