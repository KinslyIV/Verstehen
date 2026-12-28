# LearnHarness import and export

Move work back and forth between Verstehen and LearnHarness **0.9.3** (source commit `0f4252e`).
Verstehen is the principal copy. **Import never deletes or overwrites a session; export overwrites
one only when the user chooses it for that session.**

## Overview

- **New:** Settings → **LearnHarness** with Import and Export. Pick the data folder, read a
  preview, choose what to include, confirm. The destination is backed up before any write.
- **Removed:** the destructive `import-learnharness` command, its `replace` confirmation and
  `store/replace.py`. User decision: the full replacement was for an empty Verstehen.
- **Structure:** `lh_import/` becomes `lh_transfer/`: `records` (0.9.3 shapes), `reader`, conversion
  each way, `matching` (what happens to each session), `merge` (graph, folders), `notes`,
  `notebooks`, `prompts`, `backup`, `service`. One route module, one Settings section.
- **No migration** is expected. Copy ids are derived, so no link table is needed.

## User decisions

1. Import merges. There is no replace mode.
2. A matching session is **extended** when the incoming one only adds to it. Otherwise the incoming
   one becomes a **copy**. This holds in both directions.
3. **Export only:** when a session cannot be extended, the user may choose **Overwrite** for it.
4. **Notes are opt-in** (2026-12-28). The **Notes** checkbox starts unticked in both directions.

## Session matching

Compare ordered ids, never message content. Import uses native Verstehen entry ids for every
session, including sessions that cannot be exported. A proven copy lineage treats an inherited id
and its hash under the copy id as the same message in either direction. Messages added after a copy
keep their native ids. Existing destination messages always stay as they are.

| Incoming compared with the destination session | Result |
|---|---|
| no session with this id, nor a derived copy | **new**, ids kept |
| destination is a strict prefix | **extend**: append only the missing messages and their jobs, side chats, usage and images |
| identical | **up to date**, except side-chat replies and jobs that are new |
| incoming is a strict prefix | **destination is ahead**, nothing written |
| anything else | **copy** |

- **One writer per destination.** When several incoming sessions continue or match one session, the
  one with its id wins, then an up-to-date one, then the longest common prefix, then listing order.
  A loser is matched elsewhere or becomes a copy. Identical ones that add no side chat or job share
  an up-to-date session: they never write its chat or jobs, but add their notebooks and note after
  the writer's (a conflict keeps the destination and warns). Ahead ones never write.
- **Nothing unreadable is written over.** A LearnHarness chat that can't be read, including one with
  an unsupported job, keeps its id: a session whose id or copy it is shows as unavailable with the
  reason. A job id that another destination session uses turns a new session into a copy, and
  makes a matched one unavailable. The write step refuses any other replacement of a chat file.
- A same-title session with another id cannot be a continuation, so the incoming one is a copy.
  Titles are compared trimmed, whitespace-collapsed and case-folded.
- A copy, or a new session whose title is taken, gets the suffix `(from LearnHarness)` or
  `(from Verstehen)`, then a number. Extending keeps the destination's title, folder and model.
- **Copy ids are deterministic:** the session id is a hash of the original id and the first
  diverging message id. Message, job, side-thread, tool-independent usage and notebook ids inside it
  are hashes of the copy id and the original id. Transferring the same fork again therefore finds the
  copy and extends it or reports it up to date. Remap every reference, including compaction,
  steer, side-question, plan and lesson-reference ids, and graph provenance and coverage.
- **Overwrite (export only).** Rows that are a copy, ahead in LearnHarness, or share a title offer
  **Create a copy** (default; **Skip** when LearnHarness is ahead) or **Overwrite**, naming the session replaced and how many
  messages it has. Nothing is preselected to overwrite. With several same-title sessions, the user picks which. The
  Verstehen version then replaces the chat and its jobs under Verstehen's session id. The
  replaced session's folder is kept unless Verstehen puts the session in a folder (the root does not
  count), its propositions stay in the graph, and
  its LearnHarness note moves along, with or without **Notes** (the notes rule still applies). The
  backup holds the replaced files. The server refuses an overwrite on import.
- Choosing overwrite target B never replaces another session A with Verstehen's id. If A exists,
  export writes under an id derived from the source and chosen target, remaps its contents, and
  recognises its inherited message ids on later transfers. Jobs and the note are scoped to B.
- Retired Verstehen session, entry, job, side-thread, side-exchange and job-call ids are not reused.
  Import offers a fresh deterministic copy, unchecked, with **You deleted this session in Verstehen**
  or **Includes messages you reverted in Verstehen**. A retired copy id advances to the next derived
  id; retired folder ids also get fresh derived ids. Explicitly selecting a copy syncs its fresh ids.
