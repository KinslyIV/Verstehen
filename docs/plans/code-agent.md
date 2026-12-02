# Code sessions, step 2: the Code agent

> Status: planned with the user and approved on 2026-12-02. Two PRs from one plan:
> **2a** (spike, launch, resume) and **2b** (extraction). Step 1 is [code-sessions](code-sessions.md);
> the terminals are described in [terminal](../architecture/terminal.md).

## Overview

Claude Code and Codex keep running as their own TUIs in the step 1 terminals. Step 2 makes every
agent pane started from **+** in a Code session a **Code agent**: Verstehen launches it with its
teaching prompt, a read-only knowledge-base MCP server, and end-of-turn hooks; it resumes the same
conversation after a restart; and (2b) what was explained in the conversation is extracted into the
graph.

```
Code page ── "+ Claude Code / Codex" ──▶ TerminalService.open(pane, agent)
                                          └─ CodeAgentLaunch: per-pane token, private launch dir
                                             claude --append-system-prompt-file <dir>/prompt.md
                                                    --mcp-config <dir>/mcp.json  --settings <dir>/settings.json (Stop hook)
                                                    --session-id <uuid> | --resume <uuid>
                                             codex  -c <instructions key>=…  -c mcp_servers.verstehen.url=…
                                                    -c notify=[curl …]  [resume <id>]
Agent ──MCP (HTTP, bearer token)──▶ /api/code/mcp: list_graph_nodes, read_graph_node,
                                                   list_sessions_and_folders, read_session
Agent turn ends ──hook (curl, token header file)──▶ POST /api/code/agent-turn
                                                     ├─ record conversation id + transcript path (2a)
                                                     └─ ExtractionService.trigger(session) (2b)
2b: transcript readers (~/.claude/projects/…/<id>.jsonl, ~/.codex/sessions/…/rollout-*.jsonl)
    ──▶ LEARNER/AGENT lines ──▶ Code extractor prompt ──▶ auditor ──▶ merge (graph)
```

- **What you notice (2a):** agents in a Code session explain in Verstehen's voice and look up what
  you already know; after a restart an agent pane resumes its conversation, or starts a new one
  with the notice *Previous conversation not found, started a new one*; Settings → Prompts has a
  **Code** section. Typing `claude` or `codex` in a Shell tab still starts a plain agent.
- **What you notice (2b):** Code sessions get the coverage ring and **Extract now** in the top bar;
  ideas from coding appear in the graph, the chains table, and their own birth-session clusters; the
  graph summary counts Code sessions on their own row; deleting a Code session offers the same graph
  choices as a lesson; the phone's graph names Code sources (*Code · project*).
- **Non-obvious effects:** migration `0014` (agent conversations) in 2a; migration `0015` in 2b
  makes sync refuse older peers and lets the Code **session row** (id, title, kind only) sync, a
  partial reversal of "Code sessions never sync". Extraction depends on each CLI's transcript
  format, which is not a public contract: fixture tests and a graceful "unreadable transcript"
  failure. Claude Code deletes transcripts after 30 days (`cleanupPeriodDays`); what was not
  extracted by then is lost (documented, your `~/.claude` settings are never touched).

## User decisions

1. **Graph knowledge from coding has no levels.** No seen/used/mastered concept: Code-born ideas are
   ordinary propositions whose source is a `code` session. The Code extractor takes only ideas that
   were explained to the learner or that the learner discussed or explained; never what the agent
   merely did (edits, commands, tool output). Replaces step 1's "seen/used; mastered only when the
   learner explained it".
2. **Knowledge base through an MCP server inside the running app, over HTTP**, desktop only, with
   a token per agent pane valid only while that pane runs. The user's own MCP servers stay active
   (no `--strict-mcp-config`).
3. **Tools:** `list_graph_nodes`, `read_graph_node`, `list_sessions_and_folders`, `read_session`,
   read-only, shared with the Chat agent. *Suggest a lesson* (a Launch Card from coding) is a
   follow-up after step 2.
