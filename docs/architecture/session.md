# Session and turns

Owns a lesson's saved record, its turns from input to settlement, live streaming and replay,
compaction, titles, and the wakes that deliver background results. It is the orchestrator
package: it calls `jobs`, `sidechat`, and `graph` directly.

LearnHarness spec: [turn lifecycle](../learnharness/turn-lifecycle.md),
[storage and events](../learnharness/storage-and-events.md).

## Code map

Backend, `backend/src/verstehen/session/`:

| File | What it holds |
|---|---|
| `sessions.py` | `SessionService`: list and one list row, create (with an optional graph context), get the snapshot, coverage alone, rename, set model, delete, abort, streams |
| `turns.py` | `TurnService`: `start` (validate, resolve the model, compact, recheck, save input and build the agent), `run` (picks `run_agent` or the Antigravity loop), `settle`, dismissal |
| `antigravity.py` | `AntigravityService`: the live `agy` conversations (process, ACP session, what it has seen), reuse or reseed, 15-minute idle close, MCP token lookup |
| `antigravity_turn.py` | `AgyTurn`: one session turn run by `agy`: cuts replies, matches ACP calls to MCP requests, executes our tools, steers, Stop, usage |
| `antigravity_mcp.py`, `tool_results.py` | the MCP server `agy` calls (our session and plugin tools), and `saved_tool_result` (a tool return to a `ToolResultEntry`, shared with the Pydantic AI loop) |
| `runtime.py` | `SessionRuntime` (lock, claim, compaction task, failure, deletion, delivery queue), `TurnRun` (task, abort, replayable event log, 25 ms coalescing), `RuntimeRegistry` |
| `rewind.py` | `RewindService`: what reverting a learner action deletes, and the confirmed, permanent rewind ([below](#rewind)) |
| `projection.py` | `to_llm_messages`: the one place deciding what the model sees; `retry_drops` and `side_budget_retry_drops` |
| `context_updates.py` | `SessionDelivery` (queued job markers and composer steers) and the `ContextUpdates` capability run before every model request |
| `delivery.py` | `DeliveryService`: restores saved deliveries and starts wake turns for idle sessions |
| `compactions.py` | `CompactionService`: one summary task per runtime, the turn gate and the settle kick |
| `folder_files.py` | `FolderFilesService`: attach and detach for a sidebar folder's roots (same validation and 64 limit as `files.py`), `404` for an unknown folder |
| `files.py` | `SessionFilesService`: attach and detach validation (64 roots, canonical paths, `SourceAccess.denied()`, refusing non-local synced Code stubs with `409 code_session_not_local`), one-level lazy tree listing, content reads and single byte ranges for explicitly attached files or descendants of readable attached folders (`O_NOFOLLOW`, regular files, size caps; full PDFs stream in 64 KiB chunks), and viewer-state saves; routes in `api/session_files.py` |
| `notes.py` | `SessionNotesService`: each session's open notes (12 at most, canonical paths, `SourceAccess.denied()`), note reads and writes (UTF-8, 2 MiB, atomic replace, a sha256 `version` so a changed or deleted file is a `409 note_changed` conflict, one lock per path), pasted images in `<note>.assets/` served only by relative links, and the saved text for **Extract**; routes in `api/session_notes.py` under `/api/files/notes` |
| `notes_collection.py` | `NotesCollection`: the personal notes folder (the local `notes_dir` setting, else `notes` under the data folder's canonical path, so a linked data folder still lists and compares as one path), **Use existing folder**, and **Move existing notes** (into a new folder or a chosen empty one, which is never renamed or replaced: copy into a hidden staging folder inside it, move each entry out without overwriting a name that appeared meanwhile, re-point `session_notes` paths and save the setting in one transaction, then remove only originals whose file metadata is unchanged since just before the copy, plus folders left empty, so files written or edited in the old folder during the move stay there with a warning; a missing custom folder is refused and stays selected; a failed copy or save removes only the entries this move added, and the target only if the move created it and it is empty again; links are copied, never followed; a collection whose path now resolves elsewhere, such as a folder replaced by a link, is refused with nothing copied or removed). `SessionFilesService.list_tree` also lists it, and `SessionFilesState.notes_collection` names it; file reads still need an attachment |
| `note_edit.py` | `NoteEditService`: one AI edit of a note as a stream (`text`, then `done` or `error`), saved nowhere. Refuses bad input, models and oversized contexts before streaming; the model call runs in its own task, so a disconnect cancels it; route `POST /api/files/notes/edit` in `api/session_notes.py` |
| `proposals.py` | Shared checks for saved Chat proposals, selected item IDs and outcome markers. Graph and settings services each check their own snapshots before applying changes. |
| `settings_proposals.py` | `SettingsProposalService`: apply or dismiss a chat settings proposal once and append its outcome marker |
| `jobs.py` | `JobService`: the session-facing job list, recovery sweep, and abort |
| `stats.py` | `StatsService` and `session_stats`: the stats route's numbers, folded from the saved entries and the session's usage rows |
| `titles.py` | `TitleService`: the one-shot model-written title |
| `cause.py` | whether a `continue` was caused by the learner or by automatic input |
| `events.py` | `TurnEvent` (turn stream), `Notification` and `Notifications` (`/api/events`) |
| `results.py` | `Refused(status, reason)` |

Frontend, `app/src/`:

| File | What it holds |
|---|---|
| `lib/session/controller.svelte.ts` | `SessionController`: send, follow the stream, bounded 409 wait, one read-only recovery, append-only adoption of the saved record, question actions |
| `lib/components/session-thread.svelte` | mounts the controller and renders entries, cards, dividers, and the floating dock ([shell](frontend-shell.md)) |
| `lib/components/composer.svelte` | text input, Send/Stop, steering while a turn runs |
| `lib/components/markdown-input.svelte`, `markdown-input.ts` | the live-Markdown text field of the composer, side chat, and both docks: a headless Milkdown editor with a controlled Markdown `value`, `focus()`/`blur()` that wait for the async editor, Enter forwarded to the parent outside lists and code, `maxlength` on the Markdown source, and image pastes or file drops left to the input group |
| `lib/components/stats-bar.svelte`, `lib/session/session-stats.svelte.ts`, `stats-format.ts` | the usage row under the composer and its Session stats popover; `SessionStatsReader` reads one session's stats single-flight |
| `lib/components/session-list.svelte`, `new-session.svelte`, `rename-session.svelte` | sidebar rows, the new-session screen, rename |
| `lib/session/session-rows.svelte.ts` | `SessionRows`: the sidebar's rows; one full read to start or recover, then one row read per changed session, one round at a time |
| `lib/files/note-edits.ts`, `note-ai-popover.svelte` | Inline Notes AI: capturing the selection as Markdown and applying a reply in one transaction; the prompt, preview and refine popover |
| `lib/files/` | the desktop-only `Files` tab: `SessionFilesController` (`store.svelte.ts`), tree with Copy path (`tree-row-menu.svelte`), shared document tabs (`document-tabs.svelte`), PDF.js, Markdown, code and image viewers, and the selection toolbar (omitted together with PDF `Ask p. N` in Code sessions) ([frontend shell](frontend-shell.md)); quote chips and cards live in `lib/references/` (`reference-chips.svelte` in the composer and both docks; `reference-card.svelte` in learner messages, answered cards and thinking cards; read-only everywhere, they do not open the file), and `controller.svelte.ts`, `composer.svelte`, and `session-thread.svelte` use them |
| `lib/session/revertible.svelte`, `revert-button.svelte`, `revert-dialog.svelte`, `revert-losses.ts`, `restored-input.ts` | Revert on a learner action, its confirmation, and reading the reverted input back as a draft |
| `lib/session/compaction.ts`, `opening.ts`, `composer-drafts.ts`, `time-ago.ts` | compaction dividers, the stashed opening prompt, device-local persisted composer drafts (`verstehen-composer-drafts`), relative times |

## How it works

- **Input types** (`TurnInput.type`): `text`, `retry`, `answer`, `continue`, `retry-question`,
  `handoff`, `thinking` (with `problem_call_id`) and `next` (practice sessions), and `steers`
  (internal, the wake turn; rejected from the API).
- **Practice sessions** (`kind = "practice"`) run the `practice` role (the strong slot) instead of
  prober and teacher. A pending problem dismissal is turned into a synthetic `conclude` pair ahead
  of the next input, projection renders `practice-thinking` and `practice-next` as learner
  messages and skips `problem-dismissed`, and settlement skips extraction.
- **Chat sessions** (`kind = "chat"`) run the `chat` role (the strong slot) with the read-only
  inspection tools, `prepare_session` (in `STREAMED_RESULT_TOOLS` so Launch Card metadata streams
  live), `propose_settings_change`, `propose_graph_changes`, learner-file tools, `research`/`pdf` jobs, and plugin toolsets targeting `"chat"`.
  The app supplies a Chat tool factory so each Chat turn checks current MCP availability.
  `TurnService` skips probe handoffs for `chat`, `SessionService` reports `coverage = None`, and
  `turn-settled` carries `kind` so plugin observers ignore Chat turns while sidebar/stats refresh
  normally.
- **Composer drafts.** `composer-drafts.ts` persists unsent composer text, quotes, and uploaded
  images per session (`session:<id>`) and for the new-session screen (`new`) in device-local
  `localStorage` (`verstehen-composer-drafts`, capped at 100 most recently updated entries).
  `SessionController` and `new-session.svelte` restore their draft on mount, write on changes and
  flush synchronously on `pagehide` and unmount; sending clears the draft (restoring on failure),
  and deleting a session removes its draft without `dispose()` rewriting it (`isLeaving`).
  The session's entry also holds `docks`: the unsent answer (options, confidence, texts) or
  practice thinking of each open question or problem, with its quotes and images. The question
  dock shares its live draft with the controller through `openDraft`. A dock's draft is dropped
  once its question or problem closes. Work being sent is not a draft: the request goes on after
  the lesson is left, and only a failed send puts the work back (`returnToDraft`).
  `side` holds the side chat's unsent text, images and unsaved Send to main choice per thread, and
  the waiting quote with its segment. Drafts of deleted segments are dropped.
- **Session launch.** New sessions, prepared sessions and station practice share model readiness,
  opening-message storage and launch errors in `opening.ts`. Prepared cards keep the two request
  IDs in session storage until navigation succeeds. Retrying a lost reply after a reload reuses
  the same ID. Starting outside a missing folder uses a separate ID because the request changed.
- **Proposal cards.** Graph and settings cards share `ProposalDecision` for selections, pending
  actions, errors and replies. The saved outcome in the transcript takes precedence over a local
  reply. Each card still interprets its own item details and handles the effects of applying them.
- **Settings proposals** (`api/proposals.py`). Apply and dismiss re-read the proposal
  from the saved tool result and refuse while a turn, compaction, or another apply runs. Apply
  checks each ticked item against its snapshot, writes it through `ProviderService`, the prompt
  override service, or the MCP Servers plugin (`plugins/mcp_servers.py`), and records `applied`,
  `stale` (with the current value), `failed`, or `dismissed` in one `settings-proposal-outcome`
  marker with the id `settings_outcome_{session}_{tool_call_id}`, which makes a second decision a
  409. The apply reserves the session (`applying_proposal`) instead of holding its lock, because
  sync takes the prompt lock before session locks. The model reads the marker's text on its next
  turn; the UI shows it only on the proposal card.
- **Create.** `POST /api/sessions` takes `kind`, and optionally `folder_id` and `client_request_id`
  (`NewSessionInput`): the new session, its folder placement (if any), its `graph-context` marker
  (if any), and the `session_create_requests` receipt commit in one SQLite transaction. An unknown
  folder answers 400 "Folder no longer exists." without caching the request id; retrying a
  committed `client_request_id` returns the existing session without creating a duplicate.
  Concurrent retries with the same ID stay serialized even when the first request is refused.
- **Title and model changes.** A combined PATCH validates both fields before writing. SQLite
  returns the updated session for one sync record and the service publishes one `chats-changed`
  event. A model-only update leaves any concurrent rename intact.
- **Turn startup.** `TurnService.start` returns `Refused` or the accepted `TurnState`. A successful
  answer can leave sibling questions pending. In that case `run` stays empty and no agent starts.
  Input appends and the pre-compaction retry snapshot stay local to preparation.
  Validation, compaction and claim share one transcript. When the store replaces its entry list,
  claim recomputes the role and history-dependent input. Steering also checks the live queue.
  A dismissal during summarization can invalidate an answer before the turn starts.
- **Write-ahead.** The input is saved before inference, so a crash never loses what the learner
  sent. A refusal from `validate`, `model_gate`, or the claim saves nothing; an exception in a
  later stage (for example `build_agent`) returns 500 after the input is already saved.
  Interrupting preparation after the claim closes attached streams and releases the session.
- **Static prompts with on-demand attached files.** `TurnService.turn_instructions` never lists
  attached session or folder files in the system prompt, and there are no mid-session attachment
  delta messages. Agents call `list_attached_files` to inspect live direct and inherited paths.
- **No request cap**, as in LH: a turn passes `UsageLimits(request_limit=None)` (Pydantic AI
  would otherwise stop it at 50 model requests) and `conversation_id=session_id` (so stateful
  providers such as `CodexModel` own threads per lesson); Stop is the learner's way out.
- **One turn per session.** A second input gets 409; the controller waits a bounded time and
  retries the same input.
- **Saved without a turn:** an answer that leaves sibling questions unanswered is saved and no
  model runs; a `continue` that isn't owed (`needs_continuation` false) saves nothing and still
  returns success.
- **Settlement order** (`settle`, called at the end of `run`, not a stage): save entries and plan
  blocks → release the claim (keeping `turn_in_flight` true via `handoff_starting` when a probe
  handoff is owed, deferring `turn-settled` until the handoff claim is taken or its start fails)
  → start an owed handoff → kick compaction → pump deliveries → trigger extraction. If the save
  throws, the error is remembered and published, and the claim is released anyway. Then `run`
  starts the [refresh of a block](#syllabus-launches) the turn marked done, unless a rewind
  aborted it.
- **Recovering an owed probe handoff.** An idle teaching session recovers a saved conclusion
  when read or when its jobs are listed. A pending job delivery checks for the same handoff
  before starting its wake. The runtime lock reserves one Teacher turn, and the saved handoff
  marker prevents redelivery. A startup failure is shown with Retry, which can start the owed
  handoff again.
- **Streaming.** `TurnRun.publish` buffers events and coalesces `message_update`s; a subscriber
  that attaches late replays the log, so a reload mid-turn reattaches without resending input.
  `message_end` carries the tool results the UI must show live (teaching tools, job dispatches,
  errors).
- **Output limits.** A length-truncated foreground response with only thinking, whitespace,
  or an empty body saves a retryable error with guidance to lower the thinking level. Responses
  with text or tool calls keep their existing length handling.
- **Retry** drops the failed reply and its results from the projection (`retry_drops`); it never
  crosses a compaction, except the one its own side-chat budget failure caused.
- **Dismissal** (`POST …/dismiss`) saves a skip, or with `problem_call_id` a `problem-dismissed`
  marker for a practice problem (sending it with `tool_call_id` or `answer` is a 400). During a running turn it is parked on the
  `TurnRun` and applied at settlement.
- **Sidebar reads.** The pending question is decided by the newest assistant entry and any
  following tool results (`EntriesStore.since_last_assistant`),
  which is all `dangling_question_of` reads. A practice session's pending problem reads only the problem calls and their results and dismissal markers (`EntriesStore.problem_entries`) and runs `scan_problem` on them;
  teaching sessions report none (the sidebar shows a problem for practice only). Both give what the
  whole-transcript rules give; `test_session_list.py` compares them.
- **One row per event.** The sidebar re-reads the full list at start and after the event stream
  reconnects, and otherwise only the session an event names (`GET /api/sessions/{id}/item`; `null`
  for a deleted session drops the row). `SessionRows` runs one read round at a time: an event during a read queues a
  later read, a full read covers queued row events, and a deleted id is never re-added.
- **Coverage.** `get` passes the entries it loaded to `ExtractionService.coverage`; refreshes of
  the ring and the session menu use `GET …/coverage`, which reads this session's coverage rows, the
  entry count, and only the entries with teacher prose (`EntriesStore.coverage_entries`), and sends no
  transcript. Other entries have no tokens, so the counts match the whole-transcript rules.
- **Deletion** is refused while a turn runs (409) or while extraction winds down (503). It
  unlinks the session's jobs (stopping physical work when no link remains), stops side answers,
  removes graph traces by mode, and deletes images no other session uses.
- **Titles.** The first accepted text input starts a foreground cheap-slot call in parallel with
  the turn. A successful title replaces the current one, including a rename made before it
  arrived; a failure keeps whatever title the session has, with no retry.

## Syllabus launches

`SyllabusService.launch_block_session` checks missing or outdated coverage when a block
is still `not_started` or the learner chose **Learn this**. The check uses the Cheap slot
for that block and its direct prerequisites. It runs before creating the session, outside
the write lock. Failure travels with the opening message as a notice. The lesson can start
and **Check coverage** remains available for a full retry. Reading a session, answering a
question and handing off to the Teacher never start an assessment.

A block that becomes done is refreshed in the background: the `mark_syllabus_block_done` tool
once its turn has ended (completed, failed or stopped), and a learner's change to **Done** at
once. `SyllabusService` owns the task and `close` cancels it before extraction closes. It runs
`ExtractionService.extract_remaining` for each linked Teaching session (after any run in flight,
whatever the chunk size), then assesses only that block if its coverage is missing or outdated,
then saves and publishes `syllabus-changed`. Extraction that is off, refused or failing is
logged and the block is assessed with the concepts that exist. Failures are only logged. If the
app closes first, the next launch that needs the block checks it.

Both automatic checks use background consent and, when their inputs change during the model
call, try once more with fresh inputs; **Check coverage** does not. The model returns each
objective by its number in the prompt, and the report stores the saved objective text. A block
missing a number is incomplete and keeps its previous report. Every assessment that is not
saved is logged with its reason, never with concept text, objective text or model output.

The opening graph-context marker carries the folder and block IDs and, for **Learn this**,
the original objective text. The live syllabus supplies background after edits. An unlinked
session loses its live brief and completion permission. Whole-block completion checks the
link again when writing. See [Teaching](teaching.md#syllabus-context).

## Turns on Google Antigravity

A successful assessment withdrawal ends the current Antigravity reply. The next turn starts a fresh conversation. The old
process has already seen the original verdict, while replay now preserves the response without
that verdict.

A Teaching, Practice, or Chat session whose model is Antigravity skips the Pydantic AI loop: `TurnService.run` hands the
turn to `AgyTurn`, and `agy` runs the loop itself. Saving, `TurnEvent`s, `settle`, and compaction
are the shared ones.

- **Tools.** `agy` calls the role’s tools and plugin tools over `POST /api/antigravity/mcp`
  (stateless streamable HTTP, `AGENT_PATHS`, no cookie). The bearer token is random per
  conversation, compared safely, and live before `session/new` discovers tools, through the end
  of its turn. The route is available in desktop, browser and server modes, with its own bearer
  check. One Pydantic AI run captures instructions and tools, then hosts MCP calls in batches;
  calls arriving during execution wait for the next batch. Toolsets keep their run state and
  retries. Plugin admission, validation, errors, images (`ToolReturnPart.files`), and `details`
  use the normal tool machinery; saved results come from execution, not ACP. Every accepted call
  receives one result, including ACP failures, fatal execution errors and cancellation. An
  Antigravity-only capability ends a tool 170 seconds after its MCP request with a tool failure
  before `agy`'s 180-second MCP timeout, including for plugin toolsets; later tools can still run.
- **Matching.** An MCP request carries no ACP call id, so it belongs to the oldest permitted,
  unstarted ACP call with the same tool name and arguments, else the same name; with none it is
  refused. `agy`'s own tools are rejected at `session/request_permission` and never saved.
- **Replies** are cut as in the normal loop. Steers, job results, and side updates are taken when
  the last running tool call of a reply finishes. With actual updates, the reply ends before
  those updates are saved and sent as a new `session/prompt`, written to ACP before the MCP result
  returns. Without updates, the reply stays open until the next chunk or call, or prompt completion;
  final usage and stop reason are then known before `message_end`. **Stop** revokes the token,
  cancels and awaits handlers and the tool run, and bounds the
  cancel send plus prompt completion by three seconds before killing and tearing down the process.
  Slow toolset teardown is awaited without cancelling it a second time. The reply is saved `aborted`. Session prompts have no progress deadline.
- **Questions and problems.** The hosted run resolves deferrals immediately but stays alive.
  `AgyTurn` judges all question/problem calls in the ACP reply across hosted batches. All posed
  questions, all posed problems, or a clean prober `probe_done` mark the turn as ending before
  the MCP result returns. `.agents/hooks.json` runs a `PreInvocation` command that drains stdin
  and returns strict JSON: terminate when `.agents/turn-ending` exists, otherwise `{}`. It also
  counts model invocations: calls in one invocation share a reply, even announced late. Invalid
  questions clear the marker. Ending turns keep steers, jobs, and side updates queued. Posed
  questions are saved without results; a continuing invalid batch saves their placeholder returns.
  Problems retain their acknowledgement and validated arguments; `conclude` continues normally.
  The marker is removed before every prompt and after settlement. If the hook fails, the first
  extra text or thought is dropped, later calls are refused, and ACP cancel gets three seconds to
  finish; a process that responds stays reusable, one that errors or ignores it is discarded. `cancelled` then counts as a normal question end. Shared `settle`
  performs the probe-to-teacher handoff, reseeding once because the prompt and tools change.
- **Usage and context.** One usage record per finished `session/prompt`; the last reply's entry
  usage is set before `message_end` and carries context size from `usage_update`, even if the
  prompt result omits usage, so compaction and the meter stay right. Turn-total cache read/write
  counts stay on the usage record only, since multi-step cache reads can exceed single-step
  `usage_update.used` and would otherwise trigger `EntryUsage`'s legacy-disjoint fallback.
- **Conversations.** Entries stay the source of truth. A live conversation is reused (only the new
  messages are sent) when the model, thinking level, instructions, and tools are unchanged, the last
  turn ended normally, and the projected history starts with what it has seen. Otherwise (restart,
  Retry, model change, compaction) a fresh process gets the history rendered as text before the new
  message. Fingerprints split individual tool returns and omit unanswered `interrupted` stand-ins,
  so a new answer (or several sibling answers) is sent with its result label without replaying
  other results from the same reply. It closes after 15 idle minutes, on session delete, and at shutdown. A crash ends the
  reply with `error`; ACP `session/resume` is not used.
- **MCP base URL.** `VerstehenServer.startup` supplies the bound host and listening port;
  loopback and wildcard binds use `127.0.0.1`, otherwise callbacks use the bound host.
- **Startup and idle close.** Launch, initialize, `session/new` and model selection share a
  30-second deadline. A queued idle close checks idleness again immediately before removal.

## Turn minimap

`lib/session/turn-minimap.ts` derives one tick per typed learner message, answered question (not a
skipped one), and practice problem, each anchored by `messageId` so a click scrolls that item to
the top of the thread (loading it first when it is older than
[what is shown](frontend-shell.md)). `turn-minimap.svelte` draws the ticks evenly spaced at the left edge with a
fisheye on hover and a preview card, and highlights the last item in view. It renders only on a
fine pointer at 768 px and wider, once there is at least one tick.

## Session stats

`GET /api/sessions/{id}/stats` reads, never writes (404 for an unknown session).
- **Turns.** One per LH `appendTurnUsage` site, from the usage rows with the roles `prober`,
  `teacher`, `practice`, `chat` (a run), `compaction` (the summary, request id = the marker's entry id), and
  `sideQuestion` (the answer); titles, workers, and extraction are left out. `TurnRun.id` is
  passed to `UsageModel`, which names each call `<run id>#<n>`, so a run's calls group by the
  prefix (the LearnHarness import already writes `<turn id>#<n>`). A row without `#`, as saved
  before this, is a one-step turn of its own; a call cancelled while streaming is saved with `:aborted` on its request id and skipped by the
  stats (LH does not count it as a billed step), and a call with no tokens stays a step. Turns order by
  their last completed call (matching LH's settlement order for interleaved side answers; pre-change
  single-step rows use their call time). A retry, a wake, and a handoff are each their own run.
- **Labels and totals.** `graph/costs.py`'s `subscription_provider` maps `claude_code` to `CLI`
  and `chatgpt:…` to `ChatGPT`; anything else is unpriced and has no label (the UI shows `—`,
  never `$0`; Verstehen has no priced provider yet). `CostTotals` is folded once per turn, so
  `runs`, `subscription_runs`, and `unpriced_runs` count turns, and `tokens` count every call.
  Finished `noteEdit` calls (Inline Notes AI) are added to these totals, one run each, but are
  never listed as turns. The popover announces the end of each edit as the window event
  `verstehen:note-edit-finished`, on which `stats-bar.svelte` reads the stats again.
- **Context** is the newest assistant entry with positive `EntryUsage.context_tokens`
  (`input_tokens + output_tokens`, since Pydantic AI's normalized `input_tokens` already includes
  cached tokens), skipping aborted, failed, and unmeasured replies, and `null` at or after a
  compaction marker. **Cache hit rate** is `cache_read_tokens / input_tokens` (`null` until reads
  are positive or if any input or cache bucket is negative). Each `TurnStats` row also carries its
  own `cache_hit_rate` (allowing `0.0` once the session has positive cache reads or that turn wrote
  cache), shown beside steps and plan cost in the Turns popover.
- **`claude_code_limits`** is the Claude Code adapter's runtime-limit cache (`seen_limits()`, never
  a probe). It belongs to the server process, not to the session, and is empty until a Claude Code
  turn has run; without a limit the UI shows the numerator only.
- **The row** (`stats-bar.svelte`) appears under the composer or dock on `/session/{id}` once its
  stats load (showing `Session stats` before a completed reply; absent on `/` and `/session/new`). It reads at mount, when the lesson stops being busy or
  compacting, on `sessions-changed` for this session (or after a reconnect) while idle, and on
  `side-chats-changed`. The window comes from the catalog for the session's model (or the default
  slot), or from `claude_code_limits` for Claude Code.

## Compaction

The summarizer checks the complete lesson for assessment corrections even when the answer falls
before the cut and its withdrawal falls after it. The summary input omits the withdrawn key and
grade. Replay includes corrections when restoring the summary or skipping an aborted tool batch.

Compaction (`teaching/compaction.py`) keeps about 20,000 recent tokens. The default limit is
150,000 and the setting has a 32,000 floor. For a known model context, `context_budget`
reserves up to 16,384 tokens, capped at half the context, and leaves at least one token.
The retained tail is at most half that budget and at most 20,000 tokens. With an unknown context,
the tail remains 20,000 tokens. Note edits use the input budget when the model reports a context limit.

- **The estimate** anchors on the newest assistant entry with non-zero usage that is neither
  aborted nor failed (the scan stops at a compaction marker), and adds a characters ÷ 4 estimate
  for everything after it. Without an anchor it estimates the projected history plus the system
  prompt. The limit is the setting, capped at the model's context limit minus the reserve when
  that limit is known.
- **Signed thinking floor.** In the unanchored/projected estimate and the recent-tail cut walk,
  a same-model ChatGPT reply with signed thinking, a non-failed/non-aborted stop, and positive
  output usage counts at least its saved output tokens. The same rule applies to the side-chat
  delivery budget. There is no setting to turn it off.
- **The turn gate** (`ensure_compacted`) waits for a running compaction, then compacts first if
  the saved entries are over the limit. It also counts what the turn is about to add when there is
  side-chat cargo (with the incoming input) or a wake's pending markers, as LH does.
- **The settle kick** starts a compaction in the background after a turn. Both run only when the
  provider allows background use; the gate and the kick share the runtime's one compaction task.
  Ordinary input waits at the gate and then proceeds; a wake, an input saved without a turn, or a
  claim that still finds a compaction running gets 409. Dismissal is never gated.
- **The summary** is one tool-less call on the session's own model with LH's summarizer prompt,
  over the span from the previous kept entry to the cut, prefixed with the prior summary. It does
  nothing when the cut cannot pass the previous kept entry (LH's anti-churn guard). An empty or
  length-truncated summary saves nothing; failures are logged and leave the log untouched.
- **The checkpoint** is a `compaction` marker appended at the end, saved with its usage (role
  `compaction`) by `EntriesStore.append_compaction`. `details.first_kept_entry_id` names where the
  kept tail starts and `details.last_summarized_entry_id` where the UI draws "Context compacted".
- **The projection** sends the summary first, then entries from the kept entry on, skipping every
  compaction marker. A missing kept entry replays the full history.

## Job context

An answer refreshes pending jobs before its first model request. This lets a phone carry the already
synced outcome of work done on the laptop, even if the laptop has closed. Saved job marks are scoped
to one lesson, so the same outcome can be shared with a conflict copy. A focused idle lesson may wake
for work, and a background or hidden lesson waits for learner input or activation. The turn
instructions report current work without starting a turn or granting permission to run it again.

## Rewind

Reverting a learner action returns the session to just before it, for good. Targets are learner
messages, submitted or dismissed questions, `practice-thinking`, `practice-next`,
`problem-dismissed`, a queued steer, and a side question (`thread_id` set).

1. **Preview.** `POST …/rewind/preview` returns the counts shown in the confirmation and a
   `version`: a hash of exactly what would go (entries, side threads, jobs, steers, the running turn).
2. **Confirm.** `POST …/rewind` takes a `request_id`, the target and that version. A known
   `request_id` succeeds without deleting more; a different version returns 409 `rewind_stale` with
   the new preview and deletes nothing. A running compaction or starting handoff is waited for.
3. **Stop dependent work.** `SessionRuntime.rewinding` blocks turns, steers and dismissals.
   The service reserves affected side threads and anchors before it releases the lock. It stops
   the running turn and affected side answers, and waits for extraction to stop unless the learner
   requested extraction first. Reverting a steer the turn has not taken yet only withdraws that steer.
   A final check for new learner work can return a fresh preview and require confirmation again.
4. **Delete** in one transaction (`store/rewinds.py`): the target and everything after it, side
   threads anchored there, and this conversation's links to jobs dispatched there. A checkpoint survives when its
   `last_summarized_entry_id` does. Tombstones stop late writes; a surviving job whose delivered
   result was deleted becomes deliverable again. Decisions attached to surviving proposal cards
   remain settled even when made after the target action. A title request can only write while
   its opening message still exists.

- **State follows the history.** Phase, plan, assessment and the active problem are derived from the
  surviving entries. Codex threads and side-lesson snapshots check their own prefix; the Antigravity
  conversation is closed.
- **Extract first (opt-in).** `unextracted_count` in the preview is the number of tutor replies about
  to go that no extraction covered. Only then the dialog offers the extraction, unchecked, and sends
  `extract_before_revert`. A failure returns 409 `extraction_failed`, deletes nothing, and keeps the
  dialog open with a fresh count; a preview with another `version` unchecks it.
  The five-minute limit includes provider readiness, stopping the reply, waiting for a prior
  extraction and extracting the selected entries. A timeout cancels only the extraction
  started by this request. A reply already stopped stays stopped.
- **No other model call.** `awaiting_learner` (no entry since the newest lesson rewind) holds wakes,
  handoff recovery and `continue` until the learner acts.
- **Derived marker ids are never reused.** A deleted `steer_…` or `exchange_…` id gets a suffix
  (`unused_id`), since its tombstone would refuse it.
- **Stays:** session id, title, model, folder, attachments, usage, files, notes, settings and
  committed graph changes. Extraction coverage is by content fingerprint, so it needs no change.
- **The page** replaces its transcript when the record's `rewinds` count grows and ignores a record
  with a lower one. If entries went or no turn runs any more, it also drops the live entries and the
  turn's stream; a withdrawn queued message leaves both. It restores the input from the entries it
  held before the rewind; later siblings of a reverted answer come back as drafts too, without their
  grading.
- **Unsent drafts.** The restored input replaces the text, quotes and images the learner confirmed
  losing. `unsentLosses` lists each affected draft, resolving side threads by anchor (covering
  conflict-copy UUIDs as well as unsaved segments). Other fields keep their contents, including an
  open sibling question's answer.
- **Lost response.** If the first read after a successful rewind fails, the controller keeps
  the input until it receives the shorter history. If the learner edits a draft after confirming and the shorter history arrives
  later, the composer keeps the changed draft after the restored input. The same applies to
  practice work and a side question reverted in its own thread. Text, selections ("I don't know",
  option labels, Other, confidence), references and images changed on a question, problem, or side
  thread whose segment disappeared move to the main composer without sending anything automatically;
  unaffected side threads stay intact. If combining drafts exceeds five images, the learner must
  remove the excess before sending.

## Projection details

- Failed and aborted replies and their results are left out; empty unsigned thinking never
  reaches the model.
- Thinking is replayed only when the entry's provider and requested model id match the current
  `ModelIdentity`. ChatGPT also requires the saved reasoning item id; replay restores the id,
  signature, and provider name so Pydantic AI sends encrypted reasoning as a Responses item.
  Switching models drops thinking from the projection, while keeping the saved entry intact.
- Each unresolved tool call of a completed reply gets LH's "interrupted" result
  (`INTERRUPTED_TEXT`), so the model always sees a call with its result.
- An image a `read` call attached is replayed from its saved content-hash file; `show_image`
  replays only its text confirmation.
- A learner's `UserEntry.images` are sent as `BinaryContent` after the text; for a text-only model
  they become the note `[Attached image omitted: current model does not support images.]`. Text-only
  models refuse new images on `/input`, `/steer`, and `/side-chats` (400). Question answers
  (`QuestionAnswer.images`) and practice thinking (`details.images` on the `practice-thinking`
  marker) carry images too: answers replay them in the tool return after an `Answer images:` or
  `Question thinking images:` label, thinking after its text; `learner_images` reads all three,
  and a sibling answer saved without a turn is refused on a text-only model too. Summaries, the
  lesson document, and the minimap show `[Attached image]` or `[N attached images]`. Storage and
  lifecycle: [store](store.md#learner-message-images).

## Data and events

- Tables: `sessions`, `entries`, `usage` ([store](store.md)); a lesson call's `usage.request_id` is
  `<TurnRun.id>#<n>`, opaque to sync and the importer.
- Turn stream events: `message_start`, `message_update`, `message_end`, `context_update`, `error`,
  `turn-settled`. `TurnService` immediately publishes and flushes `message_update` when entering
  `is_call_tools_node` (so tool calls reach the UI before execution completes), streams
  `completed_tool_call_ids` as individual tools finish within that step, and `end_response` stamps
  `reply.created_at` to UTC completion time.
  A `context_update` arrives just after the next reply's `message_start`, so the controller
  places its entries before the streaming reply, matching the saved order.
- Notifications: `turn-started`, `turn-settled`, `chats-changed`, `compaction-changed`
  ([API and events](api-and-events.md)).
- Transcript UX (`session-thread.svelte`, `working-status.ts`, `message-meta.ts`,
  `message-copy-button.svelte`, `learner-message.svelte`): `workingStatus` keeps the spinner,
  shimmer status label, and elapsed timer (`>= 2 s`) visible across empty streaming assistant
  shells and built-in tool calls; completed assistant rows render `message-footer` (markdown Copy
  button, localized finish time, and folded `SideEntryButton`), and learner messages render a
  hover/focus/touch timestamp + Copy footer. Learner text (messages, side questions, answers,
  thinking) renders through `learner-markdown.svelte`: one settled `MarkdownBlock` with compact
  margins; Copy keeps the raw Markdown.

- **Session files:** any local desktop session (`teach`, `practice`, `chat`, or `code`) can have
  attached folders and files (`session_files` holds local paths and viewer state; non-local synced Code
  stubs return `409 code_session_not_local`). `UserEntry.references` (up to 5 `FileReference`
  items: `path`, `name`, optional `page`, optional `quote` of at most 4,000 characters) are saved
  on the learner's entry by normal sends and mid-turn steers in Teaching/Practice/Chat, formatted
  above the text by projection, compaction, side chat, and the Chat transcript, and synced with the
  entry. A reference is a `FileReference` or a `LessonReference` (`entry_id` of the tutor message,
  required non-empty `quote` under the same 4,000-unit limit), told apart by required fields; one
  `format_references` writes both (`[Quoted from an earlier tutor message]` for a lesson quote).
  **Lesson quotes:** selecting tutor text (messages, and question and problem text in docks and
  cards, marked by `data-source-entry-id`) offers **Ask** (quote) and **Side chat** on one shared
  toolbar (`selection-toolbar.svelte`; the lesson and file wrappers only find the selection). **Ask**
  goes to the field that is open: the composer; the open question's notes (`QuestionAnswer.references`,
  at most 5, read by the model as `quotes`, shown in the answered card); or the open problem's
  thinking (`details.references` of the `practice-thinking` marker, quotes above the notes in its
  content). `SessionController` keeps composer quotes in `pendingReferences` and dock quotes per
  question key or problem call id, so neither leaks into the other; a refused submit keeps them. The
  streaming message's `data-source-entry-id` is the id the reply is saved under. Agents discover
  attached paths live through `list_attached_files` (`SessionFilesStore.attached_items`, keeping
  prompts static and caches warm). Detaching never touches disk. A sidebar folder can
  have attachments too (`folder_files`): every session placed in that folder or below
  reads them live, after its own, nearest folder first (`SessionFilesStore.roots`, used by the
  tools, jobs, and the Files panel). A mapped attachment also has a portable reference.
  Teaching tools and `list_attached_files` can use synced references, including those from ancestor folders.
  The Files panel uses local attachments and keeps local reading positions. An inherited root cannot be detached from the
  session; moving the session changes it at once. Code sessions expose `Files` viewer-only (no
  Side chat, Ask/quote actions, or prompt injection); Code and external agents can inspect paths via
  `list_attached_files` and `get_current_session`. All sessions and folder-files
  dialogs have a **Copy path** action on every attached or browsed file and folder.
- **Folder instructions**: a sidebar folder's optional Markdown `instructions` (on its synced
  `graph_source_folders` payload). `TurnService.turn_instructions` appends
  `folder_instructions_block(GraphStore.folder_instructions(session_id))` to every Teaching
  (prober included), Practice and Chat turn, after the attached paths; the chain is read at each
  turn, outermost first, nearest last and labelled as taking precedence. Code turns never go through
  `TurnService`. Side-context checks and `CompactionService` budget with the same text.

- **Markdown notes:** the same desktop sessions have a **Notes** tab (`session_notes`, local only)
  that edits Markdown files on disk, opened with native dialogs (`DesktopNotePicker`),
  **Edit in Notes**, or **New note** on a folder in the Notes or Files tree. **New note** and **New folder** send the session id and are confined to that session's own and inherited folder roots plus My notes (`SessionFilesService.note_folder_roots`), checked on canonical paths, refusing protected paths and roots that a link now redirects; the native **New** / **Open** dialogs still reach any unprotected Markdown file. Notes also lists the personal **My notes** folder (`notes_collection.py`). A note is not an attachment and grants the tutor nothing. Saves send
  the `version` last read; a mismatch is a conflict the learner settles. **Extract** reads the saved
  file and runs the graph's notes import (`import_notes_result`, `create_folders=False`) under a
  name relative to home (or to `/` outside it); it places the extracted source into the active
  Folder View folder or the session's current folder (or unfiled at top level when unfoldered)
  without creating disk-path folders in the sidebar, and never attaches the file.
  **Symbol** (or Ctrl+Shift+M in the editor) opens an offline math symbol picker that searches
  names, LaTeX commands and ML terms (`math-symbols.ts`) and inserts inline math at the cursor.
- **Inline Notes AI:** `captureNoteSelection` sends the Markdown before, inside and after the
  selection (at most 12,000 characters each side); an empty selection means insert. `noteEdit`
  resolves to Cheap, or with `slot: main` to the session's pinned Main (the global Main slot for
  Code and unpinned sessions). **Include lesson** waits for a running compaction, then attaches
  Side Chat's redacted lesson document; Code sessions ignore it. Refinements resend the popover's
  earlier turns. Accept is refused if the note changed since the capture. A selection across
  blocks grows to whole blocks (a whole table when it crosses cells). Replies inside code or math
  blocks go in as raw text: an insert keeps the reply's newlines, a replacement keeps those at the
  edges of the selection. A cursor beside a table or divider inserts blocks there. The popover
  closes with the editor it was opened from (tab switch, close, or reload).

## Collaborators

- Calls: `ResolverService`, `ProviderPolicy`, `UsageModel` ([providers](providers.md)); the agent
  builders and pure rules in `teaching/` ([teaching](teaching.md)); `JobRunner` ([jobs](jobs.md));
  `SideChatService.snapshot` ([side chat](sidechat.md)); `ExtractionService` ([graph](graph.md)).
- Called through injected functions: `wake_session` (a finished job pumps deliveries).

## Traps found in M1–M9

- **"Not running" must mean "saved".** Publish `turn-settled` only after the entries are saved and
  the claim is released; the UI refetches on it.
- **Readers of a session's tail skip compaction markers** (pending question, dismissal pause,
  continuation, handoff, failure banner). Retry is the exception.
- **Older ChatGPT replies have no reasoning item id** and may store the API-reported model name.
  Their thinking is omitted from replay; newly saved replies keep the requested identity and id.
- **Reserve the handoff before publishing settlement.** The reservation keeps
  `turn_in_flight = true` and holds stream listeners on `handoff_ready` until the Teacher claims
  the turn or the start fails. The frontend follows the server-started turn.

**Graph proposals** (`api/proposals.py`, `session/graph_proposals.py`): the saved `propose_graph_changes` result is the sole apply input. Shared helpers in `session/proposals.py` check the saved result, idle/undecided state and build outcome markers for both settings and graph proposals. Preview and Apply use separate drafts that copy the node and chain lists and the positions map. Graph edits replace affected rows so a failed item cannot modify the saved ledger. Graph Apply takes `ExtractionService.deleting_graph` before recording anything; a running extraction returns 409 and leaves the card open. It reserves the session, rechecks its existence inside one GraphStore transaction, compares every selected item's snapshot to the transaction's initial ledger, then applies valid items. Unticked items are dismissed; a chain needs its selected, successfully applied local ideas. Graph rows and the `graph-proposal-outcome` marker commit together. Dismiss writes only the marker and is allowed during extraction. Both cards share `chat/proposal-shell.svelte`; graph checkboxes disable a chain until its new ideas are selected. Saved outcomes survive reload and project per-item applied/stale/failed/dismissed results into the agent's next turn.
