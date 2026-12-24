# Practice v2 Core — Plan

Approved design for bringing the 3 Tier 1 Practice upgrades (inspired by `amoghu1s1/twig`) into Verstehen while keeping LearnHarness's base Practice prompts verbatim and requiring zero SQLite migrations.

## User decisions (locked)

1. **Wrap-up follow-up buttons (Option A):** The `practice_summary` recap card offers:
   - **Practice again** (on `Needs more practice` items) → launches a new `practice` session seeded with those targets/notes.
   - **Start remedial Teach** (on `Needs remedial teaching` items) → launches a new `teach` session seeded with those targets/misconceptions (inherits folder's syllabus teaching style automatically when linked to the same syllabus block).
   - **Debrief in Chat** (on `Needs remedial teaching` or any non-solid items) → launches a new `chat` session instructed to inspect the finished Practice session via `read_session` and walk through the missed/remedial items back-and-forth.
   - All three follow-up launches inherit the Practice session's `folder_id` and `syllabus_block` link (when present), falling back gracefully if the folder was deleted (matching `prepare-session-card.svelte`).
2. **Practice dock action layout (Option A):** Compact dock bar (T3 Code style):
   - Visible on the dock footer: **Hint** (draft-preserving: sends `[HINT REQUEST]` with any draft/images attached and **keeps the draft in the textarea**), **Ask** (sends `[CLARIFYING QUESTION]` and requires non-empty text, clears box on send), and **Submit thinking** (clears box on send).
   - Inside a `⋯` (**More actions**) dropdown right beside them: **Show solution** (`[SHOW SOLUTION]`), **Easier** (`[EASIER / STEP DOWN]`), and **Flag bad question** (`[FLAG BAD QUESTION]`).
   - Clicking **Hint**, **Show solution**, **Easier**, or **Flag bad question** works even when the text box is empty (and attaches any typed draft/images/quotes if present).
3. **Scope:** Only the 3 Tier 1 items (dock actions + `voided`, compaction-proof live ledger + progress strip + **Wrap up**, wrap-up recap card + 1-click follow-ups). No Coaching/Depth/Presentation dials, no multi-format MCQ/Match, no Mistakes view, no SQLite migrations.

## Architecture & files to touch

### 1. Backend — Practice schemas, ledger, tools, state, and turn wiring

- `backend/src/verstehen/teaching/practice/schemas.py`
  - Add `"voided"` to `ConcludeOutcome`.
  - Add `PracticeAction = Literal["submit", "ask", "hint", "show-solution", "step-down", "flag-bad"]`.
  - Add `PRACTICE_SUMMARY_TOOL = "practice_summary"`, `WRAP_UP_TEXT = "[WRAP UP] — the learner wants to wrap up this practice session. Call practice_summary once with what is solid, what needs more practice, and what needs remedial teaching, then end your turn."`, `SUMMARY_ACK_TEXT`.
  - Add `PracticeSummaryItem` (`area: str`, `note: str`, `targets: list[str] = []`) and `PracticeSummaryInput` (`summary: str`, `solid: list[PracticeSummaryItem] = []`, `needs_practice: list[PracticeSummaryItem] = Field(default_factory=list, alias="needsPractice")`, `remedial_teach: list[PracticeSummaryItem] = Field(default_factory=list, alias="remedialTeach")`).
  - Keep `ProblemInput` optionally accepting `topic: str | None = None` (short topic label for free-form problems without graph `target` IDs so retest queue entries read cleanly).
- `backend/src/verstehen/teaching/practice/state.py`
  - Extend `new_thinking_message(...)` to accept `action: PracticeAction = "submit"`.
    - When `action == "submit"`, keep exact existing marker format (`content = f"{THINKING_LABEL}:\n..."`, no `"action"` key needed or omitted for backwards compatibility).
    - For explicit actions (`ask`, `hint`, `show-solution`, `step-down`, `flag-bad`), store `"action": action` in `details` and prefix `content` with the action tag (`[CLARIFYING QUESTION]`, `[HINT REQUEST]`, `[SHOW SOLUTION]`, `[EASIER / STEP DOWN]`, `[FLAG BAD QUESTION]`) followed by any notes/quotes.
  - Add `new_wrap_up_message() -> MarkerEntry` (`marker_type="practice-wrap-up"`, `content=WRAP_UP_TEXT`, `details={}`, `display=True`).
  - Keep `thinking_notes(marker)` clean for display/projection; add helper for action label if needed.
- `backend/src/verstehen/teaching/practice/ledger.py` *(new)*
  - Pure deterministic fold `fold_practice_ledger(entries: Sequence[Entry]) -> PracticeLedger`:
    - Reads initial `graph-context` marker's `propositions` (to seed target list with `id` + `name` in order).
    - Tracks `problems_attempted` (non-voided conclusions), `problems_solved` (`solved`), `problems_with_hints` (`solvedWithHints`), `problems_revealed` (`surrendered`, `movedOn`, `dismissed`), `problems_voided` (`voided`).
    - Tracks per-target `TargetPracticeState` (`id`, `name`, `status`: `"untested" | "solid" | "shaky" | "missed"`, `modes_tested`, `attempts`, `highest_rung`, `needs_retest`).
    - Tracks `retest_queue: list[PracticeRetestItem]` (`problem_call_id`, `statement`, `topic`, `targets`, `target_names`):
      - Non-voided conclusion with `retest=True` or `outcome in ("surrendered", "movedOn", "dismissed")` pushes/updates item in `retest_queue`.
      - Clean `"solved"` conclusion removes matching targets/topic from `retest_queue`.
      - `"voided"` conclusion with `retest=False` does not add to `retest_queue` and does not count toward `problems_attempted`.
    - Tracks `active_problem: ActivePracticeCounters | None` (`tool_call_id`, `attempts`, `hints`) where `ask` does NOT increment `attempts` or `hints`, `hint` increments `hints`, and `submit` increments `attempts`.
  - Add `format_practice_ledger_for_prompt(ledger: PracticeLedger) -> str` returning the compact `## Live practice state (authoritative — derived from the full session record)` section (progress counts, active problem counters, per-target status, and pending fresh-surface retest queue).
  - Add `PRACTICE_V2_ADDENDUM` documenting the dock action tags (`[CLARIFYING QUESTION]`, `[HINT REQUEST]`, `[SHOW SOLUTION]`, `[EASIER / STEP DOWN]`, `[FLAG BAD QUESTION]`), `outcome: "voided"` (same-turn replacement rule), and `practice_summary` (`[WRAP UP]`), appended dynamically at the end of Practice instructions in `turns.py` so `practice/00-base.md` and `practice/10-doctrine.md` remain untouched (`lh-prompt-hashes.json` stays green!).
- `backend/src/verstehen/teaching/practice/tools.py`
  - Register `practice_summary` tool (`PracticeSummaryInput`, resolves any target names via `resolve_target_id` if `graph_nodes` is provided, rejects if a problem is still active? Wait: allow `practice_summary` during pause OR when wrapping up — if a problem is active and the learner clicked Wrap up, either dismiss/conclude or allow `practice_summary` cleanly; specifically, Wrap up is enabled in the pause between problems or when at least 1 problem was posed, and if called while a problem is active we reject or allow — simplest & cleanest: **Wrap up** button is enabled when `!activeProblem && ledger.problemsAttempted > 0` OR if `activeProblem` is open, clicking **Wrap up** is disabled with a tooltip *"Finish or dismiss the active problem first"* — zero ambiguous active-problem state!).
  - Update `PracticeTools`:
    - `CONCLUDE_DESCRIPTION` & `validate_conclude`: support `outcome="voided"`. When `outcome == "voided"`, return a distinct ack telling the model it may immediately pose a gentler/fixed replacement `problem` in this same turn (without waiting for `[NEXT PROBLEM]`).
    - Normal concludes (`solved`, `solvedWithHints`, `movedOn`, `surrendered`) still return `CONCLUDE_ACK_TEXT` and follow the pause law.
- `backend/src/verstehen/session/turns.py`
  - Add optional `action: PracticeAction | None = None` to `TurnInput` (only accepted on `type == "thinking"`).
  - Allow empty `text` and no `images` on `type == "thinking"` when `action in ("hint", "show-solution", "step-down", "flag-bad")`; require non-empty text (or images for `submit`) on `submit` and non-empty text on `ask`.
  - Add `type == "wrap_up"` to `TurnInput` (practice-only, requires no active problem, appends `new_wrap_up_message()`).
  - In `TurnService._instructions(...)`, for `role == "practice"`, append `PRACTICE_V2_ADDENDUM` and `format_practice_ledger_for_prompt(fold_practice_ledger(history))` at the very end (after static base/doctrine + attached files + folder instructions + syllabus block, preserving prefix caching!).
- `backend/src/verstehen/store/entries.py`, `session/projection.py`, `session/rewind.py`, `session/cause.py`, `session/stations.py`, `teaching/chat/transcript.py`, `teaching/session_evidence/projection.py`, `sidechat/segments.py`
  - Add `"practice-wrap-up"` to `MarkerType` and learner-marker sets (`rewind.py`, `cause.py`, `projection.py`, `sidechat/segments.py`, `transcript.py`).
  - In `stations.py`: skip `"voided"` outcomes alongside `"dismissed"` so voided problems never pollute station attempt stats.
  - In `teaching/chat/transcript.py`: format `practice_summary` tool calls and `practice-wrap-up` / action-tagged `practice-thinking` cleanly so Chat's `read_session` (used by **Debrief in Chat**!) gets a crystal-clear transcript!

### 2. Frontend — API types, Practice ledger, Progress Strip, Dock Actions, Summary Card

- Regenerate `app/src/lib/api/schema.d.ts` via `uv run --project backend python tools/api_types.py`.
- `app/src/lib/practice/ledger.ts` *(new)* — pure TypeScript mirror of `fold_practice_ledger` over `Entry[]`.
- `app/src/lib/practice/state.ts` — add `PRACTICE_SUMMARY_TOOL = 'practice_summary'`, `PracticeAction` type.
- `app/src/lib/practice/conclude-card.svelte` — render `"voided"` cleanly (compact muted line `"Problem replaced."` or `"Voided"` badge, no model solution reveal).
- `app/src/lib/practice/thinking-card.svelte` — show a clean compact label/pill when `action` is set (`Clarifying question`, `Hint request`, `Show solution`, `Easier problem`, `Flagged bad question`) instead of always saying `"Your thinking"`.
- `app/src/lib/practice/practice-dock.svelte` — implement Option A dock layout:
  - Keep draft preservation on scroll & `hidden={!expanded}`.
  - Footer buttons: **Hint** (draft-preserving — sends `action: 'hint'` WITHOUT clearing `thinking` or `images`? Wait: images should be sent once so they aren't re-uploaded twice, while text draft stays in `thinking`!), **Ask** (disabled when `!thinking.trim()`, sends `action: 'ask'` and clears box), **`⋯` menu** (`Show solution`, `Easier`, `Flag bad question`, each clickable even with empty text and clears box on send), and **Submit thinking**.
- `app/src/lib/practice/practice-progress-strip.svelte` *(new)* — slim clickable bar mounted at the top of Practice sessions showing live counts (`X solved · Y hints · Z retests pending`) + **Wrap up** button (enabled when `!activeProblem && !busy && !compacting && ledger.problemsAttempted > 0`); clicking the strip expands per-target status badges (`Solid` / `Shaky` / `Missed` / `Untested`, modes `R/D/C`) and the pending retest queue.
- `app/src/lib/practice/practice-summary-card.svelte` *(new)* — renders `practice_summary` tool call output with:
  - Summary prose + **Solid**, **Needs more practice**, and **Needs remedial teaching** sections.
  - **Practice again** button (on `Needs more practice`) → creates new `practice` session seeded with those targets (resolved from graph or topic notes) + inherits `folder_id` & `syllabus_block` link + navigates + stashes opening prompt (matching `prepare-session-card.svelte`'s idempotent request-id & folder-fallback pattern!).
  - **Start remedial Teach** button (on `Needs remedial teaching`) → creates new `teach` session seeded with those items + inherits `folder_id` & `syllabus_block` link.
  - **Debrief in Chat** button (shown whenever `needsPractice.length > 0 || remedialTeach.length > 0`) → creates new `chat` session in the same `folder_id` with an opening prompt naming the Practice session ID/title and the exact missed/remedial items so Chat immediately calls `read_session` and walks through them back-and-forth.
- `app/src/lib/session/controller.svelte.ts` — update `sendThinking(action?: PracticeAction)` (preserving `thinkingDraft` when `action === 'hint'`, allowing empty text for `hint`/`show-solution`/`step-down`/`flag-bad`, requiring text for `ask`), add `sendWrapUp()`.
- `app/src/lib/components/session-thread.svelte` & `app/src/lib/teaching/transcript-items.ts` (wherever transcript items map tool calls) — wire `PracticeProgressStrip`, `PracticeSummaryCard`, `practice-wrap-up` marker, and `PracticeDock`'s `onaction`.

### 3. Tests, Verify Flows & Docs

- **Backend tests (`backend/tests/teaching/`):**
  - `test_practice_ledger.py` *(new)*: fold counts, retest queue push/clear on retest solve, `voided` exclusion, `ask` vs `hint` vs `submit` active counters, compaction survival, prompt formatter output.
  - `test_practice.py`: dock actions (`ask`, `hint`, `show-solution`, `step-down`, `flag-bad` validation & marker content), `voided` same-turn replacement, `wrap_up` input + `practice_summary` tool execution, `stations.py` ignoring `voided`, `lh-prompt-hashes.json` unchanged.
- **Frontend unit tests (`app/src/lib/practice/`):**
  - `ledger.test.ts` *(new)*: parity with Python ledger cases.
  - `practice-dock.svelte.test.ts`: Hint preserves draft, Ask requires text, `⋯` menu actions (`Show solution`, `Easier`, `Flag bad question`) fire with empty or non-empty draft.
  - `practice-summary-card.svelte.test.ts` *(new)*: renders Solid / Needs practice / Remedial teach, launches `practice`, `teach`, and `chat` follow-ups preserving `folder_id` & `syllabus_block`.
- **Playwright verify flow (`app/verify/teaching/practice-v2.flow.ts` + script + `docs/feature-map.md`):**
  - Exercises dock actions (`Hint` preserving draft, `Ask`, `⋯` → `Easier` with `voided` replacement), live progress strip expansion & retest queue, **Wrap up** → `practice_summary` recap card with `Practice again`, `Start remedial Teach`, and `Debrief in Chat` buttons, with desktop screenshot verified.
- **Docs:**
  - `docs/decisions.md` (record Practice v2 extensions vs. LearnHarness).
  - `docs/architecture/teaching.md` (or `session.md`), `docs/status.md`, `docs/feature-map.md`.
