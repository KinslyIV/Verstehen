# Session files & document viewer (Step 1)

> Status: **approved by the user (2026-12-02).** Ready for implementation on a branch off `dev`.
> This feature has no LearnHarness counterpart.

## Overview

Attach one or more local folders and/or individual files to a **Teaching**, **Practice**, or
**Chat** session, browse them in a collapsible file tree inside a new **Files** tab in the right
panel, and read **PDFs** (embedded PDF.js), **Markdown** (KaTeX + Shiki + Pele Mermaid + relative
images), **plain text / code** (Shiki), and **images** read-only beside the conversation. Select
text (or click **Ask p. N** on a PDF page) to quote passages straight into the main composer (as
structured `UserEntry.references`) or Side chat, keep open file tabs and reading position when
reopening a session, and click citation cards in past learner messages to jump back to that file and
page.

```
Svelte: Right panel ("Files" tab, max width 65%)
  ├─ Collapsible file tree (+ Folder / + File ──▶ POST /api/files/pick-{folder,files} ──▶ Qt QFileDialog)
  ├─ Open file tabs (max 12; active tab, PDF page/zoom, scroll saved to local SQLite)
  └─ Viewers: pdf-viewer (PDF.js worker, text layer, Ctrl+F, TOC, Ask p. N)
              markdown-viewer (KaTeX/Shiki/Pele + viewer-only relative images)
              code-viewer (Shiki) | image-viewer
       └─ Select text ──▶ file-selection-ask toolbar:
                            ├─ [Ask]       ──▶ composer quote chips ──▶ UserEntry.references ──▶ clickable citation cards
                            └─ [Side chat] ──▶ SideChatPanel quote (works during quizzes/problems)

FastAPI (/api/files/..., desktop & VERSTEHEN_VERIFY_TOKEN only; 404 elsewhere):
  SessionFilesService ──▶ local SQLite: session_files(session_id, attachments, viewer_state, updated_at) [never synced]
                      └─▶ disk reads constrained to attached roots + O_NOFOLLOW + SourceAccess.denied()
  UserEntry.references ──▶ synced with entries; formatted by projection, compaction, sidechat, Chat read_session
  Agent integration    ──▶ SourceAccess(extra_folders, extra_files) + turn instructions list attached paths (no live page)
```

- **What you notice:**
  - Right panel gains a desktop-only **Files** tab alongside Plan, Jobs, Side chat, and Activity,
    and can widen up to **65%** on desktop.
  - Inside **Files**, **+ Folder** and **+ File** open native Qt dialogs (optional attach controls
    also appear on `/session/new` for Teaching/Practice/Chat so the Prober sees materials on turn 1).
    Detaching unlinks from the session without touching files on disk.
  - A collapsible lazy file tree lets you open multiple files as tabs; PDFs render continuously with
    selectable text, zoom (`Fit width`, `-`, `+`, `%`), jump-to-page, `Ctrl+F` search, TOC/outline
    drawer, optional **Invert** toggle, and an **Ask p. N** button.
  - Highlighting text in a PDF, Markdown file, or plain text/code file pops up **Ask** (adds a
    removable quote/page chip above the composer while keeping the PDF visible) and **Side chat**
    (sends the quote to Side chat, usable even while a quiz or practice problem owns the dock).
  - Sent learner messages display styled citation cards (`lecture4.pdf · p. 12` + quote); clicking a
    card on desktop opens **Files**, opens that file, and jumps to page 12. Returning to a session
    after switching or restarting restores attached items, open tabs, active tab, and reading
    position (files moved/deleted on disk show a clean notice).
- **What changes:**
  - **Storage & sync:** migration `0016_session_files.sql` adds local-only `session_files` (never
    synced, cascades on session delete) and bumps the sync schema version so older peers refuse sync
    until updated for `UserEntry.references`.
  - **Backend:** `store/session_files.py` (`SessionFilesStore`), `FileReference` on `UserEntry`
    (`store/entries.py`) wired through projection/compaction/sidechat/Chat transcript/turns/delivery,
    `SourceAccess` session-scoped `extra_folders`/`extra_files` (`teaching/files/access.py`) passed
    to agent tools and `pdf`/`visual` workers (`jobs/runner.py`), `session/files.py`
    (`SessionFilesService`), and desktop/verify-only routes in `api/session_files.py`.
  - **Qt desktop:** `DesktopFilePicker` alongside `DesktopFolderPicker` in `desktop/folder_picker.py`.
  - **Frontend:** `Files` tab and widened right panel in `(lesson)/+layout.svelte`, `app/src/lib/files/`
    (tree, tabs, PDF.js viewer, Markdown/code/image viewers, selection toolbar), composer quote chips
    in `composer.svelte` / `session-thread.svelte` / `controller.svelte.ts`, clickable citation cards
    in `learner-message.svelte`, and `/session/new` attach controls.
