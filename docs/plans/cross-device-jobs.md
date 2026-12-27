# Cross-device background jobs

Approved direction, 2026-12-27. A learner answers on the phone after a demo finished
and synced behind a question on the laptop. The laptop can be closed. The phone's
answer turn must carry that result and show the interactive demo exactly once in the
lesson. The same rules apply to Research, PDF and Visual in either direction.

Use the existing session, job, sync and file services. One logical job holds the work,
a link records each interested conversation, and its saved transcript says whether
delivery happened. Keep the laptop local-first. No transfer service, distributed claims,
new heartbeat, background poller, progress history or separate preview renderer.

[LearnHarness workers](../learnharness/subagents-and-background-work.md) and
[turns](../learnharness/turn-lifecycle.md) at 069a6a11 govern dispatch, steer timing,
answer gates and retry. Cross-device behavior, focus, previews and mapped files are
Verstehen extensions. See [jobs](../architecture/jobs.md), [sync](../architecture/sync.md)
and [session](../architecture/session.md).

## 1. Share work, derive delivery

- In store/jobs.py, entries.py, rewinds.py, sessions.py, sync.py, sync_log.py and
  migrations, keep one job ID and current attempt with execution owner. Move the
  session/tool-call relationship and per-conversation cancellation into session_jobs.
  Enforce one dispatch per conversation and call. Preserve usage once per recorded
  execution including partial attempts. Retain images while referenced.
- Migrate existing jobs and sync history safely. Preserve already delivered outcomes
  including legacy exceptions, make pending outcomes eligible immediately. Check
  for the delivery marker by session and job, including forked and rewound IDs.
  Remove redundant delivery status writes. Keep API compatibility where useful.
  Require matching schema on peers. Test upgrading a populated prior database.
- Fork links, share results and replacements. Cancel, delete or rewind away a dispatch
  only for the affected conversation. Stop work and release resources when no one
  still needs it. Rewinding just the delivery permits it after learner input. Deleted
  calls must not reappear via late sync. Keep existing conflict copies for divergent
  offline conversations. Preserve any already generated replies.
- In jobs/runner.py and sync, publish dispatch and terminal changes promptly, coalesce
  progress to the latest at most every five seconds with trailing delivery. Retain
  busy-session deferral. Prevent stale progress, terminal results or old workers from
  overwriting newer attempts. Use deterministic conflict handling and guarded writes.

## 2. Deliver in the active lesson

- In session/delivery.py, jobs.py, turns.py, context_updates.py and jobs/markers.py,
  separate owner-only execution recovery from delivery on either backend. Refresh
  eligible results before an answer's first request, on synced changes and focus.
  Reconcile queued markers with history and current attempts. Preserve in-flight
  updates, composer steers, question, dismissal, consent, compaction, handoff and
  rewind gates. A saved marker plus failed response uses existing teacher Retry.
- In the lesson shell, session controller and API, permit idle job wakes only for
  an open, visible, focused lesson including panels and preview. Check immediately
  on activation without waiting for sync. Lose focus without interrupting workers or
  turns. Clean up disconnected clients. Keep unrelated automatic behavior intact.
- Use existing job-list sweeps for interrupted work, local owner only. Workers continue
  in background. Provide changed job availability to teacher on its next turn via
  existing context projection without causing a new turn or authorizing restart.

## 3. Recovery and files

- In api/jobs.py, session/jobs.py, jobs/runner.py and sync/service.py, reuse existing
  event connections and recent sync activity to associate authenticated peers with
  execution owners. A silent disconnect can delay detection. Require unreachable
  owner AND 60 seconds without progress for explicit remote restart either direction.
  Cancel immediately per link, stop physical work when reachable. Offline actions
  take effect on receipt. Never automatically take over.
- Preflight destination role, permissions, browser and sources with existing worker
  checks. Recheck before atomically advancing the same job's attempt for all waiting
  links. Abandon setup if original succeeded. Setup failure or abandonment leaves it
  valid. After replacement, even its failure cannot revive an old attempt.
- Laptop-only Settings → Sync mappings include remote folder browsing and direct
  paths. Enforce management authorization on backend, including sync writes. A
  paired phone alone cannot grant new access. Both roots grant global read to
  learning tools. Preserve protected paths and symlink boundaries. Resolve paths
  in teaching/files/access.py for all supported tools and workers. Sync portable
  attachment references including inherited ones, keep local viewer state and source
  contents local. Trust relative path, no hash. Mobile can view mappings.
- Missing sources allow manual selection, job-only temporary upload, or explicitly
  requested agent search with guidance and user selection. Reuse scoped file tools.
  Persist local overrides across recovery. Clean uploads on abandonment and terminal
  outcomes, never on mere shutdown. Keep them out of sync and general file access.

## 4. Learner experience and proof

- In app/src/lib/jobs and settings, derive detailed status and wait reasons, show
  owner, cancel and eligible restart, and preview completed results even behind a
  question in a dialog, fullscreen on phone. Reuse interactive result cards.
  Preview changes neither delivery nor history.
- Add offline two-backend tests with temporary data for both directions, original
  regression with owner closed, replay, upgrade, stale writes, disconnect, replacement
  setup and failure, consent, retry, focus, fork, rewind, usage and deletion.
  Exercise mapped access and denial, temporary sources and recovery. No real data.
- Extend scripted flows and docs/feature-map.md for answer plus demo, focus and
  panels, preview, job controls and file selection, mapping settings and phone UI.
  Inspect screenshots. Update status, architecture and decisions. Scoped checks
  per implementation, fresh review against this plan, then repository pre-PR checks.
