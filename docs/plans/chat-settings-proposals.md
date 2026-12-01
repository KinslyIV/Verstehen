# Chat agent settings proposals

Status: **implemented** (B1, B2, F1, docs) on branch `t3/chat-settings-proposals`, not yet merged.

## Overview

The Chat agent can **propose** changes to settings; nothing changes until the learner applies them.

```mermaid
flowchart LR
  Chat["Chat agent"] -->|propose_settings_change| Check["validate + snapshot current values"]
  Check -->|ToolReturn metadata| Card["Proposal card: one checkbox per change"]
  Card -->|Apply ticked items| Apply["POST .../settings-proposals/{tool_call_id}/apply"]
  Apply -->|per item: stale check, then write| Writers["ProviderService · PromptOverridesService · MCP servers.json"]
  Apply -->|one marker| Outcome["settings-proposal-outcome marker (saved, synced, seen by the agent)"]
```

- **One new chat tool, `propose_settings_change`**, writes nothing. It validates every proposed item,
  records each item's current value, and returns the proposal as `ToolReturn` metadata, the way
  `prepare_session` feeds the Launch Card.
- **One new chat tool, `read_mcp_servers`**, so the agent can see servers, commands, arguments,
  environment variable **names** (never values), discovered tools, and per-agent selections.
- **The proposal card** lists each change (current → proposed; a diff for prompt text; the full
  command line with a warning for MCP commands) with a checkbox each, and **Apply** / **Dismiss**.
- **Apply goes through one backend route**, not the frontend calling several settings APIs, so the
  stale check, the writes, and the saved outcome happen together on the backend.
- **The outcome is a marker entry** in the chat session, synced with it, shown on the card after a
  reload, and seen by the agent on its next turn.

There is no LearnHarness counterpart: the Chat agent is Verstehen-only. This plan replaces
decision 2 of [chat-agent](chat-agent.md) ("does not edit settings") with "proposes; the learner
applies".

## Decisions (user, 2026-12-01)

1. **Proposals only.** The agent never writes a setting; the learner's Apply does.
2. **Scope.** Lesson behavior, Tools switches, Models, Prompt overrides, and MCP Servers.
3. **Never proposable:** accounts and credentials, search API keys, File access, Sync, background
   consent, other plugins (enable state or settings), and the demo browser path (it runs a
   program).
4. **MCP wiring: core special-cases the MCP Servers plugin.** The chat tools and the apply route read
   and write the plugin's `servers.json` through its `ServerSettings` model. Accepted cost: core is
   coupled to that file format, and other plugins get no proposals. A plugin hook can replace this
   later.
5. **One card, a checkbox per change.** Apply applies the ticked items.
6. **Stale items are refused.** An item whose setting changed since the proposal shows
   "changed since this was proposed: now X" and is not applied; the other ticked items still apply.
7. **Prompt overrides:** propose new text (save + activate) or switch an existing override on/off.
   Deleting stays manual.
8. **MCP Servers:** propose tool selection per agent, adding a server, and editing a server's
   command, arguments, or environment. Removing a server stays manual. Command changes show the
   full command line with a warning; applying saves the server and runs Test connection; tool
   selection for a new server is a separate proposal.
9. **Card outcome is saved with the session** (synced) and given to the agent on its next turn.
10. **Background consent is excluded.** `background.chatgpt` / `background.claude_code` decide
    whether workers may spend the learner's subscriptions; they stay manual.
11. **MCP proposals only where the plugin runs:** `read_mcp_servers` and MCP items exist only when
    the MCP Servers plugin is enabled on the backend running the turn (the desktop app). Elsewhere
    an MCP item is refused with a message saying so.
12. **A card stays applicable after the chat moves on.** The learner may keep chatting and apply or
    dismiss later; the stale check guards outdated items, and the outcome marker is appended where
    it happens, between turns.

## What each area may propose

| Area | Settings | Written by |
|---|---|---|
| Lesson behavior | `quizzing`, `graph.enabled`, `graph.rendering`, `graph.extraction_chunk_tokens`, `agent.graph_tools`, `compaction_limit` | `ProviderService.save_settings(partial=True)` |
| Tools | `tools.research/demo/visual/pdf`, `search_engine`, `worker_request_concurrency` | same |
| Models | slots `strong`, `cheap`, `vision` (account, model, thinking level), validated against the saved catalog | `ProviderService.set_slot` |
| Prompt overrides | new text for a listed fragment (save + activate); switch an override on/off | `PromptOverridesService.save` / `set_enabled` |
| MCP Servers | add server; edit command/args/env; tool selection per agent | `ServerSettings.save` after `discover_tools` |