- **Non-obvious effects:**
  - Migration `0016` bumps the schema version, so paired desktop/server
    setups update the server once via Settings → Sync before syncing resumes; `session_files` rows
    stay laptop-only while `UserEntry.references` sync cleanly with sessions (citation cards render
    read-only on remote/phone clients, and the **Files** tab is hidden there).
  - `pdfjs-dist` uses its **legacy build** (`pdfjs-dist/legacy/build/pdf.min.mjs` and static
    same-origin worker `new URL('pdfjs-dist/legacy/build/pdf.worker.min.mjs', import.meta.url)`
    — QtWebEngine 140 lacks `Map.prototype.getOrInsertComputed`) with `cmaps`, `standard_fonts`,
    `iccs`, and `*_nowasm_fallback.js` served at `/pdfjs/...` via a small Vite plugin in
    `app/vite.config.ts` so it works 100% offline under unchanged `DESKTOP_CSP` (`default-src 'self'`)
    and ships inside the PyInstaller desktop bundle with zero CDN fetches.
  - Relative images inside attached Markdown documents rewrite to
    `/api/files/sessions/{id}/content?path=...` inside the viewer only; assistant-message Markdown
    keeps `rehype-harden`'s `allowedImagePrefixes: []` unchanged.
- **Not in Step 1 (Step 2 / later):**
  - Visual drag-box PDF region snipping and general learner image attachments on `UserEntry` (Step 2).
  - File tree / document viewer inside `Code` sessions.
  - In-app file editing or syncing attached local file blobs to server/phone.

## User decisions

1. **Layout (1B):** New `Files` tab in the existing right panel alongside `Plan`, `Jobs`, `Side chat`,
   and `Activity`; right panel max width widened from 40% to **65%** on desktop.
2. **Session kinds (2A):** Available on **Teaching**, **Practice**, and **Chat** sessions (`Code`
   stays terminal-only for now).
3. **Storage & sync (3A):** Live laptop-only folder/file paths and viewer state in local SQLite
   (`session_files`, never synced); `Files` tab hidden on remote/phone clients.
4. **Select & Ask (4A):** Floating selection toolbar on PDF / Markdown / plain text & code offers
   **Ask** (main composer, keeping the PDF visible; unavailable while a quiz or practice problem owns
   the dock) and **Side chat** (secondary, enabled once a segment exists, works during open
   quizzes/problems; switches the right panel to `Side chat`).
5. **Agent access & context (5A):** Attaching a folder or file grants session-scoped read access to
   that session's agent (`read`, `ls`, `find`, `grep`, `show_image`) and its `pdf`/`visual` workers
   even when global `Settings → Lesson → File access` is restricted, without granting access to
   other sessions. Hard sensitive-path denials (`SourceAccess.denied()`: `.ssh`, `.env`,
   credentials, `verstehen.db`, `backups/`, `plugins/*/data/`) always stay enforced in both the
   viewer and agent tools. Turn instructions list the session's attached paths; live scrolling page
   numbers stay out of the system prompt to preserve LLM prompt caching.
6. **Attachments & formats (6A):** Attach one or more **folders** and/or **individual files** via
   native Qt dialogs (a single attached file exposes only that file, never its parent folder such as
   `~/Downloads`). Read-only viewer renders **PDF** (PDF.js), **Markdown** (Verstehen's KaTeX +
   Shiki + Pele Mermaid renderer + relative images inside attached roots), **plain text / code**
   (Shiki), and **images** (`.png`, `.jpg`, `.webp`, `.gif`, `.svg`); unsupported binaries show a
   clean "Preview not supported" state.
