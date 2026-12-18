# Plan: Images in Question Answers & Practice Work (PR 2 of 3)

Approved 2026-12-17 on branch `feat/dock-clipboard-images` (off `origin/dev`).
Spec commit: LearnHarness `39c16180` ("Paste clipboard images into the chat box, answers and practice").
Deliberate difference from LH (user decision, Option A): both Question Dock and Practice Dock support **clipboard paste AND an Attach image button** in the dock footer (LH is paste-only in the docks). Record this difference in `docs/decisions.md`.

## Tasks

### 1. Backend: Images on Question Answers & Practice Thinking
- **Files:**
  - `backend/src/verstehen/teaching/questions/inputs.py` (`QuestionAnswer.images`, `compact_answer_for_model`, `new_answer_result`)
  - `backend/src/verstehen/teaching/practice/state.py` (`new_thinking_message` with `images`)
  - `backend/src/verstehen/session/turns.py` (`TurnInput`, `input_appends`, `history_appends`, `images_guard`, `missing_images`, `accepts_images` check for `answer` and `thinking` inputs)
  - `backend/src/verstehen/session/projection.py` (replay `images` as `BinaryContent` on `ToolReturnPart` for question answers and on `UserPromptPart` for `practice-thinking` markers; omit with standard note on text-only models or missing blobs)
  - `backend/src/verstehen/teaching/compaction.py` (count image tokens in `estimate_entry_tokens` and emit image notes in `serialize_for_summary` for answer `tool_result` and `practice-thinking` markers)
  - `backend/src/verstehen/sidechat/` (redacted lesson document notes images in answers/thinking, matching `UserEntry`)
  - `backend/src/verstehen/store/images.py` / `backend/src/verstehen/store/sync.py` (include image hashes from `tool_result` answer details and `practice-thinking` marker details in image GC / referenced-image queries and sync blob transfer)
  - `backend/src/verstehen/store/migrations/0026_dock_images.sql` + `migrations.lock` (empty sync-guard migration so older peers refuse sync until updated)
- **Behavior:**
  - `QuestionAnswer` accepts optional `images: list[UserImage]` (max `MAX_USER_IMAGES = 5`, omitted from JSON when empty).
  - `TurnInput` accepts `images` on `type == "thinking"` (allowing image-only practice thinking with empty text) and carries images inside `input.answer.images` on `type == "answer"` (allowing image-only free-text answers when `answer.images` is non-empty).
  - `TurnService` checks `images_lock`, `image_blobs_exist`, and `state.resolved.accepts_images` for all images on `text`, `thinking`, and `answer` inputs.
  - `compact_answer_for_model` notes attached images if appropriate (without duplicating binary data) and `projection.py` attaches `BinaryContent` to the `ToolReturnPart` (same pattern as `show_image`) and `UserPromptPart` for `practice-thinking`.
  - Sync and image GC recognize image hashes stored in `tool_result.details.images` and `practice-thinking` `marker.details.images`.
- **Tests:** Backend unit tests in `backend/tests/teaching/`, `backend/tests/session/`, `backend/tests/store/`, and `backend/tests/sync/` covering answer/thinking image validation, blob checks, text-only model refusal, projection replay, compaction token/summary handling, image GC, and sync transfer.

### 2. Frontend: Question Dock, Practice Dock, and Transcript Cards
- **Files:**
  - `app/src/lib/questions/question-dock.svelte`
  - `app/src/lib/questions/question-core.ts` (`QuestionDraft`, `buildAnswer`)
  - `app/src/lib/questions/answered-card.svelte`
  - `app/src/lib/questions/dock-footer.svelte` (optional Attach image button slot/prop)
  - `app/src/lib/practice/practice-dock.svelte`
  - `app/src/lib/practice/thinking-card.svelte`
  - `app/src/lib/components/session-thread.svelte` & `app/src/lib/session/controller.svelte.ts` (pass `acceptsImages`, dock `ComposerImages` state, submit images on `answer` and `thinking`, preserve/clear on submit or switch, restore on failed submit)
  - `app/src/lib/api/schema.d.ts` (regenerated via `uv run --project backend python tools/api_types.py`)
- **Behavior:**
  - Reuse `ComposerImages`, `pasteImages`, and `PendingImages` in both `QuestionDock` (free-text answer textarea and choice-question thinking/notes textarea) and `PracticeDock` (Your thinking textarea).
  - Add an **Attach image** icon button (hidden or showing `TEXT_ONLY_NOTICE` matching composer behavior) to the Question Dock and Practice Dock footers.
  - Allow submitting an image-only free-text answer or image-only practice thinking when at least one ready image is attached (block submit while uploading, failed, or when `!acceptsImages` with attached images).
  - Render submitted images on `answered-card.svelte` and `thinking-card.svelte` using `MessageImage` (edge-to-edge click-to-zoom).
  - Record the Attach image button difference from LH in `docs/decisions.md`.
- **Tests & Verify flows:**
  - Vitest tests in `question-dock` / `practice-dock` / `answered-card` / `thinking-card` tests covering paste, attach, image-only submit, text-only model refusal, and rendered thumbnails.
  - Extend `app/verify/teaching/question-probe-answer.flow.ts` and/or `app/verify/teaching/practice-session.flow.ts` (or `composer-images.flow.ts`) to exercise pasting/attaching an image in a question answer and a practice submission and inspect the screenshots.

## Verification
- Scoped `make check AREA='teaching session store sync sidechat'` during implementation.
- Scoped `make verify FLOW='...'` for touched flows with screenshot inspection.
- Review by **Claude Opus 5.5 (high)** (`claudeAgent`).
- Update `docs/status.md`, `docs/roadmap.md`, `docs/feature-map.md`, `docs/decisions.md`, and relevant `docs/architecture/` docs before opening PR 2 into `dev`.
