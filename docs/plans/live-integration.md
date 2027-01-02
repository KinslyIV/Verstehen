# Live across a lesson

## Overview

The desktop lesson owns the Codex voice call. Changing questions or panels keeps the
conversation going. Side Chat still owns the written record for each teaching step.
Live can explain things directly and ask the selected Side Chat model for help while
the teacher waits for an answer. Both helpers can request lesson resources and work
from the same builders. The learner controls the screen and submits answers in the UI.

[LearnHarness side chat](https://github.com/amosblomqvist/learnharness/blob/069a6a11/src/core/side-chat.ts)
supplies the segment boundaries, quoted visible lesson and incremental delivery.
The tools and continuous voice call extend that design. Keep the differences in
[decisions](../decisions.md). Treat the following as intended behavior until verified.

## Implementation and evidence

1. Check the installed Codex app-server protocol against
   [Codex realtime](https://github.com/openai/codex/blob/rust-v0.180.0/codex-rs/core/src/realtime_conversation.rs)
   and [Oh My Pi](https://github.com/can1357/oh-my-pi/blob/90db9a115fe9ce9279946072e68eecd283b6bc31/packages/coding-agent/src/live/controller.ts).
   Oh My Pi associates a spoken request with a delegation ID. Codex can suppress its
   own handoff processing. Verify inbound events, text updates, spoken results and
   cancellation separately in `providers/codex/live.py` and `api/live.py`. Exercise
   malformed, duplicate and late events with a fake provider. Record any limits
   requiring a real device or subscription check.
2. In `app/src/lib/sidechat/`, the lesson shell and settings, keep the desktop call
   alive across panels and steps. Ctrl+Shift+L starts or ends it. Show connection
   state in the header, preserve mute and end on leaving the lesson. Default to five
   minutes of caption inactivity, configurable including off. Hanging up releases
   the microphone and ends the connection. Muting can still consume allowance.
3. In `sidechat/live.py`, `lesson.py`, `service.py` and the answer path, seed recent
   redacted Main text, prioritize the current Side Chat and include a few recent
   earlier exchanges. Retrieve older exchanges on demand in this lesson, including
   unshared ones. Recalled material can resurface in a later shared discussion.
   Update teaching context quietly. Live can comment when relevant and respect
   requests for silence. Save completed speech at step boundaries before teacher
   feedback, and on hangup. Test concurrent submission, sibling questions,
   disconnect, retry, rewind and deletion. Keep audio and partials out of storage.
4. Live can write formatted content and consult the selected Side Chat model for
   reasoning or teaching advice. Show every consultation in Side Chat. Both helpers
   give hints without solving open assessments. Neither submits, grades, steers
   Main, changes panels, scrolls or highlights. Fetch current selection, page,
   visible content, figures and demos only when needed. Limit on-demand screenshots
   to Verstehen and use an image-capable helper if direct input is unavailable.
5. Connect both helpers to lesson-scoped PDF and visual readers and existing
   research, figure and demo workers in `jobs/`. Allow autonomous research and
   cancellation of helper work. Keep results with the originating Side Chat even
   when a question is pending or the learner advances. Reuse the Demos viewer for
   interactive output and revisions. Test ownership, access, failures and late results.
6. In `sidechat/delivery.py` preserve Send to main and once-only delivery on eligible
   requests. Forward conversation and concise activity descriptions, excluding raw
   tool calls and outputs. Bound long deliveries while keeping the transcript and
   distinguishing learner reasoning from assistance. Test sharing changes, budget
   limits and retries.

Extend `app/verify/sidechat/side-chat-live.flow.ts`, sharing and delivery flows,
settings and demo coverage as applicable. Inspect the screenshots and update the
[feature map](../feature-map.md#side-chat), area docs and status. Check stored
settings compatibility and existing threads. Document any necessary migrations.
