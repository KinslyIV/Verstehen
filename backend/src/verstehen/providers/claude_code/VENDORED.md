# Vendored Claude Code model

Source: [h0rv/pydantic-ai-claude-code](https://github.com/h0rv/pydantic-ai-claude-code),
commit **8a78bdda831d723a7eff3ad0667385b401cbeb5d** (`8a78bdd`).
Fetched through GitHub's contents API at that revision. The model and transport code from
`src/pydantic_ai_claude_code/` are retained here with the original [MIT LICENSE](LICENSE).
Copyright notices: 2026 Armin Ronacher and 2026 chem.

Local patches to upstream files:

1. `_transport.py`: the generated SDK system prompt is the plain Pydantic AI instruction
   string, including an empty string when there are no instructions. Removed the Claude Code
   preset and its append field (Q10).
2. `_transport.py`: clear stream-start usage and replace the held final message-delta usage
   with `ResultMessage.usage`. Pydantic AI maps those final counts, including cache reads/writes,
   into `RequestUsage`; assistant/partial stream counts are never summed.
3. `model.py` / `_transport.py`: an optional event callback exposes raw SDK messages to
   the app-owned `VERSTEHEN_PROVIDER_EVENTS` logger, without configuring logging inside the vendor.
4. Python files: repository Ruff import ordering and formatting (double quotes, wrapping).
   Relative imports already work under `verstehen.providers.claude_code`; no import remapping.
5. `_transport.py`: a `tool_use` block no longer starts holding stream events, so live
   `send_to_user` prose streams as it is written. `message_delta`, `message_stop`, and `error`
   still hold until `ResultMessage`, so final usage, termination, and SDK cleanup stay ordered.
6. `__init__.py`: no package re-exports, so importing `binary` or `adapter` does not load
   `claude_agent_sdk`; import from the submodules.
7. `_request.py`: `input_frames()` places a `cache_control: {"type": "ephemeral", "ttl": "1h"}`
   breakpoint on the last non-thinking block of the replayed prefix (`frames[:-1]`), before
   Claude Code's own `<system-reminder>` on the live final frame, so multi-turn and tool-loop
   history hits prompt cache instead of being rewritten every step.

8. `_transport.py`: report refusal details from stream deltas and handle refusal-only SDK
   assistant messages when the CLI emits no native stream.
9. The model and transport use the adapter's required SDK options. The transport registers
   MCP tools from Pydantic AI's schemas and adds the hook that defers execution to Pydantic AI.
   The adapter's adaptive thinking and effort take precedence over the mapped API values.
10. Removed the upstream standalone diagnostics, module entry point, and model-resolution helper.
    The SDK initialization preflight still checks subscription access before sending a prompt.
11. `model.py` subclasses Pydantic AI's `Model`, not `AnthropicModel`, and `_transport.py` takes
    the request body and yields the stream events as plain dicts, without the Anthropic client or
    a fake HTTP exchange. A lesson no longer loads the `anthropic` SDK (about 45 MB and 1 s).
12. `_request.py`: only replayed `tool_use` blocks are renamed. Verstehen writes no
    `tool_reference`, `tool_addition`, or `tool_removal` blocks and never forces one named tool.
13. `_transport.py`: when an `error` event cuts a reply short, the failure shows the provider's
    message, not "SDK did not complete one native model response". The idle and total deadlines
    raise `ModelTimeoutError` with a message instead of an empty `TimeoutError`.

`_messages.py`, `_response.py`, and `_schema.py` are app-owned: history to the wire format,
stream events to a `ModelResponse`, and tool schemas. They cover what Verstehen sends. A file by
URL or upload, or a cache marker, raises `NotImplementedError`, and `tool_choice`,
`parallel_tool_calls`, and `anthropic_*` settings are ignored.

App-owned files (not upstream): `adapter.py`, `binary.py`, and `context.py`.
The adapter always supplies the discovered absolute CLI path and every lockdown option itself:
`tools=[]`, `max_turns=1`, `setting_sources=[]`, `skills=[]`, `strict_mcp_config=True`,
`extra_args={"no-session-persistence": None}`. It also disables Claude memory files through
`CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, uses an empty temporary working directory, and passes SDK
adaptive thinking plus the selected effort. The SDK retains authentication ownership.

`context.py` follows LearnHarness's local control protocol: initialize, then
`get_context_usage` with `detail="summary"`, never a prompt. A positive integer `maxTokens`
feeds the adapter runtime cache, keyed by binary path, version, and model alias. No catalog
context estimate is used. Unsupported/failed probes leave the limit unknown.

The model profile (which thinking modes and output modes a model takes) comes from the pinned
`pydantic-ai-slim`, whose `profiles.anthropic` module does not import the SDK.

Offline verification: `make check` (live tests excluded by default).
To opt in on the laptop with an installed, signed-in `claude`, from the repository root:

```sh
uv run --project backend pytest -c backend/pyproject.toml -m live -s backend/tests/providers/test_claude_code_live.py
```

This sends one short Haiku request using the user's subscription and prints the discovered
CLI version/path. It uses a temporary data directory and never opens the login file itself.
The pinned tested version is 2.1.327; changing it or its pinned checksum requires the user-run
live check. The implementation agent did not run this test or download the binary.