7. **Tabs & persistence (7A):** Collapsible file tree + open file tabs inside `Files`. Returning to
   a session or restarting Verstehen restores attached items, open tabs, active tab, and reading
   position (PDF page + zoom, Markdown/text scroll). PDF.js is lazy-loaded only when `Files` is
   visible; files moved or deleted on disk show a clean notice instead of failing.
8. **PDF features & Step 2 split (8A):** Continuous lazy-rendered PDF.js pages, selectable text
   layer, **Ask p. N** toolbar button, zoom (`Fit width`, `-`, `+`, `%`), jump-to-page, in-PDF
   search (`Ctrl+F`), and Table of Contents / outline drawer (when the PDF has bookmarks). Visual
   drag-box snipping and general learner image attachments on `UserEntry` are deferred to **Step 2**.
9. **Composer quotes & clickable citations (9C):** Removable quote/page chips above the main
   composer, persisted as structured `UserEntry.references` (`path`, `name`, optional `page`, optional
   `quote`; up to 5 per message, quote max 4,000 chars; omitted when empty; supported on normal sends
   and mid-turn composer steers). Learner bubbles render styled citation cards: clickable on desktop
   to open `Files`, open that file, and jump to that page (only when inside currently attached roots
   and still on disk; otherwise shows an inline notice — never serves arbitrary unattached paths),
   and read-only on phone/remote.

## Defaults approved with the plan

- **Attach on `/session/new` too:** Optional desktop-only attach folder/file controls on
  `/session/new` (passed as `attached_paths` on `POST /api/sessions`) so the Prober's opening turn
  already sees attached study materials.
- **Lazy file tree:** Expands one directory level per request, skips `.git`, `node_modules`,
  `__pycache__`, and `.venv` by default, and excludes `SourceAccess.denied()` paths and symlinks
  escaping attached roots. Detaching only unlinks from the session — never deletes on disk.
- **PDF dark-mode invert:** Optional **Invert** button in the PDF toolbar, saved locally in
  `localStorage`.
- **Safety caps:** Max 12 open file tabs per session; max 64 attached roots per session; preview size
  caps matching existing tools (64 MiB PDF, 2 MiB Markdown/text/code, 16 MiB image); viewer-state
  request body cap 64 KiB; `UserEntry.references` capped at 5 items, 4,000 UTF-16/char max per quote,
  `page >= 1`.
- **Desktop/verify gating:** All `/api/files/...` routes exist only in desktop mode and verification
  mode (`VERSTEHEN_VERIFY_TOKEN` + `verstehen_token` cookie), answering 404 in server and plain
  browser-only mode (same `code_token` / `api/access.py` pattern as Code sessions).

## Spike results applied ([spike](../spikes/pdfjs-viewer.md))

Tested `pdfjs-dist` **6.5.438**, Vite 8.4.1 (`adapter-static`), Playwright Chromium, and offscreen
PySide6 **6.12.0** QtWebEngine (Chromium **140.0.7339.225**) under Verstehen's `DESKTOP_CSP` +
`X-Content-Type-Options: nosniff` with all non-loopback network requests blocked:

- **Legacy build required:** QtWebEngine 140 lacks `Map.prototype.getOrInsertComputed`, so the
  modern build throws during `page.render()`. Task 6 must import from
  `pdfjs-dist/legacy/build/pdf.min.mjs` and `pdfjs-dist/legacy/build/pdf.worker.min.mjs`
  (`new URL('pdfjs-dist/legacy/build/pdf.worker.min.mjs', import.meta.url).href`).
- **`DESKTOP_CSP` stays unchanged:** Worker, canvas, text layer, CMaps, standard fonts, and ICC
  profiles work offline under the current `DESKTOP_CSP` with zero errors. WebAssembly is blocked
  without `'wasm-unsafe-eval'`, so PDF.js falls back to its JS decoders
  (`openjpeg_nowasm_fallback.js`, `jbig2_nowasm_fallback.js`); omit `*.wasm` and `quickjs-eval.*`
  (~0.9 MB saved).
