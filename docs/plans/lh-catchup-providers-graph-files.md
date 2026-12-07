# Plan: LH Catch-up — Providers, Graph & File/PDF Safety

**Branch:** `lh-catchup-providers-graph-files` (from `origin/dev`)
**Reference specification:** LearnHarness commits in `/home/immata/learnharness`

## Overview

This PR ports the applicable reliability, readiness, and safety fixes from 14 LearnHarness commits
across three areas:

1. **Claude Code bridge reliability** (`429c73af`, `68078340`, `1bc03480`; with `9d8fd41e`,
   `bdb04d5e`, `e3cfff6e` audited against Verstehen's `claude_agent_sdk` architecture).
2. **Graph extraction readiness/errors & refused notes imports** (`a762701d`, `53c51196`).
3. **File, PDF job & ChatGPT image safety** (`fed505f6`, `1b8748fe`, `eaa8db2e`, `3cab6a3a`,
   `797e2f47`, `6a9f459d`).

---

## Task 1: Claude Code Bridge Reliability & Empty Settled Thinking

### 1.1 Accept four-part and `claude`-prefixed CLI versions (LH `429c73af`)
- **File:** `backend/src/verstehen/providers/claude_code/binary.py` (`inspect_binary`)
- **Change:** Update the `--version` regex to accept an optional `claude ` prefix and an optional
  fourth numeric build component while capturing only the three-part `X.Y.Z` version:
  `r"(?:claude )?(\d+\.\d+\.\d+)(?:\.\d+)?(?:\s+\(Claude Code\))?"`
- **Tests:** `backend/tests/providers/test_claude_code.py`
  - Accept `"claude 2.1.330.1781"`, `"2.1.330.1781 (Claude Code)"`, `"claude 2.1.327"`,
    `"claude 2.1.258.9999"` and expose only the three-part version.
  - Reject `"claude 2.1.330.1781.9"`, `"claude-code 2.1.330"`, `"2.1.330.beta"`,
    `"claude  2.1.330"`.

### 1.2 Surface refusal `stop_details` in stream errors (LH `68078340`)
- **Files:**
  - `backend/src/verstehen/providers/claude_code/_transport.py`
  - `backend/src/verstehen/providers/claude_code/VENDORED.md` (note local patch)
- **Changes:**
  - Import `AssistantMessage` from `claude_agent_sdk`.
  - Add `_format_refusal_message(details: dict[str, str]) -> str`:
    base `"The model refused to complete the request"`, append `f" ({category})"` when `category`
    is non-empty, append `f": {explanation}"` when `explanation` is non-empty, and add a trailing
    period when neither is present (`"The model refused to complete the request."`).
  - Track `self.refusal_details: dict[str, str] = {}` on `_SDKStream`.
  - In `_SDKStream._message`: handle `isinstance(message, AssistantMessage)`; if
    `message.stop_reason == "refusal"`, set `self.refused = True`.
  - In `_SDKStream._event`: on `message_delta`, inspect `delta.get("stop_details")`; if a dict,
    extract trimmed non-empty `category` and `explanation` strings and merge into
    `self.refusal_details`.
  - In `_SDKStream._run`: check `if self.refused:` **before**
    `if not self.complete or self.result is None:` so non-streamed `AssistantMessage` refusals
    raise `ContentFilterError(_format_refusal_message(self.refusal_details))` instead of
    `UnexpectedModelBehavior`.
- **Tests:** `backend/tests/providers/test_claude_code.py`
  - Streamed refusal with `category` + `explanation`, `category` only, `explanation` only, and
    blank/missing `stop_details`.
  - Non-streamed `AssistantMessage(stop_reason="refusal")` without stream events raises
    `ContentFilterError`.

### 1.3 Hide empty / whitespace-only settled thinking rows (LH `1bc03480`)
*(Initial `content_block_start` text/thinking is already preserved by `_transport.py` forwarding raw
SSE to Pydantic AI's `AnthropicStreamedResponse._map_content_block_start`.)*
- **Files:**
  - `app/src/lib/components/session-thread.svelte`
  - `app/src/lib/session/working-status.ts`
- **Changes:**
  - In `session-thread.svelte`: filter thinking parts to `part.type === 'thinking' && part.thinking.trim().length > 0`
    both when computing `hasThinking` and when joining `thinking` text for `<Reasoning>`, so
    multiple empty thinking parts (`['', ''].join('\n\n')`) or whitespace-only parts never render
    an empty settled thinking row.
  - In `working-status.ts`: check `lastPart.thinking.trim().length > 0` instead of `.length > 0`
    for consistency with text parts.
- **Tests:** `app/src/lib/components/session-thread.svelte.test.ts`
  - Settled assistant entry with one empty thinking part, two empty thinking parts, or
    whitespace-only thinking renders no `AGENT'S THINKING` / `Reasoning` row.

### 1.4 NarrationGuard sibling-question hold on failed `send_to_user` (LH `9d8fd41e`, `bdb04d5e`)
*(Verstehen's Claude Code bridge runs `max_turns=1`, rejects undeclared tools immediately in
`_transport.py`, and delegates JSON parsing to Pydantic AI, so LH's CLI-side bare-call and JSON
retry changes do not apply to `_transport.py`. The Pydantic AI counterpart in `NarrationGuard`
ensures a sibling question cannot bypass prose delivery when `send_to_user` in the same response
failed validation.)*
- **File:** `backend/src/verstehen/teaching/delivery.py` (`NarrationGuard.before_tool_execute`)
- **Change:** Also block a question tool when `response is not self.delivered` and the same
  `ModelResponse` contains a `ToolCallPart` with `tool_name == "send_to_user"` (still bounded by
  `NARRATION_GUARD_MAX_BLOCKS`).
- **Tests:** `backend/tests/teaching/test_delivery.py` (or existing narration guard test file)
  - When a `ModelResponse` has a `send_to_user` tool call that has not been delivered yet and a
    sibling question tool call (with no narration signature), `NarrationGuard` raises `ModelRetry`.

### 1.5 Dropped stream retry (`abandoned_blocks`, LH `e3cfff6e`)
- **Not applicable / blocked by `claude_agent_sdk` + live SSE:** `claude_agent_sdk` (`0.2.185`)
  strips the top-level `abandoned_blocks` field when constructing `StreamEvent`, and `_transport.py`
  forwards live SSE chunks directly into `AsyncAnthropic` where already-yielded chunks cannot be
  rolled back. Record this as a known difference in `docs/decisions.md`.

---

## Task 2: Graph Extraction Readiness/Errors & Refused Notes Imports

### 2.1 Backend: Extraction readiness, single-flight, error sanitization & 200/503 responses (LH `a762701d`)
- **Files:**
  - `backend/src/verstehen/graph/errors.py` (or `extraction_service.py`)
  - `backend/src/verstehen/graph/extraction_service.py`
  - `backend/src/verstehen/graph/model.py` (if `RunningExtraction.phase` gains `"queued"`)
  - `backend/src/verstehen/api/graph.py`
  - `app/src/lib/api/schema.d.ts` (regenerated/updated for `POST /api/graph/coverage/extract` `200`)
- **Changes:**
  1. **Sanitized error formatting (`format_extraction_error`):**
     Map non-abort extraction failures to fixed, sanitized user-facing messages matching LH's
     classification:
     - extractor never submitted findings / auditor never submitted review
     - background model use not allowed (`GraphRefused("background_not_allowed")`)
     - `ResolutionError` / model unavailable / not configured / sign-in required
     - HTTP 429 / rate limit
     - HTTP 401/403 / auth
     - timeout / network error
     - context length / prompt too long
     - generic fallback (`"Extraction failed. Try again."`)
  2. **Record all non-abort failures in `ExtractionService.run_session()`:**
     - Record formatted error for every non-`CancelledError` batch failure (not only errors with
       `.reason`).
     - When some batches succeed and some fail, record a partial-batch summary
       (`f"Partial extraction: {failed} of {total} batches failed. {last_error}"`).
     - Catch unexpected outer `run_session()` failures (non-`CancelledError`) and record them.
     - Guard recording against deleted sessions (check `sessions_store.get(session_id) is not None`).
     - Cap `self.failure_reasons` at 200 entries (evicting oldest).
  3. **Single-flight admission & `200 { started: false }` when nothing uncovered:**
     - In `ExtractionService.start()`, reserve single-flight before awaiting `ready(purpose)` (and
       expose `"queued"` phase in `RunningExtraction` while preparing, abortable via `abort()`,
       `deleting_source()`, `deleting_graph()`).
     - After `ready(purpose)` succeeds, re-verify the session exists and check whether there is
       uncovered content (using `code_coverage` for `code` sessions or `coverage` for `teach`
       sessions; for `code`, if unreadable, keep existing behavior). If nothing is uncovered (or
       cancelled during prep), release single-flight and return `None` so `POST /api/graph/coverage/extract`
       returns HTTP `200` with `{"started": false}`.
     - If `ready(purpose)` raises `ResolutionError`, `GraphRefused`, or another unexpected error,
       release single-flight cleanly without clearing a prior `failure_reason`.
     - In `backend/src/verstehen/api/graph.py` (`POST /api/graph/coverage/extract`):
       - Return `202` with `ExtractionStarted(started=True)` when a run is admitted.
       - Return `200` with `ExtractionStarted(started=False)` when nothing is uncovered / cancelled.
       - Return `409` on already-running, `404` on unknown session, `400` on non-extractable kind.
       - Catch unexpected start exceptions and return `503` with `{"error": format_extraction_error(err)}`
         (preserving `ResolutionError` and `GraphRefused` envelopes/statuses).
- **Tests:** `backend/tests/graph/test_extraction.py`, `backend/tests/graph/test_extraction_api.py`
  - `format_extraction_error` classification matrix.
  - `run_session` records non-`.reason` failures (`never submitted findings`, `never submitted a review`,
    rate-limit, auth, timeout, context limit, background policy, partial batch summary, outer
    failure), skips recording for deleted sessions, and caps `failure_reasons` at 200.
  - `POST /api/graph/coverage/extract` returns `200 { started: false }` when nothing uncovered,
    `409` on concurrent start during `ready()`, and `503` on unexpected start error.
  - Update `test_failure_reason_survives_a_conflict_that_appears_during_readiness` for single-flight
    across `ready()`.

### 2.2 Frontend: Extraction coverage error handling & loader serialization (LH `a762701d`)
- **Files:**
  - `app/src/lib/api/client.ts`
  - `app/src/lib/graph/extract-now-button.svelte`
  - `app/src/lib/graph/coverage-menu-block.svelte`
  - `app/src/lib/graph/coverage-ring.svelte` (verify wiring)
- **Changes:**
  - `client.ts`: `extractCoverage(sessionId)` returns `Promise<{ started: boolean; running: boolean }>`
    distinguishing `202` (`{ started: true, running: true }`), `200` (`{ started: false, running: false }`),
    and `409` (`{ started: false, running: true }`), while throwing `ApiError` on `503`/other errors.
  - `extract-now-button.svelte`:
    - Do not wipe out a fresh POST `refusal` simply because an older server `failure` is truthy.
      Clear `refusal` only when `busy` becomes true, `complete` becomes true, or the server's
      `failure` / `last_folded_at` actually changes from its previous value.
    - Await `onstarted?.()` before clearing `requesting`, and apply a POST `refusal` *after* the
      refresh so a fresh refusal is never masked by a stale server `failure`.
  - `coverage-menu-block.svelte`:
    - Serialize and coalesce coverage `load()` calls (at most one active + one queued trailing read)
      keyed by `sessionId` via `$effect`, ignoring stale responses from a previous `sessionId`.
    - On status read failure, keep the previous `coverage` instead of blanking the block to `null`,
      track `statusReadFailed`, and pass `"Could not refresh extraction status."` as the error when
      no fresher refusal is active.
- **Tests:**
  - Add Vitest component tests: `app/src/lib/graph/extract-now-button.svelte.test.ts` and
    `app/src/lib/graph/coverage-menu-block.svelte.test.ts` covering:
    - Fresh POST refusal preserved even when an older `failure_reason` is already present.
    - `200 { started: false }` and fast failure settle out of `Running` cleanly.
    - `409` refreshes without falsely reporting an error.
    - Failed coverage refresh keeps the block visible and shows `"Could not refresh extraction status."`.
    - Overlapping coverage reads serialize/coalesce without stale overwrite.

### 2.3 Refused notes imports stay out of the source tree (LH `53c51196`)
*(Verstehen's `import_notes()` already runs `self.running(source)` and `await self.ready("foreground")`
before `register_import` and `upsert_source` inside a single transaction.)*
- **Files:** `backend/src/verstehen/graph/extraction_service.py` (ensure `"queued"` visibility if
  shared with `start()`), `backend/tests/graph/test_extraction_api.py` & `test_extraction.py`.
- **Tests to add:**
  - Refused nested-path notes import (`Course/Sub/notes.md`) on busy, `models_not_configured`,
    `model_unavailable`, or abort during readiness leaves `organization.folders`,
    `organization.placements`, and `sources` completely untouched.
  - Admitted import that fails or is aborted mid-extraction retains its folder placement.
  - Legacy unplaced source stays at root on reimport.

---

## Task 3: File, PDF Job & ChatGPT Image Safety

### 3.1 `read`: bounded preview of oversized first lines (LH `fed505f6`)
- **File:** `backend/src/verstehen/teaching/files/read.py`
- **Changes:**
  - Add `truncate_utf8_bytes(raw: bytes, max_bytes: int) -> str` that truncates UTF-8 bytes at
    `<= max_bytes` without splitting multi-byte code points (trimming any incomplete trailing UTF-8
    sequence before decoding).
  - In `text_slice()`: when `not selected` and `size > MAX_OUTPUT`, capture the truncated prefix of
    the first requested line, continue counting `total` lines through EOF, and return:
    `f"{head}\n\n[Showing line {offset} of {total} (truncated at 50.0KB limit; remainder of line omitted).{continuation}]"`
    where `continuation = f" Use offset={offset + 1} to continue." if offset + 1 <= total else ""`.
- **Tests:** `backend/tests/teaching/test_learner_files.py`
  - Single-line >50KB file (no `Use offset=`).
  - Multi-line file with multi-byte emoji line >50KB (no `\uFFFD`, `<= 51,200` bytes, `Use offset=2`,
    and `offset=2` reads line 2).
  - Oversized line at later `offset` with `limit=1`.

### 3.2 `ls` & `find`: reject nonpositive limits (LH `1b8748fe`)
- **File:** `backend/src/verstehen/teaching/files/tools.py`
- **Changes:** Add `ge=1` to `Field(...)` on `ls.limit` and `find.limit` (matching `read` and `grep`).
- **Tests:** `backend/tests/teaching/test_learner_files.py`
  - `ls` and `find` JSON schemas expose `"minimum": 1`, reject `0` and `-1`, and accept `None`/`1`.

### 3.3 `files`: preserve directory boundaries in globstar (`**`) searches (LH `eaa8db2e`)
- **File:** `backend/src/verstehen/teaching/files/search.py`
- **Change:** In `glob_to_regex`, map `"**/": r"(?:.*/)?"` instead of `".*"` (bare `"**"` stays `".*"`).
- **Tests:** `backend/tests/teaching/test_learner_files.py`
  - `**/notes/*.md`, `notes/*.md`, `/**/notes/*.md` match `notes/lesson.md` and `deep/notes/lesson.md`,
    not `mynotes/lesson.md` or `deep/mynotes/lesson.md`.
  - `src/**/test.ts` matches `src/test.ts`, `src/deep/test.ts`, `src/deep/more/test.ts`, not
    `src/contest.ts` or `src/deep/contest.ts`.

### 3.4 `pdf`: reject missing PDF before starting a job (LH `3cab6a3a`)
- **Files:**
  - `backend/src/verstehen/teaching/job_tools.py`
  - `backend/src/verstehen/jobs/workers/pdf.py`
- **Changes:**
  - Add `check_pdf_path(absolute: Path) -> None` in `job_tools.py` using `stat.S_ISREG`; raise
    `ValueError(f"Cannot open PDF {absolute}: {reason}")` with `"no such file"` for
    `FileNotFoundError` and `"it is not a regular file"` for non-regular files.
  - In `pdf()` tool: when `await dispatcher.is_new(call_id)`, resolve `path.strip()` and run
    `await asyncio.to_thread(check_pdf_path, absolute)`; raise `ToolFailed(str(error))` on failure.
    Keep raw `path` in the dispatched payload, and skip the check on replay.
  - In `jobs/workers/pdf.py`: resolve `path.strip()` consistently with dispatch.
- **Tests:** `backend/tests/jobs/test_jobs.py` (or `test_pdf_figures.py`)
  - Missing file fails before job creation with `Cannot open PDF ...: no such file`.
  - Directory fails before job creation with `Cannot open PDF ...: it is not a regular file`.
  - Existing regular PDF (including surrounding whitespace) dispatches and keeps raw `path`.
  - Replaying an existing `tool_call_id` skips the stat check even if the file was later deleted.

### 3.5 `visual`: treat a blank image path as no image (LH `797e2f47`)
- **File:** `backend/src/verstehen/teaching/job_tools.py`
- **Change:** In `visual()`, normalize `image = image if image and image.strip() else None` before
  validation and dispatch payload construction.
- **Tests:** `backend/tests/jobs/test_pdf_figures.py` / `test_jobs.py`
  - `image=""` and `image=" \t\n"` succeed without `"image"` in the dispatched job input.
  - `image=""` with `pdf=...` succeeds as a PDF-only visual job (not rejected as both).

### 3.6 ChatGPT stateless image byte cap, HTTP 413 handling & bounded PDF render size (LH `6a9f459d`)
- **Files:**
  - `backend/src/verstehen/providers/chatgpt/client.py`
  - `backend/src/verstehen/providers/chatgpt/adapter.py`
  - `backend/src/verstehen/jobs/workers/pdf_ops.py`
- **Changes:**
  1. `chatgpt/client.py`:
     - Add `CHATGPT_IMAGE_BYTE_BUDGET = 30 * 1024 * 1024` and
       `OMITTED_IMAGE_NOTE = "[Image omitted to stay within request size limit.]"`.
     - Add `trim_chatgpt_images_to_budget(messages, max_bytes=CHATGPT_IMAGE_BYTE_BUDGET)` walking
       messages and parts newest-first across `UserPromptPart` and `ToolReturnPart`, measuring
       base64 byte size `((len(block.data) + 2) // 3) * 4`, keeping a contiguous newest-first
       suffix `<= max_bytes`, and replacing the first over-budget image and all older images with
       `OMITTED_IMAGE_NOTE` via shallow copies without mutating caller objects.
     - Apply in both `AccountModel.request` and `AccountModel.request_stream`.
  2. `chatgpt/adapter.py`:
     - Add `REQUEST_TOO_LARGE_REASON = "ChatGPT request exceeded the size limit (HTTP 413). Start a new session or use smaller images. No API-key fallback was used."`
     - Match status `413`, `oauth_error == "request_too_large"`, or
       `r"\b413\b|payload too large|request too large|entity too large|body too large|request_too_large"`
       in `ChatGPTAccountAdapter.unavailable()`, returning `AccountUnavailable(REQUEST_TOO_LARGE_REASON, "unavailable")`
       without echoing raw provider text or marking the account for sign-in.
  3. `jobs/workers/pdf_ops.py`:
     - Add `DEFAULT_RENDER_FIT_LONG_SIDE = 2000` and `MAX_RENDER_FIT_LONG_SIDE = 2048`.
     - Update `pdf_render(path, spec, dpi=150, *, fit_long_side=DEFAULT_RENDER_FIT_LONG_SIDE)` to
       bound the scale matrix (`scale = min(dpi / 72, min(MAX_RENDER_FIT_LONG_SIDE, fit_long_side) / long_side)`)
       before rasterizing with PyMuPDF.
- **Tests:**
  - `backend/tests/providers/test_chatgpt.py`:
    - `trim_chatgpt_images_to_budget` newest-first contiguous suffix, older smaller image omitted
      once budget exceeded, `UserPromptPart` + `ToolReturnPart`, non-mutation of input messages.
    - HTTP 413 / `request_too_large` / payload-too-large surfaces exact `REQUEST_TOO_LARGE_REASON`,
      does not echo private provider payload, and does not mark account `needs_sign_in`.
  - `backend/tests/jobs/test_workers.py`:
    - `pdf_render` caps large-format page long side at `<= 2000` px (and respects explicit
      `fit_long_side` clamped to `2048`).

---

## Verification Plan

- **Implementer (scoped only):**
  - `make check AREA='providers graph teaching jobs'`
  - `make verify AREA='graph'` (since `app/src/lib/graph/` and `session-thread.svelte` change)
- **Orchestrator (pre-PR):**
  - Fetch & merge latest `origin/dev`
  - Full `make check`
  - Full `make verify` + inspect screenshots of changed UI flows
  - `make verify-live`
