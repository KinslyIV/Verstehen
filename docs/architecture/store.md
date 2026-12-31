# Storage

Owns all SQL: the one SQLite connection, migrations, and one store module per entity. Nothing
outside `store/` imports `sqlite3` or `aiosqlite` (ruff banned-API), and nothing in `store/`
imports Pydantic AI.

LearnHarness spec: [storage and events](../learnharness/storage-and-events.md).

`SideChatsStore.append_many` saves a [Live voice](sidechat.md#live-voice) transcript
as ordinary ordered side exchanges and their sync records in a single transaction.
There is no audio column or new sync entity.

## Code map

`backend/src/verstehen/store/`:

| File | What it holds |
|---|---|
| `atomic.py` | `atomic_write`: replace a file from a flushed temporary file in the same directory; shared by synced image blobs, prompt writes and rollback |
| `database.py` | `Database`: one aiosqlite connection (WAL, foreign keys) behind one asyncio lock; `transaction()` (BEGIN, commit, rollback on any exception) and `read()` |
| `migrate.py`, `migration_files.py`, `migrations/*.sql`, `migrations.lock` | the migration runner; numbered `NNNN_name.sql` files; SHA-256 lock entries that `make check` verifies |
| `entries.py` | the entry models (`UserEntry` (with optional `references: list[Reference]`, a `FileReference` or `LessonReference`, omitted when empty), `AssistantEntry`, `ToolResultEntry`, `MarkerEntry`) and `EntriesStore` (append-only; `append_compaction` saves a checkpoint with its usage; `coverage_entries` selects assistant replies, prose deliveries and assessment corrections for extraction, `list` reads a whole transcript, `since_last_assistant` and `tail` read only a window of it) |
| `model_identity.py` | `ModelIdentity`: provider and requested model id shared by projection and token estimates; no Pydantic AI dependency |
| `sessions.py` | `Session` and `SessionsStore` (including image references for deletion) |
| `settings.py` | the typed `Settings` model and `SettingsStore` (`read` and `write` for settings, `read_models`, `read_compaction_limit` and `read_agent` for individual typed values, `read_notes_dir` and `set_notes_dir` for the local, never-synced notes folder, `get` and `set` for prompt switches) |
| `rewinds.py` | `RewindsStore`: deletes a rewind's entries, side content and jobs atomically, and keeps its receipt ([session](session.md#rewind)) |
| `jobs.py`, `artifact_views.py` | `JobsStore` (status, result, delivery in one update) and the invert switches |
| `session_evidence.py` | `SessionEvidenceStore`: one read snapshot of every saved Teaching and Practice session (unparsed entry payloads and side threads), ordered by session id, for the saved session evidence tools ([teaching](teaching.md)) |
| `evidence_query.py` | `query_rows` behind `query_sessions`: LH's three evidence tables in a fresh in-memory SQLite database, one `SELECT` allowed by an authorizer, row, cell and 32 KiB result caps, and a progress-handler stop ([teaching](teaching.md)) |
| `side_chats.py` | `SideChatsStore` reads a session or a single thread with one ordered left join, including threads without messages |
| `graph.py` | `GraphStore` owns the ledger transaction and exposes its connection for atomic writes. Every mutation advances the revision and notifies after commit |
| `session_files.py` | `SessionFilesStore`: a session's attached paths and viewer state (open tabs, active tab, tree state) as two JSON columns, saved independently; `inherited` and `roots` add the folder chain's attachments (targeted reads of the placement, folders, and `folder_files`); mapped references sync separately |
| `folder_files.py` | `FolderFilesStore`: a sidebar folder's attached paths (saving checks the folder exists); `delete_folder_files` runs in the graph transaction that removes folders; mapped references sync separately |
| `code_sessions.py` | `CodeSessionsStore`: a Code session's folder and layout, recent folders; `CodeAgentConversationsStore`: each agent pane's resume row and the session's conversation history; never synced ([terminal](terminal.md)) |
| `code_projects.py`, `external_conversations.py` | Resolve local Git projects and working folders, bind each project to a Code session, and save external activation state and retained prose ([terminal](terminal.md#external-conversation-service)) |
| `usage.py` | `UsageStore`: one row per billed call |
| `devices.py` | `Device` and `DevicesStore`: paired devices, SHA-256-hashed bearer tokens, throttled `last_seen_at`, and revocation |
| `sync_log.py`, `sync.py` | `SyncStore`, changelog helpers, tombstones, `server_seq` LWW tracking, initial snapshot seeding, and fork-on-conflict cloning |
| `transfer.py`, `backup.py` | `snapshot` reads transferable session data; `append_contents` uses normal sync-logged inserts in one transaction and preserves existing rows; `backup_database` uses SQLite's backup API |

The insert statements shared with the LearnHarness import live in each store module as functions
over a connection (`insert_entry`, `insert_session`, `insert_job`, `insert_side_thread`,
`insert_side_exchange`, `set_inverted`, `insert_usage`); the stores call the same functions.
For local writes, `record_usage` logs a newly inserted row for sync in the same transaction.
Inbound sync uses `insert_usage` directly to avoid echoing those rows. LearnHarness import uses
`record_usage`, so its newly imported usage reaches paired devices.

`store/atomic.py` writes to a temporary file in the destination directory, flushes it to disk
and replaces the target. Credentials, model catalogs and plugin state request mode `0600`.
Migration 0038 advances the sync schema for the custom endpoint background flag. A peer on an
older schema receives a 409 at the handshake.

Credential temporary files keep the protected `.credentials-` prefix so the tutor cannot read
them even after an interrupted write. Sync uses the same helper for prompt and image files.

The app lifespan starts a five-minute memory cleanup task (`memory.py`): `Database.shrink_memory()`
executes `PRAGMA shrink_memory` under the connection lock, `shrink_pdf_cache()` evicts MuPDF's
global cache when `pymupdf` is already loaded (without lazy-importing it), then Python GC runs and
glibc's `malloc_trim(0)` returns free native heap pages on Linux. `JobRunner` also runs
`reclaim_pdf_memory()` right after `pdf` and `visual` jobs finish. Missing glibc is a no-op.
Shutdown cancels and awaits the task before closing the database. This is periodic cleanup,
including during active sessions; it does not evict live application state.

## Tables

| Table | Migration | Holds |
|---|---|---|
| `settings` | 0001 | key → JSON value, one row per top-level settings field, plus local keys outside the `Settings` model such as `notes_dir` |
| `sessions`, `entries`, `session_create_requests` | 0002 (model columns in 0003; `kind` widened to `practice` in 0010 and `chat` + `session_create_requests` in 0011) | sessions with their model pick; the entry log (sequence, entry id, kind, JSON payload), deleted with its session; atomic `client_request_id` receipts for idempotent session creation |
| `usage` | 0003, rebuilt in 0006 | per-call usage by request id, role, and source id; a trigger removes a deleted session's rows |
| `jobs`, `session_jobs` | 0004, 0009, 0033, 0035 | Shared job with one current owner, replacement generation, attempt and revision, plus one link per conversation and tool call (`job_id` has no foreign key so links can arrive before their job row). Each link carries cancellation and any migrated delivery without a saved marker. Other deliveries are derived from entries. |
| `side_threads`, `side_exchanges` | 0005 | side-chat threads per segment and their exchanges |
| `session_rewinds` | 0029 | one row per rewind: the deleted ids (JSON, no content) and the last surviving entry; deleted with the session |
| `schema_migrations` | created by the runner | applied migration numbers |
| `graph_nodes`, `graph_node_links`, `graph_chains`, `graph_coverage`, `graph_checkpoints`, `graph_sources`, `graph_source_folders`, `graph_source_placements`, `graph_positions`, `graph_revision` | 0006 | the graph ledgers, organization, positions, and the monotonic revision |
| `code_sessions` | 0013 (`sessions.kind` widened to `code`) | project `folder` and terminal `layout` JSON per Code session, deleted with the session; never synced |
| `code_agent_conversations` | 0014 | the conversation each Code agent pane resumes (`session_id`, `pane_id`, agent, conversation id, transcript path); deleted with the pane or session; never synced |
| `code_agent_conversation_history` | 0015 | every conversation a Code session has had (`PRIMARY KEY (session_id, conversation_id)`), recorded by the same hook as the resume row and changed by neither closing a pane nor `/clear`; the migration copies the 0014 rows, one per conversation (earliest timestamp, the latest pane's agent and pane, the latest non-null transcript path); extraction and coverage read it; deleted with the session; never synced |
| `code_agent_messages` | 0037 | locally retained learner and agent prose from embedded Code agent turns, keyed by `(session_id, conversation_id, message_id)` with cascade delete on `code_agent_conversation_history`; skips inserts when the matching external conversation is paused; never synced |
| `code_demos` | 0039 | a Code session's HTML demos, one per `(session_id, title)`: the last copy that passed its check (`html`), a newer rejected or unchecked `draft` with its `draft_error`, and a unique random `link_token`, and a `revision` of the served copy (it grows only when that copy's content changes); `ON DELETE CASCADE` from `code_sessions`; never synced; `save` enforces the 50-demo limit in its own transaction |
| `code_projects`, `external_code_conversations`, `external_code_messages` | 0036 | local project binding, activation per agent and conversation, and retained user and assistant prose keyed by stable message id within the conversation. Deleted with the local Code session and never synced |
| `session_files` | 0016 | `session_id` (cascade delete), `attachments` and `viewer_state` JSON, `updated_at`; local only. The migration also raised the schema version because `UserEntry.references` now syncs inside entries, so older peers are refused at the handshake |
| `session_notes` | 0023 | `session_id` (cascade delete), `state` JSON (open note `paths`, `active_path`), `updated_at`; local only. The note files stay on disk. The new table raised the schema version, so older peers are refused at the handshake |
| `folder_files` | 0020 | `folder_id` (no foreign key: folders live in the graph ledger), `attachments` JSON, `updated_at`; local only. Rows are deleted when `write_ledger` sees a folder removed locally; folders removed by sync leave rows that are ignored |
| `file_mappings`, `portable_attachments` | 0034 | Server-issued root pairs and relative attachment references for sessions and sidebar folders. Attachment writes log their portable projection in the same transaction. |
| `job_sources` | 0034 | Job-local replacement path and upload flag. Attempts can recover with the source after a process restart. The rows and the upload directory stay local. |
| `side_exchanges.images` | 0017 | a JSON array of `UserImage` (`sha256`, `extension`, `width`, `height`) per side-chat exchange, `[]` by default. `UserEntry.images` lives in the entry's JSON payload, so entries need no column. The migration raised the schema version because both sync inside their rows: older peers are refused at the handshake |
| `entries` payload | 0022 | an empty migration: `UserEntry.references`, `QuestionAnswer.references` and the `practice-thinking` marker's `details.references` may hold `LessonReference`s, which sync inside entries, so older peers are refused at the handshake |
| `devices` | 0007 | paired devices (`id`, `name`, `token_hash`, `created_at`, `last_seen_at`, `revoked_at`) |
| `sync_state`, `sync_log`, `sync_tombstones`, `sync_versions`, `sync_prompt_state` | 0008, 0009 | two-way sync bookmarks (`ssh_user`, `ssh_port`, `server_device_id` added in 0009), changelog, delete tombstones, `server_seq` LWW versions, prompt override hashes; adds `sync_id` to graph ledger tables, `updated_at` to mutable tables, and `owner_device_id` to `jobs` |

Migration 0033 retains old job sync receipts and publishes current job and link rows in the new
format. Pending jobs stay eligible. Delivered jobs retain their saved markers or a legacy link flag.
New worker usage is recorded per request with its job and attempt, and attributed to one surviving
session. Local-only tool results (`details.local_only == true`, such as Code excerpts returned to
Chat by `read_session` or `grep_sessions`) keep their full text in local `entries` while
`sync_entry_payload` redacts them to a placeholder in `EntriesStore` sync logs and `_log_upsert`
(covering incremental sync, initial snapshots, and synced conflict forks).
conversation if the original was deleted.

How sync uses these tables is in [sync](sync.md). Migration 0008 also created
`sync_session_baseline`. Sync no longer reads or writes it; leaving it in place avoids a
schema-version change for existing peers.

`SyncStore.configure` to a different URL, and `clear_config` (disconnect), reset all server-specific
sync metadata (cursors, `sync_versions`, `sync_prompt_state` so prompt overrides are re-emitted, `last_sync_at`, `pushed` flags; `clear_config` also
the URL, SSH meta and `server_device_id`). Local data stays and is pushed to the next server;
`sync_tombstones` are kept.

**A Code session syncs only its session row, a stub (id, title, kind, timestamps).** `append_sync_log` logs
the `session` entity of a code session (upserts, renames, the delete and its tombstone) and skips every other
entity keyed to it (`is_code_session`: entries, side threads, jobs, usage, placements); the initial snapshot
sends the row and the other snapshot queries filter `kind = 'code'`. An incoming `code` session is applied as a
row with no `code_sessions` row, so the project folder, layout, terminals, conversation records, and transcripts
stay on the laptop that made it. Migration `0015` raised the schema version, so a peer without it is refused at
the handshake, and queues one stub upsert per existing Code session so an already-paired laptop sends them.
When sync deletes a Code session here, `ApplySummary.deleted_code_sessions` carries its id out of the
transaction, and `SyncService` has `SessionService.release_deleted_code_sessions` close its terminals, wind down
its extraction run, and forget it, as a local delete does; it also removes the session's local placement row, as
a local delete does. The pull's apply, its bookkeeping, and its notifications run as one task the sync waits on
with `wait_for_completion`: a cancelled sync keeps its locks until that task settles, then the cancel propagates.
That task starts the terminal release as a separate task, which runs outside the pull locks and which the sync
awaits only after releasing them (a cancel there leaves it running). Terminal settings stay local.

Files outside SQLite: images at `<data dir>/images/<sha256>.<ext>` (`show_image` stores PNG or JPEG;
a `read` attachment can also be GIF or WebP; learner uploads are normalized PNG or JPEG, see
*Learner message images* below), credentials in
`<data dir>/credentials.json`, prompt overrides in `<data dir>/prompts/`, the log at
`<data dir>/logs/verstehen.log` (up to 5 MiB, plus three rotated backups; the desktop window's own
log is `desktop.log` beside it, the same size), and downloaded demo
browsers in `<data dir>/browsers/`.

## Syllabus coverage

Per-block coverage travels in the existing synced folder syllabus payload. A partial check
preserves the other blocks' assessments. Validity depends on the assessed block and course
graph inputs, so changing an unrelated part of the graph does not trigger a new assessment.
The session link stores the original target independently of the mutable objective list.
Existing links without an objective retain whole-block behavior.

## Learner message images

A learner's image is a content-addressed file referenced by `UserImage` from `UserEntry.images`, a
question answer's `images`, practice thinking's `details.images`, or a side-chat exchange's
`images`. Migration `0026_dock_images` is empty: it only makes older sync peers refuse the schema.

- **Upload:** `POST /api/images` normalizes the bytes (`normalize_image`: PNG, JPEG, GIF, WebP, BMP,
  and animated PNG as a still, up to 25 MiB, shrunk to 1600 px and under 1 MiB as base64) and saves
  `<sha256>.<ext>` atomically under `images_lock`. An unsent draft is just a blob nothing references.
- **Send:** each of `POST /input`, `/steer`, and `/side-chats` re-checks that every blob exists and
  saves the entry under `images_lock`, so a deletion cannot land between the check and the save.
  Take `images_lock` last: sync holds the prompt lock before it.
- **Pins:** deleting a session removes only blobs no other session, job, or side chat references and
  that nothing live needs: queued or in-flight steers (`RuntimeRegistry.live_image_hashes`), blobs a
  pull is downloading or a deferred session still needs (`SyncService.live_image_hashes`), and blobs
  uploaded in the last 24 hours (`UploadPins`), which an unsent draft in another session may use.
  Uploading the same bytes again renews that window even if the existing file is old.
- **Orphans:** at startup, `prune_stale_unreferenced_images` deletes unreferenced blobs older than
  24 hours, which also clears blobs a pin kept after their session was deleted.
- **Sync:** image refs inside synced rows travel with them. Push uploads the blobs first
  (`POST /api/sync/images/{sha256}.{ext}`, saved under `images_lock`); pull downloads missing ones
  before applying. A deleted session's `sync_log` rows stay stored and are hidden on read
  (`ACTIVE_SYNC_LOG_PREDICATE`), so origin sequences never repeat and a late push needs no blobs.

## Rules

During preparation, one turn can pass its own `Transcript` back to `EntriesStore.list`.
SQLite's `total_changes` tracks local writes, including sync. `PRAGMA data_version` detects
commits from other connections. Either change reloads the list, even for an unrelated write.
The unchanged path returns the same list without fetching or decoding the entries.

- **Sidebar reads.** The question badge uses the `(session_id, seq)` key to find each session's newest assistant entry and following tool results. Practice badges scan a growing window of recent history.
- **Short transactions.** A transaction is never held across a model call.
- **Payloads are JSON validated by Pydantic** on the way in and out. Assistant entries save the
  requested provider and model id; thinking keeps its signature and optional Responses reasoning
  item id. Older entries need no migration, but ChatGPT thinking without an id is not replayed.
- **Multi-step writes are one transaction:** a job result with its delivery flag, a graph merge
  with its coverage, a compaction marker with its usage, saved markers with their job's
  acknowledgement.
- **Rebuilding a table that others reference** (0010 rebuilt `sessions`) needs a leading
  `-- foreign_keys: off` line: `Database.transaction(foreign_keys=False)` turns the pragma off before
  `BEGIN`, runs `PRAGMA foreign_key_check` before commit, and always turns it back on. It keeps the
  lock through pragma changes and rollback, then propagates any cancellation. The rebuild
  recreates the `delete_session_usage` trigger.
- **Sync requires matching schema versions.** After updating a paired laptop to a new schema (now
  `0028`), use Settings → Sync to update the server before sync resumes. `0012` changes no tables:
  it marks the `settings-proposal-outcome` marker type, which older peers can't read. `0013` widens
  `sessions.kind` for laptop-only Code sessions. `0027` changes no tables: synced agent settings
  gain `session_tools`. `0028` adds `side_threads.share_with_tutor` (Send to main).
- **Applied migrations never change.** Add a new numbered file and run `make lock-migrations`.
- **A setting is never stored as `null`;** a missing setting reads as its typed default.

## LearnHarness import and export

Desktop Settings → LearnHarness uses `POST /api/files/learnharness/preview` and `/apply`.
`lh_transfer/records.py` describes LearnHarness 0.9.3 (`0f4252e`) records; `reader.py` validates
files without touching auth or credentials. `entries.py` and `convert.py` retain the import
conversion; `export.py` reverses it with one native message per entry. `readable.py` puts an exported
chat in the shape LearnHarness can show (argument objects, no `<br />` lines, no internal job
fields); every export also repairs chats and jobs that an older export left without it, recognised by argument text
or job internals, and import accepts them. Other LearnHarness chats stay byte for byte. Unsupported sessions are
unavailable individually. Chat and Code cannot be exported.

`models.py` holds the typed prepared-transfer snapshot, per-side conversion caches and public
preview/results. `libraries.py` converts each portable session once and always builds native
Verstehen histories, even for Chat, Code or sessions with missing image files. `preparation.py`
coordinates typed session, notes, notebook, graph and prompt steps; `service.py` owns locks and the
single commit. The store reads and decodes a pinned read-only SQLite snapshot in a worker; pure
conversion, hashing and file reading also run through `asyncio.to_thread`.

`matching.py` compares ordered ids. Inherited ids are equivalent to their hash under a proven copy
id in either direction, including histories that mix inherited and new native ids. Existing entries
and references map onto the destination's ids; new messages keep theirs. `sessions.py` applies that
mapping and counts actual session changes. Native histories are checked inside the write transaction.
Running jobs on either side block an extension, and destination jobs are rechecked before writing.
Planning gives each destination one writing source (same id, then up to date, then longest prefix,
then listing order); the others move on, become copies or, if identical, share it: they write no
chat or jobs, only their notebooks and notes, planned after the writer's. Jobs keep the id the
destination already uses for their tool call, in both directions. Unreadable
LearnHarness chats and other sessions' job ids are reserved, and `sessions.py` refuses to replace
any chat file but the planned extend or named overwrite target.

A deleted session or reverted child id produces a fresh deterministic copy, unchecked with the
reason shown. Tombstone checks cover entries, jobs, side threads, side exchanges, job calls, and
folder ids. A retired derived id advances to another deterministic id. Paired imports use fresh
ids on the peer too. Job links are logged before job executions, like normal job creation.

Export overwrite is scoped to the chosen session. If a distinct session already has the source id,
write under a derived id for that chosen target and remap its children; the other session and its
jobs stay intact. The replaced session's folder is kept unless Verstehen puts the session in one.
The chosen target's LearnHarness note follows the replacing chat; with Notes ticked it is also the
comparison base, so conflicting LearnHarness text is kept, with a warning. Results separately count added, extended, copied, overwritten and unchanged rows;
up-to-date rows without side-chat or job additions contribute only to unchanged.

The separate **Knowledge graph and folders** checkbox starts checked and includes knowledge from
sessions left out of the transfer. With it unchecked, selected sessions still get their folder
ancestry, but no graph, coverage or source rows move. Missing-source provenance survives; skipped
sessions already present retain only provenance and coverage for messages that exist there.

`merge.py` unions graph records, provenance, aliases, coverage and folder organization. Destination
wording and positions win. Folders match by id or name under the matched parent. Folder instructions
and syllabi are not transferred. Existing source placements are retained.

Notes move only with `ApplyInput.notes` (the **Notes** checkbox, unticked by default). Without it no
note file is written or opened, except that an overwritten chat's LearnHarness note moves with it.
The preview plans with notes on and returns `note_warnings` apart from `warnings`, so the page shows
them only while Notes is ticked. `notes.py` joins open
Markdown notes for export; imports open a note in My notes. A text extension may replace a prefix;
conflicting imported text gets a separate file and conflicting exported text stays behind.
`notebooks.py` transfers Marimo records and revision files without settings or trust; differing
shared revisions preserve the destination notebook. Required `sessionId: null` remains explicit,
optional absent fork provenance stays absent, an existing record keeps its session, and the
complete serialized index is validated. Copies get independent notebook ids. Shared
prompt overrides are selected separately; differing destination text starts unchecked. Only keys
shipped by both apps are offered. LearnHarness switches are nested under `agent.prompts` in JSON;
Verstehen's SQLite key remains the literal `agent.prompts`. Other settings and the file version stay
intact. One shared result conversion gives both demo job files and steer markers `tested: true`.

`service.py` prepares all writes before applying. Its fingerprint includes both sides' session,
graph, note roots and candidate files, notebook, image, tombstone and shared-prompt state.
`files.py` records file digests and directory listings and rechecks them before mutation. Export checks the desktop SingletonLock and
warns to stop a source checkout's server. Symbolic links in transfer paths are refused.
`backup.py` saves touched-file before-images and a manifest under Verstehen `backups/`; the same
backup also contains a consistent `verstehen.db`. Failed writes restore only actually mutated files while SQLite rolls
back the transaction, including its sync log. Restoration attempts every file; if any fail, the error
lists each failed path and the backup directory. The running database is never restored from a file.

Imports use `store/transfer.py` within one database transaction. Sessions, entries, jobs, side
exchanges, usage and graph changes are sync logged; imported images are installed before commit,
so the existing image sync protocol sends the blobs with their references. Notes and notebooks
remain local, with a paired-preview warning. The destructive CLI and `store/replace.py` are removed.
