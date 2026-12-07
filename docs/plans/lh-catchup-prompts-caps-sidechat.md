# Plan: LH catch-up — Prompts, Worker Caps, Side-chat & Claude Code Runtime

Branch: `lh-catchup-prompts-caps-sidechat` (from `origin/dev`).
Specification: LearnHarness in `/home/immata/learnharness` (commits below, reconciled with `e672f28e` / `81f71805`).

## Overview

Port four remaining LearnHarness catch-up items into Verstehen:

1. **Probing prompt rewrite + question prompts & confidence calibration** (`c4f5a09f`, `ca196470`, `6842bd02`, `d2214b4c`, `0a8c0445`, reconciled with `81f71805` / `e672f28e`).
2. **Remove implicit background-agent turn/request caps** (`c7dd027b`).
3. **Side-chat lesson document fixes** (`55482a9b`, `60b831d5`).
4. **Claude Code Fable & runtime audit** (`39babf15`, `4070d53d`, `62a2da58`).

---

## Task 1: Probing prompt rewrite, question prompts & confidence calibration

LH refs: `c4f5a09f`, `ca196470`, `6842bd02`, `d2214b4c`, `0a8c0445`, plus `81f71805` (`e672f28e`) for `probe_done`'s immediate-stop wording.

### Files to update

- `backend/src/verstehen/teaching/prompts/prober/10-probe-doctrine.md`
  - Match LH `e672f28e:src/agent/prompts/prober/10-probe-doctrine.md` byte-for-byte (includes the `81f71805` immediate-stop closing sentence).
- `backend/src/verstehen/teaching/prompts/shared/20-question-tools.md`
  - Match LH `e672f28e:src/agent/prompts/shared/20-question-tools.md` byte-for-byte (removes obsolete `"ONE question per turn, then end your turn"` wording, updates `ask_user_question` guidance to prefer multiple-choice and fall back to free-form, and updates thinking-channel reasoning guidance across answer modes).
- `backend/src/verstehen/teaching/prompts/shared/25-confidence.md`
  - Match LH `e672f28e:src/agent/prompts/shared/25-confidence.md` byte-for-byte (confidence calibration rules).
- `backend/src/verstehen/teaching/prompts/teacher/28-predictions.md`
  - Match LH `e672f28e:src/agent/prompts/teacher/28-predictions.md` byte-for-byte (removes obsolete wait/one-question-per-turn phrasing).
- `backend/src/verstehen/teaching/prompts/teacher/10-planning.md`
  - Update the third bullet under `## Planning — think hard here` to match LH `e672f28e`:
    `- What does the probe show he already reasons from, and how does he connect the ideas? Build from the ground the evidence supports. An untested boundary is neither a gap nor proof of understanding. Carry any uncertain premise into the plan as something to check during teaching before building on it. The plan is the **minimal tree**: nothing he already holds is re-taught, nothing off the path to his goal is taught however interesting, and the derivation to the goal is as short as the subject allows.`
  - Preserve Verstehen's deliberate 5–15 node plan bound lines (verified by `test_copied_prompt_tree_matches_learnharness_apart_from_approved_planning_lines`).
- `backend/src/verstehen/teaching/prompts/teacher/20-teaching.md`
  - Match LH `e672f28e:src/agent/prompts/teacher/20-teaching.md` byte-for-byte (updates the paragraph after step 4 to carry uncertain premises forward and narrow brackets when needed).
- `backend/src/verstehen/teaching/prober.py`
  - Update `PROBE_DESCRIPTION`, `ProbeStrand.assessment`, `ProbeAssessment.strands`, and `ProbeAssessment.summary` field descriptions to match LH `e672f28e:src/agent/tools/probe.ts` and `e672f28e:src/core/contracts/probe.ts` (keeping the `81f71805` immediate-stop closing sentence).
- `backend/src/verstehen/teaching/questions/tools.py`
  - Update `quiz_description`, `explain_description`, and `DESCRIPTIONS["ask_user_question"]` to match LH `d2214b4c` (`src/agent/tools.ts`): remove `"ONE question per turn: call a single ..., then end your turn — his answer determines the next."` and `"and pause until they answer."` from `ask_user_question`. Keep Verstehen's `OPTION_LETTER_DESCRIPTION` and `QUIZ_EXAMPLE` formatting.
- `backend/src/verstehen/teaching/questions/schemas.py`
  - Update `QuizRole`, `ProbeInput.question`, `RecallInput.question`, and `AskInput.question` descriptions to match LH `d2214b4c` (`src/core/question-core.ts`): remove `"ONE question per turn..."` and `"as its own turn"` wording.
- `backend/tests/fixtures/lh-prompt-hashes.json` and `backend/tests/fixtures/teacher-composition.sha256`
  - Regenerate hashes for the updated prompt files and teacher composition so `backend/tests/teaching/test_prompts.py` passes.

### Tests

- `backend/tests/teaching/test_prompts.py`: passes with updated hashes and teacher composition sha256.
- `backend/tests/teaching/test_questions.py` / `backend/tests/teaching/test_teaching_flow.py`: add assertions that `probe_done` description/schema reflects evidence-led bracketing and immediate-stop wording, and that question tool descriptions/schemas no longer contain `"ONE question per turn"` or `"pause until they answer"`.

---

## Task 2: Remove implicit background-agent turn caps

LH ref: `c7dd027b`.

In Pydantic AI, omitting `usage_limits` still applies `UsageLimits(request_limit=50)`. Passing `UsageLimits(request_limit=None)` removes the implicit cap while preserving optional explicit caps (for tests or callers that pass `max_steps` / `max_iterations` / `max_turns`).

### Files to update

