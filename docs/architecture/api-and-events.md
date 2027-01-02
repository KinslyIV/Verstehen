# API and events

Owns the HTTP boundary between the UI and the backend: thin FastAPI routes, the access policy, the
two kinds of event streams, and the generated TypeScript types with the one client that uses them.
Routes hold no learning logic: they validate the transport, call the service, and map its typed
result to HTTP (notes import is the one route that makes several service calls).

LearnHarness spec: [storage and events](../learnharness/storage-and-events.md#event-flow-to-the-ui).

## Code map

Backend, `backend/src/verstehen/api/`: routers grouped by area (`auth.py`, `sync.py`,
`server_setup.py`, `sessions.py`, `proposals.py`, `jobs.py`, `side_chats.py`, `graph.py`, `providers.py`,
`chatgpt.py`, `claude_code.py`, `tools.py`, `plugins.py`, `code.py` and `terminal_ws.py` (desktop and verification only, [terminal](terminal.md)), `demo_browser.py` (not mounted on the desktop), `images.py`, `stations.py`, `health.py`), `access.py`
(`authenticate_server_request`, `request_refusal`), and `deps.py` (services from `app.state`, wired
in `app.py`).

- `live.py` serves one desktop `/api/sessions/{session_id}/live` WebSocket at a time,
  with the trusted window cookie and exact origin check. The offer includes SDP, the current
  segment ID and the sharing choice. Server messages carry the answer, caption deltas, final
  transcripts and errors. A stop message or disconnect ends the call. The server acknowledges
  a normal hangup with `closed` after saving the transcript.
- `proposals.py` serves both graph and settings Apply and Dismiss routes. Session, file, job and side chat
  routes use `require_accepted` to send refusals to the app's HTTP error handler. Graph errors
  have a separate handler that keeps their response format.
- `mcp.py` checks the bearer token for the selected server before accepting a POST. Code requires
  a running agent pane. Antigravity exposes tools only for the authorized turn and request.
- The app lifespan registers cleanup in an `AsyncExitStack`. The plugin event watcher stops
  before the services it calls. If a service fails to close, the remaining callbacks still run.

The frontend client sends a JSON body when a request supplies `json`. Uploads and streams
keep their own body and response handling. `requestJson` parses the response and
`requestSettled` drains replies whose contents the caller does not need.

Frontend, `app/src/lib/api/`: `client.ts` (every request; JSON and fetch-based SSE, same-origin on the desktop and with the bearer token in remote mode) and `schema.d.ts` (generated, never edited). Generated
types stay behind the client.

## Routes

| Area | Routes |
|---|---|
| Sessions | `GET POST /api/sessions` (`POST` takes `kind`: `teach`, `practice`, or `chat`, and optional `folder_id` (400 when the folder is gone); list items carry `kind`, `pending_question`, `pending_problem`); `GET PATCH DELETE /api/sessions/{id}`; `GET …/item` (one list row, built as the list builds it; `null` once the session is gone), `GET …/coverage` (the snapshot's coverage alone), and `GET …/stats` (context, cache hit rate, per-turn usage, plan labels); `POST …/input`, `…/steer`, `…/dismiss`, `…/abort`; `POST …/rewind/preview` (`unextracted_count`) and `…/rewind` (optional `extract_before_revert`, default false, 409 `rewind_stale` with a fresh preview on changed history or 409 `extraction_failed` without deletion); `GET …/stream` (SSE); `PUT …/artifact-views/{entry_id}`; `POST …/settings-proposals/{tool_call_id}/apply` (`{item_ids}`) and `…/dismiss` (chat sessions; both reply `{tool_call_id, items}`) |
| Stations | `GET /api/stations` (lessons with a plan, newest first: `{session_id, title}`); `GET /api/stations/{session_id}` (the plan's stations in order with status, ideas with practice counts, problems, last practice and `resume_session_id`; the ideas no station took; every attempt on a shown idea, newest first; and the lesson's `folder_id`; 404 for a missing session, a non-teaching one, or one without a plan). Everything is derived on read ([teaching](teaching.md#station-practice)) |
| Events | `GET /api/events` (SSE) |
| Jobs | `GET /api/jobs?session=…` (also runs the local-owner recovery sweep); `POST /api/jobs/{id}/abort?session=…` for one lesson link |
| Side chat | `GET POST /api/sessions/{id}/side-chats`; `GET …/side-chats/{thread}/stream` (SSE); `POST …/side-chats/{thread}/stop` |
| Graph | `GET /api/graph`; `GET /api/graph/titles`; `DELETE /api/graph/nodes/{id}`; `GET POST DELETE /api/graph/sources` (organization actions include `set-folder-instructions`: `{id, instructions}`, at most 10,000 characters, blank clears); `PUT /api/graph/positions`; `GET PUT /api/graph/render-settings`; `GET /api/graph/costs`; `GET /api/graph/status`; `POST /api/graph/coverage/extract`; `POST /api/graph/extractions/{source}/abort`; `POST /api/graph/import` |
| Settings and models | `GET PUT PATCH /api/settings` (PATCH writes supplied fields); `GET /api/models` (saved catalog); `POST /api/models/refresh` (`?force=true` drops cached lists; 204); `POST /api/settings/default-model`; `PUT /api/settings/models/{slot}` changes one slot |
| Prompt overrides | `GET /api/prompts`; `PUT DELETE /api/prompts/{path}/override`; `PUT /api/prompts/{path}/enabled` (replies `{enabled}`, the stored switch) |
| Accounts | `GET /api/accounts/claude-code`; `GET POST /api/accounts/chatgpt`; `GET /api/accounts/chatgpt/sign-in/{id}`; `POST /api/accounts/chatgpt/{account}/sign-in`; `DELETE /api/accounts/chatgpt/{account}`; `GET DELETE /api/accounts/codex`; `POST /api/accounts/codex/sign-in`; `GET DELETE /api/accounts/codex/sign-in/{id}` |
| Auth | `POST /api/auth/pairing-code`; `POST /api/auth/pair`; `GET /api/auth/devices`; `DELETE /api/auth/devices/{id}` (server mode only; `404` otherwise) |
| Sync | `POST /api/sync/push`; `GET /api/sync/pull`; `POST /api/sync/images/{sha256}.{ext}` (server mode only; `404` otherwise); `GET /api/sync/status`; `POST /api/sync/now` (laptop mode; `404` in server mode) |
| Server setup | `GET POST /api/server/install`; `POST /api/server/trust-host`; `POST /api/server/connect`; `POST /api/server/disconnect`; `GET /api/server/accounts/claude-code`; `GET POST /api/server/accounts/chatgpt`; `GET /api/server/accounts/chatgpt/sign-in/{id}`; `DELETE /api/server/accounts/chatgpt/{id}`; `GET DELETE /api/server/accounts/codex`; `POST /api/server/accounts/codex/sign-in`; `GET DELETE /api/server/accounts/codex/sign-in/{id}`; `GET /api/server/devices`; `POST /api/server/pairing-code`; `DELETE /api/server/devices/{id}` (laptop mode only; `404` in server mode) |
| Tools | `GET /api/search-keys`; `PUT DELETE /api/search-keys/{engine}`; `GET /api/demo-browser`; `GET POST /api/demo-browser/download` |
| Plugins | `GET /api/plugins`; `POST /api/plugins/refresh`; `PUT /api/plugins/{id}/enabled`; `POST /api/plugins/{id}/call/{name}` (JSON in and out); `GET /api/plugins/{id}/files/{path}` (the manifest's `main`, `styles`, and `assets/`). The list reports `error` for a plugins-level problem (an unreadable state file or folder). Plugins load only in the desktop app, or in browser-only mode with `VERSTEHEN_PLUGINS=1`; otherwise the list is empty ([plugins](plugins.md)). |
| Code and terminals | `POST /api/code/sessions`; `GET /api/code/sessions/{id}` (folder, layout, running terminals); `PUT …/layout` (saves the layout and reconciles its terminals); `POST …/restore` (reconciles the saved layout, restarting exited panes); `GET /api/code/recent-folders`; `POST /api/code/pick-folder`; `GET /api/terminal/agents`; `GET /api/terminal/fonts`; `GET /api/terminal/font-file`; WebSocket `GET /api/terminals/{id}/ws` (desktop mode, or verification mode with `VERSTEHEN_VERIFY_TOKEN`; `404` elsewhere; cookie required; `Origin` must match; see [terminal](terminal.md)) |
| Session files | `POST /api/files/pick-folder`; `POST /api/files/pick-files`; `GET /api/files/sessions/{id}` (attachments and viewer state); `POST DELETE /api/files/sessions/{id}/attachments`; `GET …/tree?root=&rel=` (one level); `GET …/content?path=` (an attached file, size-capped, `nosniff`); `PUT …/state` (viewer state, at most 64 KiB); `GET /api/files/folders/{id}` (a sidebar folder's attachments), `POST DELETE /api/files/folders/{id}/attachments` (same validation and 64 limit; `404` for an unknown folder); `GET /api/files/sessions/{id}` also lists `inherited` roots (attachment fields plus `folder_id`, `folder_name`); `POST /api/files/pasted-image` (`{path}`: the bytes of a PNG, JPEG, GIF, WebP, or BMP file at an absolute laptop path the learner pasted, at most 25 MB, protected locations refused). Desktop mode or verification mode only; `404` elsewhere, `403` without the cookie, `400` for Code sessions. `POST /api/sessions` also takes `attached_paths` |
| Mapped folders | `GET /api/file-mappings` lists applicable mappings. `GET …/browse?path=`, `POST /api/file-mappings` and `DELETE …/{id}` require a trusted laptop window or its server management credential. |
| Job restart | `POST /api/jobs/{id}/restart?session=` checks the current remote attempt and accepts an optional path or file upload. `POST …/source-search?session=` requires confirmation and only returns candidates. |
| Antigravity | `POST /api/antigravity/mcp`: stateless streamable-HTTP MCP that `agy` calls with a turn's bearer token, live before `session/new` discovery (401 otherwise; other methods 405). Available in all launch modes before the Code gate; see [session](session.md) |
| Other | `GET /api/images/{sha256}.{ext}`; `GET /api/health` |

## Events

LearnHarness's two-stream model is kept:

- **The lesson turn stream** (`GET /api/sessions/{id}/stream`): replays the run's log so far, then
  live events until the run closes, then `data: [DONE]`. Events are `message_start`,
  `message_update`, `message_end`, `context_update`, and `error`. With no run active it sends the
  remembered failure (if any) and a synthesized `turn-settled`. Live settlement itself is announced
  on `/api/events`.
- **Side-chat streams** (`GET …/side-chats/{thread}/stream`): `thread`, `text`, `done`, `error`,
  then `data: [DONE]`.
- **Notifications** (`GET /api/events`): "something changed, refetch". Types: `turn-started`,
  `turn-settled`, `chats-changed`, `code-demos-changed` (with `demo`: `id` and `title`, only for a demo that passed its check), `compaction-changed`, `jobs-changed`, `side-chats-changed`,
  `graph-changed` (with `revision`), `extractions-changed`, `sync-changed`, `sync-status-changed`, `plugins-changed`, and `plugin-message` (with `plugin_id`, `topic`, `data`). The browser-only window event `verstehen:folder-files-changed` (folder id) is fired by the folder files dialog, never by the server.
  The stream starts with a `: ping` comment sent once the subscription is registered, so a client
  sees it accepted before the first event (a server sends response headers with the first chunk)
  and misses nothing published after that; then a ping comment every 25 s without events.

Server setup notes: `POST /api/server/accounts/chatgpt` returns a `state`-discriminated union
(`started`, `host_key_required`, `ssh_password_required`); it and the local ChatGPT sign-in share
one reservation of port 1455 and answer `409` when the other holds it. `GET /api/auth/devices`
returns `current_device_id`, which a bearer-token connect stores as `server_device_id`. `GET /api/sync/status` adds `device_identity_missing` (connected to a server that cannot identify this
laptop). Disconnect
cancels a starting server sign-in and runs under the sync lifecycle lock.
A cancelled server switch restarts the sync loops for the pairing that survived the attempt.
In server mode under systemd, `GET /api/health` includes `X-Verstehen-Invocation` and
`X-Verstehen-Schema` headers so the provisioner can verify the responding deployment.

The browser's `GET /api/events` response includes `X-Verstehen-Focus-Client`.
`POST /api/sessions/focus` sets or clears that connection's focused lesson and carries an
increasing sequence to resolve overlapping requests. The server clears the registration when
the event stream ends.

## Access

- **Desktop mode** (the Qt shell starts the server with its token; there is no environment
  variable): every `/api` request carries the per-launch token (at least 64 characters) in the
  `verstehen_token` cookie or the `x-verstehen-token` header, compared in constant time. The shell
  sets the cookie (HttpOnly, SameSite=Strict) before the page loads. There is no CORS: the page and
  the API share one origin. `GET /api/health` also answers `"desktop": true`, which Settings →
  Tools reads to hide the Demo browser section; the demo-browser routes are not mounted. The
  server also serves the built app: `SinglePageFiles` serves files from `VERSTEHEN_SPA_DIR` (else
  the repository's `app/build`) and answers an unknown client route with `index.html`
  (never under `/api`), and every response carries the app's CSP (`DESKTOP_CSP` in `app.py`:
  `'self'`, plus `'unsafe-inline'` and `https:` so demos' inline scripts and CDN libraries run,
  `data:` and `blob:` images, `data:` and `blob:` media, and `data:` fonts).
  The desktop allows frame sources on its own origin and `http://127.0.0.2:*` for plugin views.
  Other ports on the app's `127.0.0.1` host would receive its cookie and remain blocked for frames.
- **Server mode** (`VERSTEHEN_SERVER=1` or `--server`, default `127.0.0.1:8420`): every `/api`
  request except `/api/health` and `/api/auth/pair` carries a per-device token in
  `Authorization: Bearer <token>` or `x-verstehen-token`, verified against SHA-256 hashes in
  `DevicesStore` and refused with `401` (`WWW-Authenticate: Bearer`) when missing, invalid, or
  revoked. CORS allows only the Android app's page origin `http://localhost`
  (Capacitor with `androidScheme: 'http'`). The first device is bootstrapped with `verstehen mint-token <name>`,
  and additional devices pair with short-lived single-use codes via `/api/auth/pair`. The listener
  serves cleartext HTTP assuming a trusted Tailscale (WireGuard) network.
- **Code and terminal paths** (`/api/code`, `/api/terminal`, `/api/terminals`) and **session files** (`/api/files`, both through `trusted_window_refusal` in `api/access.py`) exist only in desktop
  mode and in verification mode (`VERSTEHEN_VERIFY_TOKEN`, at least 64 characters, browser-only
  runs): 404 otherwise, 403 without the matching `verstehen_token` cookie. The WebSocket also
  checks `Origin`.
- **Browser-only mode** (neither `--server` nor `VERSTEHEN_SERVER`, as in `make dev` and `make verify`): LH's Host check
  and cross-site write check; `VERSTEHEN_ALLOWED_HOSTS` adds names.
- **Startup:** the desktop's backend binds `127.0.0.1:28420` (a fixed port keeps the page origin,
  and so its `localStorage`, stable; else the last port, else any free one) and answers windows and
  external clients once it is listening; they give up after 30 s. Its client token opens only
  `/api/code/external/` and `/api/health`. Restart and idle shutdown are in
  [frontend shell](frontend-shell.md#desktop-processes). `--server` and
  browser-only runs use `serve` in `serving.py`, print one `{"port": N}` stdout line once they
  listen (the verify flows and `make dev` read it), and exit on SIGTERM. A window that cannot do
  what the backend asked (a dialog or demo check) is a 503 `{error}`.
- SSE is read with `fetch` streaming, not `EventSource`, so the token stays in a header. A stream
  cut by the network is reopened with backoff; see [frontend-shell](frontend-shell.md).
- **Remote clients** (the Android app, or a build with `PUBLIC_VERSTEHEN_CLIENT=remote`) send
  `Authorization: Bearer <token>` to the stored server URL. A `401` or a missing connection drops
  the token, keeps the server address, and routes to `/pair` ([frontend shell](frontend-shell.md)).

## Rules

- **Payloads use snake_case.** Event type values keep LH's names. Model-facing tool schemas keep
  LH's camelCase.
- **Types are generated** from FastAPI's OpenAPI schema with `make api-types`; `make check` fails
  on stale types. SSE payload models are in the schema so they get types too.
- **A refusal is a status plus `{error, code?}`.** Resolution failures are 503 with either
  `code: models_not_configured` and `missing` (the unset slots) or `code: model_unavailable` and
  `reason`. Exceptions: the image route's 404 is FastAPI's default `{detail}`, and aborting a session
with no running turn is 409 `{ok: false, reason: "not_running"}`.
