# Phase 1.5 — Syllabus-aware lessons

Starting a lesson should build on earlier work. Give the Prober, Teacher and Practice agent
the block's existing evidence and let them decide what to verify. **Learn this** keeps one
objective in focus. Chat can explain what the buttons do.

## What changes

- **Prior knowledge.** Include manually linked and session-derived concepts from the block
  and its direct prerequisites. Show their origins, statements and reasoning chains. Deduplicate
  by graph ID and use the existing 64-concept limit.
- **Earlier work.** Include objective coverage and reasons, flag outdated reports and list
  linked earlier sessions. Use the existing evidence tools when enabled to inspect attempts
  that matter to the lesson. Coverage describes material addressed. The tutor judges what
  the learner understands.
- **Automatic coverage.** When starting a new block or clicking **Learn this**, assess only
  missing or outdated coverage for that block and its direct prerequisites. Warn on failure
  and continue with available evidence. Manual **Check coverage** still checks the full course.
  Reading and resuming never trigger automatic coverage calls. A block that becomes done is
  reassessed after its lessons are extracted
  ([how](../architecture/session.md#syllabus-launches)).
- **Learn this.** Send the opening message automatically. Preserve the selected objective
  through handoff, restart and syllabus edits. Teach that objective and necessary prerequisites.
  Treat other objectives as background. For example, a lesson on radial distortion may revisit
  projection without taking on chromatic aberration.
- **Completion.** Only whole-block Teaching and Practice sessions may mark the block Done.
  Keep manual controls. Existing links without a target retain whole-block behavior.
- **Chat.** Update the bundled guide to explain launches, context, automatic checks, manual
  retry and who can complete a block.

## Implementation

Paths below are relative to `backend/src/verstehen/` unless stated otherwise.

1. In `store/syllabi.py` and `session/syllabi.py`, reuse the Cheap coverage check. Track the
   assessed inputs per block so unrelated graph changes do not cause another call. The current
   report has one course-wide fingerprint and fills absent blocks as missing. Merge only
   requested results, preserve unrelated blocks and reject results if their inputs changed.
   Read existing reports and test sync. Surface warnings through the launch response and
   `app/src/lib/syllabus/`. Avoid a second check when the opening message is sent.
2. Save the original objective in the existing session link. Read it in `session/syllabi.py`
   and use the same permission check in the prompt, tool registration in `session/turns.py`
   and the completion write. Recheck membership after unlinking. No opening-message parsing.
3. Extend the existing block brief with the evidence above. Reuse `graph/context.py` for
   picks and chains. Avoid duplicating Practice's opening graph context. Use the existing
   turn path when continuing. Keep both teaching styles and ordinary sessions unchanged.
4. Update `teaching/prompts/chat/guide.md`, the [feature map](../feature-map.md), relevant
   area docs, [decisions](../decisions.md) and [status](../status.md) with the implementation.

This extends the [folder syllabus](folder-syllabus.md). LearnHarness at `069a6a11` supplies
[explicit graph picks](../learnharness/knowledge-graph.md) in `src/core/native-messages.ts:322`.
Keep existing retrieval tools and settings. No new ranking algorithm, token setting, resume
workflow or proficiency tracking.

## Verification

- Extend `backend/tests/teaching/test_syllabi.py` with offline model tests for actual role
  prompts, prerequisite scope, duplicate concepts, chains, disabled evidence tools, target
  persistence and rejected completion attempts. Check full-block completion still works.
- Count coverage calls for new blocks, **Learn this**, current reports, unrelated edits,
  resume and manual checks. Verify failed and partial checks preserve other results.
- Extend syllabus UI tests and `app/verify/teaching/folder-syllabus.flow.ts` for targeted
  launch, resume, warning and retry. Review screenshots and check the bundled Chat guide.
