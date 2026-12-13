# Antigravity in Chat

## Overview

**What changes.** Google Antigravity (`agy`) models, on the user's own subscription, can be picked
for **Chat sessions**. Verstehen runs the official unmodified `agy acp` and talks to it over the
Agent Client Protocol (ACP), as T3 Code does. `agy` runs its own agent loop and calls our Chat tools
over a local MCP endpoint. Teaching and Practice are out of scope (a later PR).

**Structure afterwards.**

```
TurnService.run ── other accounts ──► Pydantic AI agent loop (unchanged)
     │
     └── antigravity ──► AgyTurn (session/antigravity_turn.py)
                           │  ACP over stdio        ▲ MCP over local HTTP, per-conversation token
                           ▼                        │
                         agy acp  ──────────────────┘  our Chat tools + plugin tools
saving, TurnEvents, settle, compaction: shared
```

**What the user notices.** Antigravity models in a Chat session's model menu and nowhere else.
Replies, tools, Stop, steering, Retry, images, compaction, and side questions work as now. No new
sign-in: the existing `agy` login is used. Not installed or not signed in shows as an account state.

**Non-obvious effects.** No database migration. One `agy` process (about 250 MB) per active Chat
session, closed when idle. LearnHarness has no Antigravity account; this is Verstehen-only.

## Terms

Allowed: running the unmodified harness through its supported interfaces. Banned: reading, copying,
or forwarding its tokens, modifying it, or using it as a raw model behind our own agent loop. So
`agy` always runs the loop, and its login files are never read.

## What `agy` does (verified on 1.5.28)

- Start: `agy acp --agent <name> --gemini-dir <private> --app-data-dir antigravity-cli`, cwd = a
  private workspace, env `AGY_CLI_DISABLE_AUTO_UPDATE=true` and `BROWSER=true` (never opens a
  sign-in page). Start plus `session/new` takes about 2 s and uses no quota.
- The agent is `<workspace>/.agents/agents/<name>.md`: frontmatter `name`, `description`,
  `mainAgent: true`, `subagent: false`, `excludeDefaultComponents: true`, `inheritMcp: true`,
  `tools: []`; the body is the system prompt, fixed for the process. `agy`'s file, shell, and web
  tools are then absent; `list_resources`, `read_resource`, and `manage_task` remain.
- `initialize` (protocol 1), then `session/new {cwd, mcpServers: [{type: "http", name, url,
  headers: [{name, value}]}]}` returns `sessionId` and `models.availableModels` (`{modelId, name}`:
  `gemini-4-neon-low`, "Gemini 4 Neon (Low)", levels low/medium/high/xhigh; the
  `gemini-pro-orchestrator*` ids have no level). `session/set_model {sessionId, modelId}`.
- Tools with `_meta {"antigravity/alwaysLoad": true}` load up front. ACP names them
  `mcp_<server>_<tool>` and adds a `toolSummary` key to `args`. Order for one call: `tool_call`
  (with `args`), `session/request_permission` (options of kind `allow_once`, `reject_once`), the MCP
  request, then `tool_call_update` with `status` `completed` or `failed`. MCP requests don't carry
  the ACP `toolCallId`, and time out at 180 s.
- `session/update` kinds: `agent_message_chunk`, `agent_thought_chunk`, `tool_call`,
  `tool_call_update`, `usage_update {used, size}` (`used` is the current context), and others to
  ignore. `session/prompt` returns `{stopReason, usage: {inputTokens, outputTokens,
  cachedReadTokens, cachedWriteTokens, thoughtTokens, totalTokens}}`; `usage` may be missing.
- `session/cancel` ends the prompt with `cancelled`. A second `session/prompt` during one steers:
  the first returns `end_turn` at once, the running tool finishes, and the rest belongs to the second.
- ACP lines exceed asyncio's 64 KB default: raise the stream limit (16 MB).

## Behavior

### Account and models (`providers/antigravity/`)

- `AccountKind` gains `antigravity`; one account, id `antigravity`, label "Google Antigravity".
  Not installed (no `agy` on `PATH` or at `~/.local/bin/agy`): not listed as usable, with a reason.
  Installed: `untested` until a handshake, then `ready`, or needs sign-in when `session/new` is
  refused for authentication. **No process is started at app start**, only to list models.
- The catalog groups `availableModels` by base id, the level suffix becoming the thinking levels;
  cached and dropped by `forget_models` like the others. Context limit: 1,048,576 for `gemini-*`,
  the catalog's value for the rest. Not priced; accepts images.
- `BackgroundSettings.antigravity: bool = True`, with its switch in Settings → Accounts.
- `AntigravityModel` is a Pydantic AI `Model` for identity (`system` "antigravity", the base model
  id) and for **requests without tools**: one fresh `agy` process, the request's instructions as the
  agent, the messages as one prompt, streamed, then closed. Compaction and side questions therefore
  work unchanged. A request with function or output tools raises: the loop is `agy`'s.

### Chat only

- `CatalogModel` or `Account` says which session kinds an account serves; the server refuses
  Antigravity in `normalize_slot` (every slot and default) and, unless `session.kind == "chat"`, at
  session create and `set_model`, with a 400 and a plain reason.
- The menu shows Antigravity only for a Chat session's main model. "Set as default" is hidden for
  it. A new session's Antigravity pick is dropped when the mode stops being Chat. Antigravity alone
  does not satisfy model setup.

### A Chat turn

- `TurnService.run` is split: the loop that fills `state.saved` and publishes events is either the
  Pydantic AI one (unchanged) or the Antigravity one. Error, abort, `settle`, and `finish` stay shared.
