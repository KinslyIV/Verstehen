# Background jobs and workers

Owns the four background workers (`research`, `pdf`, `visual`, `demo`), the job lifecycle from
dispatch to delivery, and how a finished result reaches the teacher: injected into a running
turn, carried by the answer turn, or by a wake turn of an idle session.

Side Chat can use the same research, PDF, visual and demo workers. A Side Chat job carries its
originating question in the tool call ID, and its result is shown with that question and in
Demos when applicable. It has no Main delivery marker or wake. Stopping the helper cancels its
active workers. Main can receive a brief activity description through shared Side Chat delivery.
Side Chat workers receive the redacted questions and active practice problem with their tutoring
instructions. A deterministic output check looks for explicit answers, verdicts and option
selection or elimination in briefs, notes and generated artifacts. A match fails the job with a
neutral tutoring message and discards the generated result.

LearnHarness spec: [subagents and background work](../learnharness/subagents-and-background-work.md).

## Code map

Backend, `backend/src/verstehen/`:

| File | What it holds |
|---|---|
| `teaching/job_tools.py` | `JobDispatcher` and the four tools: save the job, call `start_job`, acknowledge at once. Each tool exists only while its Settings → Tools switch is on; the prober gets `research` and `pdf` only |
| `jobs/runner.py` | `JobRunner`: resolve the role model fresh, ask background consent, run the worker, record usage, publish the current attempt, and notify linked conversations when it settles |
| `jobs/contracts.py`, `jobs/markers.py` | inputs and results per kind, LH's delivery texts, and the job markers (`steer_<job id>`) |
| `jobs/workers/admission.py` | `WorkerAdmission`: the app-wide FIFO gate on worker model requests (default 8), also used by graph extraction |
| `jobs/workers/research.py`, `search.py`, `web.py` | the researcher; native search, Tavily, or Brave; bounded public-only fetches |
| `jobs/workers/pdf.py`, `pdf_ops.py`, `pdf/open.py` | the PDF reader and figure tools send snapshots to the PDF child. `open_pdf_bytes` refuses a non-PDF and a password-protected PDF. PyMuPDF is pinned `<2` because 2.x pulls in onnxruntime and numpy. |
| `jobs/workers/visual.py` | SVG figures, photo annotation, and PDF page figures (`crop_page`), rendered with resvg and looked at by the model |
| `jobs/workers/pdf_figure.py`, `teaching/pdf_figure.py` | `PdfFigureSource`: one snapshot of the PDF's bytes, the page image, and every crop made from it; parent-side snapshot and page validation APIs in `teaching/` |
| `jobs/workers/demo.py`, `headless.py`, `browser.py` | the demo builder, its mandatory check (`DemoRunner`, `DemoRunResult`, `PlaywrightDemoRunner`, `scheme_allowed`), and, for server mode, demo-browser discovery and download |
| `desktop/demo_runner.py` | `DesktopDemoRunner`, the desktop's `DemoRunner`: a QtWebEngine page per check (see Demo checks below) |
| `jobs/workers/common.py` | `WorkerModel`, typed `worker_tool` schema wrapper, CPU work in threads, usage |
| `session/delivery.py`, `session/context_updates.py` | `DeliveryService` (wakes) and the context-update step ([session](session.md)) |
| `session/jobs.py` | `JobService`: `GET /api/jobs` with the recovery sweep, and abort |

Frontend, `app/src/lib/jobs/`: `feed.svelte.ts` (the session's job feed), `jobs-panel.svelte` (the
right panel's Jobs tab with End), and the cards (`dispatch-card`, `marker-card`, `brief-card`,
`visual-card`, `demo-card`, `invert-switch`). `demo-frame.svelte` is the sandboxed iframe with its
message bridge and error chip, shared by `demo-card`, the Code session's Demos tab and the lesson's
Demos tab; `demo-controls.svelte` (invert, zoom, download) is shared by `demo-card` and the lesson tab,
and `demo-chooser.svelte` by both Demos tabs.

The app resolves access and reads each PDF snapshot before passing its bytes to the child.
A single child performs one operation at a time and exits after five idle seconds, releasing
MuPDF's caches and allocations. Cancellation or an interrupted child fails the active call.
Quitting the app stops a running operation. The worker starts again for the next call. The app preserves file validation messages and maps
native MuPDF errors to their built-in Python base type without importing the library.

## How it works

- **Worker settings.** Research selects a search engine and demos select a browser. PDF and
  visual jobs skip that full settings read. They still check current file access before loading
  learner files. Progress writes only update running jobs.
- **Dispatch is fire-and-forget.** A tool call saves one shared `jobs` row and a `session_jobs` link once per conversation and tool call, then returns
  LH's acknowledgement; the turn goes on.
