# Frontend shell

Owns the app around the lesson: routes and the lesson layout (sidebar, header, right panel), the
settings page, the markdown renderer, the shadcn-svelte components, theming, what the page expects of the Qt shell, and the
Android app (Capacitor) with its remote mode and `/pair`.
Feature UI lives with its area (questions in [teaching](teaching.md), cards in [jobs](jobs.md), …).

LearnHarness spec: behavior from LH, look from T3 Code ([overview](../learnharness/overview.md)).

The Qt window prompts for microphone access for [Live voice](sidechat.md#live-voice).
It also answers on-demand lesson inspection from Side Chat over the private window channel.
Capture requires the requesting window to be active and showing that lesson.
Only audio capture on the active desktop app origin can be approved. The prompt defaults
to No. The lesson shell owns the WebRTC peer for the lifetime of the lesson view.

Session route loads fetch the destination record before the keyed thread changes. The controller
applies the saved record at construction so the transcript, top bar, and Plan can update together.
If preload fails, the thread tries through its usual load path and displays the error inline.
Form dropdowns share the Bits UI Select component, with a ghost trigger for toolbars.

## Code map

`app/`:

| Path | What it holds |
|---|---|
| `src/app.html`, `src/routes/+layout.svelte` | the page shell, theme, and initial saved model catalog. In remote mode the catalog starts after pairing and is reset on return to the pairing screen. |
| `src/lib/layout/side-panel-notices.svelte.ts`, `src/lib/components/side-panel-notices.svelte`, `side-panel-notice.svelte` | the messages for something new in another session's side-panel tab, and the open the learner asked for ([New things in other sessions](#new-things-in-other-sessions)) |
| `src/lib/layout/hiding-edge.svelte.ts`, `compact-mode.svelte.ts`, `src/lib/components/edge-watch.svelte`, `compact-sidebar.svelte`, `top-bar.svelte` | compact mode: one `HidingEdge` per window edge (the top bars, the sidebar), the device-local choice, the edge and frame detection they share, and the lesson layout's 36 px top bar on the desktop tier ([Compact mode and the top bar](#compact-mode-and-the-top-bar)) |
| `src/routes/(lesson)/+layout.svelte` | the lesson shell: sidebar (brand header with collapse trigger beside **Verstehen**, borderless continuous **New session** row whose main click opens the Chat form and whose arrow menu lists `sessionKindChoices` from `new-session-query.ts` (Code only on the desktop), session list, and footer holding the optional live sync badge from `sync-badge.svelte`, sidebar plugin actions, **Knowledge graph**, **Station Practice**, and **Settings**), top bar (collapse trigger when the sidebar is closed or in the drawer tier — phone or tablet — regardless of the desktop sidebar cookie, `session-header` with `RenameSession`, `phase-chip`, and `CoverageRing` on desktop/tablet; `phone-heading` single editable title on phone), for a Code session the page's own controls (`setCodeControls`) join the bar and local desktop Code sessions keep only the `Files`, `Notes` and `Demos` tabs in the right panel (no Plan, Jobs, Side chat, or Activity tabs; a new demo opens a closed panel on `Demos`, or dots that tab and never moves focus; hidden on remote clients and `code_session_not_local` stubs); the resizable full-height right panel (up to 80% wide on desktop, 65% on tablet, with its tabs and panel toggle in the top bar) with Plan, Jobs, Side chat, and desktop Files and Notes, and the desktop/tablet `SettingsDialog` modal host; below 768 px a phone top bar, the right-panel tab screen, and the "Reconnecting…" line (see Layouts and touch) |
| `src/lib/components/session-list.svelte`, `sidebar-folder-row.svelte`, `new-folder-row.svelte`, `sidebar-guides.svelte`, `lib/graph/source-directory.svelte.ts`, `source-drop.svelte.ts` | the sidebar folder tree: sticky lightweight **Search sessions** row that expands on focus/input, **Pinned** shortcuts, **Sessions** header with New folder and filter menu (Waiting for input + session types), one-line rows with nesting guides, folder menu, collapsible **Archived** section, drag and drop, and the shared directory reader |
| `src/lib/session/session-list-model.ts`, `session-kind-filter.svelte.ts` | the list's pure rules (type filter, open folders, search folds, row time) and the shared type-filter state that a successful create clears |
| `src/routes/(lesson)/+page.svelte`, `session/new/`, `session/[id]/`, `graph/`, `stations/` | the new-session screen (`/` and `/session/new`), a lesson (`?problem={entry id}` scrolls to that problem card and rings it), the knowledge graph, Station Practice ([teaching](teaching.md#station-practice)); the sidebar's **Station Practice** button sits under **Knowledge graph**, and like the graph the page has no right panel and its own heading |
| `src/routes/settings/+page.svelte`, `lib/components/settings*.svelte`, `lib/layout/settings-overlay.svelte.ts`, `lib/layout/return-path.svelte.ts` | Settings on desktop/tablet and phone: `Settings` supports `mode="page"` (at `/settings`, section synced with `page.url` query parameters and Back using `returnPath.path` persisted in `sessionStorage`) and `mode="dialog"` (mounted in `SettingsDialog` via `settingsOverlay` with nested-overlay Escape/outside guards so active lesson/graph views and drafts stay mounted). Covers Appearance, Models, Accounts, Lesson, Prompts (owned by [teaching](teaching.md)), Graph, Tools, Plugins, and Sync on desktop/tablet or Connection in remote mode (`settings-sync.svelte` keeps one in-memory attempt through TOFU and SSH-password prompts, loads the three server cards independently, discards stale responses, and warns when the server cannot identify this laptop) |
| `src/routes/pair/+page.svelte` | the pairing form (outside the lesson group): server address, code, device name |
| `src/lib/api/connection.ts` | `ServerConnection`, the storage behind it (Capacitor Preferences on Android, `localStorage` for headless flows), the client mode, and server-address rules |
| `src/routes/lesson-test-harness.svelte`, `session-thread-test-page.svelte` | wrappers for component tests |
| `src/lib/code/`, `lib/components/settings-terminal.svelte` | Code sessions: the page (with its `CoverageRing`), xterm.js panes, tabs and split, the Settings → Terminal section ([terminal](terminal.md)). A remote client lists no Code sessions and, opening one by link, sees *Open on the laptop* instead of the page. |
| `src/lib/files/` | the `Files` tab: `store.svelte.ts` (`SessionFilesController` on the session controller: attachments, lazy directory cache, tabs capped at 12, debounced viewer-state saves, citation jumps, manual refresh of expanded directories in parent-first order), `files-panel.svelte` (omits selection Ask/Side chat and PDF `Ask p. N` when callbacks aren't passed, as in Code sessions), `file-tree.svelte` (own roots, then **From {folder}** groups of inherited roots without detach; the panel refetches on `folder-files-changed`, `graph-changed`, and `sessions-changed`) and `notes-tree.svelte` (**My notes** from `SessionFilesController.collection`, then attached roots, Markdown only) share `folder-row.svelte`, `file-row.svelte` and the recursive `folder-entries.svelte`; Markdown file rows in Files offer **Edit in Notes**, and folder rows offer **New note** and **New folder** in the row menu (ellipsis or context menu), through one `FolderCreation` per tree (an inline name row calling `/api/files/notes/create` or `/api/files/notes/folders`, then refreshing the folder and opening a new note in Notes); `notes.svelte.ts` (`SessionNotesController` on the session controller and one `NoteDraft` per open note: 0.8 s autosave chained one save at a time, conflict state, flush on switch, close, dispose and `pagehide`; `settleOpenNotes` and `reloadOpenNotes` save and reload every live controller around a collection move; `refreshNotesFolders` only re-reads the folder trees after **Use existing folder**, keeping tabs and drafts), `settings-notes.svelte` (**Settings → Notes**), `notes-panel.svelte` (toolbar, conflict and extract banners, tabs) and `note-editor.svelte` (Milkdown Crepe with `preserveSource`, TopBar and AI off, image uploads and `proxyDomURL` through `/api/files/notes/image`, themed through `--crepe-*` and `--pele-*` variables, live Mermaid code-block previews via `markdown/mermaid-render.ts` (saved valid Mermaid and display-math blocks collapse to preview-only with Crepe's Edit toggle shown on hover, focus and touch, and fold again when focus moves elsewhere in the note; new and corrected previews fold once valid on leaving the block, while invalid and ordinary code stays open) plus `/mermaid` slash menu and `mermaid` language picker entry, `insertMath` at the kept cursor: `$…$` in text, the raw command in code and math blocks), `math-picker.svelte` (the **Symbol** / Ctrl+Shift+M combobox with KaTeX previews through `graph/latex-glyph.svelte`) over `math-symbols.ts` (the offline symbol list and ranked search by name, command or alias) and `custom-math-symbols.svelte.ts` (custom symbols from `Settings.math_symbols`, refreshed on `verstehen:settings-changed`), `tree-row-menu.svelte` (the row actions including Copy path) and `copy-path-button.svelte` (the folder attachment dialog), `folder-files-dialog.svelte`, `markdown-viewer.svelte` (viewer-only relative images through `/api/files/sessions/{id}/content`), `code-viewer.svelte` (Shiki), `image-viewer.svelte`, `pdf-viewer.svelte` with `pdf-loader.ts`, `pdf-search.ts`, `pdf-outline.svelte`, `pdf-area.ts` (area geometry and the crop render) with `pdf-area-surface.svelte` (one page's drawing surface) and `pdf-area-actions.svelte` (its bar; see PDF area selection below), and `file-selection-ask.svelte` (finds the file selection for the shared `lib/components/selection-toolbar.svelte`, whose **Ask** and **Side chat** buttons also serve lesson text). PDF.js is the **legacy build** (QtWebEngine 140 lacks `Map.prototype.getOrInsertComputed`), loaded lazily from the same origin. Each open PDF owns a worker destroyed on close/abort, loads by URL with HTTP ranges and streaming, estimates page dimensions from page 1, and updates them lazily, applying the reading place again unless the view was scrolled since. The viewer keeps the reading place as a page and a fraction down it, so a zoom or width change keeps the same spot; while hidden (another tab, a closed panel) it does not rescale or record anything, and the place within the page lives in `SessionFilesController` while the app runs (only the page is saved to disk). Rendering keeps a two-page buffer and unloads beyond three pages, caps pixel density at 2×, clears canvas backing stores, and cleans PDF.js pages on unload. A scale change stretches the drawn canvases and text layers with CSS `scale` (it adds to a rotated layer's `transform`) and draws them again, at once for zoom and 150 ms after the last resize frame in fit width; pages out of view are dropped instead. Text layers are built detached, because PDF.js measures each span and in the live page every measurement restyles it, and while the learner scrolls they wait for a 150 ms pause unless text is selected in the PDF or the pointer is pressed in the viewer. The `pdfjsAssets` plugin in `vite.config.ts` serves and emits cmaps, standard fonts, ICC profiles, and the no-wasm decoders at `/pdfjs/`, so it works offline under the unchanged `DESKTOP_CSP`. |
| `src/lib/markdown/` | LH's unified/remark stack parses and sanitizes Streamdown-style blocks of assistant Markdown. Supports math, Shiki code, and Mermaid diagrams rendered by Pele. Shiki runs its JavaScript regex engine (`shiki.ts`, also used by the Files code viewer): `DESKTOP_CSP` refuses WebAssembly. Learner text stays plain. |
| `src/lib/components/ui/` | shadcn-svelte components, generated with its CLI (excluded from the comment check) |
| `src/lib/components/reasoning.svelte` | the thinking row |
| `src/lib/api/client.ts` (`openExternal`, `onLinkRefused`) | opening an external link with `window.open`, and the `verstehen:link-refused` window event the desktop shell raises when it declines one |
| `backend/src/verstehen/desktop/`, `local/` | the Qt shell that hosts this page on the desktop (window, starting outline, failure pages, link rules, downloads, DevTools) and the backend it shares with external agents ([Desktop processes](#desktop-processes)) |
| `capacitor.config.ts`, `android/` | the Capacitor Android project around the static build (`webDir: build`, `androidScheme: 'http'`, app id `local.verstehen.app`): manifest, backup rules, and `CleartextGuard` / `GuardedWebViewClient` in `android/app/src/main/java/local/verstehen/app/`; generated parts (copied web assets, builds) are git-ignored |

`obsidian-markdown.ts` configures Crepe so saved notes stay readable in Obsidian (no escapes in
wikilinks, embeds, callouts or tags, no `<br />` lines, no default image ratio) and decorates
callouts as boxes. `empty-lines.ts`
says where `<br />` stays: empty list items and gaps between numbered lists. `repair-note.ts` parses older notes when `NoteDraft` loads them, fixes
them outside code and properties, keeps the `<br />` lines if removing them would change the note's
structure, then saves; it is
separate so the session controller does not load the editor.

Crepe reports edits synchronously so switching tabs or extracting immediately includes the
last keystroke. Session navigation and the native window close handler wait for outstanding
note writes. On a conflict or save failure the app stays open and shows the affected note.

The laptop's Settings → Sync shows mapped roots and opens the server folder browser. The
phone's Settings → Connection shows the same mappings read-only. Jobs uses the shared result
cards in a preview dialog and displays source selection only when restart needs a replacement.

## How it works

- **Sync settings:** Disconnect invalidates in-flight install polls. A terminal `oauth_cancelled`
  response ends browser sign-in and re-enables account actions; transient poll errors still retry.
- **SvelteKit SPA** with `adapter-static`; no server rendering. Svelte 5 runes only; shared state in
  `.svelte.ts` modules; `$effect` only for real side effects.
- **Look:** sleek and minimal, modeled on T3 Code. Tailwind v4, shadcn-svelte on bits-ui,
  tailwind-variants, `@lucide/svelte`. Dark by default; Dark / Light / System through mode-watcher,
  saved in localStorage and applied before first paint.
- Mermaid fences lazy-load Pele. Its SVGs are cached by source and receive
  unique fragment IDs. Diagram colors follow the app theme through CSS. Pele renders with links and
  images disabled. KaTeX supplies measured MathML for `$$...$$` in supported diagram labels.
  `rehype-katex` is pinned to the app's KaTeX by an npm override: its markup and our stylesheet must
  come from the same version, or exponents and indices lose their smaller size.
  The Svelte block owns source copy, expansion, and error recovery.
- **New sessions:** `/session/new` is the teaching screen, `/session/new?mode=practice` the
  practice one, and `/session/new?mode=chat` the general chat one; the `Teach | Practice | Chat`
  toggle navigates between them without remounting, so the draft and picked nodes stay (`NodePicker`
  hides in `chat` mode). The sidebar's type filter (`sessionKindFilter`) is a set of kinds saved in
  `localStorage` as a JSON list (an older single kind or `all` still reads); empty shows every kind.
  Every create path (`new-session.svelte`, the chat launch card, Station Practice) calls
  `sessionKindFilter.created(kind)` after the server accepts the session, which clears a selection
  that would hide it.
- **Sidebar refresh:** session notifications update the list and its pending practice indicators.
  Sync-status notifications refresh the badge and Settings → Sync.
- **Sidebar folders:** `session-list.svelte` draws `flattenSessionTree(buildSessionTree(...))`
  (`graph/source-organization.ts`) over the shared source organization, read by
  `SourceDirectoryReader` (`graph/source-directory.svelte.ts`) on mount and on `graph-changed` and
  `sessions-changed` window events (the notification bridge also fires both after a reconnect).
  Writes are queued operations (`/api/graph/sources`) that each end in a fresh read, never the POST
  snapshot; a failed read keeps the last directory, and with none the list is flat and offers no
  folder controls. Folder rows (`sidebar-folder-row.svelte`) only open or close on click; the open
  set is saved in `localStorage` (`verstehen-sidebar-open-folders`). The ellipsis, right-click or long press opens
  Rename, New subfolder, **Files…** (hidden on remote clients: `folder-files-dialog.svelte` lists, attaches, and detaches the folder's roots, then fires `verstehen:folder-files-changed`), **Instructions…** (on every client: `folder-instructions-dialog.svelte` edits the folder's Markdown instructions, at most 10,000 characters, and saves them with `set-folder-instructions`; blank clears), **New session here** (a submenu of the creatable kinds), and **Delete** (always enabled once the directory loads): completely empty folders delete
  immediately via `DELETE /api/graph/sources/folders/{id}?mode=preserve-graph`, while any folder
  with sessions, subfolders, imported notes, a syllabus, folder instructions, or attached files opens
  `delete-folder-dialog.svelte` showing the reviewed scope (`folderDeletionScope`) and graph-traces
  choice when sessions are present. On confirm, the server verifies the scope (`409
  folder_scope_changed` if stale), deletes subtree sessions and folders (cleaning up `folder_files`
  and `folder_syllabi`), and moves any imported notes inside up to the deleted folder's parent. Drag payload and drop
  rules are Chains' (`SourceDrop`, shared with the chains table); `layout.coarse` turns `draggable`
  off on touch-primary layouts and `SourceDragRow` cancels touch-origin drags on hybrid devices.
- **Session menu and folder starts:** a session's context menu has **Move to folder** (a submenu of
  `folderChoices`: No folder, then the tree indented; the current parent is disabled), which sends
  the same `move` operation as a drop, so touch can move sessions too. A row's **⋯** button (shown on
  hover, keyboard focus and touch) opens the same context
  menu under itself. **New session here** items open `/session/new?folder=<id>` (`newSessionQuery`); `new-session.svelte`
  sends it as `folder_id` on `POST /api/sessions` ([session](session.md#how-it-works)).
- **Transcript width:** Settings → Appearance → **Transcript width** is a slider from 46 to 120 rem
  in 2 rem steps, with **Full** (no cap) as the default. `TranscriptWidth`
  (`layout/transcript-width.svelte.ts`) keeps it per device in `localStorage`
  (`verstehen-transcript-width`) and sets `--verstehen-transcript-max` on `<html>`; a script in
  `app.html` sets it before first paint. The lesson thread's header and transcript cap their column
  with it (`layout.css`); as in LearnHarness, the composer, practice dock, and new-session screen keep
  their fixed `max-w-3xl`. The question dock and stats bar follow `--verstehen-dock-max` when an
  open question widens (see Adapt question layout below). A missing or invalid stored value means Full.
- **Settings controls.** The page and dialog share section buttons in `settings.svelte`. The
  phone list has its own back navigation. `SettingsSwitch` shares the standard appearance and
  forwards each setting's accessible name, state and change handler. File access uses the same switch. Workspace, Tutor and System group the section buttons.
- **Adapt question layout:** Settings → Appearance → **Adapt question layout** (after Transcript width)
  is a switch, on by default. `AdaptiveQuestionLayout` (`layout/adaptive-question-layout.svelte.ts`)
  keeps it per device in `localStorage` (`verstehen-adaptive-question-layout`, `off` when disabled).
  Off keeps question cards at the default width, stacked; the layout itself is in
  [teaching](teaching.md#how-it-works).
- **File refresh:** a refreshed parent listing determines which expanded children still exist.
  A collapsed parent hides its descendants. A failed listing leaves their expansion intact so
  an inaccessible folder does not look like a deletion.
- **Scroll to bottom:** the thread's `<Scroller.Button>` is always mounted (also while a turn or a
  question is pending) and shows only while scrolled away from the end; the turn minimap rail is
  documented in [session](session.md#turn-minimap). On phones the practice thread places the
  button on the right, and recap action rows leave space for it as they scroll past.
- **Floating bottom block:** as in LearnHarness, the error line, the composer or the question and
  practice dock (and their folded bars), and the stats bar sit in one overlay over the bottom of the
  transcript (`session-thread.svelte`), on an opaque background with a thin divider above it. The overlay's height
  (`bind:clientHeight`) becomes the transcript's bottom padding (`--dock-reserve`); while one
  question or problem owns the dock the reserve only grows, so folding and unfolding (at 96 and
  16 px from the end, or through the card's Collapse button) are visual only and never change the
  scroll area's height. A manually folded dock stays folded across scrolling until reopened from its
  bar, a downward wheel at the bottom, or a new question or problem. The scroll-to-bottom button
  follows the live overlay height. A wheel over the overlay scrolls the transcript unless something
  inside it can scroll (`session/dock-wheel.ts`).
- **Stats bar:** `stats-bar.svelte` sits under the composer or dock on `/session/{id}` once stats
  load (`Context 41k / 200k · CLI`, `Session stats` before a completed reply, absent on `/` or `/session/new`):
  Unpriced turns have no plan label in the summary and show `—` in the details. Its popover is Session stats (see [session](session.md#session-stats)); outside
  press or Esc closes it. On touch the button is 44 px tall and the popover stays inside the screen.
- **Sidebar search:** the field holding the type filter (also on the phone drawer) scores titles with
  `fuzzyScore` through `buildSessionTree`: the kind filter narrows first, folders lead, each level
  ranks by score with activity breaking ties, and folders without matches hide. While a query is
  set every folder shows open; a folder closed then is remembered only for that exact query
  (`SearchFolds` in `session-list-model.ts`), never in the saved open set. The field owns the
  walk: Up and Down cycle the visible session rows (wrapping, highlighted, scrolled into view),
  Enter opens the walked row or the first match, and Enter or Esc blurs the field and keeps the
  query. A query change or a click on a row clears the walk. Ctrl or Cmd+Shift+F opens a
  collapsed sidebar, floats the compact one in, or opens the closed drawer and focuses the field once it mounts (the listener is
  `sidebar-behavior.svelte` in the lesson layout), unless a dialog, popover, or menu is open; a new
  subfolder made during a search changes only the search state, never the saved open set.
- **Layout state:** the sidebar collapses with Ctrl+B (in compact mode, floats in and out instead; see [Compact mode](#compact-mode-and-the-top-bar)) and remembers its state; it opens and closes
  at once with no slide, so a PDF or terminal beside it resizes once, not on every frame; the right panel
  starts closed; toggling it remembers its visibility, and it remembers its width (desktop default 34%,
  20–80%, tablet default 45%, 35–65%). Opening it from code (a new plan, a plan block, Ctrl+J) changes only the live state.
  The panel is hidden on new sessions, the graph, Station Practice and plugin pages.
- **Markdown streaming:** `StreamBuffer` reveals streamed text in whole words about 30 times a
  second (starting at the current text on mount, keeping the shared prefix when the text is
  rewritten, snapping when the stream ends or reduced motion is set); `BlockSplitter` re-lexes only
  from the last non-blank block; finished blocks keep their cached HAST (`LruCache`) and DOM while
  the tail changes. Settled text reuses memoized math, tool-content, and block parses (`memoized`).
- **Lazy views:** the Files and Notes panels and the Code page are imported on first use through
  `layout/lazy-view.svelte`, which shows nothing while loading and renders a loaded view at once on
  later mounts. A failed import shows an error with **Reload**, never an in-place retry: Qt
  WebEngine remembers a failed module import for the life of the page.
- **Idle memory cleanup:** the desktop shell starts Chromium with `--expose-gc`, and
  `scheduleCleanup` (`layout/idle-cleanup.ts`) runs a last-resort collection 5 s after the last
  navigation, finished turn or side answer, opened, closed or switched panel tab, closed PDF,
  hidden window (`visibilitychange`), or disposed Code terminal (`live-terminals.svelte.ts`),
  which returns freed memory to the system. V8 does not do this soon enough by itself: without
  the collection the heap grows with every lesson opened. The collection blocks the page, so it
  waits until the learner's wheel, pointer, touch, and key input and any streaming reply have
  paused for 5 s, and no longer than a minute. Scroll events don't count: following a reply fires
  them. Each module-level Markdown cache registers once through `LruCache`.
  Every cleanup clears the streaming and settled Markdown HAST (the settled cache holds 64 trees).
  Hiding the window also requests eviction of Shiki tokens, memoized block/math/tool-content parses,
  and Mermaid SVGs before collection. A later quiet cleanup request preserves pending eviction;
  navigation and finished turns keep those, and visible text keeps its DOM, so only a remount
  reparses. Cache callbacks run even in browsers without exposed GC. An open
  code fence keeps its last Shiki colors under the newly typed text, and a Mermaid block keeps its
  last valid diagram until it settles (then shows any error).
- **Qt shell:** the page is a same-origin SPA that FastAPI serves in desktop mode, so the client
  uses relative URLs with no connection lookup, no token header, and no CORS. The shell
  (`desktop/shell.py`) owns the first and last screens: the window is visible at once with a quiet
  "Starting Verstehen…" native Qt overlay. A start that fails or takes over 30 s shows a
  "couldn't start" page with the reason and log path (`desktop/pages.py`). The listener listens as soon as it
  is bound, so two instances starting together get different ports (requests queue until the app
  is ready). The app loads once
  the server says it is listening; the overlay resizes with the view and is deleted when that load
  finishes (immediately on startup failure). The page background stays dark during loading. Normal startup never loads
  an HTML `data:` page. Chromium disables the Back-Forward Cache and enforces a renderer process
  limit of one (replacing any user-supplied renderer limit), preserving other existing flags
  alongside exposed page GC. The token is set as an
  HttpOnly, SameSite=Strict cookie in the window's cookie store, so the page never sees the token.
  The app's CSP is sent by FastAPI ([API and events](api-and-events.md#access)). `SinglePageFiles`
  sends `Cache-Control: no-cache` on `index.html` and non-immutable files so upgrades never serve a stale build from the persistent
  HTTP cache, while `_app/immutable/*` keeps `public, max-age=31536000, immutable`. The persistent
  web profile lives under `<data dir>/webengine` and `webengine-cache`, with an 8 MiB HTTP cache.
  The native PDF viewer, browser plugins and DNS prefetch are disabled (the app uses PDF.js).
  Chromium background networking, component updates, extensions and sync are disabled.
  Before QApplication, Linux defaults `MALLOC_ARENA_MAX=4`, `MALLOC_TRIM_THRESHOLD_=131072` and
  `MALLOC_MMAP_THRESHOLD_=16384` (allocations over 16 KiB return to the system when freed) are applied both to the desktop process via glibc `mallopt`
  and to child processes via the environment, preserving user overrides. The page may write to
  the clipboard (`JavascriptCanAccessClipboard`, for the Copy buttons) but not read it; without
  that attribute `navigator.clipboard.writeText` never settles in QtWebEngine.
- **Closing and a dead page:** closing the window (also on SIGINT or SIGTERM) first polls the
  page's `window.saveNotesForClose()` until it answers `ready`; `blocked` (a note conflict) keeps
  the window open. Without a renderer process the window closes at once, and a renderer that dies
  during the wait ends it. A page that gives no answer for 15 s (`NOTES_SILENCE_SECONDS`, restarted
  by every answer, so a long save is never cut off) is closed anyway, losing edits it had not sent.
  A page that keeps answering `saving` is waited for. When the renderer dies, the window shows "The
  page stopped working" with a **Reload** link to the same URL (`stopped_page`); the server keeps
  running. A backend that dies is covered in [Desktop processes](#desktop-processes).
- **Links and windows:** the window stays on the app's origin. `acceptNavigationRequest` and
  `newWindowRequested` open exactly the ChatGPT sign-in URLs (`auth.openai.com`), the Claude
  Code setup page and one private plugin page shape, `http://127.0.0.2:<port>/n/<64 hex>/` (no
  credentials, query or other path), in the system browser (`desktop/links.py`); every other
  navigation is refused.
  The client opens links with `window.open`, which cannot report a refusal, so the shell runs a
  script that dispatches `verstehen:link-refused` with the URL; Settings → Tools listens and
  shows "Verstehen can't open <url>. Open it in your browser." Files dropped on the window do not
  navigate. A download opens a save dialog starting in the Downloads folder; cancelling cancels
  the download.
- **Wheel distance:** the shell sets 6 lines per wheel notch, so a notch scrolls 120 px as in
  Chromium; Qt's default of 3 lines gives 60 px.
- **DevTools and icon:** `VERSTEHEN_DEVTOOLS=1` binds F12 without creating DevTools up front.
  Pressing F12 lazily creates and attaches the DevTools window; closing that window detaches and
  destroys it so its renderer exits, and pressing F12 opens a fresh one. Any open DevTools window
  closes with the app. The window icon comes from the package icons (`VERSTEHEN_ICONS_DIR`, else
  `packaging/icons`).
- **Off-screen rows:** each transcript row is a `content-visibility: auto` placeholder
  (`message-scroller-item.svelte`, intrinsic size 10 rem) so a long lesson mounts fast; LearnHarness
  renders every row ([decisions](../decisions.md)). Chromium anchors the scroll position as
  placeholders take their real height. Once every row has content, `measureRows`
  (`measure-rows.ts`) draws unmeasured off-screen rows nearest the viewport first, bottom-up
  on a bottom-pinned opening. It skips visible and eager rows, pauses during learner scrolling,
  and draws at least one row per idle batch with a 7 ms budget. Rows return to automatic
  visibility after two animation frames so Chromium remembers their real height.
  Demo cards still grow when first seen, because they fill in their content only on screen. The
  newest 12 entries (`DeferredRow` `eager`) skip the placeholder, so the view opens pinned at the
  bottom without a frame where their real heights push it away. They still remember their height,
  so a long reply does not collapse and move the view when newer entries push it out of the 12.
- **No hover rule may end at a placeholder:** Chromium then restyles the whole block under the
  pointer on every hover change, so scrolling past a message full of math froze (about 10 000
  elements each time). Change a CSS variable on hover and let `::placeholder` read it
  (`session-list.svelte`; a test scans the stylesheet).
- **Late content holds its space:** while an image loads, `image-placeholder.svelte` takes the
  image's size (the image card's stored size, or the figure SVG's own size), and a diagram whose
  renderer is already loaded draws in its first frame, so nothing pushes the text when it arrives.
- **Newest rows first:** each shown entry sits in a `DeferredRow`, and `TranscriptFill`
  (`lib/session/transcript-fill.svelte.ts`) decides which have content. The last 12 entries at
  opening and everything appended since mount filled; older ones are 10rem placeholders, filled
  those nearest the view first, `FILL_BUDGET_MS` worth (at least one) per painted frame, pausing
  while the learner scrolls. Scrolling never mounts or empties a row. Filling and idle drawing
  share a scroll guard that holds the reading row or pins the viewport to the bottom before paint.
  Native anchoring is off during each correction, and the resulting scroll events leave the
  learner's scroll pause alone. A dock reserve change during background layout pins the transcript
  if it was already at the bottom. Smooth jumps from the minimap and **Scroll to bottom** pause
  background work on click and refresh the pause as the viewport moves. Live reply following
  still runs during a turn. Idle drawing and memory cleanup run after filling. Rows older than those
  first 12 are `aria-live="off"`, so a screen reader hears new replies as the history fills in.
- **Older messages** (experiment): `session-thread.svelte` shows the entries from `shownStart`
  (`lib/session/transcript-window.ts`) on: the newest `OPEN_ROWS`, back to the start of that
  exchange (a typed message, an answered question or a practice action), and further for a pending
  question, active or linked problem, or undecided proposal. The start only moves earlier, so
  appending never removes a row and nothing mounts or unmounts on scroll. Both counts are of
  drawn rows (`hasRow`, built from what the template branches on), so a tool-only reply is not one.
  **Load previous
  messages** adds `LOAD_ROWS` rows as placeholders, fills and draws (`drawRows`) about a screenful
  nearest the view, and leaves the rest to the filling above. A minimap tick or plan step older
  than the start loads back to it first; one into a placeholder fills a screenful at the target and
  scrolls instantly. The request, plan, summaries, coverage and minimap keep the whole history.
- **Settings → Tools on the desktop:** the Demo browser section is hidden when `/api/health` says
  `desktop: true`, because the desktop checks demos in its own engine ([jobs](jobs.md)).
- **Settings → Models:** the slot pickers, then a refresh button with a status line (updated, which
  accounts could not be reached, or the request failure); see [providers](providers.md).

## Desktop processes

`python -m verstehen.desktop`, `verstehen desktop` and the packaged app open the **window process**.
It attaches to the **backend process** of its data directory, and starts one if none is running
(`local/`, POSIX only). External agents on this machine use the same backend. `--server` and
browser-only runs are unrelated and have neither.

| | Window process | Backend process |
|---|---|---|
| Entry | `launch.launch_desktop`, then `shell.run_desktop` | `local.server.main`: `-P -m verstehen.local.server`, or the packaged app run with `--local-backend` |
| Owns | the window and web profile, native dialogs, demo checks | the listener and tokens, the app (`create_app`), the database, turns, jobs, terminals, the tray icon |
| Never loads | the app, uvicorn, the store (`cli.py` imports them only for the modes that need them) | Qt |
| Log | `logs/desktop.log` | `logs/verstehen.log` (crash output in `logs/backend-stderr.log`) |

- **Start order** (`desktop/launch.py`, no Qt). The window process writes its log, sets its heap
  limits and Chromium flags (the backend inherits both), and begins `BackendLink` on a thread, so the
  backend loads while Qt does. `DesktopShell` then shows the window with the outline and paints it,
  and only then creates the web profile, which starts the web engine. A window closed during that
  first frame detaches and exits without starting the engine. The link gets its `NativeHost` last
  (`serve`). A request runs only once the host is there and its connection is the one chosen;
  until then it is queued, never blocking the connection's reader, and dropped on a cancel, when
  its connection ends, or when another one (an upgrade's new backend) is chosen. The first `connect` only reports the
  early attempt: a backend that failed, or died since, is not replaced there, and any loss before
  the first page load shows the failure panel. A SIGINT or SIGTERM before the window handles them
  exits with code 0.
- **QtWebEngine renderers.** The app on `127.0.0.1` and its sandboxed HTML `srcdoc` demos share
  the main renderer. Marimo frames on `127.0.0.2` share one separate renderer across notebook
  ports. Moving a frame with `moveBefore` preserves its JavaScript state and messaging channel.
  The Linux offscreen probe checks renderer PIDs through loading, moving and removing the frames.
- **The window** is a plain widget (`ShellView`) with the `QWebEngineView` as its child under the
  outline. A window that shows before the web view exists must already composite on the GPU, or Qt
  destroys and recreates it when the view arrives, so `run_desktop` sets `QT_WIDGETS_RHI=1` with
  `putenv`, and drops it once the first frame is painted, so neither the backend, its terminals
  nor programs opened from the window get it. A value the user set is left alone.
- **Starting outline** (`desktop/outline.py`): the New session page's sidebar, top bar and message
  box as grey shapes with the `layout.css` colors, drawn natively. Its numbers mirror the Svelte
  layout: the sidebar from 1280 px, a 36 px bar there and 48 px below. A shimmer repaints only the
  shapes, 15 times a second, while shown, and not when the system asks for reduced motion. Its
  accessible name is "Starting Verstehen…". It goes when the page has painted an element with
  `data-app-frame` (the lesson layout's `main`, the settings page), 3 s after the load finished if
  none appears, 30 s after the load began if it never finishes, and at once on a failed load.
- **Theme.** Qt cannot read the page's `localStorage` before it loads, so the window saves
  `mode-watcher-mode` (`dark`, `light` or `system`) to `<data dir>/window-theme` when the app's frame
  appears and when the window closes; the next outline and the page's background use it. Dark if
  none is saved.
- **Backend imports** are loaded with the garbage collector off (`local.server.load_app`), which
  saves about 0.17 s of the start and about 2.5 MB more idle memory.
- **One per data directory.** The backend holds an exclusive `flock` on `<data dir>/backend.lock`
  until it exits, and writes its pid, control socket and port there (`local/endpoint.py`). Callers
  that race each start one; the losers exit with code 3 and everyone connects to the winner. It
  runs in its own session with no standard streams of its starter, and its working directory is the
  data directory, so it outlives whoever started it.
- **The control socket** is a Unix socket in a `0700` directory (`$XDG_RUNTIME_DIR/verstehen`, else
  `/tmp/verstehen-<uid>`); a directory that is a link or open to others is refused. Messages are JSON
  lines (`messages.py`). A connection says `hello` and gets `welcome` (port, token, build) once the
  app listens, or `start-failed`. No token is in argv, the environment, a file or a log.
- **Two tokens per backend run.** A window gets the window token (the cookie, everything). A client
  gets the client token, accepted only as `Authorization: Bearer` on `/api/code/external/…` and
  `/api/health`.
- **External clients** call `verstehen.local.client.connect_backend()`: it starts the backend if
  needed and returns `BackendConnection(base_url, token, pid)`, or raises `BackendUnavailable` (a
  `RuntimeError`). It blocks, so async code runs it in a thread. A restart changes the port and the
  token: after a refused connection or a 401 or 403, reconnect once. It never loads the app or Qt.
- **A window stays connected.** The backend asks it for `demo-run`, `pick-folder`, `pick-files` and
  the note dialogs (`window_link.py`); the window answers on a loop thread of its own
  (`native_host.py`), and cancelling either side cancels the other. With several windows, a
  request's `verstehen_window` cookie picks the window that made it, else the newest is asked. With
  none, a demo check fails and says no window is open. A window attaching makes the backend retry the Code
  demos that are waiting for a check (`Windows.on_attach`).
- **Environment.** A backend inherits its starter's environment without the markers of a Claude
  Code session. The first window to attach replaces it with its own, so terminals and provider CLIs
  see what they did when the window started its own server.
- **Port.** The backend prefers port 28420 (`VERSTEHEN_DESKTOP_PORT`), then the port the last one
  used, then any free one, so the page's address, and with it its `localStorage`, survives a restart.
- **Backend death.** The window stays and shows **The server stopped** with **Reload**, which starts
  or attaches to a backend and returns to the same page. It also reloads by itself once another
  client has started a healthy backend; it never starts one unasked. A failed start says why.
- **Closing the window** (after notes are saved) only detaches, so the window process and its memory
  are gone. When the last window detaches, or is killed, the backend closes every terminal. Turns
  and jobs carry on.
- **Idle shutdown.** The backend exits after 1 minute (`VERSTEHEN_IDLE_MINUTES`) with no window, no
  request in flight (an open demo link is one) and no unfinished turn, compaction, job, extraction,
  side chat, note edit, title, syllabus refresh or server install (`app.state.unfinished` in
  `app.py`, which names each one). Any request or new client restarts the clock. A new kind of
  background work must join that list.
- **Upgrades.** A caller asks a backend from another build (`build_id`) with no other window to
  stop, and starts a new one. The backend refuses while a request or background work is
  unfinished, and the caller then uses it as it is. A kept backend is replaced the same way.

### Keep running, the tray and quitting

Linux desktop only (`local/background.py`); the switch is **Settings → Appearance**, and its value
(`keep_running` in the settings table) stays on this device. `/api/background` answers
`available: false` everywhere else, and the switch is hidden.

- **Kept.** While the switch is on, the idle countdown does not run. Turning it off starts a fresh
  minute. The backend reads the switch when it starts, so a backend started by an agent is kept too.
- **Tray** (`local/tray.py`): a StatusNotifierItem with a `com.canonical.dbusmenu` menu, spoken with
  `dbus-fast` on the backend's event loop, with an icon name and pixels. `dbus-fast` is imported only
  when the switch is on. It registers with each `org.kde.StatusNotifierWatcher` that appears, so a
  restarted bar gets the icon back. With no watcher or no session bus nothing fails: Settings says
  no tray was found and offers **Quit Verstehen completely**. A window that attaches retries.
- **Menu.** **Open Verstehen** (also the left click) and **Quit Verstehen**. While work is
  unfinished: a line naming it, **Quit when finished** and **Quit now**; while waiting, **Don't
  quit**. The menu is rebuilt when the bar asks for it and when a quit changes, never by polling.
- **Opening** (`local/window_launcher.py`). An open window is asked to come forward (`raise-window`,
  with the bar's activation token); otherwise `verstehen desktop` starts as a clean process with the
  last window's environment. A second click within 30 s of a start that has not attached yet does
  nothing. With no display, the compositor's socket in `XDG_RUNTIME_DIR` is used, else a
  notification says the window cannot be opened.
- **Quitting** (`local/quitting.py`). Every window is asked to close (`close-window`) and saves its
  notes as for a normal close; one whose note cannot be saved stays, comes forward, and the quit is
  given up, even a forced one. If a window never answers within 60 s, a forced quit stops the backend anyway (an unresponsive window process is left alone). Opening a window calls off a waiting quit.
- **Outside the app.** The desktop entry's **Quit Verstehen** action runs `verstehen quit --notify`
  (`verstehen quit [--force]`). It refuses while work is unfinished unless forced, and never starts
  a backend. Quitting does not disable anything: the next external client starts a backend again.
- **Releasing memory** (`local/release.py`). 60 s after the last window, once no request or work is
  left, the backend stops the idle `codex app-server` (about 97 MB) and `agy` processes, shrinks
  SQLite and trims the heap (`app.state.release_idle_memory`). Both processes start again by
  themselves. This happens with the switch on or off.

## Workspace controls

- The sidebar session menu has **Pin** and **Unpin**. `session-list-model.ts` stores ordered
  ids in `verstehen-sidebar-pinned-sessions` on this device. Shortcuts refer to existing rows,
  retain their parent for Move, and have separate keyboard and rename identities. A title search
  hides shortcuts. Kind filters apply to both lists. Sessions and folders use `row-menu.ts`
  to open the existing context menu from a keyboard-accessible button.
- **Archive** sets `session.archived` via `PATCH /api/sessions/{id}` and syncs across devices
  with the session row (while pins stay device-local). Archived sessions appear in one collapsed
  section after the active tree. Search opens matching archived results, type filters apply, and
  keyboard navigation includes expanded results. Archive changes only visibility. Folder placements,
  linked sources, local pins, drafts, foreground work and waiting questions stay intact.
  **Restore to sidebar** clears `archived`. Deleting a session locally clears its pin preference.
- The start screen joins the mode switch, explanation, graph picks and composer. The session
  header offers direct entry to available tools when wide enough, with a separate panel toggle.
  Opening from the header focuses the active tab and closing restores the originating control.
  Shift+Tab cycles thinking levels when typing in the lesson composer or dock editor.
  The panel's tabs collapse to named icons at narrow widths. The Activity placeholder is gone.
- **Move to main:** on desktop and tablet, the right panel header has a **Move to main** button
  next to the panel toggle that moves the active right-panel tab (Files, Notes, Side chat, Plan,
  or Jobs) into the main pane and switches the right panel to a companion tab (swapping if another
  tool was already in main), so two tools such as Files + Notes or Files + Side chat can sit
  side-by-side without overlap or duplicate mounts. The underlying Lesson, Syllabus, or Code view
  stays mounted (`hidden` and `inert`) to keep scroll position, drafts, and live streams; a
  **← Lesson** (or **← Syllabus** / **← Code**) button in the main header returns to it, and
  navigating to another route, clicking a Plan node, or pressing `Ctrl+J` while Side chat is in
  main also returns. Closing the right panel leaves the moved tool full-width in the main pane.
- Files and Notes share `document-tabs.svelte`, with active tab reveal, full path on hover
  and separate close buttons. At widths below 560 px a temporary tree sits above the document.
  The controller keeps that tree open across panel switches until a document is selected.
  The selected tab takes focus when its tree row disappears. **My notes** opens on first
  visit and respects later collapses. Creating a note from the native dialog refreshes its
  cached parent folder and leaves collapsed folders closed. Wide panels keep the tree alongside and retain their own
  visibility setting. Files offers **Attach file** and **Attach folder** when empty, then an
  **Attach** menu. Markdown has **Edit in Notes** in the toolbar and the row menu.
- PDF page entry, outline when available, search and Ask (when allowed) stay on the reader.
  The percentage opens zoom controls, reset to 100%, fit width and invert. Under 520 px the
  outline stacks above the pages. A small image keeps room for its caption and a single-line
  path with the full path available on hover.

## Compact mode and the top bar

**Compact mode** (Settings → Appearance, off by default, per device, desktop tier with a fine
pointer only) takes the left sidebar and the top bars out of the layout and floats each in from its
own window edge, so the content takes the whole window. Phones, tablets and touch keep the drawer and
the 48 px bar. `compactMode` (`layout/compact-mode.svelte.ts`) holds `on` (`verstehen-top-bar-auto-hide`
in `localStorage`, the key from when it only hid the top bar, so a device that chose that starts in
compact mode), `slim` (desktop tier with a fine pointer: the 36 px bar and the Settings switch) and
`active` (`slim` and `on`). It owns two `HidingEdge`s (`layout/hiding-edge.svelte.ts`), `top` and
`left`, that reveal and hide independently; `set` hides both at once. The `sidebar_state` cookie and
`sidebarOpen` are never touched by compact mode, so turning it off brings the sidebar back open or
closed as it was.

**One edge.** A `HidingEdge` holds `revealed` and the rules both sides share. A pointer key (the
edge, a region, a frame strip, a drag) reveals after 150 ms, and the last key leaving hides after
250 ms, so moving between regions does not flicker. Keyboard focus entering a region reveals it at
once (mouse or script focus does not) and holds it. A region also stays open while a menu it opened
is open (`aria-haspopup` with `aria-expanded`); a `MutationObserver` re-checks when one closes. The
top edge adds a field being edited and an alert in the bars; the left edge adds any open dialog,
menu or popover (`hasOpenOverlay`), so a context menu in the session list and a dialog it launched
(delete confirmation, folder instructions) hold the sidebar, and a drag in it (`dragstart` to
`dragend`, or the next pointer move). `open()` keeps a region revealed until `release()` or `dismiss()`;
any change of the edge's pointer keys also ends it.

**Edge detection** is `EdgeWatch` (`components/edge-watch.svelte`), one per edge region (each
`TopBar` and the sidebar). The pointer within 3 px of the window's top, or of its left edge, is found
from `pointermove` coordinates in the capture phase, so the content under it still gets every event,
and never while a button is held. **The top-left corner belongs to the top edge**: the top row of
the window is the top edge's (over a bar's column), and the left edge starts below it. The top edge
also ignores a pointer over the floating sidebar, so the sidebar never opens the bars beneath it.
Each `TopBar` releases its pointer keys when it unmounts (closing the right panel with the pointer on
its bar). A frame under the pointer gets the moves instead of the page: on `pointerover` of an
`<iframe>` whose top (left) reaches the window's edge, a fixed `EDGE_PX` strip is shown over its edge
(`top-bar-frame-edge`, `sidebar-frame-edge`) and reveals; with no such frame nothing is intercepted.
The hovered frame is remembered wherever it starts and measured again (a layout read, never on an
ordinary pointer move) when any pane scrolls (capture on `document`) or it or its parent resizes.

**The sidebar** floats: its gap is zero width and its container is `fixed`, translated off the left
edge (`data-floating="hidden"`, `translate-x-full`) or in (`revealed`, with a shadow), `z-40`: above
the content and the hidden top bar slot (`z-30`), below dialogs and menus (`z-50`, portaled to
`body`). Nothing in the layout moves on reveal or hide, so terminals get no resize; turning the mode
on or off resizes them once. `CompactSidebar` (`components/compact-sidebar.svelte`) wires the left
edge: pointer enter and leave, focus, drag, the body watcher while revealed, and the dismissals.
**Keyboard:** `Ctrl+B` shows or hides the floating sidebar (`SidebarState.toggle`); shown that way
(`open()`) it stays until `Ctrl+B` again, a click outside (not while a dialog or menu is open),
`Escape`, or the pointer entering and leaving it. `Ctrl+Shift+F` reveals it with the search field
focused (`SidebarState.show`). Tab reaches its controls while hidden and reveals it. The sidebar
buttons in the bar and in the sidebar toggle it like `Ctrl+B`. `Ctrl+B` never toggles the sidebar
while a rich-text editor (`isContentEditable`, bold in Notes) or a terminal has focus, in or out of
compact mode (`ignoresShortcut` on the sidebar provider; a terminal's pane also stops its keys from
reaching the window).

**The top bar** (`TopBar`, `components/top-bar.svelte`) wraps the header of both halves of the
lesson layout, the main area (with the pin button, shown only in compact mode, which turns the mode
off) and the right panel. While hidden, the bar sits in a zero-height slot (`relative z-30 h-0`) and
floats over the content with `absolute` and a `translate`, so revealing it never resizes the
content. `TopBar` also renders the notices (`topNotices`) ordered above the bar's slot, so they
stay in the layout and visible while the bar is hidden; the slot sits below them and the bar slides
inside an `overflow-hidden` box of its own height there, so it never paints over a notice. The
content area and each right-panel tab are `isolate`d, so nothing inside them (the Chains overlay is
`z-40`) can stack above the bar. The pin button hides when the main bar is under 24 rem wide. The
text-selection toolbar renders through a `Portal` under `document.body`, above the bar, and hides (a
`MutationObserver` while it shows) when its selection's pane turns hidden or inert. Everything in a
bar fits its 36 px, focus rings included: bar buttons are `size-7`, and the session title floats a
rename failure under the field (`floatError`).

The rows under the bar (Files, PDF, PDF search and Notes toolbars) are 33 px with a mouse: 28 px
controls (`size-7`, `h-7`), 2 px above and below, and the border. Touch keeps the 44 px targets.

## New things in other sessions

`sidePanelNotices` (`layout/side-panel-notices.svelte.ts`) holds the messages for something new in a
side-panel tab of a session that is not on screen, and the open the learner asked for. A message
is a session, a tab, an item and a label; nothing in it knows what a demo is or which sessions have
which tab (`demoArrived` in `code/demos.svelte.ts` and a plugin's `announceItem` both call
`arrived`). The store also holds which tabs of a session have something unseen (`hasUnseen`,
`unseenLabel`, `markSeen`, `forget`), which the tab and row dots read, and which sessions are on
screen (`watch`). It keeps the latest message per session (whatever its tab; the dots stay per tab) and at most three, newest first.
`SidePanelNotices` (`components/side-panel-notices.svelte`, mounted once by the lesson layout for
desktop clients) is one polite `role="status"` region, `fixed` at the top right 3.5 rem below the top
of the window: under the bars (also when they float in), not over the composer, the question dock or
the terminal input, `z-40` below dialogs and level with the floating sidebar, no wider than the window
on a phone. Each message (`side-panel-notice.svelte`) never takes focus, leaves after 8 seconds
counted again when it is replaced or the pointer or focus leaves it, and has **Open** and **Dismiss**.
**Open** removes the message, sets `request` and goes to the session; the layout takes the request once
that session is watched and its tab exists, selects the item (`watched.demos.select`) and calls `openTab`,
so it works from a closed panel, another tab, the main pane (left as it is) and the phone's full-screen
tab. `afterNavigate` drops a request when navigation ends on another session. The sidebar row's dot is
`sidePanelNotices.hasRowDot(session.id)`, a small primary-coloured dot named by the label ("New demo", or
"New in <panel>") before the busy and waiting marks.

**Lesson demos.** A teaching session's **Demos** tab (after Notes, once the lesson has a built demo, also
for remote clients) is [`LessonDemosPanel`](jobs.md); the layout tells `LessonDemos` where the tab stands
(`setView(hostOpen, tabVisible)`: panel open, main pane or phone screen). A demo that arrives after the
lesson opened (`LessonDemos.takeArrival`) marks the tab unseen with `markUnseen(…, onRow = false)`; only with
the Side panel setting (not on a phone, never for an old lesson) it also opens a closed panel on the tab.
Focus never moves. No message shows, and `hasRowDot` (what the sidebar
row reads) ignores it, while `hasUnseen` (tab, header button and panel toggle) shows it. The dot goes
when the tab is in front or the lesson closes. A Demos choice left over from a Code session is reset
when the lesson's first demo arrives, so the panel never jumps to it.

**Plugin tabs.** The layout appends `pluginPanelTabs(kind)` to the core tabs (not on the syllabus; `code`
only where the Code tabs show), each rendered by `PluginPanel` and kept in the same places as core tabs
(main pane, narrow labels, phone tab screen, remembered tab). An item announced in the session on screen
opens a closed panel on its tab with the item handed to the panel (`panelItem`), otherwise the tab gets
the dot (`opens: false` keeps a closed panel closed). A tab can be conditional: `demosAvailable` decides
whether Demos shows, and an `onDemand` plugin panel shows only while the plugin calls `setPanelAvailable`.
`sidePanelHost` tells plugins whether a tab can be on screen, and the tab body announces its removal
(`before-removal.ts`) so a plugin can move a live iframe out before Svelte removes the DOM.
An arrival in the session on screen stays in `sidePanelNotices.arrivals` until the layout knows the
tabs (`tabsKnown`: the record, and for Code its details): it then opens or dots, or drops the item if
the tab does not exist; with the tabs never known it expires after `PENDING_ARRIVAL_MS` (10 s). The
bridge forgets a deleted session's messages, dots, arrivals and pending open on `session-deleted`.

## PDF area selection

**Select area** in the PDF toolbar lays a drawing surface over each page. `renderPage` replaces a
page element's children, so the surface is its sibling in a one-cell grid, never a child. The
rectangle is kept as fractions of the page, so zoom, resizing, scrolling and page reload keep it on
the same content. The bar follows it and is clamped to what the scroller shows.

The picture is rendered again from the PDF into a detached canvas, not copied from the screen:
long side about 1600 px, at most 300 dpi, PNG on white, without the Invert filter. PDF.js defers
`cleanup()` while a render runs, so a page may unload or rerender meanwhile. A redraw, Esc, or a
closed file during the render drops the result. `FilesPanel` adds the page citation or Side chat
source line and the reason an action is disabled; `SessionController.askWithImage` and
`sideChatWithImage` attach the picture first and cite it only if it is accepted.

**Copy** (`copyArea`) puts the same crop on the clipboard as a PNG. `navigator.clipboard.write` is
called inside the click with a `ClipboardItem` holding the promise of the crop, because the render
takes time and the browser wants the write to start with the gesture; the Qt shell lets the page
write to the clipboard but not read it. The rectangle stays and the button shows **Copied** for 2 s.
Where the browser has no image clipboard (a plain HTTP remote client) the button is hidden, and
the toggle then needs Drawing Pad or Ask/Side chat. Code sessions and syllabus pages therefore
offer **Select area** with Copy alone.

## Files refresh

The Files toolbar’s **Refresh files** re-reads roots and expanded directories, removes stale
collapsed-folder caches and deleted subfolders, and reloads the active document while keeping
reading positions. Image and PDF URLs carry a refresh version to bypass browser caches. Automatic
root refreshes leave cached listings and the active viewer alone.

## Remote mode and the Android app

- **Two client modes** (`clientMode()` in `connection.ts`): `sidecar` (the desktop and `make dev`:
  requests go to the page's own origin) and `remote`. Remote is chosen when `Capacitor.isNativePlatform()` is true (the Android app, always)
  or the build sets `PUBLIC_VERSTEHEN_CLIENT` to `remote` (headless flows) or `android` (the app's
  build); normal builds never do.
- **Requests in remote mode** go to the stored `server_url` with `Authorization: Bearer <token>`,
  using the WebView's own `fetch` so SSE streams (Capacitor's native HTTP plugin cannot stream and
  is not used, and `plugins.CapacitorHttp.enabled` is `false`). Every remote request and the pairing
  request use `redirect: 'error'`, so an allowed server cannot send the app to another address. A
  missing connection or a `401` drops the token that request used (only if a newer pairing has not
  replaced it; writes to the connection are serialized), keeps the server address, and navigates
  to `/pair`; the root `+layout.ts` also redirects every other route there when no
  connection is stored. The server exposes the event stream's focus header to the WebView so the
  phone can activate the open lesson for idle job delivery.
- **`/pair`** takes the server's Tailscale address (`100.x.y.z:port`, `http://` implied; anything
  outside `100.64.0.0/10`, or typed in any non-canonical form (hex, octal, short, `1.2.3.4e0`) or with `user@`, is
  refused, plus the hosts in `PUBLIC_VERSTEHEN_EXTRA_HOSTS`, which only
  the debug `.apk` and the headless flows set), the 8-character code (any case), and a device name
  (default "Phone", or "Tablet" when the shorter screen side is at least 600 px), then calls `POST /api/auth/pair`, saves the connection, and opens `/`. Wrong
  or expired codes, rate limiting, and an unreachable server each show their own message.
- **The connection** (`server_url`, `device_id`, `token`) lives in Capacitor Preferences, the app's
  private `CapacitorStorage` file, which the backup rules exclude (not the Keystore: a rooted phone
  or backup tool could read it, and revoking the device on the laptop is the remedy). It is one
  JSON value, so a re-pair that is interrupted never leaves a new address beside an old token; a
  record that is not an address alone or all three fields (including per-field keys) loads as no
  connection and is deleted.
- **Cleartext is Tailscale-only, enforced natively.** The page is served from `http://localhost`
  (`androidScheme: 'http'`) so it can call the server's plain-`http` address. Android's network
  security config cannot express a CIDR range, so it allows cleartext and `GuardedWebViewClient`
  blocks every `http://` request except `localhost`, `100.64.0.0/10`, and `10.0.2.2` in debug
  builds; `https` is untouched. The guard only blocks: allowed requests are made by the WebView
  itself, so POST bodies and SSE are unchanged.

## Layouts and touch

- **Width tiers** (`layout.tier` in `lib/layout/tiers.svelte.ts`): phone below 768 px, tablet
  768–1279 px, desktop from 1280 px. Tailwind's `max-md:` and `md:` carry the phone styling; the
  tablet and desktop split is the sidebar (a drawer below 1280 px, inline above) and the panel.
- **Phone:** a top bar (drawer button, editable `RenameSession` in `phone-heading` without
  duplicating the title below, and the four right-panel buttons) plus a slim phase/coverage
  strip above the transcript. A panel button opens that tab full screen (`z-30`, padded with
  `--safe-bottom`) over the mounted, `inert`, `invisible`, and `isolate` lesson so its floating
  composer/dock (`z-20`) never covers the tab while scroll position and drafts stay intact, and
  the bar shows a "Lesson" back button; a new plan does not switch screens. The drawer closes on
  navigation (`SidebarBehavior`), and navigating to another lesson or the new-session screen returns
  to the lesson screen.
- **Tablet:** the drawer (with header and drawer sidebar triggers following the drawer breakpoint
  regardless of the desktop sidebar cookie) plus `session-header` in the top bar and the right panel
  beside the lesson, closable; the width is remembered. **Desktop** renders the persistent sidebar,
  `session-header`, and right panel, and opens Settings (`Sidebar`, `SyncBadge`, or plugin
  `openSettings`) in `SettingsDialog` without leaving the current page. Saving Settings dispatches
  `verstehen:settings-changed` so mounted `GraphController` and `CoverageRing` views reflect changes
  immediately without reloading.
- **Touch** (`pointer: coarse`, a custom Tailwind `coarse:` variant): buttons and icon buttons get
  44 px targets. `/graph` takes a tap to open the card, a 500 ms press for the menu, any drag past
  8 px to pan, and a pinch to zoom; touch never drags a node. Mouse input is as in LearnHarness.
  The node card is capped to the canvas height and scrolls inside.
- **Android Back:** `session/android-back.ts` keeps one native listener for every caller; the root
  layout registers it so every page is covered. It closes an open overlay first (the phone drawer,
  a dialog, a menu, or the graph's context menu) by pressing Escape; otherwise, when a question or
  practice dock card is visibly open, it folds the dock into its bottom bar so the learner can read
  the lesson; otherwise it offers Back to the lesson's `requestAbort`, so a folded (or unrevealed)
  question, a folded problem, or a running turn opens its confirmation; otherwise Back goes back in
  history or leaves the app.
- **Phone Settings:** a section list; a section opens full screen and the back button returns to
  the list. Models edits the server's slots, Accounts is read-only, File access is hidden, and
  Connection (server address, device name, Disconnect) replaces Sync. Disconnect waits at most 5 s
  for the server to revoke the device, then forgets the token anyway.
- **Safe areas and the keyboard:** `viewport-fit=cover` and `interactive-widget=resizes-content`;
  `--safe-top` and `--safe-bottom` pad the bars and docks. The composer, docks, and the empty
  new-session screen shrink with the keyboard instead of overflowing.
- **Android system bars:** `SystemBars.setStyle` follows the theme, and a dark native window
  background keeps them from flashing white while the page loads.

## Stream recovery

`lib/api/live.svelte.ts` owns the foreground and network state. A stream that fails with a
network error waits 1, 2, 5, then 10 s (paused while the app is hidden, restarted at once on
`visibilitychange`, `pageshow`, or `online`) and reopens. `live.follow` keeps notification and
side-chat streams open, refetching after each reconnect. A lesson turn reattaches to its run and
replays the log; server errors still fail the turn. A side-chat answer does the same: its feed
waits and reattaches to `GET …/side-chats/{thread}/stream`, which replays the text so far, and stops on
`done`, `error`, or dispose. While a stream is down and the app is in front,
`ReconnectingLine` shows "Reconnecting…" at the top of the main column. The notification stream
lives in `NotificationBridge` in the lesson layout, because the phone drawer unmounts the sidebar.
The graph page reruns its first load on the next `graph-changed` event while it has failed, and a
later successful refresh clears its error. On the remote client the Settings sections that read
the server (`settings-reconnect.ts`) follow the same stream and load a failed read once the
connection returns; a section that already has its data is left alone, so edits are kept.

## Traps found in M1–M9

- **A hidden window hides a slow start.** The window used to stay hidden until the server was
  healthy, so a slow start looked like nothing happening. It is visible from the start now, with
  the shell's starting page.
- **Vite's Host rewrite** broke the backend's same-origin check for browser writes until the proxy
  was fixed.
- **mode-watcher 1.1.0 persists "system" at import,** so the app writes the stored preference
  before the library initializes.
- **One huge paragraph still re-parses as one block** (as in LH). Smooth streaming of very long
  single paragraphs is not established; see the [roadmap](../roadmap.md).
- **The Qt window is checked by hand** on the laptop; agents run it only offscreen in tests. Still
  to check there: trackpad pinch, file drag-and-drop, window flashing and the window icon on
  Wayland ([roadmap](../roadmap.md#known-gaps)).
