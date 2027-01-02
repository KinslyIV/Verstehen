# Patterns

The one example to copy for each recurring pattern. Agents copy what they see, so each pattern has
exactly one reference. When a pattern is replaced, the old one is deleted everywhere and this list
is updated in the same commit.

| Pattern | Reference to copy |
|---|---|
| Function docstring | [`request_refusal`](../backend/src/verstehen/api/access.py) |
| Class responsibility description | [`SessionService`](../backend/src/verstehen/session/sessions.py) (role and API/store/runtime boundary; add only when needed) |
| Architecture area doc | [`architecture/session.md`](architecture/session.md): what the area owns, a code map, how it works, data and events, collaborators, traps |
| Custom check | [`tools/check_migrations.py`](../tools/check_migrations.py) |
| Test | [`test_edited_migration_fails`](../tools/tests/test_check_migrations.py) |
| Account adapter | [`providers/accounts.py`](../backend/src/verstehen/providers/accounts.py) (`AccountAdapter`; app-owned adapters discover safe account data, refresh their catalog (`forget_models()` drops any cached catalog; a no-op for uncached adapters), build a model, and report runtime context limits; unavailable refresh/build raises `AccountUnavailable(reason, state)`, mapped to `ResolutionError` by resolution or account state/reason by catalog) |
| Default thinking level | [`providers/catalog.py`](../backend/src/verstehen/providers/catalog.py) (`default_thinking_level`; first supported entry in LearnHarness’s preference order, shared by account adapters and SDK defaults) |
| Model resolution | [`providers/resolve.py`](../backend/src/verstehen/providers/resolve.py) (`ResolverService`; resolve fresh slots/session picks, normalize supported thinking levels, no fallback) |
| Extraction service | [`graph/extraction_service.py`](../backend/src/verstehen/graph/extraction_service.py) (`ExtractionService`; source single flight, serial batches, FIFO audit/merge, injected admission and notifications) |
| Teacher prose selection | [`teaching/prose.py`](../backend/src/verstehen/teaching/prose.py) (`teacher_prose`; ordinary text and successful `send_to_user`, shared by side chat and coverage) |
| Per-call model accounting | [`providers/usage.py`](../backend/src/verstehen/providers/usage.py) (`UsageModel`; wraps both request paths and saves `RequestUsage` through `UsageStore`; raw adapter events use `log_provider_event`) |
| Store module | [`store/settings.py`](../backend/src/verstehen/store/settings.py) (`SettingsStore`; `read`/`write` use typed defaults and whole top-level fields; `get`/`set` are for prompt switches; typed settings always use `write`) |
| Append-only entry store and validated payloads | [`store/entries.py`](../backend/src/verstehen/store/entries.py) (`EntriesStore`; session imports entry models directly) |
| Prompt composition | [`teaching/prompts.py`](../backend/src/verstehen/teaching/prompts.py) (`compose_instructions`) |
| Turn preparation | [`session/turns.py`](../backend/src/verstehen/session/turns.py) (`TurnService.start` calls each step directly and returns early on refusal) |
| Service/store naming | `SessionService` / `TurnService`; `session_service` / `turn_service`; `sessions_store` / `entries_store` / `settings_store` (see [`app.py`](../backend/src/verstehen/app.py)) |
| Session runtime and replay | [`session/runtime.py`](../backend/src/verstehen/session/runtime.py) (`SessionRuntime`, `TurnRun`) |
| Session compaction | [`CompactionService`](../backend/src/verstehen/session/compactions.py) reserves one runtime task under the session lock. [`compaction.py`](../backend/src/verstehen/teaching/compaction.py) owns cut and summary logic. [`EntriesStore.append_compaction`](../backend/src/verstehen/store/entries.py) saves the checkpoint and usage together. |
| SSE route | [`api/sessions.py`](../backend/src/verstehen/api/sessions.py) (`stream_session`, `turn_frames`) |
| API route | [`api/sessions.py`](../backend/src/verstehen/api/sessions.py) (`get_session`: one service call, map typed result to HTTP; operations live in `SessionService` in `session/sessions.py`) |
| Migration | [`0001_settings.sql`](../backend/src/verstehen/store/migrations/0001_settings.sql) |
| Backend test | [`test_health_ok_with_token`](../backend/tests/shell/test_api.py) |
| Component test (Vitest browser mode) | [`enter_sends_but_shift_enter_keeps_a_newline`](../app/src/lib/components/composer.svelte.test.ts) |
| Lesson route-group layout | [`(lesson)/+layout.svelte`](../app/src/routes/(lesson)/+layout.svelte) owns shell state and renders page children; settings stays outside the group. |
| Lesson component test harness | [`lesson-test-harness.svelte`](../app/src/routes/lesson-test-harness.svelte) wraps a page in the lesson layout. |
| Plugin (backend, frontend, settings, agent tool) | [`fixtures/plugins/hello`](../backend/tests/fixtures/plugins/hello/dist): one exposed function, a teacher tool, a view, sidebar and session actions, and a settings page; the verify flows copy it with `test.use({ plugins: ['hello'] })`. Authors: [plugin authoring](plugin-authoring.md). |
| Verify flow | [`shell-layout.flow.ts`](../app/verify/shell/shell-layout.flow.ts) |
| Fake-model script | [`session-new-and-stream.json`](../app/verify/scripts/session-new-and-stream.json) streams replies. Optional first-reply `title` feeds `fake-title` independently. `ScriptReply.usage` specifies token counts. A summary consumes the next lesson reply. |
| API client function | [`getSession`](../app/src/lib/api/client.ts) (generated types stay behind the client; JSON and SSE are same-origin; remote mode adds the bearer header) |
| Assistant markdown | [`assistant-message.svelte`](../app/src/lib/markdown/assistant-message.svelte): Streamdown top-level blocks with stable child props; each block uses the unified pipeline, sanitized HAST nodes, and app-owned controls inside official Message. |
| Renderer browser evidence | [`markdown.svelte.test.ts`](../app/src/routes/markdown.svelte.test.ts): complete and streaming fixtures, dark/light screenshots in `app/markdown-output/`; T4 adds real-thread verification. |
| Session controller | [`session/controller.svelte.ts`](../app/src/lib/session/controller.svelte.ts): send, bounded conflict wait, replay, one recovery, append-only adoption, and saved question actions; UI consumes rune state. |
| Lesson component | [`session-thread.svelte`](../app/src/lib/components/session-thread.svelte): mount the controller, dispose its requests, compose official UI with app-owned entry rendering. |
| Qt code under test | [`test_the_window_loads_the_app_with_the_token_cookie`](../backend/tests/shell/test_desktop_shell.py): pytest never imports PySide6; the test runs [`desktop_probe.py`](../backend/tests/shell/desktop_probe.py) in a subprocess with `QT_QPA_PLATFORM=offscreen` and reads its JSON result. |
| WebSocket route | [`api/terminal_ws.py`](../backend/src/verstehen/api/terminal_ws.py) (`terminal_websocket`: `websocket_refusal` before `accept`, a sender and a receiver task, close codes) |
| Qt-thread bridge | [`desktop/folder_picker.py`](../backend/src/verstehen/desktop/folder_picker.py) (`DesktopFolderPicker`) and [`demo_runner.py`](../backend/src/verstehen/desktop/demo_runner.py): a queued signal runs on the Qt thread, an asyncio future carries the result back with `call_soon_threadsafe`. The server process reaches it through [`native_host.py`](../backend/src/verstehen/desktop/native_host.py) and [`window_link.py`](../backend/src/verstehen/desktop/window_link.py). |
| Demo runner contract | [`demo_runs.json`](../backend/tests/fixtures/workers/demo_runs.json): one fixture list that [`test_demo_runners.py`](../backend/tests/jobs/test_demo_runners.py) runs against both `DemoRunner`s, so Playwright and QtWebEngine agree on `DemoRunResult`. |
| Single-choice dropdown | Use [Select](../app/src/lib/components/ui/select/select.svelte) with string options, a value, and an `onValueChange` handler. Use `ctx.ui.mountSelect` for plugin DOM. The repository checks both paths for native dropdowns. |
| Model selection UI | [`model-menu.svelte`](../app/src/lib/components/model-menu.svelte) is the controlled account/model/level view shared by composer, Settings, and setup; [`model-controls.svelte`](../app/src/lib/components/model-controls.svelte) owns popover, shortcut, session/global/default writes. Pure selection rules live in `models/picks.ts`. |
| Account settings UI | [`settings-accounts.svelte`](../app/src/lib/components/settings-accounts.svelte) owns account actions and process-status polling; reused in Settings and setup's nested Settings dialog. Polling timers are disposed on unmount. |
| Live teaching tool display | [`response-prose.ts`](../app/src/lib/teaching/response-prose.ts) pairs assistant parts with the ordered results on response completion. The controller adopts the saved record over the live entries. |
| Model-authored question content | [`tool-content.svelte`](../app/src/lib/questions/tool-content.svelte): recover source escapes at presentation and render with the shared Markdown pipeline. |
| Deferred heavy import | [`providers/chatgpt/adapter.py`](../backend/src/verstehen/providers/chatgpt/adapter.py): import the heavy library inside the function that uses it, and annotation-only names under `if TYPE_CHECKING:`; a module that subclasses a heavy class (like `chatgpt/client.py`) is itself imported only inside functions. [`test_startup_imports.py`](../backend/tests/shell/test_startup_imports.py) checks that no heavy module loads at server start or behind the desktop window. |
| Pan/zoom surface | [`pan-zoom.svelte.ts`](../app/src/lib/components/pan-zoom.svelte.ts) (`PanZoom`) and [`zoom-controls.svelte`](../app/src/lib/components/zoom-controls.svelte): shared cursor-centered wheel zoom, drag-to-pan, and floating Zoom out / Fit / Zoom in controls used by live/expanded Plan diagrams and expanded Mermaid diagrams. |
| Aborting a request | [`ABORTED`](../app/src/lib/abort.ts): pass it to every `abort()`. A bare `abort()` records the caller's stack, which keeps a closed lesson's DOM in memory; ESLint refuses it. |
