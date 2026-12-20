# `codex app-server` Provider (Main, Cheap, Vision)

## Overview

**What changes.** Add **Codex** (`codex app-server`, `kind = "codex"`) as a new provider alongside
the existing ChatGPT, Claude Code, and Antigravity accounts. One shared `codex app-server` process
multiplexes **all three slots** (`session_kinds = None`: Main, Cheap, and Vision — Teaching,
Practice, Chat, Side Chat, Compaction, all 4 background workers, Graph extractor/auditor, and
Titles) through a single stateful Pydantic AI `Model` (`CodexModel`). Native web search works for
Research jobs. Existing `providers/chatgpt/` is unchanged.

**Structure afterwards.**

```text
TurnService (Main, SideChat, Compaction) ──┐
                                           ├──► UsageModel / AdmittedModel ──► CodexModel
Jobs (Research/Demo/Visual/PDF)            │      (existing Pydantic AI loop)       │
Graph (Extractor/Auditor) · Titles ────────┘                                        ▼
                                                                          CodexClient (1 process,
                                                                          private CODEX_HOME,
                                                                          generation-tracked)
                                                                                    │ stdio JSON-RPC 2.0
                                                                                    ▼
                                                                            codex app-server
```

**What the user notices.**
- A new **Codex** account in **Settings → Accounts** (one private sign-in via device code on
  desktop and `--server`, with a `background.codex` toggle).
- Codex models appear in Main, Cheap, and Vision pickers (and can complete initial setup on their
  own), with native web search for Research.
- Lessons, Practice, Chat, Side Chat, Compaction, background jobs, Graph extraction, and Titles all
  work through the normal Verstehen UX.

**Non-obvious effects.**
- **Empty SQLite migration** (`0025_codex_background.sql`): `background.codex` is added to synced
  `BackgroundSettings` (`extra="forbid"`), so laptop and paired peers must update together before
  syncing.
- **Shared crash domain:** One `codex app-server` process (~103–178 MB RAM) serves all active Codex
  work; a crash fails active lessons (recoverable via Retry) and active jobs/extraction normally,
  and restarts lazily on the next request (~0.15 s).
- **Version sensitivity:** Depends on `experimentalApi`, `experimentalRawEvents`, and a patched
  `model_catalog_json`; guarded by minimum version `0.177.3`, `untested` warning above tested, a
  fail-closed startup self-check, and an offline contract test.
- **Not in v1:** No plan-limits UI, no fast `priority` tier, dictation stays excluded per
  `docs/roadmap.md`. LearnHarness has no Codex app-server provider; this is a Verstehen-only
  difference recorded in `docs/decisions.md`.

## Decisions

| Topic | Decision |
|---|---|
| Coexistence | Keep `providers/chatgpt/` untouched; add `kind = "codex"` alongside it |
| Slots | All three slots (`session_kinds = None`: Main, Cheap, Vision) |
| Processes | One shared `codex app-server` process per app (client structured to allow splitting later) |
| Login & home | Private `<data dir>/codex/` (`CODEX_HOME`, protected from learner file tools), single fixed account id `codex`, `chatgptDeviceCode` sign-in on desktop and `--server` |
| Binary & version | Host-installed `codex` (`PATH` + standard folders), min `0.177.3`, `untested` warning above tested, fail-closed startup/version self-check |
| v1 extras | Native web search (`web_search="live"`) only; no plan-limits UI, no fast mode, dictation stays excluded |
| Stream drop after text | Lessons: fail turn with Retry (retry invisibly only before any text streams). Workers/extraction/titles: let Codex retry invisibly and read final raw message |
| Turn loop | Stateful `CodexModel` in the normal Pydantic AI loop (no `codex_turn.py`, no MCP server, no hooks) |

## Verified Configuration (`codex-cli 0.177.3`)

- **`initialize`:** `capabilities: {experimentalApi: true, optOutNotificationMethods: ["item/completed"]}`;
  asyncio stdout stream limit **64 MiB**.
- **Patched `model_catalog_json`** (copied from `codex debug models`, stored in
  `<data dir>/codex/verstehen-models.json`, regenerated on Refresh models and whenever
  `codex --version` changes):
  - Per model: `tool_mode="direct"`, `multi_agent_version=null`, `apply_patch_tool_type=null`,
    `experimental_supported_tools=[]`, `supports_parallel_tool_calls=true`,
    `use_responses_lite=false`, and raised `context_window` / `max_context_window` (`872_000` if
    contract test confirms no compaction at 300k, else `1_000_000_000`).
  - Preserve the **unpatched** `context_window × effective_context_window_percent` for Verstehen’s
    own context display and compaction threshold (never display Codex’s `modelContextWindow`).
- **`thread/start`:** `ephemeral: true`, `environments: []`, `sandbox: "read-only"`,
  `approvalPolicy: "never"`, empty private `cwd` (`<data dir>/codex/empty-cwd`), `baseInstructions`
  (from `instructions` + leading `SystemPromptPart`s), `dynamicTools` (registered tools only),
  `experimentalRawEvents: true`.
- **`thread/start.config`:**
  - `agents.enabled=false`, `tools.experimental_request_user_input.enabled=false`,
    `tool_output_token_limit=200000`
  - `web_search="live"` when `WebSearchTool` is in `params.native_tools`, else `"disabled"`
  - `project_doc_max_bytes=0`, `skills.include_instructions=false`, `skills.bundled.enabled=false`
  - `include_permissions_instructions=false`, `include_environment_context=false`,
    `include_apps_instructions=false`, `include_collaboration_mode_instructions=false`
  - `features.*=false` for: `shell_tool`, `unified_exec`, `view_image`, `multi_agent`,
    `multi_agent_v2`, `apps`, `sleep_tool`, `image_generation`, `plugins`, `goals`, `tool_suggest`,
    `browser_use`, `computer_use`, `in_app_browser`, `memories`, `hooks`, `workspace_dependencies`