- **`visual` takes a photo (`image`) or a PDF page (`pdf: {path, page}`), never both.** Dispatch
  checks file access, a regular non-empty file of at most 64 MiB, that the PDF opens, and that the
  page exists; a failure is a `ToolFailed` and creates no job. The job reads the file once (a file
  that grows or changes during the read fails), rechecks the page, and renders it with its long
  side about 1600 px at no more than 300 dpi. The maker's `crop_page` re-renders a region (page
  fractions rounded to 4 decimals, clamped, at least 16 px) and discards any SVG; only the last
  crop of a reply stays in the model's history. The result records the page and final crop.
  A blank `image` path counts as no image. The `pdf` tool refuses a missing or non-regular file
  before creating a job, and renders pages with their long side at most 2048 px.
- **Visual results.** The worker saves an annotated image and its guarded result under the image lock.
  A result or transcript can reference a content-addressed image in multiple conversations.
  A paired backend also preserves blobs reachable from shared job history for offline copies.
- **Workers are background requests.** Each run asks `ProviderPolicy.admit("background")`; a refusal
  ends the job with the kind's failure text. Every worker model request waits in `WorkerAdmission`.
  `JobRunner.work` enters `async with model:` around dispatch so stateful providers (`CodexModel`)
  cleanly interrupt and unsubscribe worker threads on finish or cancellation. Native web search is
  available for `NATIVE_SEARCH_KINDS` (`chatgpt` and `codex`).
- **No turn cap**, as in LH: workers run with `UsageLimits(request_limit=None)` (Pydantic AI would
  otherwise stop at 50 requests); `max_steps` / `max_iterations` remain as an optional cap for tests.
- **Jobs tab.** Running session jobs come first with elapsed time and End. End stays disabled
  while the request is pending. A failure shows a retry message even in a collapsed row and
  re-enables End. Finished, failed
  and cancelled attempts follow, newest start first. Expand a row for details or the failure
  message. Pending results show their delivery gate, and the teacher sees current job status on
  its next turn. Side Chat rows use worker labels, a PDF filename, or a finished demo's checked
  title. Side Chat tools check titles, questions and briefs before creating a job during an open
  assessment. The panel shows neutral progress labels while that assessment is open. Graph
  extractions remain live only.
- **Failure display.** A failed worker row expands to its error and the recorded model when
  available. The transcript skips a failed result card only for a matching job ID, kind and
  acknowledged call with a readable error. Missing job history keeps the delivery card. Successful
  results, learner aborts and recovery notices still appear at delivery.
- **Three delivery paths.** A running turn takes eligible job markers before its next request.
  A question leaves them pending until its answer starts a turn. In an open, visible and focused
  idle lesson, `DeliveryService.pump` can start a wake. On a pulling laptop, an idle wake triggered
  by a synced job change waits briefly (default 0.3 s) and pulls once more before checking pending
  delivery so a server-started turn's saved marker wins without forking (a slow network can still
  leave a narrow race; if the pull fails, delivery proceeds locally). Background consent applies to
  all three. The owner can be offline when another backend delivers a synced result.
- **Focus.** `GET /api/events` identifies the browser connection for
  `POST /api/sessions/focus`. Opening or focusing a lesson checks pending results immediately.
  Internal panels and dialogs stay inside that lesson. Hiding or leaving it clears focus, and
  disconnecting removes its connection. Running turns and workers continue.
- **Wake gates.** Turns, compaction, questions, dismissal or recovery pauses, saved failures, and
  waiting for input after a rewind hold idle job wakes. Settled turns, job changes from either
  backend, finished compaction, settings and job-list reads can retry eligible delivery.
  Existing probe handoff recovery also runs on job-list reads.
- **Composer steers** queue in memory and go into the running turn's next context update.
  Delivery refresh keeps held updates and steers while replacing outdated queued job markers.
- **Saved markers determine delivery.** The job ID in a session's history decides delivery.
  A new marker ID includes its session and job, with a suffix after a rewind. Forks keep
  the job ID and get independent markers. A failed reply after a saved result uses teacher Retry.
- **Cancellation and rewind.** End cancels the lesson's link, and deletion or rewinding past the
  dispatch unlinks it. Rewinding a Side Chat question or its lesson segment also unlinks all jobs it
  owns. Other links keep the shared attempt. When removing a link leaves a job with
  no links, its `jobs` row is deleted and its `sync_log` payloads are redacted while recorded usage
  stays. An execution stops when its owner receives the last cancellation or unlink. Rewinding just
  the delivery allows it after the next learner input. Saved replies stay on their own timeline.
- **Recovery and progress.** The job-list sweep runs at most once every 30 seconds. Only the local
  owner can recover an interrupted attempt, and only while its linked lessons are idle. Recovery
  advances the attempt and keeps prior per-request usage. Dispatch and settlement sync promptly.
  Progress publishes at most every five seconds, with a trailing snapshot and guarded worker writes.
