# Knowledge graph

Owns the knowledge graph: propositions, chains, coverage of what was taught, sources (sessions
and imported notes), the extraction pipeline that grows the graph, and the graph page.

LearnHarness spec: [knowledge graph and imports](../learnharness/knowledge-graph.md).

## Code map

Backend, `backend/src/verstehen/graph/`:

| File | What it holds |
|---|---|
| `extraction_service.py` | `ExtractionService`: app-wide source runs (one per source), serial batches per source, the FIFO audit and merge gate, notes imports, abort, `deleting_source` wind-down context |
| `extractor.py`, `auditor.py`, `prompts.py` | the extractor and auditor agents with LH's prompts and tool texts (whole extractor prompts live in `teaching/prompts/extraction/`, byte-identical to their previous defaults; the auditor stays fixed); findings are healed and validated against the canonical `merge.py` models |
| `candidates.py` | BM25 candidate pages for the auditor |
| `merge.py` | the canonical findings and audit-verdict models, deterministic merge, and chain simplification, committed with coverage or a notes checkpoint in one transaction |
| `coverage.py` | which teacher prose (or, for a Code session, which conversation prose) is covered, fingerprints, batching |
| `conversation_sources.py` | resolves graph message provenance against Code extraction history and returns matching prose with nearby messages |
| `code_transcripts.py` | readers of Claude Code, Codex, pi and Oh My Pi transcript files. `read_history` combines embedded files with locally retained external prose for extraction and coverage |
| `service.py` | `GraphService`: snapshot, node deletion, positions, render settings, source organization and deletion, costs |
| `model.py`, `snapshot.py` | read-time merging (identity, aliases, chains), derived edges and implications, birth-session clusters, session index and birth-session formatters (`format_graph_sessions`, `format_graph_propositions`) |
| `organization.py`, `deletion.py`, `positions.py` | folders and moves (including `set-folder-instructions`, see [session](session.md#data-and-events)), deletion modes, position sanitization |
| `notes.py`, `pdf_markdown.py`, `pdf/markdown.py` | notes files and PDF-to-Markdown in the PyMuPDF child |
| `context.py` | the `graph-context` marker for a session started from picks |
| `render_settings.py`, `costs.py`, `errors.py` | render settings sanitizer, cost summary, `GraphRefused` |

Frontend, `app/src/lib/graph/` and the `/graph` route:

| File | What it holds |
|---|---|
| `graph-page.svelte`, `controller.svelte.ts` | the page and its data: the snapshot and render settings load together, costs and status after the first paint; `graph-changed` refetches the snapshot and costs unless the page's own position save made it; `sessions-changed` retitles clusters from `GET /api/graph/titles`; `extractions-changed` refreshes the extraction status |
| `canvas.ts`, `graph-canvas.svelte` | the TypeScript port of LH's Canvas 2D renderer with a d3-zoom camera; the live d3-force simulation is built on the first node press or physics change, and `pickNode` hit-tests without allocating; node and region labels wrap and ellipsize between whole graphemes (`Intl.Segmenter`), so emoji, flags, and accents never split |
| `layout.ts`, `layout-settle.ts` | the d3-force layout and the page-side settle |
| `node-card.svelte`, `code-source-dialog.svelte` | the concept detail card and its local Code source excerpts |
| `chain-table*.ts/.svelte`, `source-*.svelte`, `source-*.ts`, `tree-*.ts` | the chains table, folders, drag moves (`source-drop.svelte.ts`, shared with the sidebar), the sidebar tree builder in `source-organization.ts`, keyboard navigation |
| `graph-folder-filter.svelte`, `graph-folder-selection.svelte.ts`, `search.ts` | the folder filter: the funnel popover, its remembered choice, and the visibility ids that combine it with the node search |
| `picks*.ts`, `node-picker.svelte` | the shared pick selection for starting a session. The graph toolbar wraps the selection and launch actions on narrow screens. |
| `confirm-delete-dialog.svelte`, `delete-*-dialog.svelte` | Shared confirmation, busy and retry controls. Node, source and session dialogs own the choices and deletion requests. |
| `coverage-ring.svelte`, `coverage-menu-block.svelte`, `extract-now-button.svelte` | coverage in the lesson header and session menu |
| `render-settings*.ts/.svelte`, `cost-control.svelte`, `pipeline-pills.svelte`, `import-notes.svelte` | settings panel, cost pill, running extractions, notes import |

## How it works

- **Narrow Chains view.** Below 640 px, search sits under the count. The tree uses 12 px
  indentation per level and hides row dates while keeping the Created sort button. The selection
  bar sits below the scrolling list so wrapped actions leave the last row accessible. On touch
  screens the checkbox and expand controls each have a 44 px target.

- **Extraction.** When a turn settles, `ExtractionService.trigger` runs if extraction is on, enough
  teacher prose is uncovered (`graph.extraction_chunk_tokens`, default 4,096), and background
  consent allows it. Successful assessment corrections count as teacher prose for extraction,
  even when the tutor gives no separate explanation. **Extract now** and notes imports are foreground.
- **Extraction before rewind.** With the learner's consent, `ExtractionService.extract_entries`
  waits for any current run and checks which of the selected tutor entries still lack coverage.
  It runs the foreground pipeline on those entries only, even when automatic extraction is off.
  Incomplete coverage blocks deletion. Completed batches remain covered on retry. Stopping a
  tutor turn for rewind suppresses automatic extraction. A failed in-flight run reports the
  failure to the learner before another attempt can use their subscription.
- **Starting a run.** `ExtractionService.start` holds the source with a `queued` row (abortable) while
  it checks coverage, then model readiness, then coverage again; nothing uncovered starts nothing.
  A failed start or run records a sanitized `failure_reason` (`format_extraction_error`, at most 200
  sessions), and an aborted batch keeps the failures of batches that already settled. Refused notes
  imports never enter the source tree.
- **Code sessions extract like teaching sessions.** `ExtractionService.run_session`, `coverage`, `trigger`, and
  Extract now treat a `code` session like a `teach` one, with its prose from `code_messages` (the conversation
  history of [terminal](terminal.md), read as a stream and hashed off the event loop: `LEARNER [id] …` and `AGENT [id] …` lines, thinking, tool calls, and tool
  results never read) and the Code sessions extraction prompt, which keeps only ideas explained to or by the learner. A
  message is fingerprinted like a teacher message. An external activation retains the prose locally,
  even after the original file disappears. When the same conversation is in embedded history, a retained
  message keeps the embedded message id and coverage fingerprint. A missing embedded file leaves
  its coverage rows and any retained messages. An unreadable file is named in the coverage's `unreadable_reason`
  (not `failure_reason`, which stays a run's failure) whenever coverage is read. A recognised prose record that
  lacks a required field (Claude `uuid` or message content, a Codex message's role or content, a pi message's `id`, a prose block's
  `text`, or a pi file whose first line is not a version 3 session header, ignoring Oh My Pi's leading title line) makes the transcript unreadable, while Claude compaction summaries (`isCompactSummary`), CLI envelopes (`<command-name>` and the other
  slash-command and local-command records, whole-record matches only), the two `[Request interrupted by user…]`
  markers, metadata, and non-prose blocks are skipped; a
  partial last record, even mid-character, is ignored. A Code `trigger` that arrives during a run is remembered and rechecked once when
  the run ends (teaching keeps LearnHarness's skip). The extractor tool's `messageId` description and retry
  messages name `LEARNER [id]` or `AGENT [id]` for Code runs (`CodeFindings`), `TEACHER [id]` otherwise. `GET /api/sessions/{id}/coverage` answers for Code sessions (the
  session detail's `coverage` stays null). The graph names a Code session's source `Code · {folder name}`
  (snapshot titles, cluster labels, the session index, costs); the editable directory label stays the plain
  title. The snapshot counts `code_sessions` for the Graph-rendering-off summary.
- **External Code provenance.** Generic and Oh My Pi messages use opaque graph message ids. When
  an embedded and an external session share a conversation, either session can reuse coverage for
  the matching messages from the other. A concept's embedded source can read those same
  retained messages when the original file is unavailable. While an external conversation is paused,
  both coverage and source lookup use its retained prose for any matching embedded history.
- **A deleted session is never written.** `merge_findings` checks inside the graph transaction that a session
  source still exists (sync can delete it between audit and merge) and drops the write otherwise, for teaching
  and Code alike.
- **Batch inputs.** Lesson extraction reads only assistant entries and `send_to_user` results
  plus coverage for the current session. Code extraction reads the transcript instead. Both
  share the notes batch loop, which builds each prompt on demand and records completed work
  even when a later batch fails or is cancelled.
- **Pipeline.** For each batch: the extractor proposes propositions and chains; the auditor reviews
  them against BM25 candidates; the merge applies the verdicts deterministically and commits with
  the coverage or checkpoint. Each stage enters `async with model:` around `run_submit_agent` so
  stateful providers (`CodexModel`) close their run threads before the audit lock is awaited. Audit
  and merge are serialized app-wide (FIFO). Neither agent has a
  turn cap (LH `c7dd027b`); `run_submit_agent` loops until a submission is accepted (a rejected one goes back to the model
  as a tool error) and fails if the model stops without one.
- **Stored as ledgers, merged on read.** A node's first row is its identity; later assertions are
  link rows. `GET /api/graph` merges identities, aliases, and chains at read time, as LH does.
- **The page settles the layout.** The server only stores positions. When nodes lack one and
  Graph rendering is on, the page runs the settle and saves it with `PUT /api/graph/positions`.
- **Position saves** use node IDs and the first chain in each group with the same premises
  and conclusion. Only visible implications get their own position. This avoids constructing
  the graph view, edges and labels to validate a layout.
- **Position saves return their revision.** The page skips the refetch for revisions created
  by its own saves. A save that changes nothing returns a null revision. A snapshot older
  than the position save retains the saved positions.
- **Loading order.** The snapshot (with the teaching, practice and code session counts the summary
  needs), the Graph settings and the render settings are requested together; costs and extraction
  status are requested only after the graph has arrived. Costs title their sources from sessions
  and notes sources without reading the whole ledger.
- **Folder filter (view only).** The graph page reads the shared source organization with
  `SourceDirectoryReader` and lists the folders whose subtree holds a source with propositions
  (`graphFolderIds`). The chains table, source search, moves and filter use the same
  `folderPath` walk. It stops at a missing parent or a repeated folder ID.
  Ticking a folder includes its listed subfolders; the ticked set is remembered
  in `localStorage` (`verstehen-graph-folder-filter`) and folders that no longer exist drop out
  silently. A proposition shows when any of its sources sits directly in a ticked folder (a source
  in a parent folder does not count); an implication node shows only when its conclusion and every
  premise show, also under a node search (`visibleNodeIds`). Open node detail cards and node context
  menus share the same visibility predicate (`isNodeShown`) as the canvas and close when their node
  is hidden or deleted. Nothing in the graph or the organization changes.
- **Picks.** One selection is shared by the new-session screen and the graph page. Sending adds the
  `graph-context` marker, projected to the model before the learner's first message.
- **Deletion modes.** Deleting a session uses `preserve-graph` or `delete-nodes` (remove what only
  this session added). Deletion waits up to ten seconds for the session's extraction to wind down.
- **Prober graph tools** (`list_sessions`, `list_propositions`) exist only while extraction and
  `agent.graph_tools` are both on; the practitioner gets the same two tools under the same gate.
- **Practice and chat sessions never extract.** `POST /api/graph/coverage/extract`
  refuses them with 400, their detail has `coverage = null`, and the UI hides the coverage ring, the
  session menu's coverage block. Picks started in
  practice mode add the same `graph-context` marker, shown as the collapsed Graph context card. The
  chains table leaves out Practice sources and includes Teaching, Code and Chat sources, and the summary view counts
  practice sessions on their own row. The Chat agent reads the canonical derived graph (`get_graph`)
  via `list_graph_nodes` and `read_graph_node` and validates `prepare_session` picks against
  `MAX_GRAPH_CONTEXT_PICKS` (64).

## Syllabus graph context

Teaching and Practice use the same 64-concept limit for syllabus launches. Picks come
from manual links and concepts derived from linked sessions, starting with the current
block and then its direct prerequisites. A shared concept occupies one slot. Reasoning
chains require all premises and the conclusion to be present. The separate syllabus
coverage check can also consider other graph concepts from the course folder.

## Data and events

- Tables: `graph_nodes`, `graph_node_links`, `graph_chains`, `graph_coverage`,
  `graph_checkpoints`, `graph_sources`, `graph_source_folders`, `graph_source_placements`,
  `graph_positions`, `graph_revision`; extractor and auditor rows in `usage` ([store](store.md)).
- Reads for the page: `GET /api/graph` (snapshot, with `teach_sessions` and `practice_sessions`),
  `GET /api/graph/titles` (every session's title, for retitling), `GET /api/graph/costs`,
  `GET /api/graph/status`; `PUT /api/graph/positions` answers with its revision.
- Notifications: `graph-changed` (with the new revision, after a commit that changed the
  ledgers; a no-op transaction sends nothing) and `extractions-changed`.
- Settings: `graph.enabled`, `graph.rendering`, `graph.extraction_chunk_tokens`,
  `agent.graph_tools`; render settings under the `graph_render_settings` settings key.

## Collaborators

- `SessionService`, `TurnService`, and `GraphService` receive `ExtractionService` through their
  constructors (`TurnService` reads the graph directly from `GraphStore` and `SessionsStore` for
  prober graph tools). Extraction admits requests through the jobs' `WorkerAdmission`
  ([jobs](jobs.md)). `GraphService` deletes sessions through an injected function.

## Traps found in M1–M9

- **Coverage counts only teacher prose and delivered `send_to_user` text** (`teaching/prose.py`),
  the same selection side chat uses.
- **PyMuPDF documents are not thread-safe.** PDF workers and notes imports share a child process that handles one operation at a time.
  Notes use PyMuPDF spans for text and spacing, consulting word positions for leading-space
  list indentation. Markdown may differ from LearnHarness in symbol spacing and column order.
- **The `usage` table has no session foreign key** (notes sources use `src_…` ids); a trigger
  removes a deleted session's rows.
- **A click right after a drag is ignored while the simulation settles**, and a camera move closes
  the detail card, including the tail of a wheel zoom. Both are LH's behavior
  (`onPointerUp` treats a press while the simulation is active as a drag; `onCameraMove` clears the
  card). On a 3,000-node graph the settle lasts well over ten seconds, so clicks seem erratic.
  Changing either needs a decision.
- **A drag commit is expensive on the server**: every node's position is rewritten and synced
  (3,000 nodes take about three seconds), then the layout is saved once the settle ends.
- **Trackpad pinch inside the desktop app is unverified on QtWebEngine.** The flows cover wheel and
  Ctrl+wheel zoom in Chromium only; whether a two-finger pinch reaches the graph's Ctrl+wheel
  handler (rather than magnifying the page) has to be checked on the laptop.
- **Not ported yet:** the activity dock (M11), plugin knowledge picker.

The whole Lessons, Notes and Code sessions extraction prompts are editable in Settings → Prompts → Extraction (Code sessions is desktop only). Overrides and switches reuse prompt sync and Chat settings proposals. A run reads its prompt once under the shared prompt edit lock; blank extraction overrides fall back to the shipped text.

## Learner-approved Chat graph writes

`writing.py` contains pure ledger mutations; `proposals.py` validates cards, snapshots touched rows (and the chain ledger for chain additions) and builds readable previews. `proposal_tool.py` is offered only by Chat's turn setup, including Antigravity Chat. Code agents stay read-only with their 8 inspection tools. The duplicate check uses the existing candidate/auditor pipeline, foreground policy and worker admission, recording auditor usage against the Chat session before showing the card. Auditor failure produces a tool failure. Apply makes no model call. Code history reads (`load_code_session_history` / `read_code_session_messages` / `read_searchable_code_messages` in `code_transcripts.py`) merge retained prose from both `external_code_messages` and `code_agent_messages` with unpaused disk fallbacks and cooperative cancellation checks, feeding extraction, coverage, source excerpts, `read_session`, and broad `grep_sessions`.

New ideas and chains reuse the extraction merger's assertion constructors and get Chat-session provenance, without coverage or checkpoint rows. New chains are refused if they are duplicate/redundant or would simplify away existing reasoning. Edits update the identity row; exact repetitions of its old statement in aliases/link rows are replaced so it cannot survive as an alias. Merges retain the kept identity and append the moved assertions as its link rows, preserve provenance, rewrite chains, drop chains whose conclusion became one of their premises, collapse duplicate chains and remove stale positions. Delete uses `delete_node_traces`. Destructive previews list chains that disappear and say they cannot be undone.

Chat sources use ordinary session titles, appear in source organization, folders, snapshots, birth clusters, graph session listings and costs. The Chains table includes Chat sources; coverage and extraction remain disabled. A Chat Delete dialog reads graph provenance and offers graph-trace deletion when it has contributed ideas or chains.

**Known sync limitation:** graph tombstones identify ledger rows by sync id, not logical node id. A delayed peer link with a previously unseen sync id can recreate a merged or deleted node as a half-node. The local apply guard prevents a pending extraction from racing these writes. Fixing delayed peer assertions requires a separate protocol decision; no such change is included here.