- **Replies are cut as today:** one `AssistantEntry` collects thinking, text, and tool calls; the
  first chunk or call after its calls all have results ends it and starts the next.
- **Tools:** the turn's Chat tools and plugin toolsets (the ones `build_chat` gets) are listed and
  executed through Pydantic AI's toolset code, with a 170-second execution deadline before `agy`'s
  180-second MCP timeout, so plugin admission, argument validation, and
  `ConversationToolErrors` behave as now. Plugin instructions are part of the agent body. A result
  becomes MCP content (text and images); `ModelRetry` and `ToolFailed` become MCP errors. The saved
  `ToolResultEntry` (with `details`) comes from our execution, not from ACP.
- **Matching:** an MCP request belongs to the oldest permitted, unstarted ACP call with the same
  tool name and the same arguments (without `toolSummary`), or else the same name; with none, it is
  refused. A call `agy` fails before reaching us (denied, timed out) is saved as an error result.
- **Permissions:** allow once for our server's tools; reject everything else. `agy`'s own leftover
  tool calls are not saved or shown.
- **MCP endpoint:** one route like `CodeMcpEndpoint` (in `AGENT_PATHS`, POST only, stateless). The
  bearer token is random per conversation, compared safely, and works only while its turn runs.
- **Steers, job results, side updates** (`take_context_updates`): taken at `agy`'s step boundaries,
  as now. When the last running tool call of a reply finishes: take updates; if any, end the reply
  before saving them, send them as a new `session/prompt`, **then** return the MCP result.
  Without updates the reply stays
  open until the next chunk or call, or prompt completion. A steer that arrives after the last
  step stays queued, exactly as today.
- **Stop:** `session/cancel`, wait briefly, else kill the process. The reply is saved `aborted`;
  unfinished tool executions are cancelled.
- **Usage:** one usage record per finished `session/prompt` (ids as now). The last reply's entry
  usage is the context size from `usage_update.used` (input = used − output), so compaction and the
  context meter are right even after many steps.
- **Failures:** process exit, ACP errors, and missing sign-in end the reply with `error` and a plain
  message. `stopReason` `max_tokens` is `length`; `refusal` is an error.

### `agy`'s conversation

Verstehen's entries are the source of truth. Per session, in memory: the process, the ACP session,
and what it has seen. It is reused only if the model, thinking level, instructions, and tools are
unchanged, the last turn ended normally, nothing is dropped (Retry), and the projected history
starts with exactly what it has seen; then only the new messages are sent. Otherwise it is closed
and a fresh one gets the history (`to_llm_messages`) rendered as text (with images) in front of the
new message. It is closed after 5 idle minutes, on session delete, and at app shutdown. ACP
`session/resume` is not used.

## Tasks

1. **Provider:** dependency `agent-client-protocol` 1.1.0 (imported lazily,
   `tests/shell/test_startup_imports.py`); `providers/antigravity/` (process and ACP client,
   account adapter and catalog, `AntigravityModel`, message rendering); policy, usage, and cost
   labels; the server's Chat-only refusals.
2. **Turn:** split `run()`; the Antigravity loop, conversations, tool execution, MCP endpoint, app
   wiring and shutdown.
3. **App:** menu filtering, default and mode rules, account icon and state, background switch.
4. **Verify and docs:** a scripted fake `agy` (an ACP agent that really calls the MCP endpoint),
   used by tests and, through `VERSTEHEN_AGY_COMMAND`, by the fake-model app. Docs: `status`,
   `architecture/` (providers, session, and others touched), `feature-map`, `decisions`.

## Tests (offline, fake `agy`)

Catalog grouping and account states; Chat-only refusals (slots, default, create, `set_model`);
`AntigravityModel` one-shot and its refusal of tools; a turn with text, thinking, and a tool call
with `details`; parallel identical calls; tool error; foreign permission rejected; steer during a
tool call (entry order); Stop during text and during a tool; process crash; conversation reuse
versus reseed (restart, Retry, model change, compaction); idle close; MCP token refused when wrong
or after the turn; usage record and context size; startup imports.

## Verify flow and feature map

`app/verify/providers/antigravity-chat.flow.ts`: a new Chat session picks an Antigravity model,
sends a message, sees a tool call and the reply; a steer lands; the menu in a Teaching session has
no Antigravity; Settings shows the account. One feature-map entry.

## Not verified with real `agy` until the user tries it

Full Verstehen prompts and tools at scale, parallel calls, and images over ACP. Real-model calls are
not allowed during implementation.


## Review repairs (2026-12-10)

MCP discovery runs during `session/new`; the token and tool surface must already be live then.
A single Pydantic AI run hosts tools throughout each ACP turn, retaining plugin state and retries.
It only dispatches the calls chosen by `agy`. Startup shares a 30-second deadline; one-shot model
requests share a 10-minute deadline; Chat prompts rely on Stop, whose cancel/write and prompt wait
share three seconds. Token revocation and awaited tool cleanup happen on both Stop and turn end.
The offline fake sends authenticated server/discover (tolerating an error), then initialize
(2025-11-25) and tools/list during session creation and refuses
calls to unlisted tools. Regressions cover server/browser callbacks, timeouts, permission selection,
terminal error results, binary images, context without usage, the idle-close race, compaction reseeding,
and a steer submitted while a tool is executing. The UI flow holds a plugin tool until after steering.
The model-menu frame-detachment cause remains unproven after one cold-cache run; see Known gaps.