- **Explicit restart.** Jobs shows which backend owns the attempt and when a replacement is
  available. A remote restart requires an unreachable owner and at least 60 seconds without
  progress. The destination resolves its worker model, checks background consent, and verifies the
  browser or source where applicable. A guarded update advances the job's replacement `generation`
  and attempt for all waiting links, so an explicit restart always outranks automatic owner
  recoveries regardless of owner ID. An original result synced before the attempt advances wins.
  Once replaced, a late result cannot revive the old attempt, even if the replacement fails. An
  offline owner learns about the replacement on its next sync.
- **Missing sources.** Choose a local path, upload up to 25 MiB, or confirm an agent search by file
  and directory name using the lesson's scoped file tools. Search only offers candidates.
  The selected override belongs to the job on the destination backend and survives local process
  recovery. Uploads are released when setup is abandoned or the attempt stops needing the source.
- **Previews.** Finished jobs open the same result cards in a dialog that fills the phone screen.
  A preview can be opened while a question is pending. Its interactive controls affect the preview
  only. A preview never records a delivery marker or changes the transcript.
- **Demo security.** Demo HTML runs in `<iframe sandbox="allow-scripts" srcdoc>` without
  `allow-same-origin`. The app CSP is relaxed (`'unsafe-inline'` and `https:`, set by FastAPI in
  desktop mode: [API and events](api-and-events.md#access)) so demos can load their CDN scripts and
  run inline scripts, the size bridge too; a `srcdoc` frame inherits that CSP. The sandbox and the
  API token (an HttpOnly cookie the sandboxed frame cannot reach) still protect the app. Demos are
  never delivered untested.
- **Demo checks.** `run_demo_builder` takes a `DemoRunner`
  (`async (html, probe, sandboxed, screenshot) -> DemoRunResult`)
  from `DemoRunnerProvider`, which `create_app` wires by mode; no runner means the no-browser
  failure. Server mode and the browser-only backend use `PlaywrightDemoRunner`: Chromium found by
  `find_demo_browser`, configured in Settings → Tools → Demo browser. The desktop injects
  `DesktopDemoRunner`, and has no Playwright, no browser lookup or download, and no Demo browser
  routes or setting. Both runners must give the same `DemoRunResult` for the cases in
  `backend/tests/fixtures/workers/demo_runs.json` (a clean demo, console and uncaught errors,
  blocked schemes, failed requests including fetch and XHR in any frame, HTTP error statuses, probe
  values, a demo over 2 MB, and more); `test_demo_runners.py` runs every fixture against both.
- **Screenshots.** With `screenshot=True` the result carries a base64 PNG, taken after the probe whenever
  the page loaded, errors or not: 1280 px wide and as tall as the demo, from 720 up to 1600 px
  (`screenshot_cut` when the demo is taller). It has 10 s and never fails the check, so a busy-looping page
  simply has none. `run_demo` asks for it when the model's profile accepts images
  (`supports_image_input`), returns it with the run's text, and the builder's instructions then say to look
  at it before finishing; otherwise the worker is text only.
- **Code demos reuse the runner, in a frame.** `CodeDemoService` ([terminal](terminal.md#demos-from-code-agents))
  tests and checks an agent's demo with the same `DemoRunnerProvider` and `sandboxed=True` (`DemoRunner`,
  `DemoRun.sandboxed` and `.screenshot` on the window channel). Only `test_demo` asks for a screenshot. The runner loads `demo_frame_document(html)` (meta CSP from
  `DEMO_FRAME_POLICY`) inside `<iframe sandbox="allow-scripts">`, the same frame and policy the Demos tab and the
  browser link use, so `new Function`, `http:` resources and `localStorage` fail the check; errors and failed
  requests inside the frame are reported by both runners (`demo_frame_runs.json`, run against both). Playwright
  launches with `SANDBOXED_FRAME_ARGS` (full Chromium aborts on sandboxed frames when site isolation is off).
  A probe runs inside the sandboxed frame, under its CSP, and must be one expression, a function or an
  async function: Playwright evaluates it in the child frame; Qt puts its source into the script it runs
  with `QWebEngineFrame.runJavaScript`, because the frame refuses `eval`, after compiling that script
  without running it in the unrestricted host page, so a syntax error is reported at once. Both give up on a
  probe after 30 s. A runner that cannot run, such as the desktop with no window open,
  leaves the demo unchecked until the service retries it. **Lesson demos are still checked as top-level pages**
  (see the roadmap gap).
- **The Qt demo runner** (`desktop/demo_runner.py`) runs on the window process's Qt thread while
  jobs run in the [backend process](frontend-shell.md#desktop-processes), which asks over their
  private socket (with no window open, the check fails and says so). In the window a queued signal starts the check, and an asyncio future carries the
  result back through `call_soon_threadsafe`. Cancelling the waiter aborts the check and deletes its page;
  closing the app aborts every check. Each check gets its own off-the-record profile with HTTP caching disabled and its own page,
  hosted in a `QWebEngineView` that is shown but never on screen (1280x720, Playwright's
  viewport), so animation frames, timers and `document.visibilityState` behave as in a visible page.
  The demo loads from a `verstehen-demo:` scheme handler (opaque origin, no size limit), a request
  interceptor blocks every scheme except `http`, `https`, `data`, `blob`, and `about` (LH's rule,
  `scheme_allowed`; there is no localhost block), and storage is off. A script injected in every
  frame reports failed resource loads, failed `fetch` and XHR requests, and HTTP error statuses
  without touching the page's globals; console errors and uncaught errors come from
  `javaScriptConsoleMessage`. The check waits 2 s after load, runs the probe (a function, an
  async function, or an expression, with BigInt results converted), and gives up after 30 s. A screenshot
  resizes the view to the demo's height and grabs it, scaled to 1280 px on a scaled display.
- **Loading.** An `IntersectionObserver` on the card (root: the transcript viewport, margin
  `demoLoadMargin`, twice the viewport's height, recomputed on resize) mounts the `<iframe srcdoc>` only when the card is near
  and replaces it with a placeholder of the last measured height when it is far (`demoFrameMounted`).
  A zoomed demo is never unloaded; the error banner shows only while the frame is loaded, and a
  remounted frame starts without the previous frame's error (the frame owns its bridge state).
- **Zoom.** `demo-card.svelte` zooms in place: its own `<dialog>` is opened with `showModal()` and
  a spacer (`demo-spacer`) holds the card's height in the transcript, so the iframe is never
  remounted and its live state survives. The sandboxed demo cannot hand Escape to the page, so the
  demo shell script posts `{type: 'demo-escape'}` (`isDemoEscape` in `jobs.ts`) and the card closes.
  `visual-card.svelte` (figures) and `teaching/image-card.svelte` open their picture in the shared
  `components/zoom-dialog.svelte`, which renders its content only while open.
- **Lesson Demos tab.** `LessonDemos` (`lesson-demos.svelte.ts`, owned by `SessionController` for
  teaching sessions) lists the demos in the entries, newest first, and `lesson-demos-panel.svelte`
  shows the selected one large with the card's controls; zoom opens the tab's own `<dialog>` in place.
  **One live copy:** `DemoFrames` (`demo-frames.svelte.ts`) owns each demo's one iframe imperatively, keyed
  by demo, and attaches it to empty `demo-slot.svelte` elements in the card or the tab (`moveBefore` keeps
  its state, a browser without it reloads it; never two). Svelte removes a slot's DOM before any teardown,
  so a slot's `out:retire|global` transition moves the frame to a parking lot first. Placement is
  `LessonDemos`: the device setting `lessonDemoPlacement` (Conversation or Side panel,
  `verstehen-lesson-demos-in`) decides whether one demo is docked in the open tab (Conversation) or every
  demo is, unless moved back for this visit. A docked demo leaves its card a compact row (Show, Move back).
  Another tab keeps it docked; one hidden demo is parked 45 s, then dropped; leaving the session or a
  rewind releases frames. The card mounts its frame only after staying near (one viewport height) for
  150 ms and `holdReading` keeps the reading position when a card changes height. A streamed update that brings no
  demo keeps the same list, a rewind past an unseen demo clears its dot, and a demo announced once in
  this window is not announced again when a running lesson is reopened. Arrivals after the lesson opened (`takeArrival`) dot the tab through
  `sidePanelNotices` without a sidebar dot ([frontend shell](frontend-shell.md#new-things-in-other-sessions));
  a stale Demos choice left by another session never jumps to a lesson's first demo.
- **Artifact views.** The invert switch of figures and demos is saved in `artifact_views`, never
  sent to the model.

## Data and events

- Tables: `jobs`, `session_jobs`, `artifact_views`, `usage` ([store](store.md)).
- Markers: job results, aborts, and failures as `marker` entries.
- Notifications: `jobs-changed`; turn events `context_update` and `message_end.results`
  (dispatch acknowledgements).
- Settings: `tools` (the four switches), `worker_request_concurrency`, `search_engine`,
  `demo_browser`; Tavily
  and Brave keys in `credentials.json` (`TAVILY_API_KEY` / `BRAVE_API_KEY` win).

## Traps found in M1–M9

- **`jobs/` may not import Pydantic AI outside `jobs/workers/`**, which is why the job tools live
  in `teaching/job_tools.py` and take an injected `start_job`.
- **Account sign-in does not wake a session by itself**; the next trigger event does.
- **Reload aborts the `/api/jobs` poll.** Verify fixtures must ignore that aborted request, or
  `job-recovery-reload` fails intermittently.
