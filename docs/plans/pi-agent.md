# Pi as a Code agent

> Status: **approved by the user (2026-12-03).** Implementing on `t3/pi-agent` off `dev`.

## Overview

**What changes.** Code sessions get a third coding agent, [pi](https://github.com/earendil-works/pi)
(`pi` on PATH), next to Claude Code and Codex. A pi pane is a full Code agent: Verstehen's Code
prompt, the read-only knowledge-base MCP tools, the end-of-turn record, resume after a restart, and
graph extraction from its conversation. Nothing is removed; shell, Claude Code, and Codex panes are
unchanged.

**The structure afterwards.** Pi has no per-run MCP or hook flags, so each pi pane gets one small
generated extension file in its private launch directory:

```
CodeAgentLauncher._pi_argv
  └─ <launch dir>/prompt.md, <launch dir>/verstehen.ts (0600, removed with the pane)
     pi -e verstehen.ts --append-system-prompt prompt.md (--session-id <uuid> | --session <file>)
        verstehen.ts ─ registerMcpServer("verstehen", url, Bearer ${VERSTEHEN_CODE_TOKEN}, exposure "direct")
                     └ on agent_settled: POST /api/code/agent-turn {session_id, session_file}
/api/code/agent-turn (pi branch) ─▶ code_agent_conversations + history ─▶ extraction
code_transcripts.read_pi_transcript ─▶ every user/assistant message in file order
```

**What the user notices.** "Pi" appears in the **+** menu and the split menu when `pi` is on PATH;
tabs read e.g. "Shell + Pi". Pi panes resume their conversation after a restart and feed the
coverage ring and the knowledge graph like the other agents.

**Non-obvious effects.**
- Migration `0018` widens the `agent` CHECK of `code_agent_conversations` and
  `code_agent_conversation_history` to `('claude', 'codex', 'pi')` (SQLite table rebuild; neither
  table is synced).
- The pane kind `pi` is stored in layouts and conversation rows.
- `~/.pi` joins `SENSITIVE_HOME_PATHS` (it holds `agent/auth.json`, pi's provider credentials), so
  no Verstehen agent's file tools can read it, like `~/.claude` and `~/.codex`.
- Pi's update check and its project-trust prompt are left as pi shows them, like Codex's.

## User decisions

1. **Full Code agent (Q1: A):** prompt, knowledge MCP, end-of-turn record, resume, and extraction.
2. **Branches (Q2: A):** the pi reader reads every `message` entry in file order, abandoned `/tree`
   branches included, matching the Claude reader. `/fork` and `/new` give a new session id, recorded
   like Claude's `/clear`.
3. **Tool exposure (Q3: A):** the `verstehen` MCP server is registered with `exposure: "direct"`, so
   the four knowledge tools are declared to the model like built-in tools.
4. **Name (Q4: A):** pane kind `pi`, label "Pi".

## Checked with real pi 1.6.0 (no model calls)

In a scratch folder with a temporary `PI_CODING_AGENT_DIR` and `PI_OFFLINE=1`:
- `-e <file>.ts` loads a per-launch extension; `pi.registerMcpServer` with an HTTP config and
  `exposure: "direct"` succeeds; `session_start` sees `getSessionId()` and `getSessionFile()`.
- `--session-id <uuid>` sets the new session's id; the file is
  `~/.pi/agent/sessions/--<cwd slug>--/<timestamp>_<uuid>.jsonl`, written on the first message.
- `--session <missing path>` does not fail, it opens a new session, so the resume check (the
  recorded file still exists) stays in `CodeAgentLauncher` as for the other agents.
- None of the user's installed pi packages replaces the built-in MCP support (which would make
  `registerMcpServer` an extension error).

## Tasks

### 1. Backend: pane kind, launch, turn route, migration

- `terminal/agents.py`: `PaneKind` and `PANE_KINDS` gain `pi`; `available_agents` adds
  `TerminalAgent(kind="pi", label="Pi")` when `which("pi")`; `resolve_pane_argv` accepts `pi`.
- `terminal/code_agent.py`: `AgentKind` gains `pi`; `_pi_argv` writes `prompt.md` and
  `verstehen.ts` and returns
  `[pi, "-e", verstehen.ts, "--append-system-prompt", prompt.md, "--session-id", <uuid>]`, or
  `--session <recorded transcript path>` when resuming. The extension reads the token from
  `process.env.VERSTEHEN_CODE_TOKEN` (never in `argv` or the file), registers the MCP server, and on
  `agent_settled` posts `{"session_id", "session_file"}` with `fetch` (Node's `fetch` ignores proxy
  variables; agent panes still get the loopback `NO_PROXY`). A failed post is ignored, like the
  `curl` hooks.
- `transcript_exists`: pi rows always carry `transcript_path` after a turn; a row without one is
  treated as missing (new conversation plus the notice).
- `api/code_agent.py`: a `PiTurn` model; the pi branch requires an absolute `.jsonl`
  `session_file`, the same rule as Claude's `transcript_path`.
- `store/code_sessions.py`: `AgentConversation.agent` gains `pi`; migration
  `0018_pi_code_agent.sql` rebuilds both tables with the wider CHECK, keeping their rows.
- `teaching/files/access.py`: `.pi` in `SENSITIVE_HOME_PATHS`.

### 2. Backend: transcript reader

- `graph/code_transcripts.py`: `read_pi_transcript(path)`: the header line is checked
  (`type == "session"`, version 3; another version is `TranscriptUnreadable`), then every
  `type == "message"` entry in file order: `role == "user"` → learner, `role == "assistant"` →
  agent, using text blocks only (string content is accepted for user messages); tool results,
  bash executions, custom messages, compaction and branch summaries are skipped. The id is the
  entry's `id`. Hooked into the reader dispatch next to Claude and Codex.

### 3. Frontend

- `app/src/lib/code/layout.ts`: `PANE_LABELS.pi = 'Pi'`, `isPaneKind` accepts `pi`.
- Regenerate `app/src/lib/api/schema.d.ts`.

### 4. Fake pi, tests, verify

- `backend/tests/fixtures/fake_code_agents/`: a fake `pi` that records its argv, whether the token
  is in its environment, and the extension's registered MCP config (the fake reads the generated
  `verstehen.ts` and evaluates the config it would register), writes a pi-format session file, and
  posts the turn like the extension does.
