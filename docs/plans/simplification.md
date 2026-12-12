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

## Later waves

For each wave compare the relevant [LearnHarness specification](../learnharness/) with pinned
code `069a6a11`, document differences, update the corresponding feature-map rows and run the
named areas' checks and UI flows. Preserve the importer, macOS support and both demo runners.

2. Session and providers: simplify `session/{turns,delivery,sessions}.py`, app wiring, proposal
   routes and transports. Preserve steering, stale checks, compaction and unsent images; use an
   age grace period only if old reused images stay safe. Areas: session, providers, teaching.
3. Plugins, files, workers and stores: simplify activation, request validation, file traversal,
   fetching, visual jobs, terminal fonts and store queries. Use resolved paths with protected
   roots and macOS matching; concurrent hostile path swaps are outside scope. Validate redirects.
   Preserve partial Side Chat answers. Areas: plugins, session, teaching, jobs, sidechat, terminal, store.
4. Graph and teaching: replace glyph math in `graph/pdf_markdown.py` with PyMuPDF where viable;
   share argument healing, validation, graph operations and extraction batches. Retain preparation
   cancellation, transcript limits and proposal snapshots. Areas: graph, teaching, store.
5. Frontend: replace question width solving and character pinning with responsive CSS; test short,
   tall, answered and practice cards on phone and desktop. Share API, settings, graph, launch and
   proposal code without losing retry identity, Markdown streaming, PDF search, terminal eviction
   or graph navigation. Areas: session, teaching, graph, shell, terminal.
