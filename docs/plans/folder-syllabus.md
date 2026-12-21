# Folder Syllabus

## Overview

**What changes.** Any sidebar folder can hold a **Syllabus** — a tracked course/study map made of
blocks (topics) with source anchors (e.g. `dwh Ch.1–2 · Ex 1`), objectives, optional/secondary flags,
and prerequisite arrows. Each block tracks its status, links Teaching/Practice/Chat sessions, links
Knowledge Graph concepts (both manually and automatically from linked sessions), and supports an
on-demand AI **Check coverage** pass with 1-click **Learn this** launches. The Chat agent can read a
folder's syllabus and propose creating or updating it via an interactive **Apply / Dismiss** proposal
card. LearnHarness has no built-in syllabus feature; this takes inspiration from community plugins
[Roadmap](https://github.com/Doshhhh/roadmap-learnharness) and
[ExamHarness](https://github.com/brimell/examharness) while deliberately omitting exam mode, marking
engines, exam generation, and mastery/recency/retention statistics.

**Structure afterwards.**

```
folder_syllabi (SQLite, synced) ──► SyllabusService (session/syllabi.py)
                                        ├──► API: /api/folders/{id}/syllabus*  ──► /folder/{id}/syllabus
                                        ├──► Chat tools: read_folder_syllabus, propose_syllabus
                                        ├──► Teacher/Practice tool (block-linked only): mark_syllabus_block_done
                                        └──► Coverage check (cheap model slot + cached report)
```

**What the learner notices.**
- Right-clicking any sidebar folder shows **Syllabus** (and folders with a syllabus show a subtle
  icon button on the folder row to open `/folder/{id}/syllabus` directly).
- The Syllabus page shows an interactive DAG (using the shared `PanZoom` + `ZoomControls`) and a
  compact List view, with a block detail panel for status, sessions, linked Knowledge Graph concepts,
  and coverage gaps.
- When Chat drafts a course plan for a folder, it can propose saving it directly as a tracked
  syllabus with a preview card (**Apply** / **Dismiss**).
- Works on both desktop and paired/remote devices (synced via SQLite migration
  `0030_folder_syllabi.sql`).

**Non-obvious effects.**
- Migration `0030_folder_syllabi.sql` adds the synced `folder_syllabi` table, so paired servers must
  be updated before sync resumes.
- Deleting a folder deletes its syllabus inside the same transaction. Deleting a session prunes its
  ID from any block's `session_ids`.
- Launching a Teaching or Practice session from a block stores `syllabus_block: {folder_id, block_id}`
  on the session's opening context metadata (synced with the session) so the agent receives the
  block's brief and the `mark_syllabus_block_done` tool.

## Behavior

### Data model (`store/syllabi.py`)

One `FolderSyllabus` per `folder_id`:
- `title`: string (defaults to folder name)
- `description`: optional short string
- `exam_date`: optional ISO date (`YYYY-MM-DD`, shown in the header as a simple countdown; no scheduling engine or nudges)
- `blocks`: ordered list of `SyllabusBlock`:
  - `id`: short stable ID (slug or UUID)
  - `title`: string (e.g. `Block 1: DWH Arch & OLAP`)
  - `sources`: optional short anchor string (e.g. `dwh Ch.1–2 · Ex 1`)
  - `priority`: optional `'high' | 'medium' | 'low'`
  - `target_date`: optional ISO date (`YYYY-MM-DD`)
  - `notes`: optional Markdown/text notes for the block (set by Chat in `propose_syllabus` or edited manually; Teaching/Practice agents never modify it)
  - `objectives`: list of strings (optional learning objectives)
  - `optional`: boolean (default `false`; secondary/optional blocks render with dashed edges/badge)
  - `depends_on`: list of prerequisite `block.id`s (validated acyclic DAG; unknown IDs rejected)
  - `status`: `'not_started' | 'in_progress' | 'done' | 'skipped'`
  - `session_ids`: list of linked session IDs
  - `concept_ids`: list of manually linked Knowledge Graph proposition/concept IDs
- `coverage`: optional `CoverageReport`:
  - `checked_at`: ISO timestamp
  - `fingerprint`: hash of syllabus blocks/objectives + graph revision (lets the UI show an
    *Outdated* badge when either changes)
  - `blocks`: per-block results (`status`: `'covered' | 'partial' | 'missing'`, `reason`, and
    per-objective `{objective, status, reason}`)

### Linking concepts & sessions

- **Manual concept links:** Searchable Knowledge Graph picker on each block (defaults to concepts
  from sessions in that folder, with a toggle to search the whole graph).
- **Automatic concept links:** Any Knowledge Graph concept whose provenance includes a session linked
  to that block is shown automatically on the block (deduplicated against manual links; zero model
  calls).
- **Session links:** Launching a session from a block automatically creates it in that folder (so it
  inherits the folder's attached files and instructions) and appends its ID to `block.session_ids`.
  Learners can also manually link/unlink existing sessions.

### Launching sessions & block status

- **Start Lesson** (`teach`) / **Start Practice** (`practice`) on a block:
  - Creates a session in the syllabus's folder, links it to the block, and flips `not_started` →
    `in_progress` (leaves `done`/`skipped` unchanged).
  - Sends a compact opening prompt with the block's title, source anchors, and objectives. For
    Practice, seeds `graph_context` with the block's linked concepts when present.
  - Inside a block-linked Teaching or Practice session, the agent sees the block's brief in its
    system context and gets one tool: `mark_syllabus_block_done()` (marks the linked block `done`;
    no note appending).
- **Learn this** on a `partial` or `missing` coverage item:
  - Same as **Start Lesson**, targeted specifically at that missing/partial objective.
- Manual status control (`Not started`, `In progress`, `Done`, `Skipped`) is always available on the
  Syllabus page.

### Chat agent integration

- `read_folder_syllabus(folder_id)`: returns the folder's current syllabus (or indicates none exists)
  plus available folders if `folder_id` is omitted.
- `propose_syllabus(folder_id, title, description, blocks)`: validates the DAG (no cycles, valid
  prerequisite IDs) and emits a Chat proposal card (following `teaching/chat/proposals.py`).
  - The card previews the proposed blocks/dependencies and highlights additions, updates, or
    removals relative to the current syllabus.
  - Clicking **Apply** saves the syllabus (preserving existing `status`, `session_ids`, and
    `concept_ids` for blocks whose IDs match); **Dismiss** discards it.

### On-demand AI Coverage Check

- Triggered only when the learner clicks **Check coverage** on the Syllabus page.
- Runs one model request (using the configured **Cheap** model slot) comparing the folder's syllabus
  blocks/objectives against the folder's Knowledge Graph concepts (plus any manually linked concepts
  from outside the folder).
- Saves the structured `CoverageReport` onto the folder's syllabus and emits a `syllabus-changed`
  notification so open views refresh immediately.

### Page UI (`/folder/[id]/syllabus`)

- **Header:** Folder name, optional `exam_date` badge (e.g. `Exam: Jul 15 · 12d left`), progress
  count (`X of Y core blocks done`), **Check coverage** button (with loading state & *Outdated*
  badge when stale), **Add block** button, and **Graph / List** toggle.
- **Graph view:** Interactive Mermaid DAG inside the shared `PanZoom` + `ZoomControls` surface.
  Solid arrows for core blocks, dashed arrows/styling for optional blocks, clear status indicator per
  node. Clicking a node selects that block.
- **List view:** Compact ordered list (topological order: prerequisites first) showing status,
  priority badge, target date, and source anchor — default on narrow phone screens, toggleable on
  desktop.
- **Block detail panel:**
  - Status selector, inline edit/delete for title, sources, priority, target date, optional flag,
    prerequisites, objectives, and notes.
  - **Start Lesson** / **Start Practice** buttons + linked sessions list + **Link session…**.
  - **Knowledge concepts** (derived from linked sessions + manually linked, with searchable picker
    and click-through to `/graph`).
  - **Coverage** section (per-objective `covered` / `partial` / `missing` badges + **Learn this**).

### Not in scope

- Exam mode, timers, solution redaction, marking engine, exam generator.
- Mastery scores, recency decay, retention curves, or automated scheduling/reminders.
- Extra question formats (tracked as a separate follow-up).

## Tasks

1. **Storage & sync.** Migration `0030_folder_syllabi.sql` (`folder_syllabi` table) + lock update.
   `store/syllabi.py` (`SyllabiStore` + Pydantic models + DAG cycle validation). Hook cleanup into
   folder deletion (`store/graph.py`) and session deletion (`store/sessions.py`). Register
   `folder_syllabi` in `store/sync.py`.
2. **Service & API.** `session/syllabi.py` (`SyllabusService`: CRUD, merge-preserving apply,
   derived concept lookup from graph provenance, session launch linking, `mark_block_done`, and
   on-demand AI coverage check). `api/syllabi.py` routes under `/api/folders/{folder_id}/syllabus`
   plus SSE `syllabus-changed` event. Wire in `app.py`; regenerate `schema.d.ts`.
3. **Agent tools.**
   - Chat: `read_folder_syllabus` and `propose_syllabus` in `teaching/chat/` + proposal apply/dismiss
     handler.
   - Teaching/Practice: inject block brief and `mark_syllabus_block_done` tool when the session is
     linked to a syllabus block.
4. **Frontend.** `app/src/lib/syllabus/` (store/controller, DAG renderer with `PanZoom`, list view,
   block detail panel, concept picker, block editor dialog), Chat proposal card for `propose_syllabus`,
   sidebar folder row menu item + syllabus icon button, and route
   `app/src/routes/(lesson)/folder/[id]/syllabus/+page.svelte`.
5. **Docs & verification.** Update `docs/decisions.md`, `docs/feature-map.md`, `docs/status.md`, and
   relevant area docs. Add backend tests, Vitest component tests, and a Playwright verify flow.

## Tests

- `backend/tests/teaching/test_syllabi.py`: CRUD, DAG cycle rejection, merge-preserving proposal
  apply, folder/session deletion cleanup, derived concept provenance, `mark_syllabus_block_done`
  tool, coverage check with `FunctionModel`, sync round-trip.
- `app/src/lib/syllabus/*.test.ts`: DAG/list rendering, selecting/editing blocks, status changes,
  concept picker, Chat proposal preview/apply/dismiss, coverage display & **Learn this** launch.
- `app/verify/teaching/folder-syllabus.flow.ts`: create syllabus from Chat proposal card, open
  `/folder/{id}/syllabus`, inspect DAG and block detail, link a concept, run **Check coverage**,
  launch a lesson from a block, and verify status update. Screenshots on desktop and phone width.
