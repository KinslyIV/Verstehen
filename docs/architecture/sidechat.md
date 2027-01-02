# Side chat

Owns side questions: a learner asks a helper about a teaching segment without
interrupting the lesson, and each new exchange is later delivered to the teacher once, as a
hidden marker.

LearnHarness spec: [side chat](../learnharness/side-chat.md).

## Code map

Backend, `backend/src/verstehen/sidechat/`:

| File | What it holds |
|---|---|
| `service.py` | `SideChatService`: list, ask, answer (streamed like a turn), stream and reattach, stop, retry, `snapshot` for delivery, shutdown |
| `segments.py` | segments computed on the server: each assistant entry's segment, the boundary entry points, the current segment |
| `lesson.py` | the redacted lesson document the helper reads (open-question keys hidden, answered questions shown) |
| `helper.py` | the helper's instructions and streamed answer with tools |
| `live.py` | bounded lesson and Side Chat context for a voice call |
| `delivery.py` | the delivery ledger, marker texts and suffixes, and the budget check (`side_context_fits`) |
| `inputs.py`, `turns.py` | request validation and clipping (UTF-16 limits), helper model turns |

Frontend, `app/src/lib/sidechat/`: `feed.svelte.ts` (threads, drafts, streams), `side-chat-panel.svelte`
(the right panel's Side chat tab; a live-Markdown `markdown-input.svelte` field, learner bubbles through
`learner-markdown.svelte`), `side-entry-button.svelte` (under each segment's last teacher
message), `lesson-selection.svelte` and `selection.ts` (select teacher text → the shared selection
toolbar: **Side chat**, with a Markdown-reconstructed quote, or **Ask**, which quotes it as Markdown
into your message; see [session](session.md); `selection.ts` also exports `copyMarkdownSelection`,
mounted on `document` in `app/src/routes/+layout.svelte`, so `Ctrl+C` on any rendered `.markdown`
surface copies reconstructed Markdown — plain code inside one `<pre>`, cell Markdown inside one
table cell).

## Live voice

In a desktop lesson, **Ctrl+Shift+L** starts or ends Live. Side Chat has the start button,
captions and mute. The header shows the call even with the panel closed. It stays connected across
steps and panel changes. Leaving the lesson, rewinding locally or through sync, or deleting the
lesson ends the call. In Settings →
Lesson, **Live inactivity timeout** defaults to five minutes without captions. Zero disables it
for future calls. Muting keeps the call connected and can consume the Codex allowance.

The browser owns the WebRTC peer. Codex app-server 0.180.0 provides V3 signaling and captions.
The backend sends bounded recent redacted Main text plus the current Side Chat and a few older
exchanges at startup. Developer-role text appends refresh lesson context quietly. Codex Live
can answer directly. A delegated request uses the lesson's selected Side Chat model, appears as a
consultation in that step, and returns a short speakable update after it settles. Delegation IDs
are deduplicated. Distinct consultations are queued at their originating step. If a typed answer
already owns that thread, the consultation waits and retries with the same request ID and lesson
revision. Client-managed handoffs suppress the restricted backing Codex turn's automatic
output. Codex can still run that backing turn and consume additional allowance. App-server
exposes no separate Live usage report, so Verstehen leaves Live usage unmeasured.

Completed captions are saved before being published to the window. An utterance keeps the
step where its caption began, and a reply follows its learner utterance across a step boundary.
The store keeps completed text, without audio or partial captions. A cancellation removes the
interrupted caption and releases the assistant's step association. While Main works between steps,
speech remains with the previous step. The sharing switch governs forwarding to Main. Live carries
per-step choices through microphone and socket setup, after pending sharing saves settle. During
the call the socket persists changes. A new consultation thread takes the latest sharing choice
when the question is saved, including a change received while resolving the helper.
Recalled private history can surface in a later shared answer. Voice gives hints on open
assessments. The learner submits answers and controls their own view.

## Helper tools

