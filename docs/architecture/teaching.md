# Teaching and questions

Owns what the tutor is: the prober, teacher, practitioner, and general chat agents, their prompts, the question
and practice tools and answers, the phase and plan rules, `send_to_user`, the learner-file and image tools, and the
pure compaction logic. It knows nothing about HTTP or SQLite: it gets what it needs as arguments
and callbacks from `session/`.

LearnHarness spec: [teaching flow](../learnharness/teaching-flow.md),
[question tools](../learnharness/question-tools.md).

## Code map

Backend, `backend/src/verstehen/teaching/`:

| File | What it holds |
|---|---|
| `prober.py`, `teacher.py` | `build_prober` (with `probe_done` and its assessment) and `build_teacher`; both use `build_question_agent` |
| `prompts.py`, `prompts/` | `segment_keys` (an agent's fragments in order), `compose_instructions`, `side_chat_segment_keys`, `all_segment_agents`, and shipped/override reading (`source_text`, `read_override`, `fragment_text`, `join_fragments`); LH's prompt tree plus `chat/` (`00-base.md`, `10-tools.md`, and unnumbered bundled `guide.md`) and `code/` (`00-base.md`, `10-tools.md`) |
| `questions/` | `tools.py` (`ConversationAgentConfig.build` shares Pydantic AI defaults across Chat, Practice, Prober and Teacher, `QuestionTools` validates questions, `defer_question`), `schemas.py`, `validation.py`, `pending.py` (pending detection, dismissal and recovery tails, `needs_continuation`), `inputs.py` (answers, dismissals, recovery, the model-facing compact answer) |
| `prompts/` | `segments.ts` (segment names, the Teacher/Prober/Practice/Chat/Shared sections) and `segment-dialog.svelte` (view default, edit with Markdown or Preview, save and activate, delete, discard confirmation); `components/settings-prompts.svelte` is the Settings section that lists them |
| `practice/` | the practitioner: `schemas.py` (`problem`, `conclude`, `practice_summary` inputs, dock actions, ack texts), `healing.py` (weak-model argument healing, target id resolution against the whole graph), `state.py` (derived folds: active problem, pending dismissal, model solution, action tags), `ledger.py` (compaction-proof `fold_practice_ledger`, prompt formatter, `PRACTICE_V2_ADDENDUM`), `tools.py` (`PracticeGate`, all three tools, `build_practitioner`) |
| `chat/` | the general chat agent: `agent.py` (`build_chat`, `ConversationToolErrors`), `tools.py` (`chat_tools`: 9 read-only inspection tools, `prepare_session`, and `propose_settings_change`, using injected readers and the shared `MAX_GRAPH_CONTEXT_PICKS` limit), `proposals.py` (the proposable changes, their allowlist and validation, snapshots and card previews), `stale.py` (what changed since a proposal), `schemas.py` (`PrepareSessionPayload`, safe account and MCP shapes), `transcript.py` (`format_session_transcript` with serialized JSON char cap and base64 scrubbing) |
| `phases.py` | `has_probe_done`, `phase_at`, `handoff_owed`, tagged plan nodes |
| `handoff.py` | `HANDOFF_TEXT`, the probe-handoff marker's model text |
| `session/stations.py` | Station Practice: `StationService` and the pure derivation functions (see [Station Practice](#station-practice)); lives in `session/` because it reads sessions, entries, and the graph |
| `plan/` | `plan_init` (`tool.py`), the tree and statuses (`tree.py`), Mermaid parsing, `current_plan` and plan blocks (`history.py`) |
| `delivery.py` | `send_to_user` and the `NarrationGuard`, used by both agents when prose delivery is on (Claude models) |
| `prose.py` | `teacher_prose`: which text counts as teacher prose (shared by side chat and graph coverage) |
| `files/` | the learner-file tools `read`, `ls`, `find`, `grep`, with protected locations (including plugin data, the app database, and `backups/`) and the File access policy. `SourceAccess` takes the session's `extra_folders` and `extra_files` (attached paths): they are readable even when File access is restricted, a single attached file exposes only that file, and `denied()` still wins inside them. `session_source_access` builds it fresh per call, so a mid-session attach applies at once; the agent's file tools, `show_image`, and the `pdf` and `visual` workers (`jobs/runner.py`) all inherit the same session's paths, plus global mapped roots |
| `images.py`, `image_dimensions.py` | `show_image` and learner-image loading and normalization |
| `job_tools.py` | the `research`, `pdf`, `visual`, `demo` tools; they call an injected `start_job` |
| `graph_tools.py` | the prober's `list_sessions` and `list_propositions` |
| `session_evidence/` | the saved session evidence tools: `projection.py` (entries and side threads into LH's `sessions`, `events` and `side_messages` rows), `query.py` (`query_sessions`: events as table rows for `store/evidence_query.py`), `grep.py` (`grep_sessions`: regex or literal search with exact coordinates), `tools.py` (`SessionEvidenceService`: one query at a time in a worker thread, 5-second deadline, cancel; `session_evidence_tools`) |
| `compaction.py` | pure compaction: token estimates, the cut (skipping failed/aborted assistant replies), the summary prompt, `compacted_history` |
| `pdf/client.py`, `pdf/child.py` | a shared PDF subprocess serves snapshots from PDF jobs, figure tools, and notes imports |
| `tool_schema.py` | the model-facing tool input shapes |

Frontend, `app/src/lib/`:

| Folder | What it holds |
|---|---|
| `chat/` | `prepare-session-card.svelte`: inline 1-click Launch Card for `prepare_session` tool calls (kind badge, title, folder chip, picked node chips, opening prompt preview, deleted-folder fallback, and idempotent launch request IDs persisted in `sessionStorage` until navigation); `settings-proposal-card.svelte` (the `propose_settings_change` card) with `prompt-change.svelte`, `folder-instructions-change.svelte`, `mcp-command-change.svelte`, `terminal-change.svelte`, `settings-proposal.ts` (saved shapes, labels, outcome markers), and `line-diff.ts` |
| `practice/` | `state.ts` (mirrors `practice/state.py`), `practice-dock.svelte` (statement and YOUR THINKING `markdown-input.svelte` field, replaces the composer while a problem is active), `problem-card.svelte`, `thinking-card.svelte` (thinking as rendered Markdown), `conclude-card.svelte` with `metadata-popover.svelte` |
| `questions/` | `question-dock.svelte` (replaces the composer while a question is pending; its fields are `markdown-input.svelte`), `answered-card.svelte` (answers and thinking render through `learner-markdown.svelte`), `question-core.ts` (LH's `buildAnswer`, grading, shuffle, pending detection), keyboard rules, confidence inputs, the Esc dialogs, `tool-content.svelte`; adaptive layout in `question-layout.svelte.ts` (shared by pending and answered cards), `dock-switch.ts` (reading position and focus), `dock-height.ts` (the dock's height budget: caps the areas to the transcript's height, else scrolls the whole card) |
| `stations/` | the Station Practice page: `stations-page.svelte` (lessons list, plan, states), `station-card.svelte`, `stations.svelte.ts` (`StationsState`: reads, refetch on `verstehen:graph-changed` and `verstehen:sessions-changed`, a slower older response never wins), `practice-launch.svelte.ts` (`PracticeLaunch`: models, setup dialog, one request id per attempt, `stashOpening`, navigate), `stations.ts` (labels and the launch payload) |
| `teaching/` | phases and dividers, the probe assessment, the plan diagram (`plan-diagram.svelte`, `plan-layout.ts`, `plan-navigation.ts`: clickable live nodes jump to teaching passages, and Expand opens a full-window pan/zoom dialog), `send_to_user` prose and the shared index of tool replies and acknowledged job calls (`delivery.ts`), live tool results (`response-prose.ts`), image card (click to zoom edge-to-edge in the shared zoom dialog, see [jobs](jobs.md)), file-access helpers |

Mapped roots resolve local paths, the other backend's absolute paths, and portable
`mapped:<id>/<relative path>` references. Resolution still checks protected locations and refuses
symlink segments in mapped paths. Server file access defaults to restricted. A job-only upload
is readable only through that job's source override.

## How it works

The app reuses assembled prompts from the installed bundle by role and source directory.
Each composition reads the switches under the prompt edit lock. If any override is enabled,
it reads the current files instead. Only bundled text can enter the cache. Restart after editing bundled files.

Antigravity uses the same role tools and validation. Its hosted Pydantic AI run is marked
`hosted_tools` in run metadata: question and problem deferrals return acknowledgements immediately
and leave the host alive. The ACP reply supplies `NarrationGuard`'s response view across batches;
retry counts still belong to the same run. `AgyTurn` owns stopping and persistence for that reply
([session](session.md#turns-on-google-antigravity)); ordinary model runs keep their deferred stop.


- **Learner file paths.** Check the resolved path before opening it. Ancestors need search
  permission. The final open refuses symlinks and checks the open file is regular.
  Protected path comparisons fold case and normalize Unicode for case-insensitive volumes.
  `read` returns a bounded preview when a file's first line alone is over the output limit;
  `ls`, `find`, and `grep` refuse a limit below 1; `**` in a glob matches whole directories only.

- **Adaptive question layout.** When enabled outside the phone layout, `QuestionColumns` compares
  the question and answer heights on the stacked card itself. It remembers tall cards so typing
  or a change of width does not repeatedly reverse the decision. A tall question with options
  can widen the dock to 72rem within the transcript. At 46rem of card width it splits into a grid
  with the question on the left, options and confidence on the right, and thinking below.
  Short questions stay at the default width, with long code lines scrolling inside the block.
  Answered cards wait until they are near the viewport before measuring their own available
  width. In narrow option rows, the result tag sits below the answer text. The same controls
  stay mounted across a switch.
  `dock-switch.ts` tracks visible blocks and options so a resize can preserve the reading position
  without finding individual characters.
- **Dock height.** `dock-height.ts` subtracts fixed controls (the card's header with its
  Collapse button and `dock-footer.svelte` with the model picker, keyboard hint and submit
  controls) from the available height for both questions and practice. When the remaining scroll
  area would show fewer than about three lines, the whole card scrolls instead. The focused editor
  stays reachable. On focus or resize, the dock reveals the form when it fits and otherwise
  brings the submit button into view as far as the focused field allows.
  An arrangement change with no visible focus or reading anchor leaves the
  height change free to restore the current paragraph.

- **Which agent runs** is derived: the prober until a successful `probe_done`, then the teacher.
  `TurnState.role` reads `has_probe_done(entries)`.
- **Prompts** are composed fresh each turn: `system-prompt.md`, then the role's folder, then
  `shared/`. An override in `<data dir>/prompts/<segment>.md` applies only while its switch
  `agent.prompts[<segment>]` is on and the file is readable. Both modes use demonstrated reasoning to decide
  which consequential gaps to check. A single solution can establish multiple concepts. Keep local
  gaps on the current node and revise the map only for a structural prerequisite. Practice escalates
  hints as needed and requests fresh retests for assisted solutions. Side Chat matches depth to the
  question while protecting unfinished work. See [decisions](../decisions.md#teaching-and-questions).
  The upstream hashes and approved differences are pinned separately in the test fixtures.
  `shared/18-saved-session-evidence.md` composes only while `agent.session_tools` is on.
- **Assessment corrections.** Prober and Teacher can call `invalidate_assessment` with the exact
  question, a reason and a correction. For identical questions the one-based occurrence counts
  answered graded instances oldest first. `questions/corrections.py` resolves this against full
  current lesson history, rejects duplicates and stores the answer entry id on the tool result.
  The transcript joins the correction to the original card by that id. Sync and rewind use the
  existing ordered entries. Compaction retains corrections, and saved evidence clears the verdict
  and replaces the reveal with the correction. Chat and Side Chat receive the correction too.
- **Saved session evidence.** While `agent.session_tools` is on (default), the prober, teacher,
  and practitioner get `query_sessions` (one read-only SQL `SELECT` over LH's `sessions`, `events`
  and `side_messages` tables) and `grep_sessions` (regex or literal search over the same rows).
  Each call reads every saved Teaching and Practice session fresh, including history before a
  compaction, and skips a session whose entries don't validate (counted in `coverage.skipped`).
  Chat and Code/external MCP instead use `chat/session_search.py`'s broad `grep_sessions` across
  `teach`, `practice`, `chat`, and stored `code` prose (blanking paused external conversations and
  counting unreadable Code conversations in `coverage.skipped`, with cooperative cancellation and a
  5-second deadline). One tutor evidence call runs at a time, in a worker thread, within 5 seconds.
- **Settings → Prompts** edits those overrides, as LH's per-segment editor does. `PromptOverridesService`
  (`sync/prompt_overrides.py`, in `sync/` because it reuses sync's safe write and delete of override
  files and its prompt lock) lists each agent's fragments (`GET /api/prompts`: shipped text, saved
  override, in use, shared). Saving writes only the file and keeps the switch, so a failed write
  changes nothing; the UI then switches the override on (**Save and activate**), and a failed
  switch becomes **Retry activation** without rewriting the file. `PUT …/enabled` replies with
  the switch as stored, and the page counts a switch (and an activation) as done only when that
  reply shows the requested state; reads of the list are aborted when a newer one starts. Switching on needs a readable
  override. Deleting clears the switch and records the file as deleted in one transaction, then unlinks it
  (LearnHarness's order), so a failed record changes nothing and a failed unlink leaves the file with
  the switch off. An edit holds an
  edit lock that prompt composition (turns, compaction) also takes, so a turn never reads an
  uncommitted edit. Sync applies that write prompt files take the same lock. The order is prompt lock,
  session locks, then edit lock, so compaction (session, then edit) and the editor (prompt, then edit)
  cannot deadlock with them.
  Settings → Prompts includes Teacher, Prober, Practice, Chat, Side Chat, Code (desktop only),
  Extraction, and Shared. The Chat agent's `list_prompts` / `read_prompt` tools can inspect
  Side Chat fragments. Prompt paths with symlinks and paths outside the listed
  fragments are unavailable in the editor. Each file change is recorded with sync before returning.
  An older push acknowledgement cannot overwrite a pending local edit. Pulls apply in server
  sequence order, and a subsequent push reconciles the recorded local edit against that order.
- **Code agents** (Claude Code, Codex, pi, and Oh My Pi panes and external integrations,
  [terminal](terminal.md#code-agents)) get the `code` prompt kind appended to their own system
  prompt: `code/00-base.md`, `code/10-tools.md` plus `CODE_SHARED_FRAGMENTS` (voice, accuracy),
  composed with `compose_instructions(..., "code")` and listed as **Code** in Settings → Prompts on
  the desktop app. Their 8 read-only MCP tools (`list_graph_nodes`, `read_graph_node`,
  `list_sessions_and_folders`, `read_session` including Code prose, `grep_sessions`,
  `read_folder_syllabus`, `get_current_session`, and `list_attached_files`) live in
  `chat/knowledge_tools.py`, `chat/syllabus_tools.py`, and `chat/session_search.py`, served at
  `/api/code/mcp` (embedded) and `/api/code/external/mcp` (external, via `verstehen mcp`).
  Code agents also get `show_demo` (`chat/demo_tool.py`, passed to `knowledge_mcp_server` as
  `code_tools`, never in the Chat agent's tools) and a "Showing demos" section in `code/10-tools.md`;
  see [terminal](terminal.md#demos-from-code-agents).
- **Chat sessions** (`kind = "chat"`) skip probing, planning, extraction, and plugin `turn-settled`
  observers (plugin agent hooks that target `chat` apply) and run the
  general chat agent (`teaching/chat/agent.py`): `chat/*.md` plus `CHAT_SHARED_FRAGMENTS` (voice,
  accuracy, learner files, side conversations, formatting; no `system-prompt.md`), the built-in
  chat tools (`list_prompts`, `read_prompt`, `read_settings`, `list_sessions_and_folders`,
  `list_graph_nodes`, `read_graph_node`, `read_session` including Code prose, `grep_sessions`
  across all session kinds, `read_folder_syllabus`, `read_app_guide`, `read_mcp_servers`,
  `prepare_session`, `propose_settings_change`, `propose_graph_changes`, `propose_syllabus`;
  `read_mcp_servers` is offered only when the MCP
  Servers plugin is running at turn setup, and refuses if it is disabled mid-turn), the
  learner-file tools (including `list_attached_files` with optional `session_id`; `30-learner-files.md`
  and `practice/00-base.md` point agents to it instead of prompt injection), and `research` / `pdf`
  background jobs (under Settings → Tools and background consent). Code tool results returned to
  Chat carry `metadata={"local_only": True}` so sync redacts their text. `read_settings` exposes only non-secret settings, safe account metadata, and boolean
  search-key status. `read_session` formats readable history using `teacher_prose()`, `result_tree()`,
  `probe_done_result_ids()`, and `question_calls_of()`, scrubs base64 data URLs, and caps the
  serialized JSON response at 24,000 characters. `prepare_session` validates `folder_id`, strict live
  `proposition_ids` (up to `MAX_GRAPH_CONTEXT_PICKS`), and `opening_prompt` without writing anything,
  returning metadata streamed to `PrepareSessionCard`. Bundled `teaching/prompts/chat/guide.md` is
  unnumbered so `FRAGMENT_RE` ignores it while PyInstaller collects it and `self_check.py` verifies
  both numbered `chat/*.md` fragments and `guide.md`.
- **Settings proposals**: `propose_settings_change`
  writes nothing. The compact tool schema lists the fields across all change types so clients
  that reject undeclared fields can submit them. Chat's tool instructions list the allowed types
  and their fields. The backend checks each item against its specific model, refuses changes
  outside the allowlist, validates the rest against the
  live settings, saved catalog, prompt fragments, folder organization, and MCP servers, and returns `{summary, items}`
  as the tool result's metadata (streamed live), each item with its `change`, a `snapshot` of what
  it replaces, and a card `preview`. `folder_instructions` proposes setting, updating, or clearing a
  sidebar folder's Markdown instructions (read via `list_sessions_and_folders`, which includes saved
  `instructions` when set), re-checks the folder hash inside a `GraphStore` transaction on apply,
  and publishes `graph-changed`. `read_mcp_servers` returns environment variable names only,
  and describes only tools that some agent has selected. `chat/hidden_args.py` shows secret MCP
  argument values (`--token x`, `--api-key=x`, and so on) as `<hidden>` in that listing, in
  proposals, and in stale outcomes; an edit must keep each placeholder, and apply restores it.
  The `terminal_appearance` change (the Code terminals' `font_family`, `font_size`, `bold_weight`,
  `bright_bold`, `ligatures`, and full `colors`; it applies only the fields given) is desktop only: the proposal is refused where
  `LiveState.terminal_available` is false (no Code token), and an apply there fails. Its tool
  description tells the agent how to port a theme: read the source config, take the app's built-in
  defaults for colors the config leaves out, and convert point sizes to px by × 4/3. A stale check
  compares only the fields the change gives. The learner's decision goes through the
  [session](session.md) apply route.
- **Practice images.** The practitioner can display an allowed learner file through
  `show_image`. The specialist annotation tool remains available to the Teacher.
- **Question and practice tools** share JSON parsing, schema error messages, retry counting
  and the rules for ending a turn with deferred calls. Practice loads the graph only when a
  problem names targets. Resolve each target once by ID, then by name if needed.
- **Practice sessions** (`kind = "practice"`) skip probing, planning, extraction, and graph
  mastery writes and run the practitioner: `practice/*.md` plus the allowlisted `shared/` fragments
  (voice, accuracy, mental model, side conversations, formatting), `problem` and `conclude`, the
  learner-file tools, `research` and `pdf` (always armed, regardless of Settings → Tools, still
  behind background consent and File access), and `list_sessions` and `list_propositions` when
  `graph.enabled` and `agent.graph_tools` are on. `problem` validates, canonicalizes target names
  to node ids, and saves a clean acknowledgement. A response with one or more problem calls ends
  the turn if every pose succeeds. Sibling tools still run and keep their results, as in LH's
  `makeQuestionStopper`. The learner's `thinking` and `next` inputs arrive as `practice-thinking`
  and `practice-next` markers; `thinking` may carry quotes (`references`), written above the notes in
  the marker's content and kept raw in `details.references`. `conclude` needs an
  active problem (the `PracticeGate`, seeded from the entries), and the turn goes on for closing
  words. The model solution is committed in the `problem` call and shown verbatim by the UI when
  the problem ends. Legacy conclusions can carry their own `solutionReveal`, which the card uses
  when the pose has no solution. Side-chat prompts hide the solution while the problem is open.
  Once a practice session has any recorded problem call, the idle composer offers **Next problem**
  whenever no problem is active. Explicit dock actions (`ask`, `hint`, `show-solution`,
  `step-down`, `flag-bad`) ride on `practice-thinking` markers with `details.action` and tagged
  content (`hint` preserves the learner's text draft; `ask` requires non-empty text and does not
  increment attempt or hint counters). `conclude(outcome="voided")` is the single exception to the
  pause rule, allowing an immediate same-turn replacement `problem` call; stations ignore `voided`
  alongside `dismissed`. `TurnService.turn_instructions` appends static `PRACTICE_V2_ADDENDUM` right after
  `compose_instructions(...)` (so `instructions`
  stays static for Codex/Antigravity thread reuse and prefix caching). The dynamic
  `format_practice_ledger_for_prompt(fold_practice_ledger(history))` is injected into
  `practice-next`, `practice-wrap-up`, and post-compaction `ModelRequest` messages (Chat's
  `read_session` keeps clean `[NEXT PROBLEM]` / `[WRAP UP]` lines). Between problems (once at
  least one non-voided problem is attempted), the top progress strip enables **Wrap up**
  (`practice-wrap-up` marker), asking the model to call `practice_summary` once; the recap card
  offers **Practice again**, **Start remedial Teach**, and **Debrief in Chat**, preserving
  `folder_id` and `syllabus_block` links (and appending created sessions to `block.session_ids`
  when present). A dismissal (Esc) saves a
  `problem-dismissed` marker and no turn; the next input is preceded by a synthetic
  `conclude(outcome="dismissed")` pair. A clean `problem` acknowledgement never owes a continue
  turn, so reloading an open problem starts nothing (`needs_continuation`, mirrored in
  `questions/pending.ts`).
- **Questions** (`probe`, `recall`, `quiz`, `explain`, `ask_user_question`) defer: a valid call
  ends the run with the question pending, and the answer arrives as the tool result in a later
  run. Invalid arguments go back to the model at most 10 times per tool per turn
  (`QUESTION_RETRY_LIMIT`). Other calls in the same response still run first (mixed batches).
- **Truncated output** makes the prober, teacher, and practitioner return tool errors before any
  tool in the response executes.
- **Quizzing** (`settings.quizzing`: `choice`, `free`, or `both`) picks `probe`, `recall`, or both
  for the Prober and `quiz`, `explain`, or both for the Teacher, read fresh every turn.
- **The handoff.** A clean `probe_done` saves the assessment and ends the Prober turn immediately.
  The server saves one `probe-handoff` marker (`steer_probe_<session id>`) as it begins planning.
  A trailing clean conclusion owes a handoff, including saved conclusions followed by the old
  Prober closing reply. A later learner answer in the batch still owes its own reaction.
- **The plan** is the tree in the newest successful `plan_init` result's details. A newly settled
  successful `plan_init` with nodes gets one UI-only plan-block marker (once per call); teach tools
  validate `nodeId` against the live plan.
- **The model reads LH's camelCase `compactAnswerForModel` JSON**; the stored answer and the API
  use snake_case.
- **Quiz grading is in the UI**, as in LH: the answer key is in the saved tool call.
- **Single-select options are lettered** `A`–`Z` in display order (after the quiz shuffle; ask
  questions are not shuffled) for `probe`, `quiz`, and `ask_user_question` with 1–26 options.
  `option_order` maps each letter to its one-based position in the authored `options` and is
  saved on the answer only when lettered. The model's compact result adds `optionOrder` and each
  selected answer's `letter`; the tool descriptions say so (`OPTION_LETTER_DESCRIPTION`). An older
  answer without `option_order` is lettered on its card only when it is not dismissed, its option
  indices are exactly `1..n` (`n ≤ 26`), and its call is single-select with the same option count
  (`answeredOptionLetters`). Nothing is re-shuffled and no `optionOrder` is invented for the model.

## Syllabus context

The Prober, Teacher and Practice agent use the current block and its direct prerequisites.
The brief includes available coverage reasons and references to earlier linked sessions.
Outdated reports are historical evidence. When an earlier attempt would affect what to
teach, the tutor can inspect it through the existing saved-session tools if enabled.
Coverage adds no learner ratings.

**Learn this** keeps the original objective in scope even when the syllabus changes. Other
objectives give context. Only whole-block Teacher and Practice turns offer
`mark_syllabus_block_done`. Chat can explain the distinction through
`read_app_guide(section="syllabus")`.

## Station Practice

A **station** is one node of a Teaching session's current plan. `/stations` shows each plan as a
practice checklist and starts a Practice session on a station's ideas (graph propositions). LH has
no such page; it follows the community plugin of the same name (behavior reimplemented, see
[decisions](../decisions.md#station-practice)). Everything is derived on read, nothing is cached.

- **Stations** come from `current_plan(entries)`: prerequisites first, then plan order.
- **Ideas are placed** through graph provenance: for each merged node with points in the session,
  the first point whose `message_id` (a teacher entry id) places wins. A message places by its
  first `quiz`/`explain` tag in the current plan; else, up to and including the first successful
  `plan_init` result, not at all; else at the next tag after it, or the last tag before it; with no
  tags, an unknown or empty id, not at all. Unplaced ideas show under **Not placed**.
- **Attempts** come from every Practice session's *deciding* entries
  (`EntriesStore.deciding_entries`: the `graph-context` marker, dismissals, `problem` and
  `conclude` calls and their results, never whole transcripts) through `practice_attempts`. A clean
  `problem` result sets the targets (`resolve_target_id`; unknown dropped); a clean `conclude`
  that is not `dismissed` records one `PracticeAttempt` (session, the problem's assistant entry id,
  the conclude result's time, mode, outcome, rung, miss class, distinct targets) and clears them; a
  `problem-dismissed` marker clears them.
- **Per idea** (`idea_practice`): `solved` counts `solved`/`solvedWithHints`, `modes` counts
  attempts per mode, `independent` and `with_hints` split the solved ones, `last_practiced` is the
  newest attempt. **Per station**: `problems` counts distinct attempts targeting any of its ideas
  (a multi-target problem once) and `last_practiced` is the newest. `StationPlan.attempts` holds
  each attempt on a shown idea once, newest first, and `folder_id` is the lesson's folder.
- **Status**: `upcoming` (no ideas), `completed` (every idea solved), `in_progress` (any idea
  practised, or a linked Practice session), else `ready`. **Resume** is the
  newest-updated Practice session whose marker links the station, offered only while in progress.
- **The link** is `station: {session_id, station_id}` in the details of the Practice session's
  `graph-context` marker (`GraphContext.station`; absent otherwise, and the marker's model-visible
  `content` is unchanged). It syncs and is deleted with the session; marker details are free-form
  JSON, so no migration.
- **Practice** creates a `practice` session titled `Practice: {station}` (the automatic title is skipped for sessions with a station link) with the station's ideas (only 64 fit the context), least solved first, ties
  practised longest ago first (never practised first, then station order), in the lesson's folder,
  and the link, and stashes the opening message, which the session page sends at once (as the
  Chat launch card does). Nothing about earlier attempts goes into the model's context.
- **The page** shows three levels: the card line (ideas, problems, last practice), each idea's
  counts when the card is expanded, and the idea's **History** of attempts, each a link to
  `/session/{id}?problem={entry id}`, which scrolls to that problem card and rings it.

## Data and events

- Entries: question calls in `assistant` entries, answers in `tool_result.details`, markers
  `probe-handoff`, `plan-block`, `graph-context`, and for practice `practice-thinking`,
  `practice-next`, `problem-dismissed`, and for chat `settings-proposal-outcome`.
- Settings: `quizzing`, `file_access`, `compaction_limit`, `agent.prompts` (switches, written only by `PromptOverridesService` and sync), `agent.graph_tools`, `agent.session_tools`.

## Collaborators

- Built and run by `TurnService` ([session](session.md)), which passes the model, instructions,
  tools, and the `ContextUpdates` capability.
- `job_tools` receives `JobRunner.start` and the jobs store ([jobs](jobs.md)); `graph_tools`
  receives the graph readers ([graph](graph.md)).

## Traps found in M1–M9

- **Plans misread LH more than once** (the compaction gate counting the incoming input, summary
  hoisting, the busy Send/Stop button). LH's code is the specification; check it, not the plan.
- **The practice dock replaces the composer** the same way, and between problems the composer
  morphs into **Next problem →** (empty Enter sends `next`). Nothing may offer extraction for a
  practice session; the API answers 400.
- **Lesson controls.** Practice and question docks share the footer and stop/attachment controls.
  Grading uses semantic status colours, labels and marks. Next problem uses the normal action
  button. The confidence input has a larger hit area around the same rail and stops.
- **The question dock replaces the composer.** Anything the composer offers while a question
  waits (the model pill, the keyboard hint) has to be added to the dock explicitly.
- **Question actions come from the saved record**, not the live stream: the stream shows a
  response before its tool results exist, so it could offer a question the model has already
  replaced.
- **Prompts must be in the package.** The frozen app once shipped without
  `teaching/prompts/`; `verstehen --self-check` now fails when a prompt folder is missing.

**Extraction prompts:** `extraction/10-lessons.md`, `20-notes.md`, and `30-code-sessions.md` are whole prompts listed in the Extraction section and Chat prompt tools. They compose no shared fragments; enabled blank overrides fall back to their default. The fixed auditor is excluded.

**Chat graph proposals:** `graph/proposal_tool.py` adds `propose_graph_changes` only to the Chat agent (including its Antigravity tool host). It previews learner-requested or agreed graph changes after reading the affected nodes. Additions use the usual foreground candidate/auditor stage before preview; the auditor keeps its fixed prompt. The model receives an acknowledgement and later the `graph-proposal-outcome` marker. Code knowledge tools remain read-only. The graph card streams through `STREAMED_RESULT_TOOLS` and response prose like settings proposals.