- **Offline assets via Vite plugin (not committed to git):** Copy `cmaps/`, `standard_fonts/`,
  `iccs/`, and the two `*_nowasm_fallback.js` files from `node_modules/pdfjs-dist/` into
  `build/pdfjs/` (and serve them at `/pdfjs/...` in dev) via a small Vite plugin in
  `app/vite.config.ts`, passing `cMapUrl: '/pdfjs/cmaps/'`, `cMapPacked: true`,
  `standardFontDataUrl: '/pdfjs/standard_fonts/'`, `iccUrl: '/pdfjs/iccs/'`, and
  `wasmUrl: '/pdfjs/wasm/'`. Keep only the minimal text-layer CSS needed rather than the full
  177 kB `pdf_viewer.css`.
- **QtWebEngine test note:** Any offscreen QtWebEngine PDF render test must call `view.show()` so
  `requestAnimationFrame` runs.

## Tasks (commit order)

### 0. Plan and decisions (orchestrator, this commit)
- `docs/plans/session-files.md`, `docs/decisions.md`, `docs/roadmap.md`, `docs/status.md`.

### 1. Spike: PDF.js worker, offline assets, and text selection under `DESKTOP_CSP`
- Throwaway check documented in `docs/spikes/pdfjs-viewer.md` verifying:
  - `pdfjs-dist` static same-origin Vite worker (`new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url)`)
    loads cleanly under `DESKTOP_CSP` (`default-src 'self'`) with zero external requests.
  - Bundled offline cmaps and standard fonts render math/Unicode PDFs with no network access.
  - Lazy page rendering, text-layer selection coordinates (for the floating toolbar), and frontend
    bundle impact work cleanly in Chromium / QtWebEngine.
- **Stop and report to the user** if `DESKTOP_CSP` or QtWebEngine hits an issue with the worker or
  bundled assets.

### 2. Storage & sync (`0016_session_files.sql`, `SessionFilesStore`, `UserEntry.references`)
- `backend/src/verstehen/store/migrations/0016_session_files.sql` + `make lock-migrations`: creates
  `session_files(session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE, attachments
  TEXT NOT NULL, viewer_state TEXT NOT NULL, updated_at TEXT NOT NULL)` and bumps the schema
  version for `UserEntry.references`.
- `backend/src/verstehen/store/session_files.py`: `AttachedPath`, `OpenFileTab`, `SessionViewerState`,
  `SessionFilesRecord`, and `SessionFilesStore` (`get`, `save_attachments`, `save_viewer_state`,
  `set_initial`); never included in `store/sync.py` push/pull/snapshot/tombstones.
- `backend/src/verstehen/store/entries.py`: `FileReference` (`path`, `name`, `page: int | None`,
  `quote: str | None`, validated bounds: max 5 items, max 4,000 chars per quote, `page >= 1`),
  `UserEntry.references: list[FileReference] = Field(default_factory=list)` (excluded when empty),
  and pure `format_user_entry_text(entry)`.
- Wire `UserEntry.references` through `session/turns.py` (`TurnInput.references`),
  `session/delivery.py` / `api/sessions.py` (`SteerInput.references`), `session/projection.py`
  (`user_message`), `teaching/compaction.py`, `sidechat/lesson.py`, `teaching/chat/transcript.py`,
  and `session/sessions.py` (`attached_paths` validated and saved on session create; non-existent or
  sensitive paths refused cleanly). Confirm `graph/coverage.py` needs no changes (user entries have
  zero coverage tokens).
- Tests (`backend/tests/store/`, `backend/tests/sync/`, `backend/tests/session/`,
  `backend/tests/sidechat/`, `backend/tests/teaching/`): migration preserves rows, `session_files`
  cascades on delete and never syncs, `UserEntry.references` validates/round-trips/syncs and formats
  for model/compaction/sidechat/Chat transcript, peer schema mismatch refuses sync.
- Scoped check: `make check AREA='store sync session teaching sidechat'`.

### 3. Session-scoped `SourceAccess`, agent context, and worker access
- `backend/src/verstehen/teaching/files/access.py`: extend `SourceAccess` with `extra_folders` and
  `extra_files` (canonicalized, `denied()` always enforced; `resolve()` and `search_roots()` honor
  them when `restricted=True`, exposing single attached files without their parent folder).
- Pass session attachments into `teaching/files/tools.py`, `teaching/job_tools.py`,
  `teaching/images.py`, and `jobs/runner.py` (via `SessionFilesStore`, respecting import-linter
  layers — `jobs` and `session` already import `store`, no `pyproject.toml` layer changes needed).