- **`turn/start`:** explicit `model`, `effort` (`low`–`max` mapped onto Verstehen’s `ThinkingEffort`,
  hiding `ultra`/`persistent`), `summary: "detailed"`.

## Core `CodexModel` Invariants

1. **Explicit conversation ownership:**
   - `session/turns.py` passes `conversation_id=session_id` to `state.agent.iter(...)`. `CodexModel`
     keys Main conversations by `(conversation_id, model, effort_if_held, instructions, tools_json, web_search)`.
   - Worker, extraction, title, side-chat, and compaction runs use `async with model:` (or
     non-pooled single-call ownership) and never enter the shared Main pool.
   - A conversation enters the pool only after its first turn starts, and is removed on any
     exception or cancellation (including during `thread/start` or `thread/inject_items`).
2. **Safe continuation & reseeding:**
   - Reuse a live thread only when projected history starts with `seen` **and** the new tail
     contains **no `ModelResponse`** (handles Codex → other model → Codex and Practice dismissal’s
     synthetic `conclude`).
   - Fingerprint tool returns by `(tool_call_id, is_success)` (binary success vs `failed`/`retried`)
     and never fingerprint normalized `problem`/`conclude` call arguments.
   - Never time-expire threads holding an open question; bound the Main pool by count (30
     oldest-first) and drop all threads on shutdown.
   - On `invalid_encrypted_content` after a reseed, automatically reseed **once** without reasoning
     items so stale/cross-login signatures never trap Retry.
   - Track cumulative image bytes per live thread using a shared 30 MiB trimmer
     (`providers/images.py`); when a thread would exceed 30 MiB, reseed a fresh thread from trimmed
     history.
3. **Rendering (`providers/codex/render.py`):**
   - Map `instructions` + leading `SystemPromptPart`s → `baseInstructions`.
   - Map `UserPromptPart` images → data URLs; `ToolReturnPart.files` → `inputImage` (and in
     `thread/inject_items` history); `ToolReturnPart(outcome in ("failed", "retried"))` and
     `RetryPromptPart` → `{success: false, ...}`.
   - Save reasoning `id`, `summary`, and `encrypted_content` with provider `"codex"`; replay with
     `summary: []` when empty, only when `resendable_thinking` matches.
4. **Fail-closed safety, timeouts, & lifecycle:**
   - Count only **our registered tool names** (never `web` namespace) as held `item/tool/call`s;
     fail the turn on any unregistered tool call (except `web` when `WebSearchTool` is active), any
     command/file-change item, or any `contextCompaction` item. Decline all unexpected server
     requests.
   - 300 s idle timeout per model step, plus a short timeout if `item/tool/call` arrives without a
     matching `rawResponseItem/completed` ("unsupported Codex version").
   - Shield and bound (~3 s) `turn/interrupt` + `thread/unsubscribe` cleanup on both Main
     cancellation and worker `async with model:` exit.
   - Generation numbers on `CodexClient` so planned restarts (model refresh / version change) let
     old threads drain while new work uses the fresh process; sign-out stops everything cleanly.
   - On `error` with `willRetry: true`: allow retry before any text streams (and always for
     non-streamed `request()` calls, reading text from the final raw message); abort and fail with
     Retry if text has already streamed to a lesson.

## Tasks

1. **Core protocol & client:** `providers/codex/{__init__, binary, catalog, client}.py`,
   `providers/images.py`, `config.py` (`VERSTEHEN_CODEX_COMMAND`), `tests/fixtures/fake_codex/`,
   `tests/conftest.py` (`no_real_codex`), unit tests + `@pytest.mark.slow` contract test against
   installed `codex` + local mock Responses API.
2. **`CodexModel` & callers:** `providers/codex/{render, model}.py`, `session/turns.py`
   (`conversation_id=session_id`), `jobs/runner.py` (`async with model:`),
   `graph/extraction_service.py` (`async with model:` + Codex error formatting), full unit &
   integration tests (including all review-caught bugs + real workers/extractor/TurnService on fake
   Codex + ChatGPT/Claude Code `async with model:` safety test).
3. **Adapter, sign-in API, migration, search, & wiring:** `providers/codex/adapter.py`,
   `providers/accounts.py`, `providers/search_keys.py`, `jobs/workers/search.py`,
   `store/settings.py`, `store/model_identity.py`, `store/migrations/0025_codex_background.sql`,
   `teaching/compaction.py`, `teaching/files/access.py`, `graph/costs.py`, `api/codex.py`,
   `api/server_setup.py`, `app.py`, and backend tests.
4. **Frontend & verify flows:** `app/src/lib/api/`, `settings-accounts.svelte`,
   `model-menu.svelte`, `setup-dialog.svelte`, `stats-bar.svelte`, `jobs/jobs.ts`,
   `jobs/dispatch-card.svelte`, `settings-sync.svelte`, `models/test-fixtures.ts`,
   `app/verify/providers/codex-lessons.flow.ts`, `app/verify/fixtures.ts`.
5. **Docs & review:** `docs/architecture/{providers,session,jobs,graph,sync}.md`,
   `docs/decisions.md`, `docs/feature-map.md`, `docs/status.md`, `docs/roadmap.md`; Opus 5.5 (high)
   review rounds until clean; full pre-PR `make check` + `make verify`.
