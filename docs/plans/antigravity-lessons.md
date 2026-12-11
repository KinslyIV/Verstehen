# Antigravity in Teaching and Practice

Builds on [Antigravity in Chat](antigravity-chat.md), which holds the terms and what `agy` does.

## Overview

**What changes.** Antigravity models can run Teaching and Practice sessions, and can be the default
Main model. `agy` keeps running its own loop; our question and problem tools now end its turn.

**What the user notices.** Antigravity in the model menu of Teaching, Practice, and Chat sessions,
and as Settings → Models' Main model. Lessons behave as with the other providers: probe, plan,
questions, problems, side chat, Stop, Retry. Cheap and Vision still need Claude or ChatGPT.

**Structure.** The pieces of the Chat PR stay. New: a hook file in `agy`'s private workspace that
stops it at a question, a stop rule in `AgyTurn`, and answers that continue the live conversation.

**Non-obvious effects.** No migration, same saved data, other providers' loop unchanged. The
probe-to-teaching handoff restarts `agy` with the history once per lesson (new prompt and tools).

**Out of scope:** workers, extraction, titles, the Cheap and Vision slots, Code sessions.

## Verified with the real `agy` (2026-12-10)

- A question tool that returns at once, plus a `PreInvocation` hook returning
  `terminationBehavior: terminate`, ends the prompt with `stopReason: end_turn` and no extra text.
- The answer sent as the next `session/prompt` is understood and graded.
- Without the hook `agy` adds a sentence, then ends. A conversation survives `session/cancel`.
- A tool call left open fails after 180 s, so a question never blocks.
- **Not verified:** several questions in one reply, real lesson prompts. The user checks one real
  lesson before merging. No real-model calls during implementation.

## Behavior

### Where Antigravity can be picked

- `session_kinds` becomes chat, teach, and practice. The **strong** slot and Set as default accept
  it; **cheap** and **vision** refuse it with a 400 and a reason that says so, in
  `ResolverService`/`normalize_slot` and in the Chat agent's settings proposals.
- `ROLE_SLOT` sends only session roles and side questions to strong; nothing else may reach it.
- Menu, Settings → Models, and Settings → Accounts follow ("Teaching, Practice, and Chat sessions").
  Antigravity alone still doesn't complete model setup. A new session's pick survives mode changes.

### Ending a turn at a question

- `AgyProcess.launch` writes `.agents/hooks.json`:
  `{"verstehen": {"PreInvocation": [{"type": "command", "command": "..."}]}}`. The command drains
  stdin and prints exactly `{"terminationBehavior":"terminate"}` when a marker file exists, else
  `{}`. It runs through `sh -c` in the directory of `hooks.json`, before every model call; strict
  JSON, fails open. The marker is written before the MCP result that ends the turn is returned, and
  removed before every `session/prompt`.
- **The rule is per `agy` reply**, because `agy` may run parallel calls one after another, so a
  reply can span several hosted batches. After each result, the turn is *ending* when the reply has
  question calls and every one so far is posed; a later invalid one clears it (and the marker).
- **When the reply ends while ending:** posed questions are saved without a result, as now. Other
  tools' results are saved. **When it ends because one was invalid:** the posed ones get
  `QUESTION_POSED_TEXT` with `QUESTION_PLACEHOLDER` saved as results and the turn goes on.
- **`problem`** ends the turn under the same rule with `all_problem_calls_posed`; its
  `PROBLEM_ACK_TEXT` result is saved. `conclude` doesn't end it.
- **A clean `probe_done`** (`is_clean_probe_result`, role prober) ends the turn; the shared
  `settle` then hands off to the teacher.
- The hosted Pydantic AI run survives a deferral: today an all-posed batch ends it.
- No steer, job result, or side update is taken once the turn is ending (as now, while a question
  is pending); they stay queued.
- **If the hook fails:** once the ending reply's calls are done, later text, thoughts, and calls are
  dropped and refused, and the prompt is cancelled. The process is kept if it ends within the grace
  time. A `cancelled` or `end_turn` result is then a normal end, not an error.
- The saved `problem` and `conclude` calls hold the arguments normalized during validation, as
  `update_response` does in the normal loop.
- Invalid arguments, `NarrationGuard`, `probe_done`'s pending-question check, and the retry limit
  behave as now, although the hosted run's last message is only one batch.

### Continuing after an answer

- `to_llm_messages` shows an unanswered call as "interrupted", so it changes once answered.
  What a conversation has *seen* leaves out those stand-in returns, and an answer then counts as new.
- Only the new part is sent: the labelled answer (or several, or a dismissal) and whatever follows.
  Results `agy` already got are never sent again.
- Anything that doesn't match (restart, Retry, model or prompt change, compaction, Stop) reseeds as
  now. The seeded history states answered questions with their results.
- Skips, question recovery, practice thinking and next markers, steers, wakes, and **Continue** work.

## Tasks

1. **Slots and menu:** kinds, strong slot, reasons, proposals, schema types, UI text, tests.
2. **Turn:** hook file, stop rule, surviving deferrals, continuation, tests.
3. **Verify and docs:** flows, feature map, `status`, `roadmap` (hand check), area docs
   (`providers`, `session`, `teaching`), `decisions` (Chat-only entries; new decisions to review).

## Tests (offline, fake `agy`)

The fake runs `PreInvocation` hooks from `.agents/hooks.json` before each scripted model step, with
a mode where the hook fails, and runs parallel calls both together and one after another.

Question posed (no extra text, dangling, marker gone) and answered in the same process with only
the answer sent; several posed and answered; one invalid among several (both orders); invalid then
fixed; question with an ordinary tool beside it; hook failure; probe handoff; problem, conclude,
next; normalized arguments saved; dismissal; Retry; idle restart reseed; Stop on a posed question;
steer held while ending; strong accepted, cheap and vision refused.

## Verify flows

`providers/antigravity-lessons.flow.ts`: Antigravity set as the default Main model; a teaching
session shows a question card, the answer continues it; a practice session poses a problem. Update
`antigravity-chat.flow.ts` where it asserts Teaching has no Antigravity.