- `backend/src/verstehen/session/turns.py`: append an attached folder/file paths block to turn
  instructions when non-empty (no live page numbers, keeping LLM prompt caching intact).
- Tests (`backend/tests/teaching/`, `backend/tests/jobs/`, `backend/tests/session/`): session-scoped
  access succeeds even when global `file_access.restricted=True`, does not leak to other sessions,
  still blocks `SourceAccess.denied()` inside an attached folder, single-file attach blocks sibling
  files, `pdf`/`visual` workers inherit session attachments, turn instructions include attached paths.
- Scoped check: `make check AREA='teaching jobs session'`.

### 4. Native file/folder pickers, `SessionFilesService`, and `/api/files` routes
- `backend/src/verstehen/desktop/folder_picker.py`: add companion `DesktopFilePicker`
  (`QFileDialog.getOpenFileNames`) sharing the same Qt-thread queued-signal bridge, plus
  `VERSTEHEN_FAKE_FILE_PICKER` for verify and tests.
- `backend/src/verstehen/session/files.py`: `SessionFilesService`:
  - Attach/detach validation (max 64 roots, canonical paths, refuses `SourceAccess.denied()`,
    verifies directory vs. regular file).
  - Lazy single-level directory listing (sorted folders first, skips `.git`, `node_modules`,
    `__pycache__`, `.venv` by default, hides `SourceAccess.denied()` and symlinks escaping attached
    roots).
  - Content streaming/reading strictly confined to attached roots (`O_NOFOLLOW`, `regular_file`,
    `denied()`, size caps: 64 MiB PDF, 2 MiB Markdown/text/code, 16 MiB image, `X-Content-Type-Options: nosniff`).
  - Viewer state save (tabs max 12, body max 64 KiB).
- `backend/src/verstehen/api/session_files.py`, `api/access.py`, `app.py`:
  - `POST /api/files/pick-folder`, `POST /api/files/pick-files`
  - `GET /api/files/sessions/{id}`, `POST /api/files/sessions/{id}/attachments`,
    `DELETE /api/files/sessions/{id}/attachments`
  - `GET /api/files/sessions/{id}/tree`, `GET /api/files/sessions/{id}/content`,
    `PUT /api/files/sessions/{id}/state`
  - Desktop & verification mode gating (`VERSTEHEN_VERIFY_TOKEN` + `verstehen_token` cookie; 404 in
    server and plain browser-only mode, 403 without cookie, 400 on `Code` sessions).
- Tests (`backend/tests/session/`, `backend/tests/shell/`): symlink escape, path traversal,
  sensitive-path denial, detached-file refusal, size-cap refusal, server-mode 404, missing-cookie 403,
  and an offscreen Qt picker smoke marked `slow`.
- Scoped check: `make check AREA='session shell'`.

### 5. Frontend: `Files` right-panel tab, collapsible file tree, tabs, and Markdown / code / image viewers
- `app/src/routes/(lesson)/+layout.svelte`: add desktop-only `Files` tab (for Teaching, Practice,
  Chat; hidden on phone/remote and Code sessions), widen right-panel `maxSize` to 65 on desktop,
  wire `openFile(path, page?)` on panel context.
- `app/src/lib/files/`:
  - `store.svelte.ts` (attachments, lazy directory cache, open tabs, active tab, persisted viewer state
    save/restore, missing/detached file notices).
  - `files-panel.svelte` (collapsible tree drawer, tab bar, clean missing-file / unsupported-binary states).
  - `file-tree.svelte` (folders, single files, attach **+ Folder** / **+ File**, detach button).
  - `markdown-viewer.svelte` (reuses Verstehen's Markdown + KaTeX + Shiki + Pele Mermaid pipeline;
    viewer-only relative image rewriter to `/api/files/sessions/{id}/content?path=...` inside attached
    roots, blocking external `http(s):` images; scroll restore/save).
  - `code-viewer.svelte` (Shiki read-only view for plain text/code files, scroll restore/save).
  - `image-viewer.svelte` (clean inline image view).
- `app/src/lib/components/new-session.svelte`: optional desktop-only attach folder/file controls in
  Teach/Practice/Chat modes passed to `POST /api/sessions`.
