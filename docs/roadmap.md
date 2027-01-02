# Roadmap

What is built, what is left, what is deliberately not ported, and the known gaps. The current
step and its open questions are in [status](status.md); how each area works is in
[architecture](architecture.md).

## Scope of the port

- **The first port keeps LearnHarness's learning flow and knowledge graph exactly**; only the
  structure improves. Behavior changes are recorded in [decisions](decisions.md).
- **In scope:** the teaching loop (prober, teacher, practitioner, question tools, side chat,
  compaction, background jobs), the knowledge graph with imports and the graph UI, all four
  background workers, practice sessions, the activity dock, session search, themes, prompt
  overrides, and the subscription and CLI bridges (Claude Code, ChatGPT, later API keys, a custom
  endpoint, Copilot, Grok).
- **Plugins:** the first version is built: discovery,
  backend and frontend activation, the bridge, agent hooks, views, actions, settings, and `ctx.ui`.
  The MCP Servers branch introduces the first core plugin shipped with the desktop app.
- **Deferred:** the rest of the plugin API (plugin questions, problems, workers, jobs, the knowledge
  picker, code-block and tool renderers, submission interceptors, learning-data reads, inference,
  managed agents, documents, action keyboard shortcuts, the action context's session snapshot, more `ctx.ui` widgets, LearnHarness's core plugins, server and Android) and flashcards.
