# Permanent rewind of learner actions

Approved design, 2026-12-17. Revert returns the lesson or side thread to just before a
learner action and puts the input back in the editor. The server removes the discarded
history, restores the tutor state from surviving entries and synchronizes the deletion.
There is no recovery history, Undo, branching or independent AI regeneration.

## What the learner sees

- Show Revert on hover or keyboard focus and expose it by tapping on touch screens.
  Add no keyboard shortcut. Always confirm, even for the latest answer. Describe what
  will be lost, including affected messages, questions, side threads, jobs and unsent
  drafts. Explain that this is permanent and graph knowledge and external effects stay.
  Cancel leaves everything intact. The restored input replaces the unsent draft named in
  the confirmation, including text, quotes and images. Drafts in other fields stay.
  If the affected history changes, refresh the preview and require confirmation again.
- **Implementation decision for a lost response.** Edits made after confirmation fall
  outside the agreed deletion. If the learner changed a draft before reconnecting, keep
  the new work after the restored input so they can review both before sending. See the
  [decision for review](../decisions.md#waiting-for-your-review).
- When tutor replies about to be deleted are not in the knowledge graph yet, the
  confirmation says how many and offers **Extract remaining knowledge before reverting**,
  off by default, with a note that it calls models. If any extraction fails, nothing is
  deleted: the error shows and the learner retries or unchecks it. A changed preview
  unchecks it. Without it, reverting makes no model call.
- Support main and side messages, submitted answers, question and practice dismissals,
  practice work, Next and messages sent during generation. Applied and dismissed
  proposal actions cannot themselves be reopened. Removing their cards leaves effects intact.
  Continue is only an automatic continuation, not a learner action: revert the action that
  started it, and no stale continuation is sent afterwards.
- Restore the input as an ordinary draft, including text, option order and selections,
  confidence, reasoning, code, images, drawings, quotes and references. Hide subsequent
  grading and feedback. Keep previous sibling answers submitted. Reopen the selected
  and later siblings as drafts for resubmission in order. Preserve existing draft lifetime.
- Reverting the first message leaves an empty session with the same ID, model, folder and
  attachments. Preserve actual usage, files, notes, settings, launched sessions, terminal
  and plugin effects, and committed graph changes.

## Implementation and proof

1. **Session, storage and sync.** In `backend/src/verstehen/{api,session,store,sync}/`
   compute the affected history, check the confirmed version under the session lock and
   apply the rewind atomically. Make retries safe. Compare a synchronized rewind operation
   with per-entry tombstones during implementation. Record the choice, alternative and
   consequences in the decisions review queue and report them. Include migration and sync
   compatibility, preserve existing offline conflict copies and protect against late writes.
   Test existing sessions, empty sessions, duplicate requests, stale confirmations, concurrent
   edits, offline pull and push, restart, image references and deletion propagation.
2. **Tutor state.** Check `session/projection.py`, `session/compactions.py`,
   `teaching/phases.py`, `teaching/plan/`, `teaching/questions/` and provider reuse.
   Derive assessment, phase, plan and progress from surviving history. Wait for compaction.
   Reuse the newest checkpoint whose entire input snapshot survives, including plan state.
   Fall back to an earlier checkpoint or original entries. Preserve unchanged prompt prefixes
   and invalidate incompatible live conversations. Only the chosen extraction calls a model.
   Test multiple checkpoints, a handoff, revised plans, sibling ordering and practice.
3. **Side chat and work in flight.** In `sidechat/{service,delivery}.py`, `session/`,
   `jobs/` and `graph/extraction_service.py`, rewind only the selected side thread.
   Preserve existing main deliveries without corrections. Exclude discarded undelivered
   exchanges and deliver replacements normally under Send to main. Main rewind removes
   threads anchored to discarded segments and retains surviving threads in full, including
   later exchanges. Rebuild invalid frozen lesson context. Test delivery and reattachment.
   Stop affected generations and unfinished work, suppress late writes and cancellation
   notices, and prevent extraction from discarded content. Preserve independent work.
   Remove unprocessed queued messages without stopping unrelated generation. Test races
   with running, stopped and failed replies, job delivery and partially committed extraction.
4. **UI.** Update `app/src/lib/{session,components,questions,sidechat,teaching}/` and API
   types. Replace stale transcript and stream state after a rewind, including a live reply
   that no saved entry shows yet. Test draft restoration, confirmation, cancellation,
   focus, touch, reload and transitions between pending cards.
5. **Evidence.** Add offline tests under the corresponding backend and frontend areas and
   fake-model flows under `app/verify/`. Map main messages, sibling answers, practice,
   side chat, confirmation and streaming to flows in `docs/feature-map.md`. Inspect
   screenshots, update status and area docs, and run scoped checks before committing.
   Follow the verify skill for the final branch and PR checks.

## LearnHarness baseline

This feature extends LearnHarness at `069a6a11`. Preserve its normal turn and question
rules outside rewind. Compare `src/server/chat-handler.ts` (sibling gate),
`src/core/input-events.ts` (failed response retry) and `src/server/compaction.ts`
(checkpoints). See [turn lifecycle](../learnharness/turn-lifecycle.md),
[question tools](../learnharness/question-tools.md), [side chat](../learnharness/side-chat.md)
and [background work](../learnharness/subagents-and-background-work.md).
