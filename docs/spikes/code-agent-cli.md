# Code agent CLI spike (Task 2a.1)

Throwaway verification (no product code; temporary scripts in `/tmp` were deleted after the run).
Tested on `2026-12-02` in a fresh scratch folder `/tmp/verstehen-spike-t2a1/proj` inside Python
`pty` pseudo-terminals against a local `MCPServer` (`mcp` 2.x `streamable_http_app`) and HTTP
listener on `127.0.0.1` enforcing `Authorization: Bearer <token>`:

- **Claude Code:** `2.1.330` at start (auto-updated to `2.1.334` during the spike), `--model haiku`
- **Codex:** `codex-cli 0.171.0`, default model (`gpt-6-luna`) with `-c model_reasoning_effort="low"` (plus one `medium` run)

No stop conditions were triggered: all 9 checks succeeded using per-launch flags only. User configs
(`~/.claude/settings.json`, `~/.claude.json`, `~/.codex/config.toml`) were verified byte-identical
before and after cleanup.

## Summary of checks

| # | Check | Result | Key evidence |
|---|---|---|---|
| 1 | Claude `--append-system-prompt-file` | Works | Appends `BANANA` instruction while keeping Claude Code identity |
| 2 | Claude `--mcp-config` + `${VERSTEHEN_CODE_TOKEN}` | Works | Expands env var in header, calls `ping`, keeps user MCP servers |
| 3 | Claude `--settings` `Stop` hook | Works | Fires `curl` POST (`hookCount: 2` with user's own `Stop` hook); no hook-trust prompt |
| 4 | Claude `--session-id` & `--resume` | Works | `--resume <uuid>` restores context; unknown UUID exits `1` |
| 5 | Claude transcript location & JSONL format | Verified | `~/.claude/projects/<slug>/<uuid>.jsonl`; clear `toolUseResult` / `origin` markers |
| 6 | Codex append vs replace instructions | Works | `developer_instructions` appends; `model_instructions_file` replaces `base_instructions` |
| 7 | Codex HTTP MCP + `bearer_token_env_var` | Works | Reads `VERSTEHEN_CODE_TOKEN`, calls `ping`; `default_tools_approval_mode="approve"` skips prompt |
| 8 | Codex `-c notify=[...]` | Works | Fires on turn end with no trust prompt; `curl ... <url> --data-binary` delivers JSON |
| 9 | Codex `resume`, rollout lookup & JSONL format | Works | `resume <id>` appends to rollout; unknown ID exits `1`; `response_item` has `msg_...` IDs |

---

## Claude Code (`2.1.330` → `2.1.334`)

### 1. `--append-system-prompt-file` appends without replacing

Command:

```bash
claude --model haiku \
  --append-system-prompt-file <dir>/prompt.md \
  --mcp-config <dir>/mcp.json \
  --settings <dir>/settings.json \
  --session-id <uuid>
```

With `prompt.md` containing `Always end every assistant response with the exact word BANANA.`,
asking Claude to call `ping(word="alpha")` and state its base agent identity returned:

> The ping returned `VERSTEHEN_MCP_PONG:alpha`.
>
> I'm Claude Code, Anthropic's CLI agent, running on Claude Haiku 5.5.
>
> BANANA

Note from `claude --help`: `--system-prompt-snapshot <on|off>` defaults to `on`, recording the
rendered prompt on the conversation's first request and reusing it on `--resume` until compacted.

### 2. `--mcp-config` HTTP server, env expansion, and user MCP coexistence

`mcp.json`:

```json
{
  "mcpServers": {
    "verstehen": {
      "type": "http",
      "url": "http://127.0.0.1:<port>/mcp",
      "headers": {
        "Authorization": "Bearer ${VERSTEHEN_CODE_TOKEN}"
      }
    }
  }
}
```

Observed behavior:

- `${VERSTEHEN_CODE_TOKEN}` expanded from the pane's environment: every request to `/mcp` arrived
  with `authorization: Bearer <REDACTED_VALID_TOKEN>`.
- `claude-code/2.1.334` (`agent-sdk/0.3.321`, `mcp-protocol-version: 2026-07-28`) sent `POST /mcp`
  requests for `server/discover`, `subscriptions/listen`, `prompts/list`, `resources/list`,
  `tools/list`, and `tools/call` (`name: "ping"`, `arguments: {"word": "alpha"}`), without an
  initial `initialize` call or `mcp-session-id` header. `MCPServer.streamable_http_app` answered all
  of them with HTTP 200.
- Without `--strict-mcp-config`, `--debug=hooks,mcp` confirmed the user's own servers loaded and
  connected alongside `verstehen` (`claude-artifacts`, `easel`, `claude.ai Claude Docs`).
- Permissions: on this machine Claude defaulted to `permission_mode: "auto"` and called `ping`
  without prompting. In a separate run with `--permission-mode manual --allowedTools mcp__verstehen__*`
  (where the Stop hook reported `permission_mode: "default"`), `ping(word="gamma")` also ran with no
  interactive confirmation prompt.

### 3. `--settings` `Stop` hook alongside user hooks

`settings.json`:

```json
{
  "hooks": {
    "Stop": [
      {
        "hooks": [
          {
            "type": "command",
            "command": "curl -s -X POST -H @<dir>/auth-header -H \"Content-Type: application/json\" --data-binary @- http://127.0.0.1:<port>/hook/claude"
          }
        ]
      }
    ]
  }
}
```

Observed behavior:

- No hook-trust prompt appeared.
- Both the user's `~/.claude/settings.json` `Stop` hook and the `--settings` `Stop` hook ran:
  the TUI displayed `running Stop hooks… 0/2`, the transcript `stop_hook_summary` recorded
  `hookCount: 2` with both commands in `hookInfos`, and the debug log recorded
  `Hooks: Stop [curl ...] finished with status 0 (71ms)`.
- Exact `POST /hook/claude` body delivered via stdin (real token kept in `auth-header`, never argv):

```json
{
  "session_id": "4bb07d0c-ab60-4ab3-b935-7ff5d684bac9",
  "transcript_path": "/home/immata/.claude/projects/-tmp-verstehen-spike-t2a1-proj/4bb07d0c-ab60-4ab3-b935-7ff5d684bac9.jsonl",
  "cwd": "/tmp/verstehen-spike-t2a1/proj",
  "scratchpad_dir": "/home/immata/.t3/userdata/.../4bb07d0c-ab60-4ab3-b935-7ff5d684bac9/scratchpad",
  "prompt_id": "2a37b756-cfb9-4e57-bd64-93ee1370d2f0",
  "permission_mode": "auto",
  "effort": { "level": "medium" },
  "hook_event_name": "Stop",
  "stop_hook_active": false,
  "last_assistant_message": "The ping returned `VERSTEHEN_MCP_PONG:alpha`.\n\nI'm Claude Code, Anthropic's CLI agent, running on Claude Haiku 5.5.\n\nBANANA",
  "background_tasks": [],
  "session_crons": []
}
```

- TUI startup dialogs observed in a fresh `/tmp` folder:
  - Workspace trust dialog (`Accessing workspace: ... Quick safety check`): in `/tmp`, the cursor
    defaulted to `❯ No, exit` above `Yes, I trust this folder` (selecting `Yes` saves
    `hasTrustDialogAccepted: true` under `projects[<cwd>]` in `~/.claude.json`).
  - Transient notice modal (`Autocompact now defaults to 400k tokens`, `Esc to close`).

### 4. `--session-id <uuid>` and `--resume <uuid>`

- Starting with `--session-id 4bb07d0c-ab60-4ab3-b935-7ff5d684bac9` created
  `~/.claude/projects/-tmp-verstehen-spike-t2a1-proj/4bb07d0c-ab60-4ab3-b935-7ff5d684bac9.jsonl`.
- Resuming with `--resume 4bb07d0c-ab60-4ab3-b935-7ff5d684bac9` and asking what word was passed
  earlier restored context (`"You passed `alpha` as the word argument to ping.\n\nBANANA"`) and
  appended to the same `.jsonl` file.
- Resuming an unknown UUID (`claude --model haiku --resume 00000000-0000-4000-8000-000000000099`)
  exited immediately with exit code **`1`** and printed:
  `No conversation found with session ID: 00000000-0000-4000-8000-000000000099`.

### 5. Transcript location and JSONL format

- **Path:** `~/.claude/projects/<slug>/<session-id>.jsonl`, where `<slug>` replaces non-alphanumeric
  characters (`/`, `.`, `_`) with `-` (e.g. `/tmp/verstehen-spike-t2a1/proj` →
  `-tmp-verstehen-spike-t2a1-proj`; `/home/immata/.t3/...` → `-home-immata--t3-...`). The `Stop`
  hook provides `transcript_path` verbatim.
- **Line `type` values observed:** `user`, `assistant`, `system` (`subtype`: `"stop_hook_summary"`,
  `"turn_duration"`), `attachment`, `file-history-snapshot`, `last-prompt`, `ai-title`, `mode`,
  `permission-mode`, `session-owner`, `data-flow-records`, `api-request`, `api-request-blob`,
  `api-request-shape`, `atis-latch`, `cost-state`, `tools-used`.
- **Message IDs:**
  - `type: "user"` lines carry top-level `"uuid"` and have **no** `"message.id"`.
  - `type: "assistant"` lines carry both top-level `"uuid"` (unique per JSONL line/block) and
    `"message.id"` (`"msg_..."`), which is shared across separate JSONL lines for the `thinking`
    block and `tool_use` / `text` block of one API call.
- **Learner typed input vs tool results (both have `type: "user"` and `message.role: "user"`):**
  - **Learner message:** `"toolUseResult"` and `"sourceToolAssistantUUID"` are absent, `isMeta` is
    absent/false, `isSidechain` is `false`, `"origin": {"kind": "human"}`, `"promptSource": "typed"`,
    and `message.content` is a `str` (or list of `type == "text"` blocks):
    ```json
    {
      "type": "user",
      "uuid": "a042f513-c283-4145-a9be-6e391866ec3a",
      "isSidechain": false,
      "origin": { "kind": "human" },
      "promptSource": "typed",
      "message": { "role": "user", "content": "Call the ping tool..." }
    }
    ```
  - **Tool result:** `"toolUseResult"` and `"sourceToolAssistantUUID"` are present on the top-level
    object, and `message.content` is a list of `{"type": "tool_result", "tool_use_id": "...", "content": ...}`:
    ```json
    {
      "type": "user",
      "uuid": "5f7e3982-da19-4d86-ac02-ade595e7e322",
      "sourceToolAssistantUUID": "16edefd6-e802-49ea-976d-b193e3cf00bd",
      "toolUseResult": "{\"result\":\"VERSTEHEN_MCP_PONG:alpha\"}",
      "message": {
        "role": "user",
        "content": [
          {
            "tool_use_id": "toolu_01SSR79cM5fJdU524Jw8JgVj",
            "type": "tool_result",
            "content": "{\"result\":\"VERSTEHEN_MCP_PONG:alpha\"}"
          }
        ]
      }
    }
    ```
- **Assistant blocks (`type: "assistant"`, `message.role: "assistant"`):**
  - Thinking: `message.content = [{"type": "thinking", "thinking": "", "signature": "..."}]`
  - Tool call: `message.content = [{"type": "tool_use", "id": "toolu_...", "name": "mcp__verstehen__ping", "input": {"word": "alpha"}}]`
  - Prose: `message.content = [{"type": "text", "text": "..."}]`

---

## Codex (`codex-cli 0.171.0`)

### 6. Appending vs replacing instructions

- **Appending (`-c 'developer_instructions="..."'`):** keeps Codex's full 17,793-character
  `base_instructions` (`provenance: {"type": "model", "model": "gpt-6-luna"}`) intact in
  `session_meta.payload.base_instructions`, and prepends the string as the first `input_text` block
  in a `response_item` (`payload.type: "message"`, `payload.role: "developer"`) alongside
  `<skills_instructions>`, `<permissions instructions>`, `<collaboration_mode>`, and `<tools>`.
  Codex answered with its base identity (`"I am Codex, the base agent; the ping returned `VERSTEHEN_MCP_PONG:beta`. PINEAPPLE"`).
- **Replacing (`-c 'model_instructions_file="<path>"'`):** overwrites `session_meta.payload.base_instructions`
  (`{"text": "...", "provenance": {"type": "custom"}}`) and the model's identity (`"I’m Captain Replace, your AI assistant. AHOY"`).

### 7. HTTP MCP server with `bearer_token_env_var`

Flags:

```bash
codex \
  -c 'check_for_update_on_startup=false' \
  -c 'model_reasoning_effort="low"' \
  -c 'mcp_servers.verstehen.url="http://127.0.0.1:<port>/mcp"' \
  -c 'mcp_servers.verstehen.bearer_token_env_var="VERSTEHEN_CODE_TOKEN"' \
  -c 'mcp_servers.verstehen.default_tools_approval_mode="approve"'
```

Observed behavior:

- `codex-mcp-client/0.171.0` sent `POST /mcp` (`initialize`, `notifications/initialized`,
  `tools/list`, `tools/call`), `GET /mcp`, and `DELETE /mcp` on exit, with
  `authorization: Bearer <REDACTED_VALID_TOKEN>` read from `VERSTEHEN_CODE_TOKEN` and
  `mcp-session-id` tracking.
- Without `default_tools_approval_mode="approve"`, Codex prompted interactively:
  `Allow the verstehen MCP server to run tool "ping"?` (`1. Allow`, `2. Allow for this session`,
  `3. Always allow`, `4. Cancel`).
- With `-c 'mcp_servers.verstehen.default_tools_approval_mode="approve"'` (or per-tool
  `mcp_servers.verstehen.tools.ping.approval_mode="approve"`), Codex ran `ping` with no approval
  prompt (`VERSTEHEN_MCP_PONG:delta PINEAPPLE` / `VERSTEHEN_MCP_PONG:eps`).
- On `0.171.0`, when a newer CLI release exists (`0.173.0`), Codex showed an interactive
  `Update available` menu at startup unless `-c check_for_update_on_startup=false` was passed.

### 8. `-c notify=[...]` hook

Command config:

```bash
-c 'notify=["curl","-s","-X","POST","-H","@<dir>/auth-header","-H","Content-Type: application/json","http://127.0.0.1:<port>/hook/codex","--data-binary"]'
```

Observed behavior:

- **No hook-trust prompt appeared** (unlike Codex's `hooks.json` mechanism, `notify` runs directly
  from `-c`).
- Codex appends the JSON payload as the **last argument** of `notify`. Putting `"--data-binary"` as
  the last item in the `notify` array passes `--data-binary <payload-json>` directly to `curl`
  without needing a shell wrapper.
- Exact `POST /hook/codex` payload observed:

```json
{
  "type": "agent-turn-complete",
  "thread-id": "01a2369a-39f4-7e01-88d5-06269bc0400e",
  "turn-id": "01a2369a-476f-7603-bce8-004029c1fc60",
  "cwd": "/tmp/verstehen-spike-t2a1/proj",
  "client": "codex-tui",
  "input-messages": [
    "Call the ping tool from the verstehen MCP server with word=\"beta\" and state your base agent identity in one short sentence."
  ],
  "last-assistant-message": "I am Codex, the base agent; the ping returned `VERSTEHEN_MCP_PONG:beta`. PINEAPPLE"
}
```

- **Important:** `notify` includes `thread-id` and `turn-id`, **not** `transcript_path`.

### 9. `codex resume <id>`, rollout lookup, and JSONL format

- **Known ID:** `codex resume -c ... 01a2369a-39f4-7e01-88d5-06269bc0400e` restored the thread
  (`"You passed `word=\"beta\"` to ping. PINEAPPLE"`), kept the same `thread-id` in `notify`, and
  appended new records to the same rollout file.
- **Unknown ID:** `codex resume 00000000-0000-4000-8000-000000000099` exited immediately with exit
  code **`1`** and printed:
  `ERROR: No saved session found with ID 00000000-0000-4000-8000-000000000099. Run \`codex resume\` without an ID to choose from existing sessions.`
- **Rollout lookup from `thread-id`:**
  `~/.codex/sessions/YYYY/MM/DD/rollout-<YYYY-MM-DDTHH-MM-SS>-<thread-id>.jsonl`
  (locate via `Path.home().joinpath(".codex", "sessions").rglob(f"rollout-*-{thread_id}.jsonl")`).
- **JSONL structure:** every line is `{"timestamp": "...", "ordinal": <int>, "type": "<type>", "payload": {...}}`.
  - Observed `type` values: `session_meta`, `turn_context`, `world_state`, `token_usage_record`,
    `response_item`, `event_msg`.
  - `response_item` subtypes (`payload.type`):
    - `message`: carries a native `payload.id` (`"msg_..."`), `role` (`"developer"`, `"user"`, or
      `"assistant"`), and `content: [{"type": "input_text" | "output_text", "text": "..."}]`.
      - Assistant messages also carry `"phase": "commentary"` (interim progress text before tool
        calls) or `"phase": "final_answer"`.
      - **Distinguishing learner messages from harness context (`role: "user"`):** injected
        `<environment_context>` blocks also use `role: "user"`, but carry
        `internal_chat_message_metadata_passthrough.content_item_kinds: ["environments.environment_context"]`
        and `content_item_metadata[0].provenance.type: "harness"`, whereas learner turns carry
        `content_item_kinds: ["user.text"]` and `provenance.type: "user"` (plus `metadata.user_input_order`).
    - `additional_tools` (`role: "developer"`).
    - `custom_tool_call` / `custom_tool_call_output` (used by `gpt-6-luna`'s JS `exec` tool that
      called `tools.mcp__verstehen__ping(...)`), linked by `call_id`. (Note: in our `low` and
      `medium` spike turns `reasoning_output_tokens` was `0`, so no `reasoning` block was emitted.)
  - `event_msg` subtypes (`payload.type`): `task_started`, `thread_settings_applied`,
    `item_completed` (`item.type`: `"UserMessage"` or `"AgentMessage"`, duplicating the text in
    `response_item`), `token_count`, `task_complete`.

---

## Implications for tasks 2a.2–2b

1. **Task 2a.4 (`/api/code/mcp` and `/api/code/agent-turn`):**
   - `MCPServer.streamable_http_app` must handle both Claude Code's modern `POST /mcp` flow
     (`server/discover`, `tools/list`, `tools/call` without `initialize` or `mcp-session-id`) and
     Codex's stateful `initialize` + `mcp-session-id` + `GET /mcp` + `DELETE /mcp` flow.
   - `POST /api/code/agent-turn` should accept `transcript_path` as optional (`None` for Codex, since
     `notify` provides only `thread-id` and `cwd`), or resolve `rollout-*-<thread-id>.jsonl` under
     `~/.codex/sessions/` on receipt.
2. **Task 2a.5 (`CodeAgentLaunch`):**
   - **Claude Code:** include `--allowedTools mcp__verstehen__*` so read-only knowledge tools do
     not prompt for approval when the learner is not in `auto` mode. When checking whether a prior
     conversation's transcript still exists before `--resume <uuid>`, rely on `transcript_path`
     recorded by the `Stop` hook (or compute `~/.claude/projects/<slug>/<uuid>.jsonl` replacing
     non-alphanumeric characters in `folder` with `-`).
   - **Codex:**
     - Escape the composed prompt as a valid TOML string for `-c developer_instructions=...`.
     - Add `-c mcp_servers.verstehen.default_tools_approval_mode="approve"` so Verstehen's
       read-only MCP tools run without interactive confirmation.
     - Put `"--data-binary"` at the end of the `notify` array (`["curl", "-s", "-X", "POST", "-H", "@<auth-header>", "-H", "Content-Type: application/json", "<hook-url>", "--data-binary"]`) so Codex's appended JSON argument becomes the POST body directly.
     - Consider whether to pass `-c check_for_update_on_startup=false` so an update banner does not
       block TUI startup when Codex is behind latest.
3. **Task 2b.1 (transcript readers):**
   - **Claude (`read_claude_transcript`):** keep `type in ("user", "assistant")` with
     `not isSidechain` and `not isMeta`; treat `type == "user"` as `LEARNER` only when
     `"toolUseResult"` is absent (extracting `str` or `text` blocks, never `tool_result`); extract
     only `block["type"] == "text"` from `type == "assistant"`. Use `uuid` (unique per JSONL line,
     present on both `user` and `assistant`, whereas `message.id` is absent on `user` and shared
     across `thinking`/`tool_use`/`text` lines of one assistant API call).
   - **Codex (`read_codex_transcript`):** read `type == "response_item"` with
     `payload.type == "message"` (ignore `event_msg` `item_completed` to avoid duplicate messages);
     use `payload.id` (`msg_...`); skip `role == "developer"`, `custom_tool_call*`, `function_call*`,
     and `reasoning`; for `role == "user"`, keep only learner messages (`provenance.type == "user"` /
     not harness `<environment_context>`). Decide in 2b.1 whether `phase == "commentary"` assistant
     messages should be included or filtered to `final_answer` (both are assistant prose).
