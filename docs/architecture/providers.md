# Providers and models

Owns where model calls go: accounts (Claude Code, Google Antigravity, Codex, ChatGPT accounts, and desktop custom endpoints), the model
catalog, the three slots and the role map, model resolution, background consent, per-call usage,
and the fake model used by tests and verify flows.

LearnHarness spec: [providers](../learnharness/providers.md).

## Code map

Backend, `backend/src/verstehen/providers/`:

| File | What it holds |
|---|---|
| `accounts.py` | `Account`, `AccountAdapter` (discover accounts, refresh the catalog, build a model, report context limits), `AccountUnavailable`, `AccountsService` |
| `resolve.py` | `ResolverService` and `ROLE_SLOT`: use the session pick when applicable, otherwise read the current model slots alone, normalize thinking levels, never fall back; `ResolutionError` carries the 503 envelope |
| `policy.py` | `ProviderPolicy.admit(purpose, account)`: foreground always; background only while the provider's switch is on |
| `catalog.py` | `CatalogModel.normalize_pick` for session picks, slot changes and dispatch, `default_thinking_level` (LH's preference order: medium, low, high, minimal, xhigh, max), context limits |
| `catalog_store.py` | `AccountCatalog` and `ModelCatalogStore`: each account's last-known safe model list in `<data dir>/model-catalog.json` |
| `service.py` | `ProviderService`: settings, the saved catalog read, the account refresh, the default Main pick |
| `usage.py` | `UsageModel`: wraps every request, saves a `usage` row per call through `UsageStore` |
| `claude_code/` | `ClaudeCodeAccountAdapter` and binary discovery (`binary.py`), plus `ClaudeCodeModel`, a plain Pydantic AI `Model` that never loads the `anthropic` SDK (`model.py`; `_messages.py`, `_response.py`, `_schema.py` for its history, reply and tool schemas) over the vendored transport (`_transport.py`, `_request.py`; see `VENDORED.md`) |
| `chatgpt/` | `ChatGPTAccountAdapter` (with each account's model list cached for the process's lifetime), the lazily loaded provider/model wrappers (`client.py`: `AccountProvider`, `AccountModel`, `catalog_model`), the browser sign-in (`ChatGPTSignInService`), the credential source |
| `antigravity/` | `AntigravityAccountAdapter` (account states, the catalog grouped from `agy`'s model list), `binary.py` (`agy` on `PATH` or `~/.local/bin`), `client.py` (`AgyProcess`: one `agy acp` process over ACP stdio, the only place that imports the `acp` package), `model.py` (`AntigravityModel`, requests without tools), `render.py` (history as a labelled transcript) |
| `codex/` | `CodexAccountAdapter` & `CodexSignInService` (private `<data dir>/codex/` `CODEX_HOME`, single `codex` account, device-code sign-in, all three slots), `binary.py` (`codex` discovery and version states), `catalog.py` (patched `verstehen-models.json` with unpatched context limits), `client.py` (one multiplexed `codex app-server` process, generation-tracked restarts), `model.py` (`CodexModel`, stateful held-call model in Pydantic AI's normal loop), `conversations.py` (explicit session-owned thread pool), `render.py` (structured Responses items & fingerprints), `errors.py` |
| `images.py` | `trim_images_to_budget` (30 MiB newest-first image budget, shared by ChatGPT, Codex and custom endpoints) |
| `credentials.py` | `CredentialsStore`: the private atomic `<data dir>/credentials.json` (0600) for ChatGPT tokens, custom endpoints and their keys, and search keys |
| `search_keys.py` | Tavily and Brave key status and storage |
| `fake.py` | `FakeAccountAdapter` and the scripted streaming model, enabled only by `VERSTEHEN_FAKE_MODEL_SCRIPT` |
| `events.py` | `log_provider_event`, raw events to the log when `VERSTEHEN_PROVIDER_EVENTS=1` |

Frontend, `app/src/lib/`: `models/catalog.svelte.ts` (`ModelCatalogState`, the one shared
catalog: read, refresh, stale-read guard), `models/favorites.svelte.ts` (device-local starred
models in `localStorage` under `verstehen-favorite-models`), `components/model-menu.svelte` (a
search field, starred **Favorites** pinned first with their account label, remaining models
grouped by account (`matchingModels`), the scope line, and thinking-level buttons when the model has
levels; shared by the composer, Settings, and setup), `components/model-controls.svelte`
(popover, shortcuts, which target a pick writes and the scope it shows; `tabs={false}` with
`saveMain` is Settings' slot picker, which saves Main as soon as it is picked; a failed save shows
"Not saved" and the trigger keeps the last saved pick),
`models/picks.ts` (pure selection rules, including which accounts serve a session kind), `components/settings-models.svelte` (slot pickers and the
manual refresh), `components/settings-accounts.svelte`, `components/codex-account.svelte` (shared by Settings → Accounts and Settings → Sync), `components/setup-dialog.svelte`.

## How it works

- **Slots and roles.** Three slots: strong, cheap, vision. Roles map to them as in LH: prober,
  teacher, side questions → strong; researcher, demo builder, extractor, auditor, title,
  note edit → cheap; visual maker, PDF reader → vision. No slot means 503
  `models_not_configured`, which opens the setup dialog. `resolve(role)` follows this map;
  `resolve_slot(slot, session)` takes the slot directly, for Inline Notes AI's `Cheap / Main` choice.
- **Sessions own their model.** A session is created with an explicit pick or stamped from the
  strong slot. An older session with no pin resolves the current strong slot. In the composer menu
  the Main tab changes the session, Cheap and Vision change the global slots, and only **Set as
  default** writes the strong slot; Settings → Models and the setup dialog write the slots
  directly. Settings → Models has one picker per slot, the same menu without slot tabs.
- **Model identity.** `ResolvedModel.identity` builds `store.model_identity.ModelIdentity` from
  the requested model's `system` and `model_name`, rather than API-reported response names.
  Projection and estimates use it to match saved thinking to the current model.
- **Reading the catalog is separate from refreshing it.** `GET /api/models` returns the saved
  catalog and slots at once and never contacts an account. `POST /api/models/refresh` (`?force=true`
  drops cached lists first) discovers every adapter concurrently and each account saves its own result
  the moment it finishes, so a slow account never holds back another or the display. The UI starts a
  plain refresh after the first read (app launch) and re-reads the saved catalog while one runs.
  Opening a model menu only re-reads the saved catalog; At `cb25c8e` LearnHarness's
  `GET /api/models` refreshes the connection catalogs on every read over static metadata; v0.7.0
  (`1cfb7ea2d`) adds persisted pi.dev metadata refreshed only by an explicit `POST`, with `GET` still
  refreshing the connections. Settings → Models
  (on open and by its button) and successful sign-in start refreshes. An older refresh cannot
  overwrite results or prune discovered accounts after a newer one starts; the UI reports the
  newer refresh's outcome for the older request. A refresh reports a failed final read of the saved
  catalog instead of success. Setup shows model selection as soon as any account lists a model and
  asks to connect a provider only after a refresh finished with none and no account failed. With
  no models, a failed read or refresh, or an account with a `refresh_error`, shows the failure with
  Retry and Open Settings instead. Setup's slot draft starts as the saved slots (derived, so a
  fresher read applies) and becomes the learner's own copy at the first edit.
- **The saved catalog is display only.** Each account entry holds its safe `Account` metadata and
  model list, `refreshed_at`, and `refresh_error`; credentials never enter it. A transient failure
  (`state: unavailable`) keeps the last list and sets `refresh_error`, also on first discovery when
  there is no list to keep; an unusable account
  (`needs_sign_in`, `not_installed`, `too_old`) drops its models and takes the new state. The
  resolver, the default Main pick, and every settings write validate against the account itself, never this
  file. Removing or signing in again calls `ModelCatalogStore.forget`, which deletes the entry and bumps
  that account's epoch so a refresh already in flight cannot save its older result; a refresh also drops
  accounts discovery no longer reports. An unreadable file reads as empty.
- **Resolution is fresh every request** and never falls back. An unusable pick returns 503
  `model_unavailable` with the reason; Send keeps the draft and opens the menu.
- **Background consent** is one switch per provider, Claude Code, Antigravity, and Codex included, on by default. The
  policy is asked *before* automatic input is added (wake turns, context updates, workers,
  extraction), so nothing has to be staged and rolled back as in LH. At dispatch the ChatGPT
  credential hook checks only the account itself (it still exists, wasn't replaced, and its
  ChatGPT plan usage is approved); it does not re-read the app's background switch.
- **Automatic input is saved before dispatch.** Wake markers are saved with the write-ahead input,
  and mid-run context updates join the turn's entries before the provider call, so a failed
  request still settles them. A Retry then delivers it once. This is the decided behavior.
- **Claude Code** uses the installed `claude` (PATH, then LH's known folders). States:
  `not_installed`, `too_old` (below 2.1.259), `untested`, `tested` (2.1.327). Models `opus`,
  `sonnet`, `haiku`, `fable`, with versioned display names read from CLI init metadata (falling back
  to `Claude Opus` / `Claude Sonnet` / `Claude Haiku` / `Claude Fable`). The system prompt is only our instructions, and our code always passes the
  full lockdown options (including `permission_mode="default"` so a user's `defaultMode` cannot break sessions). Context limits come only from the CLI's runtime report. Version
  detection accepts four-part and `claude`-prefixed versions. Claude accepts only `[a-zA-Z0-9_-]` in tool call ids, so `_messages.py` sends any other id (ChatGPT's and imported lessons' `call|item`) as a hash of it, the same for the call and its result; valid ids and the stored history are unchanged. A refusal ends the stream with its
  `stop_details` category and explanation, ahead of any later result or process error. An `error`
  event that cuts a reply short fails it with the provider's message, and a passed idle or total
  deadline says which. The Claude Code login is personal use only; Verstehen is never distributed
  with it.
- **ChatGPT** uses Pydantic AI's `openai-chatgpt` provider: browser OAuth on the loopback port
  1455, one pending sign-in at a time, five-minute expiry. Models come from the account's
  `/v1/models`. The adapter accepts visible `models` entries and the public API's `data` list,
  which uses the model ID as its display label. It skips known incompatible families (embedding,
  moderation, media, realtime, Chat Completions search and legacy completions).
  Pydantic AI's resolved profile supplies
  thinking levels, image support and context window, and shapes each request; missing pricing
  data never hides a model. A `gpt-N.M-<family>` model Pydantic AI doesn't know as reasoning
  uses its family's newest known version (`gpt-6.3-astra` resolves as `gpt-6.2-astra`).
  A stateless request keeps its newest images within 30 MiB and replaces
  older ones with a note; an HTTP 413 surfaces as "request too large", and a reached usage
  limit as "Your ChatGPT usage limit is reached". Any other failure logs the provider error and
  shows "could not be reached". A refused login renewal (any 4xx except 429 from the token endpoint)
  marks the account "sign in again" and logs OpenAI's error code; server errors, 429, and network
  failures stay retryable. The list is cached per account
  (one shared fetch per miss, failures not cached) and used by every refresh and every resolution;
  sign-in, removal, unavailability, or a model-call API error drops it, and the Settings → Models
  refresh button forces a fetch (`POST /api/models/refresh?force=true`). Each account has its own
  refresh lock; the dispatch hook checks the account still exists, has consent, and wasn't
  replaced. `ResolvedModel.session_settings(session_id)` attaches HTTP header `session_id` and
  `openai_prompt_cache_key` on ChatGPT session turns and Side Chat answers for sticky prompt-cache
  routing.
- **Google Antigravity serves Main, Cheap, and Vision (`session_kinds = None`).** The account
  (id `antigravity`) runs the installed `agy acp`; Main, Cheap, and Vision all accept it,
  including Chat settings proposals, and Antigravity alone can complete model setup.
  States: `not_installed`, `untested` until the first model listing, then
  `ready`, or `needs_sign_in` when `agy` refuses `session/new` for authentication; no process runs
  at app start. The catalog groups `agy`'s `<model>-<level>` ids into one model with thinking levels;
  models are not priced and accept images. Target admission checks account metadata before
  fetching models, including unavailable accounts; Chat settings proposals carry the same metadata.
  Startup has a 30-second deadline; requests have a 10-minute total deadline.
  The ACP write observer tells steering when a prompt has been sent, even while the reply is pending.
  An ACP initialization error becomes an account refresh error, so other accounts still refresh.
  A successful refresh saves the post-handshake account state with its models.
  Verstehen never reads `agy`'s login: it only runs
  the unmodified harness and speaks ACP to it. Where the system has no keyring (a headless
  server), `agy` keeps its login in `~/.gemini/antigravity-cli/antigravity-oauth-token`;
  `link_login` links that one file into the private Gemini folder so `agy` can find it. Session turns are run by `agy` itself (see
  [session](session.md)); `AntigravityModel` answers requests without tools (compaction, side
  questions, titles, note edits) one-shot in a fresh process, and answers requests with function or
  output tools (workers, extraction, auditing, syllabus coverage) by registering ephemeral MCP tools
  on `/api/antigravity/mcp` and holding MCP `tools/call` open across Pydantic AI's tool loop until
  `async with model:` exits. The model menu lists it for Main, Cheap, and Vision in all session
  modes and Settings → Models. Fake-script mode
  adds it only when `VERSTEHEN_AGY_COMMAND` names a (fake) `agy`. Offline pytest blocks host `agy`
  and Claude discovery; fake-Antigravity UI flows also prepend a private, version-only fake Claude
  so opening Accounts cannot probe the installed CLI.
- **Codex (`codex app-server`) serves Main, Cheap, and Vision (`session_kinds = None`).** The single
  account (`id = "codex"`) runs the host-installed `codex` binary (PATH plus standard folders;
  minimum `0.177.3`, `untested` warning above tested) against an isolated private
  `<data dir>/codex/` (`CODEX_HOME`, `cli_auth_credentials_store="file"`, protected from learner
  file tools). Sign-in uses `chatgptDeviceCode` (`api/codex.py` and `api/server_setup.py`), keeping
  Verstehen separate from `~/.codex` and requiring no SSH tunnel for `--server`; checking
  `auth.json` existence (never reading it) keeps Codex from starting when signed out. Listing
  models (the app-launch refresh included) starts Codex and stops it again unless a thread, a request,
  or a pending sign-in still uses it; after a lesson uses Codex, it keeps running until the app closes
  or a later listing finds it unused. One shared
  generation-tracked `codex app-server` process multiplexes all ephemeral threads with a locked-down
  config (`environments: []`, `agents.enabled=false`, `features.hooks=false`,
  `tool_output_token_limit=200000`, `web_search="live"` only when `WebSearchTool` is active) and a
  patched `verstehen-models.json` (`tool_mode="direct"`, `use_responses_lite=false`,
  `supports_parallel_tool_calls=true`, `872_000` context window to suppress Codex auto-compaction
  while keeping unpatched `context_window × effective_context_window_percent` for Verstehen’s own
  display and compaction). The client waits for process exit before removing a stopped server.
  A tool request and raw response completion can arrive in either order. The model waits for both.
  `CodexModel` runs inside Pydantic AI’s normal loop: it holds
  `item/tool/call` open for tool execution and deferred questions, enters Main threads in a
  30-thread pool keyed by `conversation_id=session_id` (and never pools worker, extraction, title,
  side-chat, or compaction threads, which close on `async with model:` exit), reseeds via
  `thread/inject_items` (retrying once without reasoning on `invalid_encrypted_content` and trimming
  images at 30 MiB), and fails streamed lesson turns with Retry if a connection drops after text has
  already appeared (while letting non-streamed background calls retry invisibly). Fake-script mode
  exposes Codex only when `VERSTEHEN_CODEX_COMMAND` is set; offline pytest blocks host `codex`
  discovery via `no_real_codex`.
- **Live voice** uses the signed-in Codex account independently of the lesson model.
  `codex/live.py` starts a separate ephemeral thread with no Verstehen tools, no web search
  and no Codex startup context. The experimental V3 `thread/realtime/start` call carries a WebRTC
  offer, voice instructions and redacted lesson and Side Chat context. On 0.180.0, client-managed
  handoffs suppress the internal Codex turn's output. Codex still routes the delegation to that
  turn, which can consume allowance. Verstehen handles the delegation once in Side Chat.
  `appendText` with developer role carries quiet updates and `appendSpeech` returns the consultation
  to the voice model. The app-server protocol exposes no dedicated Live usage report. Cleanup stops
  realtime, interrupts pending work and unsubscribes. See [Live voice](sidechat.md#live-voice).
- **Context limit:** the runtime report, then Pydantic AI's model data, else unknown. The user never
  enters it.

## Data and events

- Settings: `models` (strong, cheap, vision), `background` (per provider); session columns hold the
  session's pick. Appearance is not a backend setting (mode-watcher localStorage).
- Tables: `usage`, one row per billed call, keyed by an app-generated request id.
- File: `model-catalog.json` (0600, atomic) holds the saved catalog; it syncs nowhere.
- Credentials: `credentials.json` only; never in SQLite, never returned unmasked.

## Custom endpoints

`providers/custom/` adapts each saved endpoint to a separate `custom:<uuid>` account. The
desktop `/api/accounts/custom` routes edit a private atomic record in `credentials.json`
containing the address, optional key, typed model IDs, discovery snapshot, model selection, and
corrections.
The settings component receives only the key's presence. The routes refuse server mode.
Requests use direct HTTP connections and omit OpenAI environment headers.

Adding or saving probes `GET <base>/models` with a 15-second, 8 MiB, 10,000-row limit.
Authentication failures, redirects, and limit violations prevent saving. Other failures
can fall back to typed IDs and, at the same address, the last discovery snapshot. A list
without any context size is completed from `GET <base>/models?client_version=1`, the
Codex-format list where CLIProxyAPI reports sizes; its failure is ignored. A change
of address drops the saved key and corrections. Corrections can be saved offline.

New endpoints with at most ten models enable every model. Larger lists enable only typed IDs.
A saved record with an absent or null selection enables all models, including ones discovered on
later edits at the same address. Explicit selections keep IDs still listed and enable newly typed
IDs. Changing the address applies the new-endpoint defaults.

Enabled models appear in Main, Cheap, and Vision menus. Existing picks can use any listed model,
and every model is unpriced. Context comes from a
correction, reported metadata, or the 8,192 default. Small contexts reserve at most half
for compaction. Thinking support comes from reported metadata or a correction. Dispatch uses
a conservative Chat Completions profile and identifies responses by a stored reasoning identity and model. Editing the address rotates
the reasoning identity while keeping saved picks. There is one background
consent switch and no native web search. Changes invalidate the endpoint's catalog entry and
the UI coalesces background refreshes and reuses other providers' caches.
Dispatch always resolves against the current endpoint record. Settings uses a
searchable checklist with All and Enabled views and up to 100 matching rows. Clicking a model
opens its context and thinking settings, and unsaved context corrections survive filtering,
collapsing, and changing the enabled selection. Selection changes appear immediately and save
serially per endpoint, continuing after the learner leaves Accounts. If a save fails, the open
checklist restores the last confirmed selection.

## Traps found in M1–M9

- **Passing `sdk_options` replaces the vendored adapter's lockdown defaults.** Always pass all of
  them (`tools=[]`, `max_turns=1`, `setting_sources=[]`, `skills=[]`, `strict_mcp_config`,
  `no-session-persistence`).
- **A saved catalog must never feed dispatch.** Showing a model the account no longer offers is
  harmless; resolving it would not be. Validation stays on the adapters.
- **The menu's list keeps one size.** The model list is fixed at `min(17rem, 42vh)` inside a `24rem`
  menu (`SetupDialog` uses `32rem`) and scrolls inside, so searching or changing slot cannot resize
  it; the thinking strip appears only for a model with levels. Component tests run without Tailwind,
  so the width is checked in the `mobile-lesson-turn` flow.
- **Claude Code has no native web search through the adapter.** With the search engine set to
  Native, Claude Code research uses Tavily, then Brave; an explicitly chosen keyed engine is used
  as chosen.
- **Fake-script mode exposes the fake and desktop custom adapters**, with Antigravity and Codex
  available only when explicitly configured for the run.
- **ChatGPT reasoning needs its Responses item id and encrypted signature** to be replayed as
  reasoning. Both are saved and resent only to the same provider and model ([session](session.md)).
- **The real sign-in and Claude Code discovery were never checked on the laptop.** Open; see the
  [roadmap](../roadmap.md).
