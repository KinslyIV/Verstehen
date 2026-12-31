# Live voice in side chat

## Overview

The learner opens Live in the current lesson step's side chat, speaks with a Codex voice
helper and sees captions. The helper can discuss the lesson while the teacher waits. Hanging
up saves completed speech as side-chat messages. The next eligible teacher turn receives
shared messages through the usual delivery ledger. No audio files or schema changes are needed.

## Implementation and evidence

- `desktop/shell.py` asks for microphone permission on the desktop origin. Test with the
  offscreen Qt window and a simulated microphone in `test_desktop_shell.py`.
- `app/src/lib/sidechat/` owns the WebRTC peer, captions, mute, hangup and cleanup.
  Verify the controls and saved history in the Side chat section of the [feature map](../feature-map.md#side-chat).
- `api/live.py` accepts a trusted window's WebSocket. `providers/codex/live.py` uses an
  ephemeral Codex thread. Exercise signaling, access, errors and cleanup in `test_live_api.py`.
- `sidechat/live.py` uses the lesson redaction in `lesson.py`. `SideChatService` saves the
  transcript in one transaction through `SideChatsStore`. Cover redaction, ordering and
  [LearnHarness side-chat delivery](../learnharness/side-chat.md) in `test_live.py`.

Speaking an answer never submits a question card. Voice control of the teaching loop and
assessment belong to a later milestone.