- A session being answered, or with running jobs on either side, is refused in the preview with
  the reason. Destination jobs are checked again before the write.
- Each preview row has a checkbox. Actionable rows start checked except retired-id copies.
  Labels are **New**, **Adds N messages**, **Up to date**, **LearnHarness has newer messages** /
  **Verstehen has newer messages**, **Will be added as a copy**, or **Can't be transferred**.
  Results count added, extended, copied, overwritten and unchanged sessions separately. Up-to-date
  sessions without new side-chat or job content do not count as transferred.

## What moves

- **Sessions:** Teaching and Practice, with messages, thinking, tools, plans, compactions, jobs, side
  chats, usage, and images in messages, answers and practice work, both ways. Chat and Code sessions
  are listed as not exportable. Accept the 0.9.3 fields `cliContextUsed`, `lhQuestions`,
  `lhQuestionOccurrence` and `antigravityResume`. Unsupported plugin records make only their own
  session unavailable, with the reason, not the whole import.
- Export keeps one message per entry, so ids stay comparable. References become quoted text. A
  Verstehen-only outcome or marker is mapped to the closest shape LearnHarness renders.
- **Folders:** matched by id, else by the same name under the matched parent, else created. An
  already placed destination source is never moved. Folder instructions and syllabi stay behind.
- **Graph:** a union by node and chain id, adding only missing lines, provenance, aliases, coverage,
  checkpoints and sources. The destination's wording and positions win.
- **Notes** (only when **Notes** is ticked; its warnings show only then): LearnHarness has one
  `core-plugin-data/session-notes/<chat id>.md`. Export joins a
  session's notes under file-name headings; one note goes as it is. Existing text is only
  replaced by text that starts with it; otherwise it stays and the preview says so. Import writes
  a file in My notes and opens it in the session, with the same rule but a new file on conflict.
- **Marimo notebooks:** preserve required `sessionId: null` values for unowned notebooks and
  validate the entire serialized index against the plugin's record rules before writing.
  Both stores use `visualizers.json` version 1 and
  `notebooks/<slug>-<id>-v<n>.py`. Move the records and revision files of transferred sessions. The same
  id extends only when all shared revision files are equal; on a conflict the destination stays and the preview says so.
  An existing record keeps its session.
  A copied session gets its own notebooks, with ids rewritten in its tool calls and details. Keep
  `forkOf`. Never write settings or change **Trust local Python execution**. If the plugin is not
  installed in LearnHarness, leave the notebooks out and say so.
- **Prompt overrides:** the keys both apps share, chosen one by one, with the switch in
  LearnHarness `settings.json` under nested `agent.prompts` (`{"agent":{"prompts":{...}}}`) on export.
  Offer only keys shipped by both apps; preserve unrelated settings and the existing file version. New ones start checked. One that differs from the
  destination starts unchecked, shows both texts, and is the only thing that may replace existing text.

## Safety

- Default folder: the LearnHarness desktop data folder for the platform; any other can be chosen.
- **Export refuses while LearnHarness runs** (its `SingletonLock` names a live process). A
  source checkout has no lock, so the page says to stop its server.
- Validate the whole result before writing. Never read or copy `auth.json` or any credentials.
- Import backs up the database and touched files. Export copies the touched LearnHarness files.
  A failed write restores them. The result shows the backup path.
- The apply request carries the preview's fingerprint, including note roots, note candidates,
  retirement records, file contents and directory listings. If either side changed, refuse and
  reload. For overwrite, compare incoming note text with the chosen target's note; keep conflicting
  LearnHarness text and warn before confirmation and in the result.
- Use typed prepared snapshots and per-session conversion caches. Read and decode one pinned
  SQLite snapshot, read files, convert and hash off the event loop. Keep session/prompt locks,
  recheck both snapshots, native histories and running jobs, then write one database transaction.
- Record only actual file mutations. On failure, attempt every restoration and report every failed
  path together with the backup directory; never stop rollback at the first failed file.
- Import goes through the normal sync-logged store writes, so a paired Verstehen stays in sync. If a
  part cannot, refuse import while paired and record why.
- Desktop only, like Notes and local files.

## Checks

- Tests in `backend/tests/store/`: every matching row in both directions; a full round trip that adds
  nothing the second time; a fork transferred twice; copies with remapped references; graph union;
  folders; notes; notebooks; prompts; failure restores; a stale preview; the running-app lock.
- **Contract check against LearnHarness's own code:** export a session of each kind to a temporary
  folder and read it with the 0.9.3 stores and graph derivation. Record the result in the PR.
- Verify flow `learnharness-transfer` replaces `learnharness-import`: preview, import, re-import,
  export. Never the user's real folders.
- Update status, roadmap, store, feature map and decisions.
