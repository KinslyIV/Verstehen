# Simplify Verstehen in five waves

Remove duplicate implementations and use installed libraries where they do the same job.
Keep the learning flow, saved work and device compatibility. The visible exceptions are simpler
question layout, possible differences in PDF extraction, and conflict-copy metadata described
below. Measure the actual diff; there is no deletion quota. Each wave is a separate PR from dev.

## 1. Sync and provisioning

Sync is specific to Verstehen (no LearnHarness server or phone equivalent). Follow
[the sync contract](../architecture/sync.md) and [feature map](../feature-map.md#frontend-shell).
Settings → Sync and the badge still drive the same setup, pairing, sign-in and sync operations.

- `store/sync.py`: share validation, row mapping, snapshot and fork logic where the entity rules
  match. Keep explicit exceptions for dependencies, deletion, conflict copies and graph repair.
  For concurrent edits keep both conversations under distinct IDs and converge on all peers;
  exact pre-conflict title and model restoration is optional. Remove baseline tracking only if
  convergence is demonstrated. Never edit applied migrations. Test upgrades and two-device sync.
- `sync/provision.py`, `api/server_setup.py`: reuse AsyncSSH and consolidate SSH, health, proxy
  and recovery paths. Preserve host trust, backups and database compatibility before rollback.
  Test failed installs, interrupted updates, schema changes, pairing and account switching offline.
- `sync/{service,images,prompts,prompt_overrides}.py`, `api/{sync,sync_status,auth}.py`:
  deduplicate traversal, status, notifications and validation. Simplify transaction coordination
  only where failure cannot silently lose edits, leak access or leave a stale connection.
  Test prompt write failures, retry, cancellation, image transfer and device revocation.
- `settings-sync.svelte`, `sync-badge.svelte`: share repeated dialogs, status display, progress
  and form behavior. Avoid idle polling. Preserve existing labels and actions. Check feature-map
  rows for Sync settings, recovery, concurrent installs and phone settings; inspect `settings-sync`
  and `settings` flow screenshots. Run `make check AREA='sync store shell'` before integration.

## 2. Sessions, providers and application wiring

Start from the merged sync work on `dev` (`20aa2c1`). Keep the learner's turn, account choices
and saved data unchanged. Compare [turns](../learnharness/turn-lifecycle.md),
[events](../learnharness/storage-and-events.md) and [providers](../learnharness/providers.md)
with LearnHarness at `069a6a11` and the documented Verstehen differences.

- `session/{turns,delivery,sessions}.py` and their collaborators. Consolidate repeated turn setup,
  delivery and cleanup. Test interruption, retries, compaction, background results and mid-turn
  steering, including Antigravity.
- `providers/` and provider routes. Check the installed libraries for equivalent streaming,
  validation and transport behavior. Test offline account selection, errors, cancellation,
  usage, catalog discovery and delayed imports.
- `app.py`, proposal services, routes and image handling. Share resource cleanup and repeated
  request handling. Check shutdown order, stale proposal rejection, API schemas and unsent images.
  An age grace period is safe only if an older image reused in a draft remains protected.

The original audit estimated 1,200–1,520 fewer production lines. Compare the entire branch
with `20aa2c1`, counting added files and excluding tests and documentation from this estimate.

| Audit item | What to check |
|---|---|
| Unused code | Vendored CLI diagnostics, model helpers, unused exports, terminal aliases and graph ladder helper |
| Turn and delivery | Busy checks, repeated input work, retry after compaction, agent construction, reply updates and handoff ownership |
| Antigravity | Listener forwarding, token lookup, usage, prompt cancellation, shared reply publishing and live steering |
| Session and images | One create transaction, concurrent retries, combined metadata updates and old images reused in drafts |
| App and routes | Notification callbacks, Chat status conversion, teardown, pickers, dependencies, MCP endpoints, proposal routes and refusal handling |
| Provider transports | SDK options, quota reporting, held events, task cleanup, account requests, catalog invalidation and shared atomic writes |

Check the [session](../feature-map.md#session-and-turns), [provider](../feature-map.md#providers-and-models)
and [chat](../feature-map.md#chat-sessions) cases. Run scoped checks for session, providers,
teaching and any other touched areas. Inspect the streaming, compaction, composer image,
Antigravity, setup and chat proposal flows before the PR. Count all new files in the net diff,
separating production code, tests and docs.

### 2C. Work repeated during turn startup

Compare the same offline lesson against `c58a0da`. Count entry validations, phase scans, input
preparation, settings reads and prompt assembly before inference. Reuse unchanged history
while checking for new entries before compaction and claim. Exercise dismissal during a summary,
stale retry, job delivery, role changes, live prompt overrides and handoff recovery. Keep Chat
tool dependencies with their owner and share the checks that require an idle session.

## 3. Plugins, files, workers and stores

- Check resolved paths against protected locations and attachment roots. Keep macOS matching,
  searchable ancestor directories and ordinary symlink refusals. Concurrent hostile path swaps
  are outside scope. Exercise the file viewer, inherited folders and Code attachments.
- Read threads and exchanges in order with one left join. Include empty threads and keep stopped
  text and retry history. Share usage logging only for local writes. Exercise Side Chat delivery.
- Keep the activation snapshot separate from discovery. Check plugin disable, cleanup and tool
  registration. Resolve real font variants from one inventory per request.
- Share job progress writes, skip unused settings reads and keep the latest PDF crop. Check every
  redirect, both download limits, real cancellation and both demo runners.

Run scoped checks for plugins, session, teaching, jobs, sidechat, terminal, store and sync.
Compare production, tests and docs separately against the merged Wave 2 branch on dev.

## 4. Graph and teaching

- Compare PDF imports on generated pages before removing glyph calculations. Keep headings,
  list indentation, table rows, rotated text, reading direction and page limits.
- Share tool argument parsing and validation. Keep the model's original input in errors,
  preserve retries and check saved questions as well as new calls.
- Avoid rebuilding graph data for position saves and proposal previews. Preserve first-row
  identity, stale proposal checks, provenance and sync ordering.
- Share extraction work across notes and sessions where the same rules apply. Test aborts
  during preparation, failed batches, transcript limits and atomic coverage updates.

Compare against `de62faa`. Run scoped graph, teaching, session and store checks and the affected
graph, proposal, question and practice flows.

## 5. Frontend

Compare against `4b4ead5`. Keep the importer, macOS support and both demo runners.

- Replace the width solver in LearnHarness `069a6a11` (`components/question-layout.ts`) and
  character pinning with responsive layout. Keep the per-device switch, focus, height limits,
  answer order and drafts. Check short, tall, answered and practice cards on phone and desktop.
- Share request handling in the API client and repeated settings operations. Preserve pairing,
  Markdown streaming, PDF search and terminal eviction.
- Share session launch and proposal actions where retry identity and conflicts work the same.
  Keep the graph's navigation and rendering behavior when removing repeated graph work.

Run scoped session, teaching, graph, shell and terminal checks plus affected settings and sync
checks. Exercise the question layout, practice, mobile lesson, chat proposal, session creation,
file viewer, graph canvas, settings and Code flows. Record the layout difference in decisions
and update the [feature map](../feature-map.md).

### Wave 5 review checklist

Measure production code, tests and file count separately. The initial estimates assumed every
candidate could be deleted. Check actual callers, lifecycle and failure paths before each cut.

| Area | Candidates | What to check |
|---|---|---|
| Question cards | Width solver, stand-in card, character anchors, height caps and resize observers in the thread and both docks | Short windows, long options and diagrams, focus, reading position, practice drafts, answered cards and the appearance switch |
| API | JSON reads, writes and empty replies, paired file, proposal and account routes | Error payloads, response draining, authentication and streaming |
| Settings | Shared loading and saving, switch rows, page and dialog navigation | Failed saves, local and server scope, permissions and keyboard navigation |
| Graph | Three deletion dialogs, render controls, bitmap blur, label wrapping, save notifications, source ancestors and chain table | Destructive choices and partial failures, visual fidelity, Unicode labels, concurrent saves and navigation |
| Launch and proposals | New session, prepared session and station practice, proposal busy state and decisions | Retry after reload, missing folders, conflicts and one opening message |
| Shell and Code | Phase metadata, model selection, tab controls, coverage updates, terminal panes and agent choices | Phone drawer, active terminal, keyboard focus, polling and eviction |
| Memory and files | Idle hooks, directory refresh, PDF text and search layers | Hidden-window eviction, streamed Markdown, stale listings, search highlights and scroll restoration |
| Small modules | Sidebar, keyboard shortcuts, settings tools, file helpers, session utilities and Markdown components | Count app and plugin callers and check context boundaries before inlining |
