# Plan: LH Catch-up — Teaching, Practice & Side-chat (PR 1)

Port four high-relevance behavior fixes from LearnHarness (`069a6a11..e672f28e`) into Verstehen's `session`, `teaching`, and `sidechat` areas.

## Scope & LearnHarness references

1. **Immediate stop on clean `probe_done` + lost handoff recovery** (LH `81f71805`, `0aecb368`)
   - **Prober stop:** When `probe_done` passes validation (`question_pending()` is false and not already concluded), end the Prober turn immediately (without another LLM round-trip for a closing sentence) and record the clean `ToolResultEntry` (`metadata={"ok": True}`). Refused or errored `probe_done` calls still return an error result so the Prober can retry.
   - **Prompt & tool text:** Update `backend/src/verstehen/teaching/prompts/prober/10-probe-doctrine.md` and `PROBE_DESCRIPTION` / `PROBE_DONE_ACK_TEXT` in `backend/src/verstehen/teaching/prober.py` to match LH (`81f71805`): calling `probe_done` cleanly ends the turn immediately and hands off to teaching; do not send a duplicate closing summary.
   - **No duplicate planning:** Update `needs_continuation()` in `backend/src/verstehen/teaching/questions/pending.py` to return `False` when `handoff_owed(entries)` is true (matching LH `probeHandoffOwed` in `src/core/native-messages.ts`). Note: if a later learner answer arrives after `probe_done`, `handoff_owed` / `needs_continuation` must still honor the learner's reaction (check exact tail semantics against LH `0aecb368`).
   - **Lost handoff recovery:** Recover an owed probe handoff on idle session load / job-list / delivery wake (when no turn is running and `handoff_owed(entries)` is true and no unresolved question is pending), matching LH `restoreProbeHandoff` in `src/server/jobs.ts`.
   - **Files:**
     - `backend/src/verstehen/teaching/prober.py`
     - `backend/src/verstehen/teaching/prompts/prober/10-probe-doctrine.md`
     - `backend/src/verstehen/teaching/phases.py`
     - `backend/src/verstehen/teaching/questions/pending.py`
     - `backend/src/verstehen/session/turns.py`
     - `backend/src/verstehen/session/delivery.py` (or session/jobs read path where recovery runs)
     - `backend/src/verstehen/api/sessions.py` (if session read triggers recovery)

2. **Practice `show_image` tool** (LH `590dfb24`)
   - Expose `show_image_tool` in practice sessions in `backend/src/verstehen/session/turns.py` with `can_annotate=False`.
   - Add `can_annotate: bool = True` to `show_image_tool` in `backend/src/verstehen/teaching/images.py`, omitting the `visual`-tool annotation sentence when `can_annotate=False`.
   - Mention `` `show_image` (for allowed local images) `` in `backend/src/verstehen/teaching/prompts/practice/00-base.md`.
   - **Files:**
     - `backend/src/verstehen/teaching/images.py`
     - `backend/src/verstehen/session/turns.py`
     - `backend/src/verstehen/teaching/prompts/practice/00-base.md`

3. **Side-chat reasoning label & `send_to_user` wording** (LH `4f2a705a`, `b9a6c3de`)
   - In `backend/src/verstehen/sidechat/lesson.py`: change `*The learner's thinking:*` → `*The learner's notes:*` and `### Learner (thinking on the problem)` → `### Learner (notes on the problem)`.
   - In `backend/src/verstehen/teaching/delivery.py`: update `send_to_user` description to refer to itself as `"this tool"` (matching LH `b9a6c3de`).
   - **Files:**
     - `backend/src/verstehen/sidechat/lesson.py`
     - `backend/src/verstehen/teaching/delivery.py`

4. **Empty `length`-truncated turns as retryable errors** (LH `27111a0f`)
   - In `backend/src/verstehen/session/turns.py`: when a foreground assistant response ends with `finish_reason == "length"` and contains no non-whitespace visible text and no tool calls (e.g. spent the whole output budget on thinking), convert it into a retryable error (`stop_reason = "error"`, `error_message` matching LH's guidance text) instead of saving a silent empty assistant turn.
   - Partial visible text or truncated tool calls with `finish_reason == "length"` continue to pass through untouched.
   - **Files:**
     - `backend/src/verstehen/session/turns.py`

## Tests & Verification

- **Unit tests (offline, `FunctionModel`, temporary data dir):**
  - `backend/tests/teaching/` & `backend/tests/session/`:
    - Clean `probe_done` stops the Prober turn immediately without a second LLM call, records the clean `ToolResultEntry`, and hands off to the Teacher once.
    - Refused/errored `probe_done` (e.g. open question) does NOT stop the turn early and allows retry.
    - `needs_continuation()` returns `False` on a trailing clean `probe_done` result (no duplicate planning), while still returning `True` when a learner answer follows.
    - Lost handoff recovery starts the Teacher handoff on idle session load / delivery wake without duplicating if already delivered or running.
    - Practice sessions expose `show_image` without `visual` annotation wording and can display an allowed local image.
    - Empty `length`-truncated response (thinking-only or completely empty) becomes `stop_reason == "error"` with retryable guidance; `length`-truncated response with visible text or tool calls passes through unchanged.
  - `backend/tests/sidechat/`:
    - Lesson document renders `*The learner's notes:*` and `### Learner (notes on the problem)`.
- **Checks:**
  - Implementer runs scoped `make check AREA='session teaching sidechat'` before committing.
  - Orchestrator runs pre-PR checks per `.agents/skills/verify/SKILL.md` after review rounds and `origin/dev` merge.

## Docs to update before PR

- `docs/roadmap.md` (LH catch-up table)
- `docs/status.md`
- `docs/architecture/session.md`, `docs/architecture/teaching.md`, `docs/architecture/sidechat.md`
