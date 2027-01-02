# Sync

Owns two-way sync between the laptop and an always-on Linux server, and the laptop's setup of that
server over SSH. The laptop stays local-first (its own SQLite, files, and PDFs, and it works
offline); the Android app is a thin client of the server and has no data of its own.

Verstehen-only: LearnHarness has no sync, server mode, or mobile app.

## Code map

Backend, `backend/src/verstehen/`:

| File | What it holds |
|---|---|
| `sync/service.py` | `SyncService` (laptop only): the pull-then-push cycle, its triggers (local writes, the server's event stream, a fallback timer), deferral while a session is busy, `configure` and `disconnect` |
| `store/sync.py` | `SyncStore`: sync state, the changelog queries, the initial snapshot, applying pulled changes on the laptop (`apply_pulled_changes`, with fork-on-conflict) and pushed changes on the server (`apply_server_push`), and marking pushes accepted |
| `store/sync_log.py` | what syncs (`SYNCED_SETTINGS_KEYS`, `SESSION_OWNED_ENTITIES`, graph ledger tables), `append_sync_log`, tombstones |
| `sync/images.py` | image refs found inside synced rows, and verified blob reads and writes |
| `sync/prompts.py`, `sync/prompt_overrides.py` | prompt override files: scanning, safe paths, writes with rollback if the database commit fails; `PromptOverridesService` edits them under the lock shared with sync |
| `sync/provision.py` | server setup: `ServerInstallService` (SSH install and update with rollback), `ServerProxy` (laptop → server management calls), `ServerOAuthService` (server ChatGPT sign-in through an SSH tunnel), known_hosts checks |
| `api/sync.py` | server push, pull and image upload; laptop status and sync now. Both directions use `emit_sync_notifications` for committed changes. |
| `api/server_setup.py` | laptop routes: configure, disconnect, server install, host trust, connect, server sign-in |
| `api/auth.py`, `store/devices.py` | pairing codes and per-device tokens (server mode) |

Frontend, `app/src/lib/`: `components/settings-sync.svelte` (Settings → Sync on the laptop;
its install, sign-in and pairing timer runs only while needed), `components/settings-sync-field.svelte`
(labelled inputs), `components/sync-status.ts` (shared status labels and colors),
`components/settings-connection.svelte` (Settings → Connection on the phone),
`components/sync-badge.svelte`, `api/connection.ts`, and `routes/pair/`. The phone's remote mode is
in [frontend shell](frontend-shell.md); routes and auth are in [API and events](api-and-events.md).

## The topology

- **The laptop runs the full app and syncs to one server.** It keeps working offline and catches up
  when the server is reachable again.
- **The server is the same backend in server mode** (`verstehen --server`), a systemd user service
  on a Linux machine on the user's Tailscale network. It runs turns, workers, and extraction for
  the phone with its own provider sign-ins, and is the hub every device syncs through.
- **The phone talks only to the server**, directly to its Tailscale address over HTTP.
- **Every device has its own token.** A server stores only SHA-256 hashes, and each device can be
  revoked on its own. New devices pair with an 8-character code that lasts 5 minutes and is used
  once; 5 failed redemptions in 5 minutes block pairing for a while.

## What syncs

- **Sessions and their content:** sessions (including `archived` state, migration `0032`),
  entries, side threads and exchanges, artifact views
  (figure invert switches), usage, shared job executions and session links, and **rewinds** (the ids each one deleted). Running and
  settled job rows travel in either direction. A synced running row keeps its original owner.
- **The knowledge graph:** every ledger table, node positions, and sidebar folder placements.
  A folder's instructions travel in its `graph_source_folders` payload (left out when absent);
  migration 0024 is empty and makes peers without them refuse the handshake.
- **Settings in `SYNCED_SETTINGS_KEYS`:** graph, agent (including the prompt switches), background
  (including `codex`; migration 0025 is empty so older peers refuse the handshake),
  tools, worker concurrency, search engine, quizzing, compaction limit.
- **Prompt override files** under `<data dir>/prompts/` (regular `.md` files only; symlinks are
  skipped).
- **Images** referenced by synced rows, as blobs uploaded and downloaded beside them.
- **Code sessions only as a stub** (id, title, kind, timestamps): the folder, layout, terminals,
  agent conversations, transcripts and demos stay on the laptop that made it. See
  [store](store.md).
- **Never synced:** `credentials.json` (account tokens and the sync token), the Claude Code login,
  `<data dir>/codex/` (the private Codex home and login),
  any setting not in the list above (file access, demo browser, terminal), the saved model catalog,
  plugins and their data, local attachment and viewer state, job-only source overrides and uploads,
  and per-browser UI state in
  `localStorage`.

## How a change travels

- **Every synced write appends to `sync_log` in the same transaction**, with the device's own
  `origin_seq`. A commit then calls `Database.on_sync_write`: on the laptop that schedules a sync
  (debounced 0.3 s); on the server it publishes `sync-changed` to connected devices.
- **The server orders everything.** A pushed change gets the server's `change_seq` (`server_seq`)
  when the server logs it. A repeated push (same device and `origin_seq`) is answered with the
  first result, so retries are safe.
- **One cycle is pull, then push** (`sync_now`, one at a time):
  1. Retry any deferred sessions, and record prompt files changed on disk since the last scan.
  2. Pull pages from `GET /api/sync/pull?since=<cursor>` until `has_more` is false: download missing
     image blobs first, then apply the page in one transaction and advance the cursor.
  3. Push unpushed rows in batches. Upload referenced blobs first, then send the laptop's
     `pulled_seq` with each `POST /api/sync/push`. The server checks for unseen changes inside
     the write transaction. If another device changed that session's history after the pull,
     it defers that session for the next pull and accepts unrelated sessions. Each accepted
     change gets a `server_seq`. Pulls also return `accepted_changes` so a lost push response
     can be reconciled before the laptop checks for conflicts.
- **Three triggers start a cycle:** a local write, a `sync-changed` event on the laptop's long-lived
  `GET /api/events` stream to the server (reconnecting after 5, 15, 30, then 60 s), and a fallback
  timer. One loop waits for local writes to settle for 0.3 s or for the 60 s deadline,
  whichever comes first. The server event stream can also request an immediate cycle.
- **Both sides must run the same schema.** A different migration level is refused with 409
  `schema_mismatch`, and Settings → Sync asks to update the server. A change to what sync sends
  therefore needs a migration, even an empty one ([decisions](decisions.md#constraints)).
- **A rejected token** (401) stops sync with an error until the device is paired again.

The store defines each entity in `_TABLES`. Its entry gives the SQLite table, key, validation
model where applicable, snapshot query and write rules. Conflict copies reuse the session
content queries. Entries, side chats and usage use their existing store writers.

## Who wins

- **Append-only rows merge:** entries, side threads and exchanges, usage, and graph ledger rows are
  inserted if absent, so both devices' additions survive.
- **Shared jobs compare replacement generation, attempt, execution owner, terminal state, and
  revision** before applying a snapshot. Explicit restarts advance `generation` and always outrank
  automatic recoveries. Older progress and results cannot replace an advanced attempt, and unlinked
  jobs, emptied job payloads, or superseded job result payloads are hidden on sync reads while
  keeping sequence receipts and cursors intact. A `session_job` link is always logged and applied
  before its `job` row (creation, conflict copies, migration backfill, and initial snapshots), and a
  `job` row is accepted only while at least one link exists; an unlinked job is skipped and its
  `sync_log` payload is emptied. Session links retain per-lesson cancellation, and rewinds tombstone
  removed links and dispatch calls; removing the last link to a job deletes its row and redacts its
  `sync_log` payloads. Job writes defer while linked sessions (including links arriving in the same
  batch or already deferred) are busy or have unseen conflicts. Job usage rows merge by request ID
  and count once across forks and rewinds.
- **Mutable rows take the latest the server received** (the session row, settings,
  artifact views, a side thread's **Send to main** choice, graph positions, folder placements,
  prompt overrides). `sync_versions` remembers
  each row's last applied `server_seq`, and an older one is ignored.
- **A session written on two devices while offline is forked, not merged.** When a pull brings new
  entries (or a delete) for a session that still has unpushed local entries, the laptop first copies
  its own timeline to a new session titled `<Title> (Laptop copy)`, then applies the remote changes
  to the original. The laptop's pending title and model changes still sync on the original ID
  using normal last-writer rules, rather than restoring an earlier title from a separate snapshot.
  So does a pending **Send to main** change on a side thread that was already synced.
  The conversations have distinct IDs even if their titles are similar. A conflict copy shares the
  same logical jobs through its own links and retains any markers already delivered in that timeline.
- **A rewind is one change listing the ids it deletes**, so it is never half applied. Each device
  deletes them, records tombstones and clears their `sync_log` payloads to `{}`, including late
  pushes. Sequence numbers remain stable. Outcomes of surviving proposals stay with their cards.
  A laptop with an unpushed rewind skips remote entries that continue the deleted history when
  the server will set them aside. Concurrent replacements of the same lesson message use the
  ordinary Laptop copy. A conflict confined to a side thread preserves the alternative in a
  Conflict copy and keeps unrelated threads intact. Usage stays with the original session.
  A local decision for a surviving proposal follows the pulled entries and syncs without
  forcing a copy. If both devices decided the same proposal, the original keeps the server
  decision and a Laptop copy preserves the local one.
- **Before applying a lesson rewind**, push and pull stop extraction for that session and block
  new runs until the transaction finishes. If extraction is still stopping after ten seconds,
  sync defers that session. Already committed graph batches stay in place.
- **Deletes win and stay deleted.** A session delete leaves a tombstone, so late rows for it are
  ignored on every device; its stored `sync_log` rows are hidden on read, not deleted, so origin
  sequence numbers never repeat. A folder deleted on one device while another moved something into
  it leaves the moved items unfiled.

## Busy sessions

- **A session is never changed under a running turn or compaction.** On the laptop, pulled changes
  for a busy session are queued in memory and applied when its turn settles or its compaction ends;
  the pull cursor stays before the earliest queued change, so a restart pulls them again.
- **The laptop doesn't push a busy session's rows**, and the server refuses changes for a session
  busy on the server (`deferred_session_ids`); both are sent in a later cycle.
- **The server checks image availability only for changes it can apply.** After locking the sessions,
  it excludes busy and deleted sessions, then checks the remaining blobs under the image lock
  through commit. A missing blob in a deferred session doesn't block another lesson's push.

## Execution owners and mapped folders

- Job owners use backend sync IDs. The server associates each sync ID with its authenticated
  pairing and monitors the existing event stream and recent sync requests. A newer pairing for the
  same laptop releases the sync ID from an older active pairing in one transaction without
  transferring `manages_files`; an older pairing cannot reclaim the sync ID from a newer one. A
  phone's browser stream is separate. A silently dropped sync stream can delay detection.
- Settings → Sync accepts a laptop path and a server path, with a server-side folder browser.
  The trusted laptop window forwards management to the server under a CLI-authorized laptop
  credential. SSH setup mints that credential or authorizes the existing pairing on update.
  Pairing-code credentials can list mappings but cannot create or remove them. Pushes cannot write
  the mapping table or a file-access policy.
- Each mapped root is globally readable by learning tools on its own backend. Relative paths
  identify the same source on both sides. Session and inherited sidebar-folder attachments sync as
  references within the mapping; removing a mapping prunes its portable references, and only
  references with an active mapping are advertised. A root the device already lists by its own path
  is not listed again. The other device's path translates only when this device has nothing at that
  path, so a mapping never hides its own files. The source bytes and local Files viewer state
  stay on their device.

## Changing servers

- **Connecting to a different server, or disconnecting, resets everything learned from the old
  one** (cursors, versions, pushed flags, prompt hashes). Local data stays and is pushed to the next
  server as an initial snapshot (`seed_initial_snapshot`, folders before their children).
  Tombstones are kept.
- **Disconnect revokes this device on the server** when it answers within 5 s, then forgets the
  token.
- **A server switch can't mix connections.** Each configure and disconnect bumps
  `connection_generation`; install, update, server sign-in, and proxied calls take the URL, token,
  and generation together (`capture_connection`) and stop if the generation moved. The sign-in
  watcher checks again after each sleep before polling the server.

## Server setup from the laptop

Settings → Sync installs or updates the server over SSH (`ServerInstallService`, one run at a
time):

1. **Connect:** the host key is checked against `~/.ssh/known_hosts` (an unknown key asks the
   learner to trust its fingerprint; a mismatched or revoked one stops). A password is used once,
   in memory, never saved.
2. **Lock and check:** a remote `install.lock` keeps two laptops from installing at once; the host
   must be Linux with a systemd user manager (linger is turned on when possible).
3. **Install:** ensure `uv` (a standalone self-update is time-limited and best effort; check the
   installed version and Python availability), upload the server wheel, build a Python 3.14 venv under
   `~/.local/share/verstehen-server/`, and write `verstehen-server.service`.
4. **Start and verify:** start the service, check it is the new deployment and healthy over
   Tailscale HTTP.
5. **Pair:** mint a device token for the laptop (an update keeps a working one) and connect sync.

- **An update keeps a rollback.** The old venv and unit stay as `venv.prev` and `unit.prev` until
  the new service is healthy; a failed start, health check, or lost connection restores them,
  unless the database already has migrations the old version doesn't know. If SSH drops, the
  installer reconnects for recovery and can release the lock after a successful restore. A failed
  probe that leaves the running deployment uncertain preserves the service for manual recovery.
- **An interrupted run leaves the lock and backups in place** on purpose, and later installs refuse
  until they are cleared over SSH, so the only good backup is never overwritten.
- **Server ChatGPT sign-in** runs the ChatGPT login on the server through a temporary SSH tunnel of
  port 1455, so the browser on the laptop completes it. **Server Codex sign-in** proxies
  `chatgptDeviceCode` (`/api/server/accounts/codex*`) directly over `ServerProxy` with no SSH
  tunnel. Claude Code on the server is installed and signed in by hand.

**Chat graph edits:** migration 0021 gates the new `graph-proposal-outcome` marker against older peers. Edited identities and rewritten merge rows use the existing fresh-sync-id plus tombstone replacement path; two-device tests check convergence and identity-before-links ordering. A late new link targeting a removed logical node can still recreate a half-node because the protocol tombstones sync ids only; this remains a documented limitation requiring a separate decision.

## LearnHarness transfer

Paired imports use the ordinary sync-logged session, entry, job, side-chat, usage, prompt and graph
writes in one database transaction. Image blobs are installed before commit and use the existing
reference-based blob exchange. Notes and Marimo notebooks retain their usual device-local behavior;
the preview says so. A failed transfer rolls back the transaction and its log, then restores only
files it wrote. It never restores an old database file over changes already received by a peer.
