# Folder instructions and practice history

## Overview

**What changes.** Three additions, approved by the user as one task:

1. **Folder instructions.** A sidebar folder's menu gains **Instructions…**: optional freeform
   Markdown saved on the folder itself, so it syncs with the folder to every device. Every
   Teaching (prober included), Practice and Chat session in that folder or any folder below it
   reads its folder chain's instructions on its next turn, existing sessions included; the more
   specific (deeper) folder takes precedence. Code sessions never read them. A Practice session
   started from Station Practice is placed in its lesson's folder, so it inherits the same
   instructions.
2. **Station practice order.** The ideas a Station Practice launch sends stay least solved first;
   ties go to the idea practised longest ago, never-practised ideas first, then the station's
   order. Nothing about earlier outcomes is added to the model's context.
3. **Practice history.** Station Practice shows three levels, derived on read from existing
   practice records: a station's ideas, distinct problems and last practice; per idea, concluded
   recall/discrimination/composition counts, solved independently vs with hints, and last
   practice; per idea, each attempt (date, mode, outcome, hint rung, miss class) linking to the
   problem in its original session.

LearnHarness has none of these (no folders, no Station Practice), so all three are Verstehen-only.

**Structure afterwards.**

```
graph_source_folders payload {id, name, parent_id, …, instructions?}   (synced ledger row)
        │  organization action set-folder-instructions
        ▼
GraphStore.folder_instructions(session_id) → outermost … nearest
        │
TurnService.build_agent ── instructions += folder_instructions_block   (teach/prober, practice, chat)

entries (problem, conclude, dismissed) ─► practice_attempts ─► StationService.plan
        StationPlan.attempts (each once, with targets)  Station.problems/last_practiced
        StationIdea.modes/independent/with_hints/last_practiced
                                        ▼
/stations: card line ─► expanded ideas with counts ─► idea history ─► /session/{id}?problem={entry}
```

**What the learner notices.** The folder menu's **Instructions…** dialog; a station card line
with problems and last practice; per-idea counts and an expandable history whose rows open the
problem in its session.

**Non-obvious effects.** Saving instructions changes the instructions of every session below the
folder, so each one's next turn is uncached once (as with folder files). An empty migration
(0023) makes older peers refuse the sync handshake, since an older peer rewriting a folder would
drop its instructions. A folder payload without instructions is byte-for-byte unchanged.

## Tasks

1. **Folder instructions.** `SourceFolder.instructions` (left out of the payload when absent);
   action `set-folder-instructions` (`id`, `instructions`; blank clears; at most 10,000
   characters); `GraphStore.folder_instructions`; `TurnService` appends the block for every turn
   role and to the instruction text used for side-context and compaction budgets; Station
   Practice launches send the lesson's folder. UI: `folder-instructions-dialog.svelte` from the
   folder menu, on all clients.
2. **Station practice.** `practice_attempts` replaces `practice_outcomes`; `StationIdea`,
   `Station` and `StationPlan` gain the history fields; `practiceRequest` sorts with the new tie
   rules; the card, ideas and history UI; the session route's `?problem=` scrolls to that problem.
3. **Docs.** Area docs (`teaching.md`, `session.md`, `frontend-shell.md`, `graph.md`, `sync.md`),
   feature map, decisions, status.

## Tests

- Backend: inheritance and precedence through ancestors, blank clears, too long refused, block in
  teacher/prober/practice/chat turns and not when empty, payload unchanged without instructions;
  attempts with modes, rungs, miss classes, dismissed and moved-on, multi-target problems counted
  once per station, last practice, API fields.
- Vitest: launch order with ties; card line, idea counts, history rows and links; the dialog.
- Flows: `folder-instructions` (session area) and `station-practice` extended (teaching area).
