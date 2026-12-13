# Lesson quotes: Ask and Side chat on every selection

> Approved by the user (2026-12-11), including quoting while a question or problem is open.

## Overview

Selecting tutor text offers the same two buttons as selecting text in a file: **Ask** quotes the
passage into the learner's message, **Side chat** opens a side question (today's lesson **Ask**).
Quotes are saved as structured references and shown as chips, then cards.

```
lesson text ─┐                        ┌ Ask ──────▶ SessionController.addReference
             ├─ selection-toolbar ────┤               ├ composer open ─▶ UserEntry.references
file text ───┘                        │               ├ question open ─▶ QuestionAnswer.references
                                      │               └ problem open ──▶ practice-thinking details
                                      └ Side chat ─▶ side thread (unchanged)
```

While a question or practice problem owns the dock, Ask (lesson text, file text, and PDF **Ask p. N**)
quotes into the notes field, as LearnHarness's Cite does. LearnHarness: `components/citation-actions.ts`,
`src/core/citations.ts`, `compactAnswerForModel` in `src/core/question-core.ts`,
`tests/citation-thinking.test.tsx` (clone at `/home/immata/learnharness`, commit `069a6a11`).

Question and problem text is quotable too (user, 2026-12-11).

**Not built:** LH's per-quote comment, clickable cards, snipping, jumping to the quoted message.

**Non-obvious effects:** synced entries gain a new shape, so an empty migration makes older peers
refuse the handshake until updated. Existing saved references and lessons load unchanged.

## Tasks

### 1. Backend
- `store/entries.py`: add `LessonReference` (`entry_id`, required non-empty `quote`, same 4,000
  UTF-16 limit and trimming as `FileReference`). `Reference = FileReference | LessonReference`,
  told apart by required fields; no `kind` field, so saved data stays valid. One pure
  `format_references` used by `format_user_entry_text`; a lesson quote reads
  `[Quoted from an earlier tutor message]` then the quoted text. File wording stays as it is.
- `UserEntry.references`, `TurnInput`, steer input and delivery use `Reference`.
- `QuestionAnswer.references`: optional, at most 5. `compact_answer_for_model` adds the formatted
  quotes as `quotes` unless dismissed; absent when there are none, so existing output is byte-identical.
- `thinking` input accepts references (text and thinking only; update the error).
  `new_thinking_message` puts formatted quotes in `content` before the notes and the raw references
  in `details.references`; both unchanged without quotes.
- Every reader of notes shows the quotes: `sidechat/lesson.py` (answers and
  `practice_thinking_markdown`), `teaching/chat/transcript.py` (both), and compaction's inputs.
- Empty migration `0022_lesson_references.sql` with a one-line comment; `make lock-migrations`;
  `make api-types`.

### 2. Frontend
- Extract one `selection-toolbar.svelte` (positioning, pointer handling, Ask and Side chat);
  the lesson and file wrappers only supply the capture and actions. Delete duplicated code.
  Labels: **Ask**, **Side chat**, "Shorten selection", "Max 5 quotes".
- Lesson Ask works on phone and remote too. Lesson Side chat keeps opening the selected segment's thread.
- Extract `reference-chips.svelte` from `composer.svelte` and `reference-card.svelte` from
  `learner-message.svelte`. A lesson quote is titled **Tutor quote** with a quote icon.
- `SessionController`: composer quotes stay in `pendingReferences`; dock quotes are kept per
  question key or problem call id, so neither leaks into the other. `addReference` routes to the
  open field; the limit of 5 is per field. A refused or failed submit keeps the quotes; acceptance
  or dismissal clears them. Quotes alone never enable submitting.
- Question dock: chips show in the reading-thinking field before reveal, otherwise in the answer
  form ("Your answer" or "Your thinking"). Practice dock likewise. A collapsed dock does not scroll
  open on Ask; its bar shows "N quotes". Ask focuses the visible field.
- `answered-card.svelte` and `thinking-card.svelte` show reference cards.
- Remove the "Finish or dismiss question first" reason.

### 3. Proof and docs
- Backend tests: old references still parse; both kinds round-trip; the limit; formatting; answer
  and thinking projection with and without quotes; side chat, transcript and compaction include
  them; references refused on other inputs.
- Frontend tests: both toolbars; routing to composer, question and problem; no leaking; restore on
  failure; clear on acceptance and dismissal; chips, collapsed count and cards.
- New verify flow `lesson-quotes` (`app/verify/session/`): quote tutor text into a message; quote
  while a question is open; see chip then card for each, with screenshots. Update
  `side-chat-delivery` to click **Side chat**.
- Docs: `decisions.md` (replace "selection **Ask**; no Cite"; record the differences: card not
  link, no comment, one quote list per answer), area docs (session, side chat, teaching, frontend
  shell), `feature-map.md`, `status.md`, and the "Not ported" row in `roadmap.md`.