Typed Side Chat and Live consultations use the same tools. The helper can query redacted lesson
blocks and page backward through Side Chat, even across unshared threads. In the requesting
desktop window it can read visible lesson text and selection or inspect a screenshot of Verstehen.
The screenshot is held in memory and routed to the selected Vision model when the selected
Side Chat model's catalog entry does not support image input. The PDF reader uses the saved
open PDF tab within lesson attachments and
starts from its saved page. No volatile UI material is sent at startup. The Vision fallback receives
the open question and problem text with keys and rationales hidden. It runs the same output check
as Side Chat workers before returning text. The check allows reflective prompts and inspects
each clause for explicit answers, verdicts and option eliminations.

Research, figures, demos, and PDF briefs use the existing workers. Side Chat shows work next to
its originating question. Stop ends the helper and cancels its active workers. The helper can list
and revise its figures and demos. Tested demos use the existing Demos tab, which the learner
opens. Main receives conversation and short completed activity descriptions under the thread's
sharing choice. Full worker payloads stay out of Main's context. Consecutive Live exchanges share a
marker. The rendered Live markers have an aggregate 8,000 UTF-16 code-unit limit, including their
headers and footers. Shortened markers keep the beginning and end, while every covered exchange
stays in Side Chat and in the delivery ledger.

## How it works

- **Thread reads.** Follow-ups by ID, stream attachment and answer completion fetch the
  requested thread within its session. The lesson snapshot still includes every thread and
  overlays any live partial answer.
- **Segments.** A segment is the assistant output between learner inputs: a learner message or a
  successful question answer ends it, and its first assistant entry's id is the segment id.
- **Practice sessions:** `practice-thinking` and `practice-next` markers end a segment like a
  learner message, and a `problem` call is a visible entry point. The document shows the open
  problem without its model solution, even when it was posed before a compaction; past problems
  show their submitted notes, revealed solution, and conclusion. Submitted question reasoning
  is labeled “The learner's notes” in the helper's lesson document.
- **The lesson document** starts at the active compaction's kept entry and leaves out the private
  summary; an open question from before the cut stays in it. Each answer pairs with the question
  call before it, not a later reuse of its `tool_call_id`, and open options and `multiSelect` are
  read through the same parser as the dock. For prompt-cache reuse across follow-ups, `SideChatService`
  freezes the initial `<lesson>` snapshot in the helper's `instructions` (resetting after a
  compaction), appends only new lesson entries as `<lesson-update>` on follow-up turns, keeps each
  exchange's `working` text attached to that exchange, and passes `session_id` to `stream_side_answer`
  for sticky ChatGPT cache routing.
- **Options are lettered like the cards.** Open single-select questions list `- A. label` in the
  displayed (shuffled for quizzes) order, answered ones prefix `A. ` to each lettered option (saved
  `option_order`, else the older-answer rule in [teaching](teaching.md)); other questions keep
  `1. label`.