## Safety rules

- **The allowlist is in code**, not in the prompt. An item outside it is refused by the tool with a
  clear error, so no card ever shows it.
- **Environment values never reach the model.** `read_mcp_servers` returns names only. A proposed
  edit that keeps an existing variable refers to it by name; new values are shown in full on the
  card.
- **Secret arguments are hidden.** The argument after `--api-key`, `--apikey`, `--token`,
  `--secret`, or `--password` (any case), and the value in `--token=…` forms, shows as `<hidden>`
  to the model, on the card, and in outcome markers. For a server with hidden values, an edit's
  `args` must keep each `<hidden>` after the same flag, in the same order, and not add, drop, or
  move any secret flag, with or without a value, including to the other side of a bare `--`;
  apply puts the saved values back. `<hidden>` anywhere else is refused. Values the model itself proposes for a server without hidden values are
  shown on the card.
- **Only selected tools are described.** `read_mcp_servers` gives a tool's description only when
  some agent has it selected; other tools are names.
- **MCP command cards** show the executable's resolved path, every argument, and every environment
  variable the change adds or alters, under a warning that applying runs this program on this
  computer.
- **Prompt text cards** show a diff against the text in use.
- **The stale check compares against the value recorded at proposal time** (for prompt text, a hash
  of the text in use; for MCP, the server's command, argument hash (`args_sha256`), environment
  hash, and selections). Only add and command/args/env edit snapshots also carry the executable
  the plugin would run and its canonical target; tool-selection snapshots omit them. A saved add
  or edit without them can no longer be read.
- **Apply is idempotent per proposal:** a second Apply of the same proposal is refused once its
  outcome marker exists.

## Steps

### Backend B1: proposal model and chat tools

- `teaching/chat/proposals.py`: the item union (per area above), validation against live settings,
  the catalog, the prompt segment list, and MCP `servers.json`, and the snapshot of current values.
- `propose_settings_change(items, summary)` and `read_mcp_servers()` in `chat_tools`, with injected
  readers like the existing tools.
- Chat prompt (`chat/10-tools.md`) and `guide.md`: when to propose, never claim a change happened
  before the learner applied it, read the outcome marker.

### Backend B2: apply route and outcome marker

- `POST /api/sessions/{id}/settings-proposals/{tool_call_id}/apply` with the ticked item ids, or
  `.../dismiss`. A `SettingsProposalService` re-reads the proposal from the saved tool call,
  stale-checks each item, applies the rest through the writers above, and appends one
  `settings-proposal-outcome` marker (`details`: per item `applied`, `stale` with the current value,
  `failed` with the error, or `dismissed`).
- Refuse while a chat turn is running (the outcome marker is appended between turns), as other
  learner inputs are.
- The model sees the marker as a short text before the next learner message.

### Frontend F1: proposal card

- `app/src/lib/chat/settings-proposal-card.svelte`, rendered for `propose_settings_change` tool
  calls like `PrepareSessionCard`: checkboxes, current → proposed, diff for prompt text, command
  line with warning, Apply / Dismiss, and the saved outcome per item after reload.
- API client functions for apply and dismiss.

### Docs

- This plan; `chat-agent.md` decision 2; `architecture/teaching.md` (chat tools);
  `architecture/plugins.md` or the MCP plan (core reads `servers.json`); `feature-map.md`;
  `status.md`.
- Fix the two mismatches found while planning: `plugin-authoring.md` lists agent names without
  `chat`, and `architecture/teaching.md` says chat sessions skip plugins, while
  `plugins/context.py` includes `chat`.

## Tests and verify flows

- Backend (`FunctionModel`, temporary data dir): an out-of-scope item is refused; each area's item
  validates and snapshots; apply writes ticked items only; a stale item is refused while the others
  apply; a second apply is refused; prompt save + activate and switch; MCP add runs discovery and
  saves with empty selections; tool selection outside discovered tools is refused; environment
  values never appear in `read_mcp_servers` or the tool result; the outcome marker reaches the model.
- Verify flow `chat-settings-proposal`: the fake model proposes two changes, the learner unticks one
  and applies, the card shows the outcome after a reload, and Settings shows the applied value.
  Screenshots of the card, the prompt diff, and the MCP command warning.