- Backend tests (named after the behavior): `test_pi_pane_starts_with_extension_prompt_and_new_session_id`,
  `test_pi_pane_resumes_recorded_session_file`, `test_pi_extension_keeps_token_out_of_file`,
  `test_pi_turn_records_conversation_and_session_file`, `test_pi_turn_refuses_relative_session_file`,
  `test_pi_reader_keeps_user_and_assistant_text_in_file_order`,
  `test_pi_reader_reads_abandoned_branches`, `test_pi_reader_rejects_unknown_session_version`,
  migration test that existing rows survive `0018` and `pi` rows are accepted.
- `layout.test.ts`: "Shell + Pi" label.
- Verify flow `terminal/code-agent.flow.ts`: add a pi pane, check its recorded launch, screenshot
  `code-agent-pi.png`, close and reopen, check it resumed the same session file.
- `make verify-live` stays Claude Code only.

### 5. Docs

- `docs/architecture/terminal.md`: pi in the code map and the Code agents section.
- `docs/architecture/graph.md`: the pi reader.
- `docs/decisions.md` (Code sessions): the per-pane extension instead of flags, `direct` exposure,
  reading abandoned branches, `fetch` for the turn post, `.pi` as a sensitive path.
- `docs/feature-map.md`: the pi pane entry; `docs/status.md`.

## Checked with a real pi turn (2026-12-03, at the user's request)

Verstehen on a temporary data dir, one pi pane opened through the layout route and driven over its
WebSocket, with the user's own pi config and extensions:
- pi declared the four `mcp__verstehen__*` tools, called `list_sessions_and_folders`, and answered
  from its result (one session, "project");
- Verstehen's Code prompt was in pi's system prompt (`addendum`);
- the extension's post recorded the turn, and coverage read the session file (2 messages, nothing
  unreadable);
- `pi --session <that file>` resumed the conversation and quoted the earlier question.