- `backend/src/verstehen/jobs/workers/research.py`
  - Change `max_steps: int | None = None` (was `12`).
  - Pass `usage_limits=UsageLimits(request_limit=max_steps)` (when `None`, no request limit).
  - For `Agent(..., retries=...)`, pass `retries=max_steps if max_steps is not None else 12` (or default retry budget so `retries` stays an `int`).
- `backend/src/verstehen/jobs/workers/visual.py`
  - Change `max_iterations: int | None = None` (was `8`).
  - Pass `limits = UsageLimits(request_limit=max_iterations)` and `retries=max_iterations if max_iterations is not None else 8`.
- `backend/src/verstehen/jobs/workers/demo.py`
  - Change `max_steps: int | None = None` (was `24`).
  - Pass `usage_limits=UsageLimits(request_limit=max_steps)` and `retries=max_steps if max_steps is not None else 24`.
- `backend/src/verstehen/jobs/workers/pdf.py`
  - Remove default `MAX_ITERATIONS` cap: `max_iterations: int | None = None`.
  - Pass `limits = UsageLimits(request_limit=max_iterations)` and `retries=max_iterations if max_iterations is not None else 14`.
- `backend/src/verstehen/graph/extractor.py`
  - Change `run_submit_agent(..., max_turns: int | None = None, ...)` (was `4`).
  - Replace `for _ in range(max_turns):` with an unbounded loop when `max_turns is None` (`turns = 0; while max_turns is None or turns < max_turns: turns += 1`).
- `backend/src/verstehen/graph/extraction_service.py`
  - In `call_stage`, pass `max_turns=None` (was `16 if role == "auditor" else 4`).
- `backend/src/verstehen/session/compactions.py`
  - Already calls `resolved.model.request(...)` directly with no turn cap — no code change needed.

### Tests

- `backend/tests/jobs/test_workers.py`: add tests proving `run_researcher`, `run_visual_maker`, `run_demo_builder`, and `run_pdf_reader` run past their former default caps (e.g., >12, >8, >24, >14 model requests) when `max_steps` / `max_iterations` is omitted, while still honoring an explicit cap when provided.
- `backend/tests/graph/`: add tests proving `run_submit_agent` (and auditor via `ExtractionService`) runs past 4 / 16 turns when `max_turns` is omitted, and still stops when an explicit `max_turns` is provided.

---

## Task 3: Side-chat lesson document fixes

LH refs: `55482a9b`, `60b831d5`.

### Files to update

- `backend/src/verstehen/sidechat/lesson.py`
  - **`60b831d5` (pair each answered question with its preceding question call):**
    Instead of building a single `calls` dict overwritten by later reuses of the same `tool_call_id` across the entire session, walk `entries` in order:
    - Track the latest `ToolCallPart` seen so far by `tool_call_id` in `calls`.
    - When encountering a non-error `ToolResultEntry` whose `tool_name in QUESTION_SCHEMAS`, record `answered_calls[index]` (or keyed by `entry.entry_id` / `index`) from `calls.get(entry.tool_call_id)` ONLY if `call is not None and call.tool_name == entry.tool_name`.
    - Use `answered_calls.get(index)` when calling `answered_question_markdown(entry, call)` so a later reuse of `tool_call_id` (or a call with a different `tool_name`) cannot overwrite or mispair an earlier answer.
  - **`55482a9b` (open question options & `multiSelect` parity with dock):**
    `open_question_markdown` already routes through `displayed_options(part)` -> `displayed_question(part)` -> `DISPLAY_SCHEMAS[part.tool_name].model_validate(prepare_question_arguments(part.arguments))`. Verify `multiSelect: "true"` and encoded options parse identically to the dock (including `AskInput` / `ProbeInput` / `QuizInput` with `ModelBoolean`), and add explicit test coverage if not already covered.

### Tests

- `backend/tests/sidechat/`:
  - Test that when a `tool_call_id` is reused later in the session (including across compaction or with different details/options or a different tool name), each answered question in `side_chat_lesson_document` pairs with its preceding matching question call, not the later reuse.
  - Test that an open question with encoded `multiSelect: "true"` (and JSON-stringified options) renders numbered (non-lettered) multi-select options matching the dock.

---

## Task 4: Claude Code Fable & runtime audit

LH refs: `39babf15`, `4070d53d`, `62a2da58`.

### Audit of `4070d53d` and `62a2da58`

Verstehen's Claude Code bridge (`backend/src/verstehen/providers/claude_code/_transport.py`) uses `claude-agent-sdk` (`sdk_query(..., max_turns=1, no-session-persistence)`) with one stateless SDK query per HTTP request. It has no live parked-process pool, no worker-request continuation handoff, and no retired continuation state that a late error could restore. Therefore `62a2da58` and `4070d53d` are structurally N/A in Verstehen; record this in `docs/roadmap.md`.

### Files to update (`39babf15`)

- `backend/src/verstehen/providers/claude_code/adapter.py`
  - Add `"fable": "Claude Fable"` to `MODEL_NAMES`.

### Tests

- `backend/tests/providers/test_claude_code.py`:
  - Update model list assertions to include `"fable"` / `"Claude Fable"`, and verify `build_model` and `discover_model_names` handle `"fable"`.

---

## Verification

- Implementer runs scoped checks only:
  `make check AREA='teaching jobs graph sidechat providers session'`
- Orchestrator runs review rounds (up to 4), updates docs (`docs/roadmap.md`, `docs/status.md`, `docs/decisions.md`, touched `docs/architecture/*.md`), merges latest `origin/dev`, then runs full `make check`, full `make verify`, and `make verify-live` before pushing and opening the PR into `dev`.
