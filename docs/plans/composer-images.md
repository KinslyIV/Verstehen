# Composer image attachments, citation polish, smoother token rendering & split terminal picker

> Status: **approved by the user (2026-12-03).** Implementing on `t3/composer-images` off `dev`.

## Overview

Add image attachments to learner messages (`UserEntry` and `SideExchange`) sent directly to vision-capable models and rendered in sent bubbles, make the main composer one line shorter, keep sent file references read-only for now, make assistant streaming smooth via live `send_to_user` + tighter SSE flushing + Markdown/Shiki/Mermaid caching + a 60 fps `requestAnimationFrame` reveal buffer, and let Code session split buttons pick Shell or any installed coding agent. Visual drag-box PDF snipping stays out of scope.

```
Composer / New Session / Side chat
  ├─ Paste / Drop / Unified attach ──▶ POST /api/images ──▶ <data_dir>/images/<sha256>.<ext>
  └─ Send (text and/or images)     ──▶ UserEntry.images / SideExchange.images
                                     ├─ sync (migration 0017) & session-delete orphan cleanup
                                     ├─ projection (BinaryContent; text-only note on fallback)
                                     └─ LearnerMessage / SideChatPanel (thumbnails + ZoomDialog; read-only citations)

Model stream (Claude Code / ChatGPT / Side chat)
  └─ un-held send_to_user + 25 ms SSE flush ──▶ 60 fps StreamBuffer ──▶ LRU HAST/Shiki + flicker-free Code/Mermaid
```

## User decisions

1. **Image attachment surfaces (Q1: C):** Main session composer (Teaching, Practice, Chat), `/session/new`, mid-turn composer steers, and Side chat.
2. **Adding images & unified attach button (Q2: A + unified attach):** Paste and drag-and-drop everywhere, plus one compact attach button in the footer:
   - **Desktop main composer & `/session/new`:** popover menu with **Attach image…** (`<input type="file" accept="image/*" multiple>`), **Attach file…**, and **Attach folder…** (replaces the separate floating attach buttons above the `/session/new` composer while keeping `attached-chip` pills).
   - **Remote/phone & Side chat:** clicking the attach button opens the image picker directly.
3. **Image-only messages (Q3: A):** Allowed in main composer, `/session/new`, steers, and Side chat. Sent image-only bubbles omit the empty text bubble and Copy button; text-only summaries (compaction, Side chat lesson doc, Chat transcript, Turn minimap) show `[Attached image]` / `[N attached images]`; image-only `/session/new` starts with `"Untitled session"` and skips `TitleService`.
4. **Text-only models (Q4: A):** When the active model has `accepts_images == false`, composer/Side chat disable Send with an inline notice and the backend refuses `POST /input`, `POST /steer`, and `POST /side-chats` with HTTP 400. When switching an existing session to a text-only model later, projection omits historical image bytes (`UserEntry.images` and `read` attachments) with a text note (`[Attached image omitted: current model does not support images.]`).
5. **Formats, normalization & caps (Q5: A):** Accept PNG, JPEG, GIF, WebP, BMP up to 25 MiB raw / 16 MP / 8192 px per side; normalize via `normalize_image` (`teaching/images.py`) to max **1600×1600**, **`< 1 MiB` base64 PNG/JPEG**; max **5 images per message** (`MAX_USER_IMAGES = 5`).
6. **Sent image display & zoom (Q6: A):** Compact rounded thumbnails above text in `LearnerMessage` and `SideChatPanel`; clicking any thumbnail opens `ZoomDialog`.
7. **Side chat → main tutor delivery (Q7: A):** Side chat helper sees Side chat images directly as `BinaryContent`; the `side-question` marker delivered to the main tutor includes `[Attached image]` / `[N attached images]` text only (no raw image bytes in main tutor context).
8. **Smoother token rendering (Q8: A):**
   - Un-hold `tool_use` deltas in `ClaudeCodeTransport` (keep holding `message_delta`, `message_stop`, `error`) so `send_to_user` streams live.
   - Flush first `message_update` immediately and coalesce subsequent updates at 25 ms (`runtime.py` and `sidechat/helper.py`).
   - Frontend bounded LRU caches for Markdown HAST and Shiki tokens, single `transformMathDelimiters` pass, incremental settled-prefix block reuse, stale-while-revalidate `CodeBlock`, and deferred half-streamed `MermaidBlock`.
   - 60 fps `requestAnimationFrame` reveal buffer (`StreamBuffer`) starting at current text on mount/reload and snapping immediately when `streaming === false` or `prefers-reduced-motion` is set.