- Register `src/lib/files/*.test.ts` in `tools/test_areas.py` (under `session`).
- Vitest tests (store state/tab cap/missing-file handling, tree expansion, relative Markdown image
  rewriting) + `make check AREA='session shell'`.

### 6. Frontend: Embedded PDF.js viewer
- Add `pdfjs-dist` to `app/package.json` and a small asset-copy/dev-serve plugin in
  `app/vite.config.ts` (copying `cmaps/`, `standard_fonts/`, `iccs/`, and `*_nowasm_fallback.js`
  from `node_modules/pdfjs-dist/` into `build/pdfjs/`, omitted from git). Lazy-load
  `pdfjs-dist/legacy/build/pdf.min.mjs` only when `Files` renders a PDF, with static same-origin
  worker `new URL('pdfjs-dist/legacy/build/pdf.worker.min.mjs', import.meta.url).href`,
  `cMapUrl: '/pdfjs/cmaps/'`, `cMapPacked: true`, `standardFontDataUrl: '/pdfjs/standard_fonts/'`,
  `iccUrl: '/pdfjs/iccs/'`, `wasmUrl: '/pdfjs/wasm/'`, and minimal text-layer CSS per the Task 1
  spike.
- `app/src/lib/files/pdf-viewer.svelte`, `pdf-search.ts`, `pdf-outline.svelte`:
  - Continuous lazy-rendered pages via `IntersectionObserver`, aligned selectable text layer.
  - Toolbar: page indicator + jump-to-page input, zoom (`Fit width`, `-`, `+`, `%`), **Ask p. N**
    button, **Invert** toggle (`localStorage`), outline/TOC drawer toggle, and scoped `Ctrl+F` search
    bar (next/prev match, match counter).
  - Restores and persists page + zoom per tab; exposes `jumpToPage(page)` for citation-card jumps.
- Vitest tests (search/jump state, zoom/page clamping, lazy loader) + `make check AREA='session shell'`.

### 7. Frontend: Selection → Ask / Side chat, composer chips, and clickable transcript citation cards
- `app/src/lib/files/file-selection-ask.svelte`: floating selection toolbar on PDF text layer,
  Markdown viewer, and Code/Text viewer with **Ask** (adds `FileReference` to main composer and
  focuses it; disabled while a quiz/practice problem owns the dock) and **Side chat** (opens Side
  chat with quote once a segment exists; works during open quizzes/problems).
- `app/src/lib/components/composer.svelte`, `session-thread.svelte`, `lib/session/controller.svelte.ts`:
  removable pending `FileReference[]` chips above composer (stackable up to 5) sent on normal
  inputs and mid-turn steers.
- `app/src/lib/markdown/learner-message.svelte`: styled citation cards above learner text; clickable
  on desktop to open `Files` + file + page (showing a clean notice if detached or missing on disk),
  read-only on phone/remote.
- Vitest tests (selection toolbar availability, composer chip add/remove/send, citation card desktop
  vs. remote click behavior) + `make check AREA='session sidechat shell'`.

### 8. Verify flows, docs sync, review rounds, and PR into `dev`
- Playwright flows in `app/verify/session/`:
  - `session-files-attach-view` (attach folder + individual file via fake pickers, expand tree, open
    Markdown with relative image and PDF, flip page, switch sessions / reload and verify open tabs
    and PDF page restored).
  - `session-files-select-ask` (select text in PDF/Markdown and use **Ask** + **Ask p. N** + **Side
    chat**, send message with citation card, click citation card on a different tab/page and verify
    jump back; confirm agent `SourceAccess` reads attached file in restricted mode).
  - `session-files-remote-hidden` (remote mode hides **Files** tab, shows read-only citation cards).
- Update `docs/feature-map.md`, area docs (`docs/architecture/{session,teaching,store,frontend-shell,api-and-events}.md`),
  `docs/decisions.md` (remove implemented items, keep Verstehen-only summary), `docs/roadmap.md`,
  `docs/status.md`, and remove `docs/plans/session-files.md` on merge per [workflow](../workflow.md).
- Review rounds per [workflow](../workflow.md); merge `origin/dev`; run full `make check`, full
  `make verify`, `make app` build check (PDF.js worker & cmaps/fonts bundled cleanly); laptop hand
  checks: Wayland native folder/file dialogs, large textbook PDF scrolling/memory, dark invert, text
  selection, and **Ask**.
