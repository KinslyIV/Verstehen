# Plan: LearnHarness v0.9.0 / v0.9.1 Quick Fixes & Reading/Navigation Polish (PR 1 of 3)

Approved 2026-12-16 on branch `t3/review-learnharness-090`.
Spec commits: LearnHarness `ac949a8d`, `5c61c749`, `7dd80c93`, `2e6c0c91`, `8792ebfd`, `54f98856`, `8668cab7`, `d233734b`, `946f7ddc`.

## Tasks

### 1. Claude Code `--permission-mode default` (LH `ac949a8d`)
- **Files:** `backend/src/verstehen/providers/claude_code/adapter.py`, `backend/tests/providers/test_claude_code*.py`.
- **Behavior:** Pass `permission_mode="default"` in `lockdown_options()` so a user's Claude Code settings `defaultMode` (e.g. `plan`) cannot break tutoring sessions.
- **Tests:** Assert `lockdown_options()` sets `permission_mode="default"`.

### 2. Compaction cut skips failed/aborted assistant turns (LH `5c61c749`)
- **Files:** `backend/src/verstehen/teaching/compaction.py`, `backend/tests/session/test_compaction.py`.
- **Behavior:** In `compaction_cut_index()`, exclude `AssistantEntry` entries with `stop_reason in ("error", "aborted")` from both cut candidates (`points`) and recent-token accumulation, while keeping them non-null for the backward non-content sweep so the sweep stops before walking onto them.
- **Tests:** Unit tests verifying compaction never cuts onto a failed/aborted assistant turn and preserves preceding tool results on retry.

### 3. Markdown copy buttons & Markdown-preserving text selections (LH `7dd80c93`, `2e6c0c91`, `8792ebfd`, `54f98856`)
- **Files:**
  - `app/src/lib/markdown/block-text.ts`
  - `app/src/lib/markdown/nodes.svelte`
  - `app/src/lib/markdown/mermaid-block.svelte`
  - `app/src/lib/sidechat/selection.ts`
  - `app/src/lib/sidechat/lesson-selection.svelte`
  - Tests: `app/src/routes/markdown.svelte.test.ts`, `app/src/lib/sidechat/lesson-selection.svelte.test.ts` (and/or `selection.test.ts`).
- **Behavior:**
  - **Display math copy:** Copy TeX wrapped in display delimiters (`$$\n<tex>\n$$`, or `$$<tex>$$` matching LH `7dd80c93` — check LH `7dd80c93` exact format) instead of bare TeX.
  - **Mermaid copy:** Copy fenced Markdown (` ```mermaid\n<source>\n``` `), using a longer fence or tildes if the source contains backtick fences.
  - **Table copy (`tableMarkdown`):** Preserve inline formatting inside cells (`strong` → `**...**`, `em` → `*...*`, `del` → `~~...~~`, `a` → `[text](href)`), in addition to inline `code` and KaTeX math.
  - **Text selections (`selectedText` / `selection.ts`):** Reconstruct Markdown from the selected DOM range when selecting across formatted prose (headings, bold, italic, strikethrough, inline code, links, lists, blockquotes, display/inline math, GFM tables, fenced code blocks, and rendered Mermaid diagrams — attach raw source metadata to rendered Mermaid containers if needed so partial/full diagram selections emit the fenced Markdown). Feed this Markdown to both **Ask** and **Side chat**.
- **Tests:** Vitest coverage for display math copy, Mermaid fenced copy, table inline formatting copy, and Markdown reconstruction for selections spanning prose, math, tables, code, and Mermaid diagrams.

### 4. Clickable live Plan nodes & edge-to-edge expanded views (LH `8668cab7`, `d233734b`, `946f7ddc`)
- **Files:**
  - `app/src/lib/teaching/plan.ts` (or new `plan-navigation.ts`)
  - `app/src/lib/teaching/plan-diagram.svelte`
  - `app/src/lib/components/session-thread.svelte`
  - `app/src/routes/(lesson)/+layout.svelte` (wiring jump callback if Plan tab lives in layout)
  - `app/src/lib/markdown/mermaid-block.svelte`
  - `app/src/lib/teaching/image-card.svelte`
  - `app/src/lib/components/zoom-dialog.svelte`
  - Tests & verify flows: `app/src/lib/teaching/teaching.test.ts`, `app/src/lib/teaching/image-card.svelte.test.ts`, `app/src/lib/markdown/mermaid-block.svelte.test.ts`, and Playwright verify flow(s) in `app/verify/teaching/` (extend `teach-predict-check.flow.ts` or add a focused flow).
- **Behavior:**
  - **Plan node jump:** Derive `firstTeachingStepByNode` from session entries matching LH `8668cab7` (`src/core/session-navigation.ts`): a `predict` question introduces the next tutor prose block; a `check` question links to the preceding tutor prose block; legacy fallback links to the question's assistant entry. Stop across user turns / non-divider breaks; ignore compaction dividers.
  - Linked nodes in the live Plan diagram (`statuses` present) are interactive (clickable + keyboard-activatable, pointer cursor, accessible label/title). Clicking a linked node scrolls the transcript to the target prose block and applies a brief visual highlight; if the expanded Plan dialog is open, it closes first and then jumps.
  - **Edge-to-edge full-window expanded views:**
    - Add an **Expand** button to the live Plan toolbar in `plan-diagram.svelte` that opens an interactive pan/zoom Plan canvas filling the full viewport edge-to-edge inside `ZoomDialog` (with clickable nodes preserved).
    - Update `mermaid-block.svelte` so **Expand** opens the rendered Mermaid diagram full-window edge-to-edge inside `ZoomDialog` (replacing the inline expand toggle).
    - Update `image-card.svelte` so the zoomed image inside `ZoomDialog` fills edge-to-edge (`100vw` / `100dvh`, no `2rem` inset).

## Verification
- Scoped `make check AREA='providers session teaching sidechat'` during implementation.
- Scoped `make verify` for touched flows (`teach-predict-check` + any new/updated verify flow) with screenshot inspection.
- Full `make check` and `make verify` run by orchestrator before opening PR into `dev`.
- Update `docs/status.md`, `docs/feature-map.md`, `docs/roadmap.md`, and relevant `docs/architecture/` docs before PR.