- **A PDF area** (**Select area** → **Side chat**) arrives as an image attached to the current
  segment's thread, with `[name · p. N]` as its pending quote
  ([frontend shell](frontend-shell.md#pdf-area-selection)).
- **One thread per segment**, stored in `side_threads` and `side_exchanges`. With no thread
  opened, the tab shows the current segment's thread; Ctrl+J opens it, dropping a quote
  that waits in another thread, and a second press closes the panel.
- **An answer streams like a turn.** `POST …/side-chats` saves the question and returns the thread;
  `GET …/side-chats/{thread}/stream` replays and then streams live, and also reattaches after a
  reload. A repeated request id returns the existing thread (reattach); a second ask while one is
  being answered gets 409. Stop keeps the partial text.
- **The ask waits for a running compaction** (injected `wait_for_compaction`), so the lesson document
  never reads a half-written cut.
- **Side answers are foreground requests** on the session's model. Each admitted model response
  has a `usage` row with role `sideQuestion`.
- **Settings → Prompts → Side Chat** edits Base and Style through the shared override service.
  The helper reads the active fragments for each ask under `prompt_edit_lock`. Voice, Accuracy, and
  Formatting appear under Shared with Side Chat listed among their users. Style adapts depth
  to the question. A correction enters the helper’s context as an update. A new snapshot skips
  the withdrawn verdict and shows the correction at the point it was recorded.
- **While a question is pending**, asks from the current thread carry the dock's unsubmitted text
  as `working`.
- **Delivery to the teacher** goes through the context-update step ([session](session.md)) as the
  `side_question` kind: computed from `SideChatService.snapshot` at each model request, never
  queued. Each new exchange, and each later revision of it (a continued partial reply, appended
  text, a status change), is delivered once, via the ledger. Turn-start markers
  (`exchange_<thread>_update_<n>`) are saved with the input; mid-run markers arrive before later
  model requests. Delivery is withheld while a question is pending and never wakes the teacher by
  itself.
- **Send to main** (`side_threads.share_with_tutor`, on by default) is a switch in the panel header.
  The visible hint and tooltip explain delivery throughout the conversation. While sharing is off, the hint explains what stays local
  to the thread and what the tutor has already received.
  `side_conversation_entries` skips a thread that is off, so its ledger stays behind and turning it
  on delivers the rest with the next eligible request. The choice for a thread that is not saved yet lives in
  the feed (`pendingShare`) and goes with the first ask or voice offer. Changes on saved threads use
  `PATCH …/side-chats/{thread}` outside a connected Live socket. Follow-up asks preserve the choice. The saved-evidence tools also
  leave out threads that are off.
- **Budget for delivery** uses the model's context limit minus a reserve of up to 16,384 tokens,
  capped at half the context. If the context is unknown, it uses the compaction setting.
  Main retries oversized Live delivery within the remaining context, down to a 600-code-unit
  aggregate budget. Deferred Live exchanges stay pending in the ledger. For oversized typed updates,
  ordinary input can proceed without the markers, a wake is refused with 400, and the model-request
  hook fails with LearnHarness's "New side-chat exchanges exceed…" error. The context estimate
  uses the saved output-token floor for same-model signed ChatGPT thinking.
- **Tool calls and Retry.** The helper streams model requests through tool execution to the final
  answer. Retrying a failed answer uses its originating question and attaches new worker jobs to
  it across repeated failures, even when completed captions arrive during the answer. Ordinary Live
  captions have no Retry action. The consultation question and each retry keep distinct IDs.
- **The helper's own size check** runs only when the model's context limit is known and uses
  the same reserve as delivery.

- **Rewind.** Reverting a side question deletes it and what follows in that thread only, and discards
  a running answer. The question replaces the thread's unsent draft, which the confirmation names.
  If a delayed response arrives while another thread is open, the restored question keeps its
  quote as Markdown in the draft. The visible thread keeps its own quote.
  Exchanges the tutor already received stay in its history without a correction.
  Undelivered ones are never sent. Both rewinds unlink jobs whose originating question was removed
  and stop workers whose last link was removed. A main rewind deletes the threads anchored to deleted segments and
  keeps the others whole ([session](session.md#rewind)). `SideChatFeed.threadIdFor` resolves each
  segment's accessible thread by anchor (falling back to `side_<segment>` when unsaved), so UUID
  threads in conflict copies are included in loss warnings and lost-reply draft preservation. While
  it stops dependent work, the service reserves affected threads and anchors. Asking on a segment
  being removed returns 409 even if it had no thread when the learner confirmed. Other segments stay
  available.

## Data and events

- Tables: `side_threads` (with `share_with_tutor`), `side_exchanges` (primary key `(thread_id, id)`).
- Session detail: `side_segments` (`by_entry`, `entry_points`, `current`).
- Markers: `side-question` (hidden in the thread).
- Notifications: `side-chats-changed`.

## Collaborators

- `SessionService` stops a deleted session's live answers; `TurnService` reads `snapshot` for
  delivery. `sidechat` reuses the pure compaction cut and token counting in `teaching/compaction.py`
  and `teacher_prose` in `teaching/prose.py`.

## Traps found in M1–M9

- **`sidechat` cannot import `session`.** `side_budget_retry_drops` therefore lives in
  `session/projection.py`, and the service gets its lock, compaction wait, and announcement as
  injected functions.
- **Keep text valid Unicode.** LH's UTF-16 clipping can split a surrogate pair; the clip helper
  drops the incomplete character.
- **Not ported:** LH's floating, draggable, docked window, the thread list, and the
  window-state route. Cite's comment, clickable cards, and snipping of tutor messages are not built
  either.