- **Excluded:** dictation (speech to text).
- **LearnHarness transfer** is in desktop Settings: previewed additive import/export with explicit export-only Overwrite; see [store](architecture/store.md#learnharness-import-and-export).

## Done

All of this is merged into `main` (`v0.3.7`), except where marked.

- **M1 Walking skeleton.** Repository and checks (`make check`, comment and migration checks,
  import-linter, ESLint boundaries), the FastAPI backend with its token check, the SQLite store with migrations, the fake model and `make verify`, the empty layout,
  and the packaging proof: a frozen app built as an Arch package.
- **M2 Session core.** The append-only entry log and projection, `SessionRuntime` and the named
  turn stages, the replayable SSE turn stream and `/api/events`, Stop and Retry, the copied prompt
  tree with overrides, the markdown renderer, and the lesson UI (session list, rename, delete,
  thread, thinking).
- **M3 Real providers.** Typed settings, accounts, slots and roles, fresh resolution, background
  consent per provider, per-call usage, model-written titles, Claude Code (vendored bridge, the
  installed `claude`) and multiple ChatGPT accounts, the model menu, Settings → Models and
  Accounts, and the setup dialog.
- **M4 Question tools.** The prober with `probe`, `recall`, and `ask_user_question`; deferred
  questions, siblings, mixed batches, answers, dismissal, retry, continuation; the question dock,
  answered cards, the Esc ladder, and Settings → Lesson → Quizzing.
- **M5 Teaching flow.** `probe_done` and the derived handoff, the teacher with `plan_init`, plan
  blocks and the live Plan tab, predictions and checks, `send_to_user` with the narration guard,
  and the learner-file tools with Settings → Lesson → File access.
- **M6 Compaction.** LH's compaction between runs with the turn gate and settle kick, the appended
  checkpoint marker, dividers and busy states, and Settings → Lesson → Compaction limit.
- **M7 Background jobs and workers.** The four workers, the jobs table and runner, delivery through
  the context-update step, idle wakes, composer steers, recovery, learner images (`show_image`,
  photo annotation), job cards and the Jobs tab, and Settings → Tools.
- **M8 Side chat.** Server-side segments, the redacted lesson document, the tool-less helper with
  streamed answers, the Side chat tab with selection Ask and Ctrl+J, and delivery to the teacher.
- **M9 Knowledge graph.** Graph ledgers and read-time merging, the extractor → auditor → merge
  pipeline, coverage, notes imports, deletion modes, the `/graph` page with LH's canvas renderer,
  the chains table, picks, the coverage ring, and Settings → Graph.
- **Since M9, in `main`:**
  - **Releases and packaging:** CI, tag-driven Arch releases and a signed Android `.apk`, an Apple
    Silicon disk image, and the Qt shell (PySide6 + QtWebEngine replaced Tauri).
  - **M10 Practice sessions:** the practitioner agent, practice dock and cards, LearnHarness
    practice import.
  - **Mobile app and two-way sync:** server mode, per-device pairing, laptop ↔ server sync, server
    install and update from Settings → Sync, the Android app ([sync](architecture/sync.md)).
  - **M11a:** sidebar folders, title search, graph folder filter, stats bar, prompt editor.
  - **LearnHarness data import**, **desktop responsiveness**, **UX polish** (folder drag-and-drop,
    transcript width, zoom popups, turn minimap), **faster lesson opening**, **chat smoothness**.
  - **General Chat agent** with settings proposals, and the **MCP Servers** core plugin.
  - **Plugins** (first version, desktop only).
  - **Code sessions:** terminals, and Claude Code, Codex, and pi as Code agents whose
    conversations reach the graph.
  - **Session files and document viewer**, **composer images**, **option letters**, **PyMuPDF**
    and PDF figure annotation, **Pele** diagrams.
- **In `dev`, not yet in `main`:** Code terminal keepalive (PR #86), LH catch-up for teaching
  (PR #87), prompts, worker caps and side chat (PR #89), and providers, graph and file safety
  (PR #92), idle memory cleanup (PR #88), the context-update order fix (PR #91), and graph labels
  split between whole characters with the adaptive question layout and reading position.

## Next

1. **Release `dev` → `main`** with green CI, then tag the next version.
2. **M11b Smaller features and later providers.** Remaining items from the
   [LH catch-up list](#lh-catch-up); the activity dock, including a working Activity tab,
   themes as shadcn theme variables, API keys, Copilot
   (Pydantic AI has a device-code flow), and Grok (Pydantic AI's `xai` is API-key only, so a
   subscription login would be our own code). Multiple desktop [custom endpoints](plans/custom-endpoints.md)
   are implemented.
3. **Session terminal** ([plan](plans/session-terminal.md), approved): a shell tab in Teaching,
   Practice, and Chat sessions.
4. **Code follow-ups:** *suggest a lesson* (a Launch Card from coding) and marking code-born ideas
   in the graph.
5. **Hand checks on the laptop** listed in [known gaps](#known-gaps).

## Backlog

Not scheduled; picked up later, each with its own plan.

1. **Small LH catch-up.** Plan diagram labels laid out with the real font (`120c964f` and its
   follow-ups): Verstehen still sizes boxes from a per-letter chart and caps labels at about 14 px;
   port the measurement and the cap fix, not the font-change handling (Appearance has no font
   picker).
2. **Flaky flows** `graph-canvas` and `job-demo` (see Known gaps).

## LH catch-up

The specification moved from LearnHarness `cb25c8e` to `069a6a11` (2026-11-23). Every behavior
change in between and selected fixes from later releases are listed below. **Port later** items
are known gaps until a milestone ports them or a decision records the difference.

| LH change (commits) | Status |
|---|---|
| Clean probe stop and lost handoff recovery (`81f71805`, `0aecb368`) | Ported ([session](architecture/session.md)) |
| Show local images in practice (`590dfb24`) | Ported ([teaching](architecture/teaching.md)) |
| Side-chat notes label and delivery tool wording (`4f2a705a`, `b9a6c3de`) | Ported ([side chat](architecture/sidechat.md)) |
| Retry empty output-limit replies (`27111a0f`) | Ported ([session](architecture/session.md)) |
| Claude Code bridge: refusal details, held question until `send_to_user` is resent, unparseable tool input retried, empty thinking rows hidden, four-part and `claude`-prefixed versions (`68078340`, `9d8fd41e`, `bdb04d5e`, `1bc03480`, `429c73af`) | Ported ([providers](architecture/providers.md)); refusal details from the assistant frame not ported ([decision](decisions.md#providers-and-models)) |
| Claude Code dropped-stream retry (`e3cfff6e`) | not ported ([decision](decisions.md#providers-and-models)) |
| Graph extraction readiness, errors in coverage instead of a stuck Running state, refused notes imports kept out of the source tree (`a762701d`, `53c51196`) | Ported ([graph](architecture/graph.md)) |
| File tools, PDF and visual jobs, ChatGPT image budget: bounded `read` preview, positive `ls`/`find`/`grep` limits, `**` directory boundaries, missing PDF refused before a job, blank visual image ignored, image bytes capped, HTTP 413, bounded PDF render (`fed505f6`, `1b8748fe`, `eaa8db2e`, `3cab6a3a`, `797e2f47`, `6a9f459d`) | Ported ([teaching](architecture/teaching.md), [jobs](architecture/jobs.md), [providers](architecture/providers.md)) |
| Shared sidebar folders and graph folder filter (`76f04ab3`, `81d7206d`, `bfd6c408`, `d3633312`, `d4e6fca8`, `97454cba`, `252b587f`, `6493a4b2`, `80803ce3`) | M11a |
| Delete a sidebar folder with its sessions (`0f6c47d0`, `7c65e370`) | not ported ([decision](decisions.md#frontend)) |
| Compact session sidebar setting (`530cc9f0`) | not ported ([decision](decisions.md#frontend)) |
| Probing: evidence-led bracketing, plan-changing probes, independence from quizzing (`c4f5a09f`, `ca196470`, `6842bd02`) | Ported ([teaching](architecture/teaching.md)) |
| Questions: blocking-tool wait instructions removed, reasoning read across answer modes, confidence calibration (`d2214b4c`, `0a8c0445`) | Ported ([teaching](architecture/teaching.md)) |
| Single-select option letters, historical letters, centered marks (`c3ff55ff`, `7fa9e1fc`) | ported |
| Side chat: dock selection mode, answers matched to the preceding question call (`55482a9b`, `60b831d5`) | Ported ([side chat](architecture/sidechat.md)); dock selection mode was already equivalent |
| Transcript width setting and adaptive question layout, reading position kept (`a1442fe5`, `f9d51783`, `22c51bdc`, `09d2caa3`) | Ported ([teaching](architecture/teaching.md), [frontend shell](architecture/frontend-shell.md)); the inline code and math no-wrap typography from `a1442fe5` is not ported |
| Long transcript rendering, latest learner turn exempt (`f715f6f2`, `7ff1505b`) | port later (matches the known gap below) |
| Session stats refresh without the transcript (`3077538c`) | M11a (separate stats route) |
| Plan diagram labels: real-font layout, caps, scaling, font changes, layout reuse (`120c964f`, `25922a5a`, `4c500181`, `a2a1b1a5`, `eca98d22`, `3a8d4d9f`, `c3d36827`) | port later: measurement and the label cap ([backlog](#backlog)) |
| Graph labels split between whole characters (`8ff4e990`) | Ported ([graph](architecture/graph.md)) |
| Copy TeX from display equations; TeX omission healing in code blocks (`44bae34a`, `399d6a74`) | Copy TeX already equivalent (`nodes.svelte`); TeX healing is LH's rich-code-blocks plugin, deferred with the plugin API |
| Background agents: implicit turn caps removed (`c7dd027b`) | Ported ([jobs](architecture/jobs.md), [graph](architecture/graph.md)); explicit caps remain a test seam |
| Claude Code: parked processes handed off between worker requests, late errors can't restore retired continuations, Fable in the model list (`62a2da58`, `4070d53d`, `39babf15`) | Fable ported ([providers](architecture/providers.md)); the process handoff and continuation fixes do not apply: each request is one stateless `claude` query with no parked process |
| v0.9.0 / v0.9.1 polish: Claude Code `--permission-mode default`, compaction cut skips failed/aborted turns, Markdown block copy & selections, clickable live Plan nodes, edge-to-edge expanded Plan/Mermaid/images (`ac949a8d`, `5c61c749`, `7dd80c93`, `2e6c0c91`, `8792ebfd`, `54f98856`, `8668cab7`, `d233734b`, `946f7ddc`) | Ported ([providers](architecture/providers.md), [teaching](architecture/teaching.md), [side chat](architecture/sidechat.md)) |
| Clipboard image paste in question answers and practice work (`39c16180`) | Ported ([session](architecture/session.md), [store](architecture/store.md)); also adds an Attach image button in dock footers ([decision](decisions.md#frontend)); LH importer still drops imported answer/thinking images |
| Saved session evidence tools: `query_sessions` and `grep_sessions` (`532e7d2a`, `49deacd5`) | Ported ([teaching](architecture/teaching.md), [store](architecture/store.md)); exposes Teaching and Practice sessions only ([decision](decisions.md#saved-session-evidence)) |
| PDF figure annotation from learner PDFs (`00316ab1`, `6123decd`, `f20aff1c`, `3e6aafcc`) | ported ([jobs](architecture/jobs.md)) |
| Prompt editor per segment and its fixes (`53f92387`, `f3f7f74f`, `6b1d2d14`, `7b685346`) | M11a task 6 (Settings → Prompts follow-ups; built) |
| Manual model catalog refresh; imported model metadata validated (`1cfb7ea2`, `1f77ebc9`) | already equivalent (`POST /api/models`); the validation does not apply: Verstehen imports no remote catalog, and ChatGPT models come only from Pydantic AI's bundled metadata |
| Startup announcements (`7f8ac6b3`, `93133de6`, `ecff87ca`, `710d10d8`, `dd773e4b`) | not ported (LH's own release channel) |
| Activity task card stop button (`c0291f4b`) | with the activity dock |
| Drawing pad (`f2cb91b0` and its fixes) | not ported (not in scope) |
| Flashcards, plugin inference routing (`e5343132`, `4dfcbd4c`) | flashcards deferred; plugin inference routing is in the deferred plugin API |
| OpenCode side-chat routing, custom-model nested token limits (`7aee3722`, `90535c9c`) | with those providers |
| Releases, website, dependencies, CI, Pi libraries, Next.js, IPC hardening (`0292b85b`, `069a6a11`, `fcad626f`, `2c580d91`, `9cf2a2f0`, `d3b5ddb9`, …) | not applicable |

## Not ported (by decision)

| Left out | Why |
|---|---|
| Composer paperclip, drag-and-drop path chips, `PathInput` | not scheduled; learner files are read by path through the file tools |
| LH's per-quote comment, clickable quote cards, snipping, and jumping to the quoted message | quotes are read-only cards; see [decisions](decisions.md) |
| LH's floating, draggable, docked side-chat window and thread list | the side chat is a right-panel tab |
| Plan marginalia, the Plan chip, and the plan popup | the plan lives in the Plan tab |
| `includeReasoning` compaction switch | signed same-model ChatGPT reasoning always gets the output-token floor; see [decisions](decisions.md) |
| Exa, Firecrawl, and Ollama search | native search, Tavily, and Brave cover research |

## Known gaps

- **Scoped checks under load (2027-01-02).** After merging the lesson-switch and dropdown branch
  with `origin/dev` at `9cb5c185`, `settings`, `folder-syllabus`, and `code-terminal-settings`
  reached their 30-second limit in the batch and passed individually. The four-worker backend
  check passed 2,188 tests and failed 18 across session, desktop startup, plugins, and providers.
  All 18 passed serially with their original assertions and deadlines.

- **Marimo server cleanup under load.** While a frontend build and four pytest workers ran on
  Pixal, `test_a_clean_stop_still_ends_what_the_server_left_in_its_group` observed a child still
  alive immediately after `stop_all()`. The test passed in isolation and the timing remains open.

- **Codex lesson verification under CPU contention.** While the scoped pytest run was active on
  Pixal, `codex-lessons` spent 14.3 seconds in fixture startup and hit Playwright's 30-second test
  limit after reaching the final research screenshot. Run the browser flows and scoped checks
  sequentially on Pixal to avoid this contention.

- **Side chat checks under load (2026-12-31).** During Live voice verification,
  `side-chat-share` reached the 30-second flow limit during its reloads. Draft persistence
  and deferred delivery now run in separate tests with the same assertions and timeout.
  `touching_a_mermaid_diagram_quotes_its_fenced_source` timed out waiting for lazy
  diagram rendering. The diagram appeared in the failure screenshot. The same test timed out
  during custom endpoint verification while the scoped pytest run was active, alongside a
  timeout in `code_is_colored_for_both_themes_where_webassembly_is_refused`. The new Live
  tests and flow passed in the original runs.

- **Desktop startup under load (2026-12-31).** During Live voice verification on Pixal,
  four parallel pytest workers and a concurrent frontend build exceeded the handshake
  deadlines in `test_sidecar_handshake_log_and_sigterm_shutdown` and
  `test_cli_main_startup_and_health_defer_heavy_imports`. The desktop SIGTERM-during-start
  test also found its backend still running at the deadline. All three passed in isolation.
  The cause under load remains open. No timeouts or assertions were relaxed.

- **MCP plugin fixture init timeout under load (2027-01-02).** During full `make check` on Pixal
  with four pytest workers,
  `backend/tests/plugins/test_agent_hooks.py::test_a_toolset_tool_clashing_with_an_earlier_plugin_is_dropped_with_a_warning`
  failed to activate the `mcp-tools` fixture (`Client failed to connect: Failed to initialize server session`),
  hitting `MCPToolset`'s default 5-second `init_timeout` while spawning `server.py`. Passed in
  isolation (4.02 s). Untouched by this milestone; no timeouts or assertions were relaxed.

- **Session scroll-fill tests under parallel Chromium load (2027-01-02).** During scoped
  `make check` on Pixal with parallel Vitest browser files running,
  `app/src/lib/components/session-thread.svelte.test.ts` failed
  `filling_waits_while_the_learner_scrolls_and_then_finishes_on_its_own` (`expected 3 to be +0`)
  and `a_reply_streamed_during_a_fill_arrives_filled_and_nothing_is_emptied`
  (`expected 2 to be +0`) at `expect.poll(waiting).toBe(0)` (1 s default poll timeout). All 53
  tests in the file passed in isolation (1.21 s and 0.61 s) and in the subsequent scoped frontend
  run. In that run, `app/src/lib/components/ui/message-scroller/measure-rows.svelte.test.ts`
  failed `idle_measurement_waits_while_the_learner_scrolls_and_then_resumes` and
  `a_smooth_scroll_in_flight_pauses_measurement_even_while_autoscrolling` at `expect.poll(...)`,
  then passed 3/3 in isolation (549 ms and 184 ms). Both files are untouched by this milestone;
  no timeouts or assertions were relaxed.

Open problems found along the way. Each is fixed or decided before the milestone that touches it
merges.

- **One closed note editor stays in memory (2026-12-30).** Milkdown keeps the last editor it
  made, about 700 DOM nodes. It does not add up: a second and third pass keep the same number.

- **Two tests that failed only under load (2026-12-30), both fixed in the test.** In
  `make check AREA='shell session'` on Pixal at load about 5, `test_a_proposal_is_decided_only_once`
  hit the 3 s turn deadline: the first MCP toolset of a process imports `fastmcp` and
  `pydantic_ai.mcp` for about 1.5 s inside the turn (0.08 s once imported), and 12 busy loops made
  it fail 2 of 3 times. `proposal_context` now imports them before the turn. Other tests that start
  an MCP toolset in a turn (not seen failing) pay the same cost. And
  `a_disposed_files_controller_does_not_keep_the_page_that_closed_it` reported "function didn't
  resolve in time": its first forced garbage collection took over the 2 s poll limit, not a
  leak (60 of 60 collections cleared the page at once; a bare `abort()` still fails it). It now
  collects up to five times outside a time limit, with the same assertion; the identical test
  in `notes.svelte.test.ts` failed the same way once in a later run and got the same change.
  I could not make that GC slow on demand, so the cause rests on the poll's error path (the
  same pattern in `markdown-input.svelte.test.ts` is unchanged: it may need time, not only GCs).
- **Three flows over the 30 s limit under load (2026-12-30).** Running eight flows in one
  `make verify` on Pixal at load 6 to 8, `graph-canvas`, `settings` and `shell-layout` hit the 30 s
  test timeout; the other nine passed. Run again alone, all passed (`settings` in 24 s against 15 s
  an hour earlier, `shell-layout` in 20 s against 11 s). Alternating `dev` and
  the top-bar branch at load 4 to 6 showed no difference: `settings` 21.5 and 16.4 s on `dev`
  against 16.6 and 16.2 s, `shell-layout` 12.3 and 12.8 s against 12.7 and 13.2 s. So the load is
  the likely cause. `graph-canvas` was not compared.
- **Pixal slows down when hot (2026-12-30).** After hours of test runs by several agents the CPU
  reached 95 °C and the kernel throttled it (`x86_pkg_temp`, `intel_powerclamp`). In one full run,
  `test_ask_creates_one_thread_per_segment_and_followup_joins_it` passed its 3 s wait (normally
  0.05 s; no failure in 95 repeats, some under disk load, so the heat is likely but not proven), and
  `chat-settings-proposal` gave **Apply** 5 s while it starts an MCP server and tests it, which took
  6 to 8 s hot. That flow now waits for the answer, and is two tests, because one took 29 to 33 s
  of its 30 s even at 77 °C. Check the temperature before reading a timeout
  as a bug.
- **Load flakes found in a scoped `SLOW=1` check (2026-12-30).** One `make check AREA='terminal jobs
  session store teaching shell' SLOW=1` run on Pixal (929 s) failed four tests; all passed alone. Two used
  `proposal_context` (fixed, see the two tests above); the others:
  - `test_an_idle_conversation_is_closed` (fixed): the test read `service.conversations[session_id]`
    after the turn ended, but the 0.2 s idle timer starts inside the turn, so under load the
    conversation was already closed (`KeyError`; reproduced by shortening the timer to 0.02 s). The test
    now records the conversation when it starts.
  - `test_the_window_reconnects_to_a_backend_a_client_started` (fixed): the probe waited for the page's
    answer to `runJavaScript` with a 15 s limit inside a retry loop, and a page that is reloading never
    answers, so one attempt used the whole budget (1 failure in 4 and in 6 runs under six busy loops;
    8 of 8 after the fix). The OpenGL lines in its output are Qt's normal offscreen messages
    (`--disable-gpu`, no GL context), not the cause; a real desktop window has a GL context.
- **`job-demo` took 22-27 s of its 30 s timeout at load 8 (2026-12-31); fixed.** Both of its tests failed
  once in `make verify`, and again in two of four repeats while another suite pushed the load to 10
  (no failed assertion). The base commit and the Code demos branch took the same time, so no
  change on a branch caused it: the first test ran a real Chromium check plus the whole zoom and invert path.
  The zoom path is now its own test (`job-demo zoom`) on a seeded demo card, like the third test, with
  every assertion kept. `job-demo` runs the agent, the real check, and saving the invert choice under
  the job's own id.
- **Lesson demos are checked as top-level pages (2026-12-30).** Only Code demos are checked inside the
  sandboxed frame with the display policy. A lesson demo that uses `new Function`, an `http:` resource
  or `localStorage` passes its check and can then fail in the card (the card's frame is sandboxed and
  its page CSP forbids those). The fix is to pass `sandboxed=True` for lesson demos too and re-record
  `demo_runs.json`.
- **Flaky pinned-session test (2026-12-30).**
  `pinning_keeps_the_original_row_and_allows_renaming_from_the_shortcut` ran out of time once in an
  `AREA=shell` run on Pixal at load 5.4 (16 s, then the **Rename** click got 137 ms). It passed
  alone. Not investigated.
- **Code prompt verification (2026-12-30).** On a busy Pixal the empty verification home
  made Ubuntu zsh initialize completions before showing the prompt. The Code flow missed
  its five-second assertion. The temporary verification shell skips global completion
  initialization. The desktop shell and the assertion are unchanged.
- **Fake Codex turn timeout under parallel load (2026-12-30).**
  `test_a_retried_question_continues_the_turn_beside_a_posed_one` in `test_codex_turns.py`
  hit `test_turns.py`'s 3 s turn deadline once during a 4-worker `SLOW=1` pytest run on Pixal,
  and passed in isolation (all 9 tests in `test_codex_turns.py` pass). Same pre-existing
  pattern noted under Rewind verification below; timeout unchanged.
- **Flaky fallback-cancel test (2026-12-30).**
  `test_a_question_stays_answerable_when_the_fallback_cancel_fails[--cancel-error]` timed out once
  in a scoped run on Pixal at load 9.5. It passed alone and in the next run. Not investigated.
- **Headless start under load (2026-12-30).** `test_model_calls_keep_handshake_output_clean_*`
  in `test_sidecar.py` missed its 15 s handshake once, with Pixal thermally throttled and a second
  check running. An idle start takes 2.6 s, the same before and after the desktop split.

- **0.4.0 release checks (2026-12-24).** A rotated Drawing Pad link could reload an older send
  target before the tablet saved a new choice. Reconnect keeps the active target. On macOS,
  the signed image could still be busy after the smoke test. Detach now retries with backoff.
  A pending layout change with nothing to restore could block the question dock from preserving
  the current paragraph on resize. Only focus or a reading anchor reserves that restoration.

- **Codex races fixed for 0.4.0 (2026-12-24).** The client now waits for process exit before
  dropping the process. CI caught a late cleanup callback on startup rejection. The reader now
  unregisters the server before returning. In 6 of 80 parallel mock requests Codex 0.177.3 sent
  the tool request before response completion. The contract test checks both observed orders
  and the call IDs.

- **Fixed for 0.4.0 (2026-12-24).** A server switch during the sign-in watcher's sleep could
  send one more poll to the old server. The watcher now checks the connection again on waking.
  The regression test waits for tunnel cleanup before checking the request log.

- **Concurrent verification on Pixal (2026-12-24).** Running overlapping scoped checks and a
  browser build delayed the note editor preview's first Edit click for 19 seconds, beyond the
  15-second test budget. Run the verification commands sequentially on Pixal. The timeout and
  assertions remain unchanged.

- **Rewind verification on Pixal (2026-12-17).** Under concurrent load, `session-revert`
  exhausted the 30-second test budget even with the earlier backend (resolved by splitting the
  message and answer scenarios in `session-revert.flow.ts`). `practice-revert` failed twice in four
  runs after Cancel because scrolling to Revert or focus restoration collapsed the practice dock
  (resolved by expanding `practice-dock-bar` if collapsed before asserting the preserved draft).
  The turn coalescing test
  `test_first_update_is_live_at_once_and_later_updates_coalesce_at_25_ms` also failed once
  under load and passed five times in isolation (resolved by using a deterministic timer check).
  Under concurrent load a scripted reply also finished between rewind preview and confirmation
  in `test_a_failure_on_the_stopped_reply_is_reported_without_a_second_attempt`. The two
  stopped-reply tests now hold the stream open until the rewind cancels it. The in-flight
  extraction tests wait until rewind joins the running extraction, since a fixed delay could
  release the failed run too early and trigger a second request.
  Two fake Codex turns (dismissing a question and concluding a practice problem) hit the
  three-second test deadline during a concurrent sync and session check; all nine tests in
  `test_codex_turns.py` passed in isolation.

- **Two-column PDF notes.** When a PDF draws left and right prose on each shared baseline,
  Verstehen can join the two columns row by row. Reproduced on a six-row generated page before
  Wave 4. LearnHarness (`069a6a11`, `src/agent/subagents/pdf-markdown.ts`, `splitColumns`)
  reads each prose column in turn while keeping table cells on their row.
- **A model change during turn preparation can leave the earlier model selected for that turn.**
  LearnHarness (`069a6a11`, `src/server/chat-handler.ts`, `submissionIsCurrent`) checks the
  selected model again before accepting fresh input and returns 412 if it changed. Verstehen
  checks the input again after compaction but resolves the model again only if the role changes.
  Wave 2 preserves existing behavior. Changing it needs a matching draft-retention path in the UI.
- **Antigravity is partly checked with the real `agy`** (2026-12-11, Gemini 4 Neon, low): a
  Teaching lesson (probes, teacher handoff, plan, checks), Practice (problem, conclude, next), and
  Chat tool calls with a steer worked. Two of eight lesson replies took 2.5 and 3 minutes, with no
  tool of ours running; the cause is unknown. Several questions in one reply, images, and Stop
  remain unverified.
- **Delayed graph assertions:** a peer link with a fresh sync id can recreate a merged/deleted node as a half-node. Logical-node deletion/redirection is not represented by the current sync protocol. A reproducer is in `backend/tests/sync/test_graph_writing.py`; a protocol decision is needed.
- **Graph changes on two devices before they sync:** editing the same idea on both leaves two
  identity rows, and each device can show a different wording; an edit can bring back an idea the
  other deleted; one proposal card applied differently on both keeps both sets of changes.
- **"Send to teacher" on a failed demo replaces the composer's draft** and sends its waiting quotes
  and images with the error.
- **Vitest model-menu frame detachment remains unexplained.** One earlier scoped run failed with
  `frame.evaluate: Frame was detached`. A cold-cache, single-worker run of
  `model-menu.svelte.test.ts` passed all three tests; Vite reported that its initial scanner found
  every used dependency, with no late optimization or reload. The suspected optimizer cause is
  unproven; no dependency was speculatively prebundled and no test was weakened or retried.
  A loaded scoped run on 2026-12-28 failed the same way in `markdown-input.svelte.test.ts`
  (`typed_markdown_formats_live_and_emits_its_source`); it passed alone and in the next run.
- **Long transcript rendering.** Off-screen rows are `content-visibility` placeholders on the
  Chromium-based desktop, so layout and paint skip them, but every row's DOM nodes still mount on
  open. Confirm the open time of a long lesson on the laptop.
- **Native graph pinch on QtWebEngine is unverified.** The Chromium flows cover wheel and
  Ctrl+wheel graph zoom; a two-finger trackpad pinch in the installed app may still magnify the
  page instead of reaching the graph. Check it on the laptop.
- **Qt shell hand checks pending on the laptop:** trackpad pinch (above), dropping a folder or
  files onto the window, window flashing and the window icon on Wayland, and Task 8: process
  memory (PSS) for a demo-free lesson and a 2-demo session, and five session switches followed by
  a Chromium heap snapshot (`VERSTEHEN_DEVTOOLS=1`) for detached `SessionThread` /
  `SessionController` objects or iframes.
- **Code sessions hand checks pending on the laptop:** nvim and tmux keys, the Claude Code and
  Codex TUIs, the folder dialog on Wayland, ligatures with a real font, and that quitting leaves no
  shell or agent process. Terminals are Linux only (`setsid`, `pidfd`).
- **Sidebar slide animation (backlog, if ever wanted).** The left sidebar opens and closes at once:
  its 200 ms width slide resized the page on every frame, so a PDF beside it re-rendered and a
  terminal resized its PTY each step. A slide could come back if the page resizes only once, at
  the end. Dragging the right panel's divider over a PDF or terminal has the same per-step cost.
- **Other hand checks pending on the laptop:** session files (Wayland file and folder dialogs, a
  large textbook PDF, dark invert, text selection, and **Ask**), live external MCP servers in the
  installed app, sidebar folder drag-and-drop in the installed app, GPU terminal rendering as the
  default after a few days of use, one real ChatGPT turn on the imported "Learning SIFT" session,
  and a fresh `make verify-live` (blocked by quota since 2026-11-26).
- **Code extraction depends on each CLI's transcript format**, which is not a public contract:
  fixture tests cover the observed records, and a changed format shows *unreadable transcript*
  instead of passing silently. Claude Code deletes transcripts after 30 days
  (`cleanupPeriodDays`); what was not extracted by then is lost.
- **Node selection while the camera or physics is moving.** A click can be swallowed during
  post-drag settling, and camera movement can immediately close a newly opened node card.
  Both reproduce in the graph renderer inherited from LearnHarness.

- **`code-agent` and `code-session` flows under load on Pixal** (2026-12-02, `t3/code-agent-extraction`).
  With another worktree's tests running (load average about 7), `code-agent` failed at the sidecar
  restart ("did not print its port handshake within 15 seconds") and `code-session` at a new shell's
  prompt within 5 s; both passed in the full suite before and on a quiet rerun. Neither flow nor the
  fixture changed on that branch. The timing budgets are load-sensitive; not yet fixed.
- **Concurrent backend checks on Pixal** (2026-12-12). With several pytest suites running,
  the model-slot and MCP add/edit cases in `test_settings_proposals.py` failed. All three passed
  together in isolation. Provider startup, Antigravity restart, completion and Stop checks also
  timed out under load and passed individually. The session suite passed on rerun.
- **Sidecar startup under concurrent verification** (2026-12-11, `feat/side-chat-prompt-settings`).
  `antigravity-lessons`, `setup-dialog`, and `compaction-settle` timed out at the 15 s port handshake
  while the full backend suite ran alongside Playwright. All three passed with one Playwright worker
  after the backend run ended. On 2026-12-12, `settings-sync` also missed the handshake once
  during parallel Wave 1 work, then passed five reruns. The cause is not confirmed.
- **`test_the_window_shows_why_the_server_did_not_start` under full `make check` on Pixal.**
  It failed in two full runs on `t3/code-agent-extraction` (2026-12-02): first the probe read the page at a
  fixed 4 s while it still said *Starting Verstehen…*; the probe now waits for the starting page
  to change (up to 30 s), and the second run then hit the 60 s subprocess timeout. It passes alone,
  under a 6-process CPU load, and in the full backend suite alone (1827 passed). Pixal showed kernel
  `idle_inject` (thermal throttling) threads during the runs; the root cause is not confirmed. The
  probe now waits for the text each test expects, and the next full `make check` passed (1829).
- **`settings-sync` Vitest cases beside the backend suite** (2026-12-28,
  `t3/obsidian-notes-compatibility`). The two host-key cases timed out at 15 s while the full backend
  suite ran alongside (one text fill took 10 s). The file passed alone, and the full frontend check
  passed on its own. The time limits are load-sensitive; not fixed.
- **Graph and demo timing on Pixal (2026-12-22).** During parallel backend tests the graph
  flow reached the 30 s limit after saving the drag and the demo flow while scrolling a long
  transcript. Graph search and display preferences now have their own case. The demo scrolling
  case uses the same scripted HTML in a saved result, separate from dispatch, zoom and inversion.
  Both files retain their original assertions and time limits.
- **Sidebar timing under load (2026-12-22).** Extending `sidebar-folders` to cover archiving
  reached the 30 s limit during concurrent backend tests on Pixal. Pin, archive, reload, search
  and restore now run in an independent `sidebar-archive` flow. The browser component test
  also separates pin and rename from search recovery. The original timeouts are unchanged.
- **Claude Code reply sometimes ends in an error (2026-12-27).** `make verify-live` failed once
  with "SDK emitted data after message_stop." and a Retry after a complete Haiku reply, then
  passed 3 of 3 runs with Claude Code 2.1.358. The cause is unknown: the extra event was not
  captured. The check is in `_event` in `providers/claude_code/_transport.py`. Log the event type
  there when it happens again before changing the check.
- **Needless lesson copy after a restart (found 2026-12-27, also on `dev` before cross-device
  jobs).** While a busy lesson holds the pull cursor, another lesson's remote entries are applied.
  If the app restarts and the learner writes in that second lesson before the first sync, its old
  entries are pulled again and taken for a conflict, which creates a "(Laptop copy)".
  `_pulled_continuations` in `store/sync.py` should ignore entries that already exist locally.
- **`connection.test.ts` import timeout (2026-12-28).** Its first test, which imports the module
  dynamically, hit the 5 s limit when `make check-frontend` ran beside `make check-backend` on
  Pixal. It passed alone and in a full frontend rerun.
- **Codex sign-in test under load (2026-12-28, `t3/learnharness-import-export`).**
  `test_listing_models_keeps_codex_running_for_a_pending_sign_in` failed once in the sidechat, graph
  and providers run on Pixal; it passed five times alone and in a rerun. The error was not captured.
- **Flaky tests and flows.** Under the flake rule these are bugs, and with zero retries CI now
  fails on them: the thinking auto-close timer,
  `teaching-handoff`,
  `side-chat-reload`, `question-ask`, `job-failure-timing` (setup consumed 15 s of its 30 s
  budget under concurrent load. On 2026-12-27 the flow began copying its identical second PDF
  and starting the lesson via the API, keeping the browser assertions and timeout. It passed
  three times alone and alongside the jobs checks), `job-research-live` (30 s timeout during concurrent
  backend checks on Pixal on 2026-12-12, passed separately), `job-demo` (its `scrollTo('end')` poll timed out at
  "middle" once in a full `make verify` on `t3/code-terminal-keepalive`, 2026-12-07; it passed
  5 of 5 runs alone; again on `lh-catchup-prompts-caps-sidechat`, 2026-12-07,
  and with `graph-canvas` on `t3/pdf-content-selection-chat`, 2026-12-11;
  on loaded Pixal, 2026-12-11, it failed 3 of 3 on both `origin/dev` `138777b` and
  `feat/station-practice`), `graph-canvas`
  (30 s test timeout in the same full run; both were its first two flows and passed when rerun),
  and `question-layout-reading-position` (`before.top` read `-12.5` instead of `>= 0` once during a
  full `make verify` on `feat/files-panel-refresh`, 2026-12-10, and passed on rerun; untouched on
  that branch). On the laptop, `composer-steer`, `session-rename-delete`,
  and `question-ask` each failed with 6 local Playwright workers but passed alone; local workers
  are now capped at 3 (2026-11-21). The `session-rename-delete` fixture race is fixed on
  `reasoning-resend`: its initial Send assertion could match before the opening turn started,
  so deletion returned 409 during the turn. It now waits for the completed reply's thinking
  button before Send confirms settlement; the full 49-flow verification suite passes. On
  `t3/python315-lazy-imports`, the `composer-steer` race (steering before the opening `POST /input`
  created the live turn), the `settings-prompts` race (reloading before the `PUT .../enabled`
  response settled), the `graph-extraction` race (navigating to `/graph` before the post-turn
  `/coverage` fetch settled), the `job-recovery-reload` `/item` teardown race (switching to
  the second session via client-side sidebar navigation so `SessionList` stays mounted, waiting
  for UI settlement, and scoping any trailing old-document `/item` abort via `allowTeardownAborts`
  before `framenavigated` on `page.reload()`), the `fixtures.ts` Vite preview port collision
  race (`freePort` TOCTOU + `ready()` polling another worker's server, replaced by `--port 0`,
  per-child stdout handshake, and a persistent local upstream forwarder across sidecar restarts),
  and the duplicate probe handoff race (keeping `turn_in_flight` true via `runtime.handoff_starting`
  and deferring `turn-settled` across settlement until `start("handoff")` claims the turn or fails)
  are fixed. The `mobile-settings` race (`DELETE /api/auth/devices/...` returning `200` with an
  unread body aborted on navigation with `net::ERR_ABORTED`) is fixed by draining non-streaming
  void/status responses in `app/src/lib/api/client.ts`, the `test_sync.py` `two_backends()` race
  (background sync loops restarted by `configure()` racing with `flush_deferred`) is fixed by
  keeping the fixture's `sync_service` closed, and the `mobile-reconnect` race
  (`context.setOffline(true)` not severing an already-open loopback `/stream` socket) is fixed by
  cutting the browser-facing verify forwarder's live sockets via `setOffline` alongside
  `context.setOffline`. On `fix/plugin-timing-flakes`, the four wall-clock plugin timing
  assertions (`blocking-activate`, `slow`, `lifecycle`, `bridge`) are replaced by explicit file
  gates. On `fix/check-reveal-fast-turn`, the `teach-predict-check` fast-turn `questionArrival`
  race (jumping directly from one assistant message's question to the next message's check set
  `wasQuestion = true` and skipped the reveal gate) is fixed by requiring a matching `messageId`
  on `questionArrival`. The other timing bugs remain open. Under heavy host load (other worktrees running verify,
  load average ~13 on 4 cores) the `test_sidecar.py` handshake tests miss their 15 s timeout and
  Vitest's browser mode fails to connect to Chromium. Both passed once the load dropped
  (2026-11-21). Playwright's sidecar handshake also missed its 15 s deadline when the M10 flows
  and `make check` ran together on Pixal (2026-11-22).
- **Cold loads inside timed assertions (two fixed, 2026-12-17).** Both failed only under load and
  were reproduced with the process pinned to busy CPUs; no timeout or assertion changed.
  - `test_read_settings_exposes_non_secret_settings_and_never_leaks_credentials` timed out because
    its 3 s turn included the first import of the OpenAI SDK (529 modules, 0.7 to 1.1 s of CPU),
    made by the first ChatGPT account read. It starts no provider process. The setup now reads the
    accounts first: the turn took 0.5 s instead of 7.9 s under the same load.
  - The first test in `pdf-viewer.svelte.test.ts` spent its 10 s canvas wait on Vite transforming
    PDF.js's 1.3 MB worker for its first request (1.8 to 4 s measured). A `beforeAll` now
    opens a PDF once: the test took 2.2 s under a load that failed it before. Only the dev server
    does this; the built app serves the worker as a file.
- **Long single paragraphs stream slowly.** One huge paragraph re-parses as one block, as in LH;
  smooth sustained streaming is not established.
- **Account sign-in doesn't wake a session** waiting on background consent; the next event does.
- **Live Claude verification is quota-blocked** on 2026-11-21 until the five-hour reset at
  17:00 UTC. Full fake verification and live ChatGPT reasoning acceptance pass.
- **Laptop checks never done:** ChatGPT sign-in, Codex completed device-code sign-in and a
  >10-minute live held question with real Verstehen prompts, Claude Code discovery, the model menu,
  and a real lesson through probe, plan, teaching, research, and a demo in the installed app.
- **Small upkeep:** remove the openapi-typescript TypeScript 6 override once it supports TS 6;
  re-check the mode-watcher pre-paint write after 1.1.0; graph cards could deep-link to a message
  once the thread has message anchors.