9. **Other scope & split terminal picker (Q9: A):**
   - Composer textarea shortened by one line (`min-h-20` → `min-h-14`).
   - Sent learner message references render read-only (no click redirect into PDF yet).
   - No visual drag-box PDF snipping (out of scope).
   - Delete merged `docs/plans/session-files.md`.
   - Clicking **Split right** or **Split down** in `code-page.svelte` opens the same compact `Popover` agent/shell list as `+` instead of hardcoding `'shell'`.

## Implementation defaults

- **Upload on attach (`POST /api/images`):** Streams raw bytes up to 25 MiB + 1 byte (no `python-multipart` dependency), validates/normalizes via `supported_image` + `normalize_image`, saves atomically under `images_lock`, and returns `UserImage` (`sha256`, `extension`, `width`, `height`).
- **Compaction & budget token estimate:** Count each attached user/side-chat image as `1,200` tokens (`IMAGE_TOKEN_ESTIMATE`) in `compaction.py` and `sidechat/service.py`.
- **Blob check on send:** `POST /input`, `POST /steer`, and `POST /side-chats` verify every referenced `(sha256, extension)` exists in `<data_dir>/images/` before saving (HTTP 400 if missing).
- **LearnHarness importer:** Unchanged (`lh_import` stays as-is).

## Tasks (commit order)

1. **Plan & docs bookkeeping** — `docs/plans/composer-images.md`, delete `docs/plans/session-files.md`, update `docs/decisions.md`.
2. **Backend storage, migration `0017`, `POST /api/images`, and sync** — `0017_user_entry_images.sql` + `migrations.lock`, `store/entries.py`, `store/side_chats.py`, `store/sync.py`, `store/sessions.py`, `sync/images.py`, `app.py`, `api/images.py`. Check: `make check AREA='store sync session sidechat'`.
3. **Backend turns, steers, projection, Side chat, compaction & text-only guards** — `providers/resolve.py`, `teaching/files/read.py`, `session/projection.py`, `session/context_updates.py`, `session/turns.py`, `session/delivery.py`, `api/sessions.py`, `sidechat/{inputs,service,turns,helper,delivery,lesson}.py`, `api/side_chats.py`, `teaching/compaction.py`, `teaching/chat/transcript.py`. Check: `make check AREA='session sidechat teaching providers'`.
4. **Backend streaming smoothness** — `providers/claude_code/_transport.py`, `VENDORED.md`, `session/runtime.py`, `sidechat/helper.py`. Check: `make check AREA='providers session sidechat'`.
5. **Frontend Markdown caching, flicker-free Code/Mermaid & 60 fps token smoother** — `app/src/lib/markdown/{lru.ts,stream-buffer.svelte.ts,pipeline.ts,blocks.ts,assistant-message.svelte,markdown-block.svelte,nodes.svelte,code-block.svelte,mermaid-block.svelte}`. Check: `make check AREA='shell'`.
6. **Frontend composer images, shorter composer, unified attach menu, read-only citations, Side chat images & Split terminal picker** — `make api-types`, `api/client.ts`, `message-images.svelte`, `composer-images`, `composer.svelte`, `opening.ts`, `new-session.svelte`, `controller.svelte.ts`, `session-thread.svelte`, `turn-minimap.ts`, `learner-message.svelte`, `sidechat/{feed.svelte.ts,side-chat-panel.svelte}`, `code/code-page.svelte`. Check: `make check AREA='session sidechat terminal shell'`.
7. **Verify flows & screenshots** — update `session-files-select-ask`, `code-session`, `code-agent`; add `composer-images`; update `docs/feature-map.md`. Scoped verify + inspect screenshots.
8. **Review rounds (Codex)** — up to 4 rounds against plan, `AGENTS.md`, architecture docs, and LearnHarness spec.
9. **Docs sync, merge `origin/dev`, full `make check` + full `make verify` (+ `make verify-live`), PR into `dev`**.
