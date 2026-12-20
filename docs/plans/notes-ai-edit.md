# Inline Notes AI

Add an inline AI edit and insertion helper to the desktop Notes tab (Verstehen-only; LearnHarness has no Notes editor).

## Decided behavior

- **Context:** Active note (`before`, `selection`, `after`) by default, plus an opt-in **Include lesson** toggle that sends the session's redacted lesson transcript via Side Chat's redactor (`side_chat_lesson_document`, hiding open quiz/problem answer keys and waiting on any running compaction). Hidden and ignored in Code sessions.
- **Model:** **Cheap** slot by default, with a compact `Cheap / Main` toggle in the popover. `Main` resolves the session's pinned Main model (or the global Main slot for Code sessions / unpinned sessions). Foreground admission; usage logged under role `noteEdit` (included in cost totals, excluded from lesson `Turns`).
- **Triggers & scope:** Works on both selected text (replace) and an empty cursor (insert). Triggered from Crepe's floating selection toolbar, an **AI** button in the Notes top bar beside **Symbol** and **Extract**, and `Ctrl+Shift+K` inside the editor (leaving `Ctrl+K` free for the global composer model menu).
- **Preview, refine & apply:** Streams into a rendered Markdown + KaTeX preview popover (with a **Raw** Markdown toggle), **Stop**, follow-up **Refine** (in-memory turns while the popover is open; nothing saved to SQLite), **Discard** (`Esc`), and **Accept** (applies in one `Ctrl+Z`-undoable ProseMirror transaction, triggering normal autosave; raw text inside code/math blocks).
- **Prompt & isolation:** Built-in system prompt (not in Settings → Prompts). Notes remain isolated from the tutor, Side Chat, and automatic graph extraction. No SQLite migrations or sync changes.

## Tasks

1. **Backend (`providers/resolve.py`, `session/note_edit.py`, `api/session_notes.py`, `api/deps.py`, `app.py`)**
   - Add `"noteEdit"` to `ModelRole` and `ROLE_SLOT` (`"cheap"`).
   - Implement `NoteEditService`: validate input, bound surrounding note context, resolve `cheap` or session/global `main`, check foreground `ProviderPolicy`, optionally wait on compaction and attach redacted lesson context for non-Code sessions, enforce context limit when known, stream a tool-less Pydantic AI `Agent` through `UsageModel` (role `"noteEdit"`, `script_role` `"noteEdit"`, `run_context=None` so Codex thread state is untouched), and cancel cleanly on disconnect.
   - Add `POST /api/files/notes/edit` SSE route returning HTTP 400/404/503 before streaming on refusal, and wire dependencies in `app.py` and `api/deps.py`.
   - Regenerate `app/src/lib/api/schema.d.ts` and add the streaming `streamNoteEdit` helper in `app/src/lib/api/client.ts`.

2. **Frontend (`note-editor.svelte`, `note-ai-popover.svelte`, `notes-panel.svelte`, `(lesson)/+layout.svelte`)**
   - In `note-editor.svelte`: add an AI action to Crepe's floating selection toolbar (`Crepe.Feature.Toolbar`), capture `Ctrl+Shift+K` in `onkeydowncapture`, export `captureSelection()` (serializing Markdown around and inside the selection, plus `inCode` and range), and export `applyEdit()` (single undoable ProseMirror transaction via Milkdown's `parserCtx`, or raw text when `inCode`). Guard against stale ranges if the note changes before accept.
   - Build `note-ai-popover.svelte`: prompt box (`Enter` submit, `Shift+Enter` newline, `Esc` stop/discard), `Cheap / Main` toggle, `Include lesson` toggle (hidden when `!canIncludeLesson`), live rendered Markdown + KaTeX preview (reusing `parseDocumentMarkdown` + `Nodes` and `noteImageUrl`), `Raw` toggle, `Stop`, follow-up `Refine`, `Accept`, and `Discard`.
   - Wire into `notes-panel.svelte` (AI header button, mutual exclusion with `MathPicker`, close & abort on tab switch/reload) and `(lesson)/+layout.svelte` (`canIncludeLesson={!isCodeSession}`).

3. **Tests, verify flow, and docs**
   - Backend tests: `backend/tests/session/test_note_edit.py` covering rewrite, cursor insert, refinement turns, `Cheap` vs `Main` (including Code session global Main), `Include lesson` redaction + compaction wait + Code ignore, `in_code`, size/input/model refusals, and `noteEdit` usage accounting.
   - Frontend Vitest browser tests: extend `app/src/lib/files/note-editor.svelte.test.ts` and add `app/src/lib/files/note-ai-popover.svelte.test.ts`.
   - Playwright verify flow: `app/verify/session/notes-ai-edit.flow.ts` + `app/verify/scripts/notes-ai-edit.json`, inspecting screenshots of preview, raw view, and applied edit.
   - Update `docs/status.md`, `docs/architecture/session.md`, `docs/feature-map.md`, and `docs/decisions.md`.