4. **Turn ends through the agents' hooks:** Claude Code's `Stop` hook (`--settings`), Codex's
   `notify` program, both calling the app with `curl` and the pane's token. The hook payload gives
   the exact conversation id and transcript. An agent whose hook fails the spike falls back to
   polling its transcript file (every ~30 s, quiet period, 4,096-token threshold).
5. **Delivered as 2a then 2b**, two PRs from this plan.
6. **Code prompt:** a new `code/` set (`00-base.md`, `10-tools.md`) plus `shared/10-voice.md` and
   `shared/15-accuracy.md`, shown as **Code** in Settings → Prompts. Appended to the agent's own
   system prompt, never replacing it. Draft below, wording reviewed with the plan.
7. **Always on:** every Claude Code or Codex pane started from **+** is a Code agent; no plain
   variant in the menu (a Shell tab gives one).
8. **Resume:** before launch, check the conversation's transcript file exists; resume if so,
   otherwise start a new conversation and show a notice on the pane.
9. **Sync:** Code-born ideas sync like all graph data, with a stub of the Code session row (id,
   title, kind); folder, layout, terminals, transcripts, and usage stay on the laptop. A schema bump
   makes sync refuse older peers. Remote clients never list Code sessions; opening one shows
   *Open on the laptop*.
10. **Graph:** Code is treated like Teaching wherever the graph is concerned (chains table,
    birth-session clusters, coverage and Extract now, delete-dialog graph options), with its own
    summary row. Marking code-born ideas visually is a follow-up.

## Details chosen in this plan (approve with it)

- **Where a conversation id lives:** a new table, not the page-owned layout JSON, because the
  server learns the id (from the hook) and 2b's coverage needs it:
  `code_agent_conversations(session_id → sessions ON DELETE CASCADE, pane_id, agent, conversation_id,
  transcript_path, updated_at, PRIMARY KEY (session_id, pane_id))`. Claude Code's id is chosen by
  Verstehen at launch (`--session-id`); Codex's is recorded from the first `notify`, so a Codex pane
  closed before its first turn ends starts fresh (nothing to lose). Closing a pane (removing it from
  the layout) deletes its row; the transcript itself is never touched.
- **Token and launch files:** per pane, a random token and a `0700` directory under
  `$XDG_RUNTIME_DIR/verstehen/code/<pane>` holding `prompt.md`, `mcp.json`, `settings.json`, and
  `auth-header` (read by `curl -H @file`), removed when the terminal ends. The token reaches Codex's
  MCP client through `VERSTEHEN_CODE_TOKEN` in the agent pane's environment only (commands the
  agent runs inherit it; it grants only that pane's read-only tools and hook). Never in `argv`.
- **The prompt is read at launch**; prompt edits apply to agent panes started afterwards.
- **Transcript lines for extraction (2b):** `LEARNER [id] …` for the learner's messages and
  `AGENT [id] …` for the agent's prose; thinking, tool calls, and tool results are skipped. `id` is
  the transcript's own message id, so propositions anchor to it and coverage fingerprints each
  message as teaching does (`graph/coverage.py`); no coverage migration.

## Spike results applied (orchestrator decisions, [spike](../spikes/code-agent-cli.md))

All nine checks passed with per-launch flags only. Applied to the tasks:

- **Codex instructions** use `-c developer_instructions=…` (appends); never `model_instructions_file`
  (replaces Codex's base instructions).
- **No tool prompts for Verstehen's read-only tools:** `claude --allowedTools 'mcp__verstehen__*'`,
  `codex -c mcp_servers.verstehen.default_tools_approval_mode="approve"`. Other tools keep the
  agent's own approval behaviour.
- **Codex `notify`** is `["curl", "-s", "-H", "@<dir>/auth-header", "<url>", "--data-binary"]`;
  Codex appends the JSON as the last argument. Its payload has `thread-id` and `cwd` but no
  transcript path: the hook route resolves `~/.codex/sessions/**/rollout-*-<thread-id>.jsonl`.
  `transcript_path` is optional on the route.
- **The MCP endpoint is stateless streamable HTTP:** Claude Code sends `tools/list` and
  `tools/call` without `initialize` or a session id; Codex runs the stateful flow. Both must work.
- **Resume check:** both CLIs exit with code 1 on an unknown id, so the transcript check before
  launch (decision 8) is required; Claude's file is `~/.claude/projects/<cwd slug>/<id>.jsonl`.
- **Not overridden:** Codex's update prompt at startup and Claude Code's per-folder workspace trust
  dialog stay as the agents show them (first launch in a new project folder asks once).
- **2b readers:** Claude uses each line's top-level `uuid`, learner lines are `user` lines without
  `toolUseResult`; Codex uses `response_item` messages, learner lines have `provenance.type ==
  "user"`. Whether Codex `commentary`-phase messages count as agent prose is decided in 2b.
- Claude Code auto-updated from 2.1.330 to 2.1.334 during the spike: transcript readers need
  fixture tests and the graceful failure in 2b.1.

## Draft Code prompt (for review)

`code/00-base.md`:

> ## You are teaching while you build
>
> You are a coding agent working in the learner's project, launched from Verstehen, a learning app.
> The work is real and gets done properly; the difference is that the learner should come out of
> the session understanding what was built and why.
>
> - Before explaining a concept, check what the learner already knows (the Verstehen tools). Build
>   on their existing ideas and the way they were taught; don't re-explain what they know, and say
>   so when something connects to it.
> - When you make a non-obvious choice, say why in one or two sentences, in terms of ideas they
>   already have. Skip narration of routine edits.
> - When the learner wants to understand or do something themselves, let them drive: explain the
>   idea, point at the place in the code, and let them write it. Don't take over unless asked.
> - When the learner explains something in their own words, engage with it: confirm what is right,
>   name what is wrong plainly, and fill the gap.
> - No quizzes, no tests of the learner, no "do you understand?". Questions only when you need an
>   answer to do the work or when their explanation is ambiguous.

`code/10-tools.md`:

> ## The learner's knowledge base
>
> The `verstehen` MCP server is read-only and holds what the learner has learned in Verstehen:
>
> - `list_graph_nodes` / `read_graph_node`: their ideas (propositions) and how they connect. Search
>   it before explaining a concept.
> - `list_sessions_and_folders` / `read_session`: their lessons and other sessions, with
>   transcripts. Read one when you need to know how something was taught to them, not routinely.
>
> Nothing you do here changes the knowledge base; what is explained in this conversation is added
> to it later by Verstehen.

## Tasks (commit order)

### 0. Plan and decisions (orchestrator)
- This plan, `docs/decisions.md` (Code sessions: the decisions above until implemented),
  `docs/status.md`, `docs/roadmap.md`.

### 2a.1 Spike: the two CLIs (no product code)
In `docs/spikes/code-agent-cli.md`, with `claude` 2.1.330 and `codex` 0.171.0, a throwaway
`VERSTEHEN_DATA_DIR`, and fake HOME-independent launch dirs; check and record:
- Claude Code: `--append-system-prompt-file`, `--mcp-config` file with an HTTP server and an
  `Authorization` header from `${VERSTEHEN_CODE_TOKEN}`, `--settings` adding a `Stop` hook beside
  the user's own hooks, the hook's stdin JSON (`session_id`, `transcript_path`), `--session-id` then
  `--resume`, and `--resume` with a missing id.
- Codex: the config key that **appends** developer instructions (and whether only a replacing key
  exists), `mcp_servers.<name>.url` with `bearer_token_env_var`, `notify` arguments and payload
  (thread id, transcript path or how to find the rollout file), any hook-trust prompt, `codex resume
  <id>`, and the rollout file layout.
- Both transcript formats: message ids, user vs. assistant prose, where thinking and tool calls sit.
- Uses the user's subscriptions only with the user's go-ahead (real-model calls).
- **Stop and report to the user** if Codex can only replace its instructions, needs hook trust, or
  cannot use an HTTP MCP server with a token; the fallback per decision 4 needs their OK.

### 2a.2 Storage: agent conversations
- `store/migrations/0014_code_agent_conversations.sql`, `store/code_sessions.py` (or a
  `CodeAgentConversationsStore` beside it): `get(session_id, pane_id)`, `record(…)`, `delete_pane`,
  cascade on session delete; never synced (`store/sync.py` skips the table).
- Tests (`backend/tests/store/`): record and read back, cascade, pane delete, not in a push or
  snapshot. `make check AREA='store sync'`.

### 2a.3 Code prompt
- `teaching/prompts/code/00-base.md`, `10-tools.md`; `teaching/prompts.py`: `PromptKind` gains
  `code` with `CODE_SHARED_FRAGMENTS = ("10-voice.md", "15-accuracy.md")`, the Chat pattern;
  Settings → Prompts lists **Code** (desktop only); `compose_code_prompt(settings, data_dir)`.
- Tests: segment keys, overrides apply, the shared fragments included. `make check AREA='teaching'`.

### 2a.4 MCP endpoint and hook route
- Move the four Chat tool bodies so the Chat agent and the MCP server call one implementation
  (no copies); `api/code_mcp.py` serves them with the `mcp` library's streamable HTTP app mounted at
  `/api/code/mcp`, bearer token required (the pane registry in `TerminalService`), desktop and
  verification mode only like the other Code routes.
- `POST /api/code/agent-turn`: token → pane; records the conversation id and transcript path; 2b adds
  the extraction trigger. Unknown or ended token is 401.
- Tests (`backend/tests/terminal/`): MCP tool list and a `list_graph_nodes` call with a token, 401
  without, 404 in server mode, token invalid after the pane ends; hook records the id.

### 2a.5 Launch and resume
- `terminal/agents.py`: `resolve_pane_argv` becomes a `CodeAgentLaunch` built per pane (prompt,
  token, launch dir, hook, MCP config, resume id after the transcript check); the shell path is
  unchanged. `TerminalService` keeps the pane tokens, removes launch dirs on terminal end and in
  `close_all`, and returns a `notice` per pane in the reconcile/restore answer.
- Frontend `app/src/lib/code/`: show a pane's notice as a dismissible line above the terminal.
- Tests: argv per agent (new and resumed), missing transcript starts fresh with the notice, launch
  dir permissions and cleanup, token not in argv.
- Verify: a fake `claude` and `codex` script on `PATH` in verify mode that prints its arguments,
  calls the hook, and exits on `q`; flow `code-agent.flow.ts` (open Claude Code pane, see its
  arguments, reload app state, see it resumed; delete its fake transcript, see the notice);
  feature-map entry.

### 2a.6 Docs, review rounds, full verification, PR 2a into `dev`
- `docs/architecture/terminal.md`, `teaching.md` (Code prompt), `decisions.md`, `status.md`,
  feature map.
- **Real-agent check (orchestrator, before review):** the backend from the branch in verification
  mode with a throwaway data dir, a Code session, and real Claude Code and Codex panes driven through
  the API and WebSocket: each follows the Code prompt, calls `list_graph_nodes` without a prompt, its
  hook records the conversation; after a restart both resume; a deleted transcript gives the notice.
  Done 2026-12-02, all passed after the environment fix; test transcripts deleted afterwards.
- Hand check on the laptop: the same in the installed desktop app.

### 2b.1 Transcript readers
- `terminal/transcripts.py` (or `graph/code_transcripts.py`): `read_claude_transcript(path)`,
  `read_codex_transcript(path)` → `[TranscriptMessage(id, role, text)]`, prose only; unreadable
  files raise one `TranscriptUnreadable` with a reason. Fixture files from the spike.
- Codex assistant messages of both phases (`commentary` and `final_answer`) are agent prose, like
  every Claude assistant text block (user decision, 2026-12-02).

### 2b.2 Code extraction
- **Conversation history** (user decision, 2026-12-02): migration `0015` adds
  `code_agent_conversation_history(session_id → sessions ON DELETE CASCADE, conversation_id, agent,
  pane_id, transcript_path, recorded_at, updated_at, PRIMARY KEY (session_id, conversation_id))`,
  never synced. The hook route records into it as well as into the pane's resume row; closing a
  pane, `/clear`, or `/new` changes only the resume row, never history. Existing 0014 rows are
  copied into it by the migration.
- `graph/coverage.py` gains slots built from transcript messages (`LEARNER`/`AGENT` lines);
  `ExtractionService.run_session` and coverage read every history conversation of a Code session
  whose transcript still exists (a missing or unreadable one is skipped, its coverage rows kept);
  the hook route calls `trigger`. No polling fallback (both hooks passed the spike).
- `graph/prompts.py`: `CODE_EXTRACTOR_INSTRUCTIONS` (approved 2026-12-02): the Code preamble and
  THE GOAL below, then the shared entailment, knowledge, standalone, continuation, submission, and
  messageId paragraphs. All three extractor prompts are built from the shared pieces
  (`SESSION_PREAMBLE`, `NOTES_PREAMBLE`, `EXTRACTION_CORE`, `SESSION_MESSAGE_ID_RULE`, now unused);
  a test pins `EXTRACTOR_INSTRUCTIONS` and `NOTES_EXTRACTOR_INSTRUCTIONS` byte-identical to today.
  - Preamble: *You are the extraction stage of a learning application. You read one stretch of a
    source — a coding session between a learner and a coding agent, rendered as the learner's and
    the agent's prose in reading order (LEARNER and AGENT lines; the agent's edits, commands, and
    their output are not shown) — and report what it teaches as findings for the learner's global
    knowledge graph, building on everything already extracted from this source.*
  - Goal: *THE GOAL: capture the knowledge that came up in the conversation — ideas the agent
    explained to the learner, and ideas the learner discussed or explained themselves. Most of a
    coding session is work, not teaching: what the agent did or is about to do ("I'll update the
    parser", "the tests pass now"), file and function names of this project, and plans for the task
    are not knowledge — drop them. Keep the general ideas behind the work: how a language feature,
    library, algorithm, tool, or design principle behaves and why, stated so that they hold outside
    this project. Where the learner's own explanation was wrong and the agent corrected it, the
    correction is the idea.*
- Lift the `kind != "teach"` refusals for `code` (coverage, Extract now, chains table, delete
  dialog graph options, birth-session clusters); summary row **Code sessions**.
- Tests (`backend/tests/graph/`): FunctionModel extraction of a fixture conversation, tool output
  never reaches the extractor, coverage after a run, a deleted transcript leaves coverage as is, a
  closed pane's and a cleared conversation's tail is still extracted, the two LH prompts unchanged.

### 2b.3 Sync stub
- `store/migrations/0015_code_session_stub.sql` (schema bump, plus the history table of 2b.2);
  `store/sync.py`: the `code` session row syncs (title, kind, timestamps), everything keyed to it
  (history included) still does not; incoming `code` rows
  accepted as stubs. Remote clients hide Code sessions from the sidebar and show *Open on the
  laptop* for one.
- Tests (`backend/tests/sync/`): stub round trip, entries/layout/conversations never sent, older
  peer refused.

### 2b.4 Frontend and verify
- Code page top bar: coverage ring and Extract now; graph summary row; delete dialog options.
- Flows: extend `code-agent.flow.ts` (fake transcript fixture, Extract now, node appears); the
  graph flows for the summary row and the chains table; feature-map entries.

### 2b.5 Docs, review rounds, full verification, PR 2b into `dev`
- `terminal.md`, `graph.md`, `store.md`, `decisions.md`, `status.md`, `roadmap.md` (follow-ups:
  *suggest a lesson*, marking code-born ideas).
